"""Controller and HTTP lifecycle of direct reservations, without storing archive bytes."""

from datetime import datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import event, func, select

from tests.platform.api.e2e.conftest import publish_floor, query_budget
from throng_api import controller, execution
from throng_api.models import (
    AgentTask,
    Artifact,
    CapacityInterval,
    Command,
    Computer,
    DirectExchange,
    Isolate,
)
from throng_api.serialization import public

pytestmark = pytest.mark.anyio
TRANSFER = {
    "size": 1 << 30,
    "sha256": "af" * 32,
    "client_candidates": ["127.0.0.1:43012", "10.1.2.3:41004"],
    "transfer_timeout": 805,
    "provisioning_timeout": 201,
}
OPTIONS = {
    "image": "ubuntu",
    "os": "linux",
    "architecture": "amd64",
    "runtime": "oci",
    "cpu_millis": 1000,
    "memory_bytes": 1024,
    # Wire size doesn't measure actual disk use after unpacking.
    "disk_bytes": 4096,
    "retry_allowed": False,
}
REQUEST = {**OPTIONS, "transfer": TRANSFER}
SERVER_JOB_TABLES = {"commands", "ci_reservations", "task_artifacts"}


@pytest.mark.parametrize(
    "settings", [{"controller_enabled": False, "max_owner_isolates": 1}], indirect=True
)
async def test_direct_assignment(api, agent_api, app, clock, client, other_agent):
    """Claim and acknowledge a reservation twice without exposing the ticket.

    With a single slot, try the same replacement before, during and after
    deletion. Only a slot pending release should trigger a retryable response.
    Check that completion, renewal and deletion avoid CI and server job tables.
    An idle tick needs just one query for active and waiting isolates.
    A task lookup needs the assigned session but no resource inventory.
    A direct destroy reads and updates only itself. A replay needs just the read.
    Deletion must preserve the successful creation report. Count only
    the eligibility check and first destroy insert, then just the check.
    """
    headers = {"Idempotency-Key": "one"}
    create = await api.post("/v1/isolates", headers=headers, json=REQUEST)
    assert create.status_code == 202, create.text
    row = create.json()
    expected_deadline = clock.now + timedelta(seconds=1006)
    assert datetime.fromisoformat(row["provisioning_deadline"]) == expected_deadline
    assert row["state_artifact_id"] is None and row["status"] == "provisioning"
    assert "transfer" not in row
    again = await api.post("/v1/isolates", headers=headers, json=REQUEST)
    assert again.json()["id"] == row["id"]
    changed = {**OPTIONS, "transfer": {**TRANSFER, "size": 1}}
    conflict = await api.post("/v1/isolates", headers=headers, json=changed)
    assert conflict.status_code == 409
    endpoint = "/v1/isolates/" + row["id"]
    claim = "/agent/v1/tasks/claim"
    await controller.run_once(app)
    delivered = await agent_api.post(claim, json={"wait_seconds": 0})
    assert delivered.headers["cache-control"] == "no-store"
    task = delivered.json()["tasks"][0]
    assert task["kind"] == "create" and task["isolate_id"] == row["id"]
    assert datetime.fromisoformat(task["deadline"]) == expected_deadline
    assert "state_artifact_id" not in task["payload"]
    transfer = task["payload"]["transfer"]
    ticket = transfer["ticket"]
    assert len(bytes.fromhex(ticket)) == 32
    assert transfer == {**TRANSFER, "limit": 1 << 30, "ticket": ticket}
    redelivery = (await agent_api.post(claim, json={"wait_seconds": 0})).json()["tasks"][0]
    assert redelivery["payload"] == task["payload"]
    task_path = "/agent/v1/tasks/" + task["id"]
    assert (await client.get(task_path, headers=other_agent["headers"])).status_code == 404
    with query_budget(app, {"computer_resources"}):
        lookup = await agent_api.get(task_path)
    assert lookup.headers["cache-control"] == "no-store"
    assert lookup.json()["payload"] == task["payload"]
    operation = await api.get("/v1/operations/" + task["id"])
    assert operation.status_code == 200 and "transfer" not in operation.json()["payload"]
    assert ticket not in operation.text and ticket not in (await api.get(endpoint)).text
    async with app.state.db.read() as session:
        exchange = await session.get(DirectExchange, row["id"])
        assert exchange.ticket == ticket and "ticket" not in public(exchange)
        assert "principal_key" not in public(exchange)
        assert "transfer" not in (await session.get(AgentTask, task["id"])).payload
        assert await session.scalar(select(func.count()).select_from(Artifact)) == 0

    for _ in range(2):
        assert (await agent_api.post(task_path + "/ack")).status_code == 200
    assert (await agent_api.post(task_path + "/complete", json={})).status_code == 409
    offer = await agent_api.post(
        "/agent" + endpoint + "/offer", json={"candidates": [], "certificate": ""}
    )
    assert offer.status_code == 200, offer.text
    selection = await api.post(endpoint + "/transport", json={"transport": "http"})
    assert selection.status_code == 200
    with query_budget(app, SERVER_JOB_TABLES):
        assert (await agent_api.post(task_path + "/complete", json={})).status_code == 200
        assert (await api.post(endpoint + "/renew")).json()["status"] == "ready"
    refused = await api.post(endpoint + "/commands", headers=headers, json={"command": "echo ok"})
    assert refused.status_code == 409
    assert (await api.post(endpoint + "/snapshots", headers=headers)).status_code == 409
    with query_budget(app, {"isolates", "computer_resources"}, maximum=1):
        await controller.run_once(app)
    assert (await agent_api.post(claim, json={"wait_seconds": 0})).json()["tasks"] == []

    async def replacement():
        return await api.post("/v1/isolates", headers={"Idempotency-Key": "next"}, json=REQUEST)

    assert (await replacement()).status_code == 409
    with query_budget(app, SERVER_JOB_TABLES):
        for maximum in (2, 1):
            with query_budget(app, {"agent_tasks"}, maximum=maximum):
                deletion = await api.delete(endpoint)
            assert deletion.status_code == 202 and deletion.json()["status"] == "destroying"
    waiting = await replacement()
    assert waiting.status_code == 429
    assert waiting.headers["retry-after"] == "1"
    destroy = (await agent_api.post(claim, json={"wait_seconds": 0})).json()["tasks"][0]
    assert destroy["kind"] == "destroy"
    destroy_path = "/agent/v1/tasks/" + destroy["id"]
    # The agent can observe channel close while the destroy task is in flight.
    eviction = {"reason": "isolate_lost", "cleanup_confirmed": True, "retry_allowed": True}
    for key in ("lost", "lost", "fresh"):
        response = await agent_api.post(
            "/agent" + endpoint + "/evict", json=eviction, headers={"Idempotency-Key": key}
        )
        assert response.status_code == 200 and response.json() == deletion.json()
    assert (await agent_api.get(destroy_path)).json() == destroy
    assert (await agent_api.post(destroy_path + "/ack")).status_code == 200
    with query_budget(app, SERVER_JOB_TABLES):
        for maximum in (2, 1):
            with query_budget(app, {"agent_tasks"}, maximum=maximum):
                response = await agent_api.post(destroy_path + "/complete", json={})
                assert response.status_code == 200 and response.json()["status"] == "completed"
    retired = (await api.get(endpoint)).json()
    assert retired["status"] == "destroyed" and not retired["reserved"]
    assert retired["error"] is None and retired["destroyed_at"]
    computer = (await api.get(f"/v1/computers/{retired['computer_id']}")).json()
    assert computer["reserved_cpu"] == computer["reserved_memory"] == computer["reserved_disk"] == 0
    async with app.state.db.read() as session:
        assert (await session.get(AgentTask, task["id"])).status == "completed"
        exchange = await session.get(DirectExchange, row["id"])
        assert exchange.ticket is None and exchange.client_candidates == []
        assert exchange.candidates is exchange.certificate is None
        assert exchange.transport == "http"
        assert await session.scalar(select(func.count()).select_from(Command)) == 0
    created = await replacement()
    assert created.status_code == 202 and created.json()["id"] != row["id"]


@pytest.mark.parametrize("settings", [{"controller_enabled": False}], indirect=True)
@pytest.mark.parametrize("expired", [False, True])
async def test_direct_destroy_during_creation(api, agent_api, app, clock, expired):
    """Retire a delivered create before scheduling destroy, including on timeout.

    Force only the provisioning deadline so the session can still confirm cleanup.
    Neither that confirmation nor a late create report may rewrite the original reason.
    """
    response = await api.post("/v1/isolates", headers={"Idempotency-Key": "early"}, json=REQUEST)
    isolate_id = response.json()["id"]
    await controller.run_once(app)
    claim = "/agent/v1/tasks/claim"
    create = (await agent_api.post(claim, json={"wait_seconds": 0})).json()["tasks"][0]
    assert create["kind"] == "create"
    if expired:
        async with app.state.db.write() as session:
            (await session.get(Isolate, isolate_id)).provisioning_deadline = clock.now
        await controller.run_once(app)
    else:
        assert (await api.delete("/v1/isolates/" + isolate_id)).status_code == 202
    async with app.state.db.read() as session:
        original = await session.get(AgentTask, create["id"])
        assert original.status == "obsolete" and original.finished_at == clock.now
        assert original.error == ("provisioning_timeout" if expired else None)
    clock.now += timedelta(seconds=1)
    [destroy] = (await agent_api.post(claim, json={"wait_seconds": 0})).json()["tasks"]
    assert destroy["kind"] == "destroy"
    for task, expected in ((destroy, 200), (create, 409)):
        path = f"/agent/v1/tasks/{task['id']}/complete"
        assert (await agent_api.post(path, json={})).status_code == expected
    async with app.state.db.read() as session:
        assert not (await session.get(Isolate, isolate_id)).reserved
        retired = await session.get(AgentTask, create["id"])
        assert (retired.status, retired.finished_at, retired.error) == (
            original.status,
            original.finished_at,
            original.error,
        )


@pytest.mark.parametrize("settings", [{"controller_enabled": False}], indirect=True)
async def test_failed_direct_create_skips_command_queue(api, agent_api, app):
    """Failed create and cleanup must skip server jobs and retire the ticket.

    The failed cleanup leaves the machine unavailable and capacity reserved
    until a clean start confirms that the isolate has actually been removed.
    Allow the task lookup, withdrawal and completion update, with no
    search for a replacement destroy on the offline machine.
    """
    create = await api.post("/v1/isolates", headers={"Idempotency-Key": "fail"}, json=REQUEST)
    isolate_id = create.json()["id"]
    await controller.run_once(app)
    claim = await agent_api.post("/agent/v1/tasks/claim", json={"wait_seconds": 0})
    task = claim.json()["tasks"][0]
    assert task["kind"] == "create" and task["isolate_id"] == isolate_id
    path = "/agent/v1/tasks/" + task["id"]
    assert (await agent_api.post(path + "/ack")).status_code == 200
    with query_budget(app, SERVER_JOB_TABLES):
        failure = await agent_api.post(
            path + "/complete", json={"outcome": "failed", "error": "disk"}
        )
        assert failure.status_code == 200, failure.text
    endpoint = "/v1/isolates/" + isolate_id
    assert (await api.get(endpoint)).json()["status"] == "failed"
    claim = await agent_api.post("/agent/v1/tasks/claim", json={"wait_seconds": 0})
    destroy = claim.json()["tasks"][0]
    assert destroy["kind"] == "destroy"
    with query_budget(app, SERVER_JOB_TABLES), query_budget(app, {"agent_tasks"}, maximum=3):
        cleanup = await agent_api.post(
            f"/agent/v1/tasks/{destroy['id']}/complete",
            json={"outcome": "failed", "error": "cleanup"},
        )
        assert cleanup.status_code == 200, cleanup.text
    row = (await api.get(endpoint)).json()
    assert row["status"] == "failed" and row["reserved"]
    assert not (await api.get(f"/v1/computers/{row['computer_id']}")).json()["online"]
    async with app.state.db.read() as session:
        assert (await session.get(DirectExchange, isolate_id)).ticket is None


@pytest.mark.parametrize("settings", [{"controller_enabled": False}], indirect=True)
async def test_tick_orders_waiters_after_withdrawal_and_expiry(
    app, clock, api, agent, provisioning_isolate, direct_payload, manifest, monkeypatch
):
    """Observe the real allocator after a release makes a pending create undeliverable.

    The same tick must reconsider the old, retryable reservation, order two
    equally old requests by ID and omit one whose preparation just expired.
    """
    original = provisioning_isolate["id"]
    await controller.run_once(app)
    assert (await api.get(f"/v1/isolates/{original}")).json()["reserved"]
    clock.now += timedelta(seconds=1)
    ids = []
    for key in ("left", "right", "expired"):
        response = await api.post(
            "/v1/isolates", headers={"Idempotency-Key": key}, json=direct_payload
        )
        assert response.status_code == 202
        ids.append(response.json()["id"])
    async with app.state.db.write() as session:
        expired = await session.get(Isolate, ids.pop())
        expired.provisioning_deadline = clock.now

    offered = []
    allocate = execution.allocate_isolate

    async def observe(session, isolate, now, settings):
        offered.append(isolate.id)
        return await allocate(session, isolate, now, settings)

    monkeypatch.setattr(execution, "allocate_isolate", observe)
    publish_floor(manifest, "critical")
    await controller.run_once(app)
    assert offered == [original, *sorted(ids)]


async def queue_small_isolates(api, *payloads, start=0):
    """Fit a mix of up to three create tasks on the test computer."""
    ids = []
    for key, payload in enumerate(payloads, start=start):
        route = "/v1/isolates" if "transfer" in payload else "/v1/isolates/test-managed"
        response = await api.post(
            route,
            headers={"Idempotency-Key": str(key)},
            json={**payload, "cpu_millis": 500, "memory_bytes": 512, "disk_bytes": 2048},
        )
        assert response.status_code == 202, response.text
        ids.append(response.json()["id"])
    return ids


@pytest.mark.parametrize("settings", [{"controller_enabled": False}], indirect=True)
async def test_withdraw_unclaimed_creates_by_reason(
    api, other_api, agent, other_agent, app, clock, manifest, direct_payload, isolate_payload
):
    """Withdraw mixed undelivered creates for two reasons in one call.

    One owner must update, including a managed job with no direct ticket.
    The other has an optional update and an expired
    lease. Both lose their reservations without a destroy task. Each reason
    needs one exchange update and one task update. Check before tick can
    fill in a missing destruction timestamp in its later cleanup pass.
    """
    payload = {**direct_payload, "retry_allowed": False}
    mandatory = await queue_small_isolates(
        api, payload, payload, {**isolate_payload, "retry_allowed": False}
    )
    managed = mandatory[-1]
    expired = await queue_small_isolates(other_api, payload, payload)
    await controller.run_once(app)
    reasons = {
        **dict.fromkeys(mandatory, "agent_update_required"),
        **dict.fromkeys(expired, "agent_lease_expired"),
    }
    async with app.state.db.write() as session:
        old = await session.get(Computer, agent["computer"]["id"])
        old.agent_version = "1.0.0-linux"
        ending = await session.get(Computer, other_agent["computer"]["id"])
        ending.agent_version = "1.1.0-linux"
        ending.lease_expires_at = clock.now
        manifest.write_text(
            '{"build":2,"releases":{"linux":{"minimum":"1.1.0-linux",'
            '"emergency":"0.0.0-linux","latest":"1.2.0-linux"}}}'
        )
        tasks = (await session.scalars(select(AgentTask))).all()
        assert len(tasks) == 5 and all(t.status == "pending" for t in tasks)
        with (
            query_budget(app, {"direct_exchanges"}, maximum=2) as exchanges,
            query_budget(app, {"agent_tasks"}, maximum=3) as work,
        ):
            await execution.withdraw_outdated_creates(session, clock.now, app.state.settings)
        assert len(exchanges) == 2
        assert sum(sql.startswith("UPDATE agent_tasks") for sql in work) == 2
        for task in tasks:
            assert task.status == "obsolete" and task.finished_at == clock.now
            assert task.error == reasons[task.isolate_id]
        for computer in (old, ending):
            assert computer.reserved_disk == 0 and not any(r.occupied for r in computer.resources)
    async with app.state.db.read() as session:
        for key, reason in reasons.items():
            peer = await session.get(Isolate, key)
            assert peer.status == "failed" and peer.error == reason
            assert not peer.reserved and peer.destroyed_at == clock.now
            exchange = await session.get(DirectExchange, key)
            if key == managed:
                assert exchange is None
            else:
                assert exchange.ticket is None
        assert await session.scalar(select(func.count()).select_from(AgentTask)) == 5


@pytest.mark.parametrize("settings", [{"controller_enabled": False}], indirect=True)
@pytest.mark.parametrize("check_release", [False, True])
async def test_tick_omits_active_transfers(
    api, agent_api, app, clock, direct_payload, isolate_payload, manifest, check_release
):
    """A release may withdraw only the pending create, never either in-flight upload.

    Deliver two assignments, acknowledge one, then queue a third. Observe
    ORM loads inside a single tick, including any release policy checks.
    With no release catalog, keep a managed assignment as a control.
    """
    if not check_release:
        app.state.settings.agent_release_manifest = None
    first = direct_payload if check_release else isolate_payload
    accepted, dispatched = await queue_small_isolates(api, first, direct_payload)
    await controller.run_once(app)
    claim = await agent_api.post("/agent/v1/tasks/claim", json={"wait_seconds": 0})
    ids = {row["isolate_id"]: row["id"] for row in claim.json()["tasks"]}
    assert set(ids) == {accepted, dispatched}
    assert (await agent_api.post(f"/agent/v1/tasks/{ids[accepted]}/ack")).status_code == 200
    (pending,) = await queue_small_isolates(api, {**direct_payload, "retry_allowed": True}, start=2)
    await controller.run_once(app)
    assert (await api.get(f"/v1/isolates/{pending}")).json()["reserved"]
    publish_floor(manifest, "critical")
    loaded = set()

    async with app.state.db.write() as session:

        @event.listens_for(session.sync_session, "loaded_as_persistent")
        def observe(_session, row):
            if isinstance(row, Isolate):
                loaded.add(row.id)

        await execution.tick(session, clock.now, app.state.settings)

    assert loaded == ({pending} if check_release else {accepted})
    async with app.state.db.read() as session:
        tasks = dict((await session.execute(select(AgentTask.isolate_id, AgentTask.status))).all())
        assert tasks == {
            accepted: "accepted",
            dispatched: "dispatched",
            pending: "obsolete" if check_release else "pending",
        }
        row = await session.get(Isolate, pending)
        assert row.status == "provisioning" and row.reserved is (not check_release)


@pytest.mark.parametrize("settings", [{"controller_enabled": False}], indirect=True)
async def test_mixed_claim_reads_all_tickets_once(
    api, agent_api, app, isolate_payload, direct_payload, user, monkeypatch
):
    """Claim two distinct transfers and a managed task under one write lock.

    Count ticket and owner reads on delivery and retry. A policy change
    applies only to managed tasks. Withdraw one ticket and check its neighbors.
    """
    other = {
        **direct_payload,
        "transfer": {**direct_payload["transfer"], "size": 2, "sha256": "f" * 64},
    }
    first, managed, second = await queue_small_isolates(api, direct_payload, isolate_payload, other)
    await controller.run_once(app)

    def policy(owner):
        assert owner.user_id == user["id"] and owner.company_id is None
        return 1 << 29

    monkeypatch.setattr("throng_api.artifacts.artifact_limit", policy)

    async def claim():
        with query_budget(app, {"direct_exchanges", "isolates"}, maximum=1):
            result = await agent_api.post("/agent/v1/tasks/claim", json={"wait_seconds": 0})
        assert result.status_code == 200
        return {task["isolate_id"]: task["payload"] for task in result.json()["tasks"]}

    tasks = await claim()
    assert set(tasks) == {first, managed, second}
    assert await claim() == tasks
    assert tasks[managed]["state_artifact_id"] == isolate_payload["state_artifact_id"]
    assert tasks[managed]["limit"] == 1 << 29 and "transfer" not in tasks[managed]
    async with app.state.db.write() as session:
        for isolate_id, expected in [(first, direct_payload), (second, other)]:
            exchange = await session.get(DirectExchange, isolate_id)
            transfer = tasks[isolate_id]["transfer"]
            assert transfer["limit"] == 1 << 30
            assert transfer["ticket"] == exchange.ticket
            assert transfer["size"] == expected["transfer"]["size"]
            assert transfer["sha256"] == expected["transfer"]["sha256"]
        (await session.get(DirectExchange, first)).ticket = None
    assert await claim() == {managed: tasks[managed], second: tasks[second]}


@pytest.mark.parametrize("settings", [{"controller_enabled": False}], indirect=True)
async def test_mixed_tick_dispatches_only_live_managed_work(
    api, agent_api, app, clock, isolate_payload, direct_payload
):
    """Expire one of two queued isolates alongside a ready direct isolate.

    Check that the two managed owners come from the same query as the ticket.
    Shorten just the first lease so all three still say ready at tick entry.
    A fourth request cannot fit and has no assigned computer. Only the
    remaining live managed isolate can dispatch alongside the destroy.
    """
    ids = await queue_small_isolates(api, isolate_payload, isolate_payload, direct_payload)
    expired, live, direct = ids
    await controller.run_once(app)
    claim = "/agent/v1/tasks/claim"
    with query_budget(app, {"direct_exchanges", "isolates"}, maximum=1):
        tasks = (await agent_api.post(claim, json={"wait_seconds": 0})).json()["tasks"]
    assert {task["isolate_id"] for task in tasks} == set(ids)
    offer = await agent_api.post(
        f"/agent/v1/isolates/{direct}/offer", json={"candidates": [], "certificate": ""}
    )
    assert offer.status_code == 200
    assert (
        await api.post(f"/v1/isolates/{direct}/transport", json={"transport": "http"})
    ).status_code == 200
    for task in tasks:
        assert (
            await agent_api.post(f"/agent/v1/tasks/{task['id']}/complete", json={})
        ).status_code == 200
    app.state.settings.isolate_ttl_seconds = 1
    assert (await api.post(f"/v1/isolates/{expired}/renew")).status_code == 200
    for isolate_id in [expired, live]:
        command = await api.post(
            f"/v1/isolates/{isolate_id}/commands",
            headers={"Idempotency-Key": isolate_id},
            json={"command": "echo hello"},
        )
        assert command.status_code == 202
    waiting = await api.post(
        "/v1/isolates/test-managed", headers={"Idempotency-Key": "wait"}, json=isolate_payload
    )
    assert waiting.status_code == 202
    clock.now += timedelta(seconds=1)
    await controller.run_once(app)
    tasks = (await agent_api.post(claim, json={"wait_seconds": 0})).json()["tasks"]
    assert sorted((task["kind"], task["isolate_id"]) for task in tasks) == [
        ("destroy", expired),
        ("run", live),
    ]
    assert (await api.get(f"/v1/isolates/{direct}")).json()["status"] == "ready"
    pending = await api.get(f"/v1/isolates/{waiting.json()['id']}")
    assert pending.json()["computer_id"] is None


@pytest.mark.parametrize("settings", [{"controller_enabled": False}], indirect=True)
@pytest.mark.parametrize("failed_create", [False, True])
async def test_expired_mixed_reservations_share_destroy_batch(
    api, agent_api, app, clock, isolate_payload, direct_payload, failed_create
):
    """Expire a delivered run, an idle managed isolate and a pending direct create.

    A provisioning timeout has a distinct failure reason but shares the
    same destroy batch. Count task queries to catch a split. A second tick
    must keep the same cancel and destroys. Expire them together to check
    the original cleanup failure and the retained reservations.
    """
    ids = await queue_small_isolates(api, isolate_payload, isolate_payload, direct_payload)
    await controller.run_once(app)
    claim = "/agent/v1/tasks/claim"
    for task in (await agent_api.post(claim, json={"wait_seconds": 0})).json()["tasks"]:
        if task["isolate_id"] != ids[-1]:
            assert (
                await agent_api.post(f"/agent/v1/tasks/{task['id']}/complete", json={})
            ).is_success
    run = await api.post(
        f"/v1/isolates/{ids[0]}/commands",
        headers={"Idempotency-Key": "run"},
        json={"command": "echo hello"},
    )
    assert run.status_code == 202
    await controller.run_once(app)
    tasks = (await agent_api.post(claim, json={"wait_seconds": 0})).json()["tasks"]
    (sent,) = [task for task in tasks if task["kind"] == "run"]
    async with app.state.db.write() as session:
        for key in ids:
            row = await session.get(Isolate, key)
            if failed_create and key == ids[-1]:
                row.provisioning_deadline = clock.now
            else:
                row.expires_at = clock.now

    # Withdraw, find run, insert cancel, update run deadline, check and
    # insert all destroys, scan timeouts. On retry only check and scan.
    # Timing out the create adds only the withdrawal with its own reason.
    reason = "provisioning_timeout" if failed_create else None
    for maximum in (8 if failed_create else 7, 2):
        with query_budget(app, {"agent_tasks"}, maximum=maximum):
            async with app.state.db.write() as session:
                await execution.tick(session, clock.now, app.state.settings)
        async with app.state.db.read() as session:
            jobs = (await session.scalars(select(AgentTask))).all()
            destroys = [job for job in jobs if job.kind == "destroy"]
            assert sorted(job.isolate_id for job in destroys) == sorted(ids)
            direct = await session.get(Isolate, ids[-1])
            assert direct.status == ("failed" if failed_create else "destroying")
            assert direct.reserved and direct.error == reason
            (create,) = [j for j in jobs if j.kind == "create" and j.isolate_id == direct.id]
            assert create.status == "obsolete" and create.error == reason
            assert (await session.get(DirectExchange, direct.id)).ticket is None
            (cancel,) = [job for job in jobs if job.kind == "cancel"]
            assert cancel.payload == {"reason": "isolate_expired", "run_task_id": sent["id"]}
            assert all(
                job.status == "pending" and job.deadline == cancel.deadline for job in destroys
            )
            assert (await session.get(AgentTask, sent["id"])).deadline == cancel.deadline

    clock.now = cancel.deadline
    await controller.run_once(app)
    async with app.state.db.read() as session:
        for key in ids:
            row = await session.get(Isolate, key)
            assert row.status == "failed" and row.error == "cleanup_unconfirmed" and row.reserved
        assert (await session.get(AgentTask, cancel.id)).status == "obsolete"


async def test_transfer_validation_precedes_reservation(api, app):
    """Reject old clients, forged limits, invalid endpoints and unbounded deadlines."""
    headers = {"Idempotency-Key": "validation"}
    schema = (await api.get("/openapi.json")).json()["components"]["schemas"]["IsolateCreate"]
    assert "transfer" in schema["required"] and "state_artifact_id" not in schema["properties"]
    old = {"state_artifact_id": str(uuid4())}
    for fields in ({}, old, {**old, "transfer": TRANSFER}):
        response = await api.post("/v1/isolates", headers=headers, json={**OPTIONS, **fields})
        assert response.status_code == 422
    for changed in [
        {"sha256": "1" * 65},
        {"limit": 1 << 31},
        {"ticket": "fake"},
        {"size": False},
        {"size": -1},
        {"client_candidates": ["localhost:1234"]},
        {"client_candidates": ["0.0.0.0:1234"]},
        {"client_candidates": ["224.0.0.1:1234"]},
        {"client_candidates": ["255.255.255.255:65535"]},
        {"client_candidates": ["192.168.0.1:0"]},
        {"client_candidates": ["192.168.0.1:65536"]},
        {"client_candidates": ["192.168.0.1:34"] * 17},
        {"transfer_timeout": 0},
        {"provisioning_timeout": 86401},
    ]:
        body = {**OPTIONS, "transfer": {**TRANSFER, **changed}}
        response = await api.post("/v1/isolates", headers=headers, json=body)
        assert response.status_code == 422, changed
    body = {**OPTIONS, "transfer": {**TRANSFER, "size": 2**30 + 1}}
    oversized = await api.post("/v1/isolates", headers=headers, json=body)
    assert oversized.status_code == 413
    async with app.state.db.read() as session:
        assert await session.scalar(select(func.count()).select_from(DirectExchange)) == 0
    assert not (await api.get("/v1/isolates")).json()


@pytest.mark.parametrize("settings", [{"controller_enabled": False}], indirect=True)
async def test_unassigned_deadline_expires_and_retires_ticket(api, app, clock):
    """The deadline covers both budgets, then fails the reservation and drops credentials."""
    request = {**OPTIONS, "transfer": {"size": 0, "sha256": "a" * 64, "client_candidates": []}}
    response = await api.post("/v1/isolates", headers={"Idempotency-Key": "short"}, json=request)
    assert response.status_code == 202
    isolate_id = response.json()["id"]
    endpoint = f"/v1/isolates/{isolate_id}"
    clock.now += timedelta(seconds=1199)
    await controller.run_once(app)
    assert (await api.get(endpoint)).json()["status"] == "provisioning"
    clock.now += timedelta(seconds=1)
    await controller.run_once(app)
    assert (await api.get(endpoint)).json()["status"] == "failed"
    async with app.state.db.read() as session:
        assert (await session.get(DirectExchange, isolate_id)).ticket is None


@pytest.mark.parametrize(
    "settings", [{"controller_enabled": False, "agent_release_manifest": None}], indirect=True
)
async def test_unassigned_timeouts_share_ticket_cleanup(api, app, clock, direct_payload):
    """Fail only due peers in one update, without looking up tasks before assignment.

    Two more leases expire a second later, one exactly at the preparation
    deadline. Both must be destroyed together without looking up create tasks.
    """
    first, second, later, last = await queue_small_isolates(api, *[direct_payload] * 4)
    async with app.state.db.write() as session:
        for key in (first, second):
            (await session.get(Isolate, key)).provisioning_deadline = clock.now
        waiting = await session.get(Isolate, later)
        waiting.provisioning_deadline = waiting.expires_at = clock.now + timedelta(seconds=1)
        (await session.get(Isolate, last)).expires_at = waiting.expires_at
        ticket = (await session.get(DirectExchange, later)).ticket
        assert ticket

    # One ticket update and the tick's global scan for overdue tasks.
    with query_budget(app, {"direct_exchanges", "agent_tasks"}, maximum=2):
        async with app.state.db.write() as session:
            await execution.tick(session, clock.now, app.state.settings)
    async with app.state.db.read() as session:
        for key in (first, second):
            row = await session.get(Isolate, key)
            assert (row.status, row.error) == ("failed", "provisioning_timeout")
            assert not row.reserved and row.destroyed_at == clock.now
            assert (await session.get(DirectExchange, key)).ticket is None
        assert (await session.get(Isolate, later)).status == "provisioning"
        assert (await session.get(DirectExchange, later)).ticket == ticket

    clock.now += timedelta(seconds=1)
    with query_budget(app, {"direct_exchanges", "agent_tasks"}, maximum=2):
        async with app.state.db.write() as session:
            await execution.tick(session, clock.now, app.state.settings)
    async with app.state.db.read() as session:
        for key in (later, last):
            row = await session.get(Isolate, key)
            assert row.status == "destroyed" and row.destroyed_at == clock.now
            assert (await session.get(DirectExchange, key)).ticket is None


async def test_no_direct_state_in_server_managed_create(agent_api, create_task):
    """Internal file-backed tasks retain their artifact ID and receive the byte limit."""
    payload = create_task["payload"]
    assert payload["state_artifact_id"] and "transfer" not in payload
    assert payload["limit"] == 1 << 30
    assert (await agent_api.get(f"/agent/v1/tasks/{create_task['id']}")).json()[
        "payload"
    ] == payload


@pytest.mark.parametrize("settings", [{"controller_enabled": False}], indirect=True)
async def test_withdrawn_ticket_prevents_delivery(api, agent_api, app):
    """Withdraw a ticket between assignment and claim. Neither agent endpoint may deliver it."""
    result = await api.post("/v1/isolates", headers={"Idempotency-Key": "withdraw"}, json=REQUEST)
    isolate_id = result.json()["id"]
    await controller.run_once(app)
    async with app.state.db.write() as session:
        exchange = await session.get(DirectExchange, isolate_id)
        assert exchange.ticket
        exchange.ticket = None
        task_id = await session.scalar(
            select(AgentTask.id).where(AgentTask.isolate_id == isolate_id)
        )
    claim = await agent_api.post("/agent/v1/tasks/claim", json={"wait_seconds": 0})
    assert claim.json()["tasks"] == []
    assert (await agent_api.get(f"/agent/v1/tasks/{task_id}")).status_code == 409
    async with app.state.db.read() as session:
        assert (await session.get(AgentTask, task_id)).delivered_at is None


@pytest.mark.parametrize("settings", [{"controller_enabled": False}], indirect=True)
async def test_lease_clock_is_fresh_on_replay_and_renewal(api, app, clock):
    """A replay must report the remaining lease, without granting a fresh TTL.

    Move the application clock between requests by a fractional number of
    seconds. Only renewal may extend the expiry relative to this clock.
    """
    ttl = timedelta(seconds=app.state.settings.isolate_ttl_seconds)
    headers = {"Idempotency-Key": str(uuid4())}
    created = await api.post("/v1/isolates", headers=headers, json=REQUEST)
    assert created.status_code == 202
    expiry = clock.now + ttl
    assert datetime.fromisoformat(created.headers["X-Isolate-Server-Time"]) == clock.now
    assert datetime.fromisoformat(created.json()["expires_at"]) == expiry
    clock.now += timedelta(seconds=1.8)
    replay = await api.post("/v1/isolates", headers=headers, json=REQUEST)
    assert replay.json()["id"] == created.json()["id"]
    assert datetime.fromisoformat(replay.headers["X-Isolate-Server-Time"]) == clock.now
    assert datetime.fromisoformat(replay.json()["expires_at"]) == expiry
    clock.now += timedelta(seconds=0.7)
    renewed = await api.post(f"/v1/isolates/{created.json()['id']}/renew")
    assert renewed.status_code == 200
    assert datetime.fromisoformat(renewed.headers["X-Isolate-Server-Time"]) == clock.now
    assert datetime.fromisoformat(renewed.json()["expires_at"]) == clock.now + ttl


@pytest.mark.parametrize(
    "settings", [{"controller_enabled": False, "agent_release_manifest": None}], indirect=True
)
@pytest.mark.parametrize("extra", [0, 499])
async def test_session_loss_retires_peer_tickets_together(
    api, agent_api, app, clock, isolate_payload, direct_payload, extra
):
    """Lose a peer with a ready isolate and two pending creates, one managed.

    Copy a pending create to cross the 500-ID boundary for both tickets
    and tasks. Keep reservations until clean start. All pending creates
    should become obsolete without scheduling destroy on the lost machine.
    A fourth, unassigned ticket must remain intact. Count queries to catch
    reading tasks before each batch and keep one ORM instance for comparison.
    """
    direct_payload["transfer"]["client_candidates"] = ["127.0.0.1:5678"]
    ready, managed, pending = await queue_small_isolates(
        api, direct_payload, isolate_payload, direct_payload
    )
    await controller.run_once(app)
    claim = await agent_api.post("/agent/v1/tasks/claim", json={"wait_seconds": 0})
    tasks = {task["isolate_id"]: task["id"] for task in claim.json()["tasks"]}
    assert set(tasks) == {ready, managed, pending}
    offer = {"candidates": ["127.0.0.1:1234"], "certificate": "Y2VydA=="}
    assert (await agent_api.post(f"/agent/v1/isolates/{ready}/offer", json=offer)).is_success
    assert (await api.post(f"/v1/isolates/{ready}/transport", json={"transport": "p2p"})).is_success
    assert (await agent_api.post(f"/agent/v1/tasks/{tasks[ready]}/complete", json={})).is_success

    waiting = await api.post(
        "/v1/isolates", headers={"Idempotency-Key": "wait"}, json=direct_payload
    )
    assert waiting.status_code == 202, waiting.text
    other = waiting.json()["id"]
    async with app.state.db.write() as session:
        principal_key = (await session.get(DirectExchange, ready)).principal_key
        ticket = (await session.get(DirectExchange, other)).ticket
        assert ticket
        if extra:
            ids = [str(uuid4()) for _ in range(extra)]
            for table, key in [(Isolate.__table__, "id"), (DirectExchange.__table__, "isolate_id")]:
                source = await session.execute(select(table).where(table.c[key] == pending))
                values = dict(source.mappings().one())
                await session.execute(table.insert(), [{**values, key: i} for i in ids])

            table = AgentTask.__table__
            source = await session.execute(select(table).where(table.c.id == tasks[pending]))
            values = dict(source.mappings().one())
            await session.execute(
                table.insert(), [dict(values, id=str(uuid4()), isolate_id=i) for i in ids]
            )

    clock.now += timedelta(seconds=app.state.settings.agent_lease_seconds)
    batches = 2 if extra else 1
    # One UPDATE per batch plus the global deadline scan. A row already
    # loaded by the caller must agree with the database before commit.
    async with app.state.db.write() as session:
        loaded = await session.get(AgentTask, tasks[pending])
        assert loaded.status == "dispatched"
        with (
            query_budget(app, {"direct_exchanges"}, maximum=batches) as queries,
            query_budget(app, {"agent_tasks"}, maximum=batches + 1) as task_queries,
        ):
            await execution.tick(session, clock.now, app.state.settings)
        assert loaded.status == "obsolete" and loaded.error == "agent_lease_expired"
        assert loaded.finished_at == clock.now
    assert len(queries) == batches
    assert len(task_queries) == batches + 1
    async with app.state.db.read() as session:
        rows = (await session.scalars(select(Isolate).where(Isolate.id != other))).all()
        assert len(rows) == extra + 3
        assert all(row.status == "failed" and row.reserved for row in rows)
        untouched = await session.get(DirectExchange, other)
        assert untouched.ticket == ticket
        assert untouched.client_candidates == direct_payload["transfer"]["client_candidates"]
        peers = (
            await session.scalars(select(DirectExchange).where(DirectExchange.isolate_id != other))
        ).all()
        assert len(peers) == extra + 2
        for peer in peers:
            assert peer.ticket is None and peer.certificate is None and peer.candidates is None
            assert peer.client_candidates == [] and peer.principal_key == principal_key
            assert peer.transport == ("p2p" if peer.isolate_id == ready else None)
        work = (await session.scalars(select(AgentTask))).all()
        assert len(work) == extra + 3
        for task in work:
            assert task.kind == "create"
            if task.isolate_id == ready:
                assert task.status == "completed"
            else:
                assert task.status == "obsolete" and task.error == "agent_lease_expired"
                assert task.finished_at == clock.now


@pytest.mark.parametrize(
    "settings", [{"controller_enabled": False, "agent_release_manifest": None}], indirect=True
)
@pytest.mark.parametrize("reason", ["agent_lease_expired", "cleanup_unconfirmed"])
async def test_tick_retires_disconnected_agents_together(
    api,
    other_api,
    agent,
    other_agent,
    company_token,
    company_agent,
    client,
    app,
    clock,
    direct_payload,
    reason,
):
    """Expire two agents in one pass while a third still has a valid session.

    Use independent pools so each reservation belongs to a different agent.
    Expire leases or let both agents miss their destroy deadline. Count
    withdrawals, then check the open capacity intervals and tickets.
    Failed reservations stay allocated until their computer returns.
    """
    cleanup = reason == "cleanup_unconfirmed"
    (first,) = await queue_small_isolates(api, direct_payload)
    (second,) = await queue_small_isolates(other_api, direct_payload)
    company = await client.post(
        "/v1/isolates",
        headers={"Authorization": "Bearer " + company_token["token"], "Idempotency-Key": "live"},
        json=direct_payload,
    )
    assert company.status_code == 202, company.text
    live = company.json()["id"]
    await controller.run_once(app)
    for peer in (agent, other_agent, company_agent):
        reply = await client.post(
            "/agent/v1/tasks/claim", headers=peer["headers"], json={"wait_seconds": 0}
        )
        assert len(reply.json()["tasks"]) == 1

    async with app.state.db.write() as session:
        for key in (first, second):
            row = await session.get(Isolate, key)
            if cleanup:
                await execution.destroy_isolate(session, row, clock.now, app.state.settings)
                task = await session.scalar(
                    select(AgentTask).where(
                        AgentTask.isolate_id == key, AgentTask.kind == "destroy"
                    )
                )
                task.deadline = clock.now
            else:
                (await session.get(Computer, row.computer_id)).lease_expires_at = clock.now
        ticket = (await session.get(DirectExchange, live)).ticket
        assert ticket
        await session.flush()
        with (
            query_budget(app, {"direct_exchanges"}, maximum=1),
            query_budget(app, {"agent_tasks"}, maximum=3 if cleanup else 2),
        ):
            await execution.tick(session, clock.now, app.state.settings)

    async with app.state.db.read() as session:
        open_intervals = select(CapacityInterval.computer_id).where(
            CapacityInterval.closed.is_(False)
        )
        assert list(await session.scalars(open_intervals)) == [company_agent["computer"]["id"]]
        for key in (first, second, live):
            row = await session.get(Isolate, key)
            computer = await session.get(Computer, row.computer_id)
            kind = "destroy" if cleanup and key != live else "create"
            task = await session.scalar(
                select(AgentTask).where(AgentTask.isolate_id == key, AgentTask.kind == kind)
            )
            exchange = await session.get(DirectExchange, key)
            assert row.reserved and computer.online == (key == live)
            assert row.status == ("provisioning" if key == live else "failed")
            assert task.status == ("dispatched" if key == live else "obsolete")
            assert exchange.ticket == (ticket if key == live else None)
            if key != live:
                assert row.error == task.error == reason
                assert task.finished_at == clock.now


@pytest.mark.parametrize("settings", [{"controller_enabled": False}], indirect=True)
@pytest.mark.parametrize("destroy_first", [False, True])
async def test_mixed_timeouts_keep_scan_order(
    api, agent, app, clock, direct_payload, destroy_first
):
    """A missed destroy retires other tasks on its computer, but cannot
    replace the reason on an already withdrawn create. Supply both scan
    orders explicitly because neither database promises an order here.
    """
    creating, retiring = await queue_small_isolates(api, direct_payload, direct_payload)
    await controller.run_once(app)
    async with app.state.db.write() as session:
        row = await session.get(Isolate, retiring)
        await execution.destroy_isolate(session, row, clock.now, app.state.settings)
        pending = select(AgentTask).where(AgentTask.status.not_in(execution.TASK_TERMINAL))
        tasks = sorted(await session.scalars(pending), key=lambda task: task.kind)
        assert [task.kind for task in tasks] == ["create", "destroy"]
        create, destroy = tasks
        assert create.isolate_id == creating
        create.deadline = destroy.deadline = clock.now
        await session.flush()
        ordered = [destroy, create] if destroy_first else tasks
        await execution._expire_tasks(session, ordered, clock.now, app.state.settings)
        assert create.status == destroy.status == "obsolete"
        assert create.error == ("cleanup_unconfirmed" if destroy_first else "create_timeout")
        assert destroy.error == "cleanup_unconfirmed"
        assert await session.scalar(pending) is None


@pytest.mark.parametrize(
    "settings", [{"controller_enabled": False, "agent_release_manifest": None}], indirect=True
)
@pytest.mark.parametrize("lease_expired", [False, True])
async def test_timeouts_bound_loaded_reservations(
    app, clock, agent, api, direct_payload, lease_expired
):
    """Reservations can far outnumber computers. Copy one reservation per
    machine and cross the batch boundary by one. Count live ORM objects
    to catch loading all reservations or keeping the previous group.

    A missed destroy also needs the computers in batches. Duplicate
    timeouts share a lookup and an obsolete one must be ignored.
    """
    size = 64 if lease_expired else 4
    await queue_small_isolates(api, direct_payload)
    await controller.run_once(app)
    async with app.state.db.write() as session:
        table = Computer.__table__
        current = dict((await session.execute(select(table))).mappings().one())
        ids = [str(uuid4()) for _ in range(size + 1)]
        if lease_expired:
            current["lease_expires_at"] = clock.now
        await session.execute(
            table.insert(), [dict(current, id=key, session_id=str(uuid4())) for key in ids]
        )
        table = Isolate.__table__
        source = dict((await session.execute(select(table))).mappings().one())
        assert source["reserved"]
        source["status"] = "ready"
        await session.execute(
            table.insert(), [dict(source, id=str(uuid4()), computer_id=key) for key in ids]
        )
        peak = {Computer: 0, Isolate: 0}

        @event.listens_for(session.sync_session, "loaded_as_persistent")
        def observe_loaded(db, row):
            model = type(row)
            if model in peak:
                live = sum(type(item) is model for item in db.identity_map.values())
                peak[model] = max(peak[model], live)

        if lease_expired:
            await execution.tick(session, clock.now, app.state.settings)
        else:
            tasks = [
                AgentTask(kind="destroy", status="dispatched", computer_id=key) for key in ids * 2
            ]
            tasks.append(AgentTask(kind="destroy", status="obsolete", computer_id=current["id"]))
            with query_budget(app, {"isolates"}, maximum=7) as queries:
                await execution._expire_tasks(session, tasks, clock.now, app.state.settings)
            assert sum(sql.startswith("SELECT") for sql in queries) == 2
            assert peak[Computer] == size
        assert peak[Isolate] == size
        online = select(Computer.id).where(Computer.online.is_(True))
        assert list(await session.scalars(online)) == [current["id"]]


@pytest.mark.parametrize("settings", [{"controller_enabled": False}], indirect=True)
async def test_timeout_withdraws_only_current_create(api, agent_api, app, clock, direct_payload):
    """Keep another live create and the expired isolate's earlier failed assignment.

    Recreate a previous obsolete create in the database. The next tick should
    withdraw just the new create and queue destruction on the live machine.
    """
    expired, live = await queue_small_isolates(api, direct_payload, direct_payload)
    await controller.run_once(app)
    claim = await agent_api.post("/agent/v1/tasks/claim", json={"wait_seconds": 0})
    ids = {row["isolate_id"]: row["id"] for row in claim.json()["tasks"]}
    old = str(uuid4())
    async with app.state.db.write() as session:
        (await session.get(Isolate, expired)).provisioning_deadline = clock.now
        table = AgentTask.__table__
        source = await session.execute(select(table).where(table.c.id == ids[expired]))
        previous = dict(source.mappings().one(), id=old, status="obsolete", error="prior")
        await session.execute(table.insert(), previous)

    await controller.run_once(app)
    async with app.state.db.read() as session:
        assert (await session.get(AgentTask, old)).error == "prior"
        assert (await session.get(AgentTask, ids[live])).status == "dispatched"
        current = await session.get(AgentTask, ids[expired])
        assert current.status == "obsolete" and current.error == "provisioning_timeout"
        destroy = select(AgentTask.isolate_id).where(AgentTask.kind == "destroy")
        assert (await session.scalars(destroy)).all() == [expired]


@pytest.mark.parametrize(
    "settings", [{"controller_enabled": False, "agent_release_manifest": None}], indirect=True
)
@pytest.mark.parametrize("complete_first", [False, True])
async def test_expiring_peers_leave_live_assignment_intact(
    api, agent_api, other_api, other_agent, client, app, clock, direct_payload, complete_first
):
    """Expire two leases together while a third assignment stays active.

    One or both creates are still in flight. Withdraw them together and queue one
    destroy per reservation immediately. Require one batch of eligibility
    checks and inserts. Use two agents to detect wrong session routing.
    Withdrawal without a new reason preserves the previous one.
    The next tick must reuse the same IDs.
    """
    first, live = await queue_small_isolates(api, direct_payload, direct_payload)
    (creating,) = await queue_small_isolates(other_api, direct_payload)
    await controller.run_once(app)
    path = "/agent/v1/tasks/claim"
    claim = await agent_api.post(path, json={"wait_seconds": 0})
    other = await client.post(path, headers=other_agent["headers"], json={"wait_seconds": 0})
    tasks = {
        item["isolate_id"]: item["id"] for item in claim.json()["tasks"] + other.json()["tasks"]
    }
    assert set(tasks) == {first, live, creating}
    if complete_first:
        offer = {"certificate": "", "candidates": []}
        assert (await agent_api.post(f"/agent/v1/isolates/{first}/offer", json=offer)).is_success
        assert (
            await api.post(f"/v1/isolates/{first}/transport", json={"transport": "http"})
        ).is_success
        assert (
            await agent_api.post(f"/agent/v1/tasks/{tasks[first]}/complete", json={})
        ).is_success
    async with app.state.db.write() as session:
        for key in (first, creating):
            (await session.get(Isolate, key)).expires_at = clock.now
        (await session.get(AgentTask, tasks[creating])).error = "prior"
        ticket = (await session.get(DirectExchange, live)).ticket
        assert ticket

    # One withdrawal, one destroy check and insert, global task scan.
    with (
        query_budget(app, {"direct_exchanges"}, maximum=1),
        query_budget(app, {"agent_tasks"}, maximum=4),
    ):
        async with app.state.db.write() as session:
            await execution.tick(session, clock.now, app.state.settings)
    destroy = select(AgentTask.id, AgentTask.isolate_id).where(AgentTask.kind == "destroy")
    async with app.state.db.read() as session:
        for job in await session.scalars(select(AgentTask).where(AgentTask.kind == "destroy")):
            owner = await session.get(Isolate, job.isolate_id)
            assert (job.computer_id, job.session_id) == (owner.computer_id, owner.session_id)
            assert job.status == "pending" and job.payload == {}
            assert job.created_at == clock.now
            assert job.deadline == clock.now + timedelta(
                seconds=app.state.settings.cancellation_timeout_seconds
            )
        jobs = sorted(await session.execute(destroy))
        assert sorted(job.isolate_id for job in jobs) == sorted([first, creating])
    await controller.run_once(app)
    async with app.state.db.read() as session:
        assert sorted(await session.execute(destroy)) == jobs
        for key in (first, creating):
            assert (await session.get(DirectExchange, key)).ticket is None
            row = await session.get(Isolate, key)
            assert row.status == "destroying" and row.reserved
        assert (await session.get(DirectExchange, live)).ticket == ticket
        assert (await session.get(AgentTask, tasks[live])).status == "dispatched"
        for key in (first, creating):
            task = await session.get(AgentTask, tasks[key])
            expected = "completed" if key == first and complete_first else "obsolete"
            assert task.status == expected and task.finished_at == clock.now
            if key == creating:
                assert task.error == "prior"


@pytest.mark.parametrize(
    "settings", [{"controller_enabled": False, "agent_release_manifest": None}], indirect=True
)
@pytest.mark.parametrize("released", [False, True])
async def test_tick_recovers_only_missing_destroys(
    api, agent, app, clock, direct_payload, isolate_payload, released
):
    """Check one batch containing an accepted destroy, a missing one and a lost session.

    Retire the last two tasks. Only the live reservation needs a replacement.
    Restore both destroying and failed rows with the full timeout. A released
    reservation can finish locally. A later timeout must still fail
    the outstanding reservations, even when every live task was already queued.
    """
    busy, missing, stale = await queue_small_isolates(
        api, direct_payload, isolate_payload, direct_payload
    )
    await controller.run_once(app)
    destroy = select(AgentTask).where(AgentTask.kind == "destroy")
    async with app.state.db.write() as session:
        for key in (busy, missing, stale):
            row = await session.get(Isolate, key)
            assert row.reserved
            await execution.destroy_isolate(session, row, clock.now, app.state.settings)
        if released:
            (await session.get(Isolate, missing)).status = "failed"
        row = await session.get(Isolate, stale)
        if released:
            await execution.release_reservation(session, row, clock.now)
        else:
            row.session_id = str(uuid4())
        for task in await session.scalars(destroy):
            if task.isolate_id == busy:
                task.status = "accepted"
                task.delivered_at = task.accepted_at = clock.now
                deadline = task.deadline
            else:
                task.status = "obsolete"
                task.finished_at = clock.now

    # One eligibility check, one insert, one deadline scan. No insert on retry.
    for maximum in (3, 2):
        with query_budget(app, {"agent_tasks"}, maximum=maximum):
            await controller.run_once(app)
    async with app.state.db.read() as session:
        tasks = list(await session.scalars(destroy))
        assert len(tasks) == 4
        (replacement,) = (task for task in tasks if task.status == "pending")
        assert (replacement.isolate_id, replacement.deadline) == (missing, deadline)
        stale_row = await session.get(Isolate, stale)
        assert stale_row.status == ("destroyed" if released else "destroying")
        assert stale_row.destroyed_at == (clock.now if released else None)

    clock.now = deadline
    await controller.run_once(app)
    async with app.state.db.read() as session:
        row = await session.get(Isolate, busy)
        assert row.status == "failed" and row.error == "cleanup_unconfirmed" and row.reserved
        assert all(task.status == "obsolete" for task in await session.scalars(destroy))
