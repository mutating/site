"""End-to-end checks for connections keyed by the installation UUID."""

from uuid import uuid4

import pytest

from throng_api.models import BenchmarkResult

from .conftest import connect_device, connection_payload

pytestmark = pytest.mark.anyio


async def test_a_new_connection_does_not_inherit_the_previous_benchmarks(
    api, other_api, client, app, bound_device
):
    """Benchset history follows pool moves within one binding and survives retirement.

    A fresh connection with the same computer UUID sees its own results. It can
    use a run ID from the archived connection without inheriting that run's data
    or aggregate invalidation.
    """
    computer_id = bound_device.binding["computer_id"]
    computer = f"/v1/computers/{computer_id}"
    history = f"{computer}/benchmark-results"
    agent = {"Authorization": f"Bearer {bound_device.binding['credential']}"}
    suite = {
        "run_id": str(uuid4()),
        "benchmarker_version": "0.0.2",
        "results": [{"benchmark_name": "single_core", "number": 10}],
        "aggregated_scores": {"pi_equivalent": 2},
    }
    uploaded = await client.put("/agent/v1/benchmark-results", headers=agent, json=suite)
    assert uploaded.status_code == 200, uploaded.text
    old_result = uploaded.json()[0]["id"]
    result_url = f"/v1/benchmark-results/{old_result}"
    corrected = await api.patch(result_url, json={"number": 11})
    assert corrected.status_code == 200, corrected.text

    company = await api.post("/v1/companies", json={"name": "Benchmark pool"})
    assert company.status_code == 201, company.text
    moved = await api.patch(
        f"/v1/connected-computers/{computer_id}/pool",
        json={"company_id": company.json()["id"], "expected_company_id": None},
    )
    assert moved.status_code == 200, moved.text
    assert (await api.get(history)).json() == [corrected.json()]

    unbound = await client.post(
        "/agent/v1/unbind",
        headers={**agent, "Idempotency-Key": str(uuid4())},
        json={"cleanup_confirmed": True},
    )
    assert unbound.status_code == 200, unbound.text
    revision = (await other_api.get(bound_device.path)).json()["revision"]
    replacement = await connect_device(other_api, computer_id, revision=revision)
    assert (await other_api.get(history)).json() == []
    assert (await other_api.get(history, params={"latest_only": False})).json() == []
    assert (await other_api.get(result_url)).status_code == 404
    assert (await other_api.patch(result_url, json={"number": 12})).status_code == 404
    assert (await other_api.delete(result_url)).status_code == 404

    replacement_agent = {"Authorization": f"Bearer {replacement.binding['credential']}"}
    recorded = await client.put(
        "/agent/v1/benchmark-results", headers=replacement_agent, json=suite
    )
    assert recorded.status_code == 200, recorded.text
    current = recorded.json()[0]
    assert current["id"] != old_result
    assert current["aggregated_scores"] == suite["aggregated_scores"]
    assert (await other_api.get(history)).json() == [current]
    async with app.state.db.read() as session:
        archived = await session.get(BenchmarkResult, old_result)
        assert archived is not None and archived.number == 11


@pytest.mark.parametrize("settings", [{"max_computer_diagnostics_bytes": 400}], indirect=True)
async def test_rebinding_keeps_diagnostics_with_the_original_pool(api, other_api, client, clock):
    """A retained report stays readable by its owner and uses only that pool's quota.

    Two reports together exceed the quota, so the first report of the new
    pool can succeed only if the previous pool's usage is kept separate.
    """
    computer_id, first_id, next_id = (str(uuid4()) for _ in range(3))
    path = f"/v1/computers/{computer_id}"
    key, next_key = f"agt_{uuid4().hex}", f"agt_{uuid4().hex}"
    first_agent = {"Authorization": f"Bearer {key}"}
    assert (await api.put(f"{path}/connection", json=connection_payload(key))).status_code == 200

    def record(identifier):
        return {"id": identifier, "created": clock.now.isoformat(), "message": "x" * 150}

    first = await client.put(
        f"/agent/v1/diagnostics/{first_id}", headers=first_agent, json=record(first_id)
    )
    assert first.status_code == 200, first.text
    released = await client.post(
        "/agent/v1/unbind",
        headers={**first_agent, "Idempotency-Key": str(uuid4())},
        json={"cleanup_confirmed": True},
    )
    assert released.status_code == 200, released.text
    revision = (await other_api.get(f"{path}/connection")).json()["revision"]
    joined = await other_api.put(
        f"{path}/connection", json=connection_payload(next_key, revision=revision)
    )
    assert joined.status_code == 200, joined.text

    next_report = await client.put(
        f"/agent/v1/diagnostics/{next_id}",
        headers={"Authorization": f"Bearer {next_key}"},
        json=record(next_id),
    )
    previous_owner = await api.get(f"{path}/diagnostics/{first_id}")
    current_owner = await other_api.get(f"{path}/diagnostics/{first_id}")
    assert (next_report.status_code, previous_owner.status_code, current_owner.status_code) == (
        200,
        200,
        404,
    )
    assert previous_owner.json() == record(first_id)


@pytest.mark.parametrize("operation", ["receipt", "diagnostic"])
async def test_task_history_follows_issuing_credential_across_agent_sessions(
    api, other_api, client, bound_device, isolate_payload, clock, operation
):
    """Keep late delivery available to the original key after a restart.

    A replacement key for the same computer UUID must not inherit the ability
    to confirm its previous pool's results or attach diagnostics to its tasks.
    """
    computer = bound_device.binding
    agent = {"Authorization": f"Bearer {computer['credential']}"}
    started = await client.post(
        "/agent/v1/session",
        headers={**agent, "Idempotency-Key": str(uuid4())},
        json={"clean_start": True},
    )
    assert started.status_code == 200, started.text
    session = started.json()["session_id"]
    assigned = await api.post(
        "/v1/isolates",
        headers={"Idempotency-Key": str(uuid4())},
        json={
            **isolate_payload,
            "architecture": "arm64",
            "runtime": "powercell-ubuntu-arm64-v1",
            "image": "ubuntu:24.04",
        },
    )
    assert assigned.status_code == 202, assigned.text
    claimed = await client.post(
        "/agent/v1/tasks/claim",
        headers={**agent, "X-Agent-Session": session},
        json={"wait_seconds": 2, "limit": 1},
    )
    assert claimed.status_code == 200, claimed.text
    (task,) = claimed.json()["tasks"]
    path = f"/agent/v1/tasks/{task['id']}"
    completed = await client.post(
        path + "/complete", headers={**agent, "X-Agent-Session": session}, json={}
    )
    assert completed.status_code == 200, completed.text
    restarted = await client.post(
        "/agent/v1/session",
        headers={**agent, "Idempotency-Key": str(uuid4())},
        json={"clean_start": True, "previous_session_id": session},
    )
    assert restarted.status_code == 200, restarted.text
    assert restarted.json()["session_id"] != session

    async def historical_request(headers):
        if operation == "receipt":
            return await client.post(
                path + "/receipt", headers={**headers, "X-Agent-Session": session}, json={}
            )
        identifier = str(uuid4())
        return await client.put(
            f"/agent/v1/diagnostics/{identifier}",
            headers=headers,
            json={
                "id": identifier,
                "created": clock.now.isoformat(),
                "message": "A late task report",
                "task_id": task["id"],
                "session_id": session,
            },
        )

    original = await historical_request(agent)
    assert original.status_code == 200, original.text
    unbound = await client.post(
        "/agent/v1/unbind",
        headers={**agent, "Idempotency-Key": str(uuid4())},
        json={"cleanup_confirmed": True},
    )
    assert unbound.status_code == 200, unbound.text
    revision = (await other_api.get(bound_device.path)).json()["revision"]
    replacement = await connect_device(other_api, computer["computer_id"], revision=revision)
    denied = await historical_request(
        {"Authorization": f"Bearer {replacement.binding['credential']}"}
    )
    assert denied.status_code == 404, denied.text


async def test_connection_replay_and_reattachment(client, api):
    """A lost reply, a change of key and a delayed request share one computer ID.

    Replaying the first connection must match the persisted binding. Unbind must
    retire that attempt even if its original PUT arrives after the transaction.
    """
    computer_id = str(uuid4())
    path = f"/v1/computers/{computer_id}/connection"
    first_key, next_key = f"agt_{uuid4().hex}", f"agt_{uuid4().hex}"
    original = connection_payload(first_key)
    first = await api.put(path, json=original)
    assert first.status_code == 200, first.text
    assert first.json()["computer_id"] == computer_id
    assert "credential" not in first.json()

    replay = await api.put(path, json=original)
    assert replay.status_code == 200, replay.text
    assert replay.json() == first.json()
    changed_retry = await api.put(path, json={**original, "name": "Different computer name"})
    assert changed_retry.status_code == 409, changed_retry.text
    assert changed_retry.json()["code"] == "connection_request_changed"
    conflict = await api.put(path, json=connection_payload(next_key))
    assert conflict.status_code == 409
    agent = {"Authorization": f"Bearer {first_key}"}
    session = await client.get("/agent/v1/session", headers=agent)
    assert session.status_code == 200, session.text
    assert session.json()["computer_id"] == computer_id

    unbound = await client.post(
        "/agent/v1/unbind",
        headers={**agent, "Idempotency-Key": str(uuid4())},
        json={"cleanup_confirmed": True},
    )
    assert unbound.status_code == 200, unbound.text
    delayed = await api.put(path, json=original)
    assert delayed.status_code == 409
    revision = await api.get(path)
    assert revision.status_code == 200, revision.text
    reattached = await api.put(
        path, json=connection_payload(next_key, revision=revision.json()["revision"])
    )
    assert reattached.status_code == 200, reattached.text
    assert reattached.json()["computer_id"] == computer_id
    assert (await client.get("/agent/v1/session", headers=agent)).status_code == 401
    roster = await api.get("/v1/connected-computers")
    assert [item["id"] for item in roster.json()["items"]] == [computer_id]


@pytest.mark.parametrize("committed", [False, True])
async def test_cancel_retires_an_uncertain_connection(client, api, other_user, committed):
    """Cancel a delayed PUT or a committed PUT whose reply the Mac never received.

    In either order the next account can use the same UUID, and a repeated
    cancellation leaves that newer binding in place.
    """
    computer_id = str(uuid4())
    path = f"/v1/computers/{computer_id}/connection"
    payload = connection_payload(f"agt_{uuid4().hex}")
    attempt = {field: payload[field] for field in ("expected_revision", "credential_hash")}
    if committed:
        assert (await api.put(path, json=payload)).status_code == 200

    headers = other_user["headers"]
    cancelled = await client.request("DELETE", path, json=attempt, headers=headers)
    if committed:
        assert cancelled.status_code == 409, cancelled.text
        cancelled = await api.request("DELETE", path, json=attempt)
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json() == {"unbound": True, "computer_id": computer_id}
    delayed = await api.put(path, json=payload)
    assert delayed.status_code == 409, delayed.text
    revision = (await api.get(path)).json()["revision"]

    fresh_key = f"agt_{uuid4().hex}"
    fresh = await client.put(
        path, json=connection_payload(fresh_key, revision=revision), headers=headers
    )
    assert fresh.status_code == 200, fresh.text
    assert (await api.request("DELETE", path, json=attempt)).json() == cancelled.json()
    session = await client.get(
        "/agent/v1/session", headers={"Authorization": f"Bearer {fresh_key}"}
    )
    assert session.status_code == 200, session.text


async def test_cancel_before_first_attachment_retires_only_the_exact_attempt(api):
    """Cancel an unseen PUT without publishing a computer or rejecting another attempt.

    A client that has already prepared a different key at the same revision
    should be able to connect even if the cancelled request arrives first.
    """
    path = f"/v1/computers/{uuid4()}/connection"
    abandoned = connection_payload(f"agt_{uuid4().hex}")
    other = connection_payload(f"agt_{uuid4().hex}")
    cancellation = {key: abandoned[key] for key in ("expected_revision", "credential_hash")}
    cancelled = await api.request("DELETE", path, json=cancellation)
    assert cancelled.status_code == 200, cancelled.text
    assert (await api.get("/v1/connected-computers")).json()["total"] == 0
    delayed = await api.put(path, json=abandoned)
    assert delayed.status_code == 409, delayed.text
    attached = await api.put(path, json=other)
    assert attached.status_code == 200, attached.text


@pytest.mark.parametrize("new_attempt", [False, True])
async def test_cancel_can_retire_own_attempt_after_losing_pool_access(
    api, other_api, client, user, new_attempt
):
    """A registrar can retire a pending or unused committed attempt after leaving the pool.

    Cancelling a new attempt preserves the original credential and fences its delayed PUT.
    """
    company = await other_api.post("/v1/companies", json={"name": "Compute pool"})
    assert company.status_code == 201, company.text
    company_id = company.json()["id"]
    membership = {
        "company_id": company_id,
        "user_id": user["id"],
        "role": "user",
        "permissions": ["resources.manage"],
    }
    member = await other_api.post("/v1/memberships", json=membership)
    assert member.status_code == 201, member.text
    computer_id = str(uuid4())
    path = f"/v1/computers/{computer_id}/connection"
    key = f"agt_{uuid4().hex}"
    payload = connection_payload(key, company_id=company_id)
    assert (await api.put(path, json=payload)).status_code == 200
    assert (await other_api.delete(f"/v1/memberships/{member.json()['id']}")).status_code == 204

    if new_attempt:
        revision = (await api.get(path)).json()["revision"]
        payload = connection_payload(f"agt_{uuid4().hex}", revision=revision, company_id=company_id)
        refused = await api.put(path, json=payload)
        assert refused.status_code == 404, refused.text

    attempt = {field: payload[field] for field in ("expected_revision", "credential_hash")}
    cancelled = await api.request("DELETE", path, json=attempt)
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json() == {"unbound": True, "computer_id": computer_id}

    if new_attempt:
        restored = await other_api.post("/v1/memberships", json=membership)
        assert restored.status_code == 201, restored.text
        delayed = await api.put(path, json=payload)
        assert delayed.status_code == 409, delayed.text
        assert delayed.json()["code"] == "connection_attempt_cancelled"
        roster = (await api.get("/v1/connected-computers")).json()
        assert roster["items"][0]["pool"]["company_id"] == company_id
        session = await client.get("/agent/v1/session", headers={"Authorization": f"Bearer {key}"})
        assert session.status_code == 200, session.text
        return

    revision = (await api.get(path)).json()["revision"]
    fresh = await api.put(path, json=connection_payload(f"agt_{uuid4().hex}", revision=revision))
    assert fresh.status_code == 200, fresh.text


@pytest.mark.parametrize("advance_with_inventory", [False, True])
async def test_cancelling_an_attempt_with_a_reused_key_preserves_the_original_binding(
    api, client, advance_with_inventory
):
    """A matching key and current revision alone cannot identify a committed attempt."""
    computer = f"/v1/computers/{uuid4()}"
    path = f"{computer}/connection"
    key = f"agt_{uuid4().hex}"
    attached = await api.put(path, json=connection_payload(key))
    assert attached.status_code == 200, attached.text
    revision = (await api.get(path)).json()["revision"]
    changed = connection_payload(key, revision=revision, name="Revised setup")
    refused = await api.put(path, json=changed)
    assert refused.status_code == 409, refused.text
    assert refused.json()["code"] == "connection_request_changed"
    cancel = {field: changed[field] for field in ("expected_revision", "credential_hash")}

    if advance_with_inventory:
        updated = await api.patch(computer, json={"name": "Managed Mac"})
        assert updated.status_code == 200, updated.text
    else:
        first_cancel = await api.request("DELETE", path, json=cancel)
        assert first_cancel.status_code == 200, first_cancel.text
    cancelled = await api.request("DELETE", path, json=cancel)
    assert cancelled.status_code == 200, cancelled.text
    assert (await api.get(path)).json()["revision"] == revision + int(advance_with_inventory)

    session = await client.get("/agent/v1/session", headers={"Authorization": f"Bearer {key}"})
    assert session.status_code == 200, session.text
    assert session.json()["computer_id"] == attached.json()["computer_id"]


async def test_connection_respects_pool_and_account_ownership(client, api, other_user):
    """Sharing the UUID or a matching hash cannot reassign someone else's pool.

    The requested organization is checked before the server publishes a new
    computer. A failed attempt leaves that UUID available for a valid request.
    """
    computer_id = str(uuid4())
    path = f"/v1/computers/{computer_id}/connection"
    payload = connection_payload(f"agt_{uuid4().hex}")
    company = await client.post(
        "/v1/companies", headers=other_user["headers"], json={"name": "Bob's company"}
    )
    assert company.status_code == 201, company.text
    denied = await api.put(path, json={**payload, "company_id": company.json()["id"]})
    assert denied.status_code == 404, denied.text
    first = await api.put(path, json=payload)
    assert first.status_code == 200, first.text
    repeated_by_another_account = await client.put(
        path, json=payload, headers=other_user["headers"]
    )
    assert repeated_by_another_account.status_code == 409
    roster = await api.get("/v1/connected-computers")
    assert roster.json()["items"][0]["pool"]["company_id"] is None


async def test_second_local_account_can_cancel_its_refused_attempt(client, api, other_user):
    """Two local accounts may sign in with the same installation UUID."""
    computer_id = str(uuid4())
    path = f"/v1/computers/{computer_id}/connection"
    owner_key = f"agt_{uuid4().hex}"
    attached = await api.put(path, json=connection_payload(owner_key))
    assert attached.status_code == 200, attached.text
    revision = (await api.get(path)).json()["revision"]
    headers = other_user["headers"]
    refused_attempt = connection_payload(f"agt_{uuid4().hex}", revision=revision)
    refused = await client.put(path, json=refused_attempt, headers=headers)
    assert refused.status_code == 409, refused.text

    cancel = {field: refused_attempt[field] for field in ("expected_revision", "credential_hash")}
    cancelled = await client.request("DELETE", path, json=cancel, headers=headers)
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json() == {"unbound": True, "computer_id": computer_id}
    assert (await api.get(path)).json()["revision"] == revision
    session = await client.get(
        "/agent/v1/session", headers={"Authorization": f"Bearer {owner_key}"}
    )
    assert session.status_code == 200, session.text


@pytest.mark.parametrize("different_account", [False, True])
async def test_a_released_computer_uses_fresh_connection_defaults(
    api, other_api, client, capacity_report, resource_type, different_account
):
    """A released computer connects to a new pool with fresh inventory state.

    A fresh connection is enabled and exposes no previous capacity report or
    timestamps even before starting its first session, for either account.
    The old pool's custom inventory stays in the ledger as archived capacity.
    """
    computer_id = str(uuid4())
    computer = f"/v1/computers/{computer_id}"
    path = f"{computer}/connection"
    key = f"agt_{uuid4().hex}"
    company = await api.post("/v1/companies", json={"name": "Previous pool"})
    assert company.status_code == 201, company.text
    payload = {**connection_payload(key), "company_id": company.json()["id"]}
    assert (await api.put(path, json=payload)).status_code == 200
    custom = await api.post(
        f"{computer}/resources", json={"resource_type_id": resource_type["id"], "total": 12}
    )
    assert custom.status_code == 201, custom.text
    resource = f"/v1/computer-resources/{custom.json()['id']}"
    agent = {"Authorization": f"Bearer {key}"}
    session = await client.post(
        "/agent/v1/session",
        headers={**agent, "Idempotency-Key": str(uuid4())},
        json={"clean_start": True},
    )
    assert session.status_code == 200, session.text
    report = await client.post(
        "/agent/v1/capacity",
        headers={
            **agent,
            "Idempotency-Key": str(uuid4()),
            "X-Agent-Session": session.json()["session_id"],
        },
        json={**capacity_report, "network_enabled": True, "internet_only": False},
    )
    assert report.status_code == 200, report.text
    assert (await api.patch(computer, json={"enabled": False})).status_code == 200
    unbound = await client.post(
        "/agent/v1/unbind",
        headers={**agent, "Idempotency-Key": str(uuid4())},
        json={"cleanup_confirmed": True},
    )
    assert unbound.status_code == 200, unbound.text

    new_api = other_api if different_account else api
    revision = (await new_api.get(path)).json()["revision"]
    new_key = f"agt_{uuid4().hex}"
    attached = await new_api.put(path, json=connection_payload(new_key, revision=revision))
    assert attached.status_code == 200, attached.text
    inventory = await new_api.get(computer)
    assert inventory.status_code == 200, inventory.text
    state = inventory.json()
    assert state["enabled"] is True
    assert state["default_isolation"] == "vm"
    assert state["network_enabled"] is False
    assert state["internet_only"] is True
    assert not state["online"] and not state["accepting_work"]
    assert state["session_id"] is None
    assert state["capacity_revision"] == -1
    for field in (
        "capacity_report",
        "target_cpu",
        "target_memory",
        "target_disk",
        "last_seen_at",
        "lease_expires_at",
    ):
        assert state[field] is None, (field, state[field])
    resources = await new_api.get(f"{computer}/resources")
    assert resources.status_code == 200, resources.text
    assert len(resources.json()) == 2
    assert (await new_api.get(resource)).status_code == 404
    restored = await new_api.post(
        f"{computer}/resources", json={"resource_type_id": resource_type["id"], "total": 3}
    )
    assert restored.status_code == 201, restored.text
    assert restored.json()["id"] == custom.json()["id"]
    assert restored.json()["total"] == 3


async def test_restart_replaces_only_the_accounts_unused_connection(client, api, other_user):
    """Restart after a lost reply replaces the discarded key at the same UUID.

    A used connection offers account recovery only to its owner at the
    current revision. The conflict leaves the device session intact.
    """
    computer_id = str(uuid4())
    path = f"/v1/computers/{computer_id}/connection"
    original_key, replacement_key = f"agt_{uuid4().hex}", f"agt_{uuid4().hex}"
    assert (await api.put(path, json=connection_payload(original_key))).status_code == 200
    revision = (await api.get(path)).json()["revision"]
    replacement = connection_payload(replacement_key, revision=revision, name="Renamed Mac")
    denied = await client.put(path, json=replacement, headers=other_user["headers"])
    assert denied.status_code == 409, denied.text

    restarted = await api.put(path, json=replacement)
    assert restarted.status_code == 200, restarted.text
    assert restarted.json()["computer_id"] == computer_id
    original_agent = {"Authorization": f"Bearer {original_key}"}
    assert (await client.get("/agent/v1/session", headers=original_agent)).status_code == 401
    agent = {"Authorization": f"Bearer {replacement_key}"}
    active = await client.post(
        "/agent/v1/session",
        headers={**agent, "Idempotency-Key": str(uuid4())},
        json={"clean_start": True},
    )
    assert active.status_code == 200, active.text
    current = (await api.get(path)).json()["revision"]
    conflict = await api.put(path, json=connection_payload(original_key, revision=current))
    assert conflict.status_code == 409, conflict.text
    assert conflict.json().get("code") == "computer_recovery_required"
    header = "X-PowerCell-Recovery-Fingerprint"
    assert conflict.headers.get(header) == replacement["credential_hash"]
    denied = await client.put(
        path, json=connection_payload(original_key, revision=current), headers=other_user["headers"]
    )
    assert denied.status_code == 409, denied.text
    assert denied.json().get("code") != "computer_recovery_required"
    assert header not in denied.headers
    stale = await api.put(path, json=connection_payload(original_key, revision=current - 1))
    assert stale.status_code == 409, stale.text
    assert stale.json().get("code") != "computer_recovery_required"
    assert header not in stale.headers
    session = await client.get("/agent/v1/session", headers=agent)
    assert session.json()["session_id"] == active.json()["session_id"]


async def test_reconnect_after_ownership_change_uses_the_existing_pool(api, client, other_user):
    """An ownership update retires old attempts and keeps the approved pool.

    The new pool's administrator can reconnect even when the ownership remains
    and the previous credential has been removed.
    """
    computer_id = str(uuid4())
    path = f"/v1/computers/{computer_id}/connection"
    old_key, new_key = f"agt_{uuid4().hex}", f"agt_{uuid4().hex}"
    assert (await api.put(path, json=connection_payload(old_key))).status_code == 200
    before = (await api.get(path)).json()["revision"]
    owners = (await api.get("/v1/computer-ownerships")).json()
    company = await api.post("/v1/companies", json={"name": "New pool"})
    assert company.status_code == 201, company.text
    company_id = company.json()["id"]
    changed = await api.patch(
        f"/v1/computer-ownerships/{owners[0]['id']}", json={"company_id": company_id}
    )
    assert changed.status_code == 200, changed.text

    late = await api.put(path, json=connection_payload(new_key, revision=before, assign_pool=False))
    assert late.status_code == 409, late.text
    after = (await api.get(path)).json()["revision"]
    other_headers = other_user["headers"]
    other_attempt = connection_payload(f"agt_{uuid4().hex}", revision=after, assign_pool=False)
    denied = await client.put(path, headers=other_headers, json=other_attempt)
    assert denied.status_code == 404, denied.text
    cancel = {field: other_attempt[field] for field in ("expected_revision", "credential_hash")}
    cancelled = await client.request("DELETE", path, headers=other_headers, json=cancel)
    assert cancelled.status_code == 200, cancelled.text
    assert (await api.get(path)).json()["revision"] == after
    joined = await api.post(
        "/v1/memberships",
        json={
            "company_id": company_id,
            "user_id": other_user["id"],
            "role": "user",
            "permissions": ["resources.manage"],
        },
    )
    assert joined.status_code == 201, joined.text
    delayed = await client.put(path, headers=other_headers, json=other_attempt)
    assert delayed.status_code == 409, delayed.text
    assert delayed.json()["code"] == "connection_attempt_cancelled"
    fresh = await api.put(
        path, json=connection_payload(new_key, revision=after, company_id=company_id)
    )
    assert fresh.status_code == 200, fresh.text
    assert fresh.json()["computer_id"] == computer_id
    owners = (await api.get("/v1/computer-ownerships")).json()
    assert [owner["company_id"] for owner in owners] == [company_id]


async def test_cancelling_a_pending_attempt_keeps_the_committed_attempt_cancellable(api, client):
    """Two local users of the same account can retire their exact attempts independently."""
    path = f"/v1/computers/{uuid4()}/connection"
    old_key = f"agt_{uuid4().hex}"
    initial = connection_payload(old_key)
    attached = await api.put(path, json=initial)
    assert attached.status_code == 200, attached.text
    revision = (await api.get(path)).json()["revision"]

    pending = connection_payload(f"agt_{uuid4().hex}", revision=revision)
    cancel_pending = {field: pending[field] for field in ("expected_revision", "credential_hash")}
    for _ in range(2):
        cancelled = await api.request("DELETE", path, json=cancel_pending)
        assert cancelled.status_code == 200, cancelled.text
    delayed = await api.put(path, json=pending)
    assert delayed.status_code == 409, delayed.text

    cancel_initial = {field: initial[field] for field in ("expected_revision", "credential_hash")}
    cancelled = await api.request("DELETE", path, json=cancel_initial)
    assert cancelled.status_code == 200, cancelled.text
    session = await client.get("/agent/v1/session", headers={"Authorization": f"Bearer {old_key}"})
    assert session.status_code == 401, session.text
    assert (await api.get(path)).json()["revision"] == revision + 1


async def test_computer_deletion_keeps_the_last_connection_revision(api, client):
    """Deleting a computer retires its old request even when the row is gone.

    A deliberate reconnect can use the same UUID with a fresh revision. Repeat
    deletion to verify that the revision stays monotonic across recreations.
    """
    computer_id = str(uuid4())
    computer = f"/v1/computers/{computer_id}"
    path = f"{computer}/connection"
    expected_revision = 0
    for _ in range(2):
        key = f"agt_{uuid4().hex}"
        payload = connection_payload(key, revision=expected_revision)
        assert (await api.put(path, json=payload)).status_code == 200
        assert (await api.delete(computer)).status_code == 204
        assert (await api.get(computer)).status_code == 404
        delayed = await api.put(path, json=payload)
        assert delayed.status_code == 409, delayed.text
        assert delayed.json()["code"] == "computer_connection_changed"
        assert (
            await client.get("/agent/v1/session", headers={"Authorization": f"Bearer {key}"})
        ).status_code == 401
        revision = (await api.get(path)).json()["revision"]
        assert revision > expected_revision
        expected_revision = revision


async def test_delayed_connection_requests_preserve_pool_move(api, client):
    """A pool move fences delayed changes while preserving exact replay."""
    computer_id = str(uuid4())
    path = f"/v1/computers/{computer_id}/connection"
    key = f"agt_{uuid4().hex}"
    initial = connection_payload(key)
    assert (await api.put(path, json=initial)).status_code == 200
    before = (await api.get(path)).json()["revision"]
    restart = connection_payload(f"agt_{uuid4().hex}", revision=before)
    company = await api.post("/v1/companies", json={"name": "New placement"})
    assert company.status_code == 201, company.text
    company_id = company.json()["id"]
    moved = await api.patch(
        f"/v1/connected-computers/{computer_id}/pool",
        json={"company_id": company_id, "expected_company_id": None},
    )
    assert moved.status_code == 200, moved.text
    replay = await api.put(path, json=initial)
    assert replay.status_code == 200, replay.text
    delayed = await api.put(path, json=restart)
    assert delayed.status_code == 409, delayed.text
    assert delayed.json()["code"] == "computer_connection_changed"
    cancel = {field: initial[field] for field in ("expected_revision", "credential_hash")}
    cancelled = await api.request("DELETE", path, json=cancel)
    assert cancelled.status_code == 200, cancelled.text
    agent = {"Authorization": f"Bearer {key}"}
    assert (await client.get("/agent/v1/session", headers=agent)).status_code == 200
    roster = (await api.get("/v1/connected-computers")).json()
    assert [item["pool"]["company_id"] for item in roster["items"]] == [company_id]


@pytest.mark.parametrize("interface", ["computer", "resources"])
async def test_delayed_restart_preserves_newer_inventory_and_admin_policy(api, interface):
    """Reject stale inventory writes after both ways of editing a Mac's capacity.

    A fresh connection may change its inventory and still respects an
    administrator's explicit decision to keep the computer disabled.
    """
    computer = f"/v1/computers/{uuid4()}"
    path = f"{computer}/connection"
    assert (await api.put(path, json=connection_payload(f"agt_{uuid4().hex}"))).status_code == 200
    revision = (await api.get(path)).json()["revision"]
    next_key = f"agt_{uuid4().hex}"
    if interface == "computer":
        changed = await api.patch(
            computer, json={"cpu_millis": 500, "name": "Managed Mac", "enabled": False}
        )
    else:
        rows = (await api.get(f"{computer}/resources")).json()
        cpu = next(row for row in rows if row["resource_type"]["code"] == "cpu")
        changed = await api.patch(f"/v1/computer-resources/{cpu['id']}", json={"total": 500})
    assert changed.status_code == 200, changed.text

    delayed = await api.put(path, json=connection_payload(next_key, revision=revision))
    assert delayed.status_code == 409, delayed.text
    inventory = (await api.get(computer)).json()
    assert inventory["cpu_millis"] == 500
    if interface == "computer":
        assert inventory["name"] == "Managed Mac"
        assert not inventory["enabled"]
        revision = (await api.get(path)).json()["revision"]
        fresh = await api.put(path, json=connection_payload(next_key, revision=revision))
        assert fresh.status_code == 200, fresh.text
        assert not (await api.get(computer)).json()["enabled"]


@pytest.mark.parametrize("change", ["add", "update", "delete"])
async def test_delayed_connection_respects_custom_inventory_edits(
    api, client, bound_device, resource_type, change
):
    """Retire an in-flight reconnect after any custom inventory edit on a released Mac.

    An older draft must not archive an administrator's new or edited resource,
    or reconnect using a revision that predates a deletion.
    """
    computer = bound_device.binding
    inventory = f"/v1/computers/{computer['computer_id']}/resources"
    unbound = await client.post(
        "/agent/v1/unbind",
        headers={
            "Authorization": f"Bearer {computer['credential']}",
            "Idempotency-Key": str(uuid4()),
        },
        json={"cleanup_confirmed": True},
    )
    assert unbound.status_code == 200, unbound.text
    data = {"resource_type_id": resource_type["id"], "total": 2}
    if change != "add":
        created = await api.post(inventory, json=data)
        assert created.status_code == 201, created.text
        resource = f"/v1/computer-resources/{created.json()['id']}"
    revision = (await api.get(bound_device.path)).json()["revision"]
    draft = connection_payload(f"agt_{uuid4().hex}", revision=revision)

    if change == "add":
        changed = await api.post(inventory, json=data)
        assert changed.status_code == 201, changed.text
    elif change == "update":
        changed = await api.patch(resource, json={"total": 3})
        assert changed.status_code == 200, changed.text
    else:
        changed = await api.delete(resource)
        assert changed.status_code == 204, changed.text

    delayed = await api.put(bound_device.path, json=draft)
    assert delayed.status_code == 409, delayed.text
    assert delayed.json()["code"] == "computer_connection_changed"
    rows = (await api.get(inventory)).json()
    custom = [row["total"] for row in rows if row["resource_type"]["id"] == resource_type["id"]]
    assert custom == {"add": [2], "update": [3], "delete": []}[change]
