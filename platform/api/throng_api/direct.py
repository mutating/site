"""Rendezvous and asynchronous metadata for direct isolate sessions."""

from base64 import b64decode
from datetime import UTC, datetime
from secrets import compare_digest
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import AwareDatetime, Field, field_validator, model_validator
from sqlalchemy import and_, select

from throng_api.agents import AGENT_SESSION_DOCS
from throng_api.availability import active_computer_session
from throng_api.execution import check_new_work
from throng_api.models import AgentTask, Computer, DirectEvent, DirectExchange, Isolate
from throng_api.schemas import Candidate, Input
from throng_api.security import (
    access_token_scheme,
    agent_credential_scheme,
    authenticate,
    authenticated_agent,
    bearer,
    digest,
    owned_row,
)

router = APIRouter(tags=["direct execution"])
_AGENT = "/agent/v1/isolates/{isolate_id}"
_CLIENT = "/v1/isolates/{isolate_id}"


class Offer(Input):
    candidates: list[Candidate] = Field(max_length=16)
    certificate: str = Field(max_length=16_384)

    @model_validator(mode="after")
    def check_certificate(self):
        if self.candidates and not self.certificate:
            raise ValueError("A direct endpoint requires its certificate")
        # The client pins and checks the actual DER certificate during the TLS handshake.
        b64decode(self.certificate, validate=True)
        return self


Transport = Literal["p2p", "http"]
ByteCount = Annotated[int, Field(strict=True, ge=0, le=2**63 - 1)]


class Choice(Input):
    transport: Transport


class CommandEvent(Input):
    id: UUID
    started_at: AwareDatetime
    finished_at: AwareDatetime
    status: Literal["completed", "cancelled", "timed_out", "failed"]
    returncode: Annotated[int, Field(strict=True, ge=-(2**31), lt=2**31)] | None
    sent_bytes: ByteCount
    received_bytes: ByteCount
    transport: Transport

    @field_validator("started_at", "finished_at", mode="before")
    @classmethod
    def require_timestamp(cls, value):
        if not isinstance(value, str) or "T" not in value:
            raise ValueError("Expected an RFC 3339 timestamp")
        return value

    @field_validator("started_at", "finished_at")
    @classmethod
    def normalize_timestamp(cls, value: datetime) -> datetime:
        try:
            return value.astimezone(UTC)
        except OverflowError as error:
            raise ValueError("Timestamp outside the UTC range") from error

    @model_validator(mode="after")
    def check_outcome(self):
        if self.finished_at < self.started_at:
            raise ValueError("Command completion precedes command start")
        if self.status == "completed" and self.returncode is None:
            raise ValueError("A completed command requires its exit code")
        return self


class EventBatch(Input):
    events: list[CommandEvent] = Field(min_length=1, max_length=200)


async def _exchange(
    session,
    request: Request,
    isolate_id: UUID | str,
    *,
    agent: bool,
    reporting: bool = False,
    snapshot: bool = False,
) -> DirectExchange:
    """Authorize the two peers independently, including on every fallback request."""
    if agent:
        # Both checks of each relay upload need the session, never its inventory.
        computer, _, _ = await authenticated_agent(session, request, load_resources=False)
        assignment = (
            select(Isolate, DirectExchange)
            .outerjoin(DirectExchange)
            .where(Isolate.id == str(isolate_id), Isolate.computer_id == computer.id)
        )
        row = (await session.execute(assignment)).one_or_none()
        if row is None:
            raise HTTPException(404, "Isolate not assigned to this agent")
        isolate, exchange = row
        if isolate.session_id != computer.session_id:
            raise HTTPException(409, "Isolate belongs to an obsolete session")
    else:
        principal = await authenticate(session, request, "execute", snapshot=snapshot)
        # The offer and computer may both be missing during provisioning.
        assigned = and_(
            Computer.id == Isolate.computer_id, Computer.session_id == Isolate.session_id
        )
        offer = (
            select(
                Isolate,
                DirectExchange,
                Computer.online,
                Computer.session_id,
                Computer.lease_expires_at,
            )
            .select_from(Isolate)
            .outerjoin(DirectExchange)
            .outerjoin(Computer, assigned)
            .where(Isolate.id == str(isolate_id))
        )
        peer = (await session.execute(offer)).one_or_none()
        isolate = await owned_row(
            session, Isolate, isolate_id, principal, peer[0] if peer else None
        )
        exchange = peer[1] if peer else None

    if exchange is None or (
        not agent and not compare_digest(exchange.principal_key, digest(bearer(request)))
    ):
        raise HTTPException(404, "Exchange not found")

    # Delayed command metadata may arrive after teardown. Only the original
    # agent session can submit it, and it never grants access to the channel.
    if not reporting:
        now = request.app.state.clock()
        check_new_work(isolate, "create" if isolate.status == "provisioning" else "run", now)
        if not agent and isolate.computer_id is not None and not active_computer_session(peer, now):
            raise HTTPException(409, "The assigned agent session is no longer active")
    return exchange


async def read_exchange(request: Request, isolate_id: UUID | str, *, agent: bool) -> DirectExchange:
    """Keep ordinary reads lock-free, but confirm a conflict after concurrent renewals."""
    db = request.app.state.db
    try:
        async with db.read(snapshot=True) as session:
            return await _exchange(session, request, isolate_id, agent=agent, snapshot=True)
    except HTTPException as error:
        if error.status_code != 409:
            raise
    # A heartbeat or renewal that held the write lock before expiry can
    # commit after our snapshot. Check both leases again before retiring a peer.
    async with db.write() as session:
        return await _exchange(session, request, isolate_id, agent=agent)


@router.post(
    _AGENT + "/offer",
    dependencies=[Depends(agent_credential_scheme)],
    openapi_extra=AGENT_SESSION_DOCS,
)
async def publish_offer(isolate_id: UUID, data: Offer, request: Request):
    async with request.app.state.db.write() as session:
        exchange = await _exchange(session, request, isolate_id, agent=True)
        if exchange.candidates is None:
            # The scheduler can reassign an undelivered create. Do not let the
            # previous candidate pin a certificate before it claims the task.
            delivered = await session.scalar(
                select(AgentTask.id).where(
                    AgentTask.isolate_id == exchange.isolate_id,
                    AgentTask.kind == "create",
                    AgentTask.status.in_(["dispatched", "accepted"]),
                    AgentTask.delivered_at.is_not(None),
                    AgentTask.deadline > request.app.state.clock(),
                )
            )
            if delivered is None:
                raise HTTPException(409, "The create task has not been delivered")
            exchange.candidates = data.candidates
            exchange.certificate = data.certificate
        elif exchange.candidates != data.candidates or exchange.certificate != data.certificate:
            raise HTTPException(409, "Offer already published")
        return {}


@router.get(_CLIENT + "/offer", dependencies=[Depends(access_token_scheme)])
async def read_offer(isolate_id: UUID, request: Request, response: Response):
    response.headers["Cache-Control"] = "no-store"
    exchange = await read_exchange(request, isolate_id, agent=False)
    if exchange.candidates is None:
        return {}
    return {
        "candidates": exchange.candidates,
        "certificate": exchange.certificate,
        "ticket": exchange.ticket,
        "limit": exchange.limit,
    }


@router.post(_CLIENT + "/transport", dependencies=[Depends(access_token_scheme)])
async def select_transport(isolate_id: UUID, data: Choice, request: Request):
    # The serialized write guarantees a single winner even on concurrent retries.
    async with request.app.state.db.write() as session:
        exchange = await _exchange(session, request, isolate_id, agent=False)
        if exchange.candidates is None:
            raise HTTPException(409, "Waiting for the agent offer")
        if data.transport == "p2p" and not exchange.candidates:
            raise HTTPException(409, "Agent did not offer direct transport")
        if exchange.transport is not None and exchange.transport != data.transport:
            raise HTTPException(409, "Transport already selected")
        exchange.transport = data.transport
        return data


@router.get(
    _AGENT + "/transport",
    dependencies=[Depends(agent_credential_scheme)],
    openapi_extra=AGENT_SESSION_DOCS,
)
async def read_transport(isolate_id: UUID, request: Request, response: Response):
    response.headers["Cache-Control"] = "no-store"
    exchange = await read_exchange(request, isolate_id, agent=True)
    return {"transport": exchange.transport} if exchange.transport else {}


@router.post(
    _AGENT + "/events",
    dependencies=[Depends(agent_credential_scheme)],
    openapi_extra=AGENT_SESSION_DOCS,
)
async def record_events(isolate_id: UUID, data: EventBatch, request: Request):
    async with request.app.state.db.write() as session:
        exchange = await _exchange(session, request, isolate_id, agent=True, reporting=True)
        table = DirectEvent.__table__
        rows = await session.execute(
            select(table).where(
                table.c.isolate_id == exchange.isolate_id,
                table.c.id.in_([str(event.id) for event in data.events]),
            )
        )
        seen = {row["id"]: row for row in rows.mappings()}
        pending = []
        for event in data.events:
            if exchange.transport != event.transport:
                raise HTTPException(409, "Event transport differs from the selected transport")
            identifier = str(event.id)
            values = dict(event.model_dump(), isolate_id=exchange.isolate_id, id=identifier)
            if identifier in seen:
                if seen[identifier] != values:
                    raise HTTPException(409, "Conflicting command metadata")
                continue
            pending.append(values)
            seen[identifier] = values
        if pending:
            await session.execute(table.insert(), pending)
        return {}
