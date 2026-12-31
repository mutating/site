"""Ephemeral forwarding for HTTP-selected isolates on the API event loop.

POST and GET cursors start at zero independently in each direction. GET(n+1)
acknowledges GET(n). Acknowledging state or output releases its final frame.
The single-process API intentionally loses these streams on restart. Neither
the database nor the application logs should contain these frames.
"""

import asyncio
import hashlib
import logging
from collections import deque
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from io import BytesIO
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy import select

from throng_api import direct
from throng_api.agents import AGENT_SESSION_DOCS
from throng_api.artifacts import BINARY_CONTENT
from throng_api.availability import active_computer_session_filter
from throng_api.jsonutil import strict_json
from throng_api.models import Computer, Isolate
from throng_api.security import access_token_scheme, agent_credential_scheme

router = APIRouter(tags=["relay"])
CLIENT = "/v1/isolates/{isolate_id}/relay"
AGENT = "/agent" + CLIENT
POST_DOCS = {"requestBody": {"required": True, "content": BINARY_CONTENT}}
GET_DOCS = {200: {"content": BINARY_CONTENT}, 204: {"description": "No frame yet"}}
Sequence = Annotated[int, Query(ge=0, le=2**63 - 1)]
# Guest RPC plus escaped separators and quotes before the agent splits argv.
CONTROL_BYTES = (2 << 20) + 2 * 65_536
CHUNK_BYTES = 512 << 10
WINDOW = 4
BUFFER_BYTES = 64 << 20
STREAMS = 2048
MAX_UPLOADS = 32
UPLOAD_IDLE_SECONDS = 60.0
REAP_SECONDS = 5.0
POLL_SECONDS = 1.0


def busy():
    return HTTPException(429, "Relay window full", headers={"Retry-After": "1"})


def invalid():
    return HTTPException(422, "Invalid relay frame")


def file_size(item, limit):
    size = item.get("size") if isinstance(item, dict) else None
    if type(size) is not int or size < 0:
        raise invalid()
    if size > limit:
        raise HTTPException(413, "File exceeds the negotiated transfer limit")
    return size


def validate_frame(frame, pending, seq, exchange, agent):
    """Return the remaining byte budget and any decoded control fields."""
    if frame.startswith(b"B"):
        size = len(frame) - 1
        if size > CHUNK_BYTES:
            raise HTTPException(413, "Relay chunk too large")
        if not 0 < size <= pending:
            raise invalid()
        return pending - size, {}
    if pending or not frame.startswith(b"J"):
        raise invalid()
    try:
        item = strict_json(frame[1:].decode("utf-8"))
    except (ValueError, RecursionError):
        raise invalid() from None
    if not isinstance(item, dict):
        raise invalid()
    op = item.get("op")
    if seq == 0:
        if op != "hello":
            raise invalid()
    elif not agent and seq == 1:
        if (
            op != "state"
            or file_size(item, exchange.limit) != exchange.size
            or item.get("sha256") != exchange.sha256
        ):
            raise invalid()
        return exchange.size, item
    elif agent and op == "snapshot":
        return file_size(item, exchange.limit), item
    elif agent and op == "result":
        stdout = file_size(item.get("stdout"), exchange.limit)
        stderr = file_size(item.get("stderr"), exchange.limit)
        return stdout + stderr, item
    elif op not in (("received", "error") if agent else ("snapshot", "run", "cancel", "ack")):
        raise invalid()
    return 0, item


@dataclass
class Stream:
    frames: deque[bytes] = field(default_factory=deque)
    available: asyncio.Event = field(default_factory=asyncio.Event)
    cursor: int = 0
    delivered: bool = False
    pending: int = 0
    last_ack: bytes | None = None
    run: tuple[int, str] | None = None

    def repeated(self, seq, frame):
        offset = seq - self.cursor
        if offset == len(self.frames):
            return False
        if 0 <= offset < len(self.frames) and self.frames[offset] == frame:
            return True
        # The receiver can acknowledge a POST before its sender sees the 200.
        if offset == -1 and self.last_ack == hashlib.sha256(frame).digest():
            return True
        raise HTTPException(409, "Unexpected relay send sequence or conflicting retry")


@dataclass
class Relay:
    streams: dict[tuple[str, bool], Stream] = field(default_factory=dict)
    buffered: int = 0
    uploads: asyncio.Semaphore = field(default_factory=lambda: asyncio.Semaphore(MAX_UPLOADS))

    def stream(self, key):
        if key not in self.streams:
            if len(self.streams) >= STREAMS:
                raise busy()
            self.streams[key] = Stream()
        return self.streams[key]

    def send(self, key, seq, frame, exchange):
        stream = self.stream(key)
        if stream.repeated(seq, frame):
            return
        if len(stream.frames) >= WINDOW:
            raise busy()
        pending, item = validate_frame(frame, stream.pending, seq, exchange, key[1])
        op = item.get("op")
        command_id = item.get("id")
        # A fast result can arrive before the agent's next GET. Reclaim
        # only its delivered run, even if a late cancel is already queued.
        reply = self.streams.get((key[0], not key[1]))
        released = 0
        if reply and reply.delivered:
            ack = op == "ack" or (op == "received" and seq == 1)
            result = op == "result" and reply.run == (reply.cursor, command_id)
            if result or (ack and len(reply.frames) == 1 and not reply.pending):
                released = len(reply.frames[0])
        if self.buffered + len(frame) - released > BUFFER_BYTES:
            raise busy()
        if released:
            self.release(reply)
        if op == "run" and isinstance(command_id, str):
            stream.run = (seq, command_id)
        stream.pending = pending
        stream.frames.append(frame)
        self.buffered += len(frame)
        stream.available.set()

    def release(self, stream):
        frame = stream.frames.popleft()
        self.buffered -= len(frame)
        stream.last_ack = hashlib.sha256(frame).digest()
        if stream.run and stream.run[0] == stream.cursor:
            stream.run = None
        stream.cursor += 1
        stream.delivered = False

    def read(self, stream, seq):
        # All buffer and cursor mutations run without suspension on one loop.
        if seq == stream.cursor + 1 and stream.delivered:
            self.release(stream)
        if seq != stream.cursor:
            raise HTTPException(409, "Unexpected relay receive sequence")
        if stream.frames:
            stream.delivered = True
            return stream.frames[0]
        stream.available.clear()
        return None

    async def reap(self, app):
        candidates = {key[0] for key in self.streams}
        if not candidates:
            return
        now = app.state.clock()
        live = (
            select(Isolate.id)
            .join(Computer, Computer.id == Isolate.computer_id)
            .where(
                (Isolate.status == "ready")
                | ((Isolate.status == "provisioning") & (Isolate.provisioning_deadline > now)),
                active_computer_session_filter(now),
                Isolate.expires_at > now,
                Computer.session_id == Isolate.session_id,
            )
        )

        async def exclude_live(session):
            # Leave room for lease predicates under SQLite's 999-variable limit.
            ids = tuple(candidates)
            for start in range(0, len(ids), 500):
                query = live.where(Isolate.id.in_(ids[start : start + 500]))
                candidates.difference_update(await session.scalars(query))

        async with app.state.db.read() as session:
            await exclude_live(session)
        if not candidates:
            return
        # A renewal or heartbeat can hold the write lock across the old
        # deadline. Recheck only suspected expirations after its commit.
        async with app.state.db.write() as session:
            await exclude_live(session)
            for key in list(self.streams):
                if key[0] in candidates:
                    self.discard(key)

    def discard(self, key):
        stream = self.streams.pop(key)
        self.buffered -= sum(map(len, stream.frames))
        stream.frames.clear()
        stream.available.set()


@asynccontextmanager
async def lifecycle(app):
    """Release abandoned frames even if the isolate never makes another request."""
    relay = app.state.relay = Relay()
    stop = asyncio.Event()

    async def cleanup():
        while not stop.is_set():
            try:
                await asyncio.wait_for(stop.wait(), REAP_SECONDS)
            except TimeoutError:
                try:
                    await relay.reap(app)
                except Exception:
                    # Drivers can fail before SQLAlchemy wraps the connection
                    # error. Keep reaping after recovery, as the controller does.
                    logging.getLogger(__name__).warning("Relay cleanup will retry")

    task = asyncio.create_task(cleanup(), name="relay-cleanup")
    try:
        yield
    finally:
        stop.set()
        try:
            await task
        finally:
            # Readers and a retained cancellation traceback may outlive the app.
            for key in list(relay.streams):
                relay.discard(key)
            del app.state.relay


async def authorize(request, isolate_id, agent):
    exchange = await direct.read_exchange(request, isolate_id, agent=agent)
    if exchange.transport != "http":
        raise HTTPException(409, "HTTP transport was not selected")
    return exchange


async def _read_upload(request, frame):
    try:
        async with asyncio.timeout(UPLOAD_IDLE_SECONDS) as idle:
            async for chunk in request.stream():
                if frame.tell() + len(chunk) > CONTROL_BYTES + 1:
                    raise HTTPException(413, "Relay frame too large")
                frame.write(chunk)
                if chunk:
                    idle.reschedule(asyncio.get_running_loop().time() + UPLOAD_IDLE_SECONDS)
    except TimeoutError:
        raise HTTPException(408, "Relay frame upload stalled") from None


async def send(request, isolate_id, seq, agent):
    await authorize(request, isolate_id, agent)
    relay = request.app.state.relay
    # Incomplete uploads also need a bound, independently of queued frames.
    if relay.uploads.locked():
        raise busy()
    async with relay.uploads:
        with BytesIO() as frame:
            await _read_upload(request, frame)
            # A slow request body must not outlive the lease authorizing it.
            exchange = await authorize(request, isolate_id, agent)
            relay.send((str(isolate_id), agent), seq, frame.getvalue(), exchange)
        return {}


async def receive(request, isolate_id, seq, agent):
    await authorize(request, isolate_id, agent)
    relay = request.app.state.relay
    stream = relay.stream((str(isolate_id), not agent))
    frame = relay.read(stream, seq)
    if frame is None:
        try:
            await asyncio.wait_for(stream.available.wait(), POLL_SECONDS)
        except TimeoutError:
            return Response(status_code=204, headers={"Cache-Control": "no-store"})
        await authorize(request, isolate_id, agent)
        frame = relay.read(stream, seq)
    return Response(
        frame, media_type="application/octet-stream", headers={"Cache-Control": "no-store"}
    )


@router.post(CLIENT, dependencies=[Depends(access_token_scheme)], openapi_extra=POST_DOCS)
async def send_to_agent(request: Request, isolate_id: UUID, seq: Sequence):
    return await send(request, isolate_id, seq, False)


@router.get(
    CLIENT, dependencies=[Depends(access_token_scheme)], response_class=Response, responses=GET_DOCS
)
async def receive_from_agent(request: Request, isolate_id: UUID, seq: Sequence):
    return await receive(request, isolate_id, seq, False)


@router.post(
    AGENT,
    dependencies=[Depends(agent_credential_scheme)],
    openapi_extra={**POST_DOCS, **AGENT_SESSION_DOCS},
)
async def send_to_client(request: Request, isolate_id: UUID, seq: Sequence):
    return await send(request, isolate_id, seq, True)


@router.get(
    AGENT,
    dependencies=[Depends(agent_credential_scheme)],
    openapi_extra=AGENT_SESSION_DOCS,
    response_class=Response,
    responses=GET_DOCS,
)
async def receive_from_client(request: Request, isolate_id: UUID, seq: Sequence):
    return await receive(request, isolate_id, seq, True)
