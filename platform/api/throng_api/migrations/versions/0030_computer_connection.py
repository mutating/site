"""Retire legacy Power Cell bindings and key new connections by the client UUID."""

from datetime import UTC, datetime
from uuid import UUID

import sqlalchemy as sa
from alembic import op
from alembic.util import CommandError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session
from sqlalchemy.util import await_only

revision = "0030"
down_revision = "0029"
branch_labels = None
depends_on = None

PENDING_TRANSFER_FK = "fk_agent_credentials_pending_connected_user_id_users"
BENCHMARK_RUN = "uq_benchmark_results_computer_id"
BENCHMARK_KEY = ["computer_id", "benchmark_name", "run_id"]


async def retire_connections(connection, identifiers):
    """Close old leases and update the same resource ledger as a normal unbind."""
    from throng_api.models import Computer, Coordination
    from throng_api.powercell import detach_computer

    def migration_session(**options):
        return Session(**(options | {"bind": connection}))

    async with AsyncSession(sync_session_class=migration_session) as session:
        await session.execute(
            sa.update(Coordination)
            .where(Coordination.id == 1)
            .values(revision=Coordination.revision + 1)
        )
        now = datetime.now(UTC)
        for identifier in identifiers:
            computer = await session.get(Computer, identifier)
            await detach_computer(session, computer, now)
            computer.enabled = False
        await session.flush()


def move_ci_selections(connection, computers, old_computers):
    """Migrate the CI policy's explicit Mac IDs when the installation UUID is known."""
    from throng_api.ci_policy import record_revision
    from throng_api.models import CIRoute

    mapping = {}
    for row in old_computers:
        if row.client_key:
            try:
                mapping[row.id] = str(UUID(row.client_key))
            except ValueError:
                continue
    if not mapping:
        return
    existing = set(connection.execute(sa.select(computers.c.id)).scalars())
    mapping = {old: local for old, local in mapping.items() if local not in existing}
    if not mapping:
        return

    def remap(identifiers):
        return sorted({mapping.get(identifier, identifier) for identifier in identifiers})

    now = datetime.now(UTC)
    with Session(bind=connection) as session:
        for route in session.scalars(sa.select(CIRoute)):
            selected = remap(route.computer_ids)
            profiles = dict(route.workflow_profiles or {})
            for path, fields in profiles.items():
                if "computer_ids" in fields:
                    profiles[path] = {**fields, "computer_ids": remap(fields["computer_ids"])}
            if selected != route.computer_ids or profiles != route.workflow_profiles:
                route.computer_ids, route.workflow_profiles = selected, profiles
                record_revision(session, route, None, "updated", now)
        session.flush()


def upgrade():
    connection = op.get_bind()
    uuid = sa.Uuid(as_uuid=False)
    computers = sa.table(
        "computers",
        sa.column("id", uuid),
        sa.column("device_id", uuid),
        sa.column("runtime", sa.String()),
        sa.column("session_id", uuid),
    )
    devices = sa.table("devices", sa.column("id", uuid), sa.column("client_key", sa.String()))
    old_computers = connection.execute(
        sa.select(computers.c.id, devices.c.client_key)
        .outerjoin(devices, devices.c.id == computers.c.device_id)
        .where(computers.c.runtime == "powercell-ubuntu-arm64-v1")
    ).all()
    move_ci_selections(connection, computers, old_computers)
    with op.batch_alter_table("computers") as batch:
        batch.drop_index("ix_computers_device_id")
        batch.drop_column("device_id")
        batch.add_column(sa.Column("connection_revision", sa.BigInteger()))
        batch.add_column(sa.Column("pool_revoked_credential_hash", sa.String(64)))
    with op.batch_alter_table("benchmark_results") as batch:
        batch.add_column(
            sa.Column("archived_revision", sa.BigInteger(), nullable=False, server_default="0")
        )
        batch.drop_constraint(op.f(BENCHMARK_RUN), type_="unique")
        batch.create_unique_constraint(op.f(BENCHMARK_RUN), [*BENCHMARK_KEY, "archived_revision"])
    op.create_table(
        "deleted_computer_connections",
        sa.Column("computer_id", sa.Uuid(as_uuid=False), primary_key=True),
        sa.Column("revision", sa.BigInteger(), nullable=False),
    )
    op.create_table(
        "cancelled_connection_attempts",
        sa.Column("computer_id", uuid, primary_key=True),
        sa.Column("revision", sa.BigInteger(), primary_key=True),
        sa.Column("credential_hash", sa.String(64), primary_key=True),
    )
    op.add_column("agent_tasks", sa.Column("agent_credential_id", uuid))
    if old_computers:
        await_only(retire_connections(connection, (row.id for row in old_computers)))
    tasks = sa.table(
        "agent_tasks",
        sa.column("computer_id", uuid),
        sa.column("session_id", uuid),
        sa.column("delivered_at"),
        sa.column("agent_credential_id", uuid),
    )
    credentials = sa.table(
        "agent_credentials", sa.column("id", uuid), sa.column("computer_id", uuid)
    )
    # Only the session still associated with a live credential identifies its original key.
    issuing_key = (
        sa.select(credentials.c.id)
        .join(computers, computers.c.id == credentials.c.computer_id)
        .where(computers.c.id == tasks.c.computer_id, computers.c.session_id == tasks.c.session_id)
        .scalar_subquery()
    )
    connection.execute(
        tasks.update()
        .where(tasks.c.delivered_at.is_not(None), issuing_key.is_not(None))
        .values(agent_credential_id=issuing_key)
    )
    with op.batch_alter_table("agent_credentials") as batch:
        batch.drop_constraint(PENDING_TRANSFER_FK, type_="foreignkey")
        batch.drop_column("pending_connected_user_id")
        batch.add_column(sa.Column("connection_request_hash", sa.String(64)))
        batch.add_column(sa.Column("connection_request_revision", sa.BigInteger()))
    op.drop_table("agent_enrollments")
    op.drop_table("device_accounts")
    op.drop_table("devices")


def downgrade():
    """Restore the historical schema for Alembic tools. Restore a backup for old credentials."""
    connection = op.get_bind()
    if connection.dialect.name == "sqlite":
        connection.exec_driver_sql("BEGIN IMMEDIATE")
    elif connection.dialect.name == "postgresql":
        connection.exec_driver_sql("LOCK TABLE benchmark_results IN ACCESS EXCLUSIVE MODE")
    results = sa.table("benchmark_results", sa.column("archived_revision", sa.BigInteger()))
    archived = (
        sa.select(results.c.archived_revision).where(results.c.archived_revision != 0).limit(1)
    )
    if connection.scalar(archived) is not None:
        raise CommandError("Cannot downgrade archived Benchset history. Restore a pre-0030 backup.")

    with op.batch_alter_table("benchmark_results") as batch:
        batch.drop_constraint(op.f(BENCHMARK_RUN), type_="unique")
        batch.drop_column("archived_revision")
        batch.create_unique_constraint(op.f(BENCHMARK_RUN), BENCHMARK_KEY)
    op.drop_table("deleted_computer_connections")
    op.drop_table("cancelled_connection_attempts")
    op.drop_column("agent_tasks", "agent_credential_id")
    with op.batch_alter_table("agent_credentials") as batch:
        batch.drop_column("connection_request_hash")
        batch.drop_column("connection_request_revision")
        batch.add_column(sa.Column("pending_connected_user_id", sa.Uuid(as_uuid=False)))
        batch.create_foreign_key(
            PENDING_TRANSFER_FK, "users", ["pending_connected_user_id"], ["id"], ondelete="SET NULL"
        )
    op.create_table(
        "devices",
        sa.Column("id", sa.Uuid(as_uuid=False), primary_key=True),
        sa.Column("client_key", sa.String(64), nullable=False, unique=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "device_accounts",
        sa.Column(
            "device_id", sa.Uuid(as_uuid=False), sa.ForeignKey("devices.id"), primary_key=True
        ),
        sa.Column("user_id", sa.Uuid(as_uuid=False), sa.ForeignKey("users.id"), primary_key=True),
        sa.Column("first_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False, index=True),
    )
    op.create_table(
        "agent_enrollments",
        sa.Column("id", sa.Uuid(as_uuid=False), primary_key=True),
        sa.Column("actor_id", sa.Uuid(as_uuid=False), nullable=False, index=True),
        sa.Column("device_id", sa.Uuid(as_uuid=False), nullable=False),
        sa.Column("request", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False, index=True),
        sa.Column("computer_id", sa.Uuid(as_uuid=False)),
        sa.Column("finish_key", sa.String(128)),
        sa.ForeignKeyConstraint(
            ["device_id"], ["devices.id"], name="fk_agent_enrollments_device_id_devices"
        ),
    )
    with op.batch_alter_table("computers") as batch:
        batch.drop_column("pool_revoked_credential_hash")
        batch.drop_column("connection_revision")
        batch.add_column(sa.Column("device_id", sa.Uuid(as_uuid=False)))
        batch.create_index("ix_computers_device_id", ["device_id"])
