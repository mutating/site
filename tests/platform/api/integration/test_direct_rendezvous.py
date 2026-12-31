"""Live HTTP rendezvous, authorization boundaries and delayed event accounting."""

import asyncio
from datetime import timedelta
from uuid import uuid4

import pytest
from sqlalchemy import event as orm_events
from sqlalchemy import select

from tests.platform.api.e2e.conftest import query_budget
from throng_api import execution
from throng_api.controller import run_once
from throng_api.models import AgentTask, Computer, DirectEvent, DirectExchange, Isolate

pytestmark = pytest.mark.anyio

OFFER = {"candidates": ["127.0.0.1:54321"], "certificate": "Y2VydA=="}
HTTP_ONLY = {"candidates": [], "certificate": ""}


@pytest.fixture
async def direct(api, agent_api, app):
    """Request an isolate without uploading a file and receive its ticket on the agent."""
    response = await api.post(
        "/v1/isolates",
        headers={"Idempotency-Key": str(uuid4())},
        json={
            "os": "linux",
            "architecture": "amd64",
            "runtime": "oci",
            "cpu_millis": 1000,
            "memory_bytes": 1024,
            "disk_bytes": 4096,
            "transfer": {"size": 12, "sha256": "a" * 64, "client_candidates": ["127.0.0.1:1234"]},
        },
    )
    assert response.status_code == 202, response.text
    path = f"/v1/isolates/{response.json()['id']}"
    if not app.state.settings.controller_enabled:
        assert (await api.get(path + "/offer")).json() == {}
        await run_once(app)
        assert (await agent_api.post("/agent" + path + "/offer", json=OFFER)).status_code == 409
    claim = await agent_api.post("/agent/v1/tasks/claim", json={"wait_seconds": 3})
    assert claim.status_code == 200, claim.text
    (task,) = claim.json()["tasks"]
    assert task["isolate_id"] == response.json()["id"]
    return path, "/agent" + path, task


async def test_only_creator_and_assigned_session_can_negotiate(
    direct, api, client, other_api, access_token, agent_api, other_agent
):
    """Only the creator sees the ticket. Its offer must carry the same
    pinned transfer limit that the scheduler delivered to the agent.
    """
    path, assigned, task = direct
    ticket = task["payload"]["transfer"]["ticket"]
    assert (await client.get(path + "/offer")).status_code == 401
    assert (await other_api.get(path + "/offer")).status_code == 404
    foreign = {"Authorization": "Bearer " + access_token["token"]}
    assert (await client.get(path + "/offer", headers=foreign)).status_code == 404
    assert (await client.post(assigned + "/offer", json=OFFER)).status_code == 401
    assert (
        await client.post(assigned + "/offer", json=OFFER, headers=other_agent["headers"])
    ).status_code == 404
    assert (
        await agent_api.post(
            assigned + "/offer", headers={"X-Agent-Session": str(uuid4())}, json=OFFER
        )
    ).status_code == 409
    assert (await api.get(path + "/offer")).json() == {}
    assert (await agent_api.get(assigned + "/transport")).json() == {}
    choice = {"transport": "p2p"}
    assert (await api.post(path + "/transport", json=choice)).status_code == 409
    for malformed in [
        dict(OFFER, certificate="bad base64!"),
        dict(OFFER, certificate=""),
        dict(OFFER, candidates=["127.0.0.1:0"]),
        dict(OFFER, candidates=["127.0.0.1:54321"] * 17),
        dict(OFFER, ticket=ticket),
    ]:
        assert (await agent_api.post(assigned + "/offer", json=malformed)).status_code == 422
    for _ in range(2):
        assert (await agent_api.post(assigned + "/offer", json=OFFER)).json() == {}
    assert (await agent_api.post(assigned + "/offer", json=HTTP_ONLY)).status_code == 409
    response = await api.get(path + "/offer")
    assert response.headers["cache-control"] == "no-store"
    assert response.json() == dict(OFFER, ticket=ticket, limit=task["payload"]["transfer"]["limit"])
    assert (await client.post(path + "/transport", headers=foreign, json=choice)).status_code == 404
    assert (await api.post(path + "/transport", json=choice)).json() == choice
    assert (await agent_api.get(assigned + "/transport")).json() == choice
    assert (await api.get(path + "/relay?seq=0")).status_code == 409


async def test_competing_transport_selection_has_one_idempotent_winner(
    direct, api, agent_api, secondary_client, user
):
    """A lost response and a concurrent fallback cannot select different transports."""
    path, assigned, _ = direct
    assert (await agent_api.post(assigned + "/offer", json=OFFER)).status_code == 200
    first, second = await asyncio.gather(
        api.post(path + "/transport", json={"transport": "p2p"}),
        secondary_client.post(
            path + "/transport", headers=user["headers"], json={"transport": "http"}
        ),
    )
    assert sorted([first.status_code, second.status_code]) == [200, 409]
    selected = first.json() if first.is_success else second.json()
    assert (await agent_api.get(assigned + "/transport")).json() == selected
    assert (await api.post(path + "/transport", json=selected)).json() == selected
    assert (await agent_api.post(assigned + "/offer", json=HTTP_ONLY)).status_code == 409


@pytest.fixture
async def negotiated(direct, agent_api, api):
    """Finish provisioning over the mandatory HTTP fallback for a worker without UDP."""
    path, assigned, task = direct
    assert (await agent_api.post(assigned + "/offer", json=HTTP_ONLY)).json() == {}
    transfer = task["payload"]["transfer"]
    assert (await api.get(path + "/offer")).json() == dict(
        HTTP_ONLY, ticket=transfer["ticket"], limit=transfer["limit"]
    )
    assert (await api.post(path + "/transport", json={"transport": "p2p"})).status_code == 409
    assert (await api.post(path + "/transport", json={"transport": "http"})).status_code == 200
    assert (
        await agent_api.post(f"/agent/v1/tasks/{task['id']}/complete", json={})
    ).status_code == 200
    return path, assigned, task


@pytest.fixture
def event():
    """Terminal telemetry includes byte counts and omits the command and its output."""
    return {
        "id": str(uuid4()),
        "started_at": "2026-10-08T11:59:59.000000Z",
        "finished_at": "2026-10-08T12:00:00.000000Z",
        "status": "completed",
        "returncode": 1,
        "sent_bytes": 21,
        "received_bytes": 134,
        "transport": "http",
    }


async def test_metadata_is_atomic_and_idempotent_through_destroy(
    negotiated, event, app, api, agent_api, client, other_agent
):
    """Late receipts can be committed after teardown but cannot reopen the data channel."""
    path, assigned, task = negotiated
    url = assigned + "/events"
    assert (await agent_api.post(url, json={"events": [event, event]})).json() == {}
    other = dict(event, id=str(uuid4()), status="cancelled", returncode=None)
    conflict = dict(event, returncode=0)
    assert (await agent_api.post(url, json={"events": [other, conflict]})).status_code == 409
    async with app.state.db.read() as session:
        rows = (await session.scalars(select(DirectEvent))).all()
        assert [row.id for row in rows] == [event["id"]]
        assert rows[0].returncode == 1
    assert (await api.delete(path)).status_code == 202
    claim = await agent_api.post("/agent/v1/tasks/claim", json={"wait_seconds": 2})
    (destroy,) = claim.json()["tasks"]
    assert destroy["kind"] == "destroy"
    assert (
        await agent_api.post(f"/agent/v1/tasks/{destroy['id']}/complete", json={})
    ).status_code == 200
    batch = {"events": [event, other]}
    assert (await client.post(url, headers=other_agent["headers"], json=batch)).status_code == 404
    for _ in range(2):
        assert (await agent_api.post(url, json=batch)).json() == {}
    async with app.state.db.read() as session:
        rows = (await session.scalars(select(DirectEvent))).all()
        assert {row.id for row in rows} == {event["id"], other["id"]}
        assert all(row.isolate_id == task["isolate_id"] for row in rows)
    assert (await api.get(path + "/offer")).status_code == 409
    assert (await agent_api.get(assigned + "/transport")).status_code == 409
    assert (await api.get(path + "/relay?seq=0")).status_code == 409
    new_session = await agent_api.post(
        "/agent/v1/session",
        headers={"Idempotency-Key": str(uuid4())},
        json={"clean_start": True, "previous_session_id": task["session_id"]},
    )
    assert new_session.status_code == 200
    headers = {"X-Agent-Session": new_session.json()["session_id"]}
    assert (await agent_api.post(url, headers=headers, json=batch)).status_code == 409


async def test_recovered_event_batch_is_atomic_and_bounded(negotiated, event, app, agent_api):
    """A full recovery batch must not need one database call per command.

    Put a conflict at the end before the first write. Then recover all 200
    events, replay them in reverse order and compare their individual counters.
    Count ORM construction and loading too, since the old per-object flush
    already batched its SQL and would satisfy the query budget alone.
    """
    _, assigned, _ = negotiated
    url = assigned + "/events"
    batch = [dict(event, id=str(uuid4()), sent_bytes=i) for i in range(200)]
    conflict = [*batch[:-1], dict(batch[0], sent_bytes=999)]
    assert (await agent_api.post(url, json={"events": conflict})).status_code == 409
    async with app.state.db.read() as session:
        assert await session.scalar(select(DirectEvent.id)) is None
    objects = 0

    def count_object(*_):
        nonlocal objects
        objects += 1

    orm_events.listen(DirectEvent, "init", count_object)
    orm_events.listen(DirectEvent, "load", count_object)
    try:
        with query_budget(app, {"direct_events"}, maximum=2):
            assert (await agent_api.post(url, json={"events": batch})).status_code == 200
        with query_budget(app, {"direct_events"}, maximum=1):
            assert (await agent_api.post(url, json={"events": batch[::-1]})).status_code == 200
    finally:
        orm_events.remove(DirectEvent, "load", count_object)
        orm_events.remove(DirectEvent, "init", count_object)
    assert objects == 0
    async with app.state.db.read() as session:
        rows = await session.execute(select(DirectEvent.id, DirectEvent.sent_bytes))
        assert dict(rows.all()) == {row["id"]: row["sent_bytes"] for row in batch}


async def test_reject_malformed_and_mismatched_metadata(negotiated, agent_api, event):
    """Validate timestamps, counters, terminal status and strict metadata-only fields."""
    _, assigned, _ = negotiated
    url = assigned + "/events"
    for change in (
        {"command": "echo secret"},
        {"stdout": "secret output"},
        {"status": "running"},
        {"returncode": None},
        {"returncode": True},
        {"started_at": 125},
        {"started_at": "0001-01-01T00:00:00+12:00"},
        {"started_at": "2026-10-08T12:00:01Z"},
        {"received_bytes": -1},
        {"sent_bytes": 2**63},
    ):
        response = await agent_api.post(url, json={"events": [dict(event, **change)]})
        assert response.status_code == 422, (change, response.text)
    mismatched = dict(event, transport="p2p")
    assert (await agent_api.post(url, json={"events": [mismatched]})).status_code == 409


@pytest.mark.parametrize("settings", [{"controller_enabled": False}], indirect=True)
async def test_expired_agent_session_blocks_offer_before_next_tick(
    direct, app, api, clock, agent_api
):
    """Stop the controller to verify the reader checks the live lease itself."""
    path, assigned, _ = direct
    assert (await agent_api.post(assigned + "/offer", json=OFFER)).status_code == 200
    clock.now += timedelta(seconds=app.state.settings.agent_lease_seconds)
    response = await api.get(path + "/offer")
    assert response.status_code == 409
    assert "agent session" in response.json()["detail"]


async def test_stored_file_isolate_has_no_rendezvous(isolate, api, agent_api):
    """Existing stored-state isolates never expose direct session credentials."""
    path = f"/v1/isolates/{isolate['id']}"
    assert (await api.get(path + "/offer")).status_code == 404
    assert (await agent_api.post("/agent" + path + "/offer", json=OFFER)).status_code == 404


async def evict(agent_api, assigned):
    """Report a lost isolate with cleanup confirmed to check which server resources are released."""
    return await agent_api.post(
        assigned + "/evict",
        headers={"Idempotency-Key": str(uuid4())},
        json={"reason": "isolate_lost", "cleanup_confirmed": True, "retry_allowed": True},
    )


@pytest.mark.parametrize("control_task", ["snapshot"], indirect=True)
async def test_eviction_retires_server_snapshot_on_ready_isolate(control_task, app, agent_api):
    """A ready server-managed isolate can still have an outstanding snapshot."""
    response = await evict(agent_api, f"/agent/v1/isolates/{control_task['isolate_id']}")
    assert response.status_code == 200
    async with app.state.db.read() as session:
        task = await session.get(AgentTask, control_task["id"])
        assert task.status == "obsolete" and task.error == "isolate_lost"


@pytest.mark.parametrize("settings", [{"controller_enabled": False}], indirect=True)
async def test_eviction_after_direct_create_needs_no_task_lookup(negotiated, app, agent_api):
    """Between create and destroy there is no server work to revoke.

    Count SQL through a confirmed eviction and check that skipping the
    empty lookup still retires the ticket and releases the reservation.
    The loss and its reason should be written together.
    """
    _, assigned, create = negotiated
    with query_budget(app, {"agent_tasks", "commands"}):
        # One lookup, the failure report, then the reservation release.
        with query_budget(app, {"isolates"}, maximum=3):
            response = await evict(agent_api, assigned)
    assert response.status_code == 200
    row = response.json()
    assert row["status"] == "failed" and row["error"] == "isolate_lost"
    assert not row["reserved"] and row["destroyed_at"]
    async with app.state.db.read() as session:
        assert (await session.get(AgentTask, create["id"])).status == "completed"
        exchange = await session.get(DirectExchange, row["id"])
        assert exchange.ticket is None and not exchange.client_candidates
        assert exchange.candidates is None and exchange.certificate is None
        assert exchange.transport == "http"


@pytest.mark.parametrize(
    "settings", [{"controller_enabled": False, "max_owner_isolates": 1}], indirect=True
)
@pytest.mark.parametrize("pending_destroy", [False, True])
async def test_delete_after_loss_keeps_only_the_machine_reservation(
    negotiated, api, app, clock, agent, agent_api, client, direct_payload, pending_destroy
):
    """A client's cleanup after lease loss must not reclaim its only owner slot.

    Expire the machine, send DELETE twice and reserve a replacement before the
    next clean start. Only that handshake can free the old machine's resources.
    Neither repeated cleanup nor a tick should fetch the offline inventory.
    If destroy was already delivered, losing the session must revoke it.
    """
    path, _, _ = negotiated
    if pending_destroy:
        assert (await api.delete(path)).status_code == 202
        claim = await agent_api.post("/agent/v1/tasks/claim", json={"wait_seconds": 0})
        (destroy,) = claim.json()["tasks"]
        assert destroy["kind"] == "destroy"
    clock.now += timedelta(seconds=app.state.settings.agent_lease_seconds)
    await run_once(app)
    if pending_destroy:
        async with app.state.db.read() as session:
            task = await session.get(AgentTask, destroy["id"])
            assert task.status == "obsolete" and task.error == "agent_lease_expired"
            assert task.finished_at == clock.now
    lost = (await api.get(path)).json()
    assert lost["status"] == "failed" and lost["error"] == "agent_lease_expired"
    with query_budget(app, {"computer_resources"}):
        for _ in range(2):
            assert (await api.delete(path)).status_code == 202
        await run_once(app)
    replacement = await api.post(
        "/v1/isolates", headers={"Idempotency-Key": str(uuid4())}, json=direct_payload
    )
    assert replacement.status_code == 202, replacement.text
    lost = (await api.get(path)).json()
    assert lost["status"] == "failed" and lost["reserved"] and lost["destroyed_at"] is None
    response = await client.post(
        "/agent/v1/session",
        headers={
            "Authorization": agent["headers"]["Authorization"],
            "Idempotency-Key": str(uuid4()),
        },
        json={"clean_start": True, "previous_session_id": agent["session"]["session_id"]},
    )
    assert response.status_code == 200, response.text
    lost = (await api.get(path)).json()
    assert lost["status"] == "failed" and not lost["reserved"] and lost["destroyed_at"]


@pytest.mark.parametrize("settings", [{"controller_enabled": False}], indirect=True)
async def test_delete_after_restore_error_on_live_agent(direct, api, agent_api, app):
    """A restore error leaves the agent online and able to confirm DELETE.

    Let the controller queue cleanup before the client deletes the failed
    isolate. The failure must erase the ticket once. Repeated deletion
    must preserve the disk error and require only one destroy receipt.
    """
    path, assigned, task = direct
    assert (await agent_api.post(assigned + "/offer", json=HTTP_ONLY)).status_code == 200
    assert (await api.post(path + "/transport", json={"transport": "http"})).status_code == 200
    error = "State archive does not fit on the isolate disk"
    report = await agent_api.post(
        f"/agent/v1/tasks/{task['id']}/complete", json={"outcome": "failed", "error": error}
    )
    assert report.status_code == 200, report.text
    await run_once(app)
    assert (await api.get(path)).json()["status"] == "failed"
    async with app.state.db.read() as session:
        assert (await session.get(DirectExchange, task["isolate_id"])).ticket is None
    # A live session needs one destroy, even across multiple cleanup requests.
    with query_budget(app, {"computer_resources", "direct_exchanges"}):
        for _ in range(2):
            assert (await api.delete(path)).status_code == 202
        await run_once(app)
    claim = await agent_api.post("/agent/v1/tasks/claim", json={"wait_seconds": 0})
    (destroy,) = claim.json()["tasks"]
    assert destroy["kind"] == "destroy"
    receipt = await agent_api.post(f"/agent/v1/tasks/{destroy['id']}/complete", json={})
    assert receipt.status_code == 200, receipt.text
    retired = (await api.get(path)).json()
    assert retired["status"] == "destroyed" and retired["error"] == error
    assert not retired["reserved"] and retired["destroyed_at"]


@pytest.mark.parametrize(
    "settings", [{"controller_enabled": False, "isolate_ttl_seconds": 10}], indirect=True
)
async def test_expiry_schedules_one_destroy_on_a_paused_agent(
    negotiated, app, api, agent_api, clock, agent
):
    """An expired isolate still needs cleanup when the machine stops accepting work.

    Count the expired-computer scan and one check for an eligible destroy.
    The isolate scan also references computers to filter failed reservations.
    Task SQL covers eligibility, insertion, and the controller's deadline scan.
    A ready direct isolate has no pending create or snapshot to withdraw.
    A second tick before the agent claims the task must not duplicate it.
    """
    path, _, _ = negotiated
    async with app.state.db.write() as session:
        computer = await session.get(Computer, agent["computer"]["id"])
        computer.accepting_work = False
    clock.now += timedelta(seconds=10)
    with query_budget(app, {"computers", "computer_resources"}, maximum=3) as checks:
        with query_budget(app, {"agent_tasks"}, maximum=3):
            await run_once(app)
    assert sum("isolates" not in sql.lower().split() for sql in checks) == 2
    await run_once(app)
    assert (await api.get(path)).json()["status"] == "destroying"
    claim = await agent_api.post("/agent/v1/tasks/claim", json={"wait_seconds": 0})
    (destroy,) = claim.json()["tasks"]
    assert destroy["kind"] == "destroy"


@pytest.mark.parametrize("settings", [{"controller_enabled": False}], indirect=True)
@pytest.mark.parametrize("offline", [False, True])
async def test_tick_skips_idle_peers(negotiated, api, app, clock, offline):
    """No command queue needs a ready peer, and only clean start frees a lost one.

    Count ORM loads during a second, idle pass. The first pass must still
    invalidate an expired computer independently of the isolate's longer lease.
    """
    path, _, task = negotiated
    if offline:
        clock.now += timedelta(seconds=app.state.settings.agent_lease_seconds)
        await run_once(app)
        assert (await api.delete(path)).status_code == 202
    loaded = []

    def record(row, _context):
        loaded.append(row.id)

    orm_events.listen(Isolate, "load", record)
    try:
        await run_once(app)
    finally:
        orm_events.remove(Isolate, "load", record)
    assert not loaded
    state = (await api.get(path)).json()
    assert state["id"] == task["isolate_id"]
    assert state["status"] == ("failed" if offline else "ready")
    assert state["reserved"] and state["destroyed_at"] is None


@pytest.mark.parametrize("settings", [{"controller_enabled": False}], indirect=True)
@pytest.mark.parametrize("reserved", [False, True])
async def test_tick_finishes_failed_cleanup(negotiated, app, clock, reserved):
    """A failed peer needs a destroy on a live reservation or a final timestamp.

    Stop between marking the failure and queuing cleanup. Run two passes to
    rule out duplicate tasks and timestamp changes.
    """
    _, _, task = negotiated
    isolate_id = task["isolate_id"]
    async with app.state.db.write() as session:
        row = await session.get(Isolate, isolate_id)
        await execution.fail_isolate(session, row, clock.now, "restore_error")
        if not reserved:
            await execution.release_reservation(session, row, clock.now)
    first = clock.now
    await run_once(app)
    clock.now += timedelta(seconds=1)
    await run_once(app)
    async with app.state.db.read() as session:
        row = await session.get(Isolate, isolate_id)
        assert row.status == "failed" and row.error == "restore_error"
        assert row.destroyed_at == (None if reserved else first)
        destroys = select(AgentTask).where(
            AgentTask.kind == "destroy", AgentTask.isolate_id == isolate_id
        )
        assert len((await session.scalars(destroys)).all()) == int(reserved)
