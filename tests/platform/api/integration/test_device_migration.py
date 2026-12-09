"""A forward upgrade retires old Power Cell connections without losing history."""

from datetime import UTC, datetime, timedelta
from hashlib import sha256
from types import SimpleNamespace
from uuid import uuid4

import anyio
import pytest
from alembic import command
from alembic.util import CommandError
from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    String,
    Uuid,
    column,
    event,
    inspect,
    select,
    table,
    text,
)
from sqlalchemy.dialects.postgresql import dialect
from sqlalchemy.engine import Engine
from sqlalchemy.exc import DBAPIError

from throng_api import models
from throng_api.controller import run_once
from throng_api.migrations.device_links import legacy_device_link
from throng_api.models import (
    Computer,
    ComputerOwnership,
    ComputerResourceChange,
)

pytestmark = pytest.mark.anyio


def test_device_migration_uses_a_native_uuid_join_on_postgresql():
    """Keep device migration joins on the indexed UUID columns in PostgreSQL."""
    computers = table("computers", column("device_id", Uuid()))
    devices = table("devices", column("id", Uuid()))
    connection = SimpleNamespace(dialect=dialect())
    assert legacy_device_link(connection, computers, devices).compare(
        devices.c.id == computers.c.device_id
    )


@pytest.mark.parametrize("settings", [{"controller_enabled": False}], indirect=True)
async def test_connection_migration_is_independent_of_current_models(alembic_config, monkeypatch):
    """An intermediate upgrade must describe its own schema, even if the current model changes."""
    await anyio.to_thread.run_sync(command.downgrade, alembic_config, "0029")
    monkeypatch.setattr(models, "Computer", None)
    monkeypatch.setattr(models, "CIRoute", None)
    await anyio.to_thread.run_sync(command.upgrade, alembic_config, "head")


@pytest.mark.parametrize(
    ("revision", "target", "statement_prefix"),
    [
        ("0027", "head", "DROP TABLE device_certificates"),
        ("0028", "head", "CREATE TABLE _alembic_tmp_agent_enrollments"),
        ("0029", "head", "CREATE TABLE _alembic_tmp_computers"),
        ("0029", "head", "CREATE TABLE computer_connections"),
        ("0028", "0027", "CREATE TABLE _alembic_tmp_agent_enrollments"),
        (
            "0029",
            "0028",
            "ALTER TABLE agent_enrollments ADD COLUMN credential_encrypted",
        ),
    ],
)
async def test_connection_migration_can_retry_after_interrupted_ddl(
    revision, target, statement_prefix, alembic_config, app, http_server
):
    """Roll back dropped or partially rebuilt tables together with the Alembic revision.

    Interrupt real DDL after SQLite executes it, including the encrypted key
    table rebuilds and nullable columns in the 0028 and 0029 downgrades,
    and the computer connection schema.
    Reopen the same database and retry with the original schema and revision.
    """
    if app.state.db.engine.dialect.name != "sqlite":
        pytest.skip("Exercise SQLite's nontransactional DDL default")
    await anyio.to_thread.run_sync(command.downgrade, alembic_config, revision)

    async def database_schema():
        def inspect_schema(sync):
            schema = inspect(sync)
            tables = schema.get_table_names()
            return tables, {
                name: (
                    [(column["name"], column["nullable"]) for column in schema.get_columns(name)],
                    [index["name"] for index in schema.get_indexes(name)],
                )
                for name in (
                    "agent_enrollments",
                    "computers",
                    "computer_connections",
                    "coordination",
                )
                if name in tables
            }

        async with app.state.db.engine.connect() as connection:
            return await connection.run_sync(inspect_schema)

    before = await database_schema()
    migrate = command.upgrade if target == "head" else command.downgrade

    def interrupt(_connection, _cursor, statement, *_):
        if statement.lstrip().startswith(statement_prefix):
            raise RuntimeError("interrupted device schema migration")

    event.listen(Engine, "after_cursor_execute", interrupt)
    try:
        with pytest.raises(RuntimeError, match="interrupted device schema migration"):
            await anyio.to_thread.run_sync(migrate, alembic_config, target)
    finally:
        event.remove(Engine, "after_cursor_execute", interrupt)

    async with app.state.db.read() as session:
        assert await session.scalar(text("SELECT version_num FROM alembic_version")) == revision
    assert await database_schema() == before
    await anyio.to_thread.run_sync(migrate, alembic_config, target)
    await anyio.to_thread.run_sync(command.upgrade, alembic_config, "head")


@pytest.mark.parametrize("settings", [{"controller_enabled": False}], indirect=True)
async def test_connection_retirement_requires_a_backup_for_downgrade(
    alembic_config, api, app, computer
):
    """Refuse to drop the retirement marker of a computer whose history was kept."""
    identifier = computer["id"]
    deleted = await api.delete(f"/v1/computers/{identifier}")
    assert deleted.status_code == 204, deleted.text

    with pytest.raises(CommandError, match="pre-0033 backup"):
        await anyio.to_thread.run_sync(command.downgrade, alembic_config, "0029")

    await anyio.to_thread.run_sync(command.upgrade, alembic_config, "head")
    async with app.state.db.read() as session:
        retired = await session.scalar(select(Computer.deleted_at).where(Computer.id == identifier))
        assert retired is not None


@pytest.mark.parametrize("settings", [{"controller_enabled": False}], indirect=True)
async def test_connected_installation_requires_a_backup_for_downgrade(alembic_config, api):
    """A downgrade must preserve the first UUID registration and its routing state."""
    identifier = str(uuid4())
    path = f"/v1/computers/{identifier}/connection"
    response = await api.put(
        path,
        json={
            "name": "Current Mac",
            "os": "linux",
            "architecture": "arm64",
            "runtime": "powercell-ubuntu-arm64-v1",
            "host_os": "macos",
            "host_architecture": "arm64",
            "cpu_millis": 1000,
            "memory_bytes": 4096,
            "disk_bytes": 8192,
            "isolation_modes": ["vm"],
            "assign_pool": True,
            "protocol_version": 1,
            "expected_revision": 0,
            "credential_hash": sha256(b"first UUID connection").hexdigest(),
        },
    )
    assert response.status_code == 200, response.text

    with pytest.raises(CommandError, match="pre-0033 backup"):
        await anyio.to_thread.run_sync(command.downgrade, alembic_config, "0029")

    await anyio.to_thread.run_sync(command.upgrade, alembic_config, "head")
    connection = await api.get(path)
    assert connection.status_code == 200, connection.text
    assert connection.json() == {"revision": 1, "connected": True}


@pytest.mark.parametrize("settings", [{"controller_enabled": False}], indirect=True)
async def test_host_metadata_migration_preserves_existing_inventory(alembic_config, app, computer):
    """A preexisting row keeps its guest capabilities and has unknown host metadata."""
    await anyio.to_thread.run_sync(command.downgrade, alembic_config, "0036")
    async with app.state.db.engine.connect() as connection:
        columns = await connection.run_sync(
            lambda sync: {column["name"] for column in inspect(sync).get_columns("computers")}
        )
    assert {"host_os", "host_architecture"}.isdisjoint(columns)

    await anyio.to_thread.run_sync(command.upgrade, alembic_config, "head")

    async with app.state.db.read() as session:
        row = await session.get(Computer, computer["id"])
        assert (row.host_os, row.host_architecture) == (None, None)
        for field in ("name", "os", "architecture", "runtime", "cpu_millis", "memory_bytes"):
            assert getattr(row, field) == computer[field]


@pytest.mark.parametrize("settings", [{"controller_enabled": False}], indirect=True)
async def test_connection_downgrade_locks_writers_before_checking_retirement(
    alembic_config, migration_database, pause_migration, clock, computer
):
    """A writer cannot retire inventory while the downgrade checks whether it fits."""
    computers = table(
        "computers",
        column("id", Uuid(as_uuid=False)),
        column("deleted_at", DateTime(timezone=True)),
        column("registered_by_user_id", Uuid(as_uuid=False)),
    )
    async with migration_database.engine.connect() as connection:
        if connection.dialect.name == "sqlite":
            await connection.exec_driver_sql("PRAGMA busy_timeout = 0")
        else:
            await connection.exec_driver_sql("SET LOCAL lock_timeout = '100ms'")
        async with pause_migration(
            command.downgrade,
            alembic_config,
            "0029",
            "after_cursor_execute",
            "computers.registered_by_user_id IS NULL",
        ):
            try:
                with pytest.raises(DBAPIError, match="database is locked|lock timeout"):
                    await connection.execute(
                        computers.update()
                        .where(computers.c.id == computer["id"])
                        .values(deleted_at=clock.now, registered_by_user_id=None)
                    )
            finally:
                await connection.rollback()


@pytest.mark.parametrize("settings", [{"controller_enabled": False}], indirect=True)
@pytest.mark.parametrize("revision", ["0027", "0028", "0029"])
async def test_old_connection_is_retired_with_history(
    revision,
    alembic_config,
    app,
    api,
    user,
    computer,
    agent_api,
    admin_api,
    resource_type,
    clock,
    other_api,
):
    """Upgrade old devices from each deployed schema and preserve their computer IDs.

    The real credential and pool binding must be retired during the migration
    before the API can serve new UUID-keyed connections. Retire the column
    that tracked the abandoned transfer along with its device key. The
    retained computer must not hold the registrant or a resource type active.
    Resource snapshots remain in the audit ledger. The retired registration
    no longer serves diagnostics or accepts connection requests.
    """
    identifier = computer["id"]
    created = await api.post(
        f"/v1/computers/{identifier}/resources",
        json={"resource_type_id": resource_type["id"], "total": 2},
    )
    assert created.status_code == 201, created.text
    resource_id = created.json()["id"]
    async with app.state.db.write() as session:
        row = await session.get(Computer, identifier)
        row.runtime = "powercell-ubuntu-arm64-v1"
        row.connected_user_id = row.registered_by_user_id
    assert (await agent_api.get("/agent/v1/session")).status_code == 200
    diagnostic_id = str(uuid4())
    record = {
        "id": diagnostic_id,
        "created": clock.now.isoformat(),
        "message": "Before upgrade",
    }
    uploaded = await agent_api.put(f"/agent/v1/diagnostics/{diagnostic_id}", json=record)
    assert uploaded.status_code == 200, uploaded.text
    diagnostic = f"/v1/computers/{identifier}/diagnostics/{diagnostic_id}"
    assert (await api.get(diagnostic)).json() == record

    await anyio.to_thread.run_sync(command.downgrade, alembic_config, revision)
    await anyio.to_thread.run_sync(command.upgrade, alembic_config, "head")

    assert (await agent_api.get("/agent/v1/session")).status_code == 401
    assert (await api.get(f"/v1/computers/{identifier}")).status_code == 404
    assert (await api.get(diagnostic)).status_code == 404
    assert (await other_api.get(diagnostic)).status_code == 404
    connection = f"/v1/computers/{identifier}/connection"
    cancellation = await api.request(
        "DELETE", connection, json={"protocol_version": 1, "expected_revision": 1}
    )
    assert cancellation.status_code == 409, cancellation.text
    deleted = await api.delete(f"/v1/users/{user['id']}")
    assert deleted.status_code == 204, (
        f"Retained history must allow deleting the former registrant: {deleted.text}"
    )
    archived_type = await admin_api.delete(f"/v1/resource-types/{resource_type['id']}")
    assert archived_type.status_code == 204, (
        f"Retired inventory must release the type: {archived_type.text}"
    )
    async with app.state.db.engine.connect() as connection:
        columns = await connection.run_sync(
            lambda sync: inspect(sync).get_columns("agent_credentials")
        )
        assert "pending_connected_user_id" not in {column["name"] for column in columns}
    async with app.state.db.read() as session:
        row = await session.get(Computer, identifier)
        assert row is not None
        assert row.connected_user_id is None
        assert row.registered_by_user_id is None
        assert row.deleted_at is not None
        assert not row.enabled
        assert not row.resources
        assert await session.scalar(
            select(ComputerResourceChange.id)
            .where(ComputerResourceChange.computer_resource_id == resource_id)
            .limit(1)
        )
        owner = await session.scalar(
            select(ComputerOwnership).where(ComputerOwnership.computer_id == identifier)
        )
        assert owner is None


@pytest.mark.parametrize("settings", [{"controller_enabled": False}], indirect=True)
async def test_retirement_removes_only_unbind_receipts_for_old_powercell_registrations(
    alembic_config, app, api, computer, clock
):
    """Retire both kinds of cached unbind acknowledgement for historical Power Cell IDs.

    The receipts can outlive the original device credentials. Preserve generic
    worker receipts and stored results for other operations.
    """
    response = await api.post(
        "/v1/computers",
        json={
            "name": "generic worker",
            "os": "linux",
            "architecture": "amd64",
            "host_os": "linux",
            "host_architecture": "x86_64",
            "runtime": "oci",
            "cpu_millis": 2000,
            "memory_bytes": 2048,
            "disk_bytes": 8192,
        },
    )
    assert response.status_code == 201, response.text
    generic = response.json()["id"]
    retired = computer["id"]
    receipt_namespace = "a" * 64
    async with app.state.db.write() as session:
        (await session.get(Computer, retired)).runtime = "powercell-ubuntu-arm64-v1"
        for label, computer_id in (("retired", retired), ("generic", generic)):
            for operation in ("unbind", f"owner_unbind:{computer_id}", "capacity"):
                session.add(
                    models.AgentMutation(
                        credential_hash=receipt_namespace,
                        operation=operation,
                        key=f"{label}-{operation}",
                        request_hash="b" * 64,
                        response={"unbound": operation != "capacity", "computer_id": computer_id},
                        expires_at=clock.now + timedelta(hours=1),
                    )
                )

    await anyio.to_thread.run_sync(command.downgrade, alembic_config, "0029")
    await anyio.to_thread.run_sync(command.upgrade, alembic_config, "head")
    async with app.state.db.read() as session:
        receipts = await session.scalars(
            select(models.AgentMutation.key).where(
                models.AgentMutation.credential_hash == receipt_namespace
            )
        )
        assert set(receipts) == {
            "retired-capacity",
            "generic-unbind",
            f"generic-owner_unbind:{generic}",
            "generic-capacity",
        }


@pytest.mark.parametrize("settings", [{"controller_enabled": False}], indirect=True)
async def test_connection_retirement_settles_assigned_work(
    alembic_config, app, api, computer, agent_api, provisioning_isolate
):
    """Retirement preserves task identity, finishes its command and releases reserved capacity."""
    identifier = computer["id"]
    await run_once(app)
    claimed = await agent_api.post("/agent/v1/tasks/claim", json={"wait_seconds": 0, "limit": 1})
    (create,) = claimed.json()["tasks"]
    isolate_id = provisioning_isolate["id"]
    assert create["isolate_id"] == isolate_id
    assert (
        await agent_api.post(f"/agent/v1/tasks/{create['id']}/complete", json={})
    ).status_code == 200
    queued = await api.post(
        f"/v1/isolates/{isolate_id}/commands",
        headers={"Idempotency-Key": "migration-command"},
        json={"command": "true"},
    )
    assert queued.status_code == 202, queued.text
    command_id = queued.json()["id"]
    await run_once(app)
    claimed = await agent_api.post("/agent/v1/tasks/claim", json={"wait_seconds": 0, "limit": 1})
    (running,) = claimed.json()["tasks"]
    assert running["command_id"] == command_id
    assert (await agent_api.post(f"/agent/v1/tasks/{running['id']}/started")).status_code == 200

    async with app.state.db.write() as session:
        (await session.get(Computer, identifier)).runtime = "powercell-ubuntu-arm64-v1"
    await anyio.to_thread.run_sync(command.downgrade, alembic_config, "0029")
    await anyio.to_thread.run_sync(command.upgrade, alembic_config, "head")
    result = await api.get(f"/v1/commands/{command_id}/result")
    assert result.json()["status"] == "isolate_failed"
    assert result.json()["result"]["error"] == "logout"
    async with app.state.db.read() as session:
        row = await session.get(Computer, identifier)
        assert row.reserved_disk == 0
        isolate = await session.get(models.Isolate, isolate_id)
        assert not isolate.reserved
        assert isolate.destroyed_at is not None
        task = await session.get(models.AgentTask, running["id"])
        assert task.status == "obsolete"


@pytest.mark.parametrize("settings", [{"controller_enabled": False}], indirect=True)
@pytest.mark.parametrize("rotate_key", [False, True])
async def test_upgrade_preserves_generic_task_receipts_and_diagnostics(
    alembic_config, app, api, agent_api, provisioning_isolate, clock, rotate_key
):
    """An ordinary worker can still reconcile work from its original session.

    Upgrade after opening another session with no intermediate capacity or
    disconnect report. The worker may still use its key or have rotated it
    through the ordinary credentials API.
    """
    await run_once(app)
    claimed = await agent_api.post("/agent/v1/tasks/claim", json={"wait_seconds": 0, "limit": 1})
    assert claimed.status_code == 200, claimed.text
    (task,) = claimed.json()["tasks"]
    assert task["isolate_id"] == provisioning_isolate["id"]
    path = f"/agent/v1/tasks/{task['id']}"
    completed = await agent_api.post(path + "/complete", json={})
    assert completed.status_code == 200, completed.text

    if rotate_key:
        key = await api.post(f"/v1/computers/{task['computer_id']}/credentials")
        assert key.status_code == 201, key.text
        agent_api.headers["Authorization"] = f"Bearer {key.json()['token']}"
    restarted = await agent_api.post(
        "/agent/v1/session",
        headers={"Idempotency-Key": str(uuid4())},
        json={
            "clean_start": True,
            "previous_session_id": None if rotate_key else task["session_id"],
        },
    )
    assert restarted.status_code == 200, restarted.text
    assert restarted.json()["session_id"] != task["session_id"]

    await anyio.to_thread.run_sync(command.downgrade, alembic_config, "0029")
    await anyio.to_thread.run_sync(command.upgrade, alembic_config, "head")
    receipt = await agent_api.post(
        path + "/receipt", headers={"X-Agent-Session": task["session_id"]}, json={}
    )
    diagnostic_id = str(uuid4())
    diagnostic = await agent_api.put(
        f"/agent/v1/diagnostics/{diagnostic_id}",
        json={
            "id": diagnostic_id,
            "created": clock.now.isoformat(),
            "message": "late task report",
            "task_id": task["id"],
            "session_id": task["session_id"],
        },
    )
    assert (receipt.status_code, diagnostic.status_code) == (200, 200), (
        receipt.text,
        diagnostic.text,
    )
    assert receipt.json() == {
        "accepted": True,
        "active": False,
        "task_status": "completed",
    }


@pytest.mark.parametrize("settings", [{"controller_enabled": False}], indirect=True)
async def test_intermediate_upgrade_can_read_back_migrated_installation_ids(
    alembic_config, app, user
):
    """Upgrade 0027 enrollments with typed UUIDs and a live account.

    A pending enrollment can outlive account deletion in 0027. Confirm that
    0028 preserves the live device link and discards the orphan before adding
    the account foreign key.
    """
    await anyio.to_thread.run_sync(command.downgrade, alembic_config, "0027")
    uuid = Uuid(as_uuid=False)
    enrollment = table(
        "agent_enrollments",
        column("id", uuid),
        column("actor_id", uuid),
        column("installation_id", uuid),
        column("device_id", uuid),
        column("request", JSON()),
        column("created_at", DateTime(timezone=True)),
        column("expires_at", DateTime(timezone=True)),
        column("acme_secret", String()),
        column("challenge_token", String()),
        column("order_created", Boolean()),
    )
    device = table("devices", column("id", uuid), column("client_key", String()))
    account = table("device_accounts", column("device_id", uuid), column("user_id", uuid))
    attempt, installation = str(uuid4()), str(uuid4())
    orphan, abandoned_installation = str(uuid4()), str(uuid4())
    now = datetime.now(UTC)
    async with app.state.db.write() as session:
        await session.execute(
            enrollment.insert().values(
                request={},
                created_at=now,
                expires_at=now,
                acme_secret="fixture",
                challenge_token="fixture",
                order_created=False,
            ),
            [
                {
                    "id": attempt,
                    "actor_id": user["id"],
                    "installation_id": installation,
                },
                {
                    "id": orphan,
                    "actor_id": str(uuid4()),
                    "installation_id": abandoned_installation,
                },
            ],
        )
    await anyio.to_thread.run_sync(command.upgrade, alembic_config, "0028")

    async with app.state.db.read() as session:
        identifier = await session.scalar(
            select(enrollment.c.device_id).where(enrollment.c.id == attempt)
        )
        assert identifier is not None
        assert (
            await session.scalar(select(device.c.client_key).where(device.c.id == identifier))
            == installation
        )
        assert (
            await session.scalar(select(account.c.user_id).where(account.c.device_id == identifier))
            == user["id"]
        )
        assert (
            await session.scalar(select(enrollment.c.id).where(enrollment.c.id == orphan)) is None
        )
        assert (
            await session.scalar(
                select(device.c.id).where(device.c.client_key == abandoned_installation)
            )
            is None
        )
    await anyio.to_thread.run_sync(command.upgrade, alembic_config, "head")


async def test_artifact_foreign_keys_have_indexes(migration_database):
    """Artifact references used by deletion and execution have indexes.

    Why: without indexes every owner cleanup scans all command/task/isolate
    history while holding the global write lock.
    """
    expected = {
        "artifacts": {("ix_artifacts_file_id", ("file_id",), True)},
        "isolates": {("ix_isolates_state_artifact_id", ("state_artifact_id",), False)},
        "ci_routes": {("ix_ci_routes_state_artifact_id", ("state_artifact_id",), False)},
        "command_results": {
            ("ix_command_results_stdout_artifact_id", ("stdout_artifact_id",), False),
            ("ix_command_results_stderr_artifact_id", ("stderr_artifact_id",), False),
        },
        "agent_tasks": {("ix_agent_tasks_artifact_id", ("artifact_id",), False)},
    }
    async with migration_database.engine.connect() as connection:
        indexes = await connection.run_sync(
            lambda sync: {
                table_name: {
                    (index["name"], tuple(index["column_names"]), bool(index["unique"]))
                    for index in inspect(sync).get_indexes(table_name)
                }
                for table_name in expected
            }
        )
    for table_name, specs in expected.items():
        assert specs <= indexes[table_name]


@pytest.mark.parametrize("second_spelling", [False, True])
async def test_device_backfill_keeps_the_unique_legacy_sqlite_link(
    migration_database, alembic_config, second_spelling
):
    """Resolve a compact reference to its stored key only when the match is unique."""
    if migration_database.engine.dialect.name != "sqlite":
        pytest.skip("PostgreSQL stores normalized UUID values")
    await anyio.to_thread.run_sync(command.downgrade, alembic_config, "0027")
    user, device, computer = str(uuid4()), uuid4(), str(uuid4())
    async with migration_database.engine.begin() as connection:
        await connection.execute(
            text(
                "INSERT INTO users "
                "(id, created_at, email, password_hash, first_name, last_name, name_search) "
                "VALUES (:id, CURRENT_TIMESTAMP, 'device@example.com', 'hash', '', '', '')"
            ),
            {"id": user},
        )
        spellings = [str(device)]
        if second_spelling:
            spellings.append("{" + str(device).upper() + "}")
        await connection.execute(
            text(
                "INSERT INTO physical_devices (id, identity_hash, created_at) "
                "VALUES (:id, :hash, CURRENT_TIMESTAMP)"
            ),
            [{"id": spelling, "hash": uuid4().hex} for spelling in spellings],
        )
        await connection.execute(
            text(
                "INSERT INTO computers "
                "(id, created_at, registered_by_user_id, os, architecture, runtime, "
                "disk_bytes, reserved_disk, enabled, online, accepting_work, "
                "capacity_revision, default_isolation, network_enabled, internet_only, device_id) "
                "VALUES (:id, CURRENT_TIMESTAMP, :user, 'linux', 'amd64', 'oci', "
                "4096, 0, TRUE, FALSE, TRUE, -1, 'vm', FALSE, TRUE, :device)"
            ),
            {"id": computer, "user": user, "device": device.hex},
        )

    await anyio.to_thread.run_sync(command.upgrade, alembic_config, "0028")
    async with migration_database.engine.connect() as connection:
        linked = (
            await connection.execute(text("SELECT device_id, user_id FROM device_accounts"))
        ).all()
    assert linked == ([] if second_spelling else [(str(device), user)])
    await anyio.to_thread.run_sync(command.upgrade, alembic_config, "head")


async def test_agent_credential_issuer_is_backfilled_from_computer_registrant(
    migration_database, alembic_config
):
    """Credentials created before the issuer column inherit the computer registrant.

    Why: offboarding must revoke pre-existing credentials without manual cleanup.
    """
    await anyio.to_thread.run_sync(command.downgrade, alembic_config, "0035")
    user_id, computer_id, credential_id = uuid4(), uuid4(), uuid4()
    company_id, company_computer_id, company_credential_id = uuid4(), uuid4(), uuid4()
    personal_computer_id, personal_credential_id = uuid4(), uuid4()
    transferred_computer_id, transferred_credential_id = uuid4(), uuid4()
    other_user_id = uuid4()
    async with migration_database.engine.begin() as connection:
        await connection.execute(
            text(
                "INSERT INTO users "
                "(id, created_at, email, password_hash, first_name, last_name, name_search) "
                "VALUES (:id, CURRENT_TIMESTAMP, 'issuer@example.com', 'hash', '', '', '')"
            ),
            {"id": str(user_id)},
        )
        await connection.execute(
            text(
                "INSERT INTO computers "
                "(id, created_at, name, registered_by_user_id, os, architecture, runtime, "
                " disk_bytes, reserved_disk, enabled, online, accepting_work, "
                " capacity_revision, default_isolation, network_enabled, internet_only) "
                "VALUES (:id, CURRENT_TIMESTAMP, 'legacy-worker', :user, 'linux', 'amd64', "
                " 'oci', 4096, 0, TRUE, FALSE, TRUE, -1, 'vm', FALSE, TRUE)"
            ),
            {"id": str(computer_id), "user": str(user_id)},
        )
        await connection.execute(
            text(
                "INSERT INTO agent_credentials "
                "(id, created_at, computer_id, token_hash) "
                "VALUES (:id, CURRENT_TIMESTAMP, :computer, :token)"
            ),
            {
                "id": str(credential_id),
                "computer": str(computer_id),
                "token": "legacy-token-hash",
            },
        )
        await connection.execute(
            text(
                "INSERT INTO companies "
                "(id, created_at, name, name_search, name_key, created_by_user_id) "
                "VALUES (:id, CURRENT_TIMESTAMP, 'Legacy', '', '', :user)"
            ),
            {"id": str(company_id), "user": str(user_id)},
        )
        await connection.execute(
            text(
                "INSERT INTO computers "
                "(id, created_at, name, registered_by_user_id, os, architecture, runtime, "
                " disk_bytes, reserved_disk, enabled, online, accepting_work, "
                " capacity_revision, default_isolation, network_enabled, internet_only) "
                "VALUES (:id, CURRENT_TIMESTAMP, 'company-worker', :user, 'linux', 'amd64', "
                " 'oci', 4096, 0, TRUE, FALSE, TRUE, -1, 'vm', FALSE, TRUE)"
            ),
            {"id": str(company_computer_id), "user": str(user_id)},
        )
        await connection.execute(
            text(
                "INSERT INTO computer_ownerships "
                "(id, created_at, computer_id, company_id, user_id) "
                "VALUES (:id, CURRENT_TIMESTAMP, :computer, :company, NULL)"
            ),
            {
                "id": str(uuid4()),
                "computer": str(company_computer_id),
                "company": str(company_id),
            },
        )
        await connection.execute(
            text(
                "INSERT INTO agent_credentials "
                "(id, created_at, computer_id, token_hash) "
                "VALUES (:id, CURRENT_TIMESTAMP, :computer, :token)"
            ),
            {
                "id": str(company_credential_id),
                "computer": str(company_computer_id),
                "token": "company-token-hash",
            },
        )
        await connection.execute(
            text(
                "INSERT INTO users "
                "(id, created_at, email, password_hash, first_name, last_name, name_search) "
                "VALUES (:id, CURRENT_TIMESTAMP, 'other-issuer@example.com', 'hash', '', '', '')"
            ),
            {"id": str(other_user_id)},
        )
        for computer_key, credential_key, owner_key, token, suffix in (
            (
                personal_computer_id,
                personal_credential_id,
                user_id,
                "personal-token-hash",
                "personal",
            ),
            (
                transferred_computer_id,
                transferred_credential_id,
                other_user_id,
                "transferred-token-hash",
                "transferred",
            ),
        ):
            await connection.execute(
                text(
                    "INSERT INTO computers "
                    "(id, created_at, name, registered_by_user_id, os, architecture, runtime, "
                    " disk_bytes, reserved_disk, enabled, online, accepting_work, "
                    " capacity_revision, default_isolation, network_enabled, internet_only) "
                    "VALUES (:id, CURRENT_TIMESTAMP, :name, :user, 'linux', 'amd64', "
                    " 'oci', 4096, 0, TRUE, FALSE, TRUE, -1, 'vm', FALSE, TRUE)"
                ),
                {"id": str(computer_key), "user": str(user_id), "name": suffix},
            )
            await connection.execute(
                text(
                    "INSERT INTO computer_ownerships "
                    "(id, created_at, computer_id, user_id, company_id) "
                    "VALUES (:id, CURRENT_TIMESTAMP, :computer, :owner, NULL)"
                ),
                {
                    "id": str(uuid4()),
                    "computer": str(computer_key),
                    "owner": str(owner_key),
                },
            )
            await connection.execute(
                text(
                    "INSERT INTO agent_credentials "
                    "(id, created_at, computer_id, token_hash) "
                    "VALUES (:id, CURRENT_TIMESTAMP, :computer, :token)"
                ),
                {
                    "id": str(credential_key),
                    "computer": str(computer_key),
                    "token": token,
                },
            )
    await anyio.to_thread.run_sync(command.upgrade, alembic_config, "head")
    async with migration_database.engine.connect() as connection:
        issuer = await connection.scalar(
            text("SELECT created_by_user_id FROM agent_credentials WHERE id = :id"),
            {"id": str(credential_id)},
        )
        company_issuer = await connection.scalar(
            text("SELECT created_by_user_id FROM agent_credentials WHERE id = :id"),
            {"id": str(company_credential_id)},
        )
        personal_issuer = await connection.scalar(
            text("SELECT created_by_user_id FROM agent_credentials WHERE id = :id"),
            {"id": str(personal_credential_id)},
        )
        transferred_issuer = await connection.scalar(
            text("SELECT created_by_user_id FROM agent_credentials WHERE id = :id"),
            {"id": str(transferred_credential_id)},
        )
    assert str(issuer) == str(user_id)
    assert company_issuer is None
    assert str(personal_issuer) == str(user_id)
    assert transferred_issuer is None
