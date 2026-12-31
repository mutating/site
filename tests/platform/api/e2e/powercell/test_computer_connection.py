"""End-to-end checks for connections keyed by the installation UUID."""

from dataclasses import replace
from runpy import run_path
from uuid import uuid4

import pytest
from fastapi import Request
from sqlalchemy import select

from throng_api import connections, powercell_schemas
from throng_api.models import (
    AgentCredential,
    AgentTask,
    BenchmarkResult,
    Computer,
    ComputerResourceChange,
    ConnectionState,
    Coordination,
)
from throng_api.workload_images import (
    DEFAULT_POWERCELL_GUEST,
    POWERCELL_GUESTS,
    GuestProfile,
)

from .conftest import connect_device, connection_payload, report_capacity

pytestmark = pytest.mark.anyio


async def test_password_change_revokes_the_issued_connection(api, app, client, user, bound_device):
    """Retire the old key and fence requests addressed to its connection revision."""
    computer_id = bound_device.binding["computer_id"]
    agent_headers = {"Authorization": "Bearer " + bound_device.binding["credential"]}
    response = await client.post(
        "/agent/v1/session",
        headers={**agent_headers, "Idempotency-Key": str(uuid4())},
        json={"clean_start": True, "protocol_version": 1},
    )
    assert response.status_code == 200, response.text
    async with app.state.db.read() as session:
        credential = await session.scalar(
            select(AgentCredential).where(AgentCredential.computer_id == computer_id)
        )
        assert credential.created_by_user_id == user["id"]
        revision = (await session.get(ConnectionState, computer_id)).revision

    response = await api.patch(
        f"/v1/users/{user['id']}", json={"password": "a new sufficiently long password"}
    )
    assert response.status_code == 200, response.text
    response = await client.get("/agent/v1/session", headers=agent_headers)
    assert response.status_code == 401, response.text
    async with app.state.db.read() as session:
        assert (await session.get(ConnectionState, computer_id)).revision == revision + 1


@pytest.mark.parametrize(
    "version",
    [{}, {"protocol_version": True}, {"protocol_version": 1.0}, {"protocol_version": 2}],
    ids=["omitted", "boolean", "float", "different"],
)
async def test_powercell_session_requires_an_explicit_integer_protocol_version(
    client, bound_device, version
):
    """Reject malformed handshakes before creating a session or consuming their idempotency key."""
    headers = {
        "Authorization": "Bearer " + bound_device.binding["credential"],
        "Idempotency-Key": str(uuid4()),
    }
    path = "/agent/v1/session"
    rejected = await client.post(path, headers=headers, json={"clean_start": True, **version})
    assert rejected.status_code == 422, rejected.text
    assert (await client.get(path, headers=headers)).json()["session_id"] is None

    accepted = await client.post(
        path, headers=headers, json={"clean_start": True, "protocol_version": 1}
    )
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["protocol_version"] == 1


async def test_current_capacity_reports_require_the_image_inventory(
    api, client, bound_device, capacity_report
):
    """An empty inventory still belongs to the Power Cell report and its replay fingerprint."""
    device = bound_device.binding
    agent = {"Authorization": "Bearer " + device["credential"]}
    session = await client.post(
        "/agent/v1/session",
        headers={**agent, "Idempotency-Key": str(uuid4())},
        json={"protocol_version": 1, "clean_start": True},
    )
    assert session.status_code == 200, session.text
    headers = {
        **agent,
        "X-Agent-Session": session.json()["session_id"],
        "Idempotency-Key": str(uuid4()),
    }
    path = "/agent/v1/capacity"
    report = {name: value for name, value in capacity_report.items() if name != "image_families"}
    assert (await client.post(path, headers=headers, json=report)).status_code == 422
    report["image_families"] = []
    first = await client.post(path, headers=headers, json=report)
    assert first.status_code == 200, first.text
    repeated = await client.post(path, headers=headers, json=report)
    assert repeated.status_code == 200
    assert repeated.json() == first.json()
    computer = await api.get(f"/v1/computers/{device['computer_id']}")
    assert computer.json()["capacity_report"]["image_families"] == []


async def test_connection_version_is_required(api, client):
    """Advertise the existing connection lifecycle and the required inventory format."""
    capabilities = (await client.get("/v1/agent-capabilities")).json()["extensions"]
    assert {"powercell.connection.v1", "powercell.connection.v2"} <= set(capabilities)
    path = f"/v1/computers/{uuid4()}/connection"
    body = connection_payload(f"agt_{uuid4().hex}")
    version = body.pop("protocol_version")
    rejected = await api.put(path, json=body)
    assert rejected.status_code == 422, rejected.text
    for unsupported in (0, 99, True, 1.0):
        rejected = await api.put(path, json={**body, "protocol_version": unsupported})
        assert rejected.status_code == 422, rejected.text
    assert (await api.get(path)).json() == {"revision": 0, "connected": False}
    attached = await api.put(path, json={**body, "protocol_version": version})
    assert attached.status_code == 200, attached.text


async def test_outdated_registration_format_preserves_an_existing_connection(api):
    """Reject an outdated retry without triggering the old client's HTTP 422 cleanup."""
    path = f"/v1/computers/{uuid4()}/connection"
    body = connection_payload(f"agt_{uuid4().hex}")
    attached = await api.put(path, json=body)
    assert attached.status_code == 200, attached.text

    legacy_body = {
        key: value for key, value in body.items() if key not in {"host_os", "host_architecture"}
    }
    legacy = await api.put(path, json=legacy_body)
    assert legacy.status_code == 400, legacy.text
    assert legacy.json()["code"] == "computer_host_inventory_required"
    assert (await api.get(path)).json() == {"revision": 1, "connected": True}


async def test_connection_requires_guest_and_host_metadata(api, client, app):
    """Validate the complete inventory before reserving the UUID and persist both platforms."""
    guest = {"os": "linux", "architecture": "arm64", "runtime": "powercell-ubuntu-arm64-v1"}
    host = {"host_os": "windows", "host_architecture": "x86_64"}
    capabilities = (await client.get("/v1/agent-capabilities")).json()
    assert capabilities["runtime"] == guest["runtime"]

    computer_id = str(uuid4())
    path = f"/v1/computers/{computer_id}/connection"
    body = connection_payload(f"agt_{uuid4().hex}", **guest, **host)
    for field in (*guest, *host):
        rejected = await api.put(
            path, json={key: value for key, value in body.items() if key != field}
        )
        assert rejected.status_code == 422, rejected.text
        assert [error["loc"] for error in rejected.json()["detail"]] == [["body", field]]

    for field, unsupported in {
        "os": "windows",
        "architecture": "amd64",
        "runtime": "unknown",
    }.items():
        rejected = await api.put(path, json={**body, field: unsupported})
        assert rejected.status_code == 422, rejected.text
    for field in host:
        for invalid in (None, "", "  ", 42, "a" * 41):
            rejected = await api.put(path, json={**body, field: invalid})
            assert rejected.status_code == 422, rejected.text
            assert [error["loc"] for error in rejected.json()["detail"]] == [["body", field]]
    assert (await api.get(path)).json() == {"revision": 0, "connected": False}
    async with app.state.db.read() as session:
        assert await session.get(Computer, computer_id) is None

    attached = await api.put(path, json=body)
    assert attached.status_code == 200, attached.text
    assert attached.json() == {"computer_id": computer_id}
    async with app.state.db.read() as session:
        row = await session.get(Computer, computer_id)
        assert {field: getattr(row, field) for field in (*guest, *host)} == {**guest, **host}

    inventory = (await api.get(f"/v1/computers/{computer_id}")).json()
    assert {field: inventory[field] for field in host} == host
    roster = (await api.get("/v1/connected-computers")).json()
    assert [item["id"] for item in roster["items"]] == [computer_id]
    assert {field: roster["items"][0][field] for field in host} == host
    schema = (await client.get("/openapi.json")).json()["components"]["schemas"][
        "ComputerConnection"
    ]
    assert set(guest) | set(host) <= set(schema["required"])
    for field, value in guest.items():
        assert inventory[field] == schema["properties"][field]["const"] == value


async def test_connection_preserves_another_registered_guest(api, app, monkeypatch):
    """Validate, advertise and persist the registered guest's full profile.

    Load a fresh schema with a second guest and pass its parsed body to the
    existing connection handler. Read back the profile under that same UUID.
    """
    guest = {"runtime": "fixture-runtime", "os": "fixture-os", "architecture": "fixture-arch"}
    profile = GuestProfile(**guest)
    monkeypatch.setitem(POWERCELL_GUESTS, profile.runtime, profile)
    monkeypatch.setattr(connections, "DEFAULT_POWERCELL_GUEST", profile)
    schema = run_path(powercell_schemas.__file__)["ComputerConnection"]
    validated = schema.model_validate(connection_payload(f"agt_{uuid4().hex}", **guest))
    definition = schema.model_json_schema()
    fields = definition["properties"]
    assert set(guest) <= set(definition["required"])
    for field in guest:
        registered = {getattr(profile, field) for profile in POWERCELL_GUESTS.values()}
        assert set(fields[field]["enum"]) == registered
    capabilities = await api.get("/v1/agent-capabilities")
    assert capabilities.json()["runtime"] == profile.runtime

    computer_id = uuid4()
    headers = [(b"authorization", api.headers["authorization"].encode())]
    request = Request(
        {
            "type": "http",
            "method": "PUT",
            "path": f"/v1/computers/{computer_id}/connection",
            "app": app,
            "headers": headers,
        }
    )
    assert await connections.connect_computer(computer_id, validated, request) == {
        "computer_id": str(computer_id)
    }
    inventory = await api.get(f"/v1/computers/{computer_id}")
    assert inventory.status_code == 200, inventory.text
    saved = inventory.json()
    assert {field: saved[field] for field in guest} == guest


@pytest.mark.parametrize("field", ["os", "architecture"])
async def test_connection_requires_guest_fields_to_match_the_runtime(api, monkeypatch, field):
    """Reject individually valid fields when their combination disagrees with the runtime.

    Temporarily give the known runtime a different value after the field
    schema has loaded, so only the whole-profile check can reject the request.
    Rejection must leave the installation UUID unconnected at revision zero.
    """
    profile = DEFAULT_POWERCELL_GUEST
    different = replace(profile, **{field: f"fixture-{field}"})
    monkeypatch.setitem(POWERCELL_GUESTS, profile.runtime, different)
    path = f"/v1/computers/{uuid4()}/connection"
    body = connection_payload(
        f"agt_{uuid4().hex}",
        runtime=profile.runtime,
        os=profile.os,
        architecture=profile.architecture,
    )
    rejected = await api.put(path, json=body)
    assert rejected.status_code == 422, rejected.text
    assert (await api.get(path)).json() == {"revision": 0, "connected": False}


async def test_powercell_connection_requires_a_random_uuid(api):
    """Reserve the nil UUID used by pool-operation receipts and reject non-v4 IDs."""
    body = connection_payload(f"agt_{uuid4().hex}")
    cancel = {
        key: body[key] for key in ("protocol_version", "expected_revision", "credential_hash")
    }
    for identifier in (
        "00000000-0000-0000-0000-000000000000",
        "11111111-2222-1333-8444-555555555555",
    ):
        path = f"/v1/computers/{identifier}/connection"
        assert (await api.put(path, json=body)).status_code == 422
        assert (await api.get(path)).status_code == 422
        assert (await api.request("DELETE", path, json=cancel)).status_code == 422


@pytest.mark.parametrize("run_id", [{}, {"run_id": None}], ids=["missing", "null"])
async def test_powercell_benchmark_requires_a_run_id(api, client, bound_device, run_id):
    """A report without a run UUID cannot create a row or consume a fresh connection."""
    device = bound_device.binding
    report = await client.put(
        "/agent/v1/benchmark-results",
        headers={"Authorization": f"Bearer {device['credential']}"},
        json={
            **run_id,
            "benchmarker_version": "0.0.2",
            "results": [{"benchmark_name": "single_core", "number": 42}],
        },
    )
    assert report.status_code == 422, report.text
    attempt = connection_payload(device["credential"])
    cancelled = await api.request(
        "DELETE",
        bound_device.path,
        json={
            key: attempt[key]
            for key in ("protocol_version", "expected_revision", "credential_hash")
        },
    )
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["unbound"] is True


@pytest.mark.parametrize("operation", ["benchmark", "owner_benchmark", "diagnostic"])
async def test_connection_cancellation_keeps_a_key_used_before_the_session(
    api, client, bound_device, clock, operation
):
    """Once the server accepts connection data, a delayed cancellation can only offer recovery."""
    device = bound_device.binding
    agent = {"Authorization": f"Bearer {device['credential']}"}
    identifier = str(uuid4())
    if operation == "benchmark":
        report = await client.put(
            "/agent/v1/benchmark-results",
            headers=agent,
            json={
                "run_id": identifier,
                "benchmarker_version": "0.0.2",
                "results": [{"benchmark_name": "single_core", "number": 42}],
            },
        )
    elif operation == "owner_benchmark":
        report = await api.post(
            "/v1/benchmark-results",
            json={
                "computer_id": device["computer_id"],
                "run_id": identifier,
                "benchmarker_version": "0.0.2",
                "benchmark_name": "single_core",
                "number": 42,
            },
        )
    else:
        report = await client.put(
            f"/agent/v1/diagnostics/{identifier}",
            headers=agent,
            json={"id": identifier, "created": clock.now.isoformat(), "message": "Before session"},
        )
    assert report.status_code == (201 if operation == "owner_benchmark" else 200), report.text
    attempt = connection_payload(device["credential"])
    result = await api.request(
        "DELETE",
        bound_device.path,
        json={
            key: attempt[key]
            for key in ("protocol_version", "expected_revision", "credential_hash")
        },
    )
    assert result.status_code == 200, result.text
    assert result.json() == {"unbound": False, "computer_id": device["computer_id"], "revision": 1}
    assert (await client.get("/agent/v1/session", headers=agent)).status_code == 200


async def use_alternate_guest(app, monkeypatch, computer_id):
    """Model an existing installation using another registered guest."""
    guest = replace(DEFAULT_POWERCELL_GUEST, runtime="fixture-runtime")
    monkeypatch.setitem(POWERCELL_GUESTS, guest.runtime, guest)
    async with app.state.db.write() as db:
        (await db.get(Computer, computer_id)).runtime = guest.runtime
    return guest


@pytest.mark.parametrize("alternate_guest", [False, True])
async def test_a_powercell_key_can_only_be_created_by_its_client(
    api, client, app, bound_device, monkeypatch, alternate_guest
):
    """Keep every registered guest on the client-generated key path.

    Generic computer creation and key rotation must reject the registered
    runtime, leaving the connected installation's key and revision intact.
    """
    device = bound_device.binding
    guest = DEFAULT_POWERCELL_GUEST
    if alternate_guest:
        guest = await use_alternate_guest(app, monkeypatch, device["computer_id"])
    created = await api.post(
        "/v1/computers",
        json={
            "os": guest.os,
            "architecture": guest.architecture,
            "host_os": "linux",
            "host_architecture": "x86_64",
            "runtime": guest.runtime,
            "cpu_millis": 2000,
            "memory_bytes": 4096,
            "disk_bytes": 8192,
        },
    )
    assert created.status_code == 422, created.text
    before = (await api.get(bound_device.path)).json()
    rotated = await api.post(f"/v1/computers/{device['computer_id']}/credentials")
    assert rotated.status_code == 422, rotated.text
    assert (await api.get(bound_device.path)).json() == before
    agent = {"Authorization": f"Bearer {device['credential']}"}
    assert (await client.get("/agent/v1/session", headers=agent)).status_code == 200


@pytest.mark.parametrize("settings", [{"controller_enabled": False}], indirect=True)
async def test_connection_lookup_does_not_write(api, app):
    """Reading an unknown UUID must neither reserve it nor take the scheduler's write lock."""
    async with app.state.db.read() as session:
        before = await session.scalar(select(Coordination.revision))
    reply = await api.get(f"/v1/computers/{uuid4()}/connection")
    assert reply.status_code == 200, reply.text
    async with app.state.db.read() as session:
        assert await session.scalar(select(Coordination.revision)) == before
    assert reply.json() == {"revision": 0, "connected": False}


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


async def test_power_cell_can_reuse_a_retired_generic_computer_id(api, other_api, app, computer):
    """A live generic ID is reserved. Once deleted, it can start fresh as Power Cell."""
    computer_id = computer["id"]
    path = f"/v1/computers/{computer_id}"
    assert (await api.get(f"{path}/connection")).status_code == 409
    measurement = {
        "computer_id": computer_id,
        "run_id": str(uuid4()),
        "benchmarker_version": "0.0.2",
        "benchmark_name": "single_core",
        "number": 10,
    }
    old = await api.post("/v1/benchmark-results", json=measurement)
    assert old.status_code == 201, old.text
    assert (await api.delete(path)).status_code == 204

    ready = await other_api.get(f"{path}/connection")
    assert ready.status_code == 200, "A retired generic computer ID is available to Power Cell"
    await connect_device(other_api, computer_id, revision=ready.json()["revision"])
    assert (await other_api.get(f"{path}/benchmark-results")).json() == []
    new = await other_api.post("/v1/benchmark-results", json=measurement | {"number": 11})
    assert new.status_code == 201, new.text
    assert new.json()["id"] != old.json()["id"]
    async with app.state.db.read() as session:
        archived = await session.get(BenchmarkResult, old.json()["id"])
        assert archived.archived_revision > 0 and archived.number == 10


@pytest.mark.parametrize("settings", [{"max_computer_diagnostics_bytes": 400}], indirect=True)
@pytest.mark.parametrize(
    "delete_computer,alternate_guest",
    [(False, False), (True, False), (False, True)],
)
async def test_rebinding_keeps_diagnostics_with_the_original_pool(
    api, other_api, client, app, clock, monkeypatch, delete_computer, alternate_guest
):
    """A retained report stays readable by its owner and uses only that pool's quota.

    Two reports together exceed the quota, so the first report of the new
    pool can succeed only if the previous pool's usage is kept separate.
    An explicit deletion hides the report until the UUID is reattached.
    Both rules follow the registered guest if the replacement uses another runtime.
    """
    computer_id, first_id, next_id = (str(uuid4()) for _ in range(3))
    path = f"/v1/computers/{computer_id}"
    key, next_key = f"agt_{uuid4().hex}", f"agt_{uuid4().hex}"
    first_agent = {"Authorization": f"Bearer {key}"}
    assert (await api.put(f"{path}/connection", json=connection_payload(key))).status_code == 200

    def record(identifier):
        return {
            "id": identifier,
            "created": clock.now.isoformat(),
            "message": "x" * 150,
        }

    first = await client.put(
        f"/agent/v1/diagnostics/{first_id}", headers=first_agent, json=record(first_id)
    )
    assert first.status_code == 200, first.text
    if delete_computer:
        assert (await api.delete(path)).status_code == 204
        assert (await api.get(f"{path}/diagnostics/{first_id}")).status_code == 404
    else:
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
    if alternate_guest:
        await use_alternate_guest(app, monkeypatch, computer_id)

    next_report = await client.put(
        f"/agent/v1/diagnostics/{next_id}",
        headers={"Authorization": f"Bearer {next_key}"},
        json=record(next_id),
    )
    previous_owner = await api.get(f"{path}/diagnostics/{first_id}")
    current_owner = await other_api.get(f"{path}/diagnostics/{first_id}")
    assert (
        next_report.status_code,
        previous_owner.status_code,
        current_owner.status_code,
    ) == (
        200,
        200,
        404,
    )
    assert previous_owner.json() == record(first_id)


@pytest.mark.parametrize(
    "operation,alternate_guest",
    [("receipt", False), ("diagnostic", False), ("receipt", True)],
)
async def test_task_history_follows_issuing_credential_across_agent_sessions(
    api,
    other_api,
    client,
    app,
    bound_device,
    isolate_payload,
    capacity_report,
    clock,
    monkeypatch,
    operation,
    alternate_guest,
):
    """Keep late delivery available to the original key after a restart.

    A replacement key for the same computer UUID must not inherit the ability
    to confirm its previous pool's results or attach diagnostics to its tasks.
    The same restriction applies when the replacement uses another registered
    guest runtime.
    """
    computer = bound_device.binding
    agent = {"Authorization": f"Bearer {computer['credential']}"}
    started = await client.post(
        "/agent/v1/session",
        headers={**agent, "Idempotency-Key": str(uuid4())},
        json={"protocol_version": 1, "clean_start": True},
    )
    assert started.status_code == 200, started.text
    session = started.json()["session_id"]
    await report_capacity(client, {**agent, "X-Agent-Session": session}, capacity_report)
    assigned = await api.post(
        "/v1/isolates/test-managed",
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
        json={"protocol_version": 1, "clean_start": True, "previous_session_id": session},
    )
    assert restarted.status_code == 200, restarted.text
    assert restarted.json()["session_id"] != session

    async def historical_request(headers):
        if operation == "receipt":
            return await client.post(
                path + "/receipt",
                headers={**headers, "X-Agent-Session": session},
                json={},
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
    computer_id = computer["computer_id"]
    replacement = await connect_device(other_api, computer_id, revision=revision)
    if alternate_guest:
        await use_alternate_guest(app, monkeypatch, computer_id)
    denied = await historical_request(
        {"Authorization": f"Bearer {replacement.binding['credential']}"}
    )
    assert denied.status_code == 404, denied.text


async def test_connection_replay_saves_previously_unknown_host_inventory(api, app, bound_device):
    """Finish an unacknowledged pre-migration connection with the newly reported host inventory."""
    computer_id = bound_device.binding["computer_id"]
    async with app.state.db.write() as session:
        computer = await session.get(Computer, computer_id)
        original_name = computer.name
        computer.host_os = computer.host_architecture = None

    host = {"host_os": "android", "host_architecture": "x86_64"}
    old_inventory = (await api.get(f"/v1/computers/{computer_id}")).json()
    assert all(old_inventory[field] is None for field in host)
    payload = connection_payload(bound_device.binding["credential"], name="Retry name", **host)
    response = await api.put(bound_device.path, json=payload)
    assert response.status_code == 200, response.text
    assert response.json() == {"computer_id": computer_id}
    assert (await api.get(bound_device.path)).json() == {"revision": 1, "connected": True}
    async with app.state.db.read() as session:
        row = await session.get(Computer, computer_id)
        assert {field: getattr(row, field) for field in host} == host
        assert row.name == original_name


async def test_connection_replay_and_reattachment(client, api, app):
    """A lost reply, a change of key and a delayed request share one computer ID.

    Replaying the first connection must match the persisted binding. Unbind must
    advance the UUID revision so every request prepared before it is obsolete.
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
    new_host = {"host_os": "android", "host_architecture": "x86_64"}
    changed_retry = await api.put(
        path, json={**original, **new_host, "name": "Different computer name"}
    )
    assert changed_retry.status_code == 200, changed_retry.text
    assert changed_retry.json() == first.json()
    inventory = await api.get(f"/v1/computers/{computer_id}")
    assert inventory.json()["name"] == original["name"]
    async with app.state.db.read() as session:
        row = await session.get(Computer, computer_id)
        assert {field: getattr(row, field) for field in new_host} == {
            field: original[field] for field in new_host
        }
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
    assert revision.json() == {"revision": 2, "connected": False}
    reattached = await api.put(
        path, json=connection_payload(next_key, revision=revision.json()["revision"], **new_host)
    )
    assert reattached.status_code == 200, reattached.text
    assert reattached.json()["computer_id"] == computer_id
    async with app.state.db.read() as session:
        row = await session.get(Computer, computer_id)
        assert {field: getattr(row, field) for field in new_host} == new_host
    assert (await client.get("/agent/v1/session", headers=agent)).status_code == 401
    roster = await api.get("/v1/connected-computers")
    assert [item["id"] for item in roster.json()["items"]] == [computer_id]


@pytest.mark.parametrize("committed", [False, True])
async def test_cancel_retires_an_uncertain_connection(client, api, other_user, committed):
    """Cancel a delayed PUT or a committed PUT whose reply the Mac never received.

    In both request orders cancellation advances the revision. The next account
    uses the same UUID, and a repeated cancellation leaves its binding in place.
    """
    computer_id = str(uuid4())
    path = f"/v1/computers/{computer_id}/connection"
    payload = connection_payload(f"agt_{uuid4().hex}")
    attempt = {
        field: payload[field]
        for field in ("protocol_version", "expected_revision", "credential_hash")
    }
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
    assert revision == (2 if committed else 1)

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


@pytest.mark.parametrize("put_arrived_first", [False, True])
async def test_cancelling_the_first_unused_connection_releases_its_account(
    api, user, put_arrived_first
):
    """An unused attempt cannot block account deletion in either request order.

    If PUT reached the server first, cancellation must also retire the live
    computer registration and preserve the UUID fence for delayed requests.
    """
    path = f"/v1/computers/{uuid4()}/connection"
    body = connection_payload(f"agt_{uuid4().hex}")
    if put_arrived_first:
        assert (await api.put(path, json=body)).status_code == 200
    cancelled = await api.request(
        "DELETE",
        path,
        json={
            key: body[key] for key in ("protocol_version", "expected_revision", "credential_hash")
        },
    )
    assert cancelled.status_code == 200 and cancelled.json()["unbound"], cancelled.text
    assert (await api.get(path)).json() == {
        "revision": 2 if put_arrived_first else 1,
        "connected": False,
    }
    removed = await api.delete(f"/v1/users/{user['id']}")
    assert removed.status_code == 204, removed.text


async def test_cancel_before_first_attachment_retires_the_revision(api):
    """Cancel unseen PUTs at one revision without publishing a computer.

    A different key at the cancelled revision must also wait until a new
    attempt explicitly uses the next revision.
    """
    path = f"/v1/computers/{uuid4()}/connection"
    abandoned = connection_payload(f"agt_{uuid4().hex}")
    other = connection_payload(f"agt_{uuid4().hex}")
    cancellation = {
        key: abandoned[key] for key in ("protocol_version", "expected_revision", "credential_hash")
    }
    cancelled = await api.request("DELETE", path, json=cancellation)
    assert cancelled.status_code == 200, cancelled.text
    assert (await api.get("/v1/connected-computers")).json()["total"] == 0
    delayed = await api.put(path, json=abandoned)
    assert delayed.status_code == 409, delayed.text
    stale = await api.put(path, json=other)
    assert stale.status_code == 409, stale.text
    revision = (await api.get(path)).json()["revision"]
    assert revision == 1
    attached = await api.put(path, json={**other, "expected_revision": revision})
    assert attached.status_code == 200, attached.text


async def test_future_connection_revision_is_not_retired(api):
    """A restored database may be behind a saved draft and cannot cancel it yet.

    Neither PUT nor either DELETE format may report that the future revision
    was retired. The current revision and roster remain unchanged.
    """
    path = f"/v1/computers/{uuid4()}/connection"
    payload = connection_payload(f"agt_{uuid4().hex}", revision=1)
    attempt = {"protocol_version": 1, "expected_revision": 1}
    results = [
        await api.request("DELETE", path, json=attempt),
        await api.request(
            "DELETE",
            path,
            json={**attempt, "credential_hash": payload["credential_hash"]},
        ),
        await api.put(path, json=payload),
    ]
    assert [result.status_code for result in results] == [409, 409, 409]
    assert all(result.json()["code"] == "computer_connection_revision_ahead" for result in results)
    assert (await api.get(path)).json() == {"revision": 0, "connected": False}
    assert (await api.get("/v1/connected-computers")).json()["total"] == 0


@pytest.mark.parametrize("new_attempt", [False, True])
async def test_cancel_can_retire_own_attempt_after_losing_pool_access(
    api, other_api, client, user, new_attempt
):
    """A registrar can retire a pending or unused committed attempt after leaving the pool.

    Cancelling a new attempt preserves the original binding for explicit recovery.
    """
    company = await other_api.post("/v1/companies", json={"name": "Compute pool"})
    assert company.status_code == 201, company.text
    company_id = company.json()["id"]
    membership = {
        "company_id": company_id,
        "user_id": user["id"],
        "role": "user",
        "permissions": ["resources.manage", "resources.read"],
    }
    member = await other_api.post("/v1/memberships", json=membership)
    assert member.status_code == 201, member.text
    computer_id = str(uuid4())
    path = f"/v1/computers/{computer_id}/connection"
    key = f"agt_{uuid4().hex}"
    payload = connection_payload(key, company_id=company_id)
    assert (await api.put(path, json=payload)).status_code == 200
    old_agent = {"Authorization": f"Bearer {key}"}
    membership_path = f"/v1/memberships/{member.json()['id']}"
    changed = await other_api.patch(membership_path, json={"permissions": ["resources.manage"]})
    assert changed.status_code == 200, changed.text
    assert (await client.get("/agent/v1/session", headers=old_agent)).status_code == 200
    assert (await other_api.delete(membership_path)).status_code == 204
    assert (await client.get("/agent/v1/session", headers=old_agent)).status_code == 401

    if new_attempt:
        revision = (await api.get(path)).json()["revision"]
        payload = connection_payload(f"agt_{uuid4().hex}", revision=revision, company_id=company_id)
        refused = await api.put(path, json=payload)
        assert refused.status_code == 404, refused.text

    attempt = {
        field: payload[field]
        for field in ("protocol_version", "expected_revision", "credential_hash")
    }
    cancelled = await api.request("DELETE", path, json=attempt)
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json() == {"unbound": True, "computer_id": computer_id}

    if new_attempt:
        restored = await other_api.post("/v1/memberships", json=membership)
        assert restored.status_code == 201, restored.text
        delayed = await api.put(path, json=payload)
        assert delayed.status_code == 409, delayed.text
        assert delayed.json()["code"] == "computer_recovery_required"
        roster = (await api.get("/v1/connected-computers")).json()
        assert roster["items"][0]["pool"]["company_id"] == company_id
        session = await client.get("/agent/v1/session", headers=old_agent)
        assert session.status_code == 401, session.text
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
    assert refused.json()["code"] == "computer_recovery_required"
    cancel = {
        field: changed[field]
        for field in ("protocol_version", "expected_revision", "credential_hash")
    }

    if advance_with_inventory:
        updated = await api.patch(computer, json={"name": "Managed Mac"})
        assert updated.status_code == 200, updated.text
    else:
        first_cancel = await api.request("DELETE", path, json=cancel)
        assert first_cancel.status_code == 200, first_cancel.text
    cancelled = await api.request("DELETE", path, json=cancel)
    assert cancelled.status_code == 200, cancelled.text
    assert (await api.get(path)).json()["revision"] == revision

    session = await client.get("/agent/v1/session", headers={"Authorization": f"Bearer {key}"})
    assert session.status_code == 200, session.text
    assert session.json()["computer_id"] == attached.json()["computer_id"]


@pytest.mark.parametrize("has_read_access", [False, True])
async def test_connection_respects_pool_and_account_ownership(
    client, api, user, other_user, has_read_access
):
    """Sharing the UUID or a matching hash cannot reassign someone else's pool.

    Missing or read-only membership both report changed pool access before the
    server publishes a computer. The UUID remains available for a valid request.
    """
    computer_id = str(uuid4())
    path = f"/v1/computers/{computer_id}/connection"
    payload = connection_payload(f"agt_{uuid4().hex}")
    company = await client.post(
        "/v1/companies", headers=other_user["headers"], json={"name": "Bob's company"}
    )
    assert company.status_code == 201, company.text
    company_id = company.json()["id"]
    if has_read_access:
        granted = await client.post(
            "/v1/memberships",
            headers=other_user["headers"],
            json={
                "company_id": company_id,
                "user_id": user["id"],
                "role": "user",
                "permissions": ["resources.read"],
            },
        )
        assert granted.status_code == 201, granted.text
    denied = await api.put(path, json={**payload, "company_id": company_id})
    assert denied.status_code == 409, denied.text
    assert denied.json()["code"] == "pool_access_changed"
    first = await api.put(path, json=payload)
    assert first.status_code == 200, first.text
    repeated_by_another_account = await client.put(
        path, json=payload, headers=other_user["headers"]
    )
    assert repeated_by_another_account.status_code == 409
    assert "X-PowerCell-Connection-Revision" not in repeated_by_another_account.headers
    assert (await client.get(path, headers=other_user["headers"])).status_code == 404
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

    cancel = {
        field: refused_attempt[field]
        for field in ("protocol_version", "expected_revision", "credential_hash")
    }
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
        f"{computer}/resources",
        json={"resource_type_id": resource_type["id"], "total": 12},
    )
    assert custom.status_code == 201, custom.text
    resource = f"/v1/computer-resources/{custom.json()['id']}"
    agent = {"Authorization": f"Bearer {key}"}
    session = await client.post(
        "/agent/v1/session",
        headers={**agent, "Idempotency-Key": str(uuid4())},
        json={"protocol_version": 1, "clean_start": True},
    )
    assert session.status_code == 200, session.text
    report = await client.post(
        "/agent/v1/capacity",
        headers={
            **agent,
            "Idempotency-Key": str(uuid4()),
            "X-Agent-Session": session.json()["session_id"],
        },
        json={
            **capacity_report,
            "image_families": [],
            "network_enabled": True,
            "internet_only": False,
        },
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
        f"{computer}/resources",
        json={"resource_type_id": resource_type["id"], "total": 3},
    )
    assert restored.status_code == 201, restored.text
    assert restored.json()["id"] == custom.json()["id"]
    assert restored.json()["total"] == 3


async def test_restart_retires_its_unused_connection_before_attaching(client, api, other_user):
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

    refused = await api.put(path, json=replacement)
    assert refused.status_code == 409, refused.text
    initial = connection_payload(original_key)
    cancelled = await api.request(
        "DELETE",
        path,
        json={
            name: initial[name]
            for name in ("protocol_version", "expected_revision", "credential_hash")
        },
    )
    assert cancelled.status_code == 200, cancelled.text
    revision = (await api.get(path)).json()["revision"]
    restarted = await api.put(path, json={**replacement, "expected_revision": revision})
    assert restarted.status_code == 200, restarted.text
    assert restarted.json()["computer_id"] == computer_id
    original_agent = {"Authorization": f"Bearer {original_key}"}
    assert (await client.get("/agent/v1/session", headers=original_agent)).status_code == 401
    agent = {"Authorization": f"Bearer {replacement_key}"}
    active = await client.post(
        "/agent/v1/session",
        headers={**agent, "Idempotency-Key": str(uuid4())},
        json={"protocol_version": 1, "clean_start": True},
    )
    assert active.status_code == 200, active.text
    current = (await api.get(path)).json()["revision"]
    conflict = await api.put(path, json=connection_payload(original_key, revision=current))
    assert conflict.status_code == 409, conflict.text
    assert conflict.json().get("code") == "computer_recovery_required"
    header = "X-PowerCell-Connection-Revision"
    assert conflict.headers.get(header) == str(current)
    denied = await client.put(
        path,
        json=connection_payload(original_key, revision=current),
        headers=other_user["headers"],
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
    state = (await api.get(path)).json()
    assert state["connected"] is False
    after = state["revision"]
    other_headers = other_user["headers"]
    other_attempt = connection_payload(f"agt_{uuid4().hex}", revision=after, assign_pool=False)
    denied = await client.put(path, headers=other_headers, json=other_attempt)
    assert denied.status_code == 404, denied.text
    cancel = {
        field: other_attempt[field]
        for field in ("protocol_version", "expected_revision", "credential_hash")
    }
    cancelled = await client.request("DELETE", path, headers=other_headers, json=cancel)
    assert cancelled.status_code == 200, cancelled.text
    assert (await api.get(path)).json()["revision"] == after + 1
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
    assert delayed.json()["code"] == "computer_connection_changed"
    fresh = await api.put(
        path,
        json=connection_payload(new_key, revision=after + 1, company_id=company_id),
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
    cancel_pending = {
        field: pending[field]
        for field in ("protocol_version", "expected_revision", "credential_hash")
    }
    for _ in range(2):
        cancelled = await api.request("DELETE", path, json=cancel_pending)
        assert cancelled.status_code == 200, cancelled.text
    delayed = await api.put(path, json=pending)
    assert delayed.status_code == 409, delayed.text

    cancel_initial = {
        field: initial[field]
        for field in ("protocol_version", "expected_revision", "credential_hash")
    }
    cancelled = await api.request("DELETE", path, json=cancel_initial)
    assert cancelled.status_code == 200, cancelled.text
    session = await client.get("/agent/v1/session", headers={"Authorization": f"Bearer {old_key}"})
    assert session.status_code == 401, session.text
    assert (await api.get(path)).json()["revision"] == revision + 1


async def test_computer_deletion_keeps_the_last_connection_revision(api, client):
    """Deleting a computer retires its old request and hides it from inventory.

    A deliberate reconnect can use the same UUID with a fresh revision. Repeat
    deletion to verify that both registration and deletion advance the revision
    and that the new registration has a new creation date.
    """
    computer_id = str(uuid4())
    computer = f"/v1/computers/{computer_id}"
    path = f"{computer}/connection"
    expected_revision = 0
    first_created_at = None
    for _ in range(2):
        key = f"agt_{uuid4().hex}"
        payload = connection_payload(key, revision=expected_revision)
        assert (await api.put(path, json=payload)).status_code == 200
        registered = await api.get(computer)
        assert registered.status_code == 200, registered.text
        created_at = registered.json()["created_at"]
        if first_created_at is not None:
            assert created_at != first_created_at, "reconnection creates a new live registration"
        first_created_at = created_at
        assert (await api.delete(computer)).status_code == 204
        assert (await api.get(computer)).status_code == 404
        delayed = await api.put(path, json=payload)
        assert delayed.status_code == 409, delayed.text
        assert delayed.json()["code"] == "computer_connection_changed"
        assert (
            await client.get("/agent/v1/session", headers={"Authorization": f"Bearer {key}"})
        ).status_code == 401
        revision = (await api.get(path)).json()["revision"]
        assert revision == expected_revision + 2
        expected_revision = revision


async def test_retired_computer_does_not_block_account_deletion(api, user):
    """A retained computer UUID must release its foreign key to the deleted account.

    A live computer still blocks deletion of its registrant until the
    computer is removed.
    """
    device = await connect_device(api, uuid4())
    account = f"/v1/users/{user['id']}"
    computer = f"/v1/computers/{device.binding['computer_id']}"
    assert (await api.delete(account)).status_code == 409
    assert (await api.delete(computer)).status_code == 204
    deleted = await api.delete(account)
    assert deleted.status_code == 204, deleted.text


@pytest.mark.parametrize("restart", [False, True])
async def test_a_powercell_session_waits_for_its_own_capacity(
    api, client, user, bound_device, isolate_payload, capacity_report, restart
):
    """Keep a new or superseding session out of scheduling until it publishes its limits.

    Allocation must use the new session's isolation and network policy rather
    than the defaults or the preceding session's report.
    """
    device = bound_device.binding
    agent = {"Authorization": f"Bearer {device['credential']}"}
    summary = f"/v1/users/{user['id']}/resources/summary"

    async def start_session(previous=None):
        response = await client.post(
            "/agent/v1/session",
            headers={**agent, "Idempotency-Key": str(uuid4())},
            json={"protocol_version": 1, "clean_start": True, "previous_session_id": previous},
        )
        assert response.status_code == 200, response.text
        return {**agent, "X-Agent-Session": response.json()["session_id"]}

    headers = await start_session()
    if restart:
        await report_capacity(client, headers, {**capacity_report, "default_isolation": "vm"})
        headers = await start_session(headers["X-Agent-Session"])

    created = await api.post(
        "/v1/isolates/test-managed",
        headers={"Idempotency-Key": str(uuid4())},
        json={
            **isolate_payload,
            "architecture": "arm64",
            "runtime": "powercell-ubuntu-arm64-v1",
            "image": "ubuntu:24.04",
        },
    )
    assert created.status_code == 202, created.text
    isolate = f"/v1/isolates/{created.json()['id']}"
    assert (await api.get(isolate)).json()["computer_id"] is None
    available = (await api.get(summary, params={"only_available": True})).json()
    assert available["computer_count"] == 0 and available["resources"] == []
    waiting = await client.post("/agent/v1/tasks/claim", headers=headers, json={"wait_seconds": 0})
    assert waiting.json()["tasks"] == []

    await report_capacity(
        client, headers, {**capacity_report, "network_enabled": True, "internet_only": False}
    )
    claimed = await client.post("/agent/v1/tasks/claim", headers=headers, json={"wait_seconds": 2})
    assert claimed.status_code == 200, claimed.text
    (task,) = claimed.json()["tasks"]
    assert task["kind"] == "create" and task["isolate_id"] == created.json()["id"]
    assigned = (await api.get(isolate)).json()
    assert assigned["computer_id"] == device["computer_id"]
    assert assigned["effective_isolation"] == "shared"
    assert assigned["network_enabled"] is True and assigned["internet_only"] is False


async def test_delete_and_reconnect_computer_with_finished_work(
    api, app, client, isolate_payload, capacity_report
):
    """Retire the UUID from live inventory without breaking execution history.

    The history keeps its database references after deletion and reattachment.
    The old key and delayed PUT cannot restore the retired connection.
    Resource history stays readable and its old resource URL never targets
    capacity from the new registration.
    """
    device = await connect_device(api, uuid4())
    computer_id = device.binding["computer_id"]
    computer = f"/v1/computers/{computer_id}"
    agent = {"Authorization": f"Bearer {device.binding['credential']}"}
    resources = (await api.get(f"{computer}/resources")).json()
    old_cpu_id = next(row["id"] for row in resources if row["resource_type"]["code"] == "cpu")

    async def start_session(previous=None):
        response = await client.post(
            "/agent/v1/session",
            headers={**agent, "Idempotency-Key": str(uuid4())},
            json={"protocol_version": 1, "clean_start": True, "previous_session_id": previous},
        )
        assert response.status_code == 200, response.text
        return response.json()["session_id"]

    session_id = await start_session()
    await report_capacity(client, {**agent, "X-Agent-Session": session_id}, capacity_report)
    created = await api.post(
        "/v1/isolates/test-managed",
        headers={"Idempotency-Key": str(uuid4())},
        json={
            **isolate_payload,
            "architecture": "arm64",
            "runtime": "powercell-ubuntu-arm64-v1",
            "image": "ubuntu:24.04",
        },
    )
    assert created.status_code == 202, created.text
    isolate = f"/v1/isolates/{created.json()['id']}"
    claimed = await client.post(
        "/agent/v1/tasks/claim",
        headers={**agent, "X-Agent-Session": session_id},
        json={"wait_seconds": 2, "limit": 1},
    )
    assert claimed.status_code == 200, claimed.text
    (task,) = claimed.json()["tasks"]
    assert (await api.delete(computer)).status_code == 409
    await start_session(session_id)  # Confirm cleanup so no live reservation remains.

    removed = await api.delete(computer)
    assert removed.status_code == 204, removed.text
    assert (await api.get(computer)).status_code == 404
    assert (await api.get("/v1/connected-computers")).json()["items"] == []
    assert (await client.get("/agent/v1/session", headers=agent)).status_code == 401
    delayed = await api.put(device.path, json=connection_payload(device.binding["credential"]))
    assert delayed.json()["code"] == "computer_connection_changed"
    revision = (await api.get(device.path)).json()["revision"]
    await connect_device(api, computer_id, revision=revision)
    restored = await api.get(computer)
    assert restored.status_code == 200, restored.text
    assert restored.json()["cpu_millis"] == 2000
    old_cpu = f"/v1/computer-resources/{old_cpu_id}"
    assert (await api.get(old_cpu)).status_code == 404, "The old resource ID must stay retired"
    assert (await api.delete(old_cpu)).status_code == 404
    resources = (await api.get(f"{computer}/resources")).json()
    cpu = next(row for row in resources if row["resource_type"]["code"] == "cpu")
    assert cpu["id"] != old_cpu_id and cpu["total"] == 2000
    assert (await api.get(isolate)).json()["computer_id"] == computer_id
    async with app.state.db.read() as session:
        historical = await session.get(AgentTask, task["id"])
        assert historical.computer_id == computer_id
        assert historical.status == "obsolete"
        deleted_resource = await session.scalar(
            select(ComputerResourceChange).where(
                ComputerResourceChange.computer_resource_id == old_cpu_id,
                ComputerResourceChange.reason == "computer_deleted",
            )
        )
        assert deleted_resource is not None


async def test_delayed_connection_requests_preserve_pool_move(api, client):
    """A move preserves replay. Only the matching live key requires owner cleanup."""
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
    assert delayed.json()["code"] == "computer_recovery_required"
    assert (await api.get(path)).json()["revision"] == before
    cancel = {
        field: initial[field]
        for field in ("protocol_version", "expected_revision", "credential_hash")
    }
    unrelated = await api.request(
        "DELETE", path, json={**cancel, "credential_hash": restart["credential_hash"]}
    )
    assert unrelated.status_code == 200, unrelated.text
    assert unrelated.json() == {"unbound": True, "computer_id": computer_id}
    cancelled = await api.request("DELETE", path, json=cancel)
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json() == {
        "unbound": False,
        "computer_id": computer_id,
        "revision": before,
    }
    agent = {"Authorization": f"Bearer {key}"}
    assert (await client.get("/agent/v1/session", headers=agent)).status_code == 200
    roster = (await api.get("/v1/connected-computers")).json()
    assert [item["pool"]["company_id"] for item in roster["items"]] == [company_id]


async def test_cancel_reports_a_connection_that_won_before_pool_removal(api, other_api):
    """Cancellation racing a PUT cannot confirm removal of its unpooled account binding.

    Both the bearer hash and hashless recovery use the revision read before PUT.
    Only the original account receives the owner-cleanup target for a hashed attempt.
    """
    computer_id = str(uuid4())
    path = f"/v1/computers/{computer_id}/connection"
    assert (await api.get(path)).json() == {"revision": 0, "connected": False}
    original = connection_payload(f"agt_{uuid4().hex}")
    assert (await api.put(path, json=original)).status_code == 200
    (owner,) = (await api.get("/v1/computer-ownerships")).json()
    assert (await api.delete(f"/v1/computer-ownerships/{owner['id']}")).status_code == 204
    other_account = await other_api.request(
        "DELETE",
        path,
        json={
            "expected_revision": 0,
            "protocol_version": 1,
            "credential_hash": original["credential_hash"],
        },
    )
    assert other_account.status_code == 200, other_account.text
    assert other_account.json() == {"unbound": True, "computer_id": computer_id}
    for hashed in (False, True):
        cancel = {"expected_revision": 0, "protocol_version": 1}
        if hashed:
            cancel["credential_hash"] = original["credential_hash"]
        response = await api.request("DELETE", path, json=cancel)
        assert response.status_code == 200, response.text
        assert response.json() == {
            "unbound": False,
            "computer_id": computer_id,
            "revision": 1,
        }
    assert (await api.get(path)).json() == {"revision": 1, "connected": True}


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
    assert (await api.get(path)).json()["revision"] == revision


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
