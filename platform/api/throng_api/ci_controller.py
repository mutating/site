"""Durable CI runner lifecycle. All provider HTTP calls happen outside DB transactions."""

import asyncio
import logging
import re
import secrets
import time
from contextlib import AsyncExitStack, asynccontextmanager
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from urllib.parse import quote

from fastapi import HTTPException
from sqlalchemy import case, func, or_, select
from sqlalchemy.orm import defer

from throng_api.ci import (
    ACTIVE,
    ASSIGNMENT_CHECK_SECONDS,
    ASSIGNMENT_SECONDS,
    CAPACITY_FAILURES,
    OUTCOME_LOOKUP_SECONDS,
    active_attempt_siblings,
    assignment_check_open,
    assignment_deadline,
    awaiting_vm,
    close,
    close_runner_exit,
    provision_runner,
    refuse_runner,
    repository_name,
    reservation_authorized,
    runner_dispatch_allowed,
    runner_isolate,
    runner_restriction,
    timely_runner_exit,
    verify_repository,
)
from throng_api.ci_policy import WORKFLOW, authorizer, workflow_run_allowed
from throng_api.ci_profiles import effective_profile
from throng_api.ci_workflow import WEBHOOK_LABEL, workflow_digest
from throng_api.execution import TERMINAL, destroy_isolate, note_command_started
from throng_api.github import GitHubRefreshInProgress
from throng_api.github_client import GitHubError
from throng_api.models import AgentTask, CIReservation, CIRoute, CIRouteRevision, Command, Isolate

logger = logging.getLogger(__name__)
RUNNER_COMMAND = 'exec ./run.sh --jitconfig "$POWERCELL_GITHUB_JIT_CONFIG"'
ACTION_READ = {"actions": "read", "metadata": "read"}
RUNNER_WRITE = {"administration": "write", "metadata": "read"}
PENDING_JOB_OUTCOMES = ("runner_exited", "github_outcome_pending")
UNAVAILABLE_JOB_OUTCOME = "github_outcome_unavailable"
LOCAL_JOB_FAILURES = ("preparation_timeout", "runner_timeout", "isolate_unavailable")
START_OPTIONAL_CONCLUSIONS = ("cancelled", "skipped", "failure")
START_OPTIONAL_OUTCOMES = tuple(f"github_{value}" for value in START_OPTIONAL_CONCLUSIONS)
UNCONFIRMED_JOB_OUTCOMES = (*PENDING_JOB_OUTCOMES, UNAVAILABLE_JOB_OUTCOME)
REFINABLE_JOB_OUTCOMES = (*UNCONFIRMED_JOB_OUTCOMES, *START_OPTIONAL_OUTCOMES)
RECONCILE_LEASE_SECONDS = 60
TOKEN_REVOCATION_SECONDS = 2
REPOSITORY_CLEANUP_RETRY_SECONDS = 300
RECONCILE_PHASES = ("admission", "runner", "legacy_admission", "legacy_runner", "cleanup", None)
RECONCILE_ERRORS = (GitHubError, HTTPException, TimeoutError, KeyError, TypeError)


def close_github(row, conclusion, now, *, observed_at=None):
    row.github_pending_conclusion = None
    close(
        row,
        "cancelled" if conclusion == "cancelled" else "completed",
        "github_" + str(conclusion)[:50],
        now,
        observed_at=observed_at,
    )


def github_outcome(row):
    """Identify older OIDC outcomes that may still need the selected job's result."""
    return row.status in {"completed", "cancelled"} and (
        row.reason == "runner_exited" or (row.reason or "").startswith("github_")
    )


def mark_outcome_pending(row, now, *, observed_at=None):
    if row.status in ACTIVE or (row.reason == "runner_exited" and row.started_at is None):
        close(
            row,
            "completed",
            "github_outcome_pending",
            row.finished_at or now,
            observed_at=observed_at or now,
        )


def observe_run_completion(row, conclusion, now):
    """Stop an active run's reservation, leaving job outcomes to the exact job."""
    if row.github_job_id is None:
        close_github(row, conclusion, now)
    elif row.status == "running" and now >= row.expires_at:
        close(row, "timed_out", "runner_timeout", row.expires_at, observed_at=now)
    else:
        mark_outcome_pending(row, now)


def matches_attempt(row, job):
    return (
        job.get("run_id") == row.run_id
        and job.get("run_attempt", row.run_attempt) == row.run_attempt
    )


def matches_job(row, job):
    return (
        job.get("id") == row.github_job_id
        and matches_attempt(row, job)
        and job.get("labels") == [row.label]
    )


def runner_name(row):
    # The job label carries the routing identity, while runner names fit GitHub's shorter limit.
    return row.label if row.github_job_id is None else f"powercell-{row.id}"


def needs_runner_cleanup(row):
    return row.github_job_id is None or row.runner_cleanup_pending


def runner_assignment(row, job):
    runner_id, name = job.get("runner_id"), job.get("runner_name")
    other_id = runner_id and runner_id != row.runner_id
    other_name = name and name != runner_name(row)
    if other_id and other_name:
        return "other"
    if other_id or other_name:
        return "conflicting"
    return "ours" if runner_id and name else "unknown"


def github_time(value):
    if isinstance(value, str):
        try:
            timestamp = datetime.fromisoformat(value)
            if timestamp.tzinfo is not None:
                return timestamp.astimezone(UTC)
        except (ValueError, OverflowError):
            pass


def job_creation_time(job, now):
    timestamp = github_time(job.get("created_at"))
    return min(timestamp, now) if timestamp is not None else None


async def observed_start_time(session, row, job, now):
    known_start = row.started_at
    assignment_deadline = row.github_assignment_deadline or row.deadline
    timestamp = github_time(job.get("started_at"))
    if timestamp is not None and timestamp >= assignment_deadline:
        return known_start
    if known_start is not None and (
        timestamp is None or (row.github_started_at is not None and timestamp >= known_start)
    ):
        return known_start
    if row.command_id is None:
        return known_start
    delivered_at = await session.scalar(
        select(func.min(AgentTask.delivered_at)).where(
            AgentTask.command_id == row.command_id, AgentTask.kind == "run"
        )
    )
    if delivered_at is None:
        return known_start
    seen_at = row.finished_at or now
    if timestamp is not None and timestamp >= delivered_at.replace(microsecond=0):
        row.github_started_at = min(timestamp, now)
        return min(known_start or row.github_started_at, row.github_started_at)
    if known_start is None and delivered_at <= seen_at < assignment_deadline:
        return seen_at
    return known_start


async def execution_deadline(session, row, started_at):
    route = await session.get(CIRoute, row.route_id)
    if row.github_job_id is not None and route.revision != row.route_revision:
        original = await session.scalar(
            select(CIRouteRevision.configuration).where(
                CIRouteRevision.route_id == row.route_id,
                CIRouteRevision.revision == row.route_revision,
            )
        )
        if original is not None:
            route = SimpleNamespace(**original)
    profile = effective_profile(route, row.workflow_path, ("timeout_seconds",))
    return started_at + timedelta(seconds=profile["timeout_seconds"])


def job_start_unconfirmed(row):
    return (
        row.reason in START_OPTIONAL_OUTCOMES
        and row.runner_id is not None
        and row.started_at is None
    )


def job_timing_unconfirmed(row):
    return (
        row.started_at is not None
        and (row.github_started_at is None or row.github_completed_at is None)
        and row.reason not in UNCONFIRMED_JOB_OUTCOMES
        and github_outcome(row)
    )


def unconfirmed_job_timing_filter():
    row = CIReservation
    return (
        row.status.in_(("completed", "cancelled"))
        & row.reason.startswith("github_", autoescape=True)
        & row.reason.not_in(UNCONFIRMED_JOB_OUTCOMES)
        & row.started_at.is_not(None)
        & or_(row.github_started_at.is_(None), row.github_completed_at.is_(None))
    )


def awaiting_job_evidence(row):
    return (
        row.reason in PENDING_JOB_OUTCOMES
        or job_start_unconfirmed(row)
        or (
            job_timing_unconfirmed(row)
            and (
                row.github_completed_at is not None
                or (row.github_started_at is not None and row.finished_at >= row.expires_at)
            )
        )
        or (row.reason in LOCAL_JOB_FAILURES and row.runner_id is not None)
    )


def outcome_deadline(row):
    return row.github_outcome_deadline or row.finished_at + timedelta(
        seconds=OUTCOME_LOOKUP_SECONDS
    )


def outcome_lookup_pending(row, now):
    return awaiting_job_evidence(row) and now < outcome_deadline(row)


def outcome_read_needed(row, now):
    # Check an estimated start during scheduled registry cleanup, even if both timestamps are absent.
    return now < outcome_deadline(row) and (
        awaiting_job_evidence(row)
        or (
            row.runner_cleanup_pending
            and row.github_started_at is None
            and job_timing_unconfirmed(row)
        )
    )


def pending_job_evidence_filter(now):
    row = CIReservation
    return (
        row.github_job_id.is_not(None)
        & or_(
            row.github_outcome_deadline > now,
            row.github_outcome_deadline.is_(None)
            & (row.finished_at > now - timedelta(seconds=OUTCOME_LOOKUP_SECONDS)),
        )
        & or_(
            row.reason.in_(PENDING_JOB_OUTCOMES),
            row.reason.in_(START_OPTIONAL_OUTCOMES)
            & row.runner_id.is_not(None)
            & row.started_at.is_(None),
            row.reason.in_(LOCAL_JOB_FAILURES) & row.runner_id.is_not(None),
            unconfirmed_job_timing_filter()
            & or_(
                row.github_completed_at.is_not(None),
                row.github_started_at.is_not(None) & (row.finished_at >= row.expires_at),
            ),
        )
    )


def confirm_job_execution(row, when, started_at=None, *, observed_at=None):
    if row.started_at is None:
        row.started_at = started_at or when
    elif started_at is not None:
        row.started_at = min(row.started_at, started_at)
    if row.github_pending_conclusion:
        close_github(row, row.github_pending_conclusion, when, observed_at=observed_at)
    elif row.reason == UNAVAILABLE_JOB_OUTCOME:
        row.status = "completed"


async def observe_job_completion(session, row, job, now):
    assignment = runner_assignment(row, job)
    finished_at = row.finished_at or now
    conclusion = job.get("conclusion")
    recovering = row.reason in LOCAL_JOB_FAILURES
    confirming_optional = job_start_unconfirmed(row)
    refining_timing = job_timing_unconfirmed(row)
    refining_result = confirming_optional or refining_timing
    if (
        row.status not in ACTIVE
        and row.reason not in UNCONFIRMED_JOB_OUTCOMES
        and not recovering
        and not refining_result
    ):
        return
    previous_timing = row.github_started_at, row.github_completed_at
    started_at = None
    if assignment == "ours" or (assignment == "unknown" and row.started_at is not None):
        started_at = await observed_start_time(session, row, job, now)
    completed_at = github_time(job.get("completed_at"))
    if completed_at is not None and assignment in {"ours", "unknown"}:
        row.github_completed_at = min(completed_at, now)
    if (assignment == "ours" or confirming_optional) and started_at is None:
        return
    timing = row.github_started_at, row.github_completed_at
    if refining_timing and (started_at is None or timing == previous_timing):
        return
    if refining_result:
        conclusion = row.reason.removeprefix("github_")
    if started_at is not None:
        deadline = (
            row.expires_at - (row.started_at - started_at)
            if row.started_at is not None and (recovering or row.status == "running")
            else await execution_deadline(session, row, started_at)
        )
        # Local failure schedules cleanup. GitHub reports when execution actually ended.
        ended_at = row.github_completed_at or (now if recovering else finished_at)
        if ended_at >= deadline and (not refining_result or all(timing)):
            if (row.reason, row.started_at, row.finished_at) != (
                "runner_timeout",
                started_at,
                deadline,
            ):
                row.started_at, row.expires_at = started_at, deadline
                row.github_pending_conclusion = None
                close(row, "timed_out", "runner_timeout", deadline, observed_at=now)
            return
        if recovering or refining_result or finished_at >= deadline:
            # A delayed exact result can prove that the job finished within its execution budget.
            finished_at = max(started_at, ended_at)
        else:
            finished_at = max(started_at, finished_at)
        if recovering or refining_result or row.status == "running":
            row.expires_at = deadline
    elif recovering and (assignment != "unknown" or row.github_completed_at is None):
        return
    elif row.status == "running" and now >= row.expires_at:
        close(row, "timed_out", "runner_timeout", row.expires_at, observed_at=now)
        return
    if assignment == "other":
        row.github_pending_conclusion = None
        close(row, "failed", "runner_unavailable", finished_at)
    elif assignment != "conflicting":
        if isinstance(conclusion, str) and conclusion:
            row.github_pending_conclusion = conclusion[:50]
        if assignment == "ours" or row.started_at is not None:
            confirm_job_execution(row, finished_at, started_at, observed_at=now)
        elif not recovering and row.github_pending_conclusion in START_OPTIONAL_CONCLUSIONS:
            close_github(row, row.github_pending_conclusion, finished_at, observed_at=now)
    mark_outcome_pending(row, finished_at, observed_at=now)
    if refining_result and outcome_lookup_pending(row, now):
        row.cleaned_at = None
        row.request_check(now)


async def observe_job_start(session, row, job, now, settings):
    if row.reason == "runner_exited":
        mark_outcome_pending(row, now)
    assignment = runner_assignment(row, job)
    if assignment != "ours":
        if assignment == "other" and row.status in ACTIVE:
            close(row, "failed", "runner_unavailable", now)
        return
    if (
        job_start_unconfirmed(row)
        or job_timing_unconfirmed(row)
        or (row.reason in REFINABLE_JOB_OUTCOMES and row.github_pending_conclusion)
        or (
            row.reason in LOCAL_JOB_FAILURES
            and row.github_pending_conclusion
            and row.github_completed_at is not None
        )
    ):
        await observe_job_completion(
            session,
            row,
            {**job, "conclusion": row.github_pending_conclusion, "completed_at": None},
            now,
        )
        return
    started_at = await observed_start_time(session, row, job, now)
    if started_at is None:
        return
    earlier_start = row.started_at is None or started_at < row.started_at
    if row.status == "preparing" and row.deadline <= now and not assignment_check_open(row, now):
        close(row, "failed", "preparation_timeout", now)
    elif row.status == "selected" and not assignment_check_open(row, now):
        close(row, "timed_out", "runner_timeout", now)
    if row.reason in LOCAL_JOB_FAILURES and earlier_start:
        expired_during_execution = (
            row.reason == "runner_timeout"
            and row.started_at is not None
            and row.finished_at == row.expires_at
        )
        row.started_at = started_at
        row.expires_at = await execution_deadline(session, row, started_at)
        if expired_during_execution:
            row.finished_at = row.expires_at
    elif row.status in {"preparing", "selected"} or (row.status == "running" and earlier_start):
        await mark_running(session, row, now, settings, started_at=started_at)
    elif row.reason in REFINABLE_JOB_OUTCOMES:
        confirm_job_execution(row, row.finished_at or now, started_at)


async def observe_rest_job(session, row, job, now, settings):
    row.github_created_at = row.github_created_at or job_creation_time(job, now)
    status = job.get("status")
    if status == "completed":
        await observe_job_completion(session, row, job, now)
    elif status == "in_progress":
        await observe_job_start(session, row, job, now, settings)


async def completed_attempt_jobs(client, base, work, token):
    page = 1
    while True:
        data = await client.api(
            "GET",
            base + f"/actions/runs/{work.run_id}/attempts/{work.run_attempt}/jobs",
            token=token,
            params={"per_page": 100, "page": page},
        )
        for job in data["jobs"]:
            if job.get("status") == "completed" and matches_attempt(work, job):
                yield job
        if page * 100 >= data["total_count"] or len(data["jobs"]) < 100:
            return
        page += 1


async def job_conclusion(client, base, work, token):
    """Find only the selected runner's completed job within its original attempt."""
    if work.runner_id is None:
        return None
    async for job in completed_attempt_jobs(client, base, work, token):
        if (
            job.get("runner_id") == work.runner_id
            and job.get("runner_name") == work.label
            and isinstance(job.get("conclusion"), str)
        ):
            return job["conclusion"]


async def recorded_runner_exit(session, row):
    return await session.scalar(
        select(AgentTask.finished_at).where(
            AgentTask.command_id == row.command_id,
            AgentTask.kind == "run",
            AgentTask.completion_hash.is_not(None),
        )
    )


async def mark_running(session, row, now, settings, *, started_at=None):
    started_at = started_at or now
    if not await runner_dispatch_allowed(session, row, started_at):
        return
    launching = row.github_job_id is not None and row.status == "preparing"
    isolate = await runner_isolate(session, row, now, launching=launching)
    if launching and isolate is not None:
        # GitHub may confirm exact execution before the agent reports its process launch.
        task = await session.scalar(
            select(AgentTask).where(
                AgentTask.command_id == row.command_id,
                AgentTask.kind == "run",
                AgentTask.status.in_(("dispatched", "accepted")),
                AgentTask.delivered_at.is_not(None),
                AgentTask.deadline > now,
            )
        )
        if task is None:
            isolate = None
        else:
            command = await session.get(Command, row.command_id)
            note_command_started(command, task, now, settings)
    if isolate is None and row.github_job_id is None:
        return
    row.started_at = min(row.started_at or started_at, started_at)
    row.expires_at = await execution_deadline(session, row, row.started_at)
    if isolate is None:
        # Exact execution is still evidence after the local launch window or VM is gone.
        completed_at = await recorded_runner_exit(session, row)
        if completed_at is not None and completed_at < row.expires_at:
            close_runner_exit(row, completed_at, observed_at=now)
        elif row.expires_at <= now:
            close(row, "timed_out", "runner_timeout", row.expires_at, observed_at=now)
        else:
            close(row, "failed", "isolate_unavailable", now)
    elif row.github_job_id is not None and row.expires_at <= now:
        close(row, "timed_out", "runner_timeout", row.expires_at, observed_at=now)
    else:
        row.status = "running"
        isolate.expires_at = row.expires_at


async def local_tick(app):
    # The common case is an empty cleanup set. Avoid opening and committing a
    # write transaction (and paying its fsync) when there is nothing to sweep.
    async with app.state.db.read() as session:
        if (
            await session.scalar(
                select(CIReservation.id).where(CIReservation.cleaned_at.is_(None)).limit(1)
            )
        ) is None:
            return
    async with app.state.db.write() as session:
        now, settings = app.state.clock(), app.state.settings
        rows = (
            await session.scalars(
                select(CIReservation)
                .where(CIReservation.cleaned_at.is_(None))
                .options(defer(CIReservation.credentials))
            )
        ).all()
        for row in rows:
            isolate = await session.get(Isolate, row.isolate_id) if row.isolate_id else None
            if row.status in ACTIVE:
                command = await session.get(Command, row.command_id) if row.command_id else None
                command_done = command is not None and command.status in TERMINAL
                preparing = row.status in {"preparing", "ready"}
                reported_at = (
                    await recorded_runner_exit(session, row)
                    if row.github_job_id is not None and command_done
                    else None
                )
                if not await reservation_authorized(session, row):
                    close(
                        row,
                        "failed" if preparing else "cancelled",
                        "authorization_revoked",
                        now,
                    )
                elif reported_at is not None and timely_runner_exit(row, reported_at):
                    # The receipt can precede the cutoff even if this tick misses it.
                    close_runner_exit(row, reported_at, observed_at=now)
                elif row.expires_at <= now and not assignment_check_open(row, now):
                    timed_out_at = (
                        row.expires_at
                        if row.github_job_id is not None and row.status == "running"
                        else now
                    )
                    close(
                        row,
                        "failed" if preparing else "timed_out",
                        "runner_timeout",
                        timed_out_at,
                        observed_at=now,
                    )
                elif preparing and row.deadline <= now and not assignment_check_open(row, now):
                    reason = (
                        "preparation_timeout"
                        if row.github_job_id or (isolate and isolate.computer_id)
                        else "no_capacity"
                    )
                    close(
                        row,
                        "failed",
                        row.reason if row.reason in CAPACITY_FAILURES else reason,
                        now,
                    )
                elif isolate and isolate.status in {"failed", "destroying", "destroyed"}:
                    close(
                        row,
                        "failed",
                        "isolate_unavailable",
                        now,
                    )
                elif command_done:
                    close_runner_exit(row, now)
            if row.status not in ACTIVE:
                row.finished_at = row.finished_at or now
                row.credentials = None
                if isolate:
                    await destroy_isolate(session, isolate, now, settings, "ci_finished")
                lookup_pending = row.github_job_id is not None and outcome_lookup_pending(row, now)
                if (
                    not lookup_pending
                    and row.github_job_id is not None
                    and row.reason in PENDING_JOB_OUTCOMES
                ):
                    abandon_job_outcome(row)
                if (
                    not lookup_pending
                    and not needs_runner_cleanup(row)
                    and (isolate is None or not isolate.reserved)
                ):
                    row.cleaned_at = now


def next_check_after_claim(row, now, interval):
    next_check = now + timedelta(seconds=interval)
    cutoff = assignment_deadline(row)
    if cutoff is not None and now < cutoff:
        return min(next_check, cutoff)
    if row.github_job_id is not None and row.finished_at and awaiting_job_evidence(row):
        last_check = outcome_deadline(row) - timedelta(seconds=RECONCILE_LEASE_SECONDS)
        if now < last_check:
            return min(next_check, last_check)
    return next_check


async def claim_work(app, *, phase=None):
    now = app.state.clock()
    # Most ticks have no due reservation. A read-only pre-check avoids a write
    # transaction and its commit when the queue is empty.
    async with app.state.db.read() as session:
        due = await session.scalar(
            select(CIReservation.id)
            .where(
                or_(CIReservation.cleaned_at.is_(None), CIReservation.runner_cleanup_pending),
                CIReservation.next_check <= now,
                or_(CIReservation.lease_until.is_(None), CIReservation.lease_until <= now),
            )
            .limit(1)
        )
    if due is None:
        return None
    async with app.state.db.write() as session:
        now = app.state.clock()
        interval = 5
        active = CIReservation.status.in_(ACTIVE)
        webhook = CIReservation.github_job_id.is_not(None)
        unallocated = awaiting_vm()
        phase_filter = {
            "admission": active & unallocated & webhook,
            "runner": active & ~unallocated & webhook,
            "legacy_admission": active & unallocated & ~webhook,
            "legacy_runner": active & ~unallocated & ~webhook,
            "cleanup": ~active,
            None: True,
        }[phase]
        history_only = (webhook & unallocated & ~active) | CIReservation.cleaned_at.is_not(None)
        deadline = case(
            (CIReservation.status.in_(("preparing", "ready")), CIReservation.deadline),
            else_=CIReservation.expires_at,
        )
        # A due check for an allocated runner gets its last window before the deadline.
        deadline_due = (
            active
            & CIReservation.isolate_id.is_not(None)
            & (deadline <= now + timedelta(seconds=interval))
        )
        deferrable = unallocated & (CIReservation.next_check > now - timedelta(seconds=interval))
        pending_registration = CIReservation.runner_cleanup_pending.is_(True)
        provider_work = or_(
            active,
            CIReservation.github_job_id.is_(None),
            pending_registration,
            pending_job_evidence_filter(now),
        )
        rows = (
            await session.scalars(
                select(CIReservation)
                .outerjoin(Isolate, Isolate.id == CIReservation.isolate_id)
                .where(
                    or_(CIReservation.cleaned_at.is_(None), pending_registration),
                    provider_work,
                    phase_filter,
                    CIReservation.next_check <= now,
                    or_(CIReservation.lease_until.is_(None), CIReservation.lease_until <= now),
                    or_(
                        CIReservation.status != "preparing",
                        Isolate.status == "ready",
                        unallocated,
                    ),
                )
                .order_by(
                    history_only,
                    deadline_due.desc(),
                    deferrable,
                    CIReservation.next_check,
                    CIReservation.id,
                )
                .limit(1)
                .options(defer(CIReservation.credentials))
            )
        ).all()
        for row in rows:
            row.lease_nonce = secrets.token_urlsafe(24)
            row.lease_until = now + timedelta(seconds=RECONCILE_LEASE_SECONDS)
            row.check_requested = False
            route = await session.get(CIRoute, row.route_id)
            command = (
                await session.get(Command, row.command_id)
                if row.status == "preparing" and row.command_id
                else None
            )
            fast = command is not None and now < command.created_at + timedelta(seconds=10)
            if fast or row.status == "running" or row.status not in ACTIVE:
                peers = await session.scalar(
                    select(func.count())
                    .select_from(CIReservation)
                    .join(CIRoute, CIRoute.id == CIReservation.route_id)
                    .where(
                        CIRoute.installation_id == route.installation_id,
                        CIReservation.cleaned_at.is_(None),
                        provider_work,
                        ~unallocated,
                    )
                )
                # Share a conservative provider budget across long jobs; webhooks
                # and local deadlines stay immediate. No token/cache state needed.
                # A brief startup burst is shared across the installation, then
                # returns to the normal interval without new persistent state.
                interval = min(interval, max(1, peers)) if fast else max(30, 12 * peers)
            row.next_check = next_check_after_claim(row, now, interval)
            # Plain detached values; never hold the coordination lock across HTTP.
            return SimpleNamespace(
                **{
                    column.key: getattr(row, column.key)
                    for column in CIReservation.__table__.columns
                    # The sealed JIT credential is only needed by the delivery
                    # path; loading it in every controller tick is wasteful.
                    if column.key != "credentials"
                }
            ), SimpleNamespace(
                **{column.key: getattr(route, column.key) for column in CIRoute.__table__.columns}
            )


async def update(app, work, callback):
    async with app.state.db.write() as session:
        row = await session.get(CIReservation, work.id)
        if row and row.lease_nonce == work.lease_nonce:
            return await callback(session, row)


async def release_work(app, work):
    async def released(session, row):
        row.lease_nonce = row.lease_until = None

    await update(app, work, released)


def runner_cleanup_grace(row):
    return row.finished_at + timedelta(seconds=RECONCILE_LEASE_SECONDS)


def confirm_runner_cleanup(row, checked_at):
    if checked_at >= runner_cleanup_grace(row):
        row.runner_cleanup_pending = False
        if row.github_job_id is None and github_outcome(row):
            # Keep the legacy lookup claimable after removing a parked registration.
            row.cleaned_at = None


async def settle_cleanup(
    session,
    row,
    now,
    outcome_retry=False,
    outcome_delay=5,
    *,
    repository_unavailable=False,
):
    # Keep the runner identity for late exact job results, even after cleanup.
    if row.github_job_id is None and not github_outcome(row) and not repository_unavailable:
        row.runner_id = None
    isolate = await session.get(Isolate, row.isolate_id) if row.isolate_id else None
    grace = runner_cleanup_grace(row)
    if row.github_job_id is not None and needs_runner_cleanup(row) and not repository_unavailable:
        # An early registry check stays provisional even if a later outcome read crosses grace.
        row.next_check = min(row.next_check, max(grace, now))
        return
    if grace > now:
        # A cancelled HTTP operation may have reached GitHub. Recheck after its maximum lease.
        row.next_check = min(row.next_check, grace)
    if not isolate or not isolate.reserved:
        if (
            row.github_job_id is not None
            and row.reason in PENDING_JOB_OUTCOMES
            and grace <= now
            and not outcome_retry
        ):
            abandon_job_outcome(row)
        if (
            grace <= now
            and not outcome_retry
            and (repository_unavailable or row.reason != "runner_exited")
        ):
            row.cleaned_at = now
            if repository_unavailable and row.runner_cleanup_pending and not row.check_requested:
                row.next_check = now + timedelta(seconds=REPOSITORY_CLEANUP_RETRY_SECONDS)
        elif not row.check_requested:
            row.next_check = max(grace, row.next_check, now + timedelta(seconds=outcome_delay))


def abandon_job_outcome(row):
    if row.started_at is None:
        row.status = "failed"
    row.reason = UNAVAILABLE_JOB_OUTCOME


async def lost_repository_access(client, route):
    """Distinguish a deleted installation from a repository outside its selection."""
    try:
        installation = await client.api("GET", f"/app/installations/{route.installation_id}")
    except GitHubError as error:
        return "installation" if error.status == 404 else None
    if installation.get("suspended_at"):
        return None
    # Use only metadata for membership discovery. A renamed or transferred repository
    # is still matched by its numeric ID, and no runner access is granted here.
    try:
        async with (
            asyncio.timeout(15),
            client.installation_token(route.installation_id, None, {"metadata": "read"}) as token,
        ):
            page = 1
            while True:
                data = await client.api(
                    "GET",
                    "/installation/repositories",
                    token=token,
                    params={"per_page": 100, "page": page},
                )
                if any(repo["id"] == route.repository_id for repo in data["repositories"]):
                    return None
                if page * 100 >= data["total_count"]:
                    return "repository"
                page += 1
    except (GitHubError, TimeoutError, KeyError, TypeError):
        return None


async def read_action(client, path, token, work, *, allow_unavailable=False):
    try:
        return await client.api("GET", path, token=token)
    except GitHubError as error:
        # Webhook jobs can be temporarily absent from the REST read model.
        if work.github_job_id is not None and (
            error.status == 404 or (allow_unavailable and error.status >= 500)
        ):
            return None
        raise


async def refresh_job_outcome(app, work, client, base, token):
    """Apply the same exact outcome rules to the REST fallback and the webhook."""
    job = await read_action(client, base + f"/actions/jobs/{work.github_job_id}", token, work)
    if job is None or not matches_job(work, job):
        return

    async def settled(session, row):
        await observe_rest_job(session, row, job, app.state.clock(), app.state.settings)

    await update(app, work, settled)


async def refresh_oidc_outcome(app, work, client, base, token):
    conclusion = await job_conclusion(client, base, work, token)
    exact = conclusion is not None
    if conclusion is None and work.reason == "runner_exited" and work.started_at is None:
        run = await client.api(
            "GET",
            base + f"/actions/runs/{work.run_id}/attempts/{work.run_attempt}",
            token=token,
        )
        if run.get("status") == "completed" and run.get("run_attempt") == work.run_attempt:
            conclusion = run.get("conclusion", "completed")
    if conclusion is not None:

        async def settled(session, row):
            if github_outcome(row) and row.reason == work.reason:
                if exact:
                    row.started_at = row.started_at or row.finished_at or app.state.clock()
                close_github(row, conclusion, row.finished_at or app.state.clock())

        await update(app, work, settled)
    return (
        conclusion is None
        and work.started_at is not None
        and work.reason != UNAVAILABLE_JOB_OUTCOME
    )


async def delete_runner_registrations(client, base, token, name, runner_id=None):
    runners = await client.api(
        "GET", base + "/actions/runners", token=token, params={"name": name, "per_page": 100}
    )
    ids = {int(row["id"]) for row in runners["runners"] if row["name"] == name}
    if runner_id is not None:
        ids.add(runner_id)
    for runner_id in ids:
        try:
            await client.api("DELETE", base + f"/actions/runners/{runner_id}", token=token)
        except GitHubError as error:
            if error.status != 404:
                raise


async def remove_runner_registration(app, work, client, base, token):
    # A runner can exist even when an interrupted registration returned no ID.
    checked_at = app.state.clock()
    await delete_runner_registrations(client, base, token, runner_name(work), work.runner_id)
    if work.runner_cleanup_pending:

        async def runner_cleaned(session, row):
            confirm_runner_cleanup(row, checked_at)

        await update(app, work, runner_cleaned)


async def read_github_outcome(app, work, client, base, token):
    # The exact read also recovers completion when GitHub did not deliver the webhook.
    outcome_retry, outcome_delay = False, 5
    try:
        if work.github_job_id is not None:
            if outcome_read_needed(work, app.state.clock()):
                await refresh_job_outcome(app, work, client, base, token)
        elif github_outcome(work):
            outcome_retry = await refresh_oidc_outcome(app, work, client, base, token)
    except GitHubError as error:
        outcome_retry = error.status != 404
        outcome_delay = max(30, error.retry_after or 0)
        if error.status == 404 and work.github_job_id is None:

            async def unavailable(session, row):
                if row.reason == "runner_exited":
                    row.reason = UNAVAILABLE_JOB_OUTCOME

            await update(app, work, unavailable)

    return outcome_retry, outcome_delay


async def finalize_cleanup(app, work, outcome_retry=False, outcome_delay=5):
    async def cleaned(session, row):
        now = app.state.clock()
        retry = outcome_lookup_pending(row, now) if row.github_job_id is not None else outcome_retry
        await settle_cleanup(session, row, now, retry, outcome_delay)

    await update(app, work, cleaned)


@asynccontextmanager
async def repository_connection(client, route, permissions, repository=None, *, check_owner=False):
    async with client.installation_token(
        route.installation_id, [route.repository_id], permissions
    ) as token:
        read_repository = repository is None
        if read_repository:
            # Cleanup survives rename and OAuth disconnect using only App authority.
            repository = await client.api(
                "GET", f"/repositories/{route.repository_id}", token=token
            )
        if check_owner and repository.get("owner", {}).get("id") != route.repository_owner_id:
            raise HTTPException(403, "GitHub repository owner changed")
        name = repository_name(repository, route.repository_id)
        if read_repository:
            client.remember_repository_name(route.installation_id, route.repository_id, name)
        yield "/repos/" + name, token


async def reconcile_registered_job(app, work, route, client):
    async with repository_connection(client, route, ACTION_READ, check_owner=True) as (base, token):
        await refresh_job_outcome(app, work, client, base, token)


async def reconcile_cleanup(app, work, client, route):
    if work.github_job_id is None:
        async with repository_connection(client, route, {**ACTION_READ, **RUNNER_WRITE}) as (
            base,
            token,
        ):
            await remove_runner_registration(app, work, client, base, token)
            outcome = await read_github_outcome(app, work, client, base, token)
            await finalize_cleanup(app, work, *outcome)
        return

    async def remove_registration():
        if work.runner_cleanup_pending:
            async with repository_connection(client, route, RUNNER_WRITE) as (base, token):
                await remove_runner_registration(app, work, client, base, token)

    async def read_outcome():
        if outcome_read_needed(work, app.state.clock()):
            async with repository_connection(client, route, ACTION_READ) as (base, token):
                return await read_github_outcome(app, work, client, base, token)
        return False, 5

    # Start both operations within the lease so either can finish if its peer stalls.
    registration, outcome = await asyncio.gather(
        remove_registration(), read_outcome(), return_exceptions=True
    )
    for result in (registration, outcome):
        if isinstance(result, BaseException):
            raise result
    await finalize_cleanup(app, work, *outcome)


async def queued_workflow_path(client, base, token, work, ref, run):
    """Resolve any ambiguity in the optional @ref suffix with the GitHub workflow ID."""
    path, match = run.get("path"), WEBHOOK_LABEL.fullmatch(work.label)
    if match is None or not isinstance(path, str):
        return None
    branch = ref.removeprefix("refs/heads/")
    candidates = {
        candidate
        for candidate in (path, path.removesuffix("@" + ref), path.removesuffix("@" + branch))
        if re.fullmatch(WORKFLOW, candidate)
    }
    if work.isolate_id is not None:
        candidates.intersection_update({work.workflow_path})
    elif len(candidates) > 1:
        workflow_id = run.get("workflow_id")
        if type(workflow_id) is not int or workflow_id <= 0:
            return None
        workflow = await client.api("GET", base + f"/actions/workflows/{workflow_id}", token=token)
        candidates.intersection_update({workflow.get("path")})
    for candidate in candidates:
        if workflow_digest(candidate) == match["workflow"]:
            return candidate
    return None


async def unambiguous_branch(client, base, token, ref, path, run_path):
    """GitHub's short head_branch is also used for tag runs."""
    if run_path == f"{path}@{ref}":
        return True
    branch = quote(ref.removeprefix("refs/heads/"), safe="/")
    try:
        await client.api("GET", base + f"/git/ref/tags/{branch}", token=token)
    except GitHubError as error:
        if error.status == 404:
            return True
        raise
    return False


async def admit_runner(session, row, now, settings):
    route = await session.get(CIRoute, row.route_id)
    if route.revision != row.route_revision:
        return "authorization_revoked"
    profile = effective_profile(route, row.workflow_path)
    if row.github_job_id is not None:
        row.deadline = row.created_at + timedelta(seconds=profile["preparation_seconds"])
        row.expires_at = row.deadline + timedelta(seconds=ASSIGNMENT_SECONDS)
    reason = await provision_runner(
        session, route, row, profile, now, settings, wait_for_siblings=True
    )
    if reason is None and (row.github_job_id is not None or row.isolate_id is not None):
        row.reason = None
    if row.isolate_id is not None:
        # Hand off the VM before auxiliary provider work (such as token revocation) finishes.
        row.next_check = row.created_at
        row.lease_nonce = row.lease_until = None
    return reason


async def reconcile_admission(app, work, client, base, token, *, path=None, job=None):
    """Prepare an OIDC reservation or a verified queued GitHub job."""
    webhook = work.github_job_id is not None
    if webhook and job is None:
        return False
    status = job.get("status") if webhook else "queued"
    matches = not webhook or matches_job(work, job)
    if matches and status == "queued" and work.isolate_id:
        return True

    async def reconcile_job(session, row):
        now = app.state.clock()
        if not matches:
            if row.status in ACTIVE:
                close(row, "cancelled", "workflow_identity_changed", now)
            return
        if webhook:
            row.workflow_path = path
            await observe_rest_job(session, row, job, now, app.state.settings)
        if status != "queued" or row.status not in ACTIVE or row.isolate_id is not None:
            return
        reason = await admit_runner(session, row, now, app.state.settings)
        if reason in CAPACITY_FAILURES:
            siblings = await session.scalars(active_attempt_siblings(row))
            if ids := siblings.all():
                return ids
        if reason is not None:
            refuse_runner(row, reason, now)

    siblings = await update(app, work, reconcile_job)
    if siblings:

        async def read_completions():
            try:
                jobs = [item async for item in completed_attempt_jobs(client, base, work, token)]
            except GitHubError:
                jobs = []
            return {item.get("id"): item for item in jobs}, {
                (item.get("runner_id"), item.get("runner_name")): item["conclusion"]
                for item in jobs
                if item.get("runner_id") is not None and isinstance(item.get("conclusion"), str)
            }

        outcomes = None

        async def retry_admission(session, row):
            now = app.state.clock()
            if row.status not in ACTIVE or row.isolate_id is not None or row.deadline <= now:
                return True
            active_siblings = ()
            if outcomes is not None:
                by_job, by_runner = outcomes
                active_siblings = (
                    await session.scalars(
                        select(CIReservation).where(
                            CIReservation.id.in_(siblings), CIReservation.status.in_(ACTIVE)
                        )
                    )
                ).all()
                for sibling in active_siblings:
                    if sibling.github_job_id is not None:
                        job = by_job.get(sibling.github_job_id)
                        if job is not None and matches_job(sibling, job):
                            await observe_rest_job(session, sibling, job, now, app.state.settings)
                    elif (result := by_runner.get((sibling.runner_id, sibling.label))) is not None:
                        sibling.started_at = sibling.started_at or now
                        close_github(sibling, result, now)
            reason = await admit_runner(session, row, now, app.state.settings)
            if reason in CAPACITY_FAILURES and outcomes is None:
                return False
            # Instances of one matrix share the prefix up to the run, attempt and index.
            definition = row.label.rsplit("-", 3)[0] + "-"
            if reason in CAPACITY_FAILURES and any(
                sibling.status in ACTIVE and not sibling.label.startswith(definition)
                for sibling in active_siblings
            ):
                row.reason = reason
            elif reason is not None:
                refuse_runner(row, reason, now)
            return row.isolate_id is not None or row.status not in ACTIVE

        # Webhooks and the agent can release capacity while the optional REST read is open.
        lookup = asyncio.create_task(read_completions())
        try:
            while not (await asyncio.wait((lookup,), timeout=1))[0]:
                if await update(app, work, retry_admission) is not False:
                    return False
            outcomes = lookup.result()
            await update(app, work, retry_admission)
        finally:
            lookup.cancel()
            await asyncio.gather(lookup, return_exceptions=True)
    return False


async def reconcile(app, work, route):
    integration = app.state.github
    client = integration.client
    if work.status not in ACTIVE:
        if needs_runner_cleanup(work) or outcome_lookup_pending(work, app.state.clock()):
            await reconcile_cleanup(app, work, client, route)
        return
    name = runner_name(work)
    webhook_job = work.github_job_id is not None
    assignment_cutoff = work.deadline if work.status == "preparing" else work.expires_at
    if (
        webhook_job
        and work.runner_id is not None
        and work.status in {"preparing", "selected"}
        and assignment_cutoff <= app.state.clock() + timedelta(seconds=ASSIGNMENT_CHECK_SECONDS)
    ):
        # Give the exact assignment read the remaining time on an already issued JIT.
        await reconcile_registered_job(app, work, route, client)
        return
    request = SimpleNamespace(app=app)
    try:
        repository = await verify_repository(
            request, authorizer(route), route.installation_id, route.repository_id
        )
    except HTTPException as error:
        refreshing = isinstance(error, GitHubRefreshInProgress)
        if webhook_job and work.runner_id is not None and (refreshing or error.status_code >= 500):
            # User OAuth can be unavailable while the installation can still confirm a JIT job.
            await reconcile_registered_job(app, work, route, client)
            return
        if not refreshing:
            raise

        async def retry_after_refresh(session, row):
            if row.status in ACTIVE:
                retry_at = app.state.clock() + timedelta(
                    seconds=GitHubRefreshInProgress.retry_after
                )
                row.next_check = min(row.next_check, retry_at)

        await update(app, work, retry_after_refresh)
        return
    owner_matches = not webhook_job or repository.get("owner", {}).get("id") == (
        route.repository_owner_id
    )
    admitting = work.isolate_id is None and (webhook_job or work.status == "preparing")
    permissions = ACTION_READ.copy()
    registering = (
        work.status == "preparing" and work.isolate_id is not None and work.runner_id is None
    )
    if (not webhook_job and not admitting) or registering:
        permissions["administration"] = "write"
    if webhook_job and admitting:
        permissions["contents"] = "read"
    async with repository_connection(client, route, permissions, repository) as (base, token):
        run = await read_action(
            client,
            base + f"/actions/runs/{work.run_id}/attempts/{work.run_attempt}",
            token,
            work,
            allow_unavailable=work.runner_id is not None,
        )
        if run is None:
            # A registered runner already passed the attempt and branch checks before JIT.
            if webhook_job and owner_matches and work.runner_id is not None:
                await refresh_job_outcome(app, work, client, base, token)
            return
        path = work.workflow_path
        if webhook_job:
            path = await queued_workflow_path(client, base, token, work, route.ref, run)
        valid_run = (
            owner_matches
            and run.get("repository", {}).get("id") == route.repository_id
            and run.get("head_repository", {}).get("id") == route.repository_id
            and run.get("head_branch") == route.ref.removeprefix("refs/heads/")
            and run.get("event") in {"push", "workflow_dispatch"}
            and run.get("run_attempt") == work.run_attempt
            and workflow_run_allowed(route, run.get("path", ""), path)
            and (not webhook_job or (path is not None and run.get("id") == work.run_id))
        )
        run_finished = run.get("status") == "completed"
        if valid_run and webhook_job and admitting and not run_finished:
            valid_run = await unambiguous_branch(client, base, token, route.ref, path, run["path"])
        if not valid_run or run_finished:
            # Record completion before the independent exact job lookup in cleanup.

            async def finished(session, row):
                if row.status in ACTIVE:
                    if valid_run:
                        row.workflow_path = path
                        observe_run_completion(
                            row, run.get("conclusion") or "completed", app.state.clock()
                        )
                    else:
                        close(row, "cancelled", "workflow_identity_changed", app.state.clock())

            await update(app, work, finished)
            return
        if webhook_job or admitting:
            job = (
                await read_action(client, base + f"/actions/jobs/{work.github_job_id}", token, work)
                if webhook_job
                else None
            )
            ready = await reconcile_admission(app, work, client, base, token, path=path, job=job)
            if admitting or not ready:
                return
        if work.runner_id is None:
            # An expired lease/crash may leave an unused registration with this name.
            await delete_runner_registrations(client, base, token, name)

            async def still_preparing(session, row):
                now = app.state.clock()
                if row.status != "preparing" or row.deadline <= now:
                    return None
                isolate = await session.get(Isolate, row.isolate_id)
                if isolate.status == "ready" and await reservation_authorized(session, row):
                    level = await runner_restriction(session, isolate, app.state.settings)
                    if not level:
                        return isolate
                    if level == "unavailable":
                        # Retry by name, cleaning up any unused registration on the next pass.
                        row.runner_id = None
                    else:
                        close(row, "failed", "isolate_unavailable", now)

            async def requesting_registration(session, row):
                if await still_preparing(session, row) is None:
                    return False
                if row.github_job_id is not None:
                    # Own the cleanup before an interrupted POST can leave a registration behind.
                    row.runner_cleanup_pending = True
                return True

            if not await update(app, work, requesting_registration):
                return
            result = await client.api(
                "POST",
                base + "/actions/runners/generate-jitconfig",
                token=token,
                payload={
                    "name": name,
                    "runner_group_id": 1,
                    "labels": [work.label],
                    "work_folder": "_work",
                },
            )
            runner_id, credential = result["runner"]["id"], result["encoded_jit_config"]
            if (
                type(runner_id) is not int
                or runner_id <= 0
                or not isinstance(credential, str)
                or not 0 < len(credential) <= 100000
            ):
                raise GitHubError()

            async def registered(session, row):
                row.runner_id = runner_id
                isolate = await still_preparing(session, row)
                if isolate is None:
                    return  # Keep the ID for cleanup, never deliver late credentials.
                row.credentials = integration.seal({"jit": credential})
                isolate.next_sequence += 1
                profile = effective_profile(route, row.workflow_path)
                command = Command(
                    isolate_id=isolate.id,
                    sequence=isolate.next_sequence,
                    command=RUNNER_COMMAND,
                    shell=True,
                    cwd=".",
                    env={},
                    timeout_seconds=profile["timeout_seconds"]
                    + profile["preparation_seconds"]
                    + ASSIGNMENT_SECONDS,
                    created_at=app.state.clock(),
                    queued_deadline=row.deadline,
                )
                session.add(command)
                await session.flush()
                row.command_id = command.id

            await update(app, work, registered)
        elif work.github_job_id is None:
            # Only legacy OIDC jobs wait for the provider's generic runner readiness.
            try:
                runner = await client.api(
                    "GET", base + f"/actions/runners/{work.runner_id}", token=token
                )
            except GitHubError as error:
                if error.status != 404:
                    raise

                async def disappeared(session, row):
                    if row.status in ACTIVE:
                        close_runner_exit(row, app.state.clock(), reason="runner_unavailable")

                await update(app, work, disappeared)
                return

            async def readiness(session, row):
                if row.status == "selected" and runner.get("busy"):
                    await mark_running(session, row, app.state.clock(), app.state.settings)
                if row.status != "preparing" or row.deadline <= app.state.clock():
                    return
                command = await session.get(Command, row.command_id) if row.command_id else None
                if (
                    runner.get("status") == "online"
                    and not runner.get("busy")
                    and command
                    and command.status == "running"
                ):
                    row.status = "ready"

            await update(app, work, readiness)


async def check_repository_removal(app, work, route, error):
    provider = error if isinstance(error, GitHubError) else error.__cause__
    if isinstance(provider, GitHubError) and (
        provider.status == 422 or (provider.status == 404 and work.status not in ACTIVE)
    ):
        return await lost_repository_access(app.state.github.client, route)


async def reconciliation_failed(app, work, error, *, removed):
    # A confirmed authorization denial is different from a temporary outage.
    # Remote 403s may be rate limits; explicit local 403 means missing admin.
    provider_error = error if isinstance(error, GitHubError) else error.__cause__
    denied = (
        removed
        or isinstance(error, HTTPException)
        and provider_error is None
        and error.status_code in {403, 404}
        or isinstance(provider_error, GitHubError)
        and provider_error.status in {401, 404}
    )
    retry_after = getattr(provider_error, "retry_after", None) or 0

    async def failed(session, row):
        if work.status in ACTIVE and row.status not in ACTIVE:
            return  # A completion can schedule independent cleanup during the failed request.
        if removed == "repository" and row.status in ACTIVE and row.check_requested:
            return  # A change during the failed read requested a fresh authorization check.
        if removed and row.status not in ACTIVE:
            now = app.state.clock()
            may_return = removed == "repository"
            retry_outcome = (
                may_return and row.github_job_id is not None and outcome_lookup_pending(row, now)
            )
            if not retry_outcome and row.reason in PENDING_JOB_OUTCOMES:
                if row.github_job_id is not None:
                    abandon_job_outcome(row)
                elif not may_return and row.reason == "runner_exited":
                    row.reason = UNAVAILABLE_JOB_OUTCOME
            legacy_registration = (
                row.github_job_id is None and row.isolate_id is not None and row.cleaned_at is None
            )
            # Local cleanup can finish while the registration awaits restored repository access.
            row.runner_cleanup_pending = may_return and (
                row.runner_cleanup_pending or legacy_registration
            )
            await settle_cleanup(
                session,
                row,
                now,
                outcome_retry=retry_outcome,
                repository_unavailable=True,
            )
            return
        legacy_preparation = row.github_job_id is None and (
            row.status == "ready" or (row.status == "preparing" and row.isolate_id is not None)
        )
        if legacy_preparation or (denied and row.status in ACTIVE):
            close(
                row,
                "failed" if row.status in {"preparing", "ready"} else "cancelled",
                "authorization_revoked" if denied else "github_unavailable",
                app.state.clock(),
            )
        # Back off cleanup/reconciliation. Error bodies/tokens are never logged.
        preparing_or_confirming = row.status == "preparing" or (
            row.github_job_id is not None and row.status == "selected"
        )
        interval = 5 if preparing_or_confirming else 30
        if not row.check_requested or retry_after:
            row.next_check = max(
                row.next_check, app.state.clock() + timedelta(seconds=max(interval, retry_after))
            )

    await update(app, work, failed)
    logger.warning("CI provider reconciliation failed (%s)", type(error).__name__)


async def run_once(app, *, phase=None) -> bool:
    if app.state.github is None:
        return False
    # local_tick is global; running it from every phase worker multiplied the
    # single SQLite writer's load by the number of phases. The shared worker
    # (phase=None) owns the sweep.
    if phase is None:
        await local_tick(app)
    claimed = await claim_work(app, phase=phase)
    if not claimed:
        return False
    work, route = claimed
    client = app.state.github.client
    removed = None
    async with AsyncExitStack() as connection:
        tokens = connection.enter_context(client.defer_token_revocations())
        try:
            remaining = (work.lease_until - app.state.clock()).total_seconds()
            if remaining <= 0:
                return True
            budget = min(40, remaining)
            deadline = time.monotonic() + budget
            async with asyncio.timeout(budget):
                await connection.enter_async_context(client.connection())
                try:
                    await reconcile(app, work, route)
                except (GitHubError, HTTPException) as error:
                    removed = await check_repository_removal(app, work, route, error)
                    raise
        except RECONCILE_ERRORS as error:
            await reconciliation_failed(app, work, error, removed=removed)
        finally:
            await release_work(app, work)
        if tokens:
            remaining = min(TOKEN_REVOCATION_SECONDS, deadline - time.monotonic())
            if remaining > 0:
                await client.revoke_tokens(tokens, remaining)
    return True


async def run_worker(app, stop, phase):
    while not stop.is_set():
        try:
            if await run_once(app, phase=phase):
                continue
        except Exception:
            # Do not serialize provider objects or request headers in diagnostics.
            logger.error("CI controller tick failed; durable work will be retried")
        try:
            await asyncio.wait_for(stop.wait(), timeout=1)
        except TimeoutError:
            pass


async def run(app, stop):
    # Reserve a worker per phase. The shared worker also handles bursts in any phase.
    async with asyncio.TaskGroup() as workers:
        for phase in RECONCILE_PHASES:
            workers.create_task(run_worker(app, stop, phase))
