"""Exercise current GitHub job provisioning over the signed HTTP webhook."""

import asyncio
import json
import re
from datetime import timedelta
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest

from tests.platform.api.e2e.conftest import EMPTY_CATALOG
from throng_api import ci_controller
from throng_api.ci_controller import RECONCILE_PHASES, local_tick, run_once
from throng_api.ci_controller import run as run_ci_controller
from throng_api.ci_workflow import workflow_digest
from throng_api.github_client import GitHubError

from .test_ci import deliver, ready_runner, reserve, schedule
from .test_ci_chain import chain as chain
from .test_ci_chain import ci_peer as ci_peer
from .test_ci_chain import github as github
from .test_ci_chain import powercell as powercell
from .test_repository_bindings import policy

pytestmark = [
    pytest.mark.anyio,
    pytest.mark.parametrize("settings", [{"controller_enabled": False}], indirect=True),
]


def queued_job(chain, job_id=700, index=0, *, run_id=1234):
    """Construct the queued payload using the label requested by the delivered YAML."""
    template = re.search(r"format\('([^']+)'", chain.runs_on)[1]
    job = {
        "id": job_id,
        "run_id": run_id,
        "run_attempt": chain.attempt,
        "labels": [template.format(run_id, chain.attempt, index)],
        "status": "queued",
        "runner_id": None,
        "runner_name": None,
    }
    chain.webhook_jobs[job_id] = job
    return job


async def prepare_job(chain, job):
    """Deliver the webhook and let the real controller prepare a runner."""
    await chain.webhook("workflow_job", "queued", job)
    for _ in range(10):
        await chain.pump()
        row = await chain.state(f"job:{job['id']}")
        if row.status == "selected":
            assert chain.peer.labels == job["labels"] == [row.label]
            return row
    pytest.fail("Queued webhook job did not receive a runner")


async def start_job(chain, job):
    """Confirm the exact assignment of a prepared runner."""
    selected = await prepare_job(chain, job)
    job.update(status="in_progress", runner_id=selected.runner_id, runner_name=chain.peer.label)
    await chain.webhook("workflow_job", "in_progress", job)
    return selected


async def claim_runner_task(chain, job):
    """Hold the first agent launch notice after the JIT command is delivered."""
    chain.start_runner = False
    await chain.webhook("workflow_job", "queued", job)
    for _ in range(10):
        await chain.pump()
        for task in chain.tasks:
            if task["kind"] == "run":
                return task
    pytest.fail("JIT command was not delivered to the agent")


@pytest.mark.parametrize("delivery", ["webhook", "poll", "after_notice"])
async def test_github_confirms_start_when_the_agent_launch_notice_is_delayed(
    chain, powercell, delivery
):
    """Exact assignment starts the run and extends its agent task once."""
    await chain.bind(preparation_seconds=20)
    chain.agent = powercell
    job = queued_job(chain)
    task = await claim_runner_task(chain, job)
    task_path = f"/agent/v1/tasks/{task['id']}"
    assert (await powercell.client.post(task_path + "/ack")).status_code == 200
    preparing = await chain.state("job:700")
    assert (await powercell.client.post(task_path + "/ack")).status_code == 200
    assert (
        await chain.state("job:700")
    ).github_assignment_deadline == preparing.github_assignment_deadline
    assert preparing.status == "preparing"
    actual_start = chain.clock.now if delivery == "after_notice" else None
    if actual_start is not None:
        await chain.pump(6)
        assert (await powercell.client.post(task_path + "/started")).status_code == 200
        await chain.pump(4)
    job.update(
        status="in_progress",
        runner_id=preparing.runner_id,
        runner_name=chain.peer.label,
        started_at=actual_start.isoformat() if actual_start is not None else None,
    )
    if delivery == "poll":
        await chain.pump(5)
    else:
        await chain.webhook("workflow_job", "in_progress", job)
    running = await chain.state("job:700")
    assert running.status == "running" and running.started_at == (actual_start or chain.clock.now)
    assert running.expires_at == running.started_at + timedelta(seconds=60)
    await chain.pump(int((running.deadline - chain.clock.now).total_seconds()) + 1)
    started = await powercell.client.post(task_path + "/started")
    assert started.status_code == 200, started.text
    assert (await chain.state("job:700")).expires_at == running.expires_at
    assert (await chain.state("job:700")).started_at == running.started_at


@pytest.mark.parametrize("first", ["webhook", "scheduler"])
async def test_exact_start_preserved_after_agent_launch_deadline(chain, powercell, first):
    """A late start receipt can prove execution after the agent's launch window ends."""
    await chain.bind(preparation_seconds=120, timeout_seconds=90)
    chain.agent = powercell
    job = queued_job(chain)
    task = await claim_runner_task(chain, job)
    assert (await powercell.client.post(f"/agent/v1/tasks/{task['id']}/ack")).status_code == 200
    preparing = await chain.state("job:700")
    started_at = chain.clock.now + timedelta(seconds=1)
    await chain.pump(chain.app.state.settings.task_ack_timeout_seconds - 1)
    chain.clock.now += timedelta(seconds=1)
    assert started_at < chain.clock.now < preparing.deadline
    job.update(
        status="in_progress",
        started_at=started_at.isoformat(),
        runner_id=preparing.runner_id,
        runner_name=chain.peer.label,
    )
    if first == "scheduler":
        await schedule(chain.app, chain.clock)
    await chain.webhook("workflow_job", "in_progress", job)
    if first == "webhook":
        await schedule(chain.app, chain.clock)
    await local_tick(chain.app)
    closed = await chain.state("job:700")
    assert closed.reason == "isolate_unavailable" and closed.started_at == started_at
    assert closed.expires_at == started_at + timedelta(seconds=90)
    assert closed.isolate_id == preparing.isolate_id and chain.peer.jit_count == 1


async def test_github_cannot_confirm_start_before_the_runner_task_is_delivered(chain, powercell):
    """Wait for the agent handoff before accepting an exact start for this VM."""
    await chain.bind(preparation_seconds=30)
    chain.agent = powercell
    job = queued_job(chain)
    await chain.webhook("workflow_job", "queued", job)
    await chain.pump()
    chain.agent = None
    await chain.pump()
    issued = await chain.state("job:700")
    assert issued.runner_id and issued.command_id
    assert not any(task["kind"] == "run" for task in chain.tasks)
    job.update(status="in_progress", runner_id=issued.runner_id, runner_name=chain.peer.label)
    await chain.webhook("workflow_job", "in_progress", job)
    waiting = await chain.state("job:700")
    assert waiting.status == "preparing" and waiting.started_at is None
    chain.agent = powercell
    await chain.deliver_tasks()
    await chain.webhook("workflow_job", "in_progress", job)
    assert (await chain.state("job:700")).status == "running"


@pytest.mark.parametrize("previous_ack", [False, True])
async def test_agent_cannot_acknowledge_an_issued_jit_after_binding_revocation(
    chain, powercell, previous_ack
):
    """Reject launch permission even before the controller has processed the revocation."""
    from throng_api.models import AgentTask

    await chain.bind(preparation_seconds=30)
    chain.agent = powercell
    job = queued_job(chain)
    task = await claim_runner_task(chain, job)
    path = f"/agent/v1/tasks/{task['id']}"
    accepted_at = None
    if previous_ack:
        response = await powercell.client.post(path + "/ack")
        assert response.status_code == 200, response.text
        accepted_at = chain.clock.now
    response = await chain.api.delete(f"/v1/github/routes/{chain.route['id']}")
    assert response.status_code == 204, response.text
    assert (await powercell.client.post(path + "/ack")).status_code == 409
    assert (await powercell.client.post(path + "/started")).status_code == 409
    async with chain.app.state.db.read() as session:
        assert (await session.get(AgentTask, task["id"])).accepted_at == accepted_at
    await chain.drain("job:700")
    row = await chain.state("job:700")
    assert row.reason == "authorization_revoked" and row.started_at is None


@pytest.mark.parametrize("observe_start", ["webhook", "poll", "completed"])
async def test_private_workflow_runs_and_cleans_up_with_only_a_self_hosted_job(
    chain, powercell, observe_start
):
    """Confirm the exact assignment and outcome without a hosted router or guard."""
    await chain.bind(preparation_seconds=45)
    chain.agent = powercell
    job = queued_job(chain)
    provider_calls = len(chain.peer.calls)
    delivery = str(uuid4())
    await chain.webhook("workflow_job", "queued", job, delivery=delivery)
    await chain.webhook("workflow_job", "queued", job, delivery=delivery)
    assert len(chain.peer.calls) == provider_calls
    receipt = await chain.state("job:700")
    assert receipt.isolate_id is None and receipt.status == "preparing"
    # The runner can report busy before the exact job changes state in the API.
    chain.peer.busy = observe_start == "poll"
    selected = await prepare_job(chain, job)
    assert selected.id == receipt.id and chain.peer.jit_count == 1
    assert selected.started_at is None

    job.update(runner_id=selected.runner_id, runner_name=chain.peer.label)
    if observe_start == "completed":
        job.update(status="completed", conclusion="success")
        await chain.pump(6)
    else:
        job["status"] = "in_progress"
        await chain.webhook("workflow_job", "in_progress", {**job, "id": 701})
        for stale in (
            {"runner_id": selected.runner_id + 1},
            {"runner_name": "old-runner"},
        ):
            await chain.webhook("workflow_job", "in_progress", {**job, **stale})
        unconfirmed = await chain.state("job:700")
        assert unconfirmed.status == "selected" and unconfirmed.started_at is None
        if observe_start == "webhook":
            await chain.webhook("workflow_job", "in_progress", job)
        else:
            chain.peer.installation_admin = False
            endpoint = ("GET", "/repos/test-org/repo/actions/jobs/700")
            chain.peer.failures[endpoint] = 404
            await chain.pump(6)
            assert (await chain.state("job:700")).status == "selected"
            del chain.peer.failures[endpoint]
            job["runner_name"] = None
            await chain.pump(6)
            assert (await chain.state("job:700")).status == "selected"
            job["runner_name"] = chain.peer.label
            job["runner_id"] = selected.runner_id + 1
            await chain.pump(6)
            assert (await chain.state("job:700")).status == "selected"
            job["runner_id"] = selected.runner_id
            await chain.pump(6)
        running = await chain.state("job:700")
        assert running.status == "running" and running.started_at == chain.clock.now
        assert running.expires_at == running.started_at + timedelta(seconds=60)
        await chain.pump()
        await chain.webhook("workflow_job", "in_progress", job)
        duplicate = await chain.state("job:700")
        assert (
            duplicate.started_at == running.started_at
            and duplicate.expires_at == running.expires_at
        )
        assert chain.peer.jit_count == 1
        chain.peer.installation_admin = True
        job.update(status="completed", conclusion="success")
        await chain.webhook("workflow_job", "completed", job)
    await chain.webhook("workflow_job", "in_progress", {**job, "status": "in_progress"})
    completed = await chain.state("job:700")
    assert completed.started_at and completed.reason == "github_success"
    assert completed.workflow_path == ".github/workflows/ci.yml"
    assert "oidc" not in chain.trace
    await chain.drain("job:700")
    assert chain.peer.deletes == 1


async def test_approval_wait_does_not_start_the_preparation_deadline(chain, powercell):
    """GitHub can use a queued envelope for a job waiting on environment protection."""
    await chain.bind(preparation_seconds=30)
    chain.agent = powercell
    job = queued_job(chain)
    job["status"] = "waiting"
    await chain.webhook("workflow_job", "queued", job)
    await chain.pump()
    assert await chain.state("job:700") is None
    for _ in range(7):
        chain.clock.now += timedelta(seconds=45)
        assert (await powercell.client.post("/agent/v1/heartbeat")).status_code == 200
    await chain.webhook("workflow_job", "queued", {**job, "status": "queued"})
    await chain.pump()
    receipt = await chain.state("job:700")
    assert receipt.status == "preparing" and receipt.isolate_id is None
    assert chain.peer.jit_count == 0
    job["status"] = "queued"
    assert (await prepare_job(chain, job)).status == "selected" and chain.peer.jit_count == 1


@pytest.mark.parametrize("failure", [404, 503])
async def test_registered_runner_can_confirm_start_while_run_metadata_is_unavailable(
    chain, powercell, failure
):
    """Require verified admission before accepting exact job evidence without run metadata."""
    await chain.bind(preparation_seconds=45)
    chain.agent = powercell
    job = queued_job(chain)
    endpoint = ("GET", "/repos/test-org/repo/actions/runs/1234/attempts/1")
    chain.peer.failures[endpoint] = failure
    await chain.webhook("workflow_job", "queued", job)
    await chain.pump()
    assert (await chain.state("job:700")).isolate_id is None
    assert chain.peer.jit_count == 0

    del chain.peer.failures[endpoint]
    selected = await prepare_job(chain, job)
    job.update(status="in_progress", runner_id=selected.runner_id)
    chain.peer.failures[endpoint] = failure
    await chain.pump(6)
    assert (await chain.state("job:700")).status == "selected"
    job["runner_name"] = chain.peer.label
    owner_id = chain.peer.repository_owner_id
    chain.peer.repository_owner_id = owner_id + 1
    await chain.pump(6)
    assert (await chain.state("job:700")).status == "selected"
    chain.peer.repository_owner_id = owner_id
    await chain.pump(6)
    running = await chain.state("job:700")
    assert running.status == "running" and running.started_at == chain.clock.now
    assert running.expires_at == running.started_at + timedelta(seconds=60)
    assert chain.peer.jit_count == 1


@pytest.mark.parametrize("phase", ["start", "changed_owner", "run_completed", "job_completed"])
async def test_oauth_failure_keeps_exact_job_checks_and_cleanup_independent(
    chain, powercell, monkeypatch, phase
):
    """Reconcile authorized runners through the installation during a user OAuth outage."""
    await chain.bind(preparation_seconds=45, timeout_seconds=600)
    chain.agent = powercell
    job = queued_job(chain)
    if phase.endswith("completed"):
        await start_job(chain, job)
        job.update(status="completed", conclusion="success")
    else:
        selected = await prepare_job(chain, job)
        job.update(
            status="in_progress",
            runner_id=selected.runner_id,
            runner_name=chain.peer.label,
        )
    if phase == "changed_owner":
        chain.peer.repository_owner_id += 1
    client = chain.github.service.client
    original = client._transport

    async def unavailable_user(request):
        if (
            request.url.path == "/repositories/42"
            and request.headers.get("authorization") == "Bearer user-token"
        ):
            if phase == "run_completed":
                await chain.webhook(
                    "workflow_run",
                    "completed",
                    {"id": 1234, "run_attempt": 1, "conclusion": "success"},
                )
            elif phase == "job_completed":
                await chain.webhook("workflow_job", "completed", job)
                return httpx.Response(403)
            return httpx.Response(403, headers={"Retry-After": "3600"})
        return await original.handle_async_request(request)

    monkeypatch.setattr(client, "_transport", httpx.MockTransport(unavailable_user))
    await chain.pump(6)
    state = await chain.state("job:700")
    if phase == "start":
        assert state.status == "running" and state.started_at == chain.clock.now
        assert state.expires_at == state.started_at + timedelta(seconds=600)
    elif phase == "changed_owner":
        assert state.reason == "authorization_revoked" and state.started_at is None
    else:
        await chain.pump(0)
        chain.agent = None
        await chain.pump(65)
        state = await chain.state("job:700")
        assert state.reason == "github_success" and state.cleaned_at is not None
        assert not chain.peer.registered


async def test_completed_attempt_survives_restart_before_a_delayed_job(chain, powercell):
    """A completed run takes precedence over a late queue and stale GitHub REST state."""
    await chain.bind(preparation_seconds=30)
    chain.agent = powercell
    job = queued_job(chain)
    await chain.webhook(
        "workflow_run",
        "completed",
        {"id": 1234, "run_attempt": 1, "conclusion": "cancelled"},
    )
    assert await chain.state("job:700") is None
    async with chain.restarted_platform():
        await chain.webhook("workflow_job", "queued", job)
        await chain.pump()
        pending = await chain.state("job:700")
        assert pending.reason == "github_outcome_pending" and pending.isolate_id is None
        assert chain.tasks == [] and chain.peer.jit_count == 0
        job.update(status="completed", conclusion="skipped")
        await chain.webhook("workflow_job", "completed", job)
        assert (await chain.state("job:700")).reason == "github_skipped"


async def test_missing_github_access_cannot_hold_cleanup_for_an_unallocated_job(chain):
    """Optional outcome reads expire and leave a resource-free binding editable."""
    await chain.bind()
    job = queued_job(chain)
    await chain.webhook("workflow_job", "queued", job)
    await chain.webhook(
        "workflow_run",
        "completed",
        {"id": 1234, "run_attempt": 1, "conclusion": "cancelled"},
    )
    chain.peer.failures[("POST", "/app/installations/456/access_tokens")] = 503
    await chain.pump()
    token = next(
        request
        for request in reversed(chain.peer.calls)
        if request.url.path == "/app/installations/456/access_tokens"
    )
    assert json.loads(token.content)["permissions"] == {
        "actions": "read",
        "metadata": "read",
    }
    assert (await chain.state("job:700")).cleaned_at is None

    chain.peer.failures.clear()
    settings = await chain.api.get("/v1/github/repositories/42/configuration?installation_id=456")
    assert settings.status_code == 200, settings.text
    assert not settings.json()["bindings"][0]["active_runs"]
    edited = await chain.api.patch(
        f"/v1/github/routes/{chain.route['id']}",
        json={
            "revision": chain.route["revision"],
            "configuration": policy(cpu_millis=1100, workflow_path=".github/workflows/ci.yml"),
        },
    )
    assert edited.status_code == 200, edited.text
    assert edited.json()["cpu_millis"] == 1100
    assert (await chain.state("job:700")).cleaned_at is None

    await chain.pump(301)
    expired = await chain.state("job:700")
    assert expired.reason == "github_outcome_unavailable" and expired.cleaned_at
    assert expired.isolate_id is None and chain.peer.jit_count == 0
    await chain.webhook(
        "workflow_job",
        "completed",
        {**job, "status": "completed", "conclusion": "cancelled"},
    )
    finished = await chain.state("job:700")
    assert finished.reason == "github_cancelled" and finished.cleaned_at == expired.cleaned_at


@pytest.mark.parametrize("job_error", [404, 503, None])
async def test_unallocated_job_retries_inconclusive_reads_within_the_outcome_window(
    chain, job_error
):
    """A transient failure or stale queue result can precede the exact cancellation."""
    await chain.bind()
    job = queued_job(chain)
    await chain.webhook("workflow_job", "queued", job)
    await chain.webhook(
        "workflow_run",
        "completed",
        {"id": 1234, "run_attempt": 1, "conclusion": "cancelled"},
    )
    endpoint = ("GET", "/repos/test-org/repo/actions/jobs/700")
    if job_error is not None:
        chain.peer.failures[endpoint] = job_error
    await chain.pump(61)
    pending = await chain.state("job:700")
    assert pending.reason == "github_outcome_pending" and pending.cleaned_at is None

    chain.peer.failures.pop(endpoint, None)
    job.update(status="completed", conclusion="cancelled")
    await chain.pump(31)
    cancelled = await chain.state("job:700")
    assert cancelled.status == "cancelled" and cancelled.reason == "github_cancelled"
    assert (
        cancelled.started_at is None and cancelled.isolate_id is None and chain.peer.jit_count == 0
    )


@pytest.mark.parametrize(
    ("known_path", "conclusion", "created_at"),
    [
        (True, "cancelled", None),
        (False, "cancelled", "2026-10-08T12:00:00"),
        (True, "failure", "invalid"),
    ],
)
async def test_catalog_reports_pre_admission_completion(chain, known_path, conclusion, created_at):
    """Record the known failure or cancellation without implying a runner ever started."""
    path = ".github/workflows/build.yml"
    await chain.bind(workflow_paths=[path] if known_path else [])
    job = queued_job(chain)
    if not known_path:
        job["labels"][0] = job["labels"][0].replace(
            workflow_digest(".github/workflows/ci.yml"), workflow_digest(path)
        )
    job.update(
        status="completed",
        conclusion=conclusion,
        runner_id=0,
        runner_name="",
        created_at=created_at,
    )
    await chain.webhook("workflow_job", "completed", job)
    result = await chain.api.get("/v1/github/repositories")
    assert result.status_code == 200, result.text
    summary = result.json()["repositories"][0]
    assert summary["last_run"]["workflow_path"] == (path if known_path else None)
    assert summary["last_run"]["reason"] == f"github_{conclusion}"
    assert summary["last_run"]["created_at"] == chain.clock.now.isoformat()
    assert summary["state"] == "pending"


async def test_catalog_and_history_link_each_job_in_a_matrix_attempt(chain, powercell):
    """Expose exact job links even when one attempt has different outcomes."""
    await chain.bind()
    chain.agent = powercell
    jobs = [(700, "failure"), (2**63 - 7, "success")]
    for index, (job_id, conclusion) in enumerate(jobs):
        job = queued_job(chain, job_id, index)
        job["created_at"] = chain.clock.now.isoformat()
        await start_job(chain, job)
        job.update(status="completed", conclusion=conclusion)
        await chain.webhook("workflow_job", "completed", job)
        await chain.pump()
    await chain.webhook(
        "workflow_run",
        "completed",
        {"id": 1234, "run_attempt": 1, "conclusion": "failure"},
    )
    base = "https://github.com/test-org/repo/actions/runs/1234"
    response = await chain.api.get(f"/v1/github/routes/{chain.route['id']}/runs")
    assert response.status_code == 200, response.text
    assert [
        (row["github_job_id"], row["reason"], row["job_url"], row["url"]) for row in response.json()
    ] == [
        (
            str(job_id),
            "github_" + conclusion,
            f"{base}/job/{job_id}",
            f"{base}/attempts/1",
        )
        for job_id, conclusion in reversed(jobs)
    ]
    catalog = await chain.api.get("/v1/github/repositories")
    assert catalog.status_code == 200, catalog.text
    latest = catalog.json()["repositories"][0]["last_run"]
    assert latest["reason"] == "github_success" and latest["job_url"] == f"{base}/job/{jobs[1][0]}"
    assert latest["url"] == f"{base}/attempts/1"


async def test_webhook_job_links_follow_the_repository_name_after_rename(
    chain, powercell, monkeypatch
):
    """Use the current provider name without changing the binding's recorded configuration."""
    await chain.bind()
    chain.agent = powercell
    chain.peer.full_name = "test-org/renamed"
    chain.github.peer.repository_response["repositories"][0]["full_name"] = chain.peer.full_name
    client = chain.github.service.client
    original = client._transport

    async def renamed_repository(request):
        if request.url.path.startswith("/repos/test-org/renamed/"):
            request = httpx.Request(
                request.method,
                request.url.copy_with(path=request.url.path.replace("/renamed/", "/repo/", 1)),
                headers=request.headers,
                content=request.content,
            )
        return await original.handle_async_request(request)

    monkeypatch.setattr(client, "_transport", httpx.MockTransport(renamed_repository))
    job = queued_job(chain)
    await start_job(chain, job)
    base = "https://github.com/test-org/renamed/actions/runs/1234"
    path = f"/v1/github/routes/{chain.route['id']}/runs"
    history = await chain.api.get(path)
    catalog = await chain.api.get("/v1/github/repositories?refresh=true")
    configuration = await chain.api.get(
        "/v1/github/repositories/42/configuration?installation_id=456"
    )
    assert history.status_code == catalog.status_code == configuration.status_code == 200
    for row in (
        history.json()[0],
        catalog.json()["repositories"][0]["last_run"],
        configuration.json()["last_run"],
    ):
        assert row["job_url"] == f"{base}/job/700" and row["url"] == f"{base}/attempts/1"

    chain.peer.failures[("GET", "/repositories/42")] = 503
    history = await chain.api.get(path)
    assert history.status_code == 200 and history.json()[0]["job_url"] == f"{base}/job/700"


async def test_loading_run_history_does_not_delay_runner_preparation(chain, powercell):
    """Reading stored results must leave the installation available for runner preparation."""
    await chain.bind(preparation_seconds=20)
    chain.agent = powercell
    previous = queued_job(chain)
    previous.update(status="completed", conclusion="skipped")
    await chain.webhook("workflow_job", "completed", previous)
    job = queued_job(chain, 701, 1)
    await chain.webhook("workflow_job", "queued", job)

    revoke = ("DELETE", "/installation/token")
    chain.peer.failures[revoke] = 429
    before = len(chain.peer.calls)
    history = await chain.api.get(f"/v1/github/routes/{chain.route['id']}/runs")
    assert history.status_code == 200 and len(history.json()) == 2
    assert len(chain.peer.calls) == before
    del chain.peer.failures[revoke]

    await start_job(chain, job)
    assert (await chain.state("job:701")).status == "running"


async def test_exact_rest_timestamp_preserves_a_newer_legacy_run_in_history(chain, powercell):
    """Recover provider ordering when the delayed webhook omitted its creation time."""
    await chain.bind(preparation_seconds=45)
    chain.agent = powercell
    older_time = chain.clock.now - timedelta(minutes=2)
    chain.attempt = chain.peer.run_attempt = 2
    await chain.start_job(await chain.bootstrap())
    await chain.finish_job()
    await chain.drain()

    chain.attempt = 1
    old = queued_job(chain, job_id=701)
    await chain.webhook(
        "workflow_run",
        "completed",
        {"id": 1234, "run_attempt": 1, "conclusion": "failure"},
    )
    await chain.webhook("workflow_job", "queued", old)
    path = f"/v1/github/routes/{chain.route['id']}/runs"
    first_page = await chain.api.get(path, params={"limit": 1})
    assert first_page.status_code == 200 and first_page.json()[0]["github_job_id"] == "701"
    old.update(status="completed", conclusion="failure", created_at=older_time.isoformat())
    assert await run_once(chain.app, phase="cleanup")
    second_page = await chain.api.get(path, params={"limit": 1, "offset": 1})
    assert second_page.status_code == 200 and second_page.json()[0]["run_attempt"] == 2
    history = await chain.api.get(path, params={"order": "created_at"})
    catalog = await chain.api.get("/v1/github/repositories")
    assert history.status_code == catalog.status_code == 200
    assert [(row["run_attempt"], row["reason"]) for row in history.json()] == [
        (2, "github_success"),
        (1, "github_failure"),
    ]
    assert catalog.json()["repositories"][0]["last_run"]["run_attempt"] == 2

    chain.peer.full_name = "test-org/renamed"
    configuration = await chain.api.get(
        "/v1/github/repositories/42/configuration?installation_id=456"
    )
    assert configuration.status_code == 200, configuration.text
    mixed_history = await chain.api.get(path, params={"limit": 2})
    legacy_page = await chain.api.get(path, params={"limit": 1, "offset": 1})
    assert mixed_history.status_code == legacy_page.status_code == 200
    assert (
        mixed_history.json()[1]["url"]
        == legacy_page.json()[0]["url"]
        == ("https://github.com/test-org/renamed/actions/runs/1234/attempts/2")
    )

    chain.peer.failures[("GET", "/repositories/42")] = 503
    before = len(chain.peer.calls)
    for offset in (0, 1):
        page = await chain.api.get(path, params={"limit": 1, "offset": offset})
        assert page.status_code == 200
        assert page.json()[0]["url"].startswith("https://github.com/test-org/renamed/")
    assert len(chain.peer.calls) == before


@pytest.mark.parametrize(
    "older",
    [
        "previous_attempt",
        "same_timestamp",
        "different_run",
        "different_run_same_timestamp",
        "submillisecond",
    ],
)
async def test_late_historical_delivery_leaves_the_latest_run_unchanged(chain, powercell, older):
    """Use GitHub's creation time for history while starting the prep budget at receipt."""
    await chain.bind(preparation_seconds=45)
    chain.agent = powercell
    older_time = chain.clock.now - timedelta(minutes=2)
    old_run = 1233 if older.startswith("different_run") else 1234
    if older == "submillisecond":
        old_run = 1235
    chain.attempt = old_attempt = 2 if older == "different_run_same_timestamp" else 1
    original = queued_job(chain, job_id=700, run_id=old_run)
    original.update(status="completed", conclusion="failure", created_at=older_time.isoformat())
    chain.attempt = chain.peer.run_attempt = 2 if old_run == 1234 else 1
    new_time = older_time if older.endswith("same_timestamp") else older_time + timedelta(seconds=3)
    if older == "submillisecond":
        new_time = older_time + timedelta(microseconds=1)
    recent = queued_job(chain, job_id=701)
    recent["created_at"] = new_time.isoformat()
    selected = await start_job(chain, recent)
    assert selected.deadline - selected.created_at == timedelta(seconds=45)
    await chain.webhook(
        "workflow_job",
        "completed",
        {**recent, "status": "completed", "conclusion": "success"},
    )

    chain.clock.now += timedelta(seconds=1)
    await chain.webhook("workflow_job", "completed", original)
    runs = await chain.api.get(
        f"/v1/github/routes/{chain.route['id']}/runs", params={"order": "created_at"}
    )
    assert runs.status_code == 200, runs.text
    assert [(run["run_id"], run["run_attempt"], run["reason"]) for run in runs.json()] == [
        (1234, chain.attempt, "github_success"),
        (old_run, old_attempt, "github_failure"),
    ]
    newer, older_run = runs.json()
    assert newer["sort_key"] > older_run["sort_key"]
    catalog = await chain.api.get("/v1/github/repositories")
    assert catalog.status_code == 200, catalog.text
    latest = catalog.json()["repositories"][0]["last_run"]
    assert (
        latest["run_id"],
        latest["run_attempt"],
        latest["reason"],
        latest["created_at"],
    ) == (
        1234,
        chain.attempt,
        "github_success",
        new_time.isoformat(),
    )


@pytest.mark.parametrize("disabled", [False, True])
async def test_late_queued_event_can_date_an_existing_completed_job(chain, disabled):
    """Update the historical ordering when the queued event carries the first creation time."""
    await chain.bind()
    recent = queued_job(chain, 701, run_id=1235)
    recent.update(status="completed", conclusion="skipped", created_at=chain.clock.now.isoformat())
    await chain.webhook("workflow_job", "completed", recent)
    older = queued_job(chain, 700, run_id=1234)
    created_at = chain.clock.now - timedelta(minutes=1)
    chain.clock.now += timedelta(seconds=30)
    await chain.webhook(
        "workflow_job",
        "completed",
        {**older, "status": "completed", "conclusion": "skipped"},
    )

    route = f"/v1/github/routes/{chain.route['id']}"
    if disabled:
        assert (await chain.api.delete(route)).status_code == 204
    await chain.webhook("workflow_job", "queued", {**older, "created_at": created_at.isoformat()})
    history = await chain.api.get(route + "/runs?order=created_at")
    assert history.status_code == 200, history.text
    assert [row["run_id"] for row in history.json()] == [1235, 1234]
    catalog = await chain.api.get("/v1/github/repositories")
    assert catalog.status_code == 200, catalog.text
    assert catalog.json()["repositories"][0]["last_run"]["run_id"] == 1235
    assert chain.peer.jit_count == 0


@pytest.mark.parametrize("change", ["workflow", "branch"])
async def test_queued_webhook_cannot_occupy_an_edited_binding(chain, change):
    """A receipt from a former workflow or branch cannot lock editing or allocate a VM."""
    await chain.bind(workflow_paths=[".github/workflows/ci.yml"])
    job = queued_job(chain)
    endpoint = f"/v1/github/routes/{chain.route['id']}"
    config = (
        policy(workflow_paths=[".github/workflows/build.yml"])
        if change == "workflow"
        else policy(workflow_paths=[".github/workflows/ci.yml"], ref="refs/heads/develop")
    )
    changed = await chain.api.patch(
        endpoint, json={"revision": chain.route["revision"], "configuration": config}
    )
    assert changed.status_code == 200, changed.text
    if change == "branch":
        former_branch = {**job, "head_branch": "main"}
        await chain.webhook("workflow_job", "queued", former_branch)
        await chain.webhook(
            "workflow_job",
            "completed",
            {**former_branch, "status": "completed", "conclusion": "failure"},
        )
        assert await chain.state("job:700") is None
        catalog = await chain.api.get("/v1/github/repositories")
        assert catalog.status_code == 200, catalog.text
        assert catalog.json()["repositories"][0]["last_run"] is None

    await chain.webhook("workflow_job", "queued", job)
    if change == "workflow":
        assert await chain.state("job:700") is None
        return

    chain.peer.failures[("GET", "/repos/test-org/repo/actions/runs/1234/attempts/1")] = 503
    await chain.pump()
    waiting = await chain.state("job:700")
    assert waiting.status == "preparing" and waiting.isolate_id is None
    settings = await chain.api.get("/v1/github/repositories/42/configuration?installation_id=456")
    assert settings.status_code == 200, settings.text
    assert not settings.json()["bindings"][0]["active_runs"]
    edited = await chain.api.patch(
        endpoint,
        json={
            "revision": changed.json()["revision"],
            "configuration": {**config, "cpu_millis": 1250},
        },
    )
    assert edited.status_code == 200, edited.text
    chain.peer.failures.clear()
    await chain.pump()
    retired = await chain.state("job:700")
    assert retired.reason == "authorization_revoked" and retired.cleaned_at
    assert retired.isolate_id is None and chain.peer.jit_count == 0


@pytest.mark.parametrize("interrupt", ["completed", "revoked"])
async def test_retired_reservation_cannot_register_after_a_stale_job_read(
    chain, powercell, interrupt
):
    """Recheck local state just before issuing a new JIT runner configuration."""
    await chain.bind(preparation_seconds=30)
    chain.agent = powercell
    job = queued_job(chain)
    await chain.webhook("workflow_job", "queued", job)
    await chain.pump()
    pending = await chain.state("job:700")
    assert pending.isolate_id and pending.runner_id is None

    async def retire():
        chain.peer.run_callback = None
        if interrupt == "completed":
            await chain.webhook(
                "workflow_job",
                "completed",
                {**job, "status": "completed", "conclusion": "cancelled"},
            )
        else:
            await chain.webhook("installation", "suspend", {"id": 456})

    chain.peer.run_callback = retire
    await chain.pump(6)
    assert (await chain.state("job:700")).command_id is None
    assert chain.peer.jit_count == 0


@pytest.mark.parametrize(
    "evidence",
    [
        "immediate",
        "temporarily_unavailable",
        "incomplete",
        "partial_rest",
        "partial_webhook",
    ],
)
async def test_exact_runner_can_confirm_start_after_incomplete_cancellation(
    chain, powercell, evidence
):
    """Restore a missing start confirmation while preserving the known cancellation."""
    await chain.bind(preparation_seconds=30)
    chain.agent = powercell
    job = queued_job(chain)
    selected = await prepare_job(chain, job)
    job.update(status="completed", conclusion="cancelled")
    await chain.webhook("workflow_job", "completed", job)
    incomplete = await chain.state("job:700")
    assert incomplete.reason == "github_cancelled" and incomplete.started_at is None
    if evidence in {"temporarily_unavailable", "incomplete"}:
        await chain.pump()
        chain.agent = None
        if evidence == "temporarily_unavailable":
            chain.peer.failures[("GET", "/repos/test-org/repo/actions/jobs/700")] = 503
        await chain.pump(65)
        waiting = await chain.state("job:700")
        assert not waiting.runner_cleanup_pending and waiting.cleaned_at is None
        assert waiting.started_at is None
        chain.peer.failures.clear()
    job.update(runner_id=selected.runner_id, runner_name=chain.peer.label)
    if evidence in {"partial_rest", "partial_webhook"}:
        job["conclusion"] = None
    if evidence == "partial_webhook":
        await chain.webhook("workflow_job", "completed", job)
        assert (await chain.state("job:700")).started_at is not None
    await chain.drain("job:700")
    confirmed = await chain.state("job:700")
    assert confirmed.reason == "github_cancelled" and confirmed.started_at is not None
    assert confirmed.finished_at == incomplete.finished_at


@pytest.mark.parametrize("matching_job", [True, False])
async def test_rest_result_cannot_erase_a_concurrent_run_completion(chain, powercell, matching_job):
    """After a concurrent completion, only a matching job can refine the outcome."""
    await chain.bind(preparation_seconds=30)
    chain.agent = powercell
    job = queued_job(chain)
    selected = await prepare_job(chain, job)
    job.update(
        status="completed",
        conclusion="success",
        runner_id=selected.runner_id,
        runner_name=chain.peer.label,
    )
    if not matching_job:
        job["labels"] = ["unrelated"]

    async def completed_during_read():
        chain.on_job_read = None
        await chain.webhook(
            "workflow_run",
            "completed",
            {"id": 1234, "run_attempt": 1, "conclusion": "cancelled"},
        )

    chain.on_job_read = completed_during_read
    await chain.pump(6)
    finished = await chain.state("job:700")
    assert finished.reason == ("github_success" if matching_job else "github_outcome_pending")
    assert finished.finished_at is not None
    assert finished.started_at == (finished.finished_at if matching_job else None)
    assert finished.expires_at == selected.expires_at


@pytest.mark.parametrize("evidence", ["missing", "conflicting", "conflicting_after_start"])
async def test_success_without_consistent_runner_information_remains_unconfirmed(
    chain, powercell, evidence
):
    """An incomplete completion stays provisional until consistent evidence arrives."""
    await chain.bind(preparation_seconds=30)
    chain.agent = powercell
    job = queued_job(chain)
    started = evidence == "conflicting_after_start"
    selected = await (start_job(chain, job) if started else prepare_job(chain, job))
    if evidence != "missing":
        job.update(runner_id=selected.runner_id + 1, runner_name=chain.peer.label)
    job.update(status="completed", conclusion="success")
    await chain.webhook("workflow_job", "completed", job)
    waiting = await chain.state("job:700")
    assert waiting.reason == "github_outcome_pending" and bool(waiting.started_at) == started
    job.update(runner_id=selected.runner_id, runner_name=chain.peer.label)
    await chain.webhook("workflow_job", "completed", job)
    verified = await chain.state("job:700")
    assert verified.reason == "github_success" and verified.started_at is not None


@pytest.mark.parametrize(
    ("confirmation", "conflicting"),
    [
        ("in_progress", False),
        ("after_cleanup", False),
        ("completed", False),
        ("in_progress", True),
    ],
)
async def test_exact_runner_evidence_can_confirm_an_earlier_conclusion(
    chain, powercell, confirmation, conflicting
):
    """Restore an exact job's conclusion when GitHub delivers its runner identity later."""
    await chain.bind(preparation_seconds=45)
    chain.agent = powercell
    job = queued_job(chain)
    selected = await prepare_job(chain, job)
    completion = {**job, "status": "completed", "conclusion": "success"}
    if conflicting:
        completion.update(runner_id=selected.runner_id + 1, runner_name=chain.peer.label)
    chain.peer.failures[("GET", "/repos/test-org/repo/actions/jobs/700")] = 503
    await chain.webhook("workflow_job", "completed", completion)
    pending = await chain.state("job:700")
    assert pending.reason == "github_outcome_pending" and pending.started_at is None
    if confirmation == "after_cleanup":
        await chain.pump()
        chain.agent = None
        await chain.pump(300)
        pending = await chain.state("job:700")
        assert pending.reason == "github_outcome_unavailable" and pending.cleaned_at

    event = "completed" if confirmation == "completed" else "in_progress"
    await chain.webhook(
        "workflow_job",
        event,
        {
            **job,
            "status": event,
            "runner_id": selected.runner_id,
            "runner_name": chain.peer.label,
        },
    )
    resolved = await chain.state("job:700")
    assert resolved.reason == ("github_outcome_pending" if conflicting else "github_success")
    assert resolved.started_at == resolved.finished_at == pending.finished_at
    assert resolved.cleaned_at == pending.cleaned_at and resolved.expires_at == pending.expires_at


@pytest.mark.parametrize("confirmation", ["before_cutoff", "in_progress", "completed"])
async def test_confirmed_start_with_unknown_outcome_has_consistent_history(
    chain, powercell, confirmation
):
    """Show confirmed execution consistently even if evidence arrives after REST polling ends."""
    await chain.bind(preparation_seconds=45)
    chain.agent = powercell
    job = queued_job(chain)
    selected = await prepare_job(chain, job)
    job.update(runner_id=selected.runner_id, runner_name=chain.peer.label)
    chain.peer.failures[("GET", "/repos/test-org/repo/actions/jobs/700")] = 503
    if confirmation == "before_cutoff":
        await chain.webhook("workflow_job", "in_progress", {**job, "status": "in_progress"})
    await chain.webhook(
        "workflow_run",
        "completed",
        {"id": 1234, "run_attempt": 1, "conclusion": "success"},
    )
    await chain.pump()
    chain.agent = None
    await chain.pump(300)
    expired = await chain.state("job:700")
    assert expired.reason == "github_outcome_unavailable" and expired.cleaned_at
    if confirmation != "before_cutoff":
        assert expired.status == "failed"
        await chain.webhook("workflow_job", confirmation, {**job, "status": confirmation})

    confirmed = await chain.state("job:700")
    assert confirmed.started_at is not None and confirmed.finished_at == expired.finished_at
    assert confirmed.cleaned_at == expired.cleaned_at and confirmed.expires_at == expired.expires_at
    response = await chain.api.get("/v1/github/repositories")
    assert response.status_code == 200, response.text
    repository = response.json()["repositories"][0]
    assert repository["state"] == "connected"
    assert repository["last_run"]["status"] == "completed"
    assert repository["last_run"]["reason"] == "github_outcome_unavailable"


@pytest.mark.parametrize(
    ("start_source", "retired_by"),
    [
        ("webhook", "runner_exit"),
        ("webhook_before_tick", "runner_exit"),
        ("webhook_during_404", "runner_exit"),
        ("rest", "runner_exit"),
        ("webhook", "workflow_run"),
        ("completion_via_rest", "workflow_run"),
        ("completion_after_queued", "workflow_run"),
    ],
)
async def test_late_start_evidence_preserves_rest_outcome_lookup(
    chain, powercell, start_source, retired_by
):
    """Keep the evidence of assignment without renewing a finished job's lease or VM."""
    from throng_api.models import Isolate

    await chain.bind(preparation_seconds=30)
    chain.agent = powercell
    job = queued_job(chain)
    selected = await prepare_job(chain, job)
    started = {
        **job,
        "status": "in_progress",
        "runner_id": selected.runner_id,
        "runner_name": chain.peer.label,
    }
    if retired_by == "runner_exit":
        task = next(task for task in chain.tasks if task["kind"] == "run")
        response = await powercell.client.post(
            f"/agent/v1/tasks/{task['id']}/complete", json={"returncode": 0}
        )
        assert response.status_code == 200
        if start_source == "webhook_before_tick":
            await chain.webhook("workflow_job", "in_progress", started)
            chain.peer.failures[("GET", "/repos/test-org/repo/actions/jobs/700")] = 404
    else:
        await chain.webhook(
            "workflow_run",
            "completed",
            {"id": 1234, "run_attempt": 1, "conclusion": "success"},
        )
    await chain.pump()
    retired = await chain.state("job:700")
    assert retired.finished_at
    assert retired.started_at == (
        retired.finished_at if start_source == "webhook_before_tick" else None
    )
    async with chain.app.state.db.read() as session:
        assert not (await session.get(Isolate, selected.isolate_id)).reserved
    if start_source != "completion_after_queued":
        job.update(started)
    if start_source == "webhook":
        await chain.webhook("workflow_job", "in_progress", job)
    elif start_source == "webhook_during_404":

        async def start_during_read():
            chain.on_job_read = None
            await chain.webhook("workflow_job", "in_progress", job)
            raise GitHubError(404)

        chain.on_job_read = start_during_read
    elif start_source == "completion_via_rest":
        chain.peer.failures[("GET", "/repos/test-org/repo/actions/jobs/700")] = 404
    chain.agent = None
    await chain.pump(65)
    assigned = await chain.state("job:700")
    assert assigned.status == retired.status and assigned.expires_at == retired.expires_at
    assert assigned.cleaned_at is None
    assert assigned.started_at == (
        None
        if start_source in {"completion_via_rest", "completion_after_queued"}
        else retired.finished_at
    )
    chain.peer.failures.clear()
    job.update({**started, "status": "completed", "conclusion": "success"})
    await chain.pump(31)
    finished = await chain.state("job:700")
    assert finished.reason == "github_success" and finished.cleaned_at
    assert finished.started_at == retired.finished_at


@pytest.mark.parametrize("observed", ["in_progress", "completed", "aggregate_completion"])
async def test_exact_outcome_can_follow_incomplete_evidence_of_job_activity(
    chain, powercell, observed
):
    """A runner exit may precede consistent GitHub evidence that its job finished."""
    await chain.bind(preparation_seconds=45)
    chain.agent = powercell
    job = queued_job(chain)
    selected = await prepare_job(chain, job)
    task = next(task for task in chain.tasks if task["kind"] == "run")
    done = await powercell.client.post(
        f"/agent/v1/tasks/{task['id']}/complete", json={"returncode": 0}
    )
    assert done.status_code == 200, done.text
    await chain.pump()
    exited = await chain.state("job:700")
    assert exited.reason == "runner_exited" and exited.started_at is None
    chain.agent = None

    if observed == "aggregate_completion":
        await chain.webhook(
            "workflow_run",
            "completed",
            {"id": 1234, "run_attempt": 1, "conclusion": "success"},
        )
    else:
        job.update(
            status=observed,
            conclusion="success" if observed == "completed" else None,
            runner_id=selected.runner_id + 1,
            runner_name=chain.peer.label,
        )
    await chain.pump(65)
    awaiting = await chain.state("job:700")
    assert awaiting.reason == "github_outcome_pending" and awaiting.cleaned_at is None
    assert awaiting.started_at is None and awaiting.finished_at == exited.finished_at

    job.update(
        status="completed",
        conclusion="success",
        runner_id=selected.runner_id,
        runner_name=chain.peer.label,
    )
    await chain.pump(31)
    result = await chain.state("job:700")
    assert result.reason == "github_success" and result.started_at == exited.finished_at


async def test_unallocated_webhooks_do_not_inflate_outcome_poll_interval(chain, powercell):
    """Queued and terminal receipts without a VM do not set the cadence for existing runners."""
    await chain.bind(preparation_seconds=300)
    chain.agent = powercell
    job = queued_job(chain)
    await start_job(chain, job)
    await chain.webhook(
        "workflow_run",
        "completed",
        {"id": 1234, "run_attempt": 1, "conclusion": "success"},
    )
    await chain.pump()
    chain.agent = None
    chain.clock.now += timedelta(seconds=65)
    for index in range(1, 27):
        queued = queued_job(chain, 700 + index, index, run_id=1235 + index % 2)
        await chain.webhook("workflow_job", "queued", queued)
    await chain.webhook(
        "workflow_run",
        "completed",
        {"id": 1236, "run_attempt": 1, "conclusion": "cancelled"},
    )
    await chain.pump(0)
    pending = await chain.state("job:700")
    assert pending.reason == "github_outcome_pending" and not pending.runner_cleanup_pending
    assert pending.next_check == chain.clock.now + timedelta(seconds=30)


@pytest.mark.parametrize(
    "completion_trigger",
    [
        "runner_exit",
        "completed_run",
        "completed_run_job_unavailable",
        "simultaneous_start",
        "rest_job_missing",
        "rest_job_stuck",
    ],
)
async def test_cleanup_recovers_late_exact_rest_outcome_without_completion_webhook(
    chain, powercell, completion_trigger
):
    """Release the VM while GitHub's exact outcome for a known start is still pending."""
    from throng_api.models import Isolate

    await chain.bind(preparation_seconds=30)
    chain.agent = powercell
    job = queued_job(chain)
    if completion_trigger == "simultaneous_start":
        selected = await prepare_job(chain, job)
        job.update(
            status="in_progress",
            runner_id=selected.runner_id,
            runner_name=chain.peer.label,
        )
    else:
        selected = await start_job(chain, job)
    if completion_trigger in {"runner_exit", "rest_job_missing"}:
        task = next(task for task in chain.tasks if task["kind"] == "run")
        response = await powercell.client.post(
            f"/agent/v1/tasks/{task['id']}/complete", json={"returncode": 0}
        )
        assert response.status_code == 200
    else:
        chain.peer.run_status = "completed"
        if completion_trigger.startswith("completed_run"):
            chain.peer.failures[("GET", "/repos/test-org/repo/actions/jobs/700")] = (
                404 if completion_trigger == "completed_run" else 503
            )
    await chain.pump(6)
    waiting = await chain.state("job:700")
    assert waiting.reason == (
        "github_outcome_pending"
        if completion_trigger not in {"runner_exit", "rest_job_missing"}
        else "runner_exited"
    )
    await chain.pump(2)
    if completion_trigger == "simultaneous_start":
        waiting = await chain.state("job:700")
        assert waiting.started_at == waiting.finished_at
        assert waiting.expires_at == selected.expires_at
    assert not chain.peer.registered
    chain.peer.failures.clear()
    async with chain.app.state.db.read() as session:
        assert not (await session.get(Isolate, selected.isolate_id)).reserved
    chain.agent = None
    if completion_trigger == "rest_job_missing":
        chain.peer.failures[("GET", "/repos/test-org/repo/actions/jobs/700")] = 404
    elif completion_trigger == "runner_exit":
        job.update(status="completed", conclusion=None)
    await chain.pump(65)
    assert (await chain.state("job:700")).cleaned_at is None
    chain.peer.failures.clear()
    if completion_trigger == "rest_job_stuck":
        await chain.pump(301)
        unavailable = await chain.state("job:700")
        assert unavailable.reason == "github_outcome_unavailable" and unavailable.cleaned_at
        job.update(status="completed", conclusion="failure")
        await chain.webhook("workflow_job", "completed", job)
    else:
        job.update(status="completed", conclusion="failure")
        await chain.pump(31)
    completed = await chain.state("job:700")
    assert completed.reason == "github_failure" and completed.cleaned_at
    assert (
        completed.started_at == waiting.started_at and completed.finished_at == waiting.finished_at
    )


@pytest.mark.parametrize("source", ["webhook", "oidc"])
async def test_deleted_installation_during_outcome_lookup_preserves_the_start(
    chain, powercell, source
):
    """Finish cleanup when GitHub access disappears while reading an incomplete result."""
    await chain.bind(preparation_seconds=30)
    chain.agent = powercell
    instance = "job:700"
    if source == "webhook":
        await start_job(chain, queued_job(chain))
        await chain.webhook(
            "workflow_run",
            "completed",
            {"id": 1234, "run_attempt": 1, "conclusion": "success"},
        )
    else:
        instance = "default"
        await chain.start_job(await chain.bootstrap())
        task = next(task for task in chain.tasks if task["kind"] == "run")
        response = await powercell.client.post(
            f"/agent/v1/tasks/{task['id']}/complete", json={"returncode": 0}
        )
        assert response.status_code == 200
        await local_tick(chain.app)
    pending = await chain.state(instance)
    assert pending.reason == ("github_outcome_pending" if source == "webhook" else "runner_exited")
    assert pending.started_at is not None
    chain.peer.failures[("POST", "/app/installations/456/access_tokens")] = 404
    chain.peer.failures[("GET", "/app/installations/456")] = 404
    await chain.pump()
    chain.agent = None
    await chain.pump(65)
    finished = await chain.state(instance)
    assert finished.reason == "github_outcome_unavailable" and finished.cleaned_at
    assert finished.started_at == pending.started_at


async def test_rest_outcome_window_expires_while_destroy_is_still_pending(
    chain, powercell, monkeypatch
):
    """Bound GitHub reads independently of VM cleanup and accept late signed results."""
    from throng_api.models import Isolate

    monkeypatch.setattr(chain.app.state.settings, "agent_lease_seconds", 600)
    await chain.bind(preparation_seconds=45)
    chain.agent = powercell
    job = queued_job(chain)
    await start_job(chain, job)
    await chain.webhook(
        "workflow_run",
        "completed",
        {"id": 1234, "run_attempt": 1, "conclusion": "success"},
    )
    chain.agent = None
    await chain.pump(65)
    pending = await chain.state("job:700")
    assert pending.reason == "github_outcome_pending" and not pending.runner_cleanup_pending

    calls = len(chain.peer.calls)
    job.update(status="completed", conclusion="success")
    await chain.pump(235)
    expired = await chain.state("job:700")
    assert len(chain.peer.calls) == calls
    assert expired.reason == "github_outcome_unavailable" and expired.cleaned_at is None
    async with chain.app.state.db.read() as session:
        assert (await session.get(Isolate, expired.isolate_id)).reserved

    await chain.webhook("workflow_job", "completed", job)
    result = await chain.state("job:700")
    assert result.reason == "github_success" and result.finished_at == expired.finished_at


@pytest.mark.parametrize("failure", ["registry", "administration", "actions", "actions_pending"])
async def test_runner_cleanup_and_job_outcome_survive_independent_provider_errors(
    chain, powercell, failure
):
    """An unavailable cleanup or outcome permission leaves the other GitHub operation usable."""
    await chain.bind(preparation_seconds=45)
    chain.agent = powercell
    job = queued_job(chain)
    await start_job(chain, job)
    job.update(status="completed", conclusion="success")
    if failure == "actions":
        await chain.webhook("workflow_job", "completed", job)
    else:
        await chain.webhook(
            "workflow_run",
            "completed",
            {"id": 1234, "run_attempt": 1, "conclusion": "success"},
        )
    if failure.startswith("actions"):
        client = chain.github.service.client
        original = client._transport

        async def deny_actions(request):
            if (
                request.url.path.endswith("/access_tokens")
                and "actions" in json.loads(request.content)["permissions"]
            ):
                return httpx.Response(422, json={"message": "Permission unavailable"})
            return await original.handle_async_request(request)

        client._transport = httpx.MockTransport(deny_actions)
    elif failure == "registry":
        chain.peer.failures[("GET", "/repos/test-org/repo/actions/runners")] = 503
    else:
        chain.peer.installation_admin = False
    await chain.pump()
    chain.agent = None
    await chain.pump(65)
    state = await chain.state("job:700")
    assert (
        state.runner_cleanup_pending == chain.peer.registered == (not failure.startswith("actions"))
    )
    if failure == "actions_pending":
        assert state.reason == "github_outcome_pending"
        client._transport = original
        await chain.pump(31)
        state = await chain.state("job:700")
    assert state.reason == "github_success"


@pytest.mark.parametrize("slow", ["registry", "outcome"])
async def test_slow_provider_operation_does_not_block_other_terminal_work(
    chain, powercell, monkeypatch, slow
):
    """Let registry cleanup and exact outcome reads progress under the same lease."""
    await chain.bind(preparation_seconds=45)
    chain.agent = powercell
    job = queued_job(chain)
    await start_job(chain, job)
    await chain.webhook(
        "workflow_run",
        "completed",
        {"id": 1234, "run_attempt": 1, "conclusion": "success"},
    )
    await local_tick(chain.app)
    await chain.deliver_tasks()
    chain.agent = None
    job.update(status="completed", conclusion="success")

    delayed, released, healthy = (asyncio.Event() for _ in range(3))
    client = chain.github.service.client
    original = client._transport
    exact = ("GET", "/repos/test-org/repo/actions/jobs/700")
    registry = ("GET", "/repos/test-org/repo/actions/runners")
    deletion = ("DELETE", "/repos/test-org/repo/actions/runners/55")

    async def provider(request):
        endpoint = request.method, request.url.path
        if endpoint == (registry if slow == "registry" else exact):
            delayed.set()
            await released.wait()
            return httpx.Response(503)
        response = await original.handle_async_request(request)
        if endpoint == (exact if slow == "registry" else deletion):
            healthy.set()
        return response

    monkeypatch.setattr(client, "_transport", httpx.MockTransport(provider))
    work = asyncio.create_task(chain.pump(65))
    try:
        async with asyncio.timeout(5):
            await delayed.wait()
            await healthy.wait()
    finally:
        released.set()
        await work
    state = await chain.state("job:700")
    assert state.runner_cleanup_pending == chain.peer.registered == (slow == "registry")
    assert state.reason == ("github_success" if slow == "registry" else "github_outcome_pending")


@pytest.mark.parametrize("result_available", [True, False])
async def test_confirmed_runner_cleanup_leaves_only_read_access_for_outcome_lookup(
    chain, powercell, result_available
):
    """Losing GitHub runner write access after cleanup must not block the binding."""
    await chain.bind(preparation_seconds=30)
    chain.agent = powercell
    job = queued_job(chain)
    await start_job(chain, job)
    await chain.webhook(
        "workflow_run",
        "completed",
        {"id": 1234, "run_attempt": 1, "conclusion": "success"},
    )
    await chain.pump()
    assert not chain.peer.registered and chain.peer.deletes == 1
    assert (await chain.state("job:700")).runner_cleanup_pending
    endpoint = f"/v1/github/routes/{chain.route['id']}"
    edit = {
        "revision": chain.route["revision"],
        "configuration": policy(cpu_millis=1250, workflow_path=".github/workflows/ci.yml"),
    }
    assert (await chain.api.patch(endpoint, json=edit)).status_code == 409
    chain.agent = None
    if result_available:

        async def interrupted_read():
            raise asyncio.CancelledError()

        chain.on_job_read = interrupted_read
        with pytest.raises(asyncio.CancelledError):
            await chain.pump(65)
        chain.on_job_read = None
    else:
        await chain.pump(65)
    pending = await chain.state("job:700")
    assert not pending.runner_cleanup_pending and pending.cleaned_at is None
    edited = await chain.api.patch(endpoint, json=edit)
    assert edited.status_code == 200, edited.text
    assert edited.json()["cpu_millis"] == 1250

    chain.peer.installation_admin = False
    calls = len(chain.peer.calls)
    if result_available:
        job.update(status="completed", conclusion="success")
        await chain.pump(31)
    else:
        chain.peer.failures[("POST", "/app/installations/456/access_tokens")] = 503
        await chain.pump(301)
        chain.peer.failures.clear()
    closed = await chain.state("job:700")
    assert closed.reason == ("github_success" if result_available else "github_outcome_unavailable")
    assert not closed.runner_cleanup_pending and closed.cleaned_at
    assert all("/actions/runners" not in request.url.path for request in chain.peer.calls[calls:])


async def test_outcome_read_crossing_cleanup_grace_requires_another_runner_check(
    chain, powercell, monkeypatch
):
    """Confirm removal after the latest possible registration, even if the job result is known."""
    await chain.bind(preparation_seconds=30)
    chain.agent = powercell
    job = queued_job(chain)
    await start_job(chain, job)
    await chain.webhook(
        "workflow_run",
        "completed",
        {"id": 1234, "run_attempt": 1, "conclusion": "success"},
    )
    await local_tick(chain.app)
    await chain.deliver_tasks()
    chain.agent = None
    removed = asyncio.Event()
    client = chain.github.service.client
    original = client._transport

    async def provider(request):
        response = await original.handle_async_request(request)
        if request.method == "DELETE" and request.url.path.endswith("/actions/runners/55"):
            removed.set()
        return response

    monkeypatch.setattr(client, "_transport", httpx.MockTransport(provider))

    async def delayed_result():
        await removed.wait()
        chain.clock.now += timedelta(seconds=4)
        chain.peer.registered = True

    job.update(status="completed", conclusion="success")
    chain.on_job_read = delayed_result
    await chain.pump(58)
    chain.on_job_read = None
    waiting = await chain.state("job:700")
    assert waiting.reason == "github_success" and waiting.cleaned_at is None
    assert waiting.runner_cleanup_pending and chain.peer.registered
    assert chain.clock.now - waiting.finished_at == timedelta(seconds=62)

    await chain.pump()
    finished = await chain.state("job:700")
    assert finished.cleaned_at and not finished.runner_cleanup_pending
    assert finished.reason == waiting.reason and finished.finished_at == waiting.finished_at
    assert not chain.peer.registered and chain.peer.deletes == 2


async def test_delayed_registry_snapshot_recovers_a_jit_with_a_lost_response(chain, powercell):
    """Keep cleanup pending when a pre-grace registry snapshot misses a late runner."""
    await chain.bind(preparation_seconds=30)
    chain.agent = powercell
    job = queued_job(chain)
    await chain.webhook("workflow_job", "queued", job)
    await chain.pump()

    async def lost_registration_response():
        chain.peer.registered = False
        raise asyncio.CancelledError()

    chain.peer.jit_callback = lost_registration_response
    with pytest.raises(asyncio.CancelledError):
        await chain.pump()
    uncertain = await chain.state("job:700")
    assert uncertain.runner_cleanup_pending and uncertain.runner_id is None
    job.update(status="completed", conclusion="cancelled")
    await chain.webhook("workflow_job", "completed", job)
    await local_tick(chain.app)
    await chain.deliver_tasks()
    chain.agent = None

    async def delayed_snapshot():
        chain.clock.now += timedelta(seconds=4)
        chain.peer.registered = True

    chain.peer.registry_callback = delayed_snapshot
    await chain.pump(58)
    chain.peer.registry_callback = None
    waiting = await chain.state("job:700")
    assert waiting.runner_cleanup_pending and waiting.cleaned_at is None
    assert chain.peer.deletes == 0 and chain.peer.registered

    await chain.pump()
    finished = await chain.state("job:700")
    assert finished.cleaned_at and not finished.runner_cleanup_pending
    assert finished.reason == "github_cancelled" and chain.peer.deletes == 1


async def test_jit_retry_accepts_a_runner_removed_after_the_registry_read(chain, powercell):
    """A previous registration may disappear while we retry a lost JIT response."""
    await chain.bind(preparation_seconds=45)
    chain.agent = powercell
    job = queued_job(chain)
    await chain.webhook("workflow_job", "queued", job)
    await chain.pump()

    async def lost_response():
        raise httpx.ReadError("JIT response was lost")

    chain.peer.jit_callback = lost_response
    await chain.pump()
    chain.peer.jit_callback = None
    uncertain = await chain.state("job:700")
    assert uncertain.runner_id is None and chain.peer.registered and chain.peer.jit_count == 1

    async def runner_removed():
        chain.peer.registered = False

    chain.peer.registry_callback = runner_removed
    await chain.pump(5)
    chain.peer.registry_callback = None
    selected = await chain.state("job:700")
    assert selected.status == "selected" and selected.reason is None
    assert chain.clock.now < selected.deadline and chain.peer.jit_count == 2


async def test_failure_before_registration_post_leaves_no_runner_to_clean(chain, powercell):
    """Release VM and editing rights when GitHub denies the token before any JIT request."""
    await chain.bind(preparation_seconds=30)
    chain.peer.installation_admin = False
    chain.agent = powercell
    job = queued_job(chain)
    await chain.webhook("workflow_job", "queued", job)
    await chain.pump()
    await chain.pump()
    preparing = await chain.state("job:700")
    assert preparing.isolate_id and preparing.runner_id is None
    assert not preparing.runner_cleanup_pending and chain.peer.jit_count == 0
    await chain.webhook(
        "workflow_run",
        "completed",
        {"id": 1234, "run_attempt": 1, "conclusion": "cancelled"},
    )
    job.update(status="completed", conclusion="cancelled")
    await chain.pump()
    chain.agent = None
    await chain.pump(65)
    closed = await chain.state("job:700")
    assert closed.cleaned_at and closed.reason == "github_cancelled"
    assert all("/actions/runners" not in request.url.path for request in chain.peer.calls)

    edited = await chain.api.patch(
        f"/v1/github/routes/{chain.route['id']}",
        json={
            "revision": chain.route["revision"],
            "configuration": policy(cpu_millis=1200, workflow_path=".github/workflows/ci.yml"),
        },
    )
    assert edited.status_code == 200, edited.text


async def test_cleanup_ignores_a_completion_for_the_wrong_rest_identity(chain, powercell):
    """A completed job read without the original routing label cannot set the result."""
    await chain.bind(preparation_seconds=30)
    chain.agent = powercell
    job = queued_job(chain)
    await start_job(chain, job)
    await chain.webhook(
        "workflow_run",
        "completed",
        {"id": 1234, "run_attempt": 1, "conclusion": "success"},
    )
    labels = job["labels"]
    job.update(status="completed", conclusion="success", labels=["other"])
    await chain.pump()
    assert (await chain.state("job:700")).reason == "github_outcome_pending"
    job["labels"] = labels
    await chain.drain("job:700")
    assert (await chain.state("job:700")).reason == "github_success"


async def test_active_job_loses_authorization_when_github_confirms_removed_repository(
    chain, powercell
):
    """Stop active work when the installation's scope changes even without a webhook."""
    await chain.bind(preparation_seconds=30)
    chain.agent = powercell
    job = queued_job(chain)
    await start_job(chain, job)
    chain.peer.failures[("POST", "/app/installations/456/access_tokens")] = 422
    await chain.pump(6)
    assert (await chain.state("job:700")).status == "running"
    chain.peer.installation_repositories[1] = {
        "total_count": 1,
        "repositories": [{"id": 43}],
    }
    await chain.pump(31)
    withdrawn = await chain.state("job:700")
    assert withdrawn.status == "cancelled" and withdrawn.reason == "authorization_revoked"
    await chain.pump()
    chain.agent = None
    await chain.pump(65)
    assert (await chain.state("job:700")).cleaned_at


@pytest.mark.parametrize("pipeline", ["oidc", "webhook"])
@pytest.mark.parametrize("access", ["restored", "absent", "other_repository"])
async def test_running_job_rechecks_access_restored_during_a_provider_read(
    chain, powercell, monkeypatch, pipeline, access
):
    """Recheck membership when a restoration event races with an older provider result."""
    await chain.bind(preparation_seconds=45)
    chain.agent = powercell
    instance = "default" if pipeline == "oidc" else "job:700"
    if pipeline == "oidc":
        await chain.start_job(await chain.bootstrap())
        job = chain.job
    else:
        job = queued_job(chain)
        await start_job(chain, job)
    before = await chain.state(instance)
    assert before.status == "running"

    failing = ("POST", "/app/installations/456/access_tokens")
    chain.peer.failures[failing] = 422
    chain.peer.installation_repositories[1]["repositories"] = [{"id": 43}]
    provider = chain.github.service.client
    original = provider._transport
    observed = False

    async def access_event_during_lookup(request):
        nonlocal observed
        response = await original.handle_async_request(request)
        if request.url.path == "/installation/repositories" and not observed:
            observed = True
            if access == "restored":
                del chain.peer.failures[failing]
                chain.peer.installation_repositories[1]["repositories"] = [{"id": 42}]
            await repository_access_event(
                chain, "added", 43 if access == "other_repository" else 42
            )
        return response

    monkeypatch.setattr(provider, "_transport", httpx.MockTransport(access_event_during_lookup))
    phase = "legacy_runner" if pipeline == "oidc" else "runner"
    chain.clock.now = max(chain.clock.now, before.next_check)
    assert await run_once(chain.app, phase=phase)
    assert observed
    if access != "other_repository":
        waiting = await chain.state(instance)
        assert waiting.status == "running" and waiting.expires_at == before.expires_at
        assert await run_once(chain.app, phase=phase)
    if access == "restored":
        if pipeline == "oidc":
            await chain.finish_job()
        else:
            job.update(status="completed", conclusion="success")
            await chain.webhook("workflow_job", "completed", job)
    final = await chain.state(instance)
    assert final.reason == ("github_success" if access == "restored" else "authorization_revoked")
    assert chain.peer.jit_count == 1


async def test_release_floor_outage_retries_webhook_allocation(chain, powercell, manifest):
    """Retry the queued webhook job without creating a second job record."""
    await chain.bind()
    chain.agent = powercell
    manifest.unlink()
    await chain.webhook("workflow_job", "queued", queued_job(chain))
    await chain.pump()
    waiting = await chain.state("job:700")
    assert waiting.status == "preparing" and waiting.isolate_id is None
    manifest.write_text(EMPTY_CATALOG)
    await chain.pump(5)
    allocated = await chain.state("job:700")
    assert allocated.id == waiting.id and allocated.isolate_id is not None


async def test_refused_webhook_job_does_not_allocate_when_capacity_later_appears(chain, powercell):
    """Persist no_capacity and ignore redelivery when the Mac comes back online."""
    from throng_api.models import Computer

    await chain.bind()
    async with chain.app.state.db.write() as session:
        (await session.get(Computer, powercell.computer_id)).online = False
    job = queued_job(chain)
    await chain.webhook("workflow_job", "queued", job)
    await chain.pump()
    row = await chain.state("job:700")
    assert row.reason == "no_capacity" and row.isolate_id is None and row.cleaned_at
    async with chain.app.state.db.write() as session:
        (await session.get(Computer, powercell.computer_id)).online = True
    chain.agent = powercell
    await chain.webhook("workflow_job", "queued", job)
    await chain.pump()
    assert (await chain.state("job:700")).id == row.id
    assert chain.tasks == [] and chain.peer.jit_count == 0
    assert not any(request.url.path.endswith("/cancel") for request in chain.peer.calls)


@pytest.mark.parametrize(
    ("endpoint", "first_status"),
    [
        ("actions/jobs/701", 404),
        ("actions/runs/1234/attempts/2", 404),
        ("actions/jobs/701", 503),
        ("git/ref/tags/main", 503),
    ],
)
async def test_webhook_receipt_checks_scope_and_run_attempt(
    chain, powercell, endpoint, first_status
):
    """Another repository, App installation, or attempt cannot request this runner."""
    await chain.bind(preparation_seconds=45)
    chain.agent = powercell
    job = queued_job(chain)
    for override in ({"repository": 43}, {"installation": 457}):
        await chain.webhook("workflow_job", "queued", job, **override)
    for override in (
        {"run_attempt": 2},
        {"run_id": 1235},
        {"id": True},
        {"id": 2**63},
        {"labels": ["ubuntu-latest"]},
        {"labels": []},
    ):
        await chain.webhook("workflow_job", "queued", {**job, **override})
    assert await chain.state("job:700") is None

    chain.attempt = chain.peer.run_attempt = 2
    rerun = queued_job(chain, job_id=701)
    assert job["labels"] != rerun["labels"]
    chain.peer.failures[("GET", f"/repos/test-org/repo/{endpoint}")] = first_status
    await chain.webhook("workflow_job", "queued", rerun)
    await chain.pump()
    assert (await chain.state("job:701")).isolate_id is None
    chain.peer.failures.clear()
    assert (await prepare_job(chain, rerun)).run_attempt == 2


async def test_webhook_provisioning_resolves_profile_from_the_exact_workflow_path(chain, powercell):
    """Handle @ in a workflow filename and an optional ref suffix without losing the profile."""
    path = ".github/workflows/ci@stable.yml"
    await chain.bind(
        workflow_path=path,
        workflow_profiles={path: {"preparation_seconds": 45, "timeout_seconds": 240}},
    )
    chain.agent = powercell
    chain.peer.tags["main"] = "e" * 40
    chain.peer.history[1] = {
        "id": 1234,
        "repository": {"id": 42},
        "head_repository": {"id": 42},
        "head_branch": "main",
        "event": "push",
        "run_attempt": 1,
        "path": path + "@refs/heads/main",
        "status": "in_progress",
    }
    job = queued_job(chain)
    selected = await prepare_job(chain, job)
    assert selected.workflow_path == path
    assert selected.deadline - selected.created_at == timedelta(seconds=45)
    job.update(status="in_progress", runner_id=selected.runner_id, runner_name=chain.peer.label)
    await chain.webhook("workflow_job", "in_progress", job)
    running = await chain.state("job:700")
    assert running.expires_at - running.started_at == timedelta(seconds=240)


@pytest.mark.parametrize("workflow_file", ["ci.yml", "ci.yml@main.yml", None])
async def test_github_workflow_id_resolves_ambiguous_short_path(chain, powercell, workflow_file):
    """Protect allowlists when both interpretations of the REST path are valid filenames."""
    path = ".github/workflows/ci.yml@main.yml"
    await chain.bind(workflow_path=path, ref="refs/heads/main.yml", preparation_seconds=30)
    chain.agent = powercell
    chain.peer.history[1] = {
        "id": 1234,
        "repository": {"id": 42},
        "head_repository": {"id": 42},
        "head_branch": "main.yml",
        "event": "push",
        "run_attempt": 1,
        "path": path,
        "status": "in_progress",
        "workflow_id": 74 if workflow_file else None,
    }
    chain.peer.workflow_paths[74] = f".github/workflows/{workflow_file}"
    job = queued_job(chain)
    if workflow_file == "ci.yml@main.yml":
        assert (await prepare_job(chain, job)).workflow_path == path
    else:
        await chain.webhook("workflow_job", "queued", job)
        await chain.pump()
        row = await chain.state("job:700")
        assert row.reason == "workflow_identity_changed" and row.isolate_id is None


@pytest.mark.parametrize("interrupted", ["cancelled", "disabled", "expired"])
async def test_webhook_admission_stops_on_cancellation_revocation_or_deadline(
    chain, powercell, interrupted
):
    """A late verification response cannot allocate a Mac for a retired receipt."""
    await chain.bind()
    job = queued_job(chain)

    async def interrupt():
        chain.peer.run_callback = None
        if interrupted == "cancelled":
            await chain.webhook("workflow_job", "completed", {**job, "conclusion": "cancelled"})
        else:
            response = await chain.api.delete(f"/v1/github/routes/{chain.route['id']}")
            assert response.status_code == 204, response.text

    await chain.webhook("workflow_job", "queued", job)
    if interrupted == "expired":
        await chain.pump(seconds=301)
    else:
        chain.agent = powercell
        chain.peer.run_callback = interrupt
        await chain.pump()
    row = await chain.state("job:700")
    reason = {
        "cancelled": "github_cancelled",
        "disabled": "authorization_revoked",
        "expired": "preparation_timeout",
    }[interrupted]
    assert row.reason == reason
    assert row.isolate_id is None and chain.peer.jit_count == 0


@pytest.mark.parametrize("override", [False, True])
async def test_preparation_budget_runs_during_initial_provider_outage(chain, powercell, override):
    """Count GitHub verification against the applicable preparation budget from receipt time."""
    path = ".github/workflows/ci.yml"
    await chain.bind(
        preparation_seconds=30 if override else 10,
        workflow_profiles={path: {"preparation_seconds": 10}} if override else {},
    )
    chain.agent = powercell
    job = queued_job(chain)
    chain.peer.failures[("GET", "/repos/test-org/repo/actions/runs/1234/attempts/1")] = 503
    await chain.webhook("workflow_job", "queued", job)
    receipt = await chain.state("job:700")
    assert receipt.deadline - receipt.created_at == timedelta(seconds=10)
    await chain.pump()
    assert (await chain.state("job:700")).status == "preparing"
    await chain.pump(9)
    failed = await chain.state("job:700")
    assert failed.status == "failed" and failed.reason == "preparation_timeout"
    assert failed.isolate_id is None and chain.peer.jit_count == 0


@pytest.mark.parametrize("job_finished", ["before_cleanup", "via_rest", "never", "after_cleanup"])
async def test_runner_exit_before_start_event_reconciles_and_releases_capacity(
    chain, powercell, job_finished
):
    """Release capacity while checking if the registered runner handled a fast job."""
    from throng_api.models import Isolate

    await chain.bind(preparation_seconds=45)
    chain.agent = powercell
    job = queued_job(chain)
    selected = await prepare_job(chain, job)
    outcome = dict(
        status="completed",
        conclusion="success",
        runner_id=selected.runner_id,
        runner_name=chain.peer.label,
    )
    if job_finished == "before_cleanup":
        job.update(outcome)
    task = next(task for task in chain.tasks if task["kind"] == "run")
    result = await powercell.client.post(
        f"/agent/v1/tasks/{task['id']}/complete", json={"returncode": 0}
    )
    assert result.status_code == 200, result.text
    if job_finished == "via_rest":
        await chain.webhook(
            "workflow_job",
            "in_progress",
            {
                **job,
                "status": "in_progress",
                "runner_id": selected.runner_id + 1,
                "runner_name": chain.peer.label,
            },
        )
    if job_finished != "before_cleanup":
        await chain.pump()
        chain.agent = None
        await chain.pump(65)
        pending = await chain.state("job:700")
        reason = "github_outcome_pending" if job_finished == "via_rest" else "runner_exited"
        assert pending.reason == reason and pending.cleaned_at is None
        assert pending.started_at is None and not chain.peer.registered
        async with chain.app.state.db.read() as session:
            assert not (await session.get(Isolate, selected.isolate_id)).reserved
        if job_finished == "via_rest":
            job.update(outcome)
            await chain.pump(31)
        else:
            await chain.pump(241)
    await chain.drain("job:700")
    completed = await chain.state("job:700")
    known = job_finished in {"before_cleanup", "via_rest"}
    assert completed.reason == ("github_success" if known else "github_outcome_unavailable")
    assert bool(completed.started_at) == known
    if job_finished == "after_cleanup":
        await chain.webhook("workflow_job", "completed", {**job, **outcome})
        updated = await chain.state("job:700")
        assert updated.reason == "github_success" and updated.started_at is not None
        assert (
            updated.finished_at == completed.finished_at
            and updated.cleaned_at == completed.cleaned_at
        )


@pytest.mark.parametrize(
    ("confirmed", "timely", "first"),
    [
        (True, True, "controller"),
        (True, False, "controller"),
        (True, False, "webhook"),
        (False, True, "controller"),
        (False, True, "webhook"),
    ],
)
async def test_agent_completion_before_cutoff_survives_a_delayed_controller(
    chain, powercell, confirmed, timely, first
):
    """Use the accepted receipt time when the controller next runs after expiry."""
    await chain.bind(preparation_seconds=45, timeout_seconds=60)
    chain.agent = powercell
    job = queued_job(chain)
    selected = await (start_job if confirmed else prepare_job)(chain, job)
    reservation = await chain.state("job:700")
    cutoff = reservation.expires_at
    until_cutoff = int((cutoff - chain.clock.now).total_seconds())
    await chain.pump(until_cutoff - 1)
    if not timely:
        chain.clock.now += timedelta(seconds=1)
    receipt_at = chain.clock.now
    task = next(task for task in chain.tasks if task["kind"] == "run")
    receipt = await powercell.client.post(
        f"/agent/v1/tasks/{task['id']}/complete", json={"returncode": 0}
    )
    assert receipt.status_code == 200, receipt.text

    for _ in range(1 if confirmed else 16):
        chain.clock.now += timedelta(seconds=2)
        assert (await powercell.client.post("/agent/v1/heartbeat")).status_code == 200
    if first == "controller":
        await local_tick(chain.app)
        exited = await chain.state("job:700")
        if timely:
            assert exited.reason == "runner_exited" and exited.finished_at == receipt_at
    job.update(
        status="completed",
        conclusion="success",
        runner_id=selected.runner_id,
        runner_name=chain.peer.label,
        started_at=(reservation.started_at or receipt_at).isoformat(),
        completed_at=receipt_at.isoformat(),
    )
    await chain.webhook("workflow_job", "completed", job)
    if first == "webhook":
        await local_tick(chain.app)
    completed = await chain.state("job:700")
    assert completed.reason == ("github_success" if timely else "runner_timeout")
    if timely:
        assert completed.finished_at == receipt_at


@pytest.mark.parametrize(
    ("resolved_by", "duration"),
    [
        ("start", 75),
        ("completion", 75),
        ("after_completion", 75),
        ("after_completion", 60),
        ("cleanup_poll", 75),
        ("after_timeout", 75),
    ],
)
async def test_exact_github_start_tightens_an_estimated_execution_deadline(
    chain, powercell, resolved_by, duration
):
    """A delayed timestamp can refine the local start used while GitHub omitted it."""
    await chain.bind(preparation_seconds=45, timeout_seconds=65)
    chain.agent = powercell
    job = queued_job(chain)
    selected = await prepare_job(chain, job)
    started_at = chain.clock.now
    await chain.pump(20)
    job.update(status="in_progress", runner_id=selected.runner_id, runner_name=chain.peer.label)
    await chain.webhook("workflow_job", "in_progress", job)
    assert (await chain.state("job:700")).started_at == chain.clock.now

    exact_start = {**job, "started_at": started_at.isoformat()}
    completed_at = started_at + timedelta(seconds=duration)
    if resolved_by == "start":
        await chain.webhook("workflow_job", "in_progress", exact_start)
        assert (await chain.state("job:700")).expires_at == started_at + timedelta(seconds=65)
    await chain.pump(65 if resolved_by == "after_timeout" else duration - 20)
    if resolved_by == "after_timeout":
        assert (await chain.state("job:700")).reason == "runner_timeout"
        await chain.webhook("workflow_job", "in_progress", exact_start)
        refined = await chain.state("job:700")
        assert refined.finished_at == refined.expires_at == started_at + timedelta(seconds=65)
    partial = resolved_by in {"after_completion", "cleanup_poll"}
    job.update(
        status="completed",
        conclusion="success",
        started_at=None if partial else started_at.isoformat(),
        completed_at=completed_at.isoformat(),
    )
    await chain.webhook("workflow_job", "completed", job)
    if partial:
        assert (await chain.state("job:700")).reason == "github_success"
        if resolved_by == "cleanup_poll":
            await chain.pump(61)
            waiting = await chain.state("job:700")
            assert not waiting.runner_cleanup_pending and waiting.cleaned_at is None
            chain.clock.now = max(chain.clock.now, waiting.next_check)
            job["started_at"] = started_at.isoformat()
            assert await run_once(chain.app, phase="cleanup")
        else:
            await chain.webhook("workflow_job", "in_progress", exact_start)
    state = await chain.state("job:700")
    deadline = started_at + timedelta(seconds=65)
    assert state.reason == ("runner_timeout" if completed_at >= deadline else "github_success")
    assert state.started_at == started_at and state.expires_at == deadline
    assert state.finished_at == min(completed_at, deadline)


@pytest.mark.parametrize(
    ("first_timestamp", "delivery", "after_cleanup"),
    [
        (None, "poll", False),
        (None, "webhook", False),
        ("start", "webhook", False),
        ("finish", "webhook", False),
        ("start", "poll", False),
        ("start", "poll", True),
        ("finish", "poll", True),
    ],
)
async def test_exact_timing_can_follow_a_completion_without_timestamps(
    chain, powercell, first_timestamp, delivery, after_cleanup
):
    """Only compare the duration of a recorded result once both timestamps are known."""
    await chain.bind(preparation_seconds=45, timeout_seconds=60)
    chain.agent = powercell
    job = queued_job(chain)
    selected = await prepare_job(chain, job)
    started_at = chain.clock.now
    await chain.pump(15)
    job.update(status="in_progress", runner_id=selected.runner_id, runner_name=chain.peer.label)
    await chain.webhook("workflow_job", "in_progress", job)
    await chain.pump(50)
    completed_at = chain.clock.now
    job.update(status="completed", conclusion="success")
    await chain.webhook("workflow_job", "completed", job)
    assert (await chain.state("job:700")).reason == "github_success"
    if after_cleanup:
        await chain.drain("job:700")

    start = {**job, "status": "in_progress", "started_at": started_at.isoformat()}
    if first_timestamp == "start":
        await chain.webhook("workflow_job", "in_progress", start)
        partial = await chain.state("job:700")
        assert partial.reason == "github_success" and partial.started_at == started_at
    job["completed_at"] = completed_at.isoformat()
    if first_timestamp == "finish":
        await chain.webhook("workflow_job", "completed", job)
        assert (await chain.state("job:700")).reason == "github_success"
    job["started_at"] = started_at.isoformat()
    if delivery == "poll":
        assert await run_once(chain.app, phase="cleanup")
    elif first_timestamp == "finish":
        await chain.webhook("workflow_job", "in_progress", start)
    else:
        await chain.webhook("workflow_job", "completed", job)
    final = await chain.state("job:700")
    assert final.reason == "runner_timeout" and final.started_at == started_at
    assert final.finished_at == started_at + timedelta(seconds=60)


@pytest.mark.parametrize(
    ("first", "on_time", "reported_runner"),
    [
        ("controller", True, "exact"),
        ("controller", False, "exact"),
        ("aggregate", True, "exact"),
        ("poll", True, "exact"),
        ("controller", True, "unknown"),
        ("webhook", True, "unknown"),
        ("controller", False, "unknown"),
        ("controller", True, "conflicting"),
    ],
)
async def test_exact_github_completion_can_resolve_execution_timeout(
    chain, powercell, first, on_time, reported_runner
):
    """Apply the same execution cutoff when an exact completion reaches us late."""
    await chain.bind(preparation_seconds=45, timeout_seconds=60)
    chain.agent = powercell
    job = queued_job(chain)
    await start_job(chain, job)
    running = await chain.state("job:700")
    await chain.pump(59)
    completed_at = chain.clock.now if on_time else running.expires_at
    chain.clock.now += timedelta(seconds=2)
    if first == "aggregate":
        await chain.webhook(
            "workflow_run",
            "completed",
            {"id": 1234, "run_attempt": 1, "conclusion": "success"},
        )
    elif first != "webhook":
        await local_tick(chain.app)
    if first != "webhook":
        assert (await chain.state("job:700")).reason == "runner_timeout"

    job.update(status="completed", conclusion="success", completed_at=completed_at.isoformat())
    if reported_runner == "unknown":
        job.update(runner_id=None, runner_name=None)
    elif reported_runner == "conflicting":
        job["runner_id"] += 1
    if first == "poll":
        assert await run_once(chain.app, phase="cleanup")
    else:
        await chain.webhook("workflow_job", "completed", job)
    outcome = await chain.state("job:700")
    timely = on_time and reported_runner != "conflicting"
    assert outcome.reason == ("github_success" if timely else "runner_timeout")
    assert outcome.finished_at == (completed_at if timely else running.expires_at)
    assert outcome.started_at == running.started_at


@pytest.mark.parametrize(
    ("first", "duration", "conclusion"),
    [
        ("start", 65, "success"),
        ("completion", 65, "success"),
        ("completion", 55, "success"),
        ("archive", 65, "success"),
        ("partial_start", 65, "success"),
        ("partial_start", 55, "success"),
        ("partial_start", 65, "failure"),
        ("partial_start", 55, "failure"),
        ("partial_completion", 65, "cancelled"),
        ("partial_completion", 55, "cancelled"),
    ],
)
async def test_execution_budget_applies_when_completion_is_first_exact_event(
    chain, powercell, first, duration, conclusion
):
    """The original workflow's timeout applies regardless of the first exact event."""
    path = ".github/workflows/ci.yml"
    await chain.bind(
        preparation_seconds=45,
        timeout_seconds=600,
        workflow_profiles={path: {"timeout_seconds": 60}},
    )
    chain.agent = powercell
    job = queued_job(chain)
    selected = await prepare_job(chain, job)
    started_at = selected.expires_at - timedelta(seconds=40)
    completed_at = started_at + timedelta(seconds=duration)
    await chain.pump(300)
    exact = dict(
        runner_id=selected.runner_id,
        runner_name=chain.peer.label,
        started_at=started_at.isoformat(),
    )
    if first == "start":
        await chain.webhook(
            "workflow_job", "in_progress", {**job, **exact, "status": "in_progress"}
        )
        assert (await chain.state("job:700")).started_at == started_at
    await chain.pump(int((completed_at - chain.clock.now).total_seconds()))
    if first == "archive":
        await chain.webhook(
            "workflow_run",
            "completed",
            {"id": 1234, "run_attempt": 1, "conclusion": "success"},
        )
        await chain.pump(301)
        await chain.drain("job:700")
        changed = await chain.api.patch(
            f"/v1/github/routes/{chain.route['id']}",
            json={"revision": 1, "configuration": policy(timeout_seconds=600)},
        )
        assert changed.status_code == 200, changed.text
    job.update(status="completed", conclusion=conclusion, completed_at=completed_at.isoformat())
    if first.startswith("partial"):
        if duration < 60:
            chain.clock.now += timedelta(seconds=10)
        await chain.webhook("workflow_job", "completed", job)
        pending = await chain.state("job:700")
        expected = "github_outcome_pending" if conclusion == "success" else f"github_{conclusion}"
        assert pending.reason == expected and pending.github_completed_at == completed_at
        action = "in_progress" if first == "partial_start" else "completed"
        await chain.webhook(
            "workflow_job",
            action,
            {**job, **exact, "status": action, "completed_at": None},
        )
    else:
        job.update(exact)
        await chain.webhook("workflow_job", "completed", job)
    result = await chain.state("job:700")
    assert result.reason == ("runner_timeout" if duration > 60 else f"github_{conclusion}")
    assert result.started_at == started_at
    assert result.finished_at == min(completed_at, started_at + timedelta(seconds=60))


@pytest.mark.parametrize(("conclusion", "duration"), [("failure", 25), ("cancelled", 75)])
@pytest.mark.parametrize("finish_before_start", [False, True])
async def test_late_start_preserves_a_result_without_a_finish_time(
    chain, powercell, conclusion, duration, finish_before_start
):
    """A known conclusion can be refined as each exact timestamp arrives."""
    await chain.bind(preparation_seconds=45, timeout_seconds=60)
    chain.agent = powercell
    job = queued_job(chain)
    selected = await prepare_job(chain, job)
    started_at = chain.clock.now
    start = {
        **job,
        "status": "in_progress",
        "started_at": started_at.isoformat(),
        "runner_id": selected.runner_id,
        "runner_name": chain.peer.label,
    }
    await chain.pump(90)
    job.update(
        status="completed",
        conclusion=conclusion,
        started_at=started_at.isoformat(),
        completed_at=None,
    )
    await chain.pump(5)
    partial = await chain.state("job:700")
    assert partial.reason == f"github_{conclusion}" and partial.started_at is None

    completed_at = started_at + timedelta(seconds=duration)
    if finish_before_start:
        job["completed_at"] = completed_at.isoformat()
        assert await run_once(chain.app, phase="cleanup")
        waiting = await chain.state("job:700")
        assert waiting.reason == partial.reason and waiting.github_completed_at == completed_at

    await chain.webhook("workflow_job", "in_progress", start)
    assigned = await chain.state("job:700")
    deadline = started_at + timedelta(seconds=60)
    assert assigned.started_at == started_at and assigned.expires_at == deadline
    assert assigned.github_outcome_deadline == partial.github_outcome_deadline
    if not finish_before_start:
        assert assigned.reason == partial.reason and assigned.github_completed_at is None
        job["completed_at"] = completed_at.isoformat()
        assert await run_once(chain.app, phase="cleanup")
    final = await chain.state("job:700")
    assert final.reason == (partial.reason if duration < 60 else "runner_timeout")
    assert final.finished_at == min(completed_at, deadline) and chain.peer.jit_count == 1


@pytest.mark.parametrize(
    ("job_count", "budget", "ready_after"), [(2, 45, 0), (12, 10, 0), (12, 10, 6)]
)
async def test_queued_matrix_jobs_respect_binding_parallelism(
    chain, powercell, job_count, budget, ready_after
):
    """A burst of receipts cannot crowd out the one job with a reserved VM."""
    await chain.bind(preparation_seconds=budget)
    jobs = range(700, 700 + job_count)
    for index, job_id in enumerate(jobs):
        await chain.webhook("workflow_job", "queued", queued_job(chain, job_id, index))
    for tick in range(15):
        if tick == ready_after:
            chain.agent = powercell
        await chain.pump(1)
        rows = [await chain.state(f"job:{job_id}") for job_id in jobs]
        if all(row.status != "preparing" for row in rows):
            break
    rejected = [row for row in rows if row.status == "failed"]
    assert sum(row.status == "selected" for row in rows) == 1 and len(rejected) == job_count - 1
    assert any(row.reason == "concurrency_limit" for row in rejected)
    assert all(row.isolate_id is None for row in rejected)
    assert chain.peer.jit_count == 1


async def test_controller_handles_a_queued_matrix_within_the_preparation_budget(chain, powercell):
    """Use the real controller loop for a burst that fits on one Mac."""
    await chain.bind(
        max_parallel=10,
        preparation_seconds=10,
        cpu_millis=200,
        memory_bytes=1024**3,
        disk_bytes=1024**3,
    )
    chain.agent = powercell
    jobs = range(700, 708)
    for index, job_id in enumerate(jobs):
        await chain.webhook("workflow_job", "queued", queued_job(chain, job_id, index))

    class StopAtIdleWait(asyncio.Event):
        waiting = 0

        async def wait(self):
            self.waiting += 1
            try:
                if self.waiting == len(RECONCILE_PHASES):
                    self.set()
                return await super().wait()
            finally:
                self.waiting -= 1

    async def reconcile_until_idle(app):
        async with asyncio.timeout(30):
            await run_ci_controller(app, StopAtIdleWait())

    for _ in range(10):
        await chain.pump(1, reconcile_ci=reconcile_until_idle)
    rows = [await chain.state(f"job:{job_id}") for job_id in jobs]
    outcomes = [(row.status, row.reason) for row in rows]
    assert outcomes == [("selected", None)] * len(jobs)
    assert chain.peer.jit_count == len(jobs)


@pytest.mark.parametrize("slow_webhooks", [0, 1, 2], ids=["batch", "slow-read", "parallel-reads"])
async def test_queued_webhooks_leave_time_to_check_a_prepared_oidc_runner(
    chain, powercell, monkeypatch, slow_webhooks
):
    """Check a ready VM before its startup deadline amid queued webhook work."""
    webhook_route = await chain.bind(preparation_seconds=90, cpu_millis=2000)
    response = await chain.api.post(
        "/v1/github/routes",
        json={
            "installation_id": 456,
            "repository_id": 42,
            "workflow_path": ".github/workflows/ci.yml",
            "job_key": "legacy",
            "cpu_millis": 2000,
            "memory_bytes": 2 * 1024**3,
            "disk_bytes": 4 * 1024**3,
            "preparation_seconds": 10,
            "timeout_seconds": 60,
        },
    )
    assert response.status_code == 201, response.text
    queued = [queued_job(chain, 700 + index, index) for index in range(slow_webhooks or 12)]
    if not slow_webhooks:
        for job in queued:
            await chain.webhook("workflow_job", "queued", job)
    chain.route = response.json()
    chain.agent = powercell
    chain.clock.now += timedelta(seconds=1)
    response = await reserve(chain.client, chain.route, chain.peer)
    assert response.status_code == 200 and response.json()["status"] == "preparing"
    await chain.pump(1)
    prepared = await chain.state()
    assert prepared.runner_id is not None and chain.peer.online

    if slow_webhooks:
        for job in queued:
            await chain.webhook("workflow_job", "queued", job)
        entered, released, readiness_checked, parked = (asyncio.Event() for _ in range(4))
        client = chain.github.service.client
        original = client._transport
        reads_started = 0

        class ObserveWorkerIdle(asyncio.Event):
            async def wait(self):
                parked.set()
                return await super().wait()

        async def observe_readiness(request):
            response = await original.handle_async_request(request)
            if request.method == "GET" and request.url.path.endswith("/actions/runners/55"):
                readiness_checked.set()
            return response

        async def delayed_read():
            nonlocal reads_started
            reads_started += 1
            entered.set()
            if reads_started == slow_webhooks:
                parked.set()
            await released.wait()

        chain.on_job_read = delayed_read
        monkeypatch.setattr(client, "_transport", httpx.MockTransport(observe_readiness))
        stop = ObserveWorkerIdle()
        controller = asyncio.create_task(run_ci_controller(chain.app, stop))
        try:
            async with asyncio.timeout(5):
                await entered.wait()
                await parked.wait()
                chain.clock.now = prepared.next_check
                await readiness_checked.wait()
        finally:
            stop.set()
            released.set()
            await controller
    else:
        for _ in range(9):
            await chain.pump(1)
            if (await chain.state()).status != "preparing":
                break
    state = await chain.state()
    assert state.status == "ready", state.reason
    assert chain.peer.jit_count == 1
    receipts = await chain.api.get(f"/v1/github/routes/{webhook_route['id']}/runs")
    assert receipts.status_code == 200 and any(
        row["reason"] == "no_capacity" for row in receipts.json()
    )


async def test_slow_allocated_webhook_jobs_leave_a_worker_for_legacy_jit(
    chain, powercell, monkeypatch
):
    """Keep OIDC preparation available while both webhook runner checks are in flight."""
    await chain.bind(
        cpu_millis=200,
        memory_bytes=1024**3,
        disk_bytes=1024**3,
        preparation_seconds=10,
        max_parallel=3,
    )
    chain.agent = powercell
    await prepare_job(chain, queued_job(chain))
    await prepare_job(chain, queued_job(chain, 701, 1))
    entered, release, stop, persisted = (asyncio.Event() for _ in range(4))
    reads = 0
    registered = False
    client = chain.github.service.client
    original = client._transport

    async def watch_registration(request):
        nonlocal registered
        response = await original.handle_async_request(request)
        if request.url.path.endswith("/generate-jitconfig"):
            registered = True
        elif (
            registered and request.method == "DELETE" and request.url.path == "/installation/token"
        ):
            persisted.set()
        return response

    async def delay_webhook_check():
        nonlocal reads
        reads += 1
        if reads == 2:
            entered.set()
        await release.wait()

    async def independent_controller(_):
        await asyncio.sleep(0)

    chain.on_job_read = delay_webhook_check
    monkeypatch.setattr(client, "_transport", httpx.MockTransport(watch_registration))
    chain.clock.now += timedelta(seconds=5)
    controller = asyncio.create_task(run_ci_controller(chain.app, stop))
    try:
        async with asyncio.timeout(7):
            await entered.wait()
            response = await reserve(chain.client, chain.route, chain.peer)
            assert response.status_code == 200 and response.json()["status"] == "preparing"
            await chain.pump(1, reconcile_ci=independent_controller)
            await persisted.wait()
        oidc = await chain.state()
        assert oidc.command_id and chain.peer.jit_count == 3 and chain.clock.now < oidc.deadline
    finally:
        stop.set()
        release.set()
        await controller


@pytest.mark.parametrize(
    "case",
    [
        "capacity",
        "owner_limit",
        "different_attempt",
        "delayed_capacity",
        "delayed_parallelism",
        "delayed_stale_webhook",
        "delayed_oidc_capacity",
        "delayed_oidc_parallelism",
        "delayed_stale_oidc",
        "delayed_oidc_wrong_runner",
    ],
)
async def test_job_can_use_a_vm_slot_being_released_by_its_workflow(
    chain, powercell, monkeypatch, case
):
    """Account for asynchronous VM destruction between jobs linked by needs."""
    if case == "owner_limit":
        monkeypatch.setattr(chain.app.state.settings, "max_owner_isolates", 1)
    await chain.bind(
        cpu_millis=2000,
        preparation_seconds=45,
        max_parallel=2 if case in {"delayed_capacity", "delayed_oidc_capacity"} else 1,
    )
    chain.agent = powercell
    legacy = "oidc" in case
    first_instance = "default" if legacy else "job:700"
    if legacy:
        await chain.start_job(await chain.bootstrap())
        first = chain.job
        chain.jobs[chain.attempt] = first
    else:
        first = queued_job(chain)
        await start_job(chain, first)
    if case.startswith("delayed"):
        await chain.pump(0)
        assert (await chain.state(first_instance)).next_check > chain.clock.now
    example = await chain.api.get(
        f"/v1/github/routes/{chain.route['id']}/workflow?job_key=next_job"
    )
    assert example.status_code == 200, example.text
    label = re.search(r"format\('([^']+)'", example.json()["yaml"])[1]
    completion = {**first, "status": "completed", "conclusion": "success"}
    if "stale" not in case:
        first.update(completion)
    if case == "delayed_oidc_wrong_runner":
        first["runner_name"] = "a-different-runner"
    if not case.startswith("delayed"):
        await chain.webhook("workflow_job", "completed", first)
    if case == "different_attempt":
        chain.attempt = chain.peer.run_attempt = 2
    second = queued_job(chain, 701)
    second["labels"] = [label.format(1234, chain.attempt, 0)]
    await chain.webhook("workflow_job", "queued", second)

    # Hold the agent poll while both the terminal and queued records are reconciled.
    chain.agent = None
    await chain.pump(0)
    await chain.pump(0)
    pending = await chain.state("job:701")
    if case == "different_attempt":
        assert (pending.status, pending.reason) == ("failed", "no_capacity")
        return
    if case == "delayed_oidc_wrong_runner":
        chain.clock.now = pending.deadline
        await chain.pump(0)
        pending = await chain.state("job:701")
        assert (pending.status, pending.reason) == ("failed", "concurrency_limit")
        assert (await chain.state(first_instance)).reason != "github_success"
        return
    assert pending.status == "preparing" and pending.isolate_id is None
    if "stale" in case:
        for _ in range(3):
            await chain.pump(5)
            assert (await chain.state("job:701")).status == "preparing"
        assert (await chain.state(first_instance)).status == "running"
        first.update(completion)
        if legacy:
            await chain.webhook("workflow_job", "completed", first)
    if "stale" not in case:
        assert (await chain.state(first_instance)).reason == "github_success"

    chain.agent = powercell
    await chain.pump(5)
    for _ in range(8):
        await chain.pump(2)
        selected = await chain.state("job:701")
        if selected.status == "selected":
            break
    assert selected.status == "selected" and selected.isolate_id is not None, selected.reason
    assert (await chain.state(first_instance)).reason == "github_success"


@pytest.mark.parametrize("completed_webhook", [True, False])
async def test_published_oidc_router_can_follow_a_webhook_job(chain, powercell, completed_webhook):
    """Let the saved bootstrap wait for a completed webhook predecessor's VM."""
    await chain.bind(cpu_millis=2000, preparation_seconds=45, max_parallel=1)
    chain.agent = powercell
    job = queued_job(chain)
    await start_job(chain, job)
    job.update(status="completed", conclusion="success")
    if completed_webhook:
        await chain.webhook("workflow_job", "completed", job)
    chain.agent = None
    response = await reserve(chain.client, chain.route, chain.peer, "without-wait")
    assert response.status_code == 200, response.text
    assert response.json()["reason"] == (
        "no_capacity" if completed_webhook else "concurrency_limit"
    )

    async def resume_agent():
        if await chain.state("legacy-successor") is not None:
            chain.agent = powercell

    chain.on_pump = resume_agent
    # The bootstrap still enforces its original preparation deadline on the simulated clock.
    assert "runs_on" in await chain.bootstrap("legacy-successor", watchdog=60)
    assert (await chain.state("job:700")).reason == "github_success"
    assert (await chain.state("legacy-successor")).status == "selected"


@pytest.mark.parametrize("transition", ["stale", "released", "cancelled", "unavailable_read"])
async def test_unallocated_oidc_successor_uses_its_own_admission_worker(
    chain, powercell, monkeypatch, transition
):
    """Recover a waiting OIDC reservation independently or cancel it without cleanup work."""
    await chain.bind(cpu_millis=2000, preparation_seconds=45, max_parallel=1)
    chain.agent = powercell
    job = queued_job(chain)
    await start_job(chain, job)
    completion = {**job, "status": "completed", "conclusion": "success"}
    if transition in {"released", "cancelled"}:
        job.update(completion)
        await chain.webhook("workflow_job", "completed", job)
    path = f"/v1/github/ci/routes/{chain.route['id']}"
    identity = {"Authorization": "Bearer " + chain.peer.token()}
    payload = {"instance": "legacy-successor"}
    result = await chain.client.post(
        path + "/reserve?wait_seconds=0.03", headers=identity, json=payload
    )
    assert result.status_code == 200 and result.json()["status"] == "preparing"
    pending = await chain.state("legacy-successor")
    assert pending.isolate_id is None
    assert not await run_once(chain.app, phase="legacy_runner")

    if transition == "cancelled":
        response = await chain.client.post(path + "/cancel", headers=identity, json=payload)
        assert response.status_code == 200 and response.json()["reason"] == "bootstrap_cancelled"
        assert (await chain.state("legacy-successor")).cleaned_at is not None
        await chain.drain("job:700")
        repeated = await chain.client.post(path + "/reserve", headers=identity, json=payload)
        assert repeated.json() == response.json() and chain.peer.jit_count == 1
        edited = await chain.api.patch(
            f"/v1/github/routes/{chain.route['id']}",
            json={"revision": 1, "configuration": policy(cpu_millis=1200)},
        )
        assert edited.status_code == 200, edited.text
        return

    if transition == "stale":
        for _ in range(3):
            assert await run_once(chain.app, phase="legacy_admission")
            assert (await chain.state("legacy-successor")).status == "preparing"
            chain.clock.now += timedelta(seconds=5)
        job.update(completion)
        await chain.webhook("workflow_job", "completed", job)
    elif transition == "unavailable_read":
        client = chain.github.service.client
        original = client._transport

        async def finish_during_failed_read(request):
            if request.url.path.endswith("/attempts/1/jobs"):
                job.update(completion)
                await chain.webhook("workflow_job", "completed", job)
                await local_tick(chain.app)
                await chain.deliver_tasks()
                return httpx.Response(503)
            return await original.handle_async_request(request)

        monkeypatch.setattr(client, "_transport", httpx.MockTransport(finish_during_failed_read))

    async def cleanup_only(app):
        # The shared worker schedules VM teardown before the cleanup worker runs.
        await local_tick(app)
        await run_once(app, phase="cleanup")

    await chain.pump(0, reconcile_ci=cleanup_only)
    assert await run_once(chain.app, phase="legacy_admission")
    admitted = await chain.state("legacy-successor")
    assert admitted.isolate_id is not None and chain.clock.now < admitted.deadline


async def queue_capacity_successor(chain, pipeline):
    """Queue a dependent job backed by the same repository binding and attempt."""
    if pipeline == "oidc":
        instance = "legacy-successor"
        response = await chain.client.post(
            f"/v1/github/ci/routes/{chain.route['id']}/reserve?wait_seconds=0.03",
            headers={"Authorization": "Bearer " + chain.peer.token()},
            json={"instance": instance},
        )
        assert response.status_code == 200 and response.json()["status"] == "preparing"
        return instance, "legacy_admission", "legacy_runner"

    example = await chain.api.get(
        f"/v1/github/routes/{chain.route['id']}/workflow?job_key=next_job"
    )
    assert example.status_code == 200, example.text
    label = re.search(r"format\('([^']+)'", example.json()["yaml"])[1]
    successor = queued_job(chain, 701)
    successor["labels"] = [label.format(1234, chain.attempt, 0)]
    await chain.webhook("workflow_job", "queued", successor)
    return "job:701", "admission", "runner"


@pytest.mark.parametrize("pipeline", ["oidc", "webhook"])
@pytest.mark.parametrize("release_delay", [2, 5, 6])
async def test_released_vm_wake_survives_an_inflight_provider_failure(
    chain, powercell, monkeypatch, pipeline, release_delay
):
    """An admission failure must keep the earlier wake from a confirmed VM release."""
    await chain.bind(cpu_millis=2000, preparation_seconds=10, max_parallel=1)
    chain.agent = powercell
    predecessor = queued_job(chain)
    await start_job(chain, predecessor)
    instance, admission, runner = await queue_capacity_successor(chain, pipeline)
    waiting = await chain.state(instance)
    assert waiting.isolate_id is None
    client = chain.github.service.client
    original = client._transport
    released = False

    async def fail_after_release(request):
        nonlocal released
        if request.url.path.endswith("/attempts/1") and not released:
            chain.clock.now += timedelta(seconds=release_delay)
            predecessor.update(status="completed", conclusion="success")
            await chain.webhook("workflow_job", "completed", predecessor)
            await local_tick(chain.app)
            await chain.deliver_tasks()
            assert (await chain.state(instance)).next_check <= chain.clock.now
            released = True
            return httpx.Response(503)
        return await original.handle_async_request(request)

    monkeypatch.setattr(client, "_transport", httpx.MockTransport(fail_after_release))
    chain.clock.now = waiting.deadline - timedelta(seconds=8)
    assert await run_once(chain.app, phase=admission)
    assert released and await run_once(chain.app, phase=admission)
    await chain.deliver_tasks()
    assert await run_once(chain.app, phase=runner)
    assert chain.peer.jit_count == 2 and chain.clock.now < waiting.deadline


@pytest.mark.parametrize(
    ("pipeline", "revocation"),
    [
        ("oidc", "fast"),
        ("webhook", "fast"),
        ("oidc", "slow"),
        ("webhook", "slow"),
        ("webhook", "missing_attempt"),
        ("oidc", "failed_attempt"),
        ("oidc", "denied_attempt"),
        ("oidc", "metadata"),
        ("webhook", "metadata"),
    ],
)
async def test_released_vm_wakes_same_attempt_successor_before_deadline(
    chain, powercell, monkeypatch, pipeline, revocation
):
    """A destroy receipt makes capacity available between two scheduled admission checks."""
    await chain.bind(cpu_millis=2000, preparation_seconds=10, max_parallel=1)
    chain.agent = powercell
    job = queued_job(chain)
    await start_job(chain, job)
    job.update(status="completed", conclusion="success")
    await chain.webhook("workflow_job", "completed", job)
    instance, admission, runner = await queue_capacity_successor(chain, pipeline)
    assert await run_once(chain.app, phase=admission)
    chain.clock.now += timedelta(seconds=5)
    checking, revoking, release = asyncio.Event(), asyncio.Event(), asyncio.Event()
    client = chain.github.service.client
    original = client._transport

    async def hold_revocation(request):
        if asyncio.current_task() is worker:
            if request.url.path.endswith("/attempts/1"):
                checking.set()
                if revocation == "missing_attempt":
                    return httpx.Response(404)
                if revocation == "failed_attempt":
                    return httpx.Response(503)
                if revocation == "denied_attempt":
                    return httpx.Response(401)
            if request.url.path == "/installation/token" and (
                checking.is_set() or revocation == "metadata"
            ):
                revoking.set()
                await release.wait()
        return await original.handle_async_request(request)

    if revocation != "fast":
        monkeypatch.setattr(client, "_transport", httpx.MockTransport(hold_revocation))
    worker = asyncio.create_task(run_once(chain.app, phase=admission))
    try:
        if revocation != "fast":
            await asyncio.wait_for(revoking.wait(), timeout=5)
            assert checking.is_set()
        else:
            assert await worker
        waiting = await chain.state(instance)
        if revocation == "denied_attempt":
            assert waiting.status == "failed" and waiting.reason == "authorization_revoked"
            assert waiting.lease_nonce is None and waiting.isolate_id is None
            return
        assert waiting.isolate_id is None and waiting.next_check == waiting.deadline
        chain.clock.now += timedelta(seconds=1)
        # Phase workers do not run the shared sweep that schedules the VM destroy.
        await local_tick(chain.app)
        await chain.deliver_tasks()
        assert await run_once(chain.app, phase=admission)
        await chain.deliver_tasks()
        assert await run_once(chain.app, phase=runner)
        assert chain.peer.jit_count == 2 and chain.clock.now < waiting.deadline
    finally:
        release.set()
        assert await worker


@pytest.mark.parametrize(
    ("pipeline", "lookup"),
    [
        ("oidc", "pending"),
        ("webhook", "pending"),
        ("oidc", "timeout"),
        ("oidc", "rate_limit"),
        ("oidc", "revocation_timeout"),
        ("webhook", "revocation_timeout"),
    ],
)
async def test_successor_capacity_is_independent_of_attempt_jobs_read(
    chain, powercell, monkeypatch, pipeline, lookup
):
    """A signed completion and the agent's destruction receipt can free capacity first."""
    await chain.bind(
        cpu_millis=2000,
        preparation_seconds=45 if lookup == "rate_limit" else 10,
        max_parallel=1,
    )
    chain.agent = powercell
    job = queued_job(chain)
    await start_job(chain, job)
    instance, phase, runner_phase = await queue_capacity_successor(chain, pipeline)

    client = chain.github.service.client
    original = client._transport
    reading, interrupted, revoking = asyncio.Event(), asyncio.Event(), asyncio.Event()

    async def slow_attempt_jobs(request):
        if (
            lookup == "revocation_timeout"
            and reading.is_set()
            and request.method == "DELETE"
            and asyncio.current_task() is worker
        ):
            assert request.url.path == "/installation/token"
            revoking.set()
            await asyncio.Future()
        if request.url.path.endswith("/attempts/1/jobs"):
            reading.set()
            if lookup == "rate_limit":
                return httpx.Response(429, headers={"Retry-After": "30"})
            try:
                await asyncio.Future()
            finally:
                interrupted.set()
        return await original.handle_async_request(request)

    monkeypatch.setattr(client, "_transport", httpx.MockTransport(slow_attempt_jobs))
    if lookup == "timeout":
        monkeypatch.setattr(ci_controller, "RECONCILE_LEASE_SECONDS", 2)
    if lookup == "revocation_timeout":
        monkeypatch.setattr(ci_controller, "RECONCILE_LEASE_SECONDS", 3)
    worker = asyncio.create_task(run_once(chain.app, phase=phase))
    try:
        await asyncio.wait_for(reading.wait(), timeout=5)
        if lookup in {"timeout", "rate_limit"}:
            assert await asyncio.wait_for(worker, timeout=4)
            waiting = await chain.state(instance)
            assert waiting.status == "preparing" and waiting.isolate_id is None
            chain.clock.now += timedelta(seconds=5)
        chain.clock.now += timedelta(seconds=2)
        await chain.webhook(
            "workflow_job",
            "completed",
            {**job, "status": "completed", "conclusion": "success"},
        )
        await local_tick(chain.app)
        await chain.deliver_tasks()
        if lookup == "rate_limit":
            assert await run_once(chain.app, phase=phase)
            waiting = await chain.state(instance)
            assert waiting.status == "preparing" and waiting.isolate_id is None
            assert waiting.next_check == waiting.created_at + timedelta(seconds=30)
            chain.clock.now = waiting.next_check
            assert (await powercell.client.post("/agent/v1/heartbeat")).status_code == 200
        if lookup in {"timeout", "rate_limit"}:
            assert await run_once(chain.app, phase=phase)
        else:
            if lookup == "revocation_timeout":
                await asyncio.wait_for(revoking.wait(), timeout=4)
                await chain.deliver_tasks()
                assert not worker.done() and await run_once(chain.app, phase=runner_phase)
                assert chain.peer.jit_count == 2
            assert await asyncio.wait_for(worker, timeout=4)
    finally:
        worker.cancel()
        await asyncio.gather(worker, return_exceptions=True)

    admitted = await chain.state(instance)
    assert admitted.status == "preparing" and admitted.isolate_id is not None
    assert chain.clock.now < admitted.deadline
    if lookup != "revocation_timeout":
        assert admitted.next_check == admitted.created_at
    assert admitted.lease_nonce is None
    assert interrupted.is_set() == (lookup != "rate_limit")


@pytest.mark.parametrize("pipeline", ["oidc", "webhook"])
async def test_queued_webhooks_leave_time_to_confirm_runner_assignment(chain, powercell, pipeline):
    """Keep the last assignment check for both published OIDC and new webhook workflows."""
    await chain.bind(preparation_seconds=90, cpu_millis=2000)
    instance = "default"
    if pipeline == "oidc":
        await ready_runner(chain.client, chain.route, chain.peer, powercell, chain.app, chain.clock)
        chain.agent = powercell
        selected = await chain.state()
    else:
        chain.agent = powercell
        instance = "job:700"
        job = queued_job(chain)
        selected = await prepare_job(chain, job)
    assert selected.status == "selected"
    await chain.pump(290)
    assert (await chain.state(instance)).next_check == selected.expires_at - timedelta(seconds=5)
    for index in range(1, 13):
        await chain.webhook("workflow_job", "queued", queued_job(chain, 700 + index, index))
    await chain.pump(4)
    if pipeline == "oidc":
        chain.peer.busy = True
    else:
        job.update(
            status="in_progress",
            runner_id=selected.runner_id,
            runner_name=chain.peer.label,
        )
    for _ in range(6):
        await chain.pump(1)
        state = await chain.state(instance)
        if state.status != "selected":
            break
    assert state.status == "running", state.reason
    assert state.started_at < selected.expires_at and chain.peer.jit_count == 1


@pytest.mark.parametrize(
    "evidence",
    [
        "in_progress",
        "completed",
        "delayed_projection",
        "late",
        "queued",
        "unavailable",
        "recovered",
    ],
)
async def test_final_assignment_check_uses_github_start_time(chain, powercell, evidence):
    """Recover a timely assignment at the cutoff and release a runner without evidence."""
    await chain.bind(preparation_seconds=45, cpu_millis=2000)
    chain.agent = powercell
    job = queued_job(chain)
    selected = await prepare_job(chain, job)
    await chain.pump(295)
    assert (await chain.state("job:700")).next_check == selected.expires_at
    await chain.pump(4)
    started_at = chain.clock.now
    if evidence in {"in_progress", "completed", "late", "recovered"}:
        job.update(
            status="completed" if evidence == "completed" else "in_progress",
            runner_id=selected.runner_id,
            runner_name=chain.peer.label,
            started_at=(selected.expires_at if evidence == "late" else started_at).isoformat(),
            conclusion="success" if evidence == "completed" else None,
        )
    endpoint = ("GET", "/repos/test-org/repo/actions/jobs/700")
    if evidence in {"unavailable", "recovered"}:
        chain.peer.failures[endpoint] = 503

    await chain.pump(1)
    final = await chain.state("job:700")
    if evidence == "delayed_projection":
        assert final.status == "selected"
        job.update(
            status="in_progress",
            runner_id=selected.runner_id,
            runner_name=chain.peer.label,
            started_at=started_at.isoformat(),
        )
        await chain.pump(5)
        final = await chain.state("job:700")
    elif evidence == "recovered":
        assert final.status == "selected"
        del chain.peer.failures[endpoint]
        await chain.pump(5)
        final = await chain.state("job:700")
    if evidence in {"in_progress", "delayed_projection", "recovered"}:
        assert final.status == "running" and final.started_at == started_at
        assert final.expires_at == started_at + timedelta(seconds=60)
    elif evidence == "completed":
        assert final.reason == "github_success" and final.started_at == started_at
    else:
        assert final.status == "selected"
        await chain.pump(30)
        final = await chain.state("job:700")
        assert (final.status, final.reason, final.started_at) == (
            "timed_out",
            "runner_timeout",
            None,
        )
        await chain.pump(0)
        assert any(task["kind"] == "destroy" for task in chain.tasks)


@pytest.mark.parametrize(
    ("delivery", "observation"),
    [
        ("poll", "timely"),
        ("cleanup", "timely"),
        ("webhook", "timely"),
        ("webhook", "overrun"),
        ("webhook", "late"),
        ("webhook", "old_attempt"),
    ],
)
async def test_assignment_timeout_does_not_hide_exact_completion(
    chain, powercell, delivery, observation
):
    """An exact result can update history after the VM's assignment window closes."""
    await chain.bind(preparation_seconds=45, timeout_seconds=60)
    chain.agent = powercell
    job = queued_job(chain)
    selected = await prepare_job(chain, job)
    cutoff = selected.expires_at
    await chain.pump(324)
    assert chain.clock.now == cutoff + timedelta(seconds=24)
    started_at = {
        "timely": cutoff - timedelta(seconds=5),
        "overrun": cutoff - timedelta(seconds=5),
        "late": cutoff,
        "old_attempt": selected.created_at - timedelta(seconds=1),
    }[observation]
    completed_at = cutoff + timedelta(seconds=60 if observation == "overrun" else 10)

    async def observe_after_grace():
        chain.on_job_read = None
        chain.clock.now = cutoff + timedelta(seconds=31)
        await local_tick(chain.app)
        timed_out = await chain.state("job:700")
        assert timed_out.reason == "runner_timeout" and timed_out.started_at is None
        chain.clock.now = max(chain.clock.now, completed_at)
        job.update(
            status="completed",
            conclusion="success",
            started_at=started_at.isoformat(),
            completed_at=completed_at.isoformat(),
            runner_id=selected.runner_id,
            runner_name=chain.peer.label,
        )

    if delivery == "poll":
        chain.on_job_read = observe_after_grace
        await chain.pump(5)
        assert chain.on_job_read is None
    else:
        await observe_after_grace()
        if delivery == "cleanup":
            assert await run_once(chain.app, phase="cleanup")
        else:
            await chain.webhook("workflow_job", "completed", job)
    result = await chain.state("job:700")
    timely = observation == "timely"
    assert result.reason == ("github_success" if timely else "runner_timeout")
    assert result.started_at == (started_at if observation in {"timely", "overrun"} else None)
    if timely:
        assert result.finished_at == completed_at
    elif observation == "overrun":
        assert result.finished_at == started_at + timedelta(seconds=60)


@pytest.mark.parametrize("delivery", ["webhook", "poll", "before_tick"])
async def test_confirmed_start_after_assignment_timeout_is_saved_for_history(
    chain, powercell, delivery
):
    """Keep a proved start without restarting a timed-out VM or using its old deadline."""
    await chain.bind(preparation_seconds=45, timeout_seconds=60)
    chain.agent = powercell
    job = queued_job(chain)
    selected = await prepare_job(chain, job)
    cutoff = selected.expires_at
    await chain.pump(324)
    chain.clock.now = cutoff + timedelta(seconds=31)
    if delivery != "before_tick":
        await local_tick(chain.app)
    started_at = cutoff - timedelta(seconds=5)
    job.update(
        status="in_progress",
        started_at=started_at.isoformat(),
        runner_id=selected.runner_id,
        runner_name=chain.peer.label,
    )
    if delivery == "poll":
        assert await run_once(chain.app, phase="cleanup")
    else:
        await chain.webhook("workflow_job", "in_progress", job)
    outcome = await chain.state("job:700")
    assert outcome.reason == "runner_timeout" and outcome.started_at == started_at
    assert outcome.expires_at == started_at + timedelta(seconds=60)
    assert chain.peer.jit_count == 1

    job.update(
        status="completed",
        conclusion="success",
        runner_id=None,
        runner_name=None,
        completed_at=(cutoff + timedelta(seconds=10)).isoformat(),
    )
    await chain.webhook("workflow_job", "completed", job)
    outcome = await chain.state("job:700")
    assert outcome.reason == "github_success" and outcome.started_at == started_at


@pytest.mark.parametrize(
    ("delivery", "duration", "conclusion"),
    [("webhook", 15, "success"), ("poll", 15, "failure"), ("webhook", 60, "success")],
)
async def test_late_partial_completion_can_precede_exact_assignment(
    chain, powercell, delivery, duration, conclusion
):
    """Resolve a local timeout once separate completion and runner evidence arrive."""
    await chain.bind(preparation_seconds=45, timeout_seconds=60)
    chain.agent = powercell
    job = queued_job(chain)
    selected = await prepare_job(chain, job)
    cutoff = selected.expires_at
    started_at = cutoff - timedelta(seconds=5)
    completed_at = started_at + timedelta(seconds=duration)
    chain.clock.now = max(cutoff + timedelta(seconds=31), completed_at)
    await local_tick(chain.app)
    timed_out = await chain.state("job:700")
    assert timed_out.reason == "runner_timeout" and timed_out.started_at is None

    start = {
        **job,
        "status": "in_progress",
        "started_at": started_at.isoformat(),
        "runner_id": selected.runner_id,
        "runner_name": chain.peer.label,
    }
    job.update(status="completed", conclusion=conclusion, completed_at=completed_at.isoformat())
    if delivery == "poll":
        assert await run_once(chain.app, phase="cleanup")
    else:
        await chain.webhook("workflow_job", "completed", job)
    pending = await chain.state("job:700")
    assert pending.reason == "runner_timeout" and pending.started_at is None
    assert pending.github_completed_at == completed_at
    await chain.webhook("workflow_job", "in_progress", start)
    final = await chain.state("job:700")
    assert final.reason == (f"github_{conclusion}" if duration < 60 else "runner_timeout")
    assert final.github_started_at == started_at and final.finished_at == completed_at
    assert final.github_outcome_deadline == timed_out.github_outcome_deadline
    assert chain.peer.jit_count == 1


@pytest.mark.parametrize(
    "delivery",
    ["webhook", "poll", "start_then_completion", "after_disconnect", "before_tick"],
)
async def test_github_outcome_survives_agent_disconnect(chain, powercell, delivery):
    """Keep the exact GitHub outcome when the agent's session disappears before delivery."""
    await chain.bind(preparation_seconds=45, timeout_seconds=90)
    chain.agent = powercell
    job = queued_job(chain)
    selected = await prepare_job(chain, job)
    started_at = chain.clock.now
    completed_at = started_at + timedelta(seconds=1)
    chain.agent = None
    chain.clock.now += timedelta(seconds=chain.app.state.settings.agent_lease_seconds + 1)
    await schedule(chain.app, chain.clock)
    if delivery != "before_tick":
        await local_tick(chain.app)
        unavailable = await chain.state("job:700")
        assert unavailable.reason == "isolate_unavailable" and unavailable.started_at is None
        if delivery == "after_disconnect":
            started_at = unavailable.finished_at + timedelta(seconds=5)
            completed_at = started_at + timedelta(seconds=59)
            chain.clock.now = completed_at

    job.update(
        runner_id=selected.runner_id,
        runner_name=chain.peer.label,
        started_at=started_at.isoformat(),
    )
    if delivery in {"start_then_completion", "before_tick"}:
        job["status"] = "in_progress"
        await chain.webhook("workflow_job", "in_progress", job)
        known = await chain.state("job:700")
        assert known.reason == "isolate_unavailable" and known.started_at == started_at
        job.update(runner_id=None, runner_name=None)
    job.update(status="completed", conclusion="success", completed_at=completed_at.isoformat())
    if delivery == "poll":
        assert await run_once(chain.app, phase="cleanup")
    else:
        await chain.webhook("workflow_job", "completed", job)
    outcome = await chain.state("job:700")
    assert (outcome.reason, outcome.started_at, outcome.finished_at) == (
        "github_success",
        started_at,
        completed_at,
    )
    assert outcome.isolate_id == selected.isolate_id and chain.peer.jit_count == 1


@pytest.mark.parametrize(
    ("delivery", "timely"),
    [("webhook", True), ("webhook", False), ("poll", True), ("before_tick", True)],
)
async def test_preparation_timeout_preserves_exact_job_evidence(chain, powercell, delivery, timely):
    """Use the original preparation cutoff while the agent launch notice is missing."""
    await chain.bind(preparation_seconds=20, timeout_seconds=60)
    chain.agent = powercell
    job = queued_job(chain)
    task = await claim_runner_task(chain, job)
    assert (await powercell.client.post(f"/agent/v1/tasks/{task['id']}/ack")).status_code == 200
    preparing = await chain.state("job:700")
    started_at = chain.clock.now if timely else preparing.deadline
    completed_at = started_at + timedelta(seconds=1)
    chain.clock.now = preparing.deadline + timedelta(seconds=ci_controller.ASSIGNMENT_CHECK_SECONDS)
    await schedule(chain.app, chain.clock)
    if delivery == "before_tick":
        await chain.webhook(
            "workflow_job",
            "in_progress",
            {
                **job,
                "status": "in_progress",
                "started_at": started_at.isoformat(),
                "runner_id": preparing.runner_id,
                "runner_name": chain.peer.label,
            },
        )
        assert (await chain.state("job:700")).started_at == started_at
    else:
        await local_tick(chain.app)
    assert (await chain.state("job:700")).reason == "preparation_timeout"

    job.update(
        status="completed",
        conclusion="success",
        started_at=started_at.isoformat(),
        completed_at=completed_at.isoformat(),
        runner_id=preparing.runner_id,
        runner_name=chain.peer.label,
    )
    if delivery == "poll":
        assert await run_once(chain.app, phase="cleanup")
    else:
        await chain.webhook("workflow_job", "completed", job)
    result = await chain.state("job:700")
    assert result.reason == ("github_success" if timely else "preparation_timeout")
    assert result.started_at == (started_at if timely else None)
    assert result.isolate_id == preparing.isolate_id and chain.peer.jit_count == 1


async def test_first_exact_job_check_can_run_after_controller_downtime(chain, powercell):
    """The REST lookup window starts with reconciliation, even when the execution cut off earlier."""
    await chain.bind(preparation_seconds=45, timeout_seconds=60)
    chain.agent = powercell
    job = queued_job(chain)
    await start_job(chain, job)
    running = await chain.state("job:700")
    completed_at = running.expires_at - timedelta(seconds=1)
    job.update(status="completed", conclusion="success", completed_at=completed_at.isoformat())

    chain.clock.now = running.expires_at + timedelta(
        seconds=ci_controller.OUTCOME_LOOKUP_SECONDS + 1
    )
    await local_tick(chain.app)
    assert await run_once(chain.app, phase="cleanup")
    outcome = await chain.state("job:700")
    assert outcome.reason == "github_success" and outcome.finished_at == completed_at
    assert outcome.github_outcome_deadline == chain.clock.now + timedelta(
        seconds=ci_controller.OUTCOME_LOOKUP_SECONDS
    )


async def test_assignment_check_near_deadline_does_not_wait_on_oauth_metadata(
    chain, powercell, monkeypatch
):
    """Use the healthy exact job response while ordinary provider checks are slow."""
    await chain.bind(preparation_seconds=45)
    chain.agent = powercell
    job = queued_job(chain)
    selected = await prepare_job(chain, job)
    await chain.pump(290)
    started_at = selected.expires_at - timedelta(seconds=1)
    client = chain.github.service.client
    original = client._transport

    async def slow_metadata(request):
        path = request.url.path
        if path in {"/repositories/42", "/app/installations/456"} or (
            path.endswith("/access_tokens")
            and json.loads(request.content)["permissions"] == {"metadata": "read"}
        ):
            chain.clock.now += timedelta(seconds=9)
            assert (await powercell.client.post("/agent/v1/heartbeat")).status_code == 200
            await local_tick(chain.app)
        if path.endswith("/actions/jobs/700") and chain.clock.now >= started_at:
            job.update(
                status="in_progress",
                runner_id=selected.runner_id,
                runner_name=chain.peer.label,
                started_at=started_at.isoformat(),
            )
        return await original.handle_async_request(request)

    monkeypatch.setattr(client, "_transport", httpx.MockTransport(slow_metadata))
    await chain.pump(5)
    running = await chain.state("job:700")
    assert running.status == "running" and running.started_at == started_at


@pytest.mark.parametrize("delivery", ["rest", "webhook"])
async def test_last_preparation_check_can_confirm_a_runner_before_its_launch_notice(
    chain, powercell, monkeypatch, delivery
):
    """Use a registered runner's exact assignment before its original preparation cutoff."""
    from throng_api.models import Isolate

    await chain.bind(preparation_seconds=20)
    chain.agent = powercell
    job = queued_job(chain)
    task = await claim_runner_task(chain, job)
    assert (await powercell.client.post(f"/agent/v1/tasks/{task['id']}/ack")).status_code == 200
    issued = await chain.state("job:700")
    assert issued.status == "preparing" and issued.runner_id is not None
    chain.clock.now = started_at = issued.deadline - timedelta(seconds=2)
    job.update(
        status="in_progress",
        runner_id=issued.runner_id,
        runner_name=chain.peer.label,
        started_at=started_at.isoformat(),
    )
    client = chain.github.service.client
    original = client._transport

    async def slow_oauth_metadata(request):
        if (
            request.url.path == "/repositories/42"
            and request.headers.get("authorization") == "Bearer user-token"
        ):
            chain.clock.now += timedelta(seconds=3)
        return await original.handle_async_request(request)

    monkeypatch.setattr(client, "_transport", httpx.MockTransport(slow_oauth_metadata))
    if delivery == "webhook":
        await chain.webhook("workflow_job", "in_progress", job)
    assert await run_once(chain.app, phase="runner")
    await local_tick(chain.app)
    running = await chain.state("job:700")
    assert running.status == "running" and running.started_at == started_at
    async with chain.app.state.db.read() as session:
        assert (await session.get(Isolate, issued.isolate_id)).status == "ready"


@pytest.mark.parametrize("delivery", ["rest", "crossing", "webhook", "late", "unacknowledged"])
async def test_already_accepted_runner_gets_a_last_preparation_check(
    chain, powercell, monkeypatch, delivery
):
    """Confirm a timely assignment across the preparation cutoff without admitting a late start."""
    from throng_api.models import Isolate

    await chain.bind(preparation_seconds=20)
    chain.agent = powercell
    job = queued_job(chain)
    task = await claim_runner_task(chain, job)
    task_path = f"/agent/v1/tasks/{task['id']}"
    if delivery != "unacknowledged":
        assert (await powercell.client.post(task_path + "/ack")).status_code == 200
    issued = await chain.state("job:700")
    chain.clock.now = issued.deadline - timedelta(seconds=6 if delivery == "crossing" else 2)
    assert await run_once(chain.app, phase="runner")
    assert (await chain.state("job:700")).status == "preparing"

    started_at = issued.deadline - timedelta(seconds=0 if delivery == "late" else 1)
    if delivery != "unacknowledged":
        job.update(
            status="in_progress",
            runner_id=issued.runner_id,
            runner_name=chain.peer.label,
            started_at=started_at.isoformat(),
        )
    if delivery == "crossing":
        client = chain.github.service.client
        original = client._transport

        async def response_crosses_cutoff(request):
            if request.url.path.endswith("/actions/jobs/700"):
                chain.clock.now = issued.deadline
                await schedule(chain.app, chain.clock)
            return await original.handle_async_request(request)

        monkeypatch.setattr(client, "_transport", httpx.MockTransport(response_crosses_cutoff))
        chain.clock.now = started_at
    else:
        chain.clock.now = issued.deadline
        await schedule(chain.app, chain.clock)
        await local_tick(chain.app)
    if delivery == "webhook":
        await chain.webhook("workflow_job", "in_progress", job)
    else:
        await run_once(chain.app, phase="runner")
    state = await chain.state("job:700")
    if delivery in {"rest", "crossing", "webhook"}:
        assert state.status == "running" and state.started_at == started_at
        async with chain.app.state.db.read() as session:
            assert (await session.get(Isolate, issued.isolate_id)).status == "ready"
    else:
        if delivery == "late":
            assert state.status == "preparing" and state.started_at is None
            late_notice = await powercell.client.post(task_path + "/started", json={})
            assert late_notice.status_code == 409
            chain.clock.now += timedelta(seconds=ci_controller.ASSIGNMENT_CHECK_SECONDS)
            await local_tick(chain.app)
            state = await chain.state("job:700")
        assert state.reason == "preparation_timeout" and state.started_at is None
    assert chain.peer.jit_count == 1


@pytest.mark.parametrize("delivery", ["webhook", "rest"])
@pytest.mark.parametrize("in_time", [False, True])
async def test_run_completion_preserves_assignment_deadline(chain, powercell, delivery, in_time):
    """Keep the assignment boundary after an independent workflow completion."""
    await chain.bind(preparation_seconds=45)
    chain.agent = powercell
    job = queued_job(chain)
    selected = await prepare_job(chain, job)
    await chain.pump(295)
    await chain.pump(6)
    started_at = selected.expires_at - timedelta(seconds=1) if in_time else chain.clock.now
    job.update(
        status="completed",
        conclusion="success",
        runner_id=selected.runner_id,
        runner_name=chain.peer.label,
        started_at=started_at.isoformat(),
    )
    await chain.webhook(
        "workflow_run",
        "completed",
        {"id": 1234, "run_attempt": 1, "conclusion": "success"},
    )
    if delivery == "webhook":
        await chain.webhook("workflow_job", "completed", job)
    await chain.pump(1)
    state = await chain.state("job:700")
    if in_time:
        assert state.started_at == started_at and state.reason == "github_success"
    else:
        assert state.started_at is None and state.reason != "github_success"


@pytest.mark.parametrize("previous_attempts", [True, False])
async def test_webhook_quota_preserves_later_attempts_and_legacy_runners(chain, previous_attempts):
    """Keep the history bound within an attempt and independent of the OIDC path."""
    from throng_api.models import CIReservation

    await chain.bind()
    chain.attempt = 4
    now = chain.clock.now
    async with chain.app.state.db.write() as session:
        for index in range(1000):
            job_id = 10_000 + index
            session.add(
                CIReservation(
                    route_id=chain.route["id"],
                    run_id=1234,
                    run_attempt=(index // 256 + 1) if previous_attempts else 4,
                    instance=f"job:{job_id}",
                    label=f"past-webhook-job-{job_id}",
                    github_job_id=job_id,
                    status="completed",
                    reason="github_success",
                    deadline=now,
                    expires_at=now,
                    next_check=now,
                    finished_at=now,
                    cleaned_at=now,
                )
            )
    await chain.webhook("workflow_job", "queued", queued_job(chain, index=232))
    row = await chain.state("job:700")
    if previous_attempts:
        assert row is not None and row.status == "preparing" and row.run_attempt == 4
    else:
        assert row is None
    response = await reserve(chain.client, chain.route, chain.peer)
    assert response.status_code == 200, response.text


@pytest.mark.parametrize("status", ["in_progress", "completed"])
async def test_runner_assignment_does_not_depend_on_registry_readiness(chain, powercell, status):
    """The exact job and local lifecycle take precedence over runner registry visibility."""
    await chain.bind(preparation_seconds=45)
    chain.agent = powercell
    chain.online = False
    job = queued_job(chain)
    selected = await prepare_job(chain, job)
    registry = f"/repos/test-org/repo/actions/runners/{selected.runner_id}"
    chain.peer.failures[("GET", registry)] = 404
    await chain.pump(6)
    waiting = await chain.state("job:700")
    assert waiting.status == "selected" and waiting.started_at is None
    assert not any(
        request.method == "GET" and request.url.path == registry for request in chain.peer.calls
    )

    job.update(
        status=status,
        conclusion="success" if status == "completed" else None,
        runner_id=selected.runner_id,
        runner_name=chain.peer.label,
    )
    await chain.webhook("workflow_job", status, job)
    result = await chain.state("job:700")
    assert result.status == ("completed" if status == "completed" else "running")
    assert result.started_at is not None


async def test_local_runner_start_keeps_the_vm_through_delayed_github_observation(chain, powercell):
    """Use the first agent start receipt to separate preparation and assignment deadlines."""
    await chain.bind()
    chain.agent = powercell
    chain.online = False
    job = queued_job(chain)
    selected = await prepare_job(chain, job)
    assert selected.started_at is None and selected.expires_at > selected.deadline
    task = next(task for task in chain.tasks if task["kind"] == "run")
    job.update(status="in_progress", runner_id=selected.runner_id, runner_name=chain.peer.label)
    await chain.pump(max(5, int((selected.deadline - chain.clock.now).total_seconds()) + 1))
    assert chain.clock.now > selected.deadline
    running = await chain.state("job:700")
    assert running.status == "running" and running.started_at is not None
    duplicate = await powercell.client.post(f"/agent/v1/tasks/{task['id']}/started", json={})
    assert duplicate.status_code == 200
    assert (await chain.state("job:700")).expires_at == running.expires_at


@pytest.mark.parametrize(
    "delivery",
    ["start_webhook", "webhook", "poll", "after_aggregate", "after_runner_exit"],
)
async def test_a_job_on_another_runner_does_not_confirm_the_binding(chain, powercell, delivery):
    """Reject another runner's assignment from either webhook or REST evidence."""
    await chain.bind(preparation_seconds=45)
    chain.agent = powercell
    job = queued_job(chain)
    await prepare_job(chain, job)
    if delivery == "after_runner_exit":
        task = next(task for task in chain.tasks if task["kind"] == "run")
        assert (
            await powercell.client.post(
                f"/agent/v1/tasks/{task['id']}/complete", json={"returncode": 0}
            )
        ).status_code == 200
        await chain.pump()
        assert (await chain.state("job:700")).reason == "runner_exited"
    if delivery in {"after_runner_exit", "after_aggregate"}:
        await chain.webhook(
            "workflow_run",
            "completed",
            {"id": 1234, "run_attempt": 1, "conclusion": "success"},
        )
        provisional = await chain.state("job:700")
        assert provisional.reason == "github_outcome_pending"
        assert provisional.started_at is None
    status = "in_progress" if delivery == "start_webhook" else "completed"
    job.update(status=status, conclusion="success", runner_id=12, runner_name="other")
    if delivery in {"start_webhook", "webhook", "after_aggregate"}:
        await chain.webhook("workflow_job", status, job)
    else:
        await chain.pump(6 if delivery == "poll" else 65)
    result = await chain.state("job:700")
    assert (result.status, result.reason, result.started_at) == (
        "failed",
        "runner_unavailable",
        None,
    )
    if delivery == "start_webhook":
        await chain.pump()
        assert chain.peer.deletes == 1


@pytest.mark.parametrize(
    "access",
    [
        "deleted",
        "suspended",
        "repo_removed",
        "repo_still_present",
        "membership_unavailable",
    ],
)
async def test_cleanup_after_an_unavailable_github_installation(chain, powercell, access):
    """Distinguish permanent repository loss from an unavailable GitHub operation."""
    from throng_api.models import Isolate

    await chain.bind(preparation_seconds=45)
    chain.agent = powercell
    job = queued_job(chain)
    await prepare_job(chain, job)
    if access in {"deleted", "suspended"}:
        await chain.webhook(
            "installation", "deleted" if access == "deleted" else "suspend", {"id": 456}
        )
    else:
        response = await deliver(
            chain.client,
            chain.github,
            {
                "action": "removed",
                "installation": {"id": 456},
                "repositories_removed": [{"id": 42}],
            },
            event="installation_repositories",
        )
        assert response.status_code == 202
    chain.peer.failures[("POST", "/app/installations/456/access_tokens")] = (
        404 if access in {"deleted", "suspended"} else 422
    )
    if access == "deleted":
        chain.peer.failures[("GET", "/app/installations/456")] = 404
    elif access == "suspended":
        chain.github.peer.installation["suspended_at"] = "2026-10-21T00:00:00Z"
    elif access == "repo_removed":
        chain.peer.installation_repositories[1] = {
            "total_count": 1,
            "repositories": [{"id": 43}],
        }
    elif access == "repo_still_present":
        chain.peer.installation_repositories = {
            1: {
                "total_count": 101,
                "repositories": [{"id": index} for index in range(100, 200)],
            },
            2: {"total_count": 101, "repositories": [{"id": 42}]},
        }
    else:
        chain.peer.failures[("GET", "/installation/repositories")] = 503
    await chain.pump()
    row = await chain.state("job:700")
    assert row.reason == "authorization_revoked" and row.cleaned_at is None
    async with chain.app.state.db.read() as session:
        assert not (await session.get(Isolate, row.isolate_id)).reserved
    chain.agent = None
    await chain.pump(65)
    assert bool((await chain.state("job:700")).cleaned_at) == (
        access in {"deleted", "repo_removed"}
    )


async def repository_access_event(chain, action, repository=42):
    """Deliver the App event for one repository entering or leaving the selection."""
    response = await deliver(
        chain.client,
        chain.github,
        {
            "action": action,
            "installation": {"id": 456},
            f"repositories_{action}": [{"id": repository}],
        },
        event="installation_repositories",
    )
    assert response.status_code == 202, response.text


@pytest.mark.parametrize(
    ("pipeline", "notified"), [("oidc", True), ("webhook", True), ("webhook", False)]
)
async def test_runner_cleanup_resumes_when_repository_access_returns(
    chain, powercell, pipeline, notified
):
    """Repository removal releases the VM and leaves a retry for any GitHub runner."""
    from throng_api.models import Isolate

    await chain.bind(preparation_seconds=45)
    chain.agent = powercell
    instance = "default" if pipeline == "oidc" else "job:700"
    if pipeline == "oidc":
        assert "runs_on" in await chain.bootstrap()
    else:
        await prepare_job(chain, queued_job(chain))

    await repository_access_event(chain, "removed")
    token_request = ("POST", "/app/installations/456/access_tokens")
    chain.peer.failures[token_request] = 422
    chain.peer.installation_repositories[1] = {
        "total_count": 1,
        "repositories": [{"id": 43}],
    }
    await chain.pump()
    await chain.pump(65)
    closed = await chain.state(instance)
    assert closed.reason == "authorization_revoked" and closed.cleaned_at
    async with chain.app.state.db.read() as session:
        assert not (await session.get(Isolate, closed.isolate_id)).reserved
    assert chain.peer.registered and closed.runner_cleanup_pending

    del chain.peer.failures[token_request]
    chain.peer.installation_repositories[1]["repositories"] = [{"id": 42}]
    if notified:
        await repository_access_event(chain, "added", 43)
        assert not await run_once(chain.app, phase="cleanup")
        await repository_access_event(chain, "added")
        assert chain.clock.now < closed.next_check
    else:
        chain.clock.now = closed.next_check
    assert await run_once(chain.app, phase="cleanup")
    restored = await chain.state(instance)
    assert restored.cleaned_at and not restored.runner_cleanup_pending
    assert not chain.peer.registered and chain.peer.deletes == chain.peer.jit_count == 1


@pytest.mark.parametrize("first_result", ["unavailable", "timeout", "in_progress"])
async def test_legacy_result_lookup_retries_after_removing_a_parked_registration(
    chain, powercell, monkeypatch, first_result
):
    """Keep the exact OIDC result retry after access returns and the runner is removed."""
    await chain.bind(preparation_seconds=45)
    chain.agent = powercell
    await chain.start_job(await chain.bootstrap())
    chain.jobs[chain.attempt] = chain.job
    if first_result == "in_progress":
        task = next(task for task in chain.tasks if task["kind"] == "run")
        report = await powercell.client.post(
            f"/agent/v1/tasks/{task['id']}/complete", json={"returncode": 0}
        )
        assert report.status_code == 200, report.text
        await local_tick(chain.app)
        parked_reason = "runner_exited"
    else:
        await chain.webhook(
            "workflow_run",
            "completed",
            {"id": 1234, "run_attempt": chain.attempt, "conclusion": "failure"},
        )
        parked_reason = "github_failure"
    await repository_access_event(chain, "removed")
    token_request = ("POST", "/app/installations/456/access_tokens")
    chain.peer.failures[token_request] = 422
    chain.peer.installation_repositories[1]["repositories"] = [{"id": 43}]
    await chain.pump()
    await chain.pump(65)
    absent = await chain.state()
    assert absent.reason == parked_reason and absent.cleaned_at and absent.runner_cleanup_pending

    del chain.peer.failures[token_request]
    chain.peer.installation_repositories[1]["repositories"] = [{"id": 42}]
    client = chain.github.service.client
    original = client._transport
    budget = None

    def track_budget(seconds):
        nonlocal budget
        budget = asyncio.timeout(seconds)
        return budget

    async def unavailable_result(request):
        if first_result != "in_progress" and request.url.path.endswith("/attempts/1/jobs"):
            if budget is not None:
                budget.reschedule(asyncio.get_running_loop().time())
                await asyncio.Future()
            return httpx.Response(503)
        return await original.handle_async_request(request)

    monkeypatch.setattr(client, "_transport", httpx.MockTransport(unavailable_result))
    await repository_access_event(chain, "added")
    with monkeypatch.context() as controller:
        if first_result == "timeout":
            controller.setattr(ci_controller, "asyncio", SimpleNamespace(timeout=track_budget))
        assert await run_once(chain.app, phase="cleanup")
    waiting = await chain.state()
    assert not waiting.runner_cleanup_pending and not chain.peer.registered
    monkeypatch.setattr(client, "_transport", original)
    chain.job.update(status="completed", conclusion="success")
    chain.clock.now = waiting.next_check
    assert await run_once(chain.app, phase="cleanup")
    assert (await chain.state()).reason == "github_success" and chain.peer.deletes == 1


@pytest.mark.parametrize(
    ("registered", "restored_by"),
    [(True, "event"), (False, "event"), (False, "poll"), (False, "expired")],
)
async def test_exact_result_lookup_survives_temporary_repository_removal(
    chain, powercell, registered, restored_by
):
    """A lost completion can still be read after access returns within its original window."""
    from throng_api.models import Isolate

    await chain.bind(preparation_seconds=45)
    chain.agent = powercell
    job = queued_job(chain)
    await start_job(chain, job)
    task = next(task for task in chain.tasks if task["kind"] == "run")
    completion = await powercell.client.post(
        f"/agent/v1/tasks/{task['id']}/complete", json={"returncode": 0}
    )
    assert completion.status_code == 200, completion.text
    exact_request = ("GET", "/repos/test-org/repo/actions/jobs/700")
    if not registered:
        chain.peer.failures[exact_request] = 503
        await chain.pump(65)
    assert chain.peer.registered == registered

    job.update(status="completed", conclusion="failure")
    token_request = ("POST", "/app/installations/456/access_tokens")
    chain.peer.failures[token_request] = 422
    chain.peer.installation_repositories[1]["repositories"] = [{"id": 43}]
    await repository_access_event(chain, "removed")
    await chain.pump(65)
    waiting = await chain.state("job:700")
    async with chain.app.state.db.read() as session:
        assert not (await session.get(Isolate, waiting.isolate_id)).reserved
    assert waiting.reason in ci_controller.PENDING_JOB_OUTCOMES

    del chain.peer.failures[token_request]
    chain.peer.failures.pop(exact_request, None)
    chain.peer.installation_repositories[1]["repositories"] = [{"id": 42}]
    if restored_by == "expired":
        chain.clock.now = waiting.github_outcome_deadline
        await repository_access_event(chain, "added")
        await local_tick(chain.app)
        assert not await run_once(chain.app, phase="cleanup")
    else:
        if restored_by == "event":
            await repository_access_event(chain, "added")
        else:
            chain.clock.now = max(chain.clock.now, waiting.next_check)
        assert chain.clock.now < waiting.github_outcome_deadline
        assert await run_once(chain.app, phase="cleanup")
    history = await chain.api.get(f"/v1/github/routes/{chain.route['id']}/runs")
    assert history.status_code == 200, history.text
    expected = "github_outcome_unavailable" if restored_by == "expired" else "github_failure"
    assert history.json()[0]["reason"] == expected
    assert not chain.peer.registered and chain.peer.deletes == 1


@pytest.mark.parametrize("stale_read", ["selection", "job", "legacy_selection"])
@pytest.mark.parametrize("after_due", [False, True])
async def test_repository_restore_wakes_cleanup_even_during_a_provider_read(
    chain, powercell, monkeypatch, stale_read, after_due
):
    """An access event can arrive while cleanup is still settling its old provider read."""
    await chain.bind(preparation_seconds=45)
    chain.agent = powercell
    legacy = stale_read == "legacy_selection"
    instance = "default" if legacy else "job:700"
    if legacy:
        await chain.start_job(await chain.bootstrap())
        job = chain.jobs[chain.attempt] = chain.job
    else:
        job = queued_job(chain)
        await start_job(chain, job)
    task = next(task for task in chain.tasks if task["kind"] == "run")
    completion = await powercell.client.post(
        f"/agent/v1/tasks/{task['id']}/complete", json={"returncode": 0}
    )
    assert completion.status_code == 200, completion.text
    await local_tick(chain.app)
    await chain.deliver_tasks()
    chain.agent = None
    job.update(status="completed", conclusion="success")
    await repository_access_event(chain, "removed")

    if stale_read in {"selection", "legacy_selection"}:
        failing = ("POST", "/app/installations/456/access_tokens")
        read_path = "/installation/repositories"
        chain.peer.failures[failing] = 422
        chain.peer.installation_repositories[1]["repositories"] = [{"id": 43}]
    else:
        read_path = "/repos/test-org/repo/actions/jobs/700"
        failing = ("GET", read_path)
        chain.peer.failures[failing] = 404
    client = chain.github.service.client
    original = client._transport

    async def restored_during_read(request):
        response = await original.handle_async_request(request)
        if request.url.path == read_path and failing in chain.peer.failures:
            if after_due:
                chain.clock.now += timedelta(seconds=36)
            del chain.peer.failures[failing]
            chain.peer.installation_repositories[1]["repositories"] = [{"id": 42}]
            await repository_access_event(chain, "added")
        return response

    monkeypatch.setattr(client, "_transport", httpx.MockTransport(restored_during_read))
    before = await chain.state(instance)
    next_poll = before.github_outcome_deadline or before.finished_at + timedelta(seconds=110)
    chain.clock.now = next_poll - timedelta(seconds=38 if after_due else 4)
    assert await run_once(chain.app, phase="cleanup")
    assert failing not in chain.peer.failures
    chain.clock.now = next_poll - timedelta(seconds=1)
    assert await run_once(chain.app, phase="cleanup")
    final = await chain.state(instance)
    assert final.reason == "github_success"
    assert final.github_outcome_deadline == before.github_outcome_deadline
    assert not chain.peer.registered and chain.peer.deletes == 1


@pytest.mark.parametrize(
    "invalid",
    [
        "path",
        "missing_path",
        "foreign_head",
        "pull_request",
        "merge_group",
        "job_labels",
        "completed",
        "completed_unknown_runner",
        "run_completed",
        "other_runner",
        "tag",
    ],
)
async def test_provider_validation_precedes_allocation(chain, powercell, invalid):
    """Avoid late or misrouted provisioning even when the webhook itself is authentic."""
    await chain.bind()
    chain.agent = powercell
    job = queued_job(chain)
    delivery = dict(job)
    expected = "workflow_identity_changed"
    if invalid in {"path", "missing_path"}:
        chain.peer.history[1] = {
            "repository": {"id": 42},
            "head_repository": {"id": 42},
            "head_branch": "main",
            "event": "push",
            "run_attempt": 1,
            "path": None if invalid == "missing_path" else ".github/workflows/other.yml",
            "status": "in_progress",
        }
    elif invalid == "foreign_head":
        chain.peer.head_repository = 43
    elif invalid in {"pull_request", "merge_group"}:
        chain.peer.run_event = invalid
    elif invalid == "job_labels":
        job["labels"] = ["unrelated"]
    elif invalid == "tag":
        chain.peer.tags["main"] = "e" * 40
    elif invalid == "other_runner":
        job.update(status="in_progress", runner_id=12, runner_name="other")
        expected = "runner_unavailable"
    elif invalid == "run_completed":
        chain.peer.run_status = "completed"
        chain.peer.conclusion = "cancelled"
        expected = "github_cancelled"
    else:
        conclusion = "success" if invalid == "completed_unknown_runner" else "cancelled"
        expected = "github_outcome_pending" if conclusion == "success" else "github_cancelled"
        # The terminal webhook arrived first while the REST read model still says queued.
        await chain.webhook(
            "workflow_job",
            "completed",
            {**job, "status": "completed", "conclusion": conclusion},
        )
    await chain.webhook("workflow_job", "queued", delivery)
    await chain.pump()
    row = await chain.state("job:700")
    if invalid == "run_completed":
        assert row.reason == "github_outcome_pending" and row.isolate_id is None
        job.update(status="completed", conclusion="cancelled")
        await chain.pump(6)
        row = await chain.state("job:700")
    assert row.status == {
        "runner_unavailable": "failed",
        "github_outcome_pending": "completed",
    }.get(expected, "cancelled")
    assert row.reason == expected
    assert row.started_at is None and row.isolate_id is None
    assert chain.tasks == [] and chain.peer.jit_count == 0
