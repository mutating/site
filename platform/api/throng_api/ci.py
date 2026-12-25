"""Repository CI bindings and OIDC-authenticated, idempotent runner reservations."""

import asyncio
import io
import re
import tarfile
import time
from datetime import timedelta
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.security import HTTPBearer
from pydantic import Field, StringConstraints, model_validator
from sqlalchemy import func, or_, select

from throng_api.agent_versions import scheduling_restriction
from throng_api.artifacts import check_storage_quota, create_artifact
from throng_api.ci_policy import WORKFLOW, authorizer, record_revision, workflow_allowed
from throng_api.ci_profiles import (
    ProfileOverride,
    effective_profile,
    profile_values,
    selected_computers,
)
from throng_api.execution import allocate_isolate, destroy_isolate
from throng_api.file_storage import SqliteFileStorage
from throng_api.github import GitHubRefreshInProgress, external_error, service, user_get, user_token
from throng_api.github_client import GitHubError
from throng_api.models import (
    Artifact,
    CIReservation,
    CIRoute,
    Command,
    Computer,
    ComputerOwnership,
    GitHubAccount,
    Isolate,
    Membership,
    new_id,
)
from throng_api.permissions import effective_permissions
from throng_api.schemas import Input, PaginationOffset
from throng_api.security import (
    access_token_scheme,
    authenticate,
    bearer,
    company_access,
    membership_permission,
    modern_personal,
    owned,
    owned_filter,
    owner_values,
    personal,
)
from throng_api.serialization import public
from throng_api.workload_images import DEFAULT_POWERCELL_GUEST, IMAGE_ALIASES

router = APIRouter(
    prefix="/v1/github", tags=["GitHub CI"], dependencies=[Depends(access_token_scheme)]
)
oidc_scheme = HTTPBearer(
    scheme_name="GitHubActionsOIDC",
    auto_error=False,
    description="Short-lived GitHub Actions OIDC token with the platform CI audience; not a platform access token.",
)
public_router = APIRouter(
    prefix="/v1/github/ci", tags=["GitHub CI routing"], dependencies=[Depends(oidc_scheme)]
)
ACTIVE = ("preparing", "ready", "selected", "running")
CAPACITY_FAILURES = {"concurrency_limit", "isolate_quota", "no_capacity"}
WAITING_FOR_CAPACITY = "waiting_for_capacity"
ASSIGNMENT_SECONDS = 300
ASSIGNMENT_CHECK_SECONDS = 30
OUTCOME_LOOKUP_SECONDS = 300
GiB = 1024**3
CI_GUEST = DEFAULT_POWERCELL_GUEST


def close(row, status, reason, now, *, observed_at=None):
    if row.status in ACTIVE:
        row.next_check = min(row.next_check, now)
        if row.github_job_id is not None:
            # A delayed controller tick can record a finish before it observed the transition.
            row.github_outcome_deadline = (observed_at or now) + timedelta(
                seconds=OUTCOME_LOOKUP_SECONDS
            )
    row.status, row.reason, row.finished_at = status, reason, now
    row.credentials = None
    if row.github_job_id is None and row.isolate_id is None:
        row.cleaned_at = now


def close_runner_exit(row, now, reason="runner_exited", *, observed_at=None):
    can_have_run = row.github_job_id is not None or row.status in {"selected", "running"}
    close(
        row,
        "completed" if can_have_run else "failed",
        "runner_exited" if can_have_run else reason,
        now,
        observed_at=observed_at,
    )


def assignment_deadline(row):
    if row.github_job_id is not None:
        if row.status == "preparing":
            return row.github_assignment_deadline
        if row.status == "selected":
            return row.expires_at


def assignment_check_open(row, now):
    deadline = assignment_deadline(row)
    return deadline is not None and now < deadline + timedelta(seconds=ASSIGNMENT_CHECK_SECONDS)


def timely_runner_exit(row, when):
    cutoff = row.deadline if row.status in {"preparing", "ready"} else row.expires_at
    return (
        row.github_job_id is not None
        and row.status in ACTIVE
        and (when < cutoff or assignment_check_open(row, when))
    )


def awaiting_vm():
    legacy_wait = (CIReservation.status == "preparing") & CIReservation.reason.in_(
        CAPACITY_FAILURES | {WAITING_FOR_CAPACITY}
    ).is_(True)
    return CIReservation.isolate_id.is_(None) & or_(
        CIReservation.github_job_id.is_not(None), legacy_wait
    )


def binding_in_use():
    """Block edits while a reservation can still use a runner or VM."""
    legacy = CIReservation.github_job_id.is_(None)
    reserved_isolate = (
        select(Isolate.id)
        .where(Isolate.id == CIReservation.isolate_id, Isolate.reserved.is_(True))
        .exists()
    )
    return or_(
        CIReservation.status.in_(ACTIVE) & or_(legacy, CIReservation.isolate_id.is_not(None)),
        CIReservation.cleaned_at.is_(None)
        & or_(
            legacy,
            CIReservation.runner_cleanup_pending.is_(True),
            reserved_isolate,
        ),
    )


class RouteCreate(Input):
    installation_id: int = Field(gt=0, lt=2**63)
    repository_id: int = Field(gt=0, lt=2**63)
    workflow_path: str = Field(default=".github/workflows/ci.yml", pattern=re.compile(WORKFLOW))
    workflow_paths: list[str] | None = Field(default=None, max_length=200)
    workflow_profiles: dict[str, ProfileOverride] = Field(default_factory=dict, max_length=200)
    ref: Annotated[str, StringConstraints(strip_whitespace=False)] = Field(
        default="refs/heads/main", pattern=r"^refs/heads/[^\x00-\x20\x7f~^:?*\[\\]{1,239}$"
    )
    job_key: str = Field(default="test", pattern=r"^[A-Za-z_][A-Za-z0-9_-]{0,99}$")
    company_id: UUID | None = None
    computer_ids: list[UUID] = Field(default_factory=list, max_length=100)
    cpu_millis: int = Field(default=2000, gt=0, le=1000000)
    memory_bytes: int = Field(default=4 * GiB, ge=16 * 1024**2, le=2**50)
    disk_bytes: int = Field(default=10 * GiB, ge=GiB, le=1024 * GiB)
    preparation_seconds: int = Field(default=90, ge=10, le=300)
    timeout_seconds: int = Field(default=3600, ge=60, le=21600)
    max_parallel: int = Field(default=1, ge=1, le=100)

    @model_validator(mode="after")
    def workflow_policy(self):
        if any(not re.fullmatch(WORKFLOW, path) for path in self.workflow_profiles):
            raise ValueError("Invalid profile workflow path")
        if "workflow_path" not in self.model_fields_set and self.workflow_paths is None:
            self.workflow_paths = []
        if self.workflow_paths is not None:
            if any(not re.fullmatch(WORKFLOW, path) for path in self.workflow_paths):
                raise ValueError("Invalid workflow path")
            self.workflow_paths = sorted(set(self.workflow_paths))
        if (
            ".." in self.ref
            or "@{" in self.ref
            or "//" in self.ref
            or self.ref.endswith(("/", "."))
            or any(part.startswith(".") or part.endswith(".lock") for part in self.ref.split("/"))
            or self.job_key == "powercell_route"
        ):
            raise ValueError("Invalid workflow path, branch or job ID")
        return self


class Reserve(Input):
    instance: str = Field(default="default", pattern=r"^[A-Za-z0-9_-]{1,100}$")


async def pool_permission(session, principal, company_id):
    if company_id:
        await company_access(session, principal, company_id, permission="resources.manage")
        await company_access(session, principal, company_id, permission="execution.run")


async def creator_authorized(session, route):
    actor = authorizer(route)
    if not route.enabled or not await session.get(GitHubAccount, actor):
        return False
    if not route.company_id:
        return route.user_id == actor
    member = await session.scalar(
        select(Membership).where(
            Membership.company_id == route.company_id, Membership.user_id == actor
        )
    )
    return bool(
        member
        and {"resources.manage", "execution.run"}
        <= effective_permissions(member.role, member.permissions)
    )


async def runner_restriction(session, isolate, settings):
    if not settings.agent_release_manifest:
        return ""
    return scheduling_restriction(settings, await session.get(Computer, isolate.computer_id))


async def runner_isolate(session, reservation, now, *, launching=False):
    """Admission uses current local runner/VM/session facts in one transaction."""
    statuses = ("dispatched", "running") if launching else ("running",)
    return await session.scalar(
        select(Isolate)
        .join(Command, Command.isolate_id == Isolate.id)
        .join(Computer, Computer.id == Isolate.computer_id)
        .where(
            Isolate.id == reservation.isolate_id,
            Isolate.status == "ready",
            Isolate.expires_at > now,
            Command.id == reservation.command_id,
            Command.status.in_(statuses),
            Computer.online.is_(True),
            Computer.session_id == Isolate.session_id,
            Computer.lease_expires_at > now,
        )
    )


async def runner_dispatch_allowed(session, reservation, now):
    """Delivery and acceptance use the same current reservation and binding."""
    if not reservation.credentials or reservation.status not in ACTIVE:
        return False
    if reservation.expires_at <= now or (
        reservation.status in {"preparing", "ready"} and reservation.deadline <= now
    ):
        return False
    return await reservation_authorized(session, reservation)


async def reservation_authorized(session, reservation):
    route = await session.get(CIRoute, reservation.route_id)
    return reservation.route_revision == route.revision and await creator_authorized(session, route)


def retain_runner_for_assignment(reservation, isolate, deadline):
    """Allow a bounded exact check for a runner the agent has already accepted."""
    reservation.github_assignment_deadline = deadline
    isolate.expires_at = deadline + timedelta(seconds=ASSIGNMENT_CHECK_SECONDS)


async def await_github_assignment(session, command, isolate, now):
    """Hand off a started JIT runner from preparation to the GitHub assignment window."""
    reservation = await session.scalar(
        select(CIReservation).where(
            CIReservation.command_id == command.id,
            CIReservation.github_job_id.is_not(None),
        )
    )
    if reservation is None:
        return
    if reservation.status != "preparing" or not await runner_dispatch_allowed(
        session, reservation, now
    ):
        raise HTTPException(409, "CI runner is no longer authorized to start")
    reservation.status = "selected"
    reservation.expires_at = now + timedelta(seconds=ASSIGNMENT_SECONDS)
    retain_runner_for_assignment(reservation, isolate, reservation.expires_at)
    reservation.request_check(now)


def repository_name(repository, repository_id):
    name = repository.get("full_name") if isinstance(repository, dict) else None
    if (
        not isinstance(name, str)
        or repository.get("id") != repository_id
        or not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", name)
    ):
        raise GitHubError()
    return name


async def verify_repository(
    request, user_id, installation_id, repository_id, *, require_admin=True, allow_refresh=True
):
    integration = service(request)
    try:
        token = await user_token(request, user_id, allow_refresh=allow_refresh)
        installation = await integration.client.api("GET", f"/app/installations/{installation_id}")
        if installation.get("app_id") != integration.app_id or installation.get("suspended_at"):
            raise HTTPException(404, "GitHub installation unavailable")
        repository = await user_get(
            request,
            user_id,
            f"/repositories/{repository_id}",
            token=token,
            allow_refresh=allow_refresh,
        )
        if repository.get("id") != repository_id or (
            require_admin and not repository.get("permissions", {}).get("admin")
        ):
            raise HTTPException(403, "GitHub repository administrator required")
        # A user token can see several installations: also prove access through THIS installation.
        async with integration.client.installation_token(
            installation_id, [repository_id], {"metadata": "read"}
        ) as app_token:
            scoped = await integration.client.api(
                "GET", f"/repositories/{repository_id}", token=app_token
            )
            name = repository_name(scoped, repository_id)
            integration.client.remember_repository_name(installation_id, repository_id, name)
        return {**repository, "full_name": name}
    except GitHubError as error:
        raise external_error(error) from error


async def validate_computers(session, data, owner):
    for computer_id in selected_computers(data):
        computer = await session.get(Computer, computer_id)
        ownership = await session.scalar(
            select(ComputerOwnership).where(
                ComputerOwnership.computer_id == computer_id,
                ComputerOwnership.company_id == owner["company_id"],
                ComputerOwnership.user_id == owner["user_id"],
            )
        )
        if not computer or not ownership:
            raise HTTPException(404, "Computer unavailable in the selected pool")
        if computer.runtime != CI_GUEST.runtime:
            guest = f"{CI_GUEST.os.capitalize()} {CI_GUEST.architecture.upper()}"
            raise HTTPException(422, f"CI requires a {guest} computer")


@router.post("/routes", status_code=201)
async def create_route(data: RouteCreate, request: Request):
    async with request.app.state.db.read() as session:
        principal = await authenticate(session, request, "manage")
        await authenticate(session, request, "execute")
        if modern_personal(principal) and data.company_id:
            raise HTTPException(403, "Personal API tokens cannot manage organization CI")
        user_id = personal(principal)
        await pool_permission(session, principal, data.company_id)
    # Refresh first so ordinary token rotation does not invalidate this snapshot.
    try:
        await user_token(request, user_id)
    except GitHubError as error:
        raise external_error(error) from error
    async with request.app.state.db.read() as session:
        account = await session.get(GitHubAccount, user_id)
        if account is None:
            raise HTTPException(409, "GitHub connection changed; retry creating the binding")
        grant = account.tokens
    repository = await verify_repository(request, user_id, data.installation_id, data.repository_id)
    service(request).invalidate_catalog_name(data.installation_id, repository)
    # A deterministic empty tar initializes a fresh isolate; never a registered runner snapshot.
    content = io.BytesIO()
    with tarfile.open(fileobj=content, mode="w"):
        pass
    content = content.getvalue()
    async with request.app.state.db.write() as session:
        principal = await authenticate(session, request, "manage")
        await authenticate(session, request, "execute")
        await pool_permission(session, principal, data.company_id)
        account = await session.get(GitHubAccount, user_id)
        if not account or account.tokens != grant:
            raise HTTPException(409, "GitHub connection changed; retry creating the binding")
        owner = await owner_values(session, principal, data.company_id)
        await validate_computers(session, data, owner)
        condition = (
            CIRoute.user_id == owner["user_id"]
            if owner["user_id"]
            else CIRoute.company_id == owner["company_id"]
        )
        count = await session.scalar(select(func.count()).select_from(CIRoute).where(condition))
        if count >= 100:
            raise HTTPException(409, "CI route quota exceeded")
        if data.workflow_paths is not None and await session.scalar(
            select(CIRoute.id).where(
                condition,
                CIRoute.repository_id == data.repository_id,
                CIRoute.enabled.is_(True),
            )
        ):
            raise HTTPException(
                409, "An active binding already exists for this repository and pool owner"
            )
        await check_storage_quota(session, owner, len(content), request.app.state.settings)
        artifact, _ = await create_artifact(session, owner, "ci-empty-state.tar", content)
        route = CIRoute(
            **data.model_dump(exclude={"company_id", "computer_ids", "workflow_profiles"}),
            workflow_profiles=profile_values(data),
            **owner,
            created_by=user_id,
            authorized_by=user_id,
            repository_binding=data.workflow_paths is not None,
            repository=repository["full_name"],
            repository_owner_id=repository["owner"]["id"],
            computer_ids=sorted(set(map(str, data.computer_ids))),
            state_artifact_id=artifact.id,
        )
        session.add(route)
        await session.flush()
        record_revision(
            session, route, user_id, "created", request.app.state.clock(), advance=False
        )
        return public(route)


async def readable_routes(session, principal, *, limit=None, offset=0):
    readable = select(Membership.company_id).where(
        Membership.user_id == (principal.user_id or principal.actor_id),
        membership_permission("execution.read"),
    )
    return list(
        await session.scalars(
            select(CIRoute)
            .where(
                owned_filter(CIRoute, principal),
                or_(CIRoute.company_id.is_(None), CIRoute.company_id.in_(readable)),
            )
            .order_by(CIRoute.created_at, CIRoute.id)
            .limit(limit)
            .offset(offset)
        )
    )


@router.get("/routes")
async def list_routes(
    request: Request, limit: int = Query(100, ge=1, le=200), offset: PaginationOffset = 0
):
    async with request.app.state.db.read() as session:
        rows = await readable_routes(
            session, await authenticate(session, request), limit=limit, offset=offset
        )
        return [public(route) for route in rows]


@router.delete("/routes/{route_id}", status_code=204)
async def disable_route(route_id: UUID, request: Request):
    async with request.app.state.db.write() as session:
        principal = await authenticate(session, request, "manage")
        route = await owned(session, CIRoute, route_id, principal)
        if modern_personal(principal) and route.company_id:
            raise HTTPException(403, "Personal API tokens cannot manage organization CI")
        await pool_permission(session, principal, route.company_id)
        if route.enabled:
            route.enabled = False
            record_revision(
                session,
                route,
                principal.user_id or principal.actor_id,
                "disabled",
                request.app.state.clock(),
            )


def run_repository_name(binding, verified_names, discovered_names=None):
    key = binding.installation_id, binding.repository_id
    verified = verified_names.get(key, (-1, binding.repository))
    discovered = discovered_names.get(key) if discovered_names else None
    return discovered[1] if discovered and discovered[0] > verified[0] else verified[1]


def run_links(repository, row):
    base = f"https://github.com/{repository}/actions/runs/{row.run_id}"
    links = {"url": f"{base}/attempts/{row.run_attempt}"}
    if row.github_job_id is not None:
        links.update(
            github_job_id=str(row.github_job_id), job_url=f"{base}/job/{row.github_job_id}"
        )
    return links


@router.get("/routes/{route_id}/runs")
async def route_runs(
    route_id: UUID,
    request: Request,
    limit: int = Query(50, ge=1, le=100),
    offset: PaginationOffset = 0,
    order: Literal["created_at", "received_at"] = "received_at",
):
    async with request.app.state.db.read() as session:
        principal = await authenticate(session, request)
        route = await owned(session, CIRoute, route_id, principal)
        if route.company_id:
            await company_access(session, principal, route.company_id, permission="execution.read")
        sort_time = (
            CIReservation.created_at if order == "received_at" else CIReservation.run_created_at
        )
        rows = (
            await session.scalars(
                select(CIReservation)
                .where(
                    CIReservation.route_id == route.id,
                    # A transferred binding can admit runs for a new owner after
                    # our check. Each reservation retains its admission revision.
                    CIReservation.route_revision <= route.revision,
                )
                .order_by(
                    sort_time.desc(),
                    CIReservation.run_id.desc(),
                    CIReservation.run_attempt.desc(),
                    CIReservation.id.desc(),
                )
                .limit(limit)
                .offset(offset)
            )
        ).all()
    integration = request.app.state.github
    repository = run_repository_name(
        route, integration.client.repository_names if integration else {}
    )
    return [
        {
            "id": row.id,
            "run_id": row.run_id,
            "run_attempt": row.run_attempt,
            "instance": row.instance,
            "status": row.status,
            "reason": row.reason,
            "isolate_id": row.isolate_id,
            "created_at": row.run_created_at,
            "sort_key": (
                f"{row.run_created_at.isoformat(timespec='microseconds')}/"
                f"{row.run_id:019d}/{row.run_attempt:010d}/{row.id}"
            ),
            "finished_at": row.finished_at,
            **run_links(repository, row),
        }
        for row in rows
    ]


async def routing_identity(request, route_id):
    integration = service(request)
    claims = await integration.oidc.verify(bearer(request), request.app.state.clock())
    async with request.app.state.db.read() as session:
        route = await session.get(CIRoute, str(route_id))
        if route is None:
            raise HTTPException(404, "CI route unavailable")
        validate_routing_identity(route, claims)
        return claims


def validate_routing_identity(route, claims):
    """The signed workflow must match the policy used by the current admission transaction."""
    if (
        int(claims["repository_id"]) != route.repository_id
        or int(claims["repository_owner_id"]) != route.repository_owner_id
        or claims["repository"] != route.repository
        or claims["ref"] != route.ref
        or not workflow_allowed(
            route,
            claims["workflow_ref"]
            .removeprefix(route.repository + "/")
            .removesuffix("@" + route.ref),
        )
        or not claims["workflow_ref"].startswith(route.repository + "/")
        or not claims["workflow_ref"].endswith("@" + route.ref)
        or claims["event_name"] not in {"push", "workflow_dispatch"}
        or claims.get("job_workflow_ref") not in {None, claims["workflow_ref"]}
    ):
        raise HTTPException(403, "Workflow is not authorized for this CI route")


def decision(row):
    if row.status in {"ready", "selected", "running"}:
        return {
            "id": row.id,
            "status": "ready",
            "runs_on": [row.label],
        }
    if row.status == "preparing":
        return {"id": row.id, "status": "preparing"}
    return {"id": row.id, "status": "failed", "reason": row.reason or row.status}


def watch_decision(row, now):
    """Distinguish confirmed execution from an admitted or provisionally exited runner."""
    if row is None:
        return {"status": "failed", "reason": "reservation_unavailable"}
    if row.started_at is not None:
        return {"status": "started"}
    if row.status not in ACTIVE and not (
        row.status == "completed" and row.reason == "runner_exited"
    ):
        if (
            row.status in {"completed", "cancelled"}
            and (row.reason or "").startswith("github_")
            and row.reason != "github_outcome_unavailable"
        ):
            return {"status": "started"}
        return {"status": "failed", "reason": row.reason or row.status}
    if row.expires_at <= now:
        return {"status": "failed", "reason": "runner_timeout"}
    if row.status in {"preparing", "ready"} and row.deadline <= now:
        return {"status": "failed", "reason": "preparation_timeout"}
    return {"status": "started" if row.status == "running" else "waiting"}


def reservation_query(route_id, claims, instance):
    return select(CIReservation).where(
        CIReservation.route_id == route_id,
        CIReservation.run_id == int(claims["run_id"]),
        CIReservation.run_attempt == int(claims["run_attempt"]),
        CIReservation.instance == instance,
    )


async def reservation_limit_reached(session, route_id, run_id, *, webhook_attempt=None):
    legacy = CIReservation.github_job_id.is_(None)
    scope = (
        legacy
        if webhook_attempt is None
        else ~legacy & (CIReservation.run_attempt == webhook_attempt)
    )
    return (
        await session.scalar(
            select(func.count())
            .select_from(CIReservation)
            .where(CIReservation.route_id == route_id, CIReservation.run_id == run_id, scope)
        )
        >= 1000
    )


@public_router.post("/routes/{route_id}/watch")
async def watch_selection(route_id: UUID, data: Reserve, request: Request):
    claims = await routing_identity(request, route_id)
    async with request.app.state.db.read() as session:
        # A concurrent start can renew the lease after this snapshot is read.
        now = request.app.state.clock()
        route = await session.get(CIRoute, str(route_id))
        if route is None:
            raise HTTPException(404, "CI route unavailable")
        row = await session.scalar(reservation_query(route.id, claims, data.instance))
        if not await creator_authorized(session, route):
            return {"status": "failed", "reason": "authorization_revoked"}
        return watch_decision(row, now)


@public_router.post("/routes/{route_id}/reserve")
async def reserve(
    route_id: UUID,
    data: Reserve,
    request: Request,
    wait_seconds: float = Query(default=0, ge=0, le=20),
):
    until = time.monotonic() + wait_seconds
    result = await reserve_once(route_id, data, request, wait_until=until if wait_seconds else 0)
    while result["status"] == "preparing" and time.monotonic() < until:
        if await request.is_disconnected():
            break
        await asyncio.sleep(
            min(request.app.state.settings.long_poll_interval, max(0, until - time.monotonic()))
        )
        async with request.app.state.db.read() as session:
            row = await session.get(CIReservation, result["id"])
            if row is None:
                raise HTTPException(404, "CI reservation unavailable")
            result = decision(row)
    if result["status"] != "ready":
        return result
    async with request.app.state.db.write() as session:
        now = request.app.state.clock()
        row = await session.get(CIReservation, result["id"])
        if row is None:
            raise HTTPException(404, "CI reservation unavailable")
        route = await session.get(CIRoute, row.route_id)
        if row.expires_at <= now or not await creator_authorized(session, route):
            raise HTTPException(409, "CI selection has expired or authorization was revoked")
        selecting = row.status == "ready"
        if row.status not in {"ready", "selected", "running"} or (
            selecting and row.deadline <= now
        ):
            raise HTTPException(409, "CI runner is no longer ready")
        isolate = await runner_isolate(session, row, now)
        level = isolate and await runner_restriction(session, isolate, request.app.state.settings)
        if selecting and level == "unavailable":
            return {"id": row.id, "status": "preparing"}
        # Only an emergency can interrupt a runner the workflow has already selected.
        if isolate is None or level == "emergency" or (selecting and level):
            raise HTTPException(409, "CI runner is no longer available")
        if selecting:
            row.status = "selected"
            row.expires_at = min(row.expires_at, now + timedelta(seconds=300))
            isolate.expires_at = row.expires_at
        return decision(row)


async def reserve_once(route_id, data, request, *, wait_until=0):
    started_at = request.app.state.clock()
    claims = await routing_identity(request, route_id)
    async with request.app.state.db.read() as session:
        route = await session.get(CIRoute, str(route_id))
        if route is None:
            raise HTTPException(404, "CI route unavailable")
        previous = await session.scalar(reservation_query(route.id, claims, data.instance))
        if previous:
            return decision(previous)
        check_github = await creator_authorized(session, route)
        installation_id, repository_id, creator_id = (
            route.installation_id,
            route.repository_id,
            authorizer(route),
        )
    # Local rights can change before locking; a skipped provider check grants no approval.
    github_available = check_github
    retrying_refresh = False
    while github_available:
        try:
            remaining = wait_until - time.monotonic() if retrying_refresh else None
            if remaining is not None and remaining <= 0:
                raise TimeoutError
            async with asyncio.timeout(remaining):
                # Leave rotating a one-time refresh token to the request that owns the refresh.
                await verify_repository(
                    request,
                    creator_id,
                    installation_id,
                    repository_id,
                    allow_refresh=not retrying_refresh,
                )
            break
        except (GitHubRefreshInProgress, TimeoutError) as error:
            async with request.app.state.db.read() as session:
                previous = await session.scalar(reservation_query(route.id, claims, data.instance))
                if previous:
                    return decision(previous)
            remaining = wait_until - time.monotonic()
            if isinstance(error, TimeoutError) or remaining <= 0 or await request.is_disconnected():
                raise GitHubRefreshInProgress(status_code=503) from error
            retrying_refresh = True
            await asyncio.sleep(min(error.retry_after, remaining))
        except (GitHubError, HTTPException):
            github_available = False
    async with request.app.state.db.write() as session:
        now = request.app.state.clock()
        route = await session.get(CIRoute, str(route_id))
        if route is None:
            raise HTTPException(404, "CI route unavailable")
        validate_routing_identity(route, claims)
        previous = await session.scalar(reservation_query(route.id, claims, data.instance))
        if previous:
            return decision(previous)
        run_id = int(claims["run_id"])
        if await reservation_limit_reached(session, route.id, run_id):
            raise HTTPException(409, "Workflow reservation quota exceeded")
        workflow_path = (
            claims["workflow_ref"]
            .removeprefix(route.repository + "/")
            .removesuffix("@" + route.ref)
        )
        profile = effective_profile(route, workflow_path)
        row = CIReservation(
            id=new_id(),
            route_id=route.id,
            route_revision=route.revision,
            workflow_path=workflow_path,
            run_id=run_id,
            run_attempt=int(claims["run_attempt"]),
            instance=data.instance,
            label="powercell-" + new_id(),
            deadline=started_at + timedelta(seconds=profile["preparation_seconds"]),
            expires_at=now
            + timedelta(seconds=profile["timeout_seconds"] + profile["preparation_seconds"] + 300),
            next_check=now,
            created_at=now,
        )
        session.add(row)
        reason = await provision_runner(
            session,
            route,
            row,
            profile,
            now,
            request.app.state.settings,
            github_available,
            wait_for_siblings=bool(wait_until),
        )
        if reason is not None and (
            not wait_until
            or reason not in CAPACITY_FAILURES
            or not await session.scalar(active_attempt_siblings(row).limit(1))
        ):
            refuse_runner(row, reason, now)
        elif row.isolate_id is None:
            row.reason = WAITING_FOR_CAPACITY
        await session.flush()
        return decision(row)


def attempt_siblings(row):
    return (
        CIReservation.route_id == row.route_id,
        CIReservation.run_id == row.run_id,
        CIReservation.run_attempt == row.run_attempt,
        CIReservation.isolate_id.is_not(None),
        # A legacy reservation waits only for a new webhook predecessor.
        CIReservation.github_job_id.is_not(None) if row.github_job_id is None else True,
    )


def active_attempt_siblings(row):
    return select(CIReservation.id).where(
        *attempt_siblings(row),
        CIReservation.status.in_(ACTIVE),
        or_(CIReservation.github_job_id.is_not(None), CIReservation.runner_id.is_not(None)),
    )


async def attempt_is_releasing_capacity(session, row):
    return (
        await session.scalar(
            select(Isolate.id)
            .join(CIReservation, CIReservation.isolate_id == Isolate.id)
            .where(
                *attempt_siblings(row),
                CIReservation.status.not_in(ACTIVE),
                Isolate.reserved.is_(True),
            )
            .limit(1)
        )
        is not None
    )


async def provision_runner(
    session, route, row, profile, now, settings, github_available=True, *, wait_for_siblings=False
):
    authorized = await creator_authorized(session, route)
    # Only the binary payload of the required state artifact can be missing.
    state_artifact = await session.get(Artifact, route.state_artifact_id)
    state_file = await SqliteFileStorage(session).read_metadata(state_artifact.file_id)
    state_available = state_file is not None and state_file.has_content
    active = await session.scalar(
        select(func.count())
        .select_from(CIReservation)
        .where(
            CIReservation.route_id == route.id,
            CIReservation.id != row.id,
            CIReservation.status.in_(ACTIVE),
            ~awaiting_vm(),
        )
    )
    owner_condition = (
        Isolate.user_id == route.user_id
        if route.user_id
        else Isolate.company_id == route.company_id
    )
    isolates = await session.scalar(
        select(func.count())
        .select_from(Isolate)
        .where(owner_condition, Isolate.status.in_(["provisioning", "ready", "destroying"]))
    )
    if not authorized:
        reason = "route_disabled"
    elif not github_available:
        reason = "github_unavailable"
    elif row.deadline <= now:
        reason = "preparation_timeout"
    elif active >= route.max_parallel:
        reason = "concurrency_limit"
    elif isolates >= settings.max_owner_isolates:
        reason = "isolate_quota"
    elif not state_available:
        reason = "state_unavailable"
    else:
        isolate = Isolate(
            user_id=route.user_id,
            company_id=route.company_id,
            state_artifact_id=route.state_artifact_id,
            image=IMAGE_ALIASES["actions"],
            os=CI_GUEST.os,
            architecture=CI_GUEST.architecture,
            runtime=CI_GUEST.runtime,
            cpu_millis=profile["cpu_millis"],
            memory_bytes=profile["memory_bytes"],
            disk_bytes=profile["disk_bytes"],
            created_at=now,
            expires_at=row.deadline,
            provisioning_deadline=row.deadline,
            isolation_mode="vm",
            retry_allowed=False,
        )
        session.add(isolate)
        await session.flush()
        allocated = await allocate_isolate(
            session, isolate, now, settings, computer_ids=profile["computer_ids"]
        )
        if allocated:
            row.isolate_id = isolate.id
            return
        await session.delete(isolate)
        if allocated is None:
            return  # Keep preparing until the next controller check or the existing deadline.
        reason = "no_capacity"
    if (
        wait_for_siblings
        and reason in {"no_capacity", "isolate_quota"}
        and await attempt_is_releasing_capacity(session, row)
    ):
        return  # The agent may still be releasing this attempt's predecessor VM.
    return reason


def refuse_runner(row, reason, now):
    close(row, "failed", reason, now)
    row.cleaned_at = now


@public_router.post("/routes/{route_id}/cancel")
async def cancel_selection(route_id: UUID, data: Reserve, request: Request):
    claims = await routing_identity(request, route_id)
    async with request.app.state.db.write() as session:
        now = request.app.state.clock()
        route = await session.get(CIRoute, str(route_id))
        if route is None:
            raise HTTPException(404, "CI route unavailable")
        validate_routing_identity(route, claims)
        row = await session.scalar(reservation_query(route.id, claims, data.instance))
        if row and row.status == "running":
            raise HTTPException(409, "CI job has already started")
        if row is None:
            # A tombstone wins against a slow reserve request still checking GitHub.
            if await reservation_limit_reached(session, route.id, int(claims["run_id"])):
                raise HTTPException(409, "Workflow reservation quota exceeded")
            row = CIReservation(
                route_id=route.id,
                route_revision=route.revision,
                workflow_path=claims["workflow_ref"]
                .removeprefix(route.repository + "/")
                .removesuffix("@" + route.ref),
                run_id=int(claims["run_id"]),
                run_attempt=int(claims["run_attempt"]),
                instance=data.instance,
                label="powercell-" + new_id(),
                status="cancelled",
                reason="bootstrap_cancelled",
                deadline=now,
                expires_at=now,
                next_check=now,
                finished_at=now,
                cleaned_at=now,
            )
            session.add(row)
        elif row.status in ACTIVE:
            close(row, "cancelled", "bootstrap_cancelled", now)
            if row.isolate_id:
                await destroy_isolate(
                    session,
                    await session.get(Isolate, row.isolate_id),
                    now,
                    request.app.state.settings,
                    "ci_bootstrap_cancelled",
                )
        await session.flush()
        return decision(row)


@router.get("/routes/{route_id}/workflow")
async def workflow_example(
    route_id: UUID,
    request: Request,
    workflow_path: str | None = Query(None, max_length=250),
    job_key: str | None = Query(None, pattern=r"^[A-Za-z_][A-Za-z0-9_-]*$"),
):
    from throng_api.ci_workflow import render

    async with request.app.state.db.read() as session:
        principal = await authenticate(session, request)
        route = await owned(session, CIRoute, route_id, principal)
        if route.company_id:
            await company_access(session, principal, route.company_id, permission="execution.read")
        path = workflow_path or (
            route.workflow_paths[0] if route.workflow_paths else route.workflow_path
        )
        if not workflow_allowed(route, path):
            raise HTTPException(422, "Workflow is outside this binding's policy")
        service(request)
        return {
            "path": path,
            "yaml": render(route, workflow_path=path, job_key=job_key),
        }
