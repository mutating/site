"""Agent policy and confirmed cleanup; all mutations share the scheduler's lock."""

import hashlib
from datetime import timedelta
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from fastapi.encoders import jsonable_encoder
from pydantic import ValidationError
from sqlalchemy import delete, func, select

from throng_api import outputs as out
from throng_api.agent_versions import MANDATORY, check_agent_version, request_policy
from throng_api.agents import AGENT_SESSION_DOCS
from throng_api.artifacts import BINARY_UPLOAD_DOCS
from throng_api.availability import sync_capacity
from throng_api.computers import advance_connection, computer_for_user, mark_connection_used
from throng_api.execution import (
    fail_isolate,
    fingerprint,
    invalidate_computer,
    release_reservation,
    task_for_evidence,
    withdraw_outdated_creates,
)
from throng_api.models import (
    CPU_RESOURCE_ID,
    MEMORY_RESOURCE_ID,
    AgentCredential,
    AgentDiagnostic,
    AgentMutation,
    Computer,
    ComputerOwnership,
    ConnectionState,
    Isolate,
)
from throng_api.powercell_schemas import (
    Capacity,
    CapacityAccepted,
    Cleanup,
    DiagnosticAccepted,
    DiagnosticRecord,
    Disconnect,
    Eviction,
    OwnerCleanup,
)
from throng_api.resource_ledger import change_resource, resource_time, transfer_resources
from throng_api.security import (
    access_token_scheme,
    agent_auth,
    agent_credential_scheme,
    authenticate,
    authenticated_agent,
    bearer,
    check_installation,
    digest,
    owner_access,
    reject_forgotten_agent,
)
from throng_api.serialization import public
from throng_api.transport import ProtocolError
from throng_api.workload_images import POWERCELL_GUESTS

router = APIRouter(
    prefix="/agent/v1",
    tags=["Power Cell"],
    dependencies=[Depends(agent_credential_scheme)],
)
user_router = APIRouter(
    prefix="/v1", tags=["Power Cell management"], dependencies=[Depends(access_token_scheme)]
)


def mutation_key(request, operation, key):
    if not key.strip() or len(key) > 128:
        raise HTTPException(422, "Idempotency-Key of 1 to 128 characters is required")
    claimed_session = request.headers.get("x-agent-session")
    if claimed_session is not None:
        try:
            UUID(claimed_session)
        except ValueError as error:
            raise HTTPException(422, "X-Agent-Session must be a UUID") from error
    return digest(bearer(request)), operation, key


async def mutation_replay(session, request, operation, key, payload, *, credential_hash=None):
    identity = mutation_key(request, operation, key)
    identity = (credential_hash or identity[0], identity[1], identity[2])
    row = await session.get(AgentMutation, identity)
    if not row or row.expires_at <= request.app.state.clock():
        if row:
            await session.delete(row)
            await session.flush()
        return None
    if row.request_hash != fingerprint(payload) or row.session_id != request.headers.get(
        "x-agent-session"
    ):
        raise ProtocolError(
            "idempotency_conflict", "Idempotency key belongs to a different request or session"
        )
    return row.response


def mutation_save(session, request, operation, key, payload, response, *, credential_hash=None):
    identity = mutation_key(request, operation, key)
    session.add(
        AgentMutation(
            credential_hash=credential_hash or identity[0],
            operation=identity[1],
            key=identity[2],
            request_hash=fingerprint(payload),
            session_id=request.headers.get("x-agent-session"),
            response=jsonable_encoder(response),
            expires_at=request.app.state.clock()
            + timedelta(seconds=request.app.state.settings.agent_mutation_seconds),
        )
    )


@router.post("/capacity", response_model=CapacityAccepted, openapi_extra=AGENT_SESSION_DOCS)
async def capacity(data: Capacity, request: Request, idempotency_key: str = Header()):
    async with request.app.state.db.write() as session:
        computer = await agent_auth(session, request)
        payload = data.model_dump(mode="json")
        if computer.runtime in POWERCELL_GUESTS:
            if "image_families" not in data.model_fields_set:
                raise HTTPException(422, "Power Cell capacity requires image_families")
        elif not data.image_families:
            payload.pop("image_families")
        previous = await mutation_replay(session, request, "capacity", idempotency_key, payload)
        if previous:
            return previous
        if data.revision < computer.capacity_revision or (
            data.revision == computer.capacity_revision and payload != computer.capacity_report
        ):
            raise ProtocolError(
                "capacity_conflict", "Capacity revision is stale or has conflicting contents"
            )
        if computer.isolation_modes and data.default_isolation not in computer.isolation_modes:
            raise HTTPException(422, "Isolation mode was not advertised for this computer")
        now = request.app.state.clock()
        # Preserve occupied <= inventory. Falling targets never manufacture a release.
        for type_id, amount in (
            (CPU_RESOURCE_ID, data.cpu_millis),
            (MEMORY_RESOURCE_ID, data.memory_bytes),
        ):
            row = computer.resource(type_id)
            if row is None:
                raise HTTPException(409, "Computer resource inventory is incomplete")
            if amount > row.total:
                await change_resource(session, row, now, "capacity_changed", total=amount)
        computer.disk_bytes = max(computer.disk_bytes, data.disk_bytes)
        computer.target_cpu, computer.target_memory, computer.target_disk = (
            data.cpu_millis,
            data.memory_bytes,
            data.disk_bytes,
        )
        computer.capacity_revision, computer.capacity_report = data.revision, payload
        computer.accepting_work = (
            data.accepting_work and request_policy(request)[0] not in MANDATORY
        )
        computer.default_isolation = data.default_isolation
        computer.network_enabled, computer.internet_only = data.network_enabled, data.internet_only
        await sync_capacity(session, computer, now)
        response = {"revision": data.revision, "accepted": True}
        mutation_save(session, request, "capacity", idempotency_key, payload, response)
        return response


@router.post(
    "/isolates/{isolate_id}/evict", response_model=out.Isolate, openapi_extra=AGENT_SESSION_DOCS
)
async def evict(
    isolate_id: UUID, data: Eviction, request: Request, idempotency_key: str = Header()
):
    async with request.app.state.db.write() as session:
        computer = await agent_auth(session, request)
        payload = data.model_dump(mode="json")
        operation = f"evict:{isolate_id}"
        previous = await mutation_replay(session, request, operation, idempotency_key, payload)
        if previous:
            return previous
        isolate = await session.get(Isolate, str(isolate_id))
        if not isolate or isolate.computer_id != computer.id:
            raise HTTPException(404, "Isolate not assigned to this agent")
        if isolate.session_id != computer.session_id:
            raise ProtocolError("isolate_session_expired", "Isolate belongs to an obsolete session")
        # Closing a direct channel during DELETE can trigger an isolate_lost report.
        # The pending destroy still owns task completion and capacity release.
        direct_destroy = isolate.is_direct and isolate.status == "destroying"
        if isolate.destroyed_at is None and not direct_destroy:
            now = request.app.state.clock()
            # Agent can further restrict retries, never override a plugin prohibition.
            isolate.retry_allowed = isolate.retry_allowed and data.retry_allowed
            await fail_isolate(session, isolate, now, data.reason)
            await release_reservation(session, isolate, now)
            isolate.destroyed_at = now
            await sync_capacity(session, computer, now)
        response = public(isolate)
        mutation_save(session, request, operation, idempotency_key, payload, response)
        return response


async def settle(session, computer, now, reason):
    computer.accepting_work = False
    for isolate in await invalidate_computer(session, computer, now, reason):
        await release_reservation(session, isolate, now)
        isolate.destroyed_at = now
    computer.lease_expires_at = now
    await sync_capacity(session, computer, now)


async def detach_computer(session, computer, now, actor_id=None):
    await resource_time(session, now)
    await settle(session, computer, now, "logout")
    owner = await session.scalar(
        select(ComputerOwnership).where(ComputerOwnership.computer_id == computer.id)
    )
    if owner:
        await transfer_resources(
            session, computer, (owner.user_id, owner.company_id), (None, None), now, actor_id
        )
        await session.delete(owner)
    computer.connected_user_id = None
    computer.session_id = None
    await session.execute(delete(AgentCredential).where(AgentCredential.computer_id == computer.id))


@user_router.post("/computers/{computer_id}/unbind")
async def recover_unbind(
    computer_id: UUID, data: OwnerCleanup, request: Request, idempotency_key: str = Header()
):
    """Unlink an account's connection after the owner confirms local sandbox cleanup."""
    async with request.app.state.db.write() as session:
        principal = await authenticate(session, request, "manage")
        payload = data.model_dump(mode="json", exclude_none=True)
        state = await session.get(ConnectionState, str(computer_id))
        check_installation(state)
        operation = f"owner_unbind:{computer_id}"
        # A response lost during recovery must remain recoverable after a fresh login.
        identity = digest("powercell.owner-recovery.v1:" + principal.key)
        previous = await mutation_replay(
            session, request, operation, idempotency_key, payload, credential_hash=identity
        )
        if previous:
            return previous
        identifier = str(computer_id)
        response = {"unbound": True, "computer_id": identifier}
        if state is None:
            if data.protocol_version is not None or data.expected_revision is not None:
                raise ProtocolError(
                    "computer_connection_changed", "Computer connection has changed"
                )
        elif data.protocol_version is None or data.expected_revision is None:
            raise ProtocolError(
                "computer_connection_changed", "A versioned connection revision is required"
            )
        elif data.expected_revision > state.revision:
            raise ProtocolError("computer_connection_changed", "Computer connection has changed")
        # A lower revision has already been retired. Store the same acknowledgement
        # as an exact unbind so a retry cannot affect the replacement connection.
        if state is None or data.expected_revision == state.revision:
            computer = await computer_for_user(session, principal, computer_id, admin=True)
            await detach_computer(session, computer, request.app.state.clock(), principal.actor_id)
            if state is not None:
                state.advance()
        mutation_save(
            session,
            request,
            operation,
            idempotency_key,
            payload,
            response,
            credential_hash=identity,
        )
        return response


@router.post("/disconnect", openapi_extra=AGENT_SESSION_DOCS)
async def disconnect(data: Disconnect, request: Request, idempotency_key: str = Header()):
    async with request.app.state.db.write() as session:
        computer = await agent_auth(session, request, require_session=False)
        payload = data.model_dump(mode="json")
        previous = await mutation_replay(session, request, "disconnect", idempotency_key, payload)
        if previous:
            return previous
        # Exact retries work after disconnect, but a stale session cannot disconnect a new one.
        await agent_auth(session, request)
        now = request.app.state.clock()
        await withdraw_outdated_creates(
            session,
            now,
            request.app.state.settings,
            computer_id=computer.id,
            quitting=data.reason == "agent_quit",
        )
        await settle(session, computer, now, data.reason)
        response = {"disconnected": True, "computer_id": computer.id}
        mutation_save(session, request, "disconnect", idempotency_key, payload, response)
        return response


@router.post("/unbind")
async def unbind(data: Cleanup, request: Request, idempotency_key: str = Header()):
    async with request.app.state.db.write() as session:
        payload = data.model_dump(mode="json")
        await reject_forgotten_agent(session, request)
        previous = await mutation_replay(session, request, "unbind", idempotency_key, payload)
        if previous:
            # Unbinding removes the credential, so agent_auth cannot recover the OS.
            computer = await session.get(Computer, previous["computer_id"])
            if computer:
                request.scope["agent_os"] = computer.host_os
            check_agent_version(request)
            return previous
        computer = await agent_auth(session, request, require_session=False)
        now = request.app.state.clock()
        await detach_computer(session, computer, now)
        await advance_connection(session, computer.id)
        response = {"unbound": True, "computer_id": computer.id}
        mutation_save(session, request, "unbind", idempotency_key, payload, response)
        return response


async def bounded_body(request, limit):
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > limit:
            raise HTTPException(413, "Request exceeds the configured size limit")
        body.extend(chunk)
    request._body = bytes(body)
    return request._body


@router.put(
    "/diagnostics/{diagnostic_id}",
    response_model=DiagnosticAccepted,
    openapi_extra=BINARY_UPLOAD_DOCS,
)
async def diagnostic(diagnostic_id: UUID, request: Request):
    async with request.app.state.db.read() as session:
        await agent_auth(session, request, require_session=False)
    settings = request.app.state.settings
    content = await bounded_body(request, settings.max_diagnostic_bytes)
    try:
        data = DiagnosticRecord.model_validate_json(content)
    except ValidationError as error:
        raise HTTPException(422, "Expected a UTF-8 diagnostic record") from error
    if data.id != diagnostic_id:
        raise HTTPException(422, "Diagnostic ID does not match its URL")
    checksum = hashlib.sha256(content).hexdigest()
    async with request.app.state.db.write() as session:
        computer, credential, _ = await authenticated_agent(session, request, require_session=False)
        task = (
            await task_for_evidence(session, data.task_id, computer, credential, data.session_id)
            if data.task_id
            else None
        )
        now = request.app.state.clock()
        await session.execute(delete(AgentDiagnostic).where(AgentDiagnostic.expires_at <= now))
        previous = await session.get(AgentDiagnostic, (computer.id, str(diagnostic_id)))
        if previous:
            if previous.sha256 != checksum:
                raise HTTPException(409, "Diagnostic ID already has different contents")
            return {"id": previous.id, "sha256": previous.sha256}
        owner = (
            await session.get(Isolate, task.isolate_id)
            if task
            else await session.scalar(
                select(ComputerOwnership).where(ComputerOwnership.computer_id == computer.id)
            )
        )
        if not owner:
            raise HTTPException(409, "Computer needs an owner for diagnostics")
        # Session-only diagnostic metadata is an untrusted historical label, not authorization.
        if data.created > now + timedelta(minutes=5) or data.created < now - timedelta(
            days=settings.diagnostic_retention_days
        ):
            raise HTTPException(422, "Diagnostic timestamp is outside the retention window")
        usage = select(func.coalesce(func.sum(AgentDiagnostic.size_bytes), 0)).where(
            AgentDiagnostic.computer_id == computer.id
        )
        if computer.runtime in POWERCELL_GUESTS:
            usage = usage.where(
                AgentDiagnostic.user_id == owner.user_id,
                AgentDiagnostic.company_id == owner.company_id,
            )
        used = await session.scalar(usage)
        if used + len(content) > settings.max_computer_diagnostics_bytes:
            raise HTTPException(409, "Computer diagnostic quota exceeded")
        await mark_connection_used(session, computer.id)
        session.add(
            AgentDiagnostic(
                computer_id=computer.id,
                user_id=owner.user_id,
                company_id=owner.company_id,
                id=str(diagnostic_id),
                content=content,
                size_bytes=len(content),
                sha256=checksum,
                session_id=str(data.session_id) if data.session_id else None,
                task_id=str(data.task_id) if data.task_id else None,
                created_at=data.created,
                expires_at=data.created + timedelta(days=settings.diagnostic_retention_days),
            )
        )
        return {"id": str(diagnostic_id), "sha256": checksum}


@user_router.get("/computers/{computer_id}/diagnostics/{diagnostic_id}", response_class=Response)
async def read_diagnostic(computer_id: UUID, diagnostic_id: UUID, request: Request):
    async with request.app.state.db.read(snapshot=True) as session:
        principal = await authenticate(session, request)
        result = await session.execute(
            select(AgentDiagnostic, Computer.runtime)
            .join(Computer, Computer.id == AgentDiagnostic.computer_id)
            .where(
                AgentDiagnostic.computer_id == str(computer_id),
                AgentDiagnostic.id == str(diagnostic_id),
                AgentDiagnostic.expires_at > request.app.state.clock(),
                Computer.deleted_at.is_(None),
            )
        )
        match = result.one_or_none()
        if match is None:
            raise HTTPException(404, "Diagnostic not found")
        row, runtime = match
        if runtime not in POWERCELL_GUESTS:
            await computer_for_user(session, principal, computer_id, admin=True)
        await owner_access(session, principal, row, admin=True)
        await session.refresh(row, ["content"])
        return Response(
            row.content,
            media_type="application/octet-stream",
            headers={"X-Content-SHA256": row.sha256},
        )


async def prune_protocol(session, now):
    for model in (AgentMutation, AgentDiagnostic):
        await session.execute(delete(model).where(model.expires_at <= now))
