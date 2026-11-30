"""Keep one connection revision per installation UUID."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session
from sqlalchemy.util import await_only

revision = "0032"
down_revision = "0031"
branch_labels = None
depends_on = None

DOWNGRADED_V3 = "v3"
DOWNGRADED_RETIREMENT = "v3-retired"


def tables():
    uuid = sa.Uuid(as_uuid=False)
    computers = sa.table(
        "computers",
        sa.column("id", uuid),
        sa.column("connection_revision"),
        sa.column("pool_revoked_credential_hash"),
        sa.column("connected_user_id", uuid),
        sa.column("deleted_at"),
    )
    deleted = sa.table(
        "deleted_computer_connections", sa.column("computer_id", uuid), sa.column("revision")
    )
    connections = sa.table(
        "computer_connections",
        sa.column("computer_id", uuid),
        sa.column("revision"),
        sa.column("retain_retired_diagnostics", sa.Boolean()),
    )
    return computers, deleted, connections


async def retire_v2_connections(connection, registrations):
    from throng_api.computers import retire_idle_computer
    from throng_api.models import Computer, ConnectionState, Coordination, utcnow
    from throng_api.powercell import settle
    from throng_api.resource_ledger import resource_time

    def migration_session(**options):
        return Session(**(options | {"bind": connection}))

    async with AsyncSession(sync_session_class=migration_session) as session:
        await session.execute(
            sa.update(Coordination)
            .where(Coordination.id == 1)
            .values(revision=Coordination.revision + 1)
        )
        now = await resource_time(session, utcnow())
        for identifier, attached in registrations:
            computer = await session.get(Computer, identifier)
            await settle(session, computer, now, "logout")
            await retire_idle_computer(session, computer, now, actor_id=None)
            state = await session.get(ConnectionState, identifier)
            state.revision += int(attached)
            state.retain_retired_diagnostics = True
        await session.flush()


def upgrade():
    connection = op.get_bind()
    if connection.dialect.name == "sqlite":
        connection.exec_driver_sql("BEGIN IMMEDIATE")
    op.create_table(
        "computer_connections",
        sa.Column("computer_id", sa.Uuid(as_uuid=False), primary_key=True),
        sa.Column("revision", sa.BigInteger(), nullable=False),
        sa.Column("cancellable", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column(
            "retain_retired_diagnostics", sa.Boolean(), nullable=False, server_default=sa.false()
        ),
    )
    computers, deleted, states = tables()
    credentials = sa.table("agent_credentials", sa.column("computer_id", sa.Uuid(as_uuid=False)))
    attached = sa.or_(
        computers.c.connected_user_id.is_not(None),
        sa.exists().where(credentials.c.computer_id == computers.c.id),
    )
    # 0031 revisions belong to v2, including credentials rotated without a request receipt.
    previous = connection.execute(
        sa.select(computers.c.id, attached).where(
            computers.c.connection_revision.is_not(None),
            computers.c.deleted_at.is_(None),
            computers.c.pool_revoked_credential_hash.is_distinct_from(DOWNGRADED_V3),
        )
    ).all()
    connection.execute(
        states.insert().from_select(
            ["computer_id", "revision", "retain_retired_diagnostics"],
            sa.select(
                computers.c.id,
                computers.c.connection_revision,
                computers.c.pool_revoked_credential_hash.is_not_distinct_from(
                    DOWNGRADED_RETIREMENT
                ),
            ).where(computers.c.connection_revision.is_not(None)),
        )
    )
    connection.execute(
        states.insert().from_select(
            ["computer_id", "revision"],
            sa.select(deleted.c.computer_id, deleted.c.revision).where(
                ~sa.exists().where(states.c.computer_id == deleted.c.computer_id)
            ),
        )
    )
    # The v3 schema rejects v2 requests, including those previously cancelled.
    op.drop_table("cancelled_connection_attempts")
    op.drop_table("deleted_computer_connections")
    with op.batch_alter_table("computers") as batch:
        batch.add_column(
            sa.Column(
                "unassigned_pool_revision", sa.BigInteger(), nullable=False, server_default="0"
            )
        )
        batch.drop_column("connection_revision")
        batch.drop_column("pool_revoked_credential_hash")
    with op.batch_alter_table("coordination") as batch:
        batch.drop_column("connection_expired_through")
    with op.batch_alter_table("agent_credentials") as batch:
        batch.drop_column("connection_request_hash")
        batch.drop_column("connection_request_revision")
    if previous:
        await_only(retire_v2_connections(connection, previous))


def downgrade():
    """Recreate the prior schema. Restore a backup to recover v2 attempt receipts."""
    connection = op.get_bind()
    if connection.dialect.name == "sqlite":
        connection.exec_driver_sql("BEGIN IMMEDIATE")
    uuid = sa.Uuid(as_uuid=False)
    op.create_table(
        "deleted_computer_connections",
        sa.Column("computer_id", uuid, primary_key=True),
        sa.Column("revision", sa.BigInteger(), nullable=False),
    )
    op.create_table(
        "cancelled_connection_attempts",
        sa.Column("computer_id", uuid, primary_key=True),
        sa.Column("revision", sa.BigInteger(), primary_key=True),
        sa.Column("credential_hash", sa.String(64), primary_key=True),
        sa.Column("expires_at", sa.DateTime(timezone=True)),
    )
    op.create_index(
        "ix_cancelled_connection_attempts_expires_at",
        "cancelled_connection_attempts",
        ["expires_at"],
    )
    with op.batch_alter_table("computers") as batch:
        batch.add_column(sa.Column("connection_revision", sa.BigInteger()))
        batch.add_column(sa.Column("pool_revoked_credential_hash", sa.String(64)))
        batch.drop_column("unassigned_pool_revision")
    op.add_column(
        "coordination", sa.Column("connection_expired_through", sa.DateTime(timezone=True))
    )
    op.add_column("agent_credentials", sa.Column("connection_request_hash", sa.String(64)))
    op.add_column("agent_credentials", sa.Column("connection_request_revision", sa.BigInteger()))
    computers, deleted, states = tables()
    state = states.c.computer_id == computers.c.id
    saved_revision = sa.select(states.c.revision).where(state).scalar_subquery()
    retained = sa.select(states.c.retain_retired_diagnostics).where(state).scalar_subquery()
    # A schema-only downgrade must not turn surviving v3 rows into v2 on re-upgrade.
    # v2 only wrote SHA-256 hex digests to this historical column.
    connection.execute(
        computers.update()
        .where(saved_revision.is_not(None))
        .values(
            connection_revision=saved_revision,
            pool_revoked_credential_hash=sa.case(
                (retained, DOWNGRADED_RETIREMENT), else_=DOWNGRADED_V3
            ),
        )
    )
    connection.execute(
        deleted.insert().from_select(
            ["computer_id", "revision"],
            sa.select(states.c.computer_id, states.c.revision).where(
                ~sa.exists().where(computers.c.id == states.c.computer_id)
            ),
        )
    )
    op.drop_table("computer_connections")
