"""Agent release floors across sessions, work admission, and long polling."""

import json
from contextlib import asynccontextmanager
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from tests.platform.api.e2e.conftest import EMPTY_CATALOG, publish_floor
from throng_api import agents, execution
from throng_api.controller import run_once
from throng_api.models import AgentTask, Command, Computer, Isolate

pytestmark = pytest.mark.anyio


def publish_after(monkeypatch, manifest, owner, name, level):
    """Change the catalog while the request is waiting for an asynchronous operation."""
    original = getattr(owner, name)

    async def publish(*args, **kwargs):
        result = await original(*args, **kwargs)
        publish_floor(manifest, level)
        return result

    monkeypatch.setattr(owner, name, publish)


@pytest.mark.parametrize("settings", [{"controller_enabled": False}], indirect=True)
@pytest.mark.parametrize("claim_policy_task", ["create"], indirect=True)
async def test_release_floor_fences_active_and_unversioned_agents(
    agent_api, claim_policy_task, manifest
):
    """Block old sessions on real requests without starving active receipts."""
    manifest.unlink()
    url = "/agent/v1/tasks/claim"
    current = {"X-Compute-Version": "1.0.11-linux-stable"}
    old = {"X-Compute-Version": "1.0.9-linux-stable"}
    response = await agent_api.post(url, headers=current, json={"wait_seconds": 0})
    assert response.headers["X-Compute-Update"] == "unavailable"
    assert response.json()["tasks"] == []
    manifest.write_text(EMPTY_CATALOG)
    response = await agent_api.get("/agent/v1/session")
    assert response.status_code == 200 and "X-Compute-Update" not in response.headers
    row = {
        "minimum": "0.0.0-linux-stable",
        "latest": "1.0.12-linux-stable",
        "emergency": "0.0.0-linux-stable",
    }
    manifest.write_text(json.dumps({"build": 123, "releases": {"linux-stable": row}}))
    assert "X-Compute-Update" not in (await agent_api.get("/agent/v1/session")).headers
    row.update(minimum="1.0.10-linux-stable")
    manifest.write_text(json.dumps({"build": 123, "releases": {"linux-stable": row}}))
    response = await agent_api.post(url, headers=current, json={"wait_seconds": 0})
    assert (
        response.status_code == 200 and response.json()["tasks"][0]["id"] == claim_policy_task["id"]
    )
    assert response.headers["X-Compute-Update"] == "build-123"
    for headers in (
        old,
        {},
        {"X-Compute-Version": "broken"},
        {"X-Compute-Version": "1.0.11-other"},
    ):
        response = await agent_api.post("/agent/v1/session", headers=headers, json={})
        assert response.status_code == (426 if headers else 403)
        assert response.headers["X-Compute-Update"] == "critical"
    response = await agent_api.post(url, headers=old, json={"wait_seconds": 0})
    assert response.status_code == 200 and response.json()["tasks"] == []
    task = "/agent/v1/tasks/" + claim_policy_task["id"]
    assert (await agent_api.get(task, headers=old)).status_code == 426
    response = await agent_api.post("/agent/v1/heartbeat", headers=old)
    assert response.status_code == 200 and response.headers["X-Compute-Update"] == "critical"
    row.update(emergency="1.0.3-linux-stable")
    manifest.write_text(json.dumps({"build": 123, "releases": {"linux-stable": row}}))
    response = await agent_api.post(
        url,
        headers={"X-Compute-Version": "1.0.2-linux-stable"},
        json={"wait_seconds": 0},
    )
    assert response.status_code == 426 and response.json() == {
        "code": "session_expired",
        "severity": "emergency",
    }


@pytest.mark.parametrize("settings", [{"controller_enabled": False}], indirect=True)
@pytest.mark.parametrize("accepting", [None, True, False])
async def test_release_floor_recovers_after_catalog_outage(
    app, agent, agent_api, provisioning_isolate, capacity_report, manifest, accepting
):
    """A v1 agent can resume work with heartbeats alone once the catalog returns."""
    manifest.unlink()
    if accepting is not None:
        response = await agent_api.post(
            "/agent/v1/capacity",
            headers={"Idempotency-Key": str(uuid4())},
            json={**capacity_report, "accepting_work": accepting},
        )
        assert response.status_code == 200
    for available in (False, True):
        if available:
            manifest.write_text(EMPTY_CATALOG)
        response = await agent_api.post("/agent/v1/heartbeat")
        assert response.status_code == 200
        await run_once(app)
        async with app.state.db.read() as session:
            isolate = await session.get(Isolate, provisioning_isolate["id"])
            ready = available and accepting is not False
            assert isolate.computer_id == (agent["computer"]["id"] if ready else None)


@pytest.mark.parametrize("settings", [{"controller_enabled": False}], indirect=True)
async def test_release_floor_stops_reservation_before_heartbeat(
    app, agent, agent_api, provisioning_isolate, manifest
):
    """A release published between agent requests must stop scheduling immediately."""
    publish_floor(manifest, "critical")
    await run_once(app)
    async with app.state.db.read() as session:
        assert (await session.get(Isolate, provisioning_isolate["id"])).computer_id is None
    # The upgraded process retries the original handshake after losing the response.
    replay = await agent_api.post(
        "/agent/v1/session",
        headers={"Idempotency-Key": agent["key"], "X-Compute-Version": "1.1.0-linux"},
        json=agent["handshake"],
    )
    assert (
        replay.status_code == 200 and replay.json()["session_id"] == agent["session"]["session_id"]
    )
    await run_once(app)
    async with app.state.db.read() as session:
        assigned = await session.get(Isolate, provisioning_isolate["id"])
        assert assigned.computer_id == agent["computer"]["id"]


@pytest.mark.parametrize("settings", [{"controller_enabled": False}], indirect=True)
@pytest.mark.parametrize("event", ["reserve", "disconnect", "delivered", "outage"])
async def test_update_requeues_only_undelivered_creates(
    app, agent, agent_api, provisioning_isolate, manifest, monkeypatch, event
):
    """Keep the original deadline and never reassign work a worker may have started."""
    if event == "reserve":
        publish_after(monkeypatch, manifest, execution, "change_resource", "critical")
    await run_once(app)
    if event == "delivered":
        response = await agent_api.post("/agent/v1/tasks/claim", json={"wait_seconds": 0})
        assert len(response.json()["tasks"]) == 1
    if event != "reserve":
        publish_floor(manifest, "unavailable" if event == "outage" else "critical")
    if event == "disconnect":
        response = await agent_api.post(
            "/agent/v1/disconnect",
            headers={"Idempotency-Key": str(uuid4())},
            json={"reason": "agent_quit", "cleanup_confirmed": True},
        )
        assert response.status_code == 200
    await run_once(app)
    async with app.state.db.read() as session:
        isolate = await session.get(Isolate, provisioning_isolate["id"])
        assert isolate.status == "provisioning"
        retained = event in {"delivered", "outage"}
        assert isolate.reserved is retained
        computer = await session.get(Computer, agent["computer"]["id"])
        assert isolate.computer_id == (computer.id if retained else None)
        assert bool(computer.reserved_disk) is retained
        assert bool(computer.reserved_cpu) is retained
        assert bool(computer.reserved_memory) is retained
        deadline = isolate.provisioning_deadline
    if event == "reserve":
        response = await agent_api.post(
            "/agent/v1/session",
            headers={"Idempotency-Key": agent["key"], "X-Compute-Version": "1.1.0-linux"},
            json=agent["handshake"],
        )
        assert response.status_code == 200
        await run_once(app)
        async with app.state.db.read() as session:
            task = (
                await session.scalars(select(AgentTask).where(AgentTask.status == "pending"))
            ).one()
            assert task.isolate_id == isolate.id and task.deadline == deadline


@pytest.fixture
async def optional_update(agent, agent_api, manifest):
    """Enroll an older agent that is still allowed to accept new work."""
    agent_api.headers["X-Compute-Version"] = "1.0.0-linux"
    response = await agent_api.post(
        "/agent/v1/session", headers={"Idempotency-Key": agent["key"]}, json=agent["handshake"]
    )
    assert response.status_code == 200
    row = {"minimum": "0.0.0-linux", "emergency": "0.0.0-linux", "latest": "1.0.1-linux"}
    manifest.write_text(json.dumps({"build": 123, "releases": {"linux": row}}))
    return row["latest"]


@pytest.mark.parametrize("settings", [{"controller_enabled": False}], indirect=True)
@pytest.mark.parametrize(
    "drain, outage",
    [(action, False) for action in ("capacity", "disconnect", "session", "expiry")]
    + [("disconnect", True), ("expiry", True)],
)
async def test_optional_update_returns_unclaimed_work_only_when_draining(
    app,
    agent,
    agent_api,
    provisioning_isolate,
    capacity_report,
    optional_update,
    drain,
    outage,
    clock,
    manifest,
):
    """Keep unclaimed work on the agent until it drains, preserving the original deadline."""
    await run_once(app)
    await run_once(app)
    async with app.state.db.read() as session:
        isolate = await session.get(Isolate, provisioning_isolate["id"])
        assert isolate.reserved and isolate.retry_allowed
        deadline = isolate.provisioning_deadline
        computer = await session.get(Computer, agent["computer"]["id"])
    if outage:
        catalog = manifest.read_bytes()
        manifest.unlink()
    if drain == "expiry":
        clock.now = computer.lease_expires_at
    else:
        if drain == "session":
            agent_api.headers["X-Compute-Version"] = optional_update
        payload = {
            "capacity": {**capacity_report, "accepting_work": False},
            "disconnect": {"reason": "agent_quit", "cleanup_confirmed": True},
            "session": {**agent["handshake"], "previous_session_id": computer.session_id},
        }[drain]
        response = await agent_api.post(
            f"/agent/v1/{drain}", headers={"Idempotency-Key": str(uuid4())}, json=payload
        )
        assert response.status_code == 200
    if drain != "session":  # The replacement session can immediately accept the requeued task.
        await run_once(app)
    async with app.state.db.read() as session:
        isolate = await session.get(Isolate, provisioning_isolate["id"])
        assert isolate.status == "provisioning" and isolate.provisioning_deadline == deadline
        assert not isolate.reserved and isolate.computer_id is None
    if outage:
        manifest.write_bytes(catalog)
        response = await agent_api.post(
            "/agent/v1/session",
            headers={"Idempotency-Key": str(uuid4()), "X-Compute-Version": optional_update},
            json={**agent["handshake"], "previous_session_id": computer.session_id},
        )
        assert response.status_code == 200
        await run_once(app)
        async with app.state.db.read() as session:
            task = (
                await session.scalars(select(AgentTask).where(AgentTask.status == "pending"))
            ).one()
            assert task.isolate_id == isolate.id and task.deadline == deadline


@pytest.mark.parametrize("settings", [{"controller_enabled": False}], indirect=True)
@pytest.mark.parametrize("isolate_payload", [{"retry_allowed": False}], indirect=True)
@pytest.mark.parametrize("event", ["emergency", "expiry", "delivered"])
async def test_update_respects_no_retry_when_withdrawing_pending_create(
    app, agent, agent_api, provisioning_isolate, manifest, optional_update, event, clock
):
    """Fail withdrawn creates without retry and retain capacity only after delivery."""
    await run_once(app)
    if event == "emergency":
        publish_floor(manifest, "emergency")
    else:
        if event == "delivered":
            response = await agent_api.post("/agent/v1/tasks/claim", json={"wait_seconds": 0})
            assert len(response.json()["tasks"]) == 1
        async with app.state.db.read() as session:
            clock.now = (await session.get(Computer, agent["computer"]["id"])).lease_expires_at
    await run_once(app)
    async with app.state.db.read() as session:
        isolate = await session.get(Isolate, provisioning_isolate["id"])
        reason = "agent_update_required" if event == "emergency" else "agent_lease_expired"
        assert isolate.status == "failed" and isolate.error == reason
        # Quarantine capacity only when a VM may exist on the disconnected worker.
        assert isolate.reserved is (event == "delivered")
        computer = await session.get(Computer, agent["computer"]["id"])
        assert bool(computer.reserved_disk) is isolate.reserved


async def check_waiting_request(app, manifest, monkeypatch, send, path, **kwargs):
    """Publish the new floor when the request actually enters its write transaction."""
    opening = path == "/agent/v1/session"
    level = "critical" if opening else "emergency"
    db = app.state.db
    write = db.write

    @asynccontextmanager
    async def publish():
        async with write() as session:
            publish_floor(manifest, level)
            yield session

    monkeypatch.setattr(db, "write", publish)
    response = await send(path, **kwargs)
    assert response.status_code == (403 if opening else 426)
    assert response.headers["X-Compute-Update"] == level
    assert response.json()["code"] == ("update_required" if opening else "session_expired")


@pytest.mark.parametrize("settings", [{"controller_enabled": False}], indirect=True)
@pytest.mark.parametrize(
    "action", ["session", "heartbeat", "unbind", "benchmark-results", "diagnostics"]
)
async def test_release_floor_changes_while_request_waits(
    app, agent_api, agent, manifest, monkeypatch, action
):
    """A request waiting for the writer must respect a newly published floor."""
    path = f"/agent/v1/{action}"
    send = agent_api.post
    kwargs = {}
    if action == "session":
        kwargs = {"headers": {"Idempotency-Key": agent["key"]}, "json": agent["handshake"]}
    elif action == "unbind":
        kwargs = {"headers": {"Idempotency-Key": str(uuid4())}, "json": {"cleanup_confirmed": True}}
    elif action == "benchmark-results":
        send = agent_api.put
        kwargs = {
            "json": {
                "benchmarker_version": "1.2.3",
                "results": [{"benchmark_name": "single_core", "number": 1}],
            }
        }
    elif action == "diagnostics":
        send = agent_api.put
        identifier = str(uuid4())
        path += "/" + identifier
        kwargs = {
            "json": {
                "id": identifier,
                "created": app.state.clock().isoformat(),
                "message": "worker diagnostic",
            }
        }
    await check_waiting_request(app, manifest, monkeypatch, send, path, **kwargs)


@pytest.mark.parametrize("settings", [{"controller_enabled": False}], indirect=True)
@pytest.mark.parametrize("claim_policy_task", ["run"], indirect=True)
@pytest.mark.parametrize("action", ["ack", "complete", "upload"])
async def test_release_floor_changes_while_task_waits(
    app, agent_api, claim_policy_task, manifest, monkeypatch, action
):
    """Recheck the release floor even when the agent already acknowledged the task."""
    task = f"/agent/v1/tasks/{claim_policy_task['id']}"
    assert (await agent_api.post(task + "/ack")).status_code == 200
    send, path, kwargs = agent_api.post, f"{task}/{action}", {}
    if action == "complete":
        kwargs = {"json": {"returncode": 0, "stdout": "done"}}
    elif action == "upload":
        send, path, kwargs = agent_api.put, task + "/artifacts/stdout", {"content": b"done"}
    await check_waiting_request(app, manifest, monkeypatch, send, path, **kwargs)


@pytest.mark.parametrize("settings", [{"controller_enabled": False}], indirect=True)
@pytest.mark.parametrize("channel", ["linux", "other"])
async def test_release_floor_changes_during_legacy_poll(agent_api, manifest, monkeypatch, channel):
    """Enforce the new emergency floor only on the enrolled system."""
    rows = {"linux": {"minimum": "0.0.0-linux", "emergency": "0.0.0-linux"}}
    manifest.write_text(json.dumps({"releases": rows}))

    async def publish(delay):
        rows[channel] = {"minimum": f"1.0.1-{channel}", "emergency": f"1.0.1-{channel}"}
        manifest.write_text(json.dumps({"releases": rows}))
        await original_sleep(delay)

    original_sleep = agents.asyncio.sleep
    monkeypatch.setattr(agents, "asyncio", SimpleNamespace(sleep=publish))
    response = await agent_api.post("/agent/v1/tasks/claim", json={"wait_seconds": 1})
    if channel == "linux":
        assert response.status_code == 426 and response.json()["code"] == "session_expired"
    else:
        assert response.status_code == 200 and "X-Compute-Update" not in response.headers


async def test_release_floor_rejects_only_new_commands_on_an_old_session(api, isolate, manifest):
    """The original command receipt survives while a new request is rejected."""
    url = f"/v1/isolates/{isolate['id']}/commands"
    key = {"Idempotency-Key": str(uuid4())}
    payload = {"command": "echo hello"}
    first = await api.post(url, headers=key, json=payload)
    assert first.status_code == 202
    publish_floor(manifest, "critical")
    replay = await api.post(url, headers=key, json=payload)
    assert replay.status_code == 202 and replay.json()["id"] == first.json()["id"]
    new = await api.post(url, headers={"Idempotency-Key": str(uuid4())}, json=payload)
    assert new.status_code == 409 and "not accepting work" in new.text


async def test_release_floor_rejects_new_snapshot_before_next_heartbeat(api, isolate, manifest):
    """A snapshot must not be stranded on an isolate awaiting an agent upgrade."""
    publish_floor(manifest, "critical")
    response = await api.post(
        f"/v1/isolates/{isolate['id']}/snapshots", headers={"Idempotency-Key": str(uuid4())}
    )
    assert response.status_code == 409 and "not accepting work" in response.text


@pytest.mark.parametrize("settings", [{"controller_enabled": False}], indirect=True)
@pytest.mark.parametrize("hook", ["replay", "clean_start"])
@pytest.mark.parametrize("level", ["critical", "emergency", "unavailable"])
async def test_release_floor_changes_during_handshake(
    app, agent_api, agent, manifest, monkeypatch, hook, level
):
    """Leave the existing session intact if the release changes during a handshake."""
    publish_after(monkeypatch, manifest, agents, hook, level)
    body, key = agent["handshake"], agent["key"]
    current = agent["session"]["session_id"]
    if hook == "clean_start":
        body, key = {**body, "previous_session_id": current}, str(uuid4())
    response = await agent_api.post(
        "/agent/v1/session",
        headers={"Idempotency-Key": key, "X-Compute-Version": "1.0.0-linux"},
        json=body,
    )
    assert response.status_code == (503 if level == "unavailable" else 426)
    assert response.headers["X-Compute-Update"] == level
    async with app.state.db.read() as session:
        assert (await session.get(Computer, agent["computer"]["id"])).session_id == current


@pytest.mark.parametrize("settings", [{"controller_enabled": False}], indirect=True)
async def test_release_floor_changes_during_empty_claim(agent_api, manifest, monkeypatch):
    """Stop an outdated agent even when its poll would return no tasks."""
    publish_after(monkeypatch, manifest, AsyncSession, "scalar", "emergency")
    response = await agent_api.post("/agent/v1/tasks/claim", json={"wait_seconds": 0})
    assert response.status_code == 426 and response.json()["code"] == "session_expired"


@pytest.mark.parametrize("action", ["get", "ack", "started"])
@pytest.mark.parametrize("level", ["critical", "emergency", "unavailable"])
async def test_release_floor_changes_during_task_admission(
    app, agent_api, run_task, manifest, monkeypatch, action, level
):
    """Recheck the release before admission and leave rejected work unaccepted."""
    hook = "await_github_assignment" if action == "started" else "task_reservation"
    publish_after(monkeypatch, manifest, agents, hook, level)
    url = "/agent/v1/tasks/" + run_task["id"]
    response = (
        await agent_api.get(url) if action == "get" else await agent_api.post(f"{url}/{action}")
    )
    assert response.headers["X-Compute-Update"] == level
    expected = {"unavailable": 503, "emergency": 426, "critical": 426 if action == "get" else 409}
    assert response.status_code == expected[level]
    async with app.state.db.read() as session:
        task = await session.get(AgentTask, run_task["id"])
        assert task.status == "dispatched" and task.accepted_at is None


@pytest.mark.parametrize("settings", [{"controller_enabled": False}], indirect=True)
@pytest.mark.parametrize("level", ["critical", "emergency", "unavailable"])
async def test_release_floor_changes_during_delivery(
    app, agent_api, provisioning_isolate, manifest, monkeypatch, level
):
    """Keep a prepared task pending if the agent becomes ineligible before delivery."""
    await run_once(app)
    publish_after(monkeypatch, manifest, agents, "delivery_payload", level)
    response = await agent_api.post("/agent/v1/tasks/claim", json={"wait_seconds": 0})
    assert response.headers["X-Compute-Update"] == level
    if level == "emergency":
        assert response.status_code == 426
    else:
        assert response.status_code == 200 and response.json()["tasks"] == []
    async with app.state.db.read() as session:
        tasks = await session.scalars(
            select(AgentTask).where(AgentTask.isolate_id == provisioning_isolate["id"])
        )
        task = tasks.one()
        assert task.status == "pending" and task.delivered_at is None


@pytest.mark.parametrize("settings", [{"controller_enabled": False}], indirect=True)
@pytest.mark.parametrize("claim_policy_task", ["create"], indirect=True)
@pytest.mark.parametrize("action", ["commands", "snapshots", "dispatch"])
async def test_release_floor_changes_during_queue_check(
    app, api, agent_api, claim_policy_task, manifest, monkeypatch, action
):
    """Enforce a new minimum during command submission and queue dispatch."""
    task = claim_policy_task
    assert (
        await agent_api.post(f"/agent/v1/tasks/{task['id']}/complete", json={})
    ).status_code == 200
    url = f"/v1/isolates/{task['isolate_id']}/"
    headers = {"Idempotency-Key": str(uuid4())}
    body = {"command": "echo hello"} if action != "snapshots" else None
    if action == "dispatch":
        response = await api.post(url + "commands", headers=headers, json=body)
        assert response.status_code == 202
        scalar = AsyncSession.scalar

        async def publish(*args, **kwargs):
            result = await scalar(*args, **kwargs)
            if isinstance(result, Command):
                publish_floor(manifest, "critical")
            return result

        monkeypatch.setattr(AsyncSession, "scalar", publish)
        await run_once(app)
        async with app.state.db.read() as session:
            command = await session.get(Command, response.json()["id"])
            assert manifest.read_text() != EMPTY_CATALOG and command.status == "queued"
    else:
        publish_after(monkeypatch, manifest, AsyncSession, "flush", "critical")
        response = await api.post(url + action, headers=headers, json=body)
        assert response.status_code == 409 and "not accepting work" in response.text


@pytest.mark.parametrize("action", ["commands", "snapshots"])
async def test_release_floor_outage_allows_retry_on_ready_isolates(api, isolate, manifest, action):
    """Reuse the same request key after the catalog becomes readable again."""
    manifest.unlink()
    key = {"Idempotency-Key": str(uuid4())}
    url = f"/v1/isolates/{isolate['id']}/{action}"
    body = {"command": "echo hello"} if action == "commands" else None
    assert (await api.post(url, headers=key, json=body)).status_code == 503
    manifest.write_text(EMPTY_CATALOG)
    assert (await api.post(url, headers=key, json=body)).status_code == 202


async def test_release_floor_outage_before_ack_is_retryable(agent_api, run_task, manifest):
    """A missed catalog read after dispatch must not permanently fail the task."""
    manifest.unlink()
    url = "/agent/v1/tasks/" + run_task["id"]
    responses = [
        await agent_api.get(url),
        await agent_api.post(url + "/ack"),
        await agent_api.post(url + "/started"),
    ]
    assert [response.status_code for response in responses] == [503, 503, 503]
    manifest.write_text(EMPTY_CATALOG)
    assert (await agent_api.post(url + "/ack")).status_code == 200
    manifest.unlink()
    assert (await agent_api.post(url + "/started")).status_code == 200
    assert (await agent_api.post(url + "/complete", json={"returncode": 0})).status_code == 200


@pytest.mark.parametrize("settings", [{"controller_enabled": False}], indirect=True)
@pytest.mark.parametrize("claim_policy_task", ["create"], indirect=True)
async def test_release_floor_outage_keeps_long_poll_open(
    agent_api, claim_policy_task, manifest, monkeypatch
):
    """Resume a pending poll when the catalog returns before its deadline."""
    manifest.unlink()

    async def restore_catalog(delay):
        manifest.write_text(EMPTY_CATALOG)

    monkeypatch.setattr(agents, "asyncio", SimpleNamespace(sleep=restore_catalog))
    response = await agent_api.post("/agent/v1/tasks/claim", json={"wait_seconds": 1})
    assert [task["id"] for task in response.json()["tasks"]] == [claim_policy_task["id"]]


async def test_release_floor_allows_started_after_optional_update_pause(
    agent_api, run_task, capacity_report, manifest
):
    """The capacity pause may overtake a running VM's /started report."""
    url = "/agent/v1/tasks/" + run_task["id"]
    assert (await agent_api.post(url + "/ack")).status_code == 200
    row = {"minimum": "0.0.0-linux", "emergency": "0.0.0-linux", "latest": "1.0.1-linux"}
    manifest.write_text(json.dumps({"build": 123, "releases": {"linux": row}}))
    headers = {"X-Compute-Version": "1.0.0-linux"}
    response = await agent_api.post(
        "/agent/v1/capacity",
        headers={**headers, "Idempotency-Key": str(uuid4())},
        json={**capacity_report, "accepting_work": False},
    )
    assert response.status_code == 200 and response.headers["X-Compute-Update"] == "build-123"
    assert (await agent_api.post(url + "/started", headers=headers)).status_code == 200
    response = await agent_api.post(url + "/complete", headers=headers, json={"returncode": 0})
    assert response.status_code == 200


@pytest.mark.parametrize("accepted", [True, False])
async def test_release_floor_keeps_acknowledged_work_only(agent_api, run_task, manifest, accepted):
    """A guest may start running before /started reaches the API."""
    url = "/agent/v1/tasks/" + run_task["id"]
    if accepted:
        assert (await agent_api.post(url + "/ack")).status_code == 200
    row = {"minimum": "1.0.1-linux", "latest": "1.0.1-linux", "emergency": "0.0.0-linux"}
    manifest.write_text(json.dumps({"releases": {"linux": row}}))
    response = await agent_api.post(url + "/started")
    assert response.headers["X-Compute-Update"] == "critical"
    if accepted:
        assert response.status_code == 200
        result = await agent_api.post(url + "/complete", json={"returncode": 0, "stdout": "done"})
        assert result.status_code == 200
    else:
        assert response.status_code == 409
        assert (await agent_api.post(url + "/ack")).status_code == 409


@pytest.mark.parametrize("settings", [{"controller_enabled": False}], indirect=True)
async def test_release_floor_rechecks_before_stopping_a_replaced_session(
    app, agent_api, agent, manifest, monkeypatch
):
    """A request racing with an upgrade must not disable the replacement session."""
    db = app.state.db
    write = db.write
    computer_id = agent["computer"]["id"]

    @asynccontextmanager
    async def after_upgrade():
        async with write() as session:
            computer = await session.get(Computer, computer_id)
            computer.session_id = str(uuid4())
            computer.agent_version = "1.1.0-linux"
            yield session

    row = {"minimum": "1.1.0-linux", "emergency": "1.1.0-linux", "latest": "1.1.0-linux"}
    manifest.write_text(json.dumps({"releases": {"linux": row}}))
    monkeypatch.setattr(db, "write", after_upgrade)
    response = await agent_api.post("/agent/v1/heartbeat")
    assert response.json()["code"] == "session_expired"
    async with db.read() as session:
        computer = await session.get(Computer, computer_id)
        assert computer.agent_version == row["latest"] and computer.accepting_work


@pytest.fixture
def legacy_emergency(manifest):
    """Publish an emergency for another OS, then extend it to the enrolled OS."""
    channels = {
        "linux": {"minimum": "0.0.0-linux", "emergency": "0.0.0-linux"},
        "other": {"minimum": "1.0.1-other", "emergency": "1.0.1-other"},
    }
    manifest.write_text(json.dumps({"releases": channels}))

    def extend_to_linux():
        channels["linux"].update(minimum="1.0.1-linux", emergency="1.0.1-linux")
        manifest.write_text(json.dumps({"releases": channels}))

    return extend_to_linux


@pytest.mark.parametrize("settings", [{"controller_enabled": False}], indirect=True)
async def test_legacy_emergency_unbind_replay_uses_the_enrolled_os(agent_api, legacy_emergency):
    """Resolve an unbind retry from the saved computer after its key has gone away."""
    headers = {"Idempotency-Key": str(uuid4())}

    async def unbind():
        return await agent_api.post(
            "/agent/v1/unbind", headers=headers, json={"cleanup_confirmed": True}
        )

    first = await unbind()
    replay = await unbind()
    assert first.status_code == replay.status_code == 200
    assert first.json() == replay.json()
    assert "X-Compute-Update" not in replay.headers
    legacy_emergency()
    assert (await unbind()).status_code == 426


@pytest.mark.parametrize("settings", [{"controller_enabled": False}], indirect=True)
async def test_legacy_emergency_stops_dispatch_on_the_enrolled_os(
    app, agent_api, agent, legacy_emergency
):
    """A mandatory release affects only its platform, even for pre-updater installs."""
    response = await agent_api.post("/agent/v1/heartbeat")
    assert response.status_code == 200 and "X-Compute-Update" not in response.headers
    legacy_emergency()
    for path in ("heartbeat", "tasks/claim", "tasks/123/complete"):
        response = await agent_api.post("/agent/v1/" + path, json={})
        assert response.status_code == 426 and response.headers["X-Compute-Update"] == "emergency"
        assert response.json()["code"] == "session_expired"
    async with app.state.db.read() as session:
        assert not (await session.get(Computer, agent["computer"]["id"])).accepting_work
    response = await agent_api.post(
        "/agent/v1/disconnect",
        headers={"Idempotency-Key": str(uuid4())},
        json={"reason": "agent_quit", "cleanup_confirmed": True},
    )
    assert response.status_code == 200
    url = "/agent/v1/session"
    versioned = {"X-Compute-Version": "1.0.0-linux"}
    # An unconfirmed result makes the agent request a receipt before discovery.
    receipt = f"/agent/v1/tasks/{uuid4()}/receipt"
    for send, path in ((agent_api.post, receipt), (agent_api.get, url)):
        legacy = await send(path)
        assert legacy.status_code == 403 and legacy.json()["code"] == "update_required"
        assert "Compute Agent" in legacy.json()["detail"]
        assert (await send(path, headers=versioned)).status_code == 426
    for credentials, status in (
        ({}, 403),
        (versioned, 426),
        ({"Authorization": "Bearer invalid"}, 401),
    ):
        headers = {"Idempotency-Key": str(uuid4()), **credentials}
        response = await agent_api.post(url, headers=headers, json=agent["handshake"])
        assert response.status_code == status
