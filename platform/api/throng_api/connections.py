"""Power Cell connections keyed by the client installation UUID."""

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import delete, select

from throng_api.benchmarks import archive_runs
from throng_api.database import current_revision
from throng_api.execution import fingerprint
from throng_api.models import (
    CPU_RESOURCE_ID,
    MEMORY_RESOURCE_ID,
    AgentCredential,
    CancelledConnectionAttempt,
    Computer,
    ComputerOwnership,
    DeletedComputerConnection,
)
from throng_api.powercell import detach_computer
from throng_api.powercell_schemas import ComputerConnection, ConnectionAttempt, ConnectionRevision
from throng_api.resource_ledger import add_resource, change_resource, transfer_resources
from throng_api.security import (
    access_token_scheme,
    authenticate,
    owner_access,
    owner_values,
    personal,
)
from throng_api.transport import ProtocolError
from throng_api.workload_images import IMAGE_ALIASES

router = APIRouter(
    prefix="/v1", tags=["Power Cell connection"], dependencies=[Depends(access_token_scheme)]
)
public_router = APIRouter(tags=["Power Cell capabilities"])


@public_router.get("/v1/agent-capabilities")
async def capabilities():
    return {
        "protocol_version": 1,
        "extensions": [
            "powercell.connection.v2",
            "powercell.capacity.v1",
            "powercell.eviction.v1",
            "powercell.diagnostics.v1",
            "powercell.recovery.v1",
            "powercell.isolation.v1",
            "powercell.images.v1",
        ],
        "runtime": "powercell-ubuntu-arm64-v1",
        "images": ["ubuntu:24.04"],
        "image_families": ["ghcr.io/actions/actions-runner"],
        "image_aliases": IMAGE_ALIASES,
    }


async def revision(session, computer_id, computer):
    if computer is None:
        deleted = await session.get(DeletedComputerConnection, computer_id)
        return deleted.revision if deleted is not None else 0
    if computer.connection_revision is None:
        raise HTTPException(409, "Computer ID is already in use")
    return computer.connection_revision


@router.get("/computers/{computer_id}/connection", response_model=ConnectionRevision)
async def connection_revision(computer_id: UUID, request: Request):
    async with request.app.state.db.read(snapshot=True) as session:
        personal(await authenticate(session, request, "manage"))
        identifier = str(computer_id)
        computer = await session.get(Computer, identifier)
        return {"revision": await revision(session, identifier, computer)}


@router.delete("/computers/{computer_id}/connection")
async def cancel_connection(computer_id: UUID, data: ConnectionAttempt, request: Request):
    """Retire an abandoned attempt whether its PUT arrives before or after cancellation."""
    async with request.app.state.db.write() as session:
        principal = await authenticate(session, request, "manage")
        user_id = personal(principal)
        identifier = str(computer_id)
        computer = await session.get(Computer, identifier)
        current = await revision(session, identifier, computer)
        expected = data.expected_revision
        reply = {"unbound": True, "computer_id": identifier}
        if computer is not None and computer.session_id is not None:
            return reply
        if current == expected:
            # The attempt hash fences its delayed PUT without changing another binding's revision.
            await session.merge(
                CancelledConnectionAttempt(
                    computer_id=identifier, revision=expected, credential_hash=data.credential_hash
                )
            )
            return reply
        if computer is None or current != expected + 1:
            return reply

        credential = await session.scalar(
            select(AgentCredential).where(AgentCredential.computer_id == identifier)
        )
        if (
            credential is None
            or credential.token_hash != data.credential_hash
            or credential.connection_request_revision != expected
        ):
            return reply
        if computer.registered_by_user_id != user_id:
            raise HTTPException(409, "Sign in with the account that started this connection")
        # The original account may retire its untouched attempt after losing pool access.
        await detach_computer(session, computer, request.app.state.clock(), user_id)
        return reply


@router.put("/computers/{computer_id}/connection")
async def connect_computer(computer_id: UUID, data: ComputerConnection, request: Request):
    async with request.app.state.db.write() as session:
        principal = await authenticate(session, request, "manage")
        user_id = personal(principal)
        identifier = str(computer_id)
        computer = await session.get(Computer, identifier)
        previous_revision = await revision(session, identifier, computer)
        request_hash = fingerprint(data.model_dump(mode="json"))
        credential = None
        if computer is not None:
            credential = await session.scalar(
                select(AgentCredential).where(AgentCredential.computer_id == identifier)
            )
            if credential is not None:
                if (
                    computer.registered_by_user_id == user_id
                    and credential.token_hash == data.credential_hash
                ):
                    if credential.connection_request_hash == request_hash:
                        return {"computer_id": identifier}
                    raise ProtocolError(
                        "connection_request_changed",
                        "Connection request differs from the original request for this key",
                    )
        if data.expected_revision != previous_revision:
            raise ProtocolError("computer_connection_changed", "Computer connection has changed")
        if await session.get(
            CancelledConnectionAttempt, (identifier, previous_revision, data.credential_hash)
        ):
            raise ProtocolError("connection_attempt_cancelled", "Connection attempt was cancelled")

        existing_owner = None
        if computer is not None:
            existing_owner = await session.scalar(
                select(ComputerOwnership).where(ComputerOwnership.computer_id == identifier)
            )
        if credential is not None and computer.registered_by_user_id != user_id:
            raise HTTPException(409, "Computer is already connected")
        if existing_owner is not None:
            await owner_access(session, principal, existing_owner, admin=True)
        if credential is not None and computer.session_id is not None:
            raise ProtocolError(
                "computer_recovery_required",
                "Recover the existing computer connection",
                headers={"X-PowerCell-Recovery-Fingerprint": credential.token_hash},
            )
        owner = (
            await owner_values(session, principal, data.company_id, admin=True)
            if data.assign_pool
            else None
        )
        now = request.app.state.clock()
        if credential is not None or existing_owner is not None:
            await detach_computer(session, computer, now, user_id)
        if computer is not None:
            await archive_runs(session, identifier, previous_revision)
        await session.execute(
            delete(CancelledConnectionAttempt).where(
                CancelledConnectionAttempt.computer_id == identifier
            )
        )
        inventory = data.model_dump(
            exclude={
                "company_id",
                "cpu_millis",
                "memory_bytes",
                "credential_hash",
                "assign_pool",
                "expected_revision",
            }
        )
        if computer is None:
            if previous_revision:
                await session.execute(
                    delete(DeletedComputerConnection).where(
                        DeletedComputerConnection.computer_id == identifier
                    )
                )
            computer = Computer(id=identifier, resources=[])
            session.add(computer)
        elif existing_owner is None and credential is None:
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
        computer.registered_by_user_id = user_id
        computer.connected_user_id = user_id if principal.password_login else None
        computer.connection_revision = previous_revision + 1
        computer.pool_revoked_credential_hash = None
        computer.reset_capacity_report()
        computer.accepting_work = False
        computer.last_seen_at = computer.lease_expires_at = None
        computer.default_isolation = "vm" if "vm" in data.isolation_modes else "shared"
        computer.network_enabled = False
        computer.internet_only = True
        await session.flush()
        if owner is not None:
            session.add(
                ComputerOwnership(
                    computer_id=identifier, revision=await current_revision(session), **owner
                )
            )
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
                connection_request_hash=request_hash,
                connection_request_revision=data.expected_revision,
            )
        )
        return {"computer_id": identifier}
