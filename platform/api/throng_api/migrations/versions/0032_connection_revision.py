"""Keep one connection revision per installation UUID."""

import sqlalchemy as sa
from alembic import op

revision = "0032"
down_revision = "0031"
branch_labels = None
depends_on = None


def tables():
    uuid = sa.Uuid(as_uuid=False)
    computers = sa.table("computers", sa.column("id", uuid), sa.column("connection_revision"))
    deleted = sa.table(
        "deleted_computer_connections", sa.column("computer_id", uuid), sa.column("revision")
    )
    connections = sa.table(
        "computer_connections", sa.column("computer_id", uuid), sa.column("revision")
    )
    return computers, deleted, connections


def upgrade():
    connection = op.get_bind()
    if connection.dialect.name == "sqlite":
        connection.exec_driver_sql("BEGIN IMMEDIATE")
    op.create_table(
        "computer_connections",
        sa.Column("computer_id", sa.Uuid(as_uuid=False), primary_key=True),
        sa.Column("revision", sa.BigInteger(), nullable=False),
        sa.Column("cancellable", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    computers, deleted, states = tables()
    connection.execute(
        states.insert().from_select(
            ["computer_id", "revision"],
            sa.select(computers.c.id, computers.c.connection_revision).where(
                computers.c.connection_revision.is_not(None)
            ),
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
    connection.execute(
        computers.update().values(
            connection_revision=sa.select(states.c.revision)
            .where(states.c.computer_id == computers.c.id)
            .scalar_subquery()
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
