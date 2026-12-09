"""Exceptional receipts and recovery of already persisted CI state."""

from datetime import timedelta

import httpx
import pytest

from throng_api import ci_controller
from throng_api.execution import complete_task
from throng_api.github import GitHubRefreshInProgress
from throng_api.models import AgentTask, CIReservation, Isolate
from throng_api.schemas import TaskComplete

from .test_ci_chain import chain as chain
from .test_ci_chain import ci_peer as ci_peer
from .test_ci_chain import github as github
from .test_ci_chain import powercell as powercell
from .test_ci_webhook_jobs import prepare_job, queue_capacity_successor, queued_job, start_job

pytestmark = [
    pytest.mark.anyio,
    pytest.mark.parametrize("settings", [{"controller_enabled": False}], indirect=True),
]


async def test_early_observation_and_missing_policy_history(chain):
    """An early timing observation needs a command; old rows can lack policy history."""
    await chain.bind(timeout_seconds=120)
    job = queued_job(chain)
    await chain.webhook("workflow_job", "queued", job)
    state = await chain.state("job:700")
    now = chain.clock.now
    assert state.command_id is None
    async with chain.app.state.db.read() as session:
        assert (
            await ci_controller.observed_start_time(
                session, state, {"started_at": now.isoformat()}, now
            )
            is None
        )
        state.route_revision = 0
        assert await ci_controller.execution_deadline(session, state, now) == now + timedelta(
            seconds=120
        )


@pytest.mark.parametrize("event", ["receipt", "scheduler", "expired_vm", "expired_runner"])
async def test_late_exact_start_reconciles_the_local_runner(chain, powercell, event):
    """Reconcile persisted exit receipts and enforce the original execution budget."""
    await chain.bind(preparation_seconds=120, timeout_seconds=60)
    chain.agent = powercell
    job = queued_job(chain)
    selected = await prepare_job(chain, job)
    started = chain.clock.now
    if event in {"receipt", "scheduler"}:
        chain.clock.now += timedelta(seconds=2)
        task_id = next(task["id"] for task in chain.tasks if task["kind"] == "run")
        async with chain.app.state.db.write() as session:
            await complete_task(
                session,
                await session.get(AgentTask, task_id),
                TaskComplete(returncode=0),
                chain.clock.now,
                chain.app.state.settings,
            )
    else:
        chain.clock.now += timedelta(seconds=55)
        assert (await powercell.client.post("/agent/v1/heartbeat")).status_code == 200
        chain.clock.now = started + timedelta(seconds=60)
        if event == "expired_vm":
            async with chain.app.state.db.write() as session:
                isolate = await session.get(Isolate, selected.isolate_id)
                isolate.status = "destroying"

    if event == "scheduler":
        await ci_controller.local_tick(chain.app)
    else:
        await chain.webhook(
            "workflow_job",
            "in_progress",
            {
                **job,
                "status": "in_progress",
                "runner_id": selected.runner_id,
                "runner_name": chain.peer.label,
                "started_at": started.isoformat(),
            },
        )
    state = await chain.state("job:700")
    assert state.finished_at == chain.clock.now
    if event == "scheduler":
        assert state.started_at is None
    else:
        assert state.started_at == started
    assert state.reason == (
        "runner_exited" if event in {"receipt", "scheduler"} else "runner_timeout"
    )


async def test_wrong_runner_completion_cannot_extend_execution(chain, powercell):
    """Unrelated runner results arriving at expiry cannot overwrite the local timeout."""
    await chain.bind()
    chain.agent = powercell
    job = queued_job(chain)
    await start_job(chain, job)
    running = await chain.state("job:700")
    chain.clock.now = running.expires_at
    await chain.webhook(
        "workflow_job",
        "completed",
        {
            **job,
            "runner_id": running.runner_id + 1,
            "runner_name": "other",
            "conclusion": "success",
        },
    )
    ended = await chain.state("job:700")
    assert ended.reason == "runner_timeout" and ended.finished_at == running.expires_at


async def test_provider_reads_stop_after_exact_job_outcome(chain):
    """An already confirmed job keeps its original start and needs no more provider calls."""
    now = chain.clock.now
    started = now - timedelta(seconds=2)
    state = CIReservation(
        github_job_id=700,
        runner_cleanup_pending=False,
        status="completed",
        reason="github_success",
        started_at=started,
        github_started_at=started,
        github_completed_at=now,
        finished_at=now,
    )
    ci_controller.confirm_job_execution(state, now)
    assert state.started_at == started
    calls = len(chain.peer.calls)
    assert await ci_controller.read_github_outcome(chain.app, state, None, "", None) == (False, 5)
    await ci_controller.reconcile(chain.app, state, None)
    assert len(chain.peer.calls) == calls


async def test_cleanup_can_finish_when_the_outcome_lookup_window_closes(app, clock, http_server):
    """Settle a missing outcome when registry cleanup resumes after the grace period."""
    now = clock.now
    state = CIReservation(
        github_job_id=700,
        runner_cleanup_pending=False,
        status="completed",
        reason="github_outcome_pending",
        finished_at=now - timedelta(seconds=ci_controller.RECONCILE_LEASE_SECONDS),
        next_check=now,
    )
    async with app.state.db.write() as session:
        await ci_controller.settle_cleanup(session, state, now)
    assert state.reason == "github_outcome_unavailable"
    assert state.status == "failed" and state.cleaned_at == now


async def test_capacity_retry_does_not_admit_cancelled_job(chain, powercell, monkeypatch):
    """A completion observed during the sibling lookup prevents a fresh VM allocation."""
    await chain.bind(cpu_millis=2_000, max_parallel=1)
    chain.agent = powercell
    await start_job(chain, queued_job(chain))
    instance, phase, _ = await queue_capacity_successor(chain, "webhook")
    client = chain.github.service.client
    original = client._transport

    async def attempt_jobs(request):
        if request.url.path.endswith("/attempts/1/jobs"):
            job = chain.webhook_jobs[701]
            job.update(status="completed", conclusion="cancelled")
            await chain.webhook("workflow_job", "completed", job)
        return await original.handle_async_request(request)

    monkeypatch.setattr(client, "_transport", httpx.MockTransport(attempt_jobs))
    assert await ci_controller.run_once(chain.app, phase=phase)
    state = await chain.state(instance)
    assert state.reason == "github_cancelled" and state.isolate_id is None
    assert chain.peer.jit_count == 1


async def test_refresh_retry_leaves_a_terminal_job_scheduled_for_cleanup(chain, monkeypatch):
    """An OAuth refresh that races with completion must not reschedule admission."""
    await chain.bind()
    job = queued_job(chain)
    await chain.webhook("workflow_job", "queued", job)
    keep_until = chain.clock.now + timedelta(seconds=30)

    async def refresh(*args):
        await chain.webhook(
            "workflow_job", "completed", {**job, "status": "completed", "conclusion": "cancelled"}
        )
        state = await chain.state("job:700")
        async with chain.app.state.db.write() as session:
            (await session.get(CIReservation, state.id)).next_check = keep_until
        raise GitHubRefreshInProgress()

    monkeypatch.setattr(ci_controller, "verify_repository", refresh)
    assert await ci_controller.run_once(chain.app, phase="admission")
    state = await chain.state("job:700")
    assert state.reason == "github_cancelled" and state.isolate_id is None
    assert state.next_check == keep_until
