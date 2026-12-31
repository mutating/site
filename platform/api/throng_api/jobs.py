import secrets
from dataclasses import replace
from datetime import timedelta
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response
from sqlalchemy import func, select

from throng_api import artifacts
from throng_api import outputs as out
from throng_api.agent_versions import scheduling_restriction
from throng_api.execution import (
    TASK_TERMINAL,
    TERMINAL,
    add_task,
    destroy_isolate,
    remember,
    replay,
    request_cancel,
)
from throng_api.file_storage import SqliteFileStorage
from throng_api.models import (
    AgentTask,
    Artifact,
    CIReservation,
    Command,
    CommandResult,
    Computer,
    DirectExchange,
    Isolate,
)
from throng_api.schemas import (
    CommandCreate,
    IDs,
    IsolateCreate,
    PaginationOffset,
    ServerReservation,
)
from throng_api.security import (
    access_token_scheme,
    authenticate,
    bearer,
    digest,
    owned,
    owned_filter,
    owner_access,
    owner_values,
)
from throng_api.serialization import public

router = APIRouter(
    prefix="/v1",
    tags=["execution"],
    dependencies=[Depends(access_token_scheme)],
    responses={401: {"model": out.TokenAuthenticationError}},
)


async def writable_isolate(session, isolate_id, principal):
    isolate = await session.get(Isolate, str(isolate_id))
    if isolate is None or (principal.token_kind == "personal" and isolate.company_id):
        raise HTTPException(404, "Resource not found")
    await owner_access(session, principal, isolate)
    if not isolate.is_direct and await session.scalar(
        select(CIReservation.id).where(CIReservation.isolate_id == isolate.id)
    ):
        raise HTTPException(409, "CI isolates are managed by Actions")
    return isolate


@router.post("/isolates", status_code=202, response_model=out.Isolate)
async def create_isolate(
    data: IsolateCreate, request: Request, response: Response, idempotency_key: str = Header()
):
    row = await reserve_isolate(data, request, idempotency_key)
    # A replay returns the original expiry but needs a fresh clock sample.
    response.headers["X-Isolate-Server-Time"] = request.app.state.clock().isoformat()
    return row


async def reserve_isolate(
    data: IsolateCreate | ServerReservation, request: Request, idempotency_key: str
):
    settings = request.app.state.settings
    async with request.app.state.db.write() as session:
        principal = await authenticate(session, request, "execute")
        if principal.token_kind == "personal" and data.company_id is not None:
            raise HTTPException(403, "Personal API tokens can only execute in the personal pool")
        payload = data.model_dump(mode="json")
        # Preserve hashes of v1 requests stored before these optional fields existed.
        for name, default in (("isolation_mode", None), ("retry_allowed", True)):
            if payload[name] == default:
                del payload[name]
        transfer = data.transfer if isinstance(data, IsolateCreate) else None
        namespace = principal.key
        if transfer is not None:
            # A second token for the same owner cannot take over a rendezvous.
            principal_key = digest(bearer(request))
            namespace = f"direct:{principal_key}"
        previous = await replay(session, namespace, "create_isolate", idempotency_key, payload)
        if previous:
            return public(await owned(session, Isolate, previous, principal))
        owner = await owner_values(session, principal, data.company_id)
        owner_condition = (
            Isolate.user_id == owner["user_id"]
            if owner["user_id"]
            else Isolate.company_id == owner["company_id"]
        )
        count, active = (
            await session.execute(
                select(func.count(), func.count().filter(Isolate.status != "destroying"))
                .select_from(Isolate)
                .where(owner_condition, Isolate.status.in_(["provisioning", "ready", "destroying"]))
            )
        ).one()
        if count >= settings.max_owner_isolates:
            # A replacement can race the agent's destroy acknowledgement.
            # Keep the slot charged until cleanup and allow a same-key retry.
            if transfer is not None and active < settings.max_owner_isolates:
                raise HTTPException(
                    429, "Waiting for isolate cleanup", headers={"Retry-After": "1"}
                )
            raise HTTPException(409, "Owner isolate quota exceeded")
        if isinstance(data, ServerReservation):
            artifact = await owned(session, Artifact, data.state_artifact_id, principal)
            if (artifact.user_id, artifact.company_id) != (owner["user_id"], owner["company_id"]):
                raise HTTPException(422, "Initial state must have the same owner as the isolate")
            file = await SqliteFileStorage(session).read_metadata(artifact.file_id)
            if file is None or not file.has_content:
                raise HTTPException(503, "Artifact storage is unavailable")
            if file.size_bytes > data.disk_bytes:
                raise HTTPException(
                    422, "Requested disk is smaller than the uploaded initial state"
                )
            timeout = settings.provisioning_timeout_seconds
        else:
            # The archive's wire size does not measure unpacked disk usage.
            limit = artifacts.artifact_limit(replace(principal, **owner))
            if transfer.size > limit:
                raise HTTPException(413, "Initial state exceeds the artifact limit")
            timeout = transfer.transfer_timeout + transfer.provisioning_timeout
        now = request.app.state.clock()
        values = data.model_dump(exclude={"company_id", "state_artifact_id", "transfer"})
        isolate = Isolate(
            **values,
            **owner,
            state_artifact_id=str(data.state_artifact_id)
            if isinstance(data, ServerReservation)
            else None,
            created_at=now,
            expires_at=now + timedelta(seconds=settings.isolate_ttl_seconds),
            provisioning_deadline=now + timedelta(seconds=timeout),
        )
        session.add(isolate)
        await session.flush()
        if transfer is not None:
            session.add(
                DirectExchange(
                    isolate_id=isolate.id,
                    principal_key=principal_key,
                    limit=limit,
                    ticket=secrets.token_hex(32),
                    **transfer.model_dump(),
                )
            )
        remember(session, namespace, "create_isolate", idempotency_key, payload, isolate.id)
        return public(isolate)


@router.get("/isolates", response_model=list[out.Isolate])
async def list_isolates(
    request: Request, limit: int = Query(100, ge=1, le=200), offset: PaginationOffset = 0
):
    async with request.app.state.db.read() as session:
        principal = await authenticate(session, request)
        rows = await session.scalars(
            select(Isolate)
            .where(owned_filter(Isolate, principal))
            .order_by(Isolate.created_at, Isolate.id)
            .limit(limit)
            .offset(offset)
        )
        return [public(row) for row in rows]


@router.get("/isolates/{isolate_id}", response_model=out.Isolate)
async def get_isolate(isolate_id: UUID, request: Request):
    async with request.app.state.db.read() as session:
        return public(
            await owned(session, Isolate, isolate_id, await authenticate(session, request))
        )


@router.post("/isolates/{isolate_id}/renew", response_model=out.Isolate)
async def renew_isolate(isolate_id: UUID, request: Request, response: Response):
    async with request.app.state.db.write() as session:
        principal = await authenticate(session, request, "execute")
        isolate = await writable_isolate(session, isolate_id, principal)
        now = request.app.state.clock()
        if isolate.status not in {"provisioning", "ready"} or isolate.expires_at <= now:
            raise HTTPException(409, "Isolate is no longer renewable")
        isolate.expires_at = now + timedelta(seconds=request.app.state.settings.isolate_ttl_seconds)
        response.headers["X-Isolate-Server-Time"] = now.isoformat()
        return public(isolate)


@router.delete("/isolates/{isolate_id}", status_code=202, response_model=out.Isolate)
async def delete_isolate(isolate_id: UUID, request: Request):
    async with request.app.state.db.write() as session:
        principal = await authenticate(session, request, "execute")
        isolate = await writable_isolate(session, isolate_id, principal)
        await destroy_isolate(
            session, isolate, request.app.state.clock(), request.app.state.settings
        )
        return public(isolate)


def check_ready(isolate, now):
    if isolate.is_direct:
        raise HTTPException(409, "Use the selected transport for commands and snapshots")
    if isolate.status != "ready" or isolate.expires_at <= now:
        raise HTTPException(409, "Isolate is not ready")


async def check_work_target(session, isolate, request, *, snapshot=False):
    """Check after flushing so a new floor rolls back the whole submission."""
    app = request.app.state
    if isolate.computer_id and (snapshot or app.settings.agent_release_manifest):
        computer = await session.get(Computer, isolate.computer_id)
        # During a user pause commands can queue, but an upgrade retires this isolate.
        level = scheduling_restriction(app.settings, computer)
        if level == "unavailable":
            raise HTTPException(503, "Release catalog unavailable")
        if level or (snapshot and not computer.can_start_work):
            raise HTTPException(409, "Agent is not accepting work")


@router.post("/isolates/{isolate_id}/commands", status_code=202, response_model=out.Command)
async def create_command(
    isolate_id: UUID, data: CommandCreate, request: Request, idempotency_key: str = Header()
):
    async with request.app.state.db.write() as session:
        principal = await authenticate(session, request, "execute")
        isolate = await writable_isolate(session, isolate_id, principal)
        operation = f"command:{isolate.id}"
        payload = data.model_dump(mode="json")
        previous = await replay(session, principal.key, operation, idempotency_key, payload)
        if previous:
            return public(await session.get(Command, previous))
        now = request.app.state.clock()
        check_ready(isolate, now)
        pending = await session.scalar(
            select(func.count())
            .select_from(Command)
            .where(Command.isolate_id == isolate.id, Command.status.not_in(TERMINAL))
        )
        if pending >= request.app.state.settings.max_pending_commands_per_isolate:
            raise HTTPException(409, "Pending command quota exceeded")
        isolate.next_sequence += 1
        command = Command(
            isolate_id=isolate.id,
            sequence=isolate.next_sequence,
            **data.model_dump(),
            created_at=now,
            queued_deadline=now
            + timedelta(seconds=request.app.state.settings.command_queue_timeout_seconds),
        )
        session.add(command)
        await session.flush()
        await check_work_target(session, isolate, request)
        remember(session, principal.key, operation, idempotency_key, payload, command.id)
        return public(command)


async def command_for_user(session, principal, command_id, *, mutate=False):
    command = await session.get(Command, str(command_id))
    if not command:
        raise HTTPException(404, "Command not found")
    if mutate:
        await writable_isolate(session, command.isolate_id, principal)
    else:
        await owned(session, Isolate, command.isolate_id, principal)
    return command


def command_status(command):
    return {
        "id": command.id,
        "isolate_id": command.isolate_id,
        "status": command.status,
        "terminal": command.status in TERMINAL,
        "started_at": command.started_at,
        "finished_at": command.finished_at,
        "cancel_reason": command.cancel_reason,
    }


async def poll_commands(session, principal, ids, *, include_results=False):
    # One statement keeps status/results and ownership in the same database
    # snapshot. Status polling must not load command text, environments or logs.
    keys = [str(key) for key in ids]
    statement = (
        select(
            Command.id,
            Command.isolate_id,
            Command.status,
            Command.started_at,
            Command.finished_at,
            Command.cancel_reason,
        )
        .join(Isolate, Isolate.id == Command.isolate_id)
        .where(Command.id.in_(keys), owned_filter(Isolate, principal))
    )
    if include_results:
        statement = statement.add_columns(CommandResult).outerjoin(
            CommandResult, CommandResult.command_id == Command.id
        )
    rows = {row.id: row for row in (await session.execute(statement))}
    if set(keys) - rows.keys():
        raise HTTPException(404, "Command not found")
    return [rows[key] for key in keys]


@router.post("/commands/statuses", response_model=list[out.Status])
async def command_statuses(data: IDs, request: Request):
    async with request.app.state.db.read() as session:
        principal = await authenticate(session, request)
        return [command_status(row) for row in await poll_commands(session, principal, data.ids)]


@router.post("/commands/results", response_model=list[out.ResultEnvelope])
async def command_results(data: IDs, request: Request):
    async with request.app.state.db.read() as session:
        principal = await authenticate(session, request)
        keys = [str(key) for key in data.ids]
        # A repeated ID can multiply a large inline log up to 200 times. Check
        # lengths without fetching log contents, then recheck after the data
        # query in case an agent completed a command between the two reads.
        text_length = (
            func.coalesce(func.length(CommandResult.stdout), 0)
            + func.coalesce(func.length(CommandResult.stderr), 0)
            + func.coalesce(func.length(CommandResult.error), 0)
            + func.coalesce(func.length(Command.cancel_reason), 0)
        )
        sizes = {
            row.id: 1024 + 6 * row.text_length
            for row in (
                await session.execute(
                    select(Command.id, text_length.label("text_length"))
                    .join(Isolate, Isolate.id == Command.isolate_id)
                    .outerjoin(CommandResult, CommandResult.command_id == Command.id)
                    .where(Command.id.in_(keys), owned_filter(Isolate, principal))
                )
            )
        }
        if set(keys) - sizes.keys():
            raise HTTPException(404, "Command not found")
        budget = request.app.state.settings.max_results_response_bytes
        if sum(sizes[key] for key in keys) > budget:
            raise HTTPException(422, "Result batch exceeds response size limit")
        rows = await poll_commands(session, principal, data.ids, include_results=True)
        if (
            sum(
                1024
                + 6
                * (
                    len(row.cancel_reason or "")
                    + sum(
                        len(getattr(row.CommandResult, field) or "")
                        for field in ("stdout", "stderr", "error")
                    )
                    if row.CommandResult
                    else len(row.cancel_reason or "")
                )
                for row in rows
            )
            > budget
        ):
            raise HTTPException(422, "Result batch exceeds response size limit")
        return [
            {
                "id": row.id,
                "status": row.status,
                "result": public(row.CommandResult) if row.CommandResult else None,
            }
            for row in rows
        ]


@router.post("/commands/cancel", status_code=202, response_model=list[out.Status])
async def cancel_commands(data: IDs, request: Request):
    async with request.app.state.db.write() as session:
        principal = await authenticate(session, request, "execute")
        commands = [
            await command_for_user(session, principal, key, mutate=True)
            for key in dict.fromkeys(data.ids)
        ]
        for command in commands:
            await request_cancel(
                session, command, request.app.state.clock(), request.app.state.settings
            )
        return [command_status(command) for command in commands]


@router.get("/commands/{command_id}", response_model=out.Command)
async def get_command(command_id: UUID, request: Request):
    async with request.app.state.db.read() as session:
        return public(
            await command_for_user(session, await authenticate(session, request), command_id)
        )


@router.post("/commands/{command_id}/cancel", status_code=202, response_model=out.Status)
async def cancel_command(command_id: UUID, request: Request):
    return (await cancel_commands(IDs(ids=[command_id]), request))[0]


@router.get("/commands/{command_id}/result", response_model=out.ResultEnvelope)
async def command_result(command_id: UUID, request: Request):
    return (await command_results(IDs(ids=[command_id]), request))[0]


@router.post("/isolates/{isolate_id}/snapshots", status_code=202, response_model=out.AgentTask)
async def snapshot(isolate_id: UUID, request: Request, idempotency_key: str = Header()):
    async with request.app.state.db.write() as session:
        principal = await authenticate(session, request, "execute")
        isolate = await writable_isolate(session, isolate_id, principal)
        operation = f"snapshot:{isolate.id}"
        previous = await replay(session, principal.key, operation, idempotency_key, {})
        if previous:
            return public(await session.get(AgentTask, previous))
        check_ready(isolate, request.app.state.clock())
        busy = await session.scalar(
            select(Command.id)
            .where(Command.isolate_id == isolate.id, Command.status.not_in(TERMINAL))
            .limit(1)
        )
        task_busy = await session.scalar(
            select(AgentTask.id)
            .where(AgentTask.isolate_id == isolate.id, AgentTask.status.not_in(TASK_TERMINAL))
            .limit(1)
        )
        if busy or task_busy:
            raise HTTPException(
                409, "Wait for isolate operations to finish before taking a snapshot"
            )
        task = await add_task(
            session,
            isolate,
            "snapshot",
            request.app.state.clock(),
            request.app.state.settings.snapshot_timeout_seconds,
        )
        await check_work_target(session, isolate, request, snapshot=True)
        remember(session, principal.key, operation, idempotency_key, {}, task.id)
        return public(task)


@router.get("/operations/{operation_id}", response_model=out.AgentTask)
async def operation(operation_id: UUID, request: Request):
    async with request.app.state.db.read() as session:
        principal = await authenticate(session, request)
        task = await session.get(AgentTask, str(operation_id))
        if not task:
            raise HTTPException(404, "Operation not found")
        await owned(session, Isolate, task.isolate_id, principal)
        return public(task)
