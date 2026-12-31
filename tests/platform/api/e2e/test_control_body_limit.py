"""nginx streams all API bodies. JSON and file limits apply at different layers."""

import asyncio
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from throng_api.transport import ControlBodyLimit


@pytest.mark.anyio
async def test_json_limit_counts_streamed_bytes_but_not_uploads(api, monkeypatch):
    """Avoid relying on Content-Length and keep the authenticated file policy independent."""
    monkeypatch.setattr(ControlBodyLimit, "max_bytes", 10)
    url = "/v1/commands/statuses"
    response = await api.post(
        url, content=b'{"ids":[]}', headers={"content-type": "application/json"}
    )
    assert response.status_code == 422  # Empty batch passes the byte limit but fails validation.

    async def body():
        yield b'{"ids":['
        yield b" ]}"

    response = await api.post(url, content=body(), headers={"content-type": "application/json"})
    assert response.status_code == 413
    assert response.json() == {"detail": "Control request body too large"}
    uploaded = await api.post("/v1/artifacts", content=b"a" * 11)
    assert uploaded.status_code == 201


@pytest.mark.anyio
async def test_benchmark_suite_keeps_previously_supported_size(agent_api, monkeypatch):
    """A single benchmark PUT can contain 1024 measurements with 1024 scores each.

    Scale one MiB down to one byte and use a padded, valid JSON suite.
    The old 100 MiB boundary must still pass, with a separate byte over it rejected.
    """
    monkeypatch.setattr(ControlBodyLimit, "max_bytes", ControlBodyLimit.max_bytes >> 20)

    async def chunks(extra):
        suite = b'{"benchmarker_version":"0.0.2","results":[{"benchmark_name":"cpu","number":1}]}'
        yield suite.ljust(100)
        if extra:
            yield b" "

    for extra, status in [(False, 200), (True, 413)]:
        response = await agent_api.put(
            "/agent/v1/benchmark-results",
            content=chunks(extra),
            headers={"content-type": "application/json"},
        )
        assert response.status_code == status


@pytest.mark.anyio
async def test_oversized_report_is_rejected_before_continue(upload_connection):
    """A known oversized JSON request must get 413 without an upload invitation.

    Send just the headers to Uvicorn. Its first body read would send a
    provisional 100 response and let the agent start uploading the report.
    """
    reader, writer = upload_connection
    writer.write(
        b"PUT /agent/v1/benchmark-results HTTP/1.1\r\nHost: localhost\r\n"
        b"Content-Type: application/json\r\nContent-Length: 104857601\r\n"
        b"Expect: 100-continue\r\n\r\n"
    )
    await writer.drain()
    response = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), timeout=5)
    assert response.startswith(b"HTTP/1.1 413"), response


@pytest.mark.anyio
@pytest.mark.parametrize("length", [b"11", b"9", b"invalid"])
async def test_declared_length_never_replaces_the_stream_limit(length, monkeypatch):
    """Exercise absent transport validation directly at the ASGI boundary.

    An oversized header needs no bytes. With an understated or unusable
    hint the two chunks still exceed the limit and must produce the same 413.
    """
    monkeypatch.setattr(ControlBodyLimit, "max_bytes", 10)
    chunks = [b"12345678", b"901"]

    async def receive():
        return {"type": "http.request", "body": chunks.pop(0), "more_body": bool(chunks)}

    async def read(scope, receive, send):
        scope["route"] = SimpleNamespace(body_field=object())
        while (await receive())["more_body"]:
            pass

    scope = {"type": "http", "headers": [(b"content-length", length)]}
    with pytest.raises(HTTPException) as error:
        await ControlBodyLimit(read)(scope, receive, None)
    assert error.value.status_code == 413
    assert error.value.detail == "Control request body too large"
    assert len(chunks) == (2 if length == b"11" else 0)
