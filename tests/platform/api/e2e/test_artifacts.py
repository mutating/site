"""Real database file storage, output attachments and snapshots through both HTTP APIs."""

import asyncio
import hashlib
import sqlite3
import weakref
from contextlib import closing
from datetime import UTC, datetime
from unittest.mock import Mock
from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import event, func, select, update
from starlette.requests import ClientDisconnect, Request

from tests.platform.api.e2e.conftest import query_budget
from throng_api import agents, artifacts, file_storage
from throng_api.models import AccessToken, Artifact, Computer, FileRecord, TaskArtifact

pytestmark = pytest.mark.anyio


async def test_artifact_upload_download_and_delete(api, artifact):
    """Artifact CRUD preserves bytes and checksum while hiding the private storage location."""
    path = f"/v1/artifacts/{artifact['id']}"
    assert "storage_key" not in artifact
    assert "file_id" not in artifact
    assert artifact["sha256"] == hashlib.sha256(b"initial state").hexdigest()
    assert artifact["size_bytes"] == len(b"initial state")
    assert (await api.get(path)).json() == artifact
    assert (await api.get("/v1/artifacts", params={"limit": 1})).json() == [artifact]
    assert (await api.get("/v1/artifacts", params={"offset": 1})).json() == []
    response = await api.get(path + "/content")
    assert response.status_code == 200 and response.content == b"initial state"
    assert response.headers["x-content-sha256"] == artifact["sha256"]
    assert "state.tar" in response.headers["content-disposition"]
    assert (await api.delete(path)).status_code == 204
    assert (await api.get(path)).status_code == 404
    assert (await api.get(path + "/content")).status_code == 404


@pytest.mark.parametrize("as_agent", [False, True])
async def test_upload_hashes_chunks_once(api, agent_api, run_task, monkeypatch, as_agent):
    """Hash bytes as they arrive, without a second pass in the write transaction.

    Both HTTP routes receive an incorrect checksum header. Observe digest
    updates between chunks and reject any hashing of the assembled body.
    """
    chunks = [b"some", b"\\x00\\xff", b"data"]
    payload = b"".join(chunks)
    sha256 = hashlib.sha256
    digest = Mock(wraps=sha256())

    def reject_second_pass(data=b"", **kwargs):
        assert data != payload
        return sha256(data, **kwargs)

    monkeypatch.setattr(artifacts, "sha256", lambda: digest)
    storage_hash = Mock(wraps=sha256)
    monkeypatch.setattr(file_storage, "sha256", storage_hash)
    monkeypatch.setattr(hashlib, "sha256", reject_second_pass)

    # TCP can merge client writes. Split the real request at the ASGI boundary.
    stream = Request.stream

    async def body(request):
        assert b"".join([part async for part in stream(request)]) == payload
        for chunk in chunks:
            yield chunk
            digest.update.assert_called_with(chunk)

    monkeypatch.setattr(Request, "stream", body)
    headers = {"X-Content-SHA256": "0" * 64}
    if as_agent:
        path = f"/agent/v1/tasks/{run_task['id']}/artifacts/stdout"
        response = await agent_api.put(path, content=payload, headers=headers)
    else:
        response = await api.post("/v1/artifacts", content=payload, headers=headers)
    assert response.status_code == (200 if as_agent else 201), response.text
    stored = response.json()
    assert stored["sha256"] == sha256(payload).hexdigest()
    storage_hash.assert_not_called()
    assert (await api.get(f"/v1/artifacts/{stored['id']}/content")).content == payload


async def test_filename_that_sanitizes_to_empty_is_rejected(api, app):
    """A path-only filename cannot create a file with an empty original name."""
    response = await api.post("/v1/artifacts", params={"filename": "/"}, content=b"bytes")
    assert response.status_code == 422, response.text
    async with app.state.db.read() as session:
        assert await session.scalar(select(func.count()).select_from(FileRecord)) == 0


async def test_filename_is_sanitized_and_binary_bytes_are_opaque(api):
    """The API stores opaque binary bytes and strips directories from the download filename."""
    response = await api.post(
        "/v1/artifacts",
        params={"filename": "../../archive.bin"},
        content=b"\x00\xffnot an archive",
    )
    assert response.status_code == 201
    artifact = response.json()
    assert artifact["filename"] == "archive.bin"
    assert (
        await api.get(f"/v1/artifacts/{artifact['id']}/content")
    ).content == b"\x00\xffnot an archive"


async def test_artifact_limit_requires_a_valid_token_and_returns_only_bytes(
    client, access_token, company_token
):
    """The plugin can read the exact wire limit for personal and organization tokens."""
    path = "/v1/artifacts/limit"
    assert (await client.get(path)).status_code == 401
    assert (await client.get(path, headers={"Authorization": "Bearer invalid"})).status_code == 401
    for credential in (access_token, company_token):
        response = await client.get(
            path, headers={"Authorization": "Bearer " + credential["token"]}
        )
        assert response.status_code == 200
        assert response.content == b"1073741824"
        assert response.headers["content-type"] == "application/json"
        assert response.headers["cache-control"] == "no-store"


@pytest.mark.parametrize("access_token", [{"scopes": ["execute"]}], indirect=True)
async def test_artifact_limit_requires_read_scope(client, access_token):
    """The limit endpoint follows the read permission of other artifact metadata."""
    response = await client.get(
        "/v1/artifacts/limit", headers={"Authorization": "Bearer " + access_token["token"]}
    )
    assert response.status_code == 403


async def upload_preflight(user, connection, framing, query=""):
    """Read the first HTTP response before sending any artifact bytes."""
    reader, writer = connection
    request = (
        f"POST /v1/artifacts{query} HTTP/1.1\r\nHost: localhost\r\n"
        f"Authorization: {user['headers']['Authorization']}\r\n"
        f"{framing}\r\nContent-Type: application/octet-stream\r\n"
        "Expect: 100-continue\r\n\r\n"
    )
    writer.write(request.encode())
    await writer.drain()
    return await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), timeout=5)


@pytest.mark.parametrize(
    "boundary", ["below", "conflict", "limit", "over", "quota", "quota+1", "quota+over"]
)
async def test_upload_preflight_respects_both_limits(
    user, upload_connection, app, boundary, monkeypatch
):
    """Exercise real Expect headers without transmitting a gigabyte.

    Check both sides of the storage cutoff and the transport ceiling. SQLite
    cannot fit a full limit-sized file plus the other columns of the row.
    A smaller owner quota allows equality and must not mask a transport
    violation. An inconclusive length must still receive 100 Continue.
    """
    conflict = artifacts.POSTGRES_BLOB_CAPACITY + 1
    if app.state.db.engine.dialect.name == "sqlite":
        with closing(sqlite3.connect(":memory:")) as connection:
            conflict = connection.getlimit(sqlite3.SQLITE_LIMIT_LENGTH)
        assert app.state.db.sqlite_max_length == conflict
        # Exercise the storage boundary even on builds allowing more than 1 GiB.
        if conflict > 1 << 30 and boundary in ("below", "conflict"):
            conflict = 65536
            monkeypatch.setattr(app.state.db, "sqlite_max_length", conflict)
    if boundary.startswith("quota"):
        monkeypatch.setattr(app.state.settings, "max_owner_storage_bytes", 256)
    size = {
        "quota": 256,
        "quota+1": 257,
        "quota+over": (1 << 30) + 1,
        "below": conflict - 1,
        "conflict": conflict,
        "limit": 1 << 30,
        "over": (1 << 30) + 1,
    }[boundary]
    response = await upload_preflight(user, upload_connection, f"Content-Length: {size}")
    expected = 100
    if size > 1 << 30:
        expected = 413
    elif size >= conflict or boundary == "quota+1":
        expected = 409
    assert response.startswith(f"HTTP/1.1 {expected} ".encode()), response


@pytest.mark.parametrize(
    ("framing", "status"),
    [
        ("Content-Length: 3", 422),
        ("Content-Length: 1073741825", 413),
        ("Transfer-Encoding: chunked", 100),
    ],
)
async def test_invalid_filename_preflight(user, upload_connection, framing, status):
    """Reject a known, in-limit body before upload if its filename cannot be saved.

    Use the first response to Expect to distinguish early rejection from
    reading a body. An in-limit chunked body gets the filename error only after upload.
    """
    response = await upload_preflight(user, upload_connection, framing, "?filename=%2F")
    assert response.startswith(f"HTTP/1.1 {status} ".encode()), response
    if status == 100:
        reader, writer = upload_connection
        writer.write(b"3\r\nabc\r\n0\r\n\r\n")
        await writer.drain()
        final = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), timeout=5)
        assert final.startswith(b"HTTP/1.1 422 "), final


async def test_storage_preflight_keeps_error_priority(app, api, client, monkeypatch):
    """A known storage conflict cannot override authentication, filename or quota errors.

    Simulate a storage conflict at four bytes. An invalid filename wins
    both with ample owner quota and when the file alone exceeds it.
    """
    sqlite = app.state.db.engine.dialect.name == "sqlite"
    if sqlite:
        monkeypatch.setattr(app.state.db, "sqlite_max_length", 4)
    else:
        monkeypatch.setattr(artifacts, "POSTGRES_BLOB_CAPACITY", 3)
    path = "/v1/artifacts"
    assert (await client.post(path, content=b"long")).status_code == 401
    for quota in (100, 3):
        app.state.settings.max_owner_storage_bytes = quota
        response = await api.post(path, params={"filename": "/"}, content=b"long")
        assert response.status_code == 422
    response = await api.post(path, content=b"long")
    assert (
        response.status_code == 409
        and response.json()["detail"] == "Owner artifact storage quota exceeded"
    )
    app.state.settings.max_owner_storage_bytes = 100

    async def chunks():
        yield b"lo"
        yield b"ng"

    for body in (b"long", chunks()):
        response = await api.post(path, content=body)
        assert (
            response.status_code == 409
            and response.json()["detail"] == "Artifact exceeds persistent storage capacity"
        )
    assert (await api.get(path)).json() == []
    assert (await api.post(path, content=b"fit")).status_code == 201


@pytest.mark.parametrize(
    ("case", "status"),
    [("equal", 201), ("quota", 409), ("storage", 409), ("revoked", 401), ("over", 413)],
)
async def test_chunked_upload_discards_unstorable_bytes(
    api, app, access_token, monkeypatch, case, status
):
    """Stop buffering and hashing after a storage conflict, but keep counting bytes.

    Split a real chunked POST at the ASGI boundary so that TCP coalescing
    cannot hide when the buffer is released. Check token revocation after
    overflow and a later transport violation. Exact capacity must still fit.
    """
    api.headers["Authorization"] = "Bearer " + access_token["token"]
    monkeypatch.setattr(artifacts, "artifact_limit", lambda _: 6)
    app.state.settings.max_owner_storage_bytes = 6 if case == "storage" else 3
    if case == "storage":
        monkeypatch.setattr(artifacts, "POSTGRES_BLOB_CAPACITY", 3)
        if app.state.db.engine.dialect.name == "sqlite":
            monkeypatch.setattr(app.state.db, "sqlite_max_length", 4)
    stream = Request.stream
    buffer = artifacts.BytesIO()
    digest = Mock(wraps=hashlib.sha256())
    monkeypatch.setattr(artifacts, "BytesIO", lambda: buffer)
    monkeypatch.setattr(artifacts, "sha256", lambda: digest)
    tail = b"" if case == "equal" else b"defg" if case == "over" else b"def"

    async def chunks():
        yield b"abc"
        yield tail

    async def split(request):
        assert "content-length" not in request.headers
        assert b"".join([part async for part in stream(request)]) == b"abc" + tail
        yield b"abc"
        assert buffer.getvalue() == b"abc"
        if tail:
            yield tail[:1]
            assert buffer.closed
            digest.update.assert_called_once_with(b"abc")
            if case == "revoked":
                async with app.state.db.write() as session:
                    token = await session.get(AccessToken, access_token["id"])
                    token.revoked_at = app.state.clock()
            yield tail[1:]

    monkeypatch.setattr(Request, "stream", split)
    reply = await api.post("/v1/artifacts", content=chunks())
    assert reply.status_code == status, reply.text
    digest.update.assert_called_once_with(b"abc")
    if case == "equal":
        assert reply.json()["sha256"] == hashlib.sha256(b"abc").hexdigest()
    if status == 409:
        assert ("quota" in reply.json()["detail"]) == (case == "quota")


async def test_artifact_limit_follows_owner_and_counts_actual_stream_bytes(
    client, api, company_token, company, monkeypatch
):
    """Changing a company limit affects its requests and leaves personal transfers alone."""

    def policy(principal):
        return 2 if principal.company_id == company["id"] else 3

    monkeypatch.setattr("throng_api.artifacts.artifact_limit", policy)
    client.headers["Authorization"] = "Bearer " + company_token["token"]
    assert (await client.get("/v1/artifacts/limit")).json() == 2
    assert (await api.get("/v1/artifacts/limit")).json() == 3

    async def chunks():
        yield b"12"
        yield b"3"

    assert (await client.post("/v1/artifacts", content=chunks())).status_code == 413
    assert (await client.get("/v1/artifacts")).json() == []
    assert (await client.post("/v1/artifacts", content=b"12")).status_code == 201
    path = "/v1/artifacts"
    params = {"company_id": company["id"]}
    assert (await api.post(path, params=params, content=b"123")).status_code == 413
    assert (await api.post(path, content=chunks())).status_code == 201


async def test_create_uses_current_policy_then_pins_limit_for_agent(
    api, agent_api, user, monkeypatch
):
    """A stale preflight never admits oversized state. An accepted transfer keeps its limit."""
    limit = 18

    def policy(owner):
        assert owner.user_id == user["id"]
        return limit

    monkeypatch.setattr("throng_api.artifacts.artifact_limit", policy)
    assert (await api.get("/v1/artifacts/limit")).json() == 18
    payload = {
        "os": "linux",
        "architecture": "amd64",
        "runtime": "oci",
        "cpu_millis": 1000,
        "memory_bytes": 1024,
        "disk_bytes": 4096,
        "transfer": {"size": 18, "sha256": "a" * 64, "client_candidates": []},
    }
    limit = 17
    response = await api.post(
        "/v1/isolates", headers={"Idempotency-Key": "oversized"}, json=payload
    )
    assert response.status_code == 413
    payload["transfer"]["size"] = 17
    response = await api.post("/v1/isolates", headers={"Idempotency-Key": "exact"}, json=payload)
    assert response.status_code == 202, response.text
    limit = 16
    assert (await api.get("/v1/artifacts/limit")).json() == 16
    claim = await agent_api.post("/agent/v1/tasks/claim", json={"wait_seconds": 3})
    (task,) = claim.json()["tasks"]
    assert task["isolate_id"] == response.json()["id"]
    assert task["payload"]["transfer"]["limit"] == 17


@pytest.mark.parametrize("settings", [{"controller_enabled": False}], indirect=True)
@pytest.mark.parametrize("claim_policy_task", ["run"], indirect=True)
async def test_agent_artifact_limit_follows_isolate_owner(
    agent_api, claim_policy_task, user, monkeypatch, app
):
    """Use the owner's limit without loading the worker's inventory.

    Replay an upload, then replace the session between reading stderr and
    saving it. The second admission check must still reject the stale upload.
    """

    def policy(owner):
        assert owner.user_id == user["id"]
        assert owner.company_id is None
        return 4

    monkeypatch.setattr("throng_api.artifacts.artifact_limit", policy)
    task = claim_policy_task
    path = f"/agent/v1/tasks/{task['id']}/artifacts/"
    receive = agents.receive_file

    async def replace_session(request, limit):
        content = await receive(request, limit)
        async with app.state.db.write() as session:
            await session.execute(
                update(Computer)
                .where(Computer.id == task["computer_id"])
                .values(session_id=str(uuid4()))
            )
        return content

    with query_budget(app, {"computer_resources"}):
        assert (await agent_api.put(path + "stdout", content=b"12345")).status_code == 413
        first = await agent_api.put(path + "stdout", content=b"1234")
        assert first.status_code == 200
        replay = await agent_api.put(path + "stdout", content=b"1234")
        assert replay.status_code == 200 and replay.json()["id"] == first.json()["id"]
        monkeypatch.setattr(agents, "receive_file", replace_session)
        assert (await agent_api.put(path + "stderr", content=b"err")).status_code == 409
    async with app.state.db.read() as session:
        assert await session.get(TaskArtifact, (task["id"], "stderr")) is None


@pytest.mark.parametrize("settings", [{"max_owner_storage_bytes": 13}], indirect=True)
async def test_artifact_size_and_owner_quota_recover_after_deletion(api, artifact, monkeypatch):
    """Oversized files and owner quota overflow are rejected; deleting a file restores usable quota."""
    monkeypatch.setattr("throng_api.artifacts.artifact_limit", lambda principal: 13)
    assert (await api.post("/v1/artifacts", content=b"x" * 14)).status_code == 413
    assert (await api.post("/v1/artifacts", content=b"x")).status_code == 409
    assert (await api.get(f"/v1/artifacts/{artifact['id']}/content")).content == b"initial state"
    assert (await api.delete(f"/v1/artifacts/{artifact['id']}")).status_code == 204
    assert (await api.post("/v1/artifacts", content=b"replacement")).status_code == 201
    assert len((await api.get("/v1/artifacts")).json()) == 1


@pytest.mark.parametrize("settings", [{"max_owner_artifacts": 2}], indirect=True)
async def test_owner_artifact_count_limit_is_scoped_to_owner_and_recovers(api, other_api):
    """The artifact cap counts empty files and only the same owner's rows.

    Why: a byte-based check would allow unlimited empty uploads, while an
    unscoped count would let another account consume this owner's quota.
    """
    first = await api.post("/v1/artifacts", content=b"")
    assert first.status_code == 201
    assert (await other_api.post("/v1/artifacts", content=b"")).status_code == 201
    assert (await api.post("/v1/artifacts", content=b"")).status_code == 201

    blocked = await api.post("/v1/artifacts", content=b"")
    assert blocked.status_code == 409
    assert blocked.json()["detail"] == "Owner artifact count limit exceeded"

    assert (await api.delete(f"/v1/artifacts/{first.json()['id']}")).status_code == 204
    assert (await api.post("/v1/artifacts", content=b"")).status_code == 201


@pytest.mark.parametrize("settings", [{"max_owner_artifacts": 1}], indirect=True)
async def test_company_artifact_count_limit_is_scoped_to_company(api, company):
    """A personal artifact does not consume the company artifact cap.

    Why: company and personal owners have independent quotas.
    """
    assert (await api.post("/v1/artifacts", content=b"")).status_code == 201
    path = "/v1/artifacts"
    params = {"company_id": company["id"]}
    assert (await api.post(path, params=params, content=b"")).status_code == 201
    blocked = await api.post(path, params=params, content=b"")
    assert blocked.status_code == 409
    assert blocked.json()["detail"] == "Owner artifact count limit exceeded"


@pytest.mark.parametrize("settings", [{"max_owner_artifacts": 2}], indirect=True)
async def test_agent_artifact_upload_enforces_owner_artifact_limit(agent_api, run_task):
    """Agent output uploads obey the same per-owner artifact cap.

    Why: stdout/stderr uploads are the main accumulation path and must not
    bypass the limit that bounds owner deletion.
    """
    path = f"/agent/v1/tasks/{run_task['id']}/artifacts"
    # The isolate state artifact is the first row; stdout becomes the second.
    assert (await agent_api.put(path + "/stdout", content=b"output")).status_code == 200
    blocked = await agent_api.put(path + "/stderr", content=b"error")
    assert blocked.status_code == 409
    assert blocked.json()["detail"] == "Owner artifact count limit exceeded"


@pytest.mark.parametrize("purpose", ["stdout", "stderr"])
async def test_output_artifacts_are_idempotent_and_attached_to_results(
    api, agent_api, command, run_task, purpose
):
    """Large output uploads deduplicate by task and purpose and remain downloadable through command results."""
    path = f"/agent/v1/tasks/{run_task['id']}/artifacts/{purpose}"
    content = b"worker output\n" * 8192
    response = await agent_api.put(path, content=content)
    assert response.status_code == 200
    artifact = response.json()
    assert artifact["sha256"] == hashlib.sha256(content).hexdigest()
    assert (await agent_api.put(path, content=content)).json() == artifact
    assert (await agent_api.put(path, content=b"conflicting")).status_code == 409
    assert (
        await agent_api.post(f"/agent/v1/tasks/{run_task['id']}/complete", json={"returncode": 0})
    ).status_code == 200
    result = (await api.get(f"/v1/commands/{command['id']}/result")).json()["result"]
    assert result[purpose + "_artifact_id"] == artifact["id"]
    assert (await api.get(f"/v1/artifacts/{artifact['id']}/content")).content == content
    assert (await agent_api.put(path, content=content)).status_code == 409
    assert (await api.delete(f"/v1/artifacts/{artifact['id']}")).status_code == 409


async def test_snapshot_blocks_dispatch_and_can_seed_another_isolate(
    api, agent_api, isolate, isolate_payload
):
    """Snapshot completion requires uploaded state, excludes concurrent execution and produces reusable state."""
    path = f"/v1/isolates/{isolate['id']}/snapshots"
    response = await api.post(path, headers={"Idempotency-Key": "snapshot"})
    assert response.status_code == 202
    operation = response.json()
    assert (await api.post(path, headers={"Idempotency-Key": "snapshot"})).json()[
        "id"
    ] == operation["id"]
    assert (await api.post(path, headers={"Idempotency-Key": "second-snapshot"})).status_code == 409
    task = (await agent_api.post("/agent/v1/tasks/claim", json={"wait_seconds": 0})).json()[
        "tasks"
    ][0]
    assert task["kind"] == "snapshot"
    assert (await agent_api.post(f"/agent/v1/tasks/{task['id']}/ack")).status_code == 200
    response = await api.post(
        f"/v1/isolates/{isolate['id']}/commands",
        headers={"Idempotency-Key": "while-snapshot"},
        json={"command": "pytest"},
    )
    assert response.status_code == 202
    queued = response.json()
    assert (await agent_api.post("/agent/v1/tasks/claim", json={"wait_seconds": 0.05})).json()[
        "tasks"
    ] == []
    assert (await api.get(f"/v1/commands/{queued['id']}")).json()["status"] == "queued"
    task_path = f"/agent/v1/tasks/{task['id']}"
    assert (await agent_api.post(task_path + "/complete", json={})).status_code == 422
    response = await agent_api.put(task_path + "/artifacts/snapshot", content=b"saved snapshot")
    assert response.status_code == 200
    snapshot = response.json()
    assert (await agent_api.post(task_path + "/complete", json={})).status_code == 200
    response = await api.get(f"/v1/operations/{operation['id']}")
    assert response.status_code == 200 and response.json()["artifact_id"] == snapshot["id"]
    run = (await agent_api.post("/agent/v1/tasks/claim", json={"wait_seconds": 2})).json()["tasks"][
        0
    ]
    assert run["command_id"] == queued["id"]
    assert (
        await agent_api.post(f"/agent/v1/tasks/{run['id']}/complete", json={"returncode": 0})
    ).status_code == 200
    response = await api.post(
        "/v1/isolates/test-managed",
        headers={"Idempotency-Key": "restored"},
        json={**isolate_payload, "state_artifact_id": snapshot["id"]},
    )
    assert response.status_code == 202
    create = (await agent_api.post("/agent/v1/tasks/claim", json={"wait_seconds": 2})).json()[
        "tasks"
    ][0]
    assert create["payload"]["state_artifact_id"] == snapshot["id"]
    assert (
        await agent_api.get(f"/agent/v1/artifacts/{snapshot['id']}/content")
    ).content == b"saved snapshot"
    assert (
        await agent_api.post(f"/agent/v1/tasks/{create['id']}/complete", json={})
    ).status_code == 200


async def test_running_commands_prevent_snapshots(api, isolate, running_command):
    """A snapshot cannot start while a command is already active in its isolate."""
    assert (
        await api.post(
            f"/v1/isolates/{isolate['id']}/snapshots", headers={"Idempotency-Key": "busy"}
        )
    ).status_code == 409


async def test_agent_can_fetch_only_assigned_live_initial_state(api, agent_api, isolate, artifact):
    """An agent can download its assigned state but loses access when the isolate is destroyed."""
    path = f"/agent/v1/artifacts/{artifact['id']}/content"
    assert (await agent_api.get(path)).content == b"initial state"
    assert (await agent_api.get(f"/agent/v1/artifacts/{uuid4()}/content")).status_code == 404
    assert (await api.delete(f"/v1/artifacts/{artifact['id']}")).status_code == 409
    assert (await api.delete(f"/v1/isolates/{isolate['id']}")).status_code == 202
    assert (await agent_api.get(path)).status_code == 404


@pytest.mark.parametrize("control_task", ["create", "snapshot", "cancel", "destroy"], indirect=True)
async def test_artifact_purpose_must_match_task_type(agent_api, control_task):
    """Workers cannot attach files under a purpose that does not belong to their task type."""
    purpose = "stdout" if control_task["kind"] != "cancel" else "snapshot"
    response = await agent_api.put(
        f"/agent/v1/tasks/{control_task['id']}/artifacts/{purpose}", content=b"invalid attachment"
    )
    assert response.status_code == 409


async def test_cancel_report_can_attach_partial_output(api, agent_api, command, run_task):
    """A separate stop task may upload partial stdout and include it in the cancellation result."""
    assert (await api.post(f"/v1/commands/{command['id']}/cancel")).status_code == 202
    tasks = (await agent_api.post("/agent/v1/tasks/claim", json={"wait_seconds": 0})).json()[
        "tasks"
    ]
    cancel = next(task for task in tasks if task["kind"] == "cancel")
    response = await agent_api.put(
        f"/agent/v1/tasks/{cancel['id']}/artifacts/stdout", content=b"partial"
    )
    assert response.status_code == 200
    artifact = response.json()
    assert (
        await agent_api.post(f"/agent/v1/tasks/{cancel['id']}/complete", json={"returncode": -9})
    ).status_code == 200
    result = (await api.get(f"/v1/commands/{command['id']}/result")).json()["result"]
    assert result["stdout_artifact_id"] == artifact["id"]
    assert (await api.get(f"/v1/artifacts/{artifact['id']}/content")).content == b"partial"


async def test_undelivered_tasks_cannot_be_completed_or_receive_artifacts(api, agent_api, isolate):
    """Knowing an operation UUID does not authorize acknowledgement, completion or upload before delivery."""
    response = await api.post(
        f"/v1/isolates/{isolate['id']}/snapshots", headers={"Idempotency-Key": "undelivered"}
    )
    assert response.status_code == 202
    path = f"/agent/v1/tasks/{response.json()['id']}"
    for suffix in ["ack", "started", "complete"]:
        assert (await agent_api.post(path + "/" + suffix, json={})).status_code == 409
    assert (
        await agent_api.put(path + "/artifacts/snapshot", content=b"premature")
    ).status_code == 409
    tasks = (await agent_api.post("/agent/v1/tasks/claim", json={"wait_seconds": 0})).json()[
        "tasks"
    ]
    assert tasks[0]["status"] == "dispatched"


async def test_agent_artifact_operations_report_unavailable_when_file_rows_are_missing(
    api, app, agent_api, run_task, artifact, monkeypatch
):
    """Agent retry and download paths return 503 for a damaged file row.

    Why: task attachments are durable references; a missing BLOB must be an
    explicit storage error rather than an attribute failure.
    """
    from throng_api.file_storage import SqliteFileStorage

    content = b"agent output"
    path = f"/agent/v1/tasks/{run_task['id']}/artifacts/stdout"
    uploaded = await agent_api.put(path, content=content)
    assert uploaded.status_code == 200
    async with app.state.db.read() as session:
        row = await session.get(Artifact, uploaded.json()["id"])
        file_id = row.file_id

    original_metadata = SqliteFileStorage.read_metadata

    async def missing_metadata(_storage, _file_id):
        return None

    monkeypatch.setattr(SqliteFileStorage, "read_metadata", missing_metadata)
    assert (await agent_api.put(path, content=content)).status_code == 503
    monkeypatch.setattr(SqliteFileStorage, "read_metadata", original_metadata)

    async with app.state.db.write() as session:
        await session.execute(
            update(FileRecord).where(FileRecord.id == file_id).values(content=None)
        )
    assert (await agent_api.put(path, content=content)).status_code == 503

    async def missing_content(_storage, _file_id):
        return None

    monkeypatch.setattr(SqliteFileStorage, "read", missing_content)
    assert (await agent_api.get(f"/agent/v1/artifacts/{artifact['id']}/content")).status_code == 503


async def test_download_splits_large_spans_before_socket_writes(
    api, agent_api, isolate, artifact, monkeypatch
):
    """Exercise full and resumed downloads on both APIs with four-byte blocks.

    Observe ASGI writes because TCP can coalesce blocks. Only bodies
    fitting in one block should bypass the streaming response.
    """
    monkeypatch.setattr(artifacts, "DOWNLOAD_BLOCK", 4)
    writes = []
    stream = artifacts.StreamingResponse.stream_response

    async def observe(response, send):
        async def record(message):
            if message.get("body"):
                writes.append(message["body"])
            await send(message)

        await stream(response, record)

    monkeypatch.setattr(artifacts.StreamingResponse, "stream_response", observe)
    path = f"/v1/artifacts/{artifact['id']}/content"
    payload = b"initial state"
    for client, url in [(api, path), (agent_api, "/agent" + path)]:
        for spec, start, stop, blocks in [
            ("", 0, 13, [b"init", b"ial ", b"stat", b"e"]),
            ("2-11", 2, 12, [b"itia", b"l st", b"at"]),
            ("6-", 6, 13, [b"l st", b"ate"]),
            ("1-6", 1, 7, [b"niti", b"al"]),
            ("1-4", 1, 5, []),
        ]:
            writes.clear()
            response = await client.get(url, headers={"Range": f"bytes={spec}"} if spec else {})
            assert response.status_code == (206 if spec else 200)
            assert response.content == payload[start:stop]
            assert response.headers["content-length"] == str(stop - start)
            assert response.headers["x-content-sha256"] == artifact["sha256"]
            if spec:
                assert response.headers["content-range"] == f"bytes {start}-{stop - 1}/13"
            assert writes == blocks

        writes.clear()
        response = await client.get(url, headers={"Range": "bytes=0-4,7-12"})
        assert response.status_code == 206
        assert int(response.headers["content-length"]) == len(response.content)
        assert writes[1:4] == [b"init", b"i", b"\r\n"]
        assert writes[5:8] == [b" sta", b"te", b"\r\n"]
        assert b"".join(writes) == response.content


@pytest.mark.parametrize("last", [2, 7])
async def test_partial_download_releases_the_original_blob(last, monkeypatch):
    """Holding either response must not pin unrequested bytes for a slow client.

    A bytes subclass carries a weakly observed marker. Returning a view or
    streaming a slice of the original allocation would keep that marker alive.
    """

    class Source(bytes):
        pass

    class Marker:
        pass

    monkeypatch.setattr(artifacts, "DOWNLOAD_BLOCK", 4)
    data = Source(b"0123456789abcdef")
    data.marker = Marker()
    marker = weakref.ref(data.marker)
    file = file_storage.StoredFile("1", "file", "a" * 64, len(data), datetime.now(UTC), data)
    response = artifacts.artifact_download_response(file, f"bytes=0-{last}")
    del file, data
    assert marker() is None
    assert response.headers["content-length"] == str(last + 1)


@pytest.mark.parametrize("after", [0, 1, 127])
async def test_download_stops_on_disconnect(after, monkeypatch):
    """Uvicorn can ignore sends after a disconnect without yielding to cancellation.

    Signal an ASGI 2.3 disconnect before or during the response. No more
    than one extra block may be prepared while the listener wakes up.
    """
    monkeypatch.setattr(artifacts, "DOWNLOAD_BLOCK", 4)
    file = file_storage.StoredFile("1", "file", "a" * 64, 1024, datetime.now(UTC), bytes(1024))
    disconnected = asyncio.Event()
    if not after:
        disconnected.set()
    writes = []

    async def receive():
        await disconnected.wait()
        return {"type": "http.disconnect"}

    async def send(message):
        if message.get("body"):
            writes.append(message["body"])
            if len(writes) == after:
                disconnected.set()

    response = artifacts.artifact_download_response(file)
    await response({"type": "http", "asgi": {"spec_version": "2.3"}}, receive, send)
    assert after <= len(writes) <= after + 1


async def test_artifact_download_supports_single_byte_ranges(api):
    """Artifact downloads retain FileResponse-style Accept-Ranges, 206 and 416 contracts.

    Why: clients use byte ranges for logs and snapshots; converting the file to
    an in-memory Response must not silently drop the old range behavior.
    """
    content = b"0123456789"
    uploaded = await api.post("/v1/artifacts", content=content)
    path = f"/v1/artifacts/{uploaded.json()['id']}/content"
    response = await api.get(path, headers={"Range": "bytes=2-5"})
    assert response.status_code == 206
    assert response.content == b"2345"
    assert response.headers["accept-ranges"] == "bytes"
    assert response.headers["content-range"] == "bytes 2-5/10"
    suffix = await api.get(path, headers={"Range": "bytes=-3"})
    assert suffix.status_code == 206 and suffix.content == b"789"
    multiple = await api.get(path, headers={"Range": "bytes=0-1,4-5"})
    assert multiple.status_code == 206
    assert multiple.headers["content-type"].startswith("multipart/byteranges;")
    assert int(multiple.headers["content-length"]) == len(multiple.content)
    assert b"01" in multiple.content and b"45" in multiple.content
    assert (await api.get(path, headers={"Range": "bytes=99-100"})).status_code == 416
    assert (await api.get(path, headers={"Range": "bytes=5-2"})).status_code == 400
    for invalid in ("chars=0-1", "bytes=0", "bytes=not-a-number", "bytes=-0"):
        assert (await api.get(path, headers={"Range": invalid})).status_code == 400
    merged = await api.get(path, headers={"Range": "bytes=" + ",".join(["0-"] * 100)})
    assert merged.status_code == 206 and merged.content == content
    assert (
        await api.get(path, headers={"Range": "bytes=" + ",".join(["0-"] * 101)})
    ).status_code == 400
    empty = await api.post("/v1/artifacts", content=b"")
    empty_path = f"/v1/artifacts/{empty.json()['id']}/content"
    for empty_range in ("bytes=-1", "bytes=0-", "bytes=0-0"):
        assert (await api.get(empty_path, headers={"Range": empty_range})).status_code == 416
    assert (
        await api.get(
            path,
            headers={"Range": "bytes=0-2", "If-Range": '"different"'},
        )
    ).content == content
    full = await api.get(path)
    etag = full.headers["etag"]
    assert (await api.get(path, headers={"Range": "bytes=0-2", "If-Range": etag})).content == b"012"
    assert (
        await api.get(
            path,
            headers={"Range": "bytes=0-2", "If-Range": "W/" + etag},
        )
    ).content == content
    assert (
        await api.get(
            path,
            headers={"Range": "bytes=0-2", "If-Range": full.headers["last-modified"]},
        )
    ).content == b"012"
    assert (
        await api.get(
            path,
            headers={"Range": "bytes=0-2", "If-Range": "Wed, 21 Oct 2015 07:28:00 GMT"},
        )
    ).content == content
    assert (
        await api.get(
            path,
            headers={"Range": "bytes=0-2", "If-Range": "not-a-date"},
        )
    ).content == content


async def test_artifact_list_snapshot_survives_concurrent_delete(api, artifact, monkeypatch):
    """A list authorized before an artifact delete still returns a complete row.

    Why: artifact metadata and its file row are read in two selects; without a
    snapshot the pair can split and turn a normal delete into a 503.
    """
    from throng_api.file_storage import SqliteFileStorage

    original = SqliteFileStorage.read_metadata_many
    entered = asyncio.Event()
    resume = asyncio.Event()

    async def paused(storage, file_ids):
        entered.set()
        await resume.wait()
        return await original(storage, file_ids)

    monkeypatch.setattr(SqliteFileStorage, "read_metadata_many", paused)
    reading = asyncio.create_task(api.get("/v1/artifacts"))
    try:
        await asyncio.wait_for(entered.wait(), timeout=5)
        assert (await api.delete(f"/v1/artifacts/{artifact['id']}")).status_code == 204
    finally:
        resume.set()
        response = await asyncio.wait_for(reading, timeout=5)
    assert response.status_code == 200
    assert [row["id"] for row in response.json()] == [artifact["id"]]


async def test_artifact_reads_report_unavailable_when_file_metadata_is_missing(
    api, artifact, monkeypatch
):
    """Artifact detail and collection endpoints surface a missing file row as 503.

    Why: metadata is stored separately from the binary row; a damaged FK target
    must not turn into a 500 or a silent omission.
    """
    from throng_api.file_storage import SqliteFileStorage

    async def missing_one(_storage, _file_id):
        return None

    async def missing_many(_storage, _file_ids):
        return {}

    monkeypatch.setattr(SqliteFileStorage, "read_metadata", missing_one)
    path = f"/v1/artifacts/{artifact['id']}"
    assert (await api.get(path)).status_code == 503
    monkeypatch.setattr(SqliteFileStorage, "read_metadata_many", missing_many)
    assert (await api.get("/v1/artifacts")).status_code == 503


@pytest.mark.parametrize("filename", ["a\x0bb.bin", "файл.bin"])
async def test_download_filename_header_encodes_nonprintable_and_unicode(api, filename):
    """Control and non-ASCII filenames cannot escape into an invalid HTTP header.

    Why: h11 rejects header values containing raw control characters, and the
    previous FileResponse percent-encoded them.
    """
    uploaded = await api.post(
        "/v1/artifacts", params={"filename": filename}, content=b"header-safe"
    )
    assert uploaded.status_code == 201, uploaded.text
    downloaded = await api.get(f"/v1/artifacts/{uploaded.json()['id']}/content")
    assert downloaded.status_code == 200
    assert downloaded.content == b"header-safe"
    assert "filename*=utf-8''" in downloaded.headers["content-disposition"]


@pytest.mark.parametrize("failure", [ClientDisconnect, asyncio.CancelledError, HTTPException])
async def test_incomplete_upload_releases_buffer_before_exception_is_dropped(monkeypatch, failure):
    """A retained traceback must not pin all bytes received before an interruption.

    Keep the exception and the real buffer alive. Fail the next ASGI read by
    disconnect, cancellation or one byte beyond the exact transport limit.
    """
    buffer = artifacts.BytesIO()
    monkeypatch.setattr(artifacts, "BytesIO", lambda: buffer)
    first = True

    async def receive():
        nonlocal first
        if first:
            first = False
            return {"type": "http.request", "body": b"abc", "more_body": True}
        assert buffer.getvalue() == b"abc"
        if failure is ClientDisconnect:
            return {"type": "http.disconnect"}
        if failure is asyncio.CancelledError:
            raise asyncio.CancelledError
        return {"type": "http.request", "body": b"d"}

    request = Request({"type": "http", "headers": []}, receive)
    with pytest.raises(failure) as caught:
        await artifacts.receive_file(request, 3)
    if failure is HTTPException:
        assert caught.value.status_code == 413
    assert buffer.closed


async def test_interrupted_http_upload_does_not_leave_partial_files(
    api, user, upload_connection, app, monkeypatch
):
    """Disconnecting halfway through an HTTP body leaves no artifact metadata or file row."""
    started = asyncio.Event()
    original_stream = Request.stream

    async def observed_stream(request):
        first = True
        async for chunk in original_stream(request):
            if first:
                started.set()
                first = False
            yield chunk

    monkeypatch.setattr(Request, "stream", observed_stream)
    _, writer = upload_connection
    request = (
        "POST /v1/artifacts HTTP/1.1\r\nHost: localhost\r\n"
        f"Authorization: {user['headers']['Authorization']}\r\n"
        "Content-Length: 14\r\nContent-Type: application/octet-stream\r\n\r\npartial"
    )
    writer.write(request.encode())
    await writer.drain()
    await asyncio.wait_for(started.wait(), timeout=5)
    writer.close()
    await writer.wait_closed()
    for _ in range(100):
        async with app.state.db.read() as session:
            stored = await session.scalar(select(func.count()).select_from(FileRecord))
        if stored == 0 and (await api.get("/v1/artifacts")).json() == []:
            break
        await asyncio.sleep(0.01)
    async with app.state.db.read() as session:
        assert await session.scalar(select(func.count()).select_from(FileRecord)) == 0
    assert (await api.get("/v1/artifacts")).json() == []
    assert (await api.post("/v1/artifacts", content=b"complete replacement")).status_code == 201


@pytest.mark.parametrize("streamed", [False, True])
async def test_sqlite_row_limit_is_distinct_from_transport_capacity(api, app, streamed):
    """Reject an oversized persistent BLOB without a 500, partial row or new transfer limit.

    Lower SQLite's row limit on the database worker so a small HTTP request exercises the
    same database failure as a gigabyte. Direct and relay uploads never store these BLOBs.
    """
    engine = app.state.db.engine
    if engine.dialect.name != "sqlite":
        pytest.skip("SQLite row limits are specific to the local backend")

    @event.listens_for(engine.sync_engine, "connect")
    def reduce_length(connection, _record):
        connection.run_async(
            lambda driver: driver._execute(
                driver._conn.setlimit, sqlite3.SQLITE_LIMIT_LENGTH, 65536
            )
        )

    await engine.dispose()
    path = "/v1/artifacts"
    assert (await api.get(path + "/limit")).json() == 1 << 30

    async def chunks():
        yield bytes(65536)
        yield b"x"

    response = await api.post(
        path, params={"filename": "large.tar"}, content=chunks() if streamed else bytes(65537)
    )
    assert response.status_code == 409
    assert "storage" in response.json()["detail"].lower()
    assert (await api.get(path)).json() == []
    async with app.state.db.read() as session:
        assert await session.scalar(select(func.count()).select_from(FileRecord)) == 0
    assert (
        await api.post(path, params={"filename": "ok.tar"}, content=b"small")
    ).status_code == 201


async def test_postgres_row_limit_precedes_binary_bind(api, app, monkeypatch):
    """A transport-sized bytea cannot fit inside a PostgreSQL Bind message.

    Report the real transfer ceiling on a tiny buffer and trap storage before
    encoding. Verify the rollback and a subsequent normal database insert.
    """
    if app.state.db.engine.dialect.name != "postgresql":
        pytest.skip("PostgreSQL wire limits are specific to bytea storage")

    class FullSize(bytes):
        def __len__(self):
            return 1 << 30

    async def receive(_request, limit, capacity):
        assert limit == 1 << 30 and capacity == artifacts.POSTGRES_BLOB_CAPACITY
        return 1 << 30, (FullSize(b"x"), hashlib.sha256(b"x").hexdigest())

    attempted = []

    async def unexpected_bind(*args, **kwargs):
        attempted.append(True)
        raise RuntimeError("oversized bytea reached PostgreSQL storage")

    path = "/v1/artifacts"
    with monkeypatch.context() as patch:
        patch.setattr(artifacts, "_receive_upload", receive)
        patch.setattr(artifacts.SqliteFileStorage, "create", unexpected_bind)
        response = await api.post(path, content=b"x")
    assert not attempted
    assert response.status_code == 409
    assert "persistent storage" in response.json()["detail"]
    assert (await api.get(path)).json() == []
    assert (await api.post(path, content=b"ok")).status_code == 201
