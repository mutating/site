"""A forward upgrade retires old Power Cell connections without losing history."""

from datetime import UTC, datetime
from hashlib import sha256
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
from sqlalchemy.engine import Engine
from sqlalchemy.exc import DBAPIError

from tests.platform.api.e2e.powercell.conftest import connect_device
from throng_api.controller import run_once
from throng_api.models import (
    Computer,
    ComputerOwnership,
    ComputerResourceChange,
)

pytestmark = pytest.mark.anyio


@pytest.mark.parametrize("settings", [{"controller_enabled": False}], indirect=True)
async def test_connection_upgrade_preserves_deleted_uuid_revision(alembic_config, app, api):
    """A UUID deleted by 0030 keeps its revision when the new state table replaces tombstones."""
    await anyio.to_thread.run_sync(command.downgrade, alembic_config, "0030")
    computer = str(uuid4())
    legacy = table(
        "deleted_computer_connections",
        column("computer_id", Uuid(as_uuid=False)),
        column("revision"),
    )
    async with app.state.db.write() as session:
        await session.execute(legacy.insert().values(computer_id=computer, revision=7))
    await anyio.to_thread.run_sync(command.upgrade, alembic_config, "head")
    reply = await api.get(f"/v1/computers/{computer}/connection")
    assert reply.status_code == 200, reply.text
    assert reply.json()["revision"] == 7
    async with app.state.db.engine.connect() as connection:
        tables = await connection.run_sync(lambda sync: inspect(sync).get_table_names())
    assert "deleted_computer_connections" not in tables
    assert "cancelled_connection_attempts" not in tables


@pytest.mark.parametrize("settings", [{"controller_enabled": False}], indirect=True)
@pytest.mark.parametrize(
    ("legacy_state", "retired_revision"),
    [("bound", 2), ("pool_removed", 2), ("rotated", 3), ("detached", 2)],
)
async def test_upgrade_retires_v2_keys_and_keeps_v3_bindings(
    alembic_config, app, api, agent_api, client, clock, other_api, legacy_state, retired_revision
):
    """Retire every v2 registration, retain its history and reuse its UUID.

    The 0031 rows model an original credential, an unpooled account binding,
    a v2 credential rotated with neither request marker, and a prior unbind.
    A generic agent and an unrelated v3 binding keep their live sessions.
    An unexpired diagnostic remains with the original pool during retirement.
    """
    legacy, current = [await connect_device(api, uuid4()) for _ in range(2)]
    legacy_id = legacy.binding["computer_id"]
    old_key = {"Authorization": f"Bearer {legacy.binding['credential']}"}
    new_key = {"Authorization": f"Bearer {current.binding['credential']}"}
    sessions = []
    for key in (old_key, new_key):
        started = await client.post(
            "/agent/v1/session",
            headers={**key, "Idempotency-Key": str(uuid4())},
            json={"clean_start": True},
        )
        assert started.status_code == 200, started.text
        sessions.append(started.json()["session_id"])
    generic_session = (await agent_api.get("/agent/v1/session")).json()["session_id"]
    diagnostic_id = str(uuid4())
    record = {"id": diagnostic_id, "created": clock.now.isoformat(), "message": "v2 report"}
    uploaded = await client.put(
        f"/agent/v1/diagnostics/{diagnostic_id}", headers=old_key, json=record
    )
    assert uploaded.status_code == 200, uploaded.text
    diagnostic = f"/v1/computers/{legacy_id}/diagnostics/{diagnostic_id}"
    if legacy_state == "pool_removed":
        owners = (await api.get("/v1/computer-ownerships")).json()
        owner = next(row for row in owners if row["computer_id"] == legacy_id)
        removed = await api.delete(f"/v1/computer-ownerships/{owner['id']}")
        assert removed.status_code == 204, removed.text
        assert (await api.get(legacy.path)).json()["connected"]
    elif legacy_state == "detached":
        removed = await client.post(
            "/agent/v1/unbind",
            headers={**old_key, "Idempotency-Key": str(uuid4())},
            json={"cleanup_confirmed": True},
        )
        assert removed.status_code == 200, removed.text
    await anyio.to_thread.run_sync(command.downgrade, alembic_config, "0031")
    computers = table(
        "computers",
        column("id", Uuid(as_uuid=False)),
        column("connection_revision"),
        column("pool_revoked_credential_hash"),
    )
    credentials = table(
        "agent_credentials",
        column("computer_id", Uuid(as_uuid=False)),
        column("token_hash"),
        column("connection_request_revision"),
    )
    async with app.state.db.write() as session:
        legacy_values = {"pool_revoked_credential_hash": None}
        if legacy_state == "pool_removed":
            legacy_values["pool_revoked_credential_hash"] = sha256(
                legacy.binding["credential"].encode()
            ).hexdigest()
        elif legacy_state == "rotated":
            rotated_key = f"agt_{uuid4().hex}"
            old_key = {"Authorization": f"Bearer {rotated_key}"}
            legacy_values["connection_revision"] = 2
            await session.execute(
                credentials.update()
                .where(credentials.c.computer_id == legacy_id)
                .values(token_hash=sha256(rotated_key.encode()).hexdigest())
            )
        elif legacy_state == "bound":
            await session.execute(
                credentials.update()
                .where(credentials.c.computer_id == legacy_id)
                .values(connection_request_revision=0)
            )
        await session.execute(
            computers.update().where(computers.c.id == legacy_id).values(**legacy_values)
        )
    await anyio.to_thread.run_sync(command.upgrade, alembic_config, "head")

    assert (await client.get("/agent/v1/session", headers=old_key)).status_code == 401
    still_connected = await client.get("/agent/v1/session", headers=new_key)
    assert still_connected.status_code == 200, still_connected.text
    assert still_connected.json()["session_id"] == sessions[1]
    assert (await agent_api.get("/agent/v1/session")).json()["session_id"] == generic_session
    async with app.state.db.read() as session:
        computer = await session.get(Computer, legacy_id)
        assert computer.session_id is None
        assert not computer.online
        assert computer.deleted_at is not None
        assert computer.registered_by_user_id is None
        assert not computer.resources
        assert await session.scalar(
            select(ComputerResourceChange.id)
            .where(
                ComputerResourceChange.computer_id == legacy_id,
                ComputerResourceChange.reason == "computer_deleted",
            )
            .limit(1)
        )
    state = await api.get(legacy.path)
    assert state.json() == {"revision": retired_revision, "connected": False}
    archived = await api.get(diagnostic)
    assert archived.status_code == 200, archived.text
    assert archived.json() == record
    assert (await other_api.get(diagnostic)).status_code == 404
    if legacy_state == "rotated":
        await anyio.to_thread.run_sync(command.downgrade, alembic_config, "0031")
        await anyio.to_thread.run_sync(command.upgrade, alembic_config, "head")
        assert (await api.get(diagnostic)).json() == record
    rebound = await connect_device(api, legacy_id, revision=state.json()["revision"])
    assert rebound.binding["computer_id"] == legacy_id
    assert (await api.delete(f"/v1/computers/{legacy_id}")).status_code == 204
    assert (await api.get(diagnostic)).status_code == 404


@pytest.mark.parametrize("settings", [{"controller_enabled": False}], indirect=True)
@pytest.mark.parametrize(
    ("revision", "target", "statement_prefix"),
    [
        ("0027", "head", "DROP TABLE device_certificates"),
        ("0028", "head", "CREATE TABLE _alembic_tmp_agent_enrollments"),
        ("0029", "head", "CREATE TABLE _alembic_tmp_computers"),
        ("0030", "head", "CREATE INDEX ix_cancelled_connection_attempts_expires_at"),
        ("0031", "head", "CREATE TABLE computer_connections"),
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
    the new columns and index in 0031, and the revision table in 0032.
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
                    "cancelled_connection_attempts",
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

    with pytest.raises(CommandError, match="pre-0031 backup"):
        await anyio.to_thread.run_sync(command.downgrade, alembic_config, "0030")

    async with app.state.db.read() as session:
        revision = await session.scalar(text("SELECT version_num FROM alembic_version"))
        assert revision in ("0031", "0032")
        retired = await session.scalar(select(Computer.deleted_at).where(Computer.id == identifier))
        assert retired is not None


@pytest.mark.parametrize("settings", [{"controller_enabled": False}], indirect=True)
async def test_connection_downgrade_locks_writers_before_checking_retirement(
    alembic_config, migration_database, pause_migration, clock
):
    """A writer must not add a dated cancellation after the downgrade's data check."""
    await anyio.to_thread.run_sync(command.downgrade, alembic_config, "0031")
    cancelled = table(
        "cancelled_connection_attempts",
        column("computer_id", Uuid(as_uuid=False)),
        column("revision"),
        column("credential_hash"),
        column("expires_at", DateTime(timezone=True)),
    )
    async with migration_database.engine.connect() as connection:
        if connection.dialect.name == "sqlite":
            await connection.exec_driver_sql("PRAGMA busy_timeout = 0")
        else:
            await connection.exec_driver_sql("SET LOCAL lock_timeout = '100ms'")
        async with pause_migration(
            command.downgrade,
            alembic_config,
            "0030",
            "after_cursor_execute",
            "cancelled_connection_attempts.expires_at IS NOT NULL",
        ):
            try:
                with pytest.raises(DBAPIError, match="database is locked|lock timeout"):
                    await connection.execute(
                        cancelled.insert().values(
                            computer_id=str(uuid4()),
                            revision=0,
                            credential_hash="a" * 64,
                            expires_at=clock.now,
                        )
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
    Resource snapshots remain in the audit ledger. Diagnostic links continue
    to be available to the original pool even if a client tries to reuse the
    historical server-assigned identifier for a new connection.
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
    original = await api.get(diagnostic)
    assert original.status_code == 200, original.text
    assert original.json() == record
    assert (await other_api.get(diagnostic)).status_code == 404
    connection = f"/v1/computers/{identifier}/connection"
    cancellation = await api.request(
        "DELETE", connection, json={"protocol_version": 3, "expected_revision": 1}
    )
    assert (await api.get(diagnostic)).json() == record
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
