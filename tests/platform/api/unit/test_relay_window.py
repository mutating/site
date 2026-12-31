"""Relay queue, framing and cleanup invariants independent of the HTTP stack."""

import asyncio
import gc
import weakref
from contextlib import nullcontext
from datetime import UTC, datetime
from io import BytesIO
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from sqlalchemy.exc import SQLAlchemyError

from throng_api import relay

LIMIT = SimpleNamespace(size=2, sha256="abc", limit=3)
HELLO = b'J{"op":"hello"}'
STATE = b'J{"op":"state","size":2,"sha256":"abc"}'


@pytest.mark.parametrize(
    ("seq", "payload", "agent", "pending", "status"),
    [
        (0, b"", False, 0, 422),
        (0, b"J[]", False, 0, 422),
        (0, b"J{", False, 0, 422),
        (0, b'J{"op":"received"}', False, 0, 422),
        (1, b'J{"op":"state","size":true}', False, 0, 422),
        (1, b'J{"op":"state","size":3,"sha256":"abc"}', False, 0, 422),
        (1, b'J{"op":"state","size":2,"sha256":"def"}', False, 0, 422),
        (1, b'J{"op":"state","size":4}', False, 0, 413),
        (1, b'J{"op":"snapshot","size":4}', True, 0, 413),
        (1, b'J{"op":"result","stderr":{"size":2}}', True, 0, 422),
        (2, b"B", False, 2, 422),
        (2, b"Babc", False, 2, 422),
        (2, b"B" + bytes(relay.CHUNK_BYTES + 1), False, relay.CHUNK_BYTES + 1, 413),
        (2, b'J{"op":"run"}', False, 2, 422),
        (3, b'J{"op":"state"}', False, 0, 422),
        (3, b'J{"op":"run"}', True, 0, 422),
    ],
)
def test_transport_envelope_is_strict(seq, payload, agent, pending, status):
    """Prevent unbudgeted chunks or malformed declarations from entering the queue."""
    with pytest.raises(HTTPException) as failure:
        relay.validate_frame(payload, pending, seq, LIMIT, agent)
    assert failure.value.status_code == status


def test_bounded_window_prevents_overflow_and_advances_only_after_delivery(monkeypatch):
    """Backpressure leaves the same sequence available to an exact retry."""
    app = relay.Relay()
    key = ("isolate", False)
    stream = app.stream(key)
    assert app.read(stream, 0) is None
    with pytest.raises(HTTPException) as skipped:
        app.read(stream, 1)
    assert skipped.value.status_code == 409
    app.send(key, 0, HELLO, LIMIT)
    app.send(key, 1, STATE, LIMIT)
    app.send(key, 2, b"Ba", LIMIT)
    app.send(key, 3, b"Bb", LIMIT)
    app.send(key, 3, b"Bb", LIMIT)
    run = b'J{"op":"run"}'
    with pytest.raises(HTTPException) as full:
        app.send(key, 4, run, LIMIT)
    assert full.value.status_code == 429
    assert app.read(stream, 0) == HELLO
    assert app.read(stream, 1) == STATE
    monkeypatch.setattr(relay, "BUFFER_BYTES", app.buffered + len(run) - 1)
    with pytest.raises(HTTPException) as budget:
        app.send(key, 4, run, LIMIT)
    assert budget.value.status_code == 429
    assert app.read(stream, 2) == b"Ba"
    app.send(key, 4, run, LIMIT)
    assert app.read(stream, 3) == b"Bb"
    assert app.read(stream, 4) == run
    assert app.read(stream, 5) is None
    assert app.buffered == 0
    monkeypatch.setattr(relay, "STREAMS", 1)
    with pytest.raises(HTTPException) as streams:
        app.stream(("another", False))
    assert streams.value.status_code == 429


@pytest.mark.anyio
@pytest.mark.parametrize("failure", [SQLAlchemyError, ConnectionRefusedError, TimeoutError])
async def test_reaper_retries_database_failure_and_stops_at_shutdown(monkeypatch, failure):
    """Release queued bytes even if a driver fails before SQLAlchemy connects.

    Fail the first query, then report no live isolates on both reads. Wait for
    the frame's release and verify that shutdown removes the relay entirely.
    """
    calls = 0

    class Session:
        async def scalars(self, _query):
            nonlocal calls
            calls += 1
            if calls == 1:
                raise failure()
            return []

    db = SimpleNamespace(read=lambda: nullcontext(Session()), write=lambda: nullcontext(Session()))
    app = SimpleNamespace(state=SimpleNamespace(clock=lambda: datetime.now(UTC), db=db))
    monkeypatch.setattr(relay, "REAP_SECONDS", 0.005)
    async with relay.lifecycle(app):
        queue = app.state.relay
        key = ("one", False)
        queue.send(key, 0, HELLO, LIMIT)
        stream = queue.stream(key)
        stream.available.clear()
        await asyncio.wait_for(stream.available.wait(), 1)
        assert not queue.streams and not queue.buffered and not stream.frames
        await queue.reap(app)  # An idle relay needs no DB query.
    assert calls == 3
    assert not hasattr(app.state, "relay")


@pytest.mark.anyio
async def test_cancelled_cleanup_drops_relay(monkeypatch):
    """Shutdown must release frames even if a cancellation traceback survives.

    Keep one stream as a waiting reader would and track another by weak reference.
    """
    started = asyncio.Event()

    async def cancelled(_relay, _app):
        started.set()
        raise asyncio.CancelledError

    app = SimpleNamespace(state=SimpleNamespace())
    monkeypatch.setattr(relay, "REAP_SECONDS", 0.005)
    monkeypatch.setattr(relay.Relay, "reap", cancelled)
    with pytest.raises(asyncio.CancelledError) as caught:
        async with relay.lifecycle(app):
            queue = app.state.relay
            for key in ("one", "two"):
                queue.send((key, False), 0, HELLO, LIMIT)
            waiting = queue.stream(("one", False))
            waiting.available.clear()
            other = weakref.ref(queue.stream(("two", False)))
            saved = weakref.ref(queue)
            del queue
            await asyncio.wait_for(started.wait(), 1)
    gc.collect()
    assert caught.value.__traceback__ is not None
    assert not hasattr(app.state, "relay")
    assert other() is None
    assert saved() is None or not saved().buffered
    assert not waiting.frames
    assert waiting.available.is_set()


@pytest.mark.parametrize("operation", ["snapshot", "result"])
def test_ack_frees_last_frame_while_isolate_is_idle(monkeypatch, operation):
    """Fit one download in the whole relay. Its ACK must free room for a second live isolate.

    Retry both POSTs after the ACK, including after the agent consumes the receipt.
    Neither retry may restore the payload or advance the next response.
    """
    app = relay.Relay()
    limit = SimpleNamespace(size=0, sha256="abc", limit=256)
    header = (
        b'J{"op":"snapshot","size":256}'
        if operation == "snapshot"
        else b'J{"op":"result","stdout":{"size":256},"stderr":{"size":0}}'
    )
    payload = b"B" + bytes(256)
    ack = b'J{"op":"ack","id":"done"}'
    monkeypatch.setattr(relay, "BUFFER_BYTES", len(header) + len(payload))
    for isolate in ("one", "two"):
        sender = (isolate, True)
        receiver = (isolate, False)
        for key, frames in (
            (receiver, [HELLO, b'J{"op":"state","size":0,"sha256":"abc"}']),
            (sender, [HELLO, header, payload]),
        ):
            for seq, frame in enumerate(frames):
                app.send(key, seq, frame, limit)
                assert app.read(app.stream(key), seq) == frame
            if key == receiver:
                assert app.read(app.stream(receiver), 2) is None
        assert app.buffered == len(payload)
        with monkeypatch.context() as patch:
            patch.setattr(relay, "BUFFER_BYTES", len(payload))
            app.send(receiver, 2, ack, limit)
        assert app.read(app.stream(receiver), 2) == ack
        assert app.read(app.stream(receiver), 3) is None
        app.send(sender, 2, payload, limit)
        app.send(receiver, 2, ack, limit)
        assert app.buffered == 0
        app.send(sender, 3, header, limit)
        assert app.read(app.stream(sender), 3) == header
        app.send(receiver, 2, ack, limit)
        assert app.read(app.stream(sender), 3) == header
        assert app.read(app.stream(sender), 4) is None


def test_received_can_replace_the_last_upload_frame_in_a_full_relay(monkeypatch):
    """An agent needs to acknowledge state before provisioning. Saturate the
    queue with its delivered final block, then retry both POSTs after the
    receipt. Neither retry may discard the following command.
    """
    app = relay.Relay()
    client, agent = ("one", False), ("one", True)
    limit = SimpleNamespace(size=256, sha256="abc", limit=256)
    state = b'J{"op":"state","size":256,"sha256":"abc"}'
    payload = b"B" + bytes(256)
    receipt = b'J{"op":"received"}'
    run = b'J{"op":"run"}'
    app.send(agent, 0, HELLO, limit)
    assert app.read(app.stream(agent), 0) == HELLO
    assert app.read(app.stream(agent), 1) is None
    for seq, frame in enumerate([HELLO, state, payload]):
        app.send(client, seq, frame, limit)
        assert app.read(app.stream(client), seq) == frame
    assert app.buffered == len(payload)
    monkeypatch.setattr(relay, "BUFFER_BYTES", app.buffered)
    app.send(agent, 1, receipt, limit)
    assert app.buffered == len(receipt)
    assert app.read(app.stream(agent), 1) == receipt
    assert app.read(app.stream(agent), 2) is None
    app.send(client, 2, payload, limit)
    app.send(client, 3, run, limit)
    assert app.read(app.stream(client), 3) == run
    app.send(agent, 1, receipt, limit)
    assert app.read(app.stream(client), 3) == run
    assert app.buffered == len(run)


@pytest.mark.parametrize("queued_cancel", [False, True])
def test_result_releases_the_matching_run_before_next_get(monkeypatch, queued_cancel):
    """A fast exit may precede the agent's next GET. Fill the queue with
    the delivered run and optionally a late cancel. A matching result must
    fit without consuming that cancel or redelivering the run on retries.
    """
    app = relay.Relay()
    client, agent = ("one", False), ("one", True)
    run = b'J{"op":"run","id":"one","command":"' + b"x" * 1024 + b'"}'
    cancel = b'J{"op":"cancel","id":"one"}'
    result = b'J{"op":"result","id":"one","stdout":{"size":0},"stderr":{"size":0}}'
    for key, frames in ((agent, [HELLO]), (client, [HELLO, STATE, b"Bab", run])):
        for seq, frame in enumerate(frames):
            app.send(key, seq, frame, LIMIT)
            assert app.read(app.stream(key), seq) == frame
        if key == agent:
            assert app.read(app.stream(agent), 1) is None
    if queued_cancel:
        app.send(client, 4, cancel, LIMIT)
    monkeypatch.setattr(relay, "BUFFER_BYTES", app.buffered)
    with pytest.raises(HTTPException) as wrong:
        app.send(agent, 1, result.replace(b"one", b"two"), LIMIT)
    assert wrong.value.status_code == 429
    app.send(agent, 1, result, LIMIT)
    app.send(client, 3, run, LIMIT)
    app.send(agent, 1, result, LIMIT)
    assert app.buffered == len(result) + (len(cancel) if queued_cancel else 0)
    assert not app.stream(client).delivered
    assert app.read(app.stream(client), 4) == (cancel if queued_cancel else None)
    assert app.read(app.stream(agent), 1) == result


@pytest.mark.anyio
async def test_abandoned_upload_releases_its_slot(monkeypatch):
    """An idle partial frame must not keep the upload permit after disconnect.

    Model a lost sender with a stalled body iterator, then deliver a complete
    frame at the same position to confirm that nothing was queued early.
    """
    queue = relay.Relay(uploads=asyncio.Semaphore(1))
    finished = asyncio.Event()

    async def authorized(*_args):
        return LIMIT

    async def body():
        if finished.is_set():
            yield HELLO
            return
        try:
            yield HELLO[:2]
            await asyncio.Event().wait()
        finally:
            finished.set()

    monkeypatch.setattr(relay, "authorize", authorized)
    monkeypatch.setattr(relay, "UPLOAD_IDLE_SECONDS", 0.01, raising=False)
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(relay=queue)), stream=body)
    with pytest.raises(HTTPException) as error:
        await asyncio.wait_for(relay.send(request, "one", 0, False), 1)
    assert error.value.status_code == 408
    assert finished.is_set() and not queue.uploads.locked()
    assert not queue.streams and not queue.buffered
    await relay.send(request, "one", 0, False)
    assert queue.read(queue.stream(("one", False)), 0) == HELLO


@pytest.mark.anyio
@pytest.mark.parametrize("outcome", ["success", "disconnect", "expired"])
async def test_streamed_upload_hands_off_one_buffer(monkeypatch, outcome):
    """Queue the original immutable bytes only after a second lease check.

    Observe the BytesIO handoff while feeding a full binary frame in chunks.
    A disconnect or failed recheck must close the buffer even if the caller
    retains the exception. A timeout in authorization is not an idle upload.
    """

    class Buffer(BytesIO):
        result = None

        def getvalue(self):
            self.result = super().getvalue()
            return self.result

    queue = relay.Relay(uploads=asyncio.Semaphore(1))
    stream = queue.stream(("one", False))
    stream.cursor = 2
    stream.pending = relay.CHUNK_BYTES
    frame = b"B" + bytes(range(256)) * (relay.CHUNK_BYTES // 256)
    buffer = Buffer()
    checks = 0

    async def authorize(*_args):
        nonlocal checks
        checks += 1
        if outcome == "expired" and checks == 2:
            raise TimeoutError("lease check")
        return LIMIT

    async def body():
        assert checks == 1
        for start in range(0, len(frame), 65536):
            yield frame[start : start + 65536]
        if outcome == "disconnect":
            raise ConnectionError("peer lost")

    monkeypatch.setattr(relay, "BytesIO", lambda: buffer, raising=False)
    monkeypatch.setattr(relay, "authorize", authorize)
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(relay=queue)), stream=body)
    if outcome == "success":
        await relay.send(request, "one", 2, False)
        assert queue.read(stream, 2) == frame
        assert stream.frames[0] is buffer.result
    else:
        error = TimeoutError if outcome == "expired" else ConnectionError
        with pytest.raises(error) as failure:
            await relay.send(request, "one", 2, False)
        assert str(failure.value) == ("lease check" if outcome == "expired" else "peer lost")
        assert not stream.frames and not queue.buffered
        assert stream.pending == relay.CHUNK_BYTES
    assert checks == (1 if outcome == "disconnect" else 2)
    assert buffer.closed and not queue.uploads.locked()
