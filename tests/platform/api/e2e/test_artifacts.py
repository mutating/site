"""Real database file storage, output attachments and snapshots through both HTTP APIs."""

import asyncio
import hashlib
from uuid import uuid4

import pytest
from sqlalchemy import func, select, update
from starlette.requests import Request

from throng_api.models import Artifact, FileRecord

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


@pytest.mark.parametrize(
    "settings", [{"max_artifact_bytes": 13, "max_owner_storage_bytes": 13}], indirect=True
)
async def test_artifact_size_and_owner_quota_recover_after_deletion(api, artifact):
    """Oversized files and owner quota overflow are rejected; deleting a file restores usable quota."""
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
        "/v1/isolates",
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
        "Content-Length: 100000\r\nContent-Type: application/octet-stream\r\n\r\npartial"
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
