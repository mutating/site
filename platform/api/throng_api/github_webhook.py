"""Signed, deduplicated GitHub lifecycle notifications; never trust redirects as events."""

import hashlib
import hmac
import re
from datetime import timedelta
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request
from sqlalchemy import and_, delete, or_, select, update

from throng_api.ci import ACTIVE, ASSIGNMENT_SECONDS, reservation_limit_reached
from throng_api.ci_controller import (
    LOCAL_JOB_FAILURES,
    PENDING_JOB_OUTCOMES,
    REFINABLE_JOB_OUTCOMES,
    close_github,
    job_creation_time,
    mark_running,
    matches_job,
    observe_job_completion,
    observe_job_start,
    observe_run_completion,
    pending_job_evidence_filter,
    unconfirmed_job_timing_filter,
)
from throng_api.ci_policy import record_revision, workflow_allowed
from throng_api.ci_profiles import effective_profile
from throng_api.ci_workflow import WEBHOOK_LABEL, workflow_digest
from throng_api.github import disconnect_user, service
from throng_api.jsonutil import strict_json
from throng_api.models import CIReservation, CIRoute, GitHubAccount, GitHubDelivery
from throng_api.powercell import bounded_body

router = APIRouter(prefix="/v1/github", tags=["GitHub webhooks"])


def attempt_identity(installation, repository, run, attempt):
    return f"{installation}/{repository}/{run}/{attempt}"


async def record_job(session, repository, installation, job, action, now):
    """Persist the receipt before acknowledging it; the controller performs provider I/O."""
    labels = job.get("labels")
    if not isinstance(labels, list) or len(labels) != 1 or not isinstance(labels[0], str):
        return
    label = labels[0]
    match = WEBHOOK_LABEL.fullmatch(label)
    job_id, run_id, attempt = job.get("id"), job.get("run_id"), job.get("run_attempt")
    if (
        match is None
        or type(job_id) is not int
        or not 0 < job_id < 2**63
        or type(run_id) is not int
        or not 0 < run_id < 2**63
        or type(attempt) is not int
        or not 0 < attempt < 2**31
        or run_id != int(match["run"])
        or attempt != int(match["attempt"])
    ):
        return
    route = await session.get(CIRoute, str(UUID(hex=match["route"])))
    if route is None or route.repository_id != repository or route.installation_id != installation:
        return
    instance = f"job:{job_id}"
    existing = await session.scalar(
        select(CIReservation).where(
            CIReservation.route_id == route.id,
            CIReservation.run_id == run_id,
            CIReservation.run_attempt == attempt,
            or_(CIReservation.instance == instance, CIReservation.label == label),
        )
    )
    if existing is not None:
        if existing.github_created_at is None and matches_job(existing, job):
            existing.github_created_at = job_creation_time(job, now)
        return
    if (
        not route.enabled
        or job.get("head_branch") not in (None, route.ref.removeprefix("refs/heads/"))
        or await reservation_limit_reached(session, route.id, run_id, webhook_attempt=attempt)
    ):
        return
    # Retain the label's known path. Admission still verifies it against GitHub.
    candidates = (route.workflow_path, *(route.workflow_paths or ()), *route.workflow_profiles)
    workflow_path = next(
        (
            path
            for path in candidates
            if workflow_digest(path) == match["workflow"] and workflow_allowed(route, path)
        ),
        None,
    )
    if workflow_path is None and route.workflow_paths != []:
        return  # The label cannot match a workflow covered by this binding.
    profile = effective_profile(route, workflow_path, ("preparation_seconds",))
    deadline = now + timedelta(seconds=profile["preparation_seconds"])
    reservation = CIReservation(
        route_id=route.id,
        route_revision=route.revision,
        workflow_path=workflow_path,
        run_id=run_id,
        run_attempt=attempt,
        github_job_id=job_id,
        github_created_at=job_creation_time(job, now),
        instance=instance,
        label=label,
        status="preparing",
        deadline=deadline,
        expires_at=deadline + timedelta(seconds=ASSIGNMENT_SECONDS),
        next_check=now,
        created_at=now,
    )
    if action == "completed":
        # Record the terminal event even if queued has not arrived yet. No JIT was issued.
        await observe_job_completion(session, reservation, job, now)
        if reservation.reason not in PENDING_JOB_OUTCOMES:
            reservation.cleaned_at = now
    elif await session.scalar(
        select(GitHubDelivery.id)
        .where(
            GitHubDelivery.completed_attempt
            == attempt_identity(installation, repository, run_id, attempt)
        )
        .limit(1)
    ):
        observe_run_completion(reservation, None, now)
    session.add(reservation)


@router.post("/webhook", status_code=202)
async def webhook(request: Request):
    integration = service(request)
    body = await bounded_body(request, 2 * 1024 * 1024)
    expected = (
        "sha256=" + hmac.new(integration.webhook_secret.encode(), body, hashlib.sha256).hexdigest()
    )
    if not hmac.compare_digest(
        expected.encode(), request.headers.get("x-hub-signature-256", "").encode()
    ):
        raise HTTPException(401, "Invalid GitHub webhook signature")
    delivery = request.headers.get("x-github-delivery", "")
    if not re.fullmatch(r"[A-Za-z0-9-]{1,100}", delivery):
        raise HTTPException(400, "Invalid GitHub webhook delivery ID")
    try:
        payload = strict_json(body)
        if not isinstance(payload, dict) or (
            "action" in payload and not isinstance(payload["action"], str)
        ):
            raise ValueError()
        for name in ("installation", "repository", "workflow_job", "workflow_run", "sender"):
            if name in payload and not isinstance(payload[name], dict):
                raise ValueError()
        repositories = {}
        for change in ("added", "removed"):
            changed = payload.get(f"repositories_{change}", [])
            if not isinstance(changed, list) or any(not isinstance(row, dict) for row in changed):
                raise ValueError()
            repositories[change] = {row["id"] for row in changed if type(row.get("id")) is int}
    except ValueError as error:
        raise HTTPException(400, "Invalid GitHub webhook payload") from error
    checksum = hashlib.sha256(body).hexdigest()
    async with request.app.state.db.write() as session:
        now = request.app.state.clock()
        previous = await session.get(GitHubDelivery, delivery)
        if previous:
            if previous.payload_hash != checksum:
                raise HTTPException(409, "GitHub delivery payload changed")
            return {"accepted": True}
        receipt = GitHubDelivery(id=delivery, payload_hash=checksum, created_at=now)
        session.add(receipt)
        await session.execute(
            delete(GitHubDelivery).where(GitHubDelivery.created_at < now - timedelta(days=7))
        )
        event, action = request.headers.get("x-github-event"), payload.get("action")
        installation = payload.get("installation", {}).get("id")
        if event == "github_app_authorization" and action == "revoked":
            sender = payload.get("sender", {}).get("id")
            if type(sender) is int and sender > 0:
                account = await session.scalar(
                    select(GitHubAccount).where(GitHubAccount.github_user_id == sender)
                )
                if account:
                    await disconnect_user(session, account.user_id)
        elif event in {"installation", "installation_repositories"}:
            routes = (
                await session.scalars(
                    select(CIRoute).where(CIRoute.installation_id == installation)
                )
            ).all()
            for route in routes:
                if route.enabled and (
                    action in {"deleted", "suspend"}
                    or route.repository_id in repositories["removed"]
                ):
                    route.enabled = False
                    record_revision(session, route, None, "disabled", now)
            if event == "installation_repositories" and action == "added":
                restored = [
                    route.id for route in routes if route.repository_id in repositories["added"]
                ]
                if restored:
                    active = CIReservation.status.in_(ACTIVE)
                    cleanup = or_(
                        CIReservation.runner_cleanup_pending.is_(True),
                        pending_job_evidence_filter(now),
                        and_(
                            CIReservation.github_job_id.is_(None),
                            CIReservation.isolate_id.is_not(None),
                            CIReservation.cleaned_at.is_(None),
                        ),
                    )
                    await session.execute(
                        update(CIReservation)
                        .where(
                            CIReservation.route_id.in_(restored),
                            or_(
                                active & CIReservation.lease_nonce.is_not(None),
                                ~active & cleanup,
                            ),
                            CIReservation.check_requested.is_(False),
                        )
                        .values(CIReservation.check_request_values(now))
                    )
        elif event in {"workflow_run", "workflow_job"}:
            repository = payload.get("repository", {}).get("id")
            item = payload.get(event, {})
            run_id = item.get("run_id") if event == "workflow_job" else item.get("id")
            attempt = item.get("run_attempt")
            if event == "workflow_job":
                if action == "completed" or (action == "queued" and item.get("status") == "queued"):
                    await record_job(session, repository, installation, item, action, now)
            elif action == "completed" and all(
                type(value) is int and 0 < value < limit
                for value, limit in (
                    (installation, 2**63),
                    (repository, 2**63),
                    (run_id, 2**63),
                    (attempt, 2**31),
                )
            ):
                # Retain completion even if a queued delivery has not created a reservation yet.
                receipt.completed_attempt = attempt_identity(
                    installation, repository, run_id, attempt
                )
            if (
                action in {"in_progress", "completed"}
                and type(run_id) is int
                and type(attempt) is int
            ):
                rows = (
                    await session.scalars(
                        select(CIReservation)
                        .join(CIRoute, CIRoute.id == CIReservation.route_id)
                        .where(
                            CIRoute.repository_id == repository,
                            CIRoute.installation_id == installation,
                            CIReservation.run_id == run_id,
                            CIReservation.run_attempt == attempt,
                            or_(
                                CIReservation.status.in_(ACTIVE),
                                and_(
                                    CIReservation.status == "completed",
                                    CIReservation.reason == "runner_exited",
                                ),
                                and_(
                                    event == "workflow_job" and action == "completed",
                                    CIReservation.status.in_({"completed", "cancelled"}),
                                    CIReservation.github_job_id.is_(None),
                                    CIReservation.reason.startswith("github_", autoescape=True),
                                ),
                                and_(
                                    event == "workflow_job",
                                    CIReservation.github_job_id.is_not(None),
                                    or_(
                                        CIReservation.reason.in_(REFINABLE_JOB_OUTCOMES),
                                        unconfirmed_job_timing_filter(),
                                        and_(
                                            CIReservation.reason.in_(LOCAL_JOB_FAILURES),
                                            CIReservation.runner_id.is_not(None),
                                        ),
                                    ),
                                ),
                            ),
                        )
                    )
                ).all()
                for row in rows:
                    if event == "workflow_run":
                        if action == "completed":
                            observe_run_completion(row, item.get("conclusion") or "completed", now)
                        continue
                    if row.github_job_id is not None:
                        if matches_job(row, item):
                            if row.github_created_at is None:
                                row.github_created_at = job_creation_time(item, now)
                            if action == "completed":
                                await observe_job_completion(session, row, item, now)
                            else:
                                await observe_job_start(
                                    session, row, item, now, request.app.state.settings
                                )
                        continue
                    if (
                        item.get("runner_id") != row.runner_id
                        or item.get("runner_name") != row.label
                        or row.runner_id is None
                    ):
                        continue
                    if action == "completed":
                        row.started_at = row.started_at or row.finished_at or now
                        close_github(row, item.get("conclusion") or "completed", now)
                    elif row.status in {"ready", "selected"}:
                        await mark_running(session, row, now, request.app.state.settings)
    return {"accepted": True}
