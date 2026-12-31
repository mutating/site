"""An account can retire a device permanently without deleting its history."""

import asyncio
import json
from datetime import timedelta
from uuid import uuid4

import pytest

from throng_api.models import AgentTask, BenchmarkResult, Computer, ConnectionState

from .conftest import connect_device, connection_payload, report_capacity

pytestmark = pytest.mark.anyio

ROSTER = "/v1/connected-computers"


def agent_key(device):
    """Authenticate as the installation whose key should be retired."""
    return {"Authorization": "Bearer " + device.binding["credential"]}


async def forget(api, identifier, revision=1, key=None):
    """Submit a confirmed roster revision and reuse the supplied retry key."""
    return await api.post(
        f"{ROSTER}/{identifier}/forget",
        headers={"Idempotency-Key": key or str(uuid4())},
        json={"expected_revision": revision},
    )


def forgotten(response, status=401):
    """Check the machine-readable retirement signal and its HTTP status."""
    assert response.status_code == status, response.text
    assert response.json()["code"] == "computer_forgotten"


@pytest.mark.parametrize("action", ["forget", "detach"])
async def test_legacy_emergency_on_another_os_preserves_revocation(
    app, api, client, tmp_path, action
):
    """Preserve the revoked key response when a different platform requires an update."""
    identifier = str(uuid4())
    headers = agent_key(await connect_device(api, identifier))
    manifest = tmp_path / "manifest.json"
    app.state.settings.agent_release_manifest = manifest
    channels = {
        "macos": {"minimum": "0.0.0-macos", "emergency": "0.0.0-macos"},
        "android": {"minimum": "1.1.0-android", "emergency": "1.1.0-android"},
    }
    manifest.write_text(json.dumps({"releases": channels}))
    url = "/agent/v1/session"
    headers["Idempotency-Key"] = str(uuid4())
    handshake = {"protocol_version": 1, "clean_start": True}
    assert (await client.post(url, headers=headers, json=handshake)).status_code == 200
    if action == "forget":
        assert (await forget(api, identifier)).status_code == 204
    else:
        ownerships = (await api.get("/v1/computer-ownerships")).json()
        owner = next(row for row in ownerships if row["computer_id"] == identifier)
        assert (await api.delete(f"/v1/computer-ownerships/{owner['id']}")).status_code == 204
    lookup = await client.get(url, headers=headers)
    manifest.unlink()
    replay = await client.post(url, headers=headers, json=handshake)
    for response in (lookup, replay):
        assert response.status_code == 401
        if action == "forget":
            forgotten(response)
        assert "X-Compute-Update" not in response.headers


@pytest.mark.parametrize("pool", ["personal", "company", "unassigned"])
async def test_forget_retires_uuid_and_agent_but_preserves_history(
    api, other_api, client, company, user, app, pool
):
    """Exercise all three pool states, duplicate submissions and a fresh enrollment."""
    identifier = str(uuid4())
    company_id = company["id"] if pool == "company" else None
    device = await connect_device(
        api, identifier, assign_pool=pool != "unassigned", company_id=company_id
    )
    headers = agent_key(device)
    path = f"/v1/computers/{identifier}"
    owner = f"companies/{company_id}" if company_id else f"users/{user['id']}"
    suite = {
        "run_id": str(uuid4()),
        "benchmarker_version": "1.0.0",
        "results": [{"benchmark_name": "single_core", "number": 42}],
        "aggregated_scores": {"pi_equivalent": 2},
    }
    upload = await client.put("/agent/v1/benchmark-results", headers=headers, json=suite)
    assert upload.status_code == 200, upload.text
    result_id = upload.json()[0]["id"]
    record = (await api.get(ROSTER, params={"computer_id": identifier})).json()["items"][0]
    assert record["connection_revision"] == 1
    assert (await forget(other_api, identifier)).status_code == 404
    key = str(uuid4())
    first, retry = await asyncio.gather(*(forget(api, identifier, key=key) for _ in range(2)))
    assert first.status_code == retry.status_code == 204, first.text
    assert (await forget(api, identifier, key=key, revision=2)).status_code == 409
    assert (await forget(other_api, identifier, key=key)).status_code == 404
    assert (await api.get(ROSTER)).json() == {"items": [], "total": 0, "online": 0}
    assert (await api.get(f"{ROSTER}/{identifier}/position")).json() is None
    assert (await api.get("/v1/computers")).json() == []
    assert (await api.get(f"/v1/{owner}/resources/summary")).json()["computer_count"] == 0
    for url in [
        path,
        f"{path}/resources",
        f"{path}/benchmark-results",
        f"/v1/benchmark-results/{result_id}",
    ]:
        assert (await api.get(url)).status_code == 404
    async with app.state.db.read() as session:
        assert (await session.get(Computer, identifier)).deleted_at is not None
        assert (await session.get(ConnectionState, identifier)).revision == 2
        archived = await session.get(BenchmarkResult, result_id)
        assert archived.archived_revision == 1 and archived.number == 42

    headers["Idempotency-Key"] = key
    forgotten(await client.get("/agent/v1/session", headers=headers))
    forgotten(
        await client.post(
            "/agent/v1/session",
            headers=headers,
            json={"protocol_version": 1, "clean_start": True},
        )
    )
    forgotten(await client.post("/agent/v1/heartbeat", headers=headers))
    forgotten(await client.post("/agent/v1/tasks/claim", headers=headers, json={"wait_seconds": 0}))
    forgotten(await client.put("/agent/v1/benchmark-results", headers=headers, json=suite))
    forgotten(await client.put(f"/agent/v1/diagnostics/{uuid4()}", headers=headers, content=b""))
    forgotten(
        await client.post("/agent/v1/unbind", headers=headers, json={"cleanup_confirmed": True})
    )
    forgotten(await client.get(f"/agent/v1/artifacts/{uuid4()}/content", headers=headers))
    for account in [api, other_api]:
        forgotten(await account.get(device.path), 409)
        for revision in [0, 1, 2, 3]:
            forgotten(
                await account.put(
                    device.path,
                    json=connection_payload(f"agt_{uuid4().hex}", revision=revision),
                ),
                409,
            )
        forgotten(
            await account.request(
                "DELETE",
                device.path,
                json={"expected_revision": 0, "protocol_version": 1},
            ),
            409,
        )
        forgotten(
            await account.post(
                f"{path}/unbind",
                headers={"Idempotency-Key": key},
                json={
                    "expected_revision": 1,
                    "protocol_version": 1,
                    "cleanup_confirmed": True,
                },
            ),
            409,
        )

    new_id = str(uuid4())
    refused = await api.put(
        f"/v1/computers/{new_id}/connection",
        json=connection_payload(device.binding["credential"]),
    )
    assert refused.status_code == 409
    new_device = await connect_device(api, new_id)
    assert (await api.get(f"/v1/computers/{new_id}/benchmark-results")).json() == []
    assert (await client.get("/agent/v1/session", headers=agent_key(new_device))).status_code == 200
    forgotten(await client.get("/agent/v1/session", headers=headers))


async def test_only_connected_account_can_forget_even_after_membership_loss(
    api, other_api, user, client
):
    """Allow the connecting user to retire a device without exposing organization data."""
    company_id = (await other_api.post("/v1/companies", json={"name": "Shared"})).json()["id"]
    membership = await other_api.post(
        "/v1/memberships",
        json={
            "company_id": company_id,
            "user_id": user["id"],
            "role": "admin",
        },
    )
    identifier = str(uuid4())
    device = await connect_device(api, identifier, company_id=company_id)
    assert "connection_revision" not in (await other_api.get(f"/v1/computers/{identifier}")).json()
    assert (await forget(other_api, identifier)).status_code == 404
    assert (await other_api.delete(f"/v1/memberships/{membership.json()['id']}")).status_code == 204
    assert (await api.get(f"/v1/computers/{identifier}")).status_code == 404
    row = (await api.get(ROSTER)).json()["items"][0]
    assert not row["can_move"] and row["pool"] is None
    assert (await forget(api, identifier, row["connection_revision"])).status_code == 204
    forgotten(await client.get("/agent/v1/session", headers=agent_key(device)))
    assert (await other_api.get(f"/v1/companies/{company_id}")).json()["computer_count"] == 0


async def test_forget_after_ownership_was_removed(api, client):
    """Recognize the last key even when a pool administrator already removed ownership."""
    identifier = str(uuid4())
    device = await connect_device(api, identifier)
    ownership = (await api.get("/v1/computer-ownerships")).json()[0]
    assert (await api.delete(f"/v1/computer-ownerships/{ownership['id']}")).status_code == 204
    assert (await forget(api, identifier)).status_code == 204
    forgotten(await client.get("/agent/v1/session", headers=agent_key(device)))


async def test_forget_recognizes_an_installation_with_an_already_removed_key(api, client, app):
    """An unpooled account entry can outlive the key cleared when ownership ended."""
    identifier = str(uuid4())
    first = await connect_device(api, identifier)
    retry = {
        **agent_key(first),
        "X-PowerCell-Installation": identifier,
        "Idempotency-Key": str(uuid4()),
    }
    data = {"cleanup_confirmed": True}
    assert (await client.post("/agent/v1/unbind", headers=retry, json=data)).status_code == 200
    device = await connect_device(api, identifier, revision=2)
    ownership = (await api.get("/v1/computer-ownerships")).json()[0]
    await api.delete(f"/v1/computer-ownerships/{ownership['id']}")
    async with app.state.db.write() as session:
        # This is the migrated state when no agent credential remained at upgrade.
        (await session.get(ConnectionState, identifier)).credential_hash = None
    headers = {**agent_key(device), "X-PowerCell-Installation": identifier}
    before = await client.get("/agent/v1/session", headers=headers)
    assert before.status_code == 401 and "code" not in before.json()
    assert (await forget(api, identifier, revision=3)).status_code == 204
    for unrelated in (None, "invalid", str(uuid4())):
        other = agent_key(device)
        if unrelated:
            other["X-PowerCell-Installation"] = unrelated
        response = await client.get("/agent/v1/session", headers=other)
        assert response.status_code == 401 and "code" not in response.json()
    forgotten(await client.get("/agent/v1/session", headers=headers))
    forgotten(await client.post("/agent/v1/unbind", headers=retry, json=data))


async def test_pool_removal_keeps_last_key_exclusive_until_forget(api, client, bound_device):
    """A key must identify a single installation even after losing pool ownership."""
    identifier = bound_device.binding["computer_id"]
    ownership = (await api.get("/v1/computer-ownerships")).json()[0]
    assert (await api.delete(f"/v1/computer-ownerships/{ownership['id']}")).status_code == 204
    replacement = f"/v1/computers/{uuid4()}/connection"
    payload = connection_payload(bound_device.binding["credential"])
    assert (await api.put(replacement, json=payload)).status_code == 409
    assert (await forget(api, identifier)).status_code == 204
    forgotten(await client.get("/agent/v1/session", headers=agent_key(bound_device)))
    assert (await api.put(replacement, json=payload)).status_code == 409


async def test_stale_confirmation_cannot_forget_reconnected_device(api, client, bound_device):
    """Reject a confirmation opened on the previous connection to the same UUID."""
    identifier = bound_device.binding["computer_id"]
    details = f"/v1/computers/{identifier}"
    assert (await api.get(details)).json()["connection_revision"] == 1
    unbind = await client.post(
        "/agent/v1/unbind",
        headers={**agent_key(bound_device), "Idempotency-Key": str(uuid4())},
        json={"cleanup_confirmed": True},
    )
    assert unbind.status_code == 200
    replacement = await connect_device(api, identifier, revision=2)
    assert (await api.get(details)).json()["connection_revision"] == 3
    assert (await forget(api, identifier, revision=1)).status_code == 409
    assert (
        await client.get("/agent/v1/session", headers=agent_key(replacement))
    ).status_code == 200
    previous = {**agent_key(bound_device), "X-PowerCell-Installation": identifier}
    stale = await client.get("/agent/v1/session", headers=previous)
    assert stale.status_code == 401 and "code" not in stale.json()
    assert (await forget(api, identifier, revision=3)).status_code == 204
    # A previous OS profile has the same installation ID but a different key.
    forgotten(await client.get("/agent/v1/session", headers=previous))
    stale = await client.get("/agent/v1/session", headers=agent_key(bound_device))
    assert stale.status_code == 401 and "code" not in stale.json()


async def test_forgetting_one_installation_cannot_redirect_its_old_profile_to_another(
    api, bound_device, client
):
    """A previous profile must always observe its own UUID's retirement."""
    first = bound_device.binding["computer_id"]
    headers = {**agent_key(bound_device), "X-PowerCell-Installation": first}
    assert (
        await client.post(
            "/agent/v1/unbind",
            headers={**headers, "Idempotency-Key": str(uuid4())},
            json={"cleanup_confirmed": True},
        )
    ).status_code == 200
    await connect_device(api, first, revision=2)
    other = str(uuid4())
    payload = connection_payload(bound_device.binding["credential"])
    assert (await api.put(f"/v1/computers/{other}/connection", json=payload)).status_code == 200
    assert (await forget(api, first, revision=3)).status_code == 204
    forgotten(await client.get("/agent/v1/session", headers=headers))
    current = await client.get(
        "/agent/v1/session", headers={**headers, "X-PowerCell-Installation": other}
    )
    assert current.status_code == 200


@pytest.mark.parametrize(
    ("settings", "elapsed", "reason"),
    [
        ({}, 0, "computer_forgotten"),
        ({}, 61, "agent_lease_expired"),
        ({"provisioning_timeout_seconds": 5}, 6, "provisioning_timeout"),
    ],
    indirect=["settings"],
)
async def test_forgetting_busy_computer_settles_reservations(
    api, client, app, bound_device, capacity_report, isolate_payload, clock, elapsed, reason
):
    """Settle outstanding work without overwriting an earlier failure in history."""
    identifier = bound_device.binding["computer_id"]
    headers = {**agent_key(bound_device), "Idempotency-Key": str(uuid4())}
    session = await client.post(
        "/agent/v1/session",
        headers=headers,
        json={"protocol_version": 1, "clean_start": True},
    )
    headers["X-Agent-Session"] = session.json()["session_id"]
    await report_capacity(client, headers, capacity_report)
    response = await api.post(
        "/v1/isolates/test-managed",
        headers={"Idempotency-Key": str(uuid4())},
        json={
            **isolate_payload,
            "architecture": "arm64",
            "runtime": "powercell-ubuntu-arm64-v1",
            "image": "ubuntu:24.04",
        },
    )
    isolate_path = "/v1/isolates/" + response.json()["id"]
    tasks = await client.post(
        "/agent/v1/tasks/claim", headers=headers, json={"wait_seconds": 2, "limit": 1}
    )
    task = tasks.json()["tasks"][0]
    if elapsed:
        clock.now += timedelta(seconds=elapsed)
        for _ in range(100):
            state = (await api.get(isolate_path)).json()
            if state["status"] == "failed":
                break
            await asyncio.sleep(0.01)
        assert state["reserved"] and state["error"] == reason
        if reason == "provisioning_timeout":
            cleanup = await client.post(
                "/agent/v1/tasks/claim", headers=headers, json={"wait_seconds": 2, "limit": 1}
            )
            task = cleanup.json()["tasks"][0]
            assert task["kind"] == "destroy"
    assert (await forget(api, identifier)).status_code == 204
    state = (await api.get(isolate_path)).json()
    assert state["status"] == "failed" and not state["reserved"]
    assert state["error"] == reason
    async with app.state.db.read() as db:
        assert (await db.get(AgentTask, task["id"])).status == "obsolete"
        computer = await db.get(Computer, identifier)
        assert not computer.online and not computer.reserved_disk and not computer.resources
    forgotten(await client.post(f"/agent/v1/tasks/{task['id']}/ack", headers=headers))


async def test_forget_a_roster_entry_without_a_connection_revision(api, bound_device, app, client):
    """Retire an account inventory row with no prior connection state."""
    identifier = bound_device.binding["computer_id"]
    async with app.state.db.write() as session:
        await session.delete(await session.get(ConnectionState, identifier))
    item = (await api.get(ROSTER)).json()["items"][0]
    assert item["connection_revision"] == 0
    assert (await api.get(f"/v1/computers/{identifier}")).json()["connection_revision"] == 0
    assert (await forget(api, identifier, revision=0)).status_code == 204
    forgotten(await client.get("/agent/v1/session", headers=agent_key(bound_device)))
    forgotten(await api.get(bound_device.path), 409)


async def test_forgotten_key_takes_precedence_over_old_unbind_replay(api, bound_device, client):
    """Do not replay a previous unbind after retiring the same key."""
    headers = {**agent_key(bound_device), "Idempotency-Key": str(uuid4())}
    data = {"cleanup_confirmed": True}
    assert (await client.post("/agent/v1/unbind", headers=headers, json=data)).status_code == 200
    identifier = str(uuid4())
    payload = connection_payload(bound_device.binding["credential"])
    assert (
        await api.put(f"/v1/computers/{identifier}/connection", json=payload)
    ).status_code == 200
    assert (await forget(api, identifier)).status_code == 204
    forgotten(await client.post("/agent/v1/unbind", headers=headers, json=data))


async def test_reinstall_checks_a_derived_successor_without_repeating_login(
    api, bound_device, client
):
    """Only explicit retirement distinguishes a candidate from normal capabilities."""
    path = "/v1/agent-capabilities"
    identifier = bound_device.binding["computer_id"]
    headers = {"X-PowerCell-Installation": identifier}
    normal = (await client.get(path)).json()
    assert (await client.get(path, headers=headers)).json() == normal
    assert (await forget(api, identifier)).status_code == 204
    forgotten(await client.get(path, headers=headers), 409)
    assert (await client.get(path)).json() == normal
    fresh = await client.get(path, headers={"X-PowerCell-Installation": str(uuid4())})
    assert fresh.status_code == 200 and fresh.json() == normal
    assert "no-store" in fresh.headers["Cache-Control"]


async def test_reinstall_detects_retirement_before_login_and_before_reusing_a_backup(
    api, bound_device, client, user
):
    """Check installation history only after the password has been validated."""
    identifier = bound_device.binding["computer_id"]
    credentials = {"login": user["email"], "password": user["password"]}
    headers = {"X-PowerCell-Installation": identifier}
    assert (
        await client.post("/v1/auth/login", headers=headers, json=credentials)
    ).status_code == 200
    assert (await forget(api, identifier)).status_code == 204
    rejected = await client.post(
        "/v1/auth/login",
        headers=headers,
        json={**credentials, "password": "wrong-password"},
    )
    assert rejected.status_code == 401 and "computer_forgotten" not in rejected.text
    forgotten(await client.post("/v1/auth/login", headers=headers, json=credentials), 409)
    assert (
        await client.post(
            "/v1/auth/login",
            headers={"X-PowerCell-Installation": str(uuid4())},
            json=credentials,
        )
    ).status_code == 200
