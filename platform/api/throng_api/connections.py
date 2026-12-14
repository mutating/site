"""Power Cell connections keyed by the client installation UUID."""

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from pydantic import UUID4
from sqlalchemy import select

from throng_api.benchmarks import archive_runs
from throng_api.computers import (
    computer_for_user,
    connected_to_account,
    has_unpooled_account_binding,
    retire_idle_computer,
)
from throng_api.database import current_revision
from throng_api.execution import remember, replay
from throng_api.models import (
    CPU_RESOURCE_ID,
    MEMORY_RESOURCE_ID,
    AgentCredential,
    Computer,
    ComputerOwnership,
    ConnectionState,
    utcnow,
)
from throng_api.powercell import detach_computer, settle
from throng_api.powercell_schemas import (
    ComputerConnection,
    ConnectionAttempt,
    ConnectionRevision,
    ForgetComputer,
)
from throng_api.resource_ledger import add_resource, change_resource, transfer_resources
from throng_api.security import (
    access_token_scheme,
    authenticate,
    check_installation,
    owner_access,
    owner_values,
    personal,
    reserved_agent_key,
)
from throng_api.transport import ProtocolError
from throng_api.workload_images import DEFAULT_POWERCELL_GUEST, IMAGE_ALIASES, POWERCELL_GUESTS

router = APIRouter(
    prefix="/v1", tags=["Power Cell connection"], dependencies=[Depends(access_token_scheme)]
)
public_router = APIRouter(tags=["Power Cell capabilities"])


@public_router.get("/v1/agent-capabilities")
async def capabilities(
    request: Request,
    response: Response,
    installation: UUID4 | None = Header(default=None, alias="X-PowerCell-Installation"),
):
    # A reinstalled app may derive an ID that was itself forgotten. An active
    # installation and an unknown ID must return identical capabilities.
    response.headers["Cache-Control"] = "no-store"
    if installation is not None:
        async with request.app.state.db.read() as session:
            check_installation(await session.get(ConnectionState, str(installation)))
    return {
        "protocol_version": 1,
        "extensions": [
            "powercell.connection.v1",  # Existing bindings and agent sessions.
            "powercell.connection.v2",
            "powercell.capacity.v1",
            "powercell.eviction.v1",
            "powercell.diagnostics.v1",
            "powercell.recovery.v1",
            "powercell.isolation.v1",
            "powercell.images.v1",
        ],
        "runtime": DEFAULT_POWERCELL_GUEST.runtime,
        "images": ["ubuntu:24.04"],
        "image_families": ["ghcr.io/actions/actions-runner"],
        "image_aliases": IMAGE_ALIASES,
    }


async def connection_state(session, computer_id):
    computer = await session.get(Computer, computer_id)
    state = await session.get(ConnectionState, computer_id)
    check_installation(state)
    if state is None:
        # An existing Power Cell registration must have its own connection state.
        if computer is not None and (
            computer.deleted_at is None or computer.runtime in POWERCELL_GUESTS
        ):
            raise HTTPException(409, "Computer ID is already in use")
        # Retired generic computers can still have benchmark history to archive.
        state = ConnectionState(computer_id=computer_id, revision=int(computer is not None))
    credential = (
        await session.scalar(
            select(AgentCredential).where(AgentCredential.computer_id == computer_id)
        )
        if computer is not None
        else None
    )
    return computer, state, credential


def reject_future_revision(expected: int, current: int) -> None:
    if expected > current:
        raise ProtocolError(
            "computer_connection_revision_ahead",
            "The expected connection revision has not been reached",
        )


@router.get("/computers/{computer_id}/connection", response_model=ConnectionRevision)
async def connection_revision(computer_id: UUID4, request: Request):
    async with request.app.state.db.read(snapshot=True) as session:
        principal = await authenticate(session, request, "manage")
        user_id = personal(principal)
        identifier = str(computer_id)
        computer, state, credential = await connection_state(session, identifier)
        connected = credential is not None or await has_unpooled_account_binding(
            session, identifier
        )
        if connected and computer.registered_by_user_id != user_id:
            await computer_for_user(session, principal, computer_id, admin=True)
        return {"revision": state.revision, "connected": connected}


@router.delete("/computers/{computer_id}/connection")
async def cancel_connection(computer_id: UUID4, data: ConnectionAttempt, request: Request):
    """Retire an unused attempt regardless of which request reached the lock first."""
    async with request.app.state.db.write() as session:
        principal = await authenticate(session, request, "manage")
        user_id = personal(principal)
        identifier = str(computer_id)
        computer, state, credential = await connection_state(session, identifier)
        expected = data.expected_revision
        reject_future_revision(expected, state.revision)
        reply = {"unbound": True, "computer_id": identifier}
        unpooled = credential is None and await has_unpooled_account_binding(session, identifier)
        if credential is None and not unpooled:
            if state.revision == expected:
                state.advance()
                session.add(state)
            return reply
        hashless = data.credential_hash is None
        if state.revision != expected + 1 and (not hashless or state.revision != expected):
            return reply
        if (
            credential is not None
            and not hashless
            and credential.token_hash != data.credential_hash
        ):
            return reply
        different_account = computer.registered_by_user_id != user_id
        if different_account:
            if credential is None and not hashless:
                return reply
            try:
                await computer_for_user(session, principal, computer_id, admin=True)
            except HTTPException as error:
                raise ProtocolError(
                    "computer_connection_changed",
                    "Sign in with the account that started this connection",
                ) from error
        if (
            different_account
            or hashless
            or credential is None
            or not state.cancellable
            or computer.session_id is not None
        ):
            return {"unbound": False, "computer_id": identifier, "revision": state.revision}
        await retire_idle_computer(session, computer, request.app.state.clock(), user_id)
        state.advance()
        return reply


@router.put("/computers/{computer_id}/connection")
async def connect_computer(computer_id: UUID4, data: ComputerConnection, request: Request):
    async with request.app.state.db.write() as session:
        principal = await authenticate(session, request, "manage")
        user_id = personal(principal)
        identifier = str(computer_id)
        computer, state, credential = await connection_state(session, identifier)
        if await reserved_agent_key(session, data.credential_hash, assigning_to=identifier):
            raise ProtocolError("credential_retired", "Generate a new agent credential")
        reject_future_revision(data.expected_revision, state.revision)
        if (
            credential is not None
            and credential.revoked_at is None
            and computer.registered_by_user_id == user_id
            and credential.token_hash == data.credential_hash
            and state.revision == data.expected_revision + 1
        ):
            if computer.host_os is None and computer.host_architecture is None:
                computer.host_os = data.host_os
                computer.host_architecture = data.host_architecture
            return {"computer_id": identifier}
        if data.expected_revision != state.revision:
            raise ProtocolError("computer_connection_changed", "Computer connection has changed")
        existing_owner = (
            await session.scalar(
                select(ComputerOwnership).where(ComputerOwnership.computer_id == identifier)
            )
            if computer is not None
            else None
        )
        bound = credential is not None or await has_unpooled_account_binding(session, identifier)
        if bound and computer.registered_by_user_id != user_id:
            try:
                await computer_for_user(session, principal, computer_id, admin=True)
            except HTTPException as error:
                raise HTTPException(409, "Computer is already connected") from error
        elif existing_owner is not None:
            await owner_access(session, principal, existing_owner, admin=True)
        if bound:
            raise ProtocolError(
                "computer_recovery_required",
                "Recover the existing computer connection",
                headers={"X-PowerCell-Connection-Revision": str(state.revision)},
            )
        owner = None
        if data.assign_pool:
            try:
                owner = await owner_values(session, principal, data.company_id, admin=True)
            except HTTPException as error:
                raise ProtocolError("pool_access_changed", "Choose an available pool") from error
        now = request.app.state.clock()
        if existing_owner is not None:
            await detach_computer(session, computer, now, user_id)
        if computer is not None:
            await archive_runs(session, identifier, state.revision)
        inventory = data.model_dump(
            exclude={
                "company_id",
                "cpu_millis",
                "memory_bytes",
                "credential_hash",
                "assign_pool",
                "expected_revision",
                "protocol_version",
            }
        )
        if computer is None:
            computer = Computer(id=identifier, resources=[])
            session.add(computer)
        elif existing_owner is None:
            computer.enabled = True
            for row in computer.resources:
                if row.deleted_at is None and row.resource_type_id not in (
                    CPU_RESOURCE_ID,
                    MEMORY_RESOURCE_ID,
                ):
                    await change_resource(
                        session, row, now, "deleted", deleted=True, actor_id=user_id
                    )
        for name, value in inventory.items():
            setattr(computer, name, value)
        if computer.deleted_at is not None:
            computer.created_at = utcnow()
        computer.registered_by_user_id = user_id
        computer.connected_user_id = user_id if principal.password_login else None
        pool_revision = await current_revision(session)
        if owner is None:
            computer.unassigned_pool_revision = pool_revision
        computer.deleted_at = None
        state.credential_hash = data.credential_hash
        state.advance(cancellable=True)
        session.add(state)
        computer.reset_capacity_report()
        computer.accepting_work = False
        computer.last_seen_at = computer.lease_expires_at = None
        computer.default_isolation = "vm" if "vm" in data.isolation_modes else "shared"
        computer.network_enabled = False
        computer.internet_only = True
        await session.flush()
        if owner is not None:
            session.add(ComputerOwnership(computer_id=identifier, revision=pool_revision, **owner))
            await session.flush()
            await transfer_resources(
                session,
                computer,
                (None, None),
                (owner["user_id"], owner["company_id"]),
                now,
                user_id,
            )
        for type_id, total in (
            (CPU_RESOURCE_ID, data.cpu_millis),
            (MEMORY_RESOURCE_ID, data.memory_bytes),
        ):
            row = computer.resource(type_id)
            if row is None:
                await add_resource(session, computer, type_id, total, now, user_id)
            else:
                await change_resource(session, row, now, "updated", total=total, actor_id=user_id)
        session.add(
            AgentCredential(
                computer_id=identifier,
                token_hash=data.credential_hash,
                created_by_user_id=principal.actor_id,
            )
        )
        return {"computer_id": identifier}


@router.post("/connected-computers/{computer_id}/forget", status_code=204)
async def forget_computer(
    computer_id: UUID4, data: ForgetComputer, request: Request, idempotency_key: str = Header()
):
    """Permanently retire this installation, even when its pool is no longer readable."""
    identifier = str(computer_id)
    async with request.app.state.db.write() as session:
        principal = await authenticate(session, request, "manage")
        account = personal(principal)
        operation = "forget_computer"
        payload = {"computer_id": identifier, "expected_revision": data.expected_revision}
        if await replay(session, principal.key, operation, idempotency_key, payload):
            return
        computer = await session.scalar(
            connected_to_account(account).where(Computer.id == identifier)
        )
        if computer is None:
            raise HTTPException(404, "Connected computer not found")
        state = await session.get(ConnectionState, identifier)
        if state is None:
            state = ConnectionState(computer_id=identifier, revision=0)
            session.add(state)
        if state.revision != data.expected_revision:
            raise ProtocolError("computer_connection_changed", "Computer connection has changed")
        now = request.app.state.clock()
        credential = await session.scalar(
            select(AgentCredential.token_hash).where(AgentCredential.computer_id == identifier)
        )
        state.credential_hash = credential or state.credential_hash
        state.forgotten_at = now
        await settle(session, computer, now, "computer_forgotten")
        await archive_runs(session, identifier, state.revision or 1)
        await retire_idle_computer(session, computer, now, account)
        state.advance()
        remember(session, principal.key, operation, idempotency_key, payload, identifier)
