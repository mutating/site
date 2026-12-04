"""Store Power Cell connections by installation UUID."""

from datetime import UTC, datetime
from uuid import UUID, uuid4

import sqlalchemy as sa
from alembic import op
from alembic.util import CommandError

revision = "0033"
down_revision = "0029"
branch_labels = None
depends_on = None

PENDING_TRANSFER_FK = "fk_agent_credentials_pending_connected_user_id_users"
BENCHMARK_RUN = "uq_benchmark_results_computer_id"
BENCHMARK_KEY = ["computer_id", "benchmark_name", "run_id"]
ACTIVE_REGISTRANT = "ck_computers_registered_while_active"


RUNTIME = "powercell-ubuntu-arm64-v1"
POLICY_FIELDS = (
    "repository",
    "repository_owner_id",
    "workflow_path",
    "workflow_paths",
    "workflow_profiles",
    "ref",
    "job_key",
    "company_id",
    "user_id",
    "computer_ids",
    "cpu_millis",
    "memory_bytes",
    "disk_bytes",
    "preparation_seconds",
    "timeout_seconds",
    "max_parallel",
    "enabled",
    "repository_binding",
)


def reflect(connection, name):
    return sa.Table(name, sa.MetaData(), autoload_with=connection, resolve_fks=False)


def database_id(connection):
    identifier = uuid4()
    return identifier.hex if connection.dialect.name == "sqlite" else identifier


def move_ci_selections(connection, computers, devices):
    mapping = {}
    match = devices.c.id == computers.c.device_id
    if connection.dialect.name == "sqlite":

        def uuid_key(column):
            return sa.func.lower(
                sa.func.replace(sa.func.replace(sa.func.replace(column, "-", ""), "{", ""), "}", "")
            )

        match = uuid_key(devices.c.id) == uuid_key(computers.c.device_id)
    rows = connection.execute(
        sa.select(computers.c.id, devices.c.client_key)
        .join(devices, match)
        .where(computers.c.runtime == RUNTIME)
    )
    for old_id, key in rows:
        try:
            identifier = UUID(key)
        except ValueError:
            continue
        if identifier.version == 4:
            mapping[old_id] = str(identifier)
    if mapping:
        occupied = set(
            connection.scalars(
                sa.select(computers.c.id).where(computers.c.id.in_(set(mapping.values())))
            )
        )
        mapping = {old: local for old, local in mapping.items() if local not in occupied}
    if not mapping:
        return

    def remap(identifiers):
        if mapping.keys().isdisjoint(identifiers):
            return identifiers
        return sorted({mapping.get(identifier, identifier) for identifier in identifiers})

    routes = reflect(connection, "ci_routes")
    revisions = reflect(connection, "ci_route_revisions")
    now = datetime.now(UTC)
    for row in connection.execute(sa.select(routes)).mappings().all():
        selected = remap(row.computer_ids)
        profiles = {
            path: {**fields, "computer_ids": remap(fields["computer_ids"])}
            if "computer_ids" in fields
            else fields
            for path, fields in row.workflow_profiles.items()
        }
        if selected == row.computer_ids and profiles == row.workflow_profiles:
            continue
        revision = row.revision + 1
        changes = dict(computer_ids=selected, workflow_profiles=profiles)
        policy = {name: row[name] for name in POLICY_FIELDS}
        policy.update(changes)
        if row.workflow_paths is not None:
            del policy["workflow_path"], policy["job_key"]
        for key in ("company_id", "user_id"):
            if policy[key] is not None:
                policy[key] = str(UUID(str(policy[key])))
        connection.execute(
            routes.update().where(routes.c.id == row.id).values(**changes, revision=revision)
        )
        connection.execute(
            revisions.insert().values(
                id=database_id(connection),
                route_id=row.id,
                revision=revision,
                action="updated",
                configuration=policy,
                created_at=now,
            )
        )


def settle_work(connection, registrations, now):
    isolates = reflect(connection, "isolates")
    commands = reflect(connection, "commands")
    results = reflect(connection, "command_results")
    tasks = reflect(connection, "agent_tasks")
    reserved = isolates.c.computer_id.in_(registrations) & isolates.c.reserved.is_(True)
    active = sa.select(isolates.c.id).where(reserved, isolates.c.status != "destroyed")
    unfinished = sa.select(commands.c.id).where(
        commands.c.isolate_id.in_(active),
        commands.c.status.not_in(
            ("completed", "cancelled", "timed_out", "isolate_failed", "failed")
        ),
    )
    connection.execute(
        results.insert().from_select(
            ["command_id", "success", "error", "created_at"],
            unfinished.add_columns(sa.false(), sa.literal("logout"), sa.literal(now)),
        )
    )
    pending = tasks.c.status.not_in(("completed", "failed", "obsolete"))
    connection.execute(
        tasks.update()
        .where(pending, tasks.c.command_id.in_(unfinished))
        .values(
            status="obsolete",
            finished_at=now,
        )
    )
    connection.execute(
        commands.update()
        .where(commands.c.id.in_(unfinished))
        .values(
            status="isolate_failed",
            finished_at=now,
        )
    )
    connection.execute(
        tasks.update()
        .where(pending, tasks.c.isolate_id.in_(active))
        .values(
            status="obsolete",
            finished_at=now,
            error="logout",
        )
    )
    connection.execute(
        isolates.update().where(isolates.c.id.in_(active)).values(status="failed", error="logout")
    )
    connection.execute(isolates.update().where(reserved).values(reserved=False, destroyed_at=now))


def retire_resources(connection, registrations, now, revision):
    resources = reflect(connection, "computer_resources")
    history = reflect(connection, "computer_resource_changes")
    owners = reflect(connection, "computer_ownerships")
    selected = resources.c.computer_id.in_(registrations)
    rows = (
        connection.execute(
            sa.select(resources, owners.c.user_id, owners.c.company_id)
            .outerjoin(owners, owners.c.computer_id == resources.c.computer_id)
            .where(selected, resources.c.deleted_at.is_(None))
        )
        .mappings()
        .all()
    )
    changes = []
    for row in rows:
        snapshot = dict(
            computer_resource_id=row.id,
            computer_id=row.computer_id,
            resource_type_id=row.resource_type_id,
            revision=revision,
            created_at=now,
            before_user_id=row.user_id,
            after_user_id=row.user_id,
            before_company_id=row.company_id,
            after_company_id=row.company_id,
            before_total=row.total,
            after_occupied=0,
        )
        version = row.version + 1
        if row.occupied:
            changes.append(
                dict(
                    snapshot,
                    id=database_id(connection),
                    version=version,
                    before_occupied=row.occupied,
                    after_total=row.total,
                    reason="released",
                )
            )
            version += 1
        changes.append(
            dict(
                snapshot,
                id=database_id(connection),
                version=version,
                before_occupied=0,
                after_total=0,
                reason="computer_deleted",
            )
        )
    if changes:
        connection.execute(history.insert(), changes)
    connection.execute(resources.delete().where(selected))
    connection.execute(owners.delete().where(owners.c.computer_id.in_(registrations)))


def retire_registrations(connection):
    computers = reflect(connection, "computers")
    registrations = list(
        connection.scalars(sa.select(computers.c.id).where(computers.c.runtime == RUNTIME))
    )
    if not registrations:
        return
    history = reflect(connection, "computer_resource_changes")
    coordination = reflect(connection, "coordination")
    ledger_time = connection.scalar(
        sa.select(sa.func.max(history.c.created_at, type_=history.c.created_at.type))
    )
    now = (
        max(datetime.now(UTC), ledger_time.replace(tzinfo=UTC))
        if ledger_time
        else datetime.now(UTC)
    )
    revision = connection.scalar(
        coordination.update()
        .where(coordination.c.id == 1)
        .values(revision=coordination.c.revision + 1)
        .returning(coordination.c.revision)
    )
    settle_work(connection, registrations, now)
    retire_resources(connection, registrations, now, revision)
    intervals = reflect(connection, "capacity_intervals")
    connection.execute(
        intervals.update()
        .where(
            intervals.c.computer_id.in_(registrations),
            intervals.c.closed.is_(False),
        )
        .values(
            closed=True,
            ends_at=sa.case(
                (intervals.c.starts_at > now, intervals.c.starts_at),
                (intervals.c.ends_at > now, now),
                else_=intervals.c.ends_at,
            ),
        )
    )
    credentials = reflect(connection, "agent_credentials")
    connection.execute(credentials.delete().where(credentials.c.computer_id.in_(registrations)))
    mutations = reflect(connection, "agent_mutations")
    connection.execute(
        mutations.delete().where(
            sa.or_(
                mutations.c.operation == "unbind",
                mutations.c.operation.startswith("owner_unbind:", autoescape=True),
            ),
            mutations.c.response["computer_id"]
            .as_string()
            .in_([str(UUID(str(registration))) for registration in registrations]),
        )
    )
    connection.execute(
        computers.update()
        .where(computers.c.id.in_(registrations))
        .values(
            deleted_at=now,
            connected_user_id=None,
            registered_by_user_id=None,
            reserved_disk=0,
            session_id=None,
            lease_expires_at=None,
            online=False,
            accepting_work=False,
            enabled=False,
        )
    )


def upgrade():
    connection = op.get_bind()
    if connection.dialect.name == "sqlite":
        connection.exec_driver_sql("BEGIN IMMEDIATE")
    uuid = sa.Uuid(as_uuid=False)
    computers = sa.table(
        "computers", sa.column("id", uuid), sa.column("device_id", uuid), sa.column("runtime")
    )
    devices = sa.table("devices", sa.column("id", uuid), sa.column("client_key"))
    move_ci_selections(connection, computers, devices)
    with op.batch_alter_table("computers") as batch:
        batch.drop_index("ix_computers_device_id")
        batch.drop_column("device_id")
        batch.add_column(sa.Column("deleted_at", sa.DateTime(timezone=True)))
        batch.add_column(
            sa.Column(
                "unassigned_pool_revision", sa.BigInteger(), nullable=False, server_default="0"
            )
        )
        batch.alter_column("registered_by_user_id", existing_type=uuid, nullable=True)
        batch.create_check_constraint(
            op.f(ACTIVE_REGISTRANT), "deleted_at IS NOT NULL OR registered_by_user_id IS NOT NULL"
        )
    with op.batch_alter_table("benchmark_results") as batch:
        batch.add_column(
            sa.Column("archived_revision", sa.BigInteger(), nullable=False, server_default="0")
        )
        batch.drop_constraint(op.f(BENCHMARK_RUN), type_="unique")
        batch.create_unique_constraint(op.f(BENCHMARK_RUN), [*BENCHMARK_KEY, "archived_revision"])
    op.create_table(
        "computer_connections",
        sa.Column("computer_id", uuid, primary_key=True),
        sa.Column("revision", sa.BigInteger(), nullable=False),
        sa.Column("cancellable", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column("agent_tasks", sa.Column("agent_credential_id", uuid))
    with op.batch_alter_table("agent_credentials") as batch:
        batch.drop_constraint(PENDING_TRANSFER_FK, type_="foreignkey")
        batch.drop_column("pending_connected_user_id")
    op.drop_table("agent_enrollments")
    op.drop_table("device_accounts")
    op.drop_table("devices")
    retire_registrations(connection)


def downgrade():
    """Restore the previous database layout where its history still fits."""
    connection = op.get_bind()
    if connection.dialect.name == "sqlite":
        connection.exec_driver_sql("BEGIN IMMEDIATE")
    elif connection.dialect.name == "postgresql":
        connection.exec_driver_sql(
            "LOCK TABLE computers, computer_connections, benchmark_results IN ACCESS EXCLUSIVE MODE"
        )
    computers = sa.table("computers", sa.column("registered_by_user_id"))
    if connection.scalar(sa.select(sa.exists().where(computers.c.registered_by_user_id.is_(None)))):
        raise CommandError("Cannot downgrade retired inventory. Restore a pre-0033 backup.")
    registrations = sa.table("computer_connections")
    if connection.scalar(sa.select(sa.exists(sa.select(1).select_from(registrations)))):
        raise CommandError("Cannot downgrade registered installations. Restore a pre-0033 backup.")
    results = sa.table("benchmark_results", sa.column("archived_revision", sa.BigInteger()))
    if connection.scalar(sa.select(sa.exists().where(results.c.archived_revision != 0))):
        raise CommandError("Cannot downgrade archived Benchset history. Restore a pre-0033 backup.")

    with op.batch_alter_table("benchmark_results") as batch:
        batch.drop_constraint(op.f(BENCHMARK_RUN), type_="unique")
        batch.drop_column("archived_revision")
        batch.create_unique_constraint(op.f(BENCHMARK_RUN), BENCHMARK_KEY)
    op.drop_table("computer_connections")
    op.drop_column("agent_tasks", "agent_credential_id")
    uuid = sa.Uuid(as_uuid=False)
    with op.batch_alter_table("agent_credentials") as batch:
        batch.add_column(sa.Column("pending_connected_user_id", uuid))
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
        batch.drop_constraint(op.f(ACTIVE_REGISTRANT), type_="check")
        batch.alter_column("registered_by_user_id", existing_type=uuid, nullable=False)
        batch.drop_column("deleted_at")
        batch.drop_column("unassigned_pool_revision")
        batch.add_column(sa.Column("device_id", uuid))
        batch.create_index("ix_computers_device_id", ["device_id"])
