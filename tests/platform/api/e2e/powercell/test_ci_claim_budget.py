"""A committed CI claim cannot contact GitHub beyond its actual remaining lease."""

import asyncio
import json
from contextlib import asynccontextmanager
from datetime import timedelta
from types import SimpleNamespace

import httpx
import pytest

from tests.platform.api.github_http_peer import http_peer, response
from throng_api import ci_controller, github_client
from throng_api.models import CIReservation, Isolate

from .test_ci import ci_peer as ci_peer
from .test_ci import github as github
from .test_ci import route as route

pytestmark = [
    pytest.mark.anyio,
    pytest.mark.parametrize("settings", [{"controller_enabled": False}], indirect=True),
]


@pytest.fixture
async def due_cleanup(app, clock, route):
    """Persist a due terminal reservation that requires ordinary GitHub reconciliation."""
    async with app.state.db.write() as session:
        row = CIReservation(
            route_id=route["id"],
            run_id=1234,
            run_attempt=1,
            instance="commit",
            label="powercell-claim-commit",
            status="completed",
            reason="runner_exited",
            deadline=clock.now + timedelta(seconds=300),
            expires_at=clock.now + timedelta(hours=1),
            next_check=clock.now,
        )
        session.add(row)
        await session.flush()
        return row.id


def stalled_claim_commit(app, monkeypatch, *, handoff=False):
    """Pause a real claim transaction's commit, optionally before returning its detached work."""
    original = app.state.db.write
    held, release, committed, resume = [asyncio.Event() for _ in range(4)]
    delayed = False

    @asynccontextmanager
    async def stalled_write():
        nonlocal delayed
        claimed = False
        async with original() as session:
            yield session
            if not delayed and any(
                isinstance(row, CIReservation) and row.lease_nonce for row in session.dirty
            ):
                delayed = claimed = True
                await session.flush()
                held.set()
                await release.wait()
        if claimed and handoff:
            committed.set()
            await resume.wait()

    monkeypatch.setattr(app.state.db, "write", stalled_write)
    return SimpleNamespace(held=held, release=release, committed=committed, resume=resume)


async def upstream_response(transport, request):
    """Preserve the GitHub fixture contract behind a real TCP/HTTP boundary."""
    return await transport.handler(
        httpx.Request(
            request.method,
            "https://api.github.com" + request.path,
            headers=request.headers,
            content=request.body,
        )
    )


@pytest.fixture
async def provisioned_ci_vm(app, clock, route):
    """Represent a provisioned VM for claim ordering tests without starting a controller."""
    async with app.state.db.write() as session:
        until = clock.now + timedelta(seconds=60)
        isolate = Isolate(
            user_id=route["user_id"],
            state_artifact_id=route["state_artifact_id"],
            status="ready",
            image="actions",
            os="macos",
            architecture="arm64",
            runtime="macos",
            cpu_millis=route["cpu_millis"],
            memory_bytes=route["memory_bytes"],
            disk_bytes=route["disk_bytes"],
            provisioning_deadline=until,
            expires_at=until,
        )
        session.add(isolate)
        await session.flush()
        return isolate.id


@pytest.mark.parametrize("oldest", ["cleanup", "receipt", "history"])
async def test_oldest_due_work_keeps_priority_over_runner_readiness(
    app, clock, route, due_cleanup, provisioned_ci_vm, oldest
):
    """Favor old cleanup and admissions while keeping optional history behind runner startup."""
    async with app.state.db.write() as session:
        cleanup = await session.get(CIReservation, due_cleanup)
        cleanup.next_check -= timedelta(seconds=1 if oldest == "cleanup" else 6)
        if oldest == "receipt":
            cleanup.github_job_id = 700
            cleanup.status, cleanup.reason = "preparing", None
        elif oldest == "history":
            cleanup.github_job_id = 700
            cleanup.reason, cleanup.finished_at = "github_outcome_pending", cleanup.next_check
        until = clock.now + timedelta(seconds=60)
        session.add(
            CIReservation(
                route_id=route["id"],
                run_id=1235,
                run_attempt=1,
                instance="bootstrapping",
                label="powercell-claim-bootstrapping",
                isolate_id=provisioned_ci_vm,
                runner_id=55,
                deadline=until,
                expires_at=until,
                next_check=clock.now,
            )
        )
    work, _ = await ci_controller.claim_work(app)
    if oldest == "history":
        assert work.instance == "bootstrapping"
        work, _ = await ci_controller.claim_work(app)
    assert work.id == due_cleanup


@pytest.mark.parametrize(
    ("reason", "elapsed"), [("github_success", 65), ("github_outcome_pending", 300)]
)
async def test_pending_vm_destroy_cannot_claim_github_work_after_outcome_lookup(
    app, clock, route, due_cleanup, provisioned_ci_vm, reason, elapsed
):
    """Leave VM cleanup to the agent even if this older row is due before a fresh receipt."""
    now = clock.now
    async with app.state.db.write() as session:
        cleanup = await session.get(CIReservation, due_cleanup)
        cleanup.isolate_id = provisioned_ci_vm
        cleanup.github_job_id, cleanup.runner_id = 700, 55
        cleanup.reason = reason
        cleanup.finished_at = now - timedelta(seconds=elapsed)
        cleanup.next_check = now - timedelta(seconds=10)
        isolate = await session.get(Isolate, provisioned_ci_vm)
        isolate.status, isolate.reserved = "destroying", True
        session.add(
            CIReservation(
                route_id=route["id"],
                run_id=1235,
                run_attempt=1,
                github_job_id=701,
                instance="job:701",
                label="powercell-claim-new-job",
                status="preparing",
                deadline=now + timedelta(seconds=60),
                expires_at=now + timedelta(minutes=5),
                next_check=now,
            )
        )
    work, _ = await ci_controller.claim_work(app)
    assert work.github_job_id == 701


@pytest.mark.parametrize(
    ("elapsed", "delay", "next_in"), [(65, 5, 175), (65, 600, 600), (240, 5, 300)]
)
async def test_outcome_retry_gets_one_final_check_within_its_window(
    app, clock, due_cleanup, elapsed, delay, next_in
):
    """Cap a crowded schedule while respecting provider backoff and avoiding a retry loop."""
    now = clock.now
    async with app.state.db.write() as session:
        row = await session.get(CIReservation, due_cleanup)
        row.github_job_id = 700
        row.finished_at = now - timedelta(seconds=elapsed)
        row.next_check = ci_controller.next_check_after_claim(row, now, 300)
        await ci_controller.settle_cleanup(
            session, row, now, outcome_retry=True, outcome_delay=delay
        )
        assert row.next_check == now + timedelta(seconds=next_in)
        assert row.cleaned_at is None


@pytest.mark.parametrize("elapsed", [60, 61])
@pytest.mark.parametrize("replacement", [False, True])
async def test_expired_claim_commit_cannot_issue_http_or_release_a_successor(
    app, clock, github, ci_peer, due_cleanup, monkeypatch, elapsed, replacement
):
    """A claim expired at equality cannot perform remote work or clear a newer nonce.

    Real SQLite flush/commit barriers let another real claim replace the expired
    nonce before the old controller resumes. All provider requests use TCP, so
    their absence establishes that stale work had no remote side effects. An
    expired claim must not defer due reconciliation as a synthetic provider outage.
    """
    barrier = stalled_claim_commit(app, monkeypatch, handoff=replacement)
    original = github.service.client._transport

    async def provider(request, writer):
        upstream = await upstream_response(original, request)
        response(
            writer,
            None if upstream.status_code == 204 else upstream.json(),
            status=upstream.status_code,
        )

    github.service.client._transport = None
    async with http_peer(provider) as peer:
        monkeypatch.setattr(github_client, "API_URL", peer.url)
        pending = asyncio.create_task(ci_controller.run_once(app))
        await asyncio.wait_for(barrier.held.wait(), 2)
        clock.now += timedelta(seconds=elapsed)
        barrier.release.set()
        successor = None
        if replacement:
            await asyncio.wait_for(barrier.committed.wait(), 2)
            successor, _ = await ci_controller.claim_work(app)
            assert successor.lease_until > clock.now
            barrier.resume.set()
        await asyncio.wait_for(pending, 5)
        assert not peer.requests, "An expired claim performed remote GitHub operations"
    async with app.state.db.read() as session:
        row = await session.get(CIReservation, due_cleanup)
        assert row.lease_nonce == (successor.lease_nonce if successor else None)
        assert row.lease_until == (successor.lease_until if successor else None)
        if successor:
            assert row.next_check == successor.next_check
        else:
            assert row.next_check <= clock.now


@pytest.mark.parametrize("elapsed,budget,max_calls", [(0, 40, 5), (59, 1, 1)])
@pytest.mark.parametrize("connection_delay", [0, 1.1])
async def test_reconciliation_uses_only_the_committed_claim_remaining_time(
    app,
    clock,
    github,
    ci_peer,
    due_cleanup,
    monkeypatch,
    elapsed,
    budget,
    max_calls,
    connection_delay,
):
    """Include HTTP client setup and response reads in the real remaining lease.

    A two-second token response fits a fresh 40-second budget, but not its
    one-second remainder. Slow connection setup may consume that remainder
    before any request. Removing the cap causes extra real provider operations.
    """
    barrier = stalled_claim_commit(app, monkeypatch)
    original = github.service.client._transport
    timeout = asyncio.timeout
    budgets, delivered = [], []
    connection = github.service.client.connection
    prepared = False

    @asynccontextmanager
    async def delayed_connection():
        nonlocal prepared
        async with connection() as client:
            if not prepared:
                prepared = True
                await asyncio.sleep(connection_delay)
            yield client

    monkeypatch.setattr(github.service.client, "connection", delayed_connection)

    def observed_timeout(value):
        budgets.append(value)
        return timeout(value)

    monkeypatch.setattr(ci_controller, "asyncio", SimpleNamespace(timeout=observed_timeout))

    async def provider(request, writer):
        upstream = await upstream_response(original, request)
        if len(peer.requests) == 1:
            assert request.path == "/app/installations/456/access_tokens"
            body = upstream.content
            writer.write(
                f"HTTP/1.1 201 Created\r\nContent-Length: {len(body) + 40}\r\n"
                "Connection: close\r\n\r\n".encode()
            )
            for _ in range(40):
                writer.write(b" ")
                await writer.drain()
                await asyncio.sleep(0.05)
            writer.write(body)
            delivered.append(True)
        else:
            response(
                writer,
                None if upstream.status_code == 204 else upstream.json(),
                status=upstream.status_code,
            )

    github.service.client._transport = None
    async with http_peer(provider) as peer:
        monkeypatch.setattr(github_client, "API_URL", peer.url)
        pending = asyncio.create_task(ci_controller.run_once(app))
        await asyncio.wait_for(barrier.held.wait(), 2)
        clock.now += timedelta(seconds=elapsed)
        barrier.release.set()
        await asyncio.wait_for(pending, 10)
        if elapsed == 0:
            assert len(peer.requests) == max_calls
        else:
            assert len(peer.requests) <= max_calls
            if connection_delay:
                assert not peer.requests
        assert bool(delivered) == (elapsed == 0)
        assert budgets == [budget]
    async with app.state.db.read() as session:
        row = await session.get(CIReservation, due_cleanup)
        assert row.lease_nonce is None and row.lease_until is None


@pytest.mark.parametrize("stalled_path", ["/app/installations/456", "/installation/repositories"])
async def test_repository_access_probe_uses_remaining_claim_time(
    app, clock, github, ci_peer, due_cleanup, monkeypatch, stalled_path
):
    """Bound the permission check triggered by a failed cleanup to the same lease."""
    barrier = stalled_claim_commit(app, monkeypatch)
    upstream = github.service.client._transport
    calls = []

    async def provider(request):
        path = request.url.path
        calls.append(path)
        if path in {stalled_path, "/installation/token"}:
            await asyncio.Future()
        if path == "/app/installations/456/access_tokens" and "repository_ids" in json.loads(
            request.content
        ):
            return httpx.Response(404, json={"message": "Not Found"})
        return await upstream.handle_async_request(request)

    github.service.client._transport = httpx.MockTransport(provider)
    pending = asyncio.create_task(ci_controller.run_once(app))
    await asyncio.wait_for(barrier.held.wait(), 5)
    clock.now += timedelta(seconds=59)
    barrier.release.set()
    await asyncio.wait_for(pending, 5)
    assert stalled_path in calls and "/installation/token" not in calls
    async with app.state.db.read() as session:
        row = await session.get(CIReservation, due_cleanup)
        assert row.lease_nonce is None and row.lease_until is None
        assert row.cleaned_at is None and row.next_check > clock.now
