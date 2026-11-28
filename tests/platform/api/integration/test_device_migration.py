"""A forward upgrade retires old Power Cell connections without losing history."""

from datetime import UTC, datetime
from uuid import uuid4

import anyio
import pytest
from alembic import command
from sqlalchemy import JSON, Boolean, DateTime, String, Uuid, column, inspect, select, table

from throng_api.controller import run_once
from throng_api.models import Computer, ComputerOwnership

pytestmark = pytest.mark.anyio


@pytest.mark.parametrize("settings", [{"controller_enabled": False}], indirect=True)
@pytest.mark.parametrize("revision", ["0027", "0028", "0029"])
async def test_old_connection_is_retired_with_history(
    revision, alembic_config, app, computer, agent_api
):
    """Upgrade old devices from each deployed schema and preserve their computer IDs.

    The real credential and pool binding must be retired during the migration
    before the API can serve new UUID-keyed connections. Retire the column
    that tracked the abandoned transfer along with its device key.
    """
    identifier = computer["id"]
    async with app.state.db.write() as session:
        row = await session.get(Computer, identifier)
        row.runtime = "powercell-ubuntu-arm64-v1"
        row.connected_user_id = row.registered_by_user_id
    assert (await agent_api.get("/agent/v1/session")).status_code == 200

    await anyio.to_thread.run_sync(command.downgrade, alembic_config, revision)
    await anyio.to_thread.run_sync(command.upgrade, alembic_config, "head")

    assert (await agent_api.get("/agent/v1/session")).status_code == 401
    async with app.state.db.engine.connect() as connection:
        columns = await connection.run_sync(
            lambda sync: inspect(sync).get_columns("agent_credentials")
        )
        assert "pending_connected_user_id" not in {column["name"] for column in columns}
    async with app.state.db.read() as session:
        row = await session.get(Computer, identifier)
        assert row is not None
        assert row.connected_user_id is None
        assert not row.enabled
        assert row.cpu_millis > 0
        owner = await session.scalar(
            select(ComputerOwnership).where(ComputerOwnership.computer_id == identifier)
        )
        assert owner is None


@pytest.mark.parametrize("settings", [{"controller_enabled": False}], indirect=True)
async def test_upgrade_preserves_delivered_work_for_a_current_generic_key(
    alembic_config, app, agent_api, provisioning_isolate
):
    """Keep receipts usable for delivered work from the active session at upgrade.

    After the upgrade the same generic agent can open a new session and still
    confirm the result delivered to its earlier session.
    """
    await run_once(app)
    claimed = await agent_api.post("/agent/v1/tasks/claim", json={"wait_seconds": 0, "limit": 1})
    assert claimed.status_code == 200, claimed.text
    (task,) = claimed.json()["tasks"]
    assert task["isolate_id"] == provisioning_isolate["id"]
    path = f"/agent/v1/tasks/{task['id']}"
    completed = await agent_api.post(path + "/complete", json={})
    assert completed.status_code == 200, completed.text
    await anyio.to_thread.run_sync(command.downgrade, alembic_config, "0029")
    await anyio.to_thread.run_sync(command.upgrade, alembic_config, "head")
    restarted = await agent_api.post(
        "/agent/v1/session",
        headers={"Idempotency-Key": str(uuid4())},
        json={"clean_start": True, "previous_session_id": task["session_id"]},
    )
    assert restarted.status_code == 200, restarted.text
    receipt = await agent_api.post(path + "/receipt", json={})
    assert receipt.status_code == 200, receipt.text
    assert receipt.json() == {"accepted": True, "active": False, "task_status": "completed"}


@pytest.mark.parametrize("settings", [{"controller_enabled": False}], indirect=True)
async def test_intermediate_upgrade_can_read_back_migrated_installation_ids(
    alembic_config, app, user
):
    """A deploy from 0027 passes through 0028 with typed, joinable UUIDs.

    Seed the pending registration using the old schema's UUID encoder and
    read the migrated device and its account through typed lookups.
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
    now = datetime.now(UTC)
    async with app.state.db.write() as session:
        await session.execute(
            enrollment.insert().values(
                id=attempt,
                actor_id=user["id"],
                installation_id=installation,
                request={},
                created_at=now,
                expires_at=now,
                acme_secret="fixture",
                challenge_token="fixture",
                order_created=False,
            )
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
    await anyio.to_thread.run_sync(command.upgrade, alembic_config, "head")
