import asyncio
import time
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from sqlalchemy import and_, case, or_, select
from sqlalchemy.orm import load_only
from starlette.datastructures import MutableHeaders
from starlette.responses import JSONResponse

from throng_api import artifacts
from throng_api import outputs as out
from throng_api.agent_versions import MANDATORY, check_agent_version, rejection, request_policy
from throng_api.artifacts import (
    BINARY_DOWNLOAD_RESPONSES,
    BINARY_UPLOAD_DOCS,
    artifact_download_response,
    artifact_view,
    check_storage_quota,
    create_artifact,
    receive_file,
)
from throng_api.availability import sync_capacity
from throng_api.ci import (
    await_github_assignment,
    close_runner_exit,
    reservation_authorized,
    retain_runner_for_assignment,
    runner_dispatch_allowed,
    timely_runner_exit,
)
from throng_api.execution import (
    TASK_TERMINAL,
    TERMINAL,
    TaskNotAssigned,
    check_new_work,
    clean_start,
    complete_task,
    fingerprint,
    note_command_started,
    remember,
    replay,
    task_for_agent,
    task_for_evidence,
)
from throng_api.file_storage import SqliteFileStorage
from throng_api.models import (
    AgentTask,
    Artifact,
    CIReservation,
    Command,
    Computer,
    ComputerOwnership,
    DirectExchange,
    Isolate,
    TaskArtifact,
)
from throng_api.schemas import Claim, SessionStart, TaskComplete
from throng_api.security import (
    agent_auth,
    agent_credential_scheme,
    agent_identity,
    authenticated_agent,
    renew_agent,
)
from throng_api.serialization import public
from throng_api.transport import ProtocolError
from throng_api.workload_images import POWERCELL_GUESTS


async def restrict_session(request):
    app = request.app.state
    async with app.db.read() as session:
        try:
            computer, _ = await agent_identity(session, request, load_resources=False)
        except HTTPException:
            # Let the endpoint report revocation or resolve an exact unbind
            # retry from its saved mutation before applying a platform floor.
            return ""
        level, _ = request_policy(request)
        active = request.headers.get("x-agent-session")
        if level not in MANDATORY or not active or computer.session_id != active:
            return level
        if not computer.accepting_work:
            request.scope["draining"] = True
            return level
        computer_id = computer.id
    async with app.db.write() as session:
        computer = await session.get(Computer, computer_id)
        if computer and computer.session_id == active and computer.accepting_work:
            computer.accepting_work = False
            await sync_capacity(session, computer, app.clock())
    return level


class VersionGate:
    def __init__(self, app, settings):
        self.app = app
        self.settings = settings

    async def __call__(self, scope, receive, send):
        path = scope.get("path", "")
        if not self.settings.agent_release_manifest or not path.startswith("/agent/v1/"):
            return await self.app(scope, receive, send)
        request = Request(scope)
        level, _ = request_policy(request)
        if level in MANDATORY:
            level = await restrict_session(request)
            if blocked := rejection(request, level):
                body = {"code": blocked.code, "severity": level}
                if blocked.status_code == 403:
                    body["detail"] = blocked.detail
                error = JSONResponse(
                    body,
                    status_code=blocked.status_code,
                    headers={"X-Compute-Update": level},
                )
                return await error(scope, receive, send)

        async def with_hint(message):
            if message["type"] == "http.response.start" and message["status"] != 401:
                # The minimum may have changed during a long poll.
                hint, build = request_policy(request)
                if hint or build:
                    MutableHeaders(scope=message)["X-Compute-Update"] = hint or f"build-{build}"
            await send(message)

        await self.app(scope, receive, with_hint)


router = APIRouter(
    prefix="/agent/v1",
    tags=["agent protocol v1"],
    dependencies=[Depends(agent_credential_scheme)],
)

# The runtime guard stays in agent_auth(), preserving 401 for invalid credentials
# and 409 for absent/expired sessions instead of introducing a validation-only 422.
AGENT_SESSION_DOCS = {
    "parameters": [
        {
            "name": "X-Agent-Session",
            "in": "header",
            "required": True,
            "schema": {"type": "string", "format": "uuid"},
            "description": "Session ID returned by POST /agent/v1/session. Missing, expired or superseded sessions return 409.",
        }
    ]
}


async def delivery_payload(session, task, request):
    """Inject credentials only when delivering work to its authenticated assigned agent."""
    result = public(task)
    if task.status in TASK_TERMINAL:
        return result
    if task.kind == "create":
        if "state_artifact_id" in task.payload:
            isolate = await session.get(Isolate, task.isolate_id)
            result["payload"] = {**task.payload, "limit": artifacts.artifact_limit(isolate)}
            return result
        exchange = await session.get(DirectExchange, task.isolate_id)
        if exchange is None or not exchange.ticket:
            return None
        # AgentTask is also exposed by /v1/operations. Never persist the ticket there.
        result["payload"] = {
            **task.payload,
            "transfer": {
                "size": exchange.size,
                "sha256": exchange.sha256,
                "client_candidates": exchange.client_candidates,
                "transfer_timeout": exchange.transfer_timeout,
                "provisioning_timeout": exchange.provisioning_timeout,
                "limit": exchange.limit,
                "ticket": exchange.ticket,
            },
        }
        return result
    if task.kind != "run":
        return result
    reservation = await task_reservation(session, task)
    if reservation is None:
        return result
    if not await runner_task_allowed(session, request, reservation, request.app.state.clock()):
        return None
    credentials = request.app.state.github.unseal(reservation.credentials)
    result["payload"] = {
        **task.payload,
        "env": {**task.payload.get("env", {}), "POWERCELL_GITHUB_JIT_CONFIG": credentials["jit"]},
    }
    return result


async def task_reservation(session, task):
    return await session.scalar(
        select(CIReservation).where(CIReservation.command_id == task.command_id)
    )


async def runner_task_allowed(session, request, reservation, now):
    return request.app.state.github is not None and await runner_dispatch_allowed(
        session, reservation, now
    )


def session_info(computer, now):
    return {
        "protocol_version": 1,
        "computer_id": computer.id,
        "session_id": computer.session_id,
        "server_time": now,
        "lease_expires_at": computer.lease_expires_at,
    }


@router.post("/session", response_model=out.AgentSession)
async def start_session(data: SessionStart, request: Request, idempotency_key: str = Header()):
    async with request.app.state.db.write() as session:
        computer = await agent_auth(session, request, require_session=False)
        if computer.runtime in POWERCELL_GUESTS and "protocol_version" not in data.model_fields_set:
            raise HTTPException(422, "Power Cell session requires protocol_version")
        now = request.app.state.clock()
        namespace = f"agent:{computer.id}"
        payload = data.model_dump(mode="json")
        previous = await replay(session, namespace, "start_session", idempotency_key, payload)
        if previous:
            if (
                previous != computer.session_id
                or not computer.online
                or computer.lease_expires_at <= now
            ):
                raise ProtocolError(
                    "session_handshake_obsolete",
                    "Handshake belongs to an expired or superseded session",
                )
        else:
            expected = str(data.previous_session_id) if data.previous_session_id else None
            if expected != computer.session_id:
                raise ProtocolError(
                    "session_handshake_obsolete",
                    "Session changed; reconcile and clean up before starting again",
                )
            await clean_start(session, computer, now, request.app.state.settings)
            remember(
                session, namespace, "start_session", idempotency_key, payload, computer.session_id
            )
        # Clean up the previous session under its own release policy.
        computer.agent_version = request.headers.get("x-compute-version")
        check_agent_version(request)
        return session_info(computer, now)


@router.get("/session", response_model=out.CurrentAgentSession, response_model_exclude_unset=True)
async def current_session(request: Request, include_pool: bool = False):
    async with request.app.state.db.read(snapshot=include_pool) as session:
        computer = await agent_auth(session, request, require_session=False)
        now = request.app.state.clock()
        state = {
            "computer_id": computer.id,
            "session_id": computer.session_id,
            "server_time": now,
            "lease_expires_at": computer.lease_expires_at,
            "active": bool(
                computer.online and computer.lease_expires_at and computer.lease_expires_at > now
            ),
        }
        if include_pool:
            state["pool_owner"] = (
                (
                    await session.execute(
                        select(ComputerOwnership.user_id, ComputerOwnership.company_id).where(
                            ComputerOwnership.computer_id == computer.id
                        )
                    )
                )
                .mappings()
                .one_or_none()
            )
        return state


@router.post("/heartbeat", response_model=out.AgentSession, openapi_extra=AGENT_SESSION_DOCS)
async def heartbeat(request: Request):
    async with request.app.state.db.write() as session:
        computer, _, level = await authenticated_agent(session, request)
        now = request.app.state.clock()
        renew_agent(computer, now, request.app.state.settings)
        if level in MANDATORY:
            computer.accepting_work = False
        await sync_capacity(session, computer, now)
        return session_info(computer, now)


def claim_filter(computer, now, level, *, check_isolate=False):
    ordinary = computer.can_start_work and not level
    if check_isolate:
        ordinary = and_(
            ordinary,
            Isolate.expires_at > now,
            or_(
                and_(
                    AgentTask.kind == "create",
                    Isolate.status == "provisioning",
                    Isolate.provisioning_deadline > now,
                ),
                and_(AgentTask.kind.in_(["run", "snapshot"]), Isolate.status == "ready"),
            ),
        )
    return and_(
        AgentTask.computer_id == computer.id,
        AgentTask.session_id == computer.session_id,
        AgentTask.status.in_(["pending", "dispatched"]),
        AgentTask.deadline > now,
        or_(AgentTask.kind.in_(["cancel", "destroy"]), ordinary),
    )


@router.post("/tasks/claim", response_model=out.ClaimedTasks, openapi_extra=AGENT_SESSION_DOCS)
async def claim(data: Claim, request: Request, response: Response):
    response.headers["Cache-Control"] = "no-store"
    settings = request.app.state.settings
    until = time.monotonic() + min(data.wait_seconds, settings.long_poll_max_seconds)
    while True:
        # An empty poll doesn't need the global mutation lock. Recheck under the
        # write lock before dispatching; the read never grants execution rights.
        async with request.app.state.db.read() as session:
            computer, _, level = await authenticated_agent(session, request)
            now = request.app.state.clock()
            pending = await session.scalar(
                select(AgentTask.id).where(claim_filter(computer, now, level)).limit(1)
            )
            result = {**session_info(computer, now), "tasks": []}
        if pending is None:
            if check_agent_version(request) in MANDATORY and not request.scope.get("draining"):
                return result
        else:
            found, result = await dispatch_tasks(request, data.limit)
            if found:
                return result
        # Long polls never hold a transaction while sleeping.
        if time.monotonic() >= until or await request.is_disconnected():
            return result
        await asyncio.sleep(min(settings.long_poll_interval, max(0, until - time.monotonic())))


async def dispatch_tasks(request, limit):
    async with request.app.state.db.write() as session:
        computer, credential, level = await authenticated_agent(session, request)
        now = request.app.state.clock()
        # Hold the rows so delivery_payload's session.get finds both direct
        # tickets and managed isolate owners without a query per create.
        tasks = (
            await session.execute(
                select(AgentTask, DirectExchange, Isolate)
                .options(load_only(Isolate.user_id, Isolate.company_id, raiseload=True))
                .join(Isolate, Isolate.id == AgentTask.isolate_id)
                .outerjoin(
                    DirectExchange,
                    and_(
                        AgentTask.kind == "create",
                        DirectExchange.isolate_id == AgentTask.isolate_id,
                    ),
                )
                .where(claim_filter(computer, now, level, check_isolate=True))
                .order_by(
                    case(
                        (AgentTask.kind == "destroy", 0),
                        (AgentTask.kind == "cancel", 1),
                        else_=2,
                    ),
                    AgentTask.created_at,
                    AgentTask.id,
                )
                .limit(limit)
            )
        ).all()
        # Payload preparation can await CI admission. Recheck the whole batch
        # after the last await, before marking any task as dispatched.
        deliveries = [
            (task, await delivery_payload(session, task, request)) for task, _, _ in tasks
        ]
        restricted = check_agent_version(request)
        delivered = []
        for task, payload in deliveries:
            if payload is None or (restricted and task.kind not in ("cancel", "destroy")):
                continue
            task.status = "dispatched"
            task.agent_credential_id = credential.id
            task.delivered_at = task.delivered_at or now
            payload.update(status=task.status, delivered_at=task.delivered_at)
            delivered.append(payload)
        return bool(tasks), {**session_info(computer, now), "tasks": delivered}


def check_task_admission(request, task, computer=None):
    """Check after the last await, before delivery or acceptance in this transaction."""
    level = check_agent_version(request)
    if task.accepted_at is not None or task.kind in ("cancel", "destroy"):
        return
    # A worker retries 503, whereas 409/426 permanently retire a dispatched task.
    if level == "unavailable":
        raise HTTPException(503, "Release catalog unavailable")
    if computer is None:
        if level:
            raise HTTPException(426, "Update required")
    elif level or not computer.can_start_work:
        raise ProtocolError("agent_not_accepting", "Agent is not accepting work")


@router.get("/tasks/{task_id}", response_model=out.AgentTask, openapi_extra=AGENT_SESSION_DOCS)
async def get_task(task_id: UUID, request: Request, response: Response):
    response.headers["Cache-Control"] = "no-store"
    async with request.app.state.db.read() as session:
        computer, _, _ = await authenticated_agent(session, request, load_resources=False)
        task = await task_for_agent(session, task_id, computer)
        result = await delivery_payload(session, task, request)
        check_task_admission(request, task)
        if result is None:
            raise HTTPException(409, "Task no longer accepts delivery")
        return result


@router.post("/tasks/{task_id}/ack", response_model=out.AgentTask, openapi_extra=AGENT_SESSION_DOCS)
async def acknowledge(task_id: UUID, request: Request):
    async with request.app.state.db.write() as session:
        computer = await agent_auth(session, request)
        task = await task_for_agent(session, task_id, computer)
        now = request.app.state.clock()
        if task.status in TASK_TERMINAL or task.delivered_at is None or task.deadline <= now:
            raise ProtocolError("task_not_awaiting_ack", "Task is not awaiting acknowledgement")
        isolate = None
        if task.accepted_at is None:
            isolate = await session.get(Isolate, task.isolate_id)
            check_new_work(isolate, task.kind, now)
        if task.kind == "run":
            reservation = await task_reservation(session, task)
            if reservation is not None:
                if not await runner_task_allowed(session, request, reservation, now):
                    raise ProtocolError("task_not_awaiting_ack", "CI task is no longer authorized")
                if (
                    isolate is not None
                    and reservation.github_job_id is not None
                    and reservation.status == "preparing"
                ):
                    retain_runner_for_assignment(reservation, isolate, reservation.deadline)
        check_task_admission(request, task, computer)
        task.status = "accepted"
        task.accepted_at = task.accepted_at or now
        return public(task)


@router.post(
    "/tasks/{task_id}/started", response_model=out.AgentTask, openapi_extra=AGENT_SESSION_DOCS
)
async def started(task_id: UUID, request: Request):
    async with request.app.state.db.write() as session:
        computer = await agent_auth(session, request)
        task = await task_for_agent(session, task_id, computer)
        now = request.app.state.clock()
        if (
            task.kind != "run"
            or task.status in TASK_TERMINAL
            or task.delivered_at is None
            or task.deadline <= now
        ):
            raise ProtocolError("task_not_startable", "Task cannot be started")
        command = await session.get(Command, task.command_id)
        if command.started_at is None:
            # /started reports execution after the VM accepted the command.
            isolate = await session.get(Isolate, task.isolate_id)
            check_new_work(isolate, task.kind, now)
            if command.status != "cancel_requested":
                await await_github_assignment(session, command, isolate, now)
        check_task_admission(request, task, computer)
        note_command_started(command, task, now, request.app.state.settings)
        return public(task)


@router.post(
    "/tasks/{task_id}/complete", response_model=out.AgentTask, openapi_extra=AGENT_SESSION_DOCS
)
async def complete(task_id: UUID, data: TaskComplete, request: Request):
    async with request.app.state.db.write() as session:
        computer = await agent_auth(session, request)
        task = await task_for_agent(session, task_id, computer)
        now = request.app.state.clock()
        new_run_receipt = task.kind == "run" and task.completion_hash is None
        await complete_task(session, task, data, now, request.app.state.settings)
        if new_run_receipt:
            reservation = await task_reservation(session, task)
            if (
                reservation is not None
                and timely_runner_exit(reservation, now)
                and await reservation_authorized(session, reservation)
            ):
                # Publish the runner exit with the receipt, before a later GitHub event.
                close_runner_exit(reservation, now)
        return public(task)


async def missing_assignment_receipt(session, computer, original_session, command_id):
    # A missing run can still supply a later cancellation. Check only work
    # in the caller's current session, irrespective of who owns the task ID.
    code = "task_not_found"
    if command_id is not None and computer.session_id == str(original_session):
        open_command = (
            select(Command.id)
            .join(Isolate, Isolate.id == Command.isolate_id)
            .where(
                Command.id == str(command_id),
                Command.status.not_in(TERMINAL),
                Isolate.computer_id == computer.id,
                Isolate.session_id == computer.session_id,
            )
            .exists()
        )
        pending_cancel = (
            select(AgentTask.id)
            .where(
                AgentTask.command_id == str(command_id),
                AgentTask.computer_id == computer.id,
                AgentTask.session_id == computer.session_id,
                AgentTask.kind == "cancel",
                AgentTask.status.not_in(TASK_TERMINAL),
            )
            .exists()
        )
        if await session.scalar(select(or_(open_command, pending_cancel))) is False:
            code = "assignment_obsolete"
    # Only this authenticated endpoint can attest to the missing assignment.
    # All lookup and ownership failures have the same response for this scope.
    return JSONResponse(
        status_code=404,
        content={"detail": "Resource not found", "code": code},
        headers={"Cache-Control": "no-store"},
    )


OriginalSession = Annotated[
    UUID,
    Header(
        alias="X-Agent-Session", description="UUID of the original session that received the task."
    ),
]
OriginalCommand = Annotated[
    UUID | None, Header(alias="X-Agent-Command", description="Original command UUID.")
]


@router.get(
    "/tasks/{task_id}/receipt",
    response_model=out.TaskReceipt,
    responses={204: {"description": "No proof of obsolescence. Use the exact POST receipt."}},
)
async def obsolete_task_receipt(
    task_id: UUID,
    request: Request,
    response: Response,
    original_session: OriginalSession,
    command_id: OriginalCommand,
):
    """Check a run or its cancellation when a large upload cannot reach the server."""
    response.headers["Cache-Control"] = "no-store"
    return await read_receipt(request, task_id, original_session, command_id)


@router.post("/tasks/{task_id}/receipt", response_model=out.TaskReceipt)
async def receipt(
    task_id: UUID,
    data: TaskComplete,
    request: Request,
    original_session: OriginalSession,
    command_id: OriginalCommand = None,
):
    """Reconcile an exact result without renewing or reviving its original session."""
    return await read_receipt(request, task_id, original_session, command_id, data)


async def read_receipt(request, task_id, original_session, command_id, data=None):
    async with request.app.state.db.read() as session:
        computer, credential, _ = await authenticated_agent(session, request, require_session=False)
        try:
            task = await task_for_evidence(session, task_id, computer, credential, original_session)
        except TaskNotAssigned:
            return await missing_assignment_receipt(session, computer, original_session, command_id)
        accepted = task.completion_hash is not None
        if data is None and (
            accepted
            or task.kind not in {"run", "cancel"}
            or task.command_id != str(command_id)
            or task.status != "obsolete"
        ):
            return Response(status_code=204, headers={"Cache-Control": "no-store"})
        if accepted and task.completion_hash != fingerprint(data.model_dump()):
            raise ProtocolError("completion_conflict", "Task already has a different completion")
        now = request.app.state.clock()
        active = bool(
            computer.online
            and computer.session_id == task.session_id
            and computer.lease_expires_at > now
            and task.deadline > now
            and task.status not in TASK_TERMINAL
        )
        return {"accepted": accepted, "active": active, "task_status": task.status}


async def upload_target(session, request, task_id, purpose):
    computer, _, _ = await authenticated_agent(session, request, load_resources=False)
    task = await task_for_agent(session, task_id, computer)
    permitted = (task.kind == "snapshot" and purpose == "snapshot") or (
        task.kind in {"run", "cancel"} and purpose in {"stdout", "stderr"}
    )
    if not permitted or task.status in TASK_TERMINAL or task.delivered_at is None:
        raise HTTPException(409, "Artifact is not allowed for this task")
    if task.deadline <= request.app.state.clock():
        raise ProtocolError("task_expired", "Task deadline has expired")
    return task


@router.put(
    "/tasks/{task_id}/artifacts/{purpose}",
    response_model=out.Artifact,
    openapi_extra={**AGENT_SESSION_DOCS, **BINARY_UPLOAD_DOCS},
)
async def upload(task_id: UUID, purpose: Literal["stdout", "stderr", "snapshot"], request: Request):
    async with request.app.state.db.read() as session:
        task = await upload_target(session, request, task_id, purpose)
        isolate = await session.get(Isolate, task.isolate_id)
        limit = artifacts.artifact_limit(isolate)
    content, checksum = await receive_file(request, limit)
    async with request.app.state.db.write() as session:
        task = await upload_target(session, request, task_id, purpose)
        attachment = await session.get(TaskArtifact, (task.id, purpose))
        if attachment:
            previous = await session.get(Artifact, attachment.artifact_id)
            file = await SqliteFileStorage(session).read_metadata(previous.file_id)
            if file is None or not file.has_content:
                raise HTTPException(503, "Artifact storage is unavailable")
            if file.sha256 != checksum or file.size_bytes != len(content):
                raise HTTPException(409, "A different artifact already exists for this purpose")
            return artifact_view(previous, file)
        isolate = await session.get(Isolate, task.isolate_id)
        owner = {"user_id": isolate.user_id, "company_id": isolate.company_id}
        await check_storage_quota(session, owner, len(content), request.app.state.settings)
        artifact, file = await create_artifact(
            session,
            owner,
            f"{purpose}.{'tar' if purpose == 'snapshot' else 'log'}",
            content,
            checksum=checksum,
        )
        session.add(TaskArtifact(task_id=task.id, purpose=purpose, artifact_id=artifact.id))
        await session.flush()
        return artifact_view(artifact, file)


@router.get(
    "/artifacts/{artifact_id}/content",
    response_class=Response,
    responses=BINARY_DOWNLOAD_RESPONSES,
    openapi_extra=AGENT_SESSION_DOCS,
)
async def download(artifact_id: UUID, request: Request):
    async with request.app.state.db.read(snapshot=True) as session:
        computer = await agent_auth(session, request)
        assigned = await session.scalar(
            select(Isolate.id)
            .where(
                Isolate.computer_id == computer.id,
                Isolate.session_id == computer.session_id,
                Isolate.state_artifact_id == str(artifact_id),
                Isolate.status.in_(["provisioning", "ready"]),
            )
            .limit(1)
        )
        if not assigned:
            raise HTTPException(404, "Artifact not assigned to this agent")
        artifact = await session.get(Artifact, str(artifact_id))
        file = await SqliteFileStorage(session).read(artifact.file_id)
        if file is None:
            raise HTTPException(503, "Artifact storage is unavailable")
        return artifact_download_response(
            file, request.headers.get("range"), request.headers.get("if-range")
        )
