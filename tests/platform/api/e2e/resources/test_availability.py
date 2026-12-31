"""Dashboard reports preserve availability, reservations and historical ownership."""

import asyncio
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy import func, insert, select, update

from throng_api import resource_history
from throng_api.availability import sync_capacity
from throng_api.models import (
    CPU_RESOURCE_ID,
    MEMORY_RESOURCE_ID,
    AvailabilityBaseline,
    CapacityInterval,
    Computer,
    ComputerOwnership,
    ComputerResource,
    ResourceType,
)
from throng_api.resource_history import chart_points
from throng_api.resource_ledger import transfer_resources

pytestmark = pytest.mark.anyio


@pytest.fixture
async def dashboard_clock(app, clock):
    """Use a deterministic clock after the migration's real availability baseline."""
    async with app.state.db.write() as session:
        baseline = await session.get(AvailabilityBaseline, 1)
        baseline.available_from = clock.now - timedelta(seconds=1)
    return clock


async def test_heartbeat_extends_capacity_instead_of_ending_at_the_original_lease(
    api, user, agent_api, dashboard_clock
):
    """A renewed lease keeps the availability interval continuous."""
    clock = dashboard_clock
    started = clock.now
    clock.now = started + timedelta(seconds=30)
    beat = await agent_api.post("/agent/v1/heartbeat")
    assert beat.status_code == 200, beat.text
    renewed = datetime.fromisoformat(beat.json()["lease_expires_at"])
    assert renewed == clock.now + timedelta(seconds=60)

    clock.now = started + timedelta(seconds=70)
    report = (await api.get(f"/v1/users/{user['id']}/resources/availability-history")).json()
    points = report["points"]
    assert datetime.fromisoformat(points[-1]["at"]) == clock.now
    assert points[-1]["cpu_millis"] == 2000
    assert all(point["cpu_millis"] == 2000 for point in points[1:]), points


async def test_availability_resumes_from_a_clean_start_after_the_lease_expired(
    api, user, agent, agent_api, dashboard_clock
):
    """A worker that reconnects after its lease lapsed is unavailable until the new session."""
    clock = dashboard_clock
    path = f"/v1/users/{user['id']}/resources/availability-history"
    started = clock.now
    lease = datetime.fromisoformat(agent["session"]["lease_expires_at"])

    clock.now = lease + timedelta(seconds=30)
    assert (await agent_api.post("/agent/v1/heartbeat")).status_code == 409
    expired = (
        await api.get(path, params={"from": started.isoformat(), "to": clock.now.isoformat()})
    ).json()
    assert expired["points"][-1]["cpu_millis"] == 0
    assert any(
        datetime.fromisoformat(point["at"]) == lease and point["cpu_millis"] == 0
        for point in expired["points"]
    ), expired

    reconnect_at = clock.now
    handshake = await agent_api.post(
        "/agent/v1/session",
        headers={"Idempotency-Key": str(uuid4())},
        json={"clean_start": True, "previous_session_id": agent["session"]["session_id"]},
    )
    assert handshake.status_code == 200, handshake.text

    clock.now += timedelta(seconds=1)
    points = (
        await api.get(path, params={"from": started.isoformat(), "to": clock.now.isoformat()})
    ).json()["points"]
    assert all(
        point["cpu_millis"] == 0
        for point in points
        if lease <= datetime.fromisoformat(point["at"]) < reconnect_at
    )
    assert any(
        datetime.fromisoformat(point["at"]) == reconnect_at and point["cpu_millis"] == 2000
        for point in points
    ), points
    assert points[-1]["cpu_millis"] == 2000
    assert points[-1]["memory_bytes"] == 2048


async def test_offline_computer_with_a_live_lease_is_not_available(
    api, app, company, company_agent, dashboard_clock
):
    """The online flag independently excludes a still-leased computer."""
    clock = dashboard_clock
    computer_id = company_agent["computer"]["id"]
    offline_at = clock.now + timedelta(seconds=1)
    clock.now = offline_at
    async with app.state.db.write() as session:
        computer = await session.get(Computer, computer_id)
        assert computer.online
        assert computer.session_id
        assert computer.lease_expires_at > offline_at
        computer.online = False
        await sync_capacity(session, computer, offline_at)

    clock.now += timedelta(seconds=1)
    path = f"/v1/companies/{company['id']}/resources"
    history = (await api.get(path + "/pool-history")).json()
    points = history["points"]
    assert points[-2]["at"] == offline_at.isoformat().replace("+00:00", "Z")
    assert points[-2]["cpu_millis"] == 0
    assert points[-2]["cpu_occupied_millis"] == 0
    assert all(
        point["cpu_millis"] == 0
        for point in points
        if datetime.fromisoformat(point["at"]) >= offline_at
    )
    summary = (await api.get(path + "/summary", params={"only_available": True})).json()
    assert summary["computer_count"] == 0


async def test_availability_history_clips_an_explicit_window_to_as_of(
    api, user, agent, dashboard_clock
):
    """An explicit future `to` is clipped to as_of while preserving from_time."""
    clock = dashboard_clock
    started = clock.now
    clock.now = started + timedelta(seconds=10)
    from_time = started + timedelta(seconds=1)
    to_time = started + timedelta(hours=1)
    report = await api.get(
        f"/v1/users/{user['id']}/resources/availability-history",
        params={"from": from_time.isoformat(), "to": to_time.isoformat()},
    )
    assert report.status_code == 200, report.text
    body = report.json()
    assert datetime.fromisoformat(body["from_time"]) == from_time
    assert datetime.fromisoformat(body["to_time"]) == to_time
    assert datetime.fromisoformat(body["as_of"]) == clock.now
    points = body["points"]
    assert datetime.fromisoformat(points[0]["at"]) == from_time
    assert points[0]["cpu_millis"] == 2000
    assert datetime.fromisoformat(points[-1]["at"]) == clock.now
    assert points[-1]["cpu_millis"] == 2000
    assert all(datetime.fromisoformat(point["at"]) <= clock.now for point in points)


async def test_availability_history_keeps_a_past_window_bounded(api, user, agent, dashboard_clock):
    """A past `to` must not include later capacity changes or now."""
    clock = dashboard_clock
    started = clock.now
    computer = agent["computer"]["id"]
    clock.now = started + timedelta(seconds=10)
    assert (
        await api.patch(f"/v1/computers/{computer}", json={"cpu_millis": 4000})
    ).status_code == 200
    clock.now = started + timedelta(seconds=20)

    early = await api.get(
        f"/v1/users/{user['id']}/resources/availability-history",
        params={
            "from": started.isoformat(),
            "to": (started + timedelta(seconds=5)).isoformat(),
        },
    )
    assert early.status_code == 200, early.text
    early_body = early.json()
    early_points = early_body["points"]
    assert datetime.fromisoformat(early_body["to_time"]) == started + timedelta(seconds=5)
    assert datetime.fromisoformat(early_body["as_of"]) == clock.now
    assert datetime.fromisoformat(early_points[-1]["at"]) == started + timedelta(seconds=5)
    assert early_points[-1]["cpu_millis"] == 2000
    assert all(
        datetime.fromisoformat(point["at"]) <= started + timedelta(seconds=5)
        for point in early_points
    )

    late = await api.get(
        f"/v1/users/{user['id']}/resources/availability-history",
        params={
            "from": (started + timedelta(seconds=11)).isoformat(),
            "to": (started + timedelta(seconds=15)).isoformat(),
        },
    )
    assert late.status_code == 200, late.text
    late_points = late.json()["points"]
    assert datetime.fromisoformat(late_points[-1]["at"]) == started + timedelta(seconds=15)
    assert late_points[-1]["cpu_millis"] == 4000
    assert all(
        datetime.fromisoformat(point["at"]) <= started + timedelta(seconds=15)
        for point in late_points
    )


async def test_org_history_does_not_double_count_after_reenabling_with_clock_rollback(
    api, company, company_agent, dashboard_clock
):
    """A reopened interval starts after the previous closed interval."""
    clock = dashboard_clock
    computer = company_agent["computer"]["id"]
    disabled_at = clock.now + timedelta(seconds=10)
    clock.now = disabled_at
    assert (
        await api.patch(f"/v1/computers/{computer}", json={"enabled": False})
    ).status_code == 200
    clock.now = disabled_at - timedelta(seconds=5)
    assert (await api.patch(f"/v1/computers/{computer}", json={"enabled": True})).status_code == 200
    clock.now = disabled_at + timedelta(seconds=1)
    history = (await api.get(f"/v1/companies/{company['id']}/resources/pool-history")).json()
    points = history["points"]
    assert max(point["cpu_millis"] for point in points) == 2000
    assert max(point["memory_bytes"] for point in points) == 2048
    assert points[-1]["cpu_millis"] == 2000


async def test_history_tracks_heartbeats_capacity_changes_and_expiry_without_controller(
    api, user, client, computer, app, dashboard_clock
):
    """Keep one interval per unchanged capacity and terminate at lease expiry even without a tick."""
    clock = dashboard_clock
    credential = (await api.post(f"/v1/computers/{computer['id']}/credentials")).json()["token"]
    headers = {"Authorization": "Bearer " + credential}
    started = clock.now
    handshake = await client.post(
        "/agent/v1/session",
        headers={**headers, "Idempotency-Key": "history-start"},
        json={"clean_start": True},
    )
    headers["X-Agent-Session"] = handshake.json()["session_id"]
    clock.now += timedelta(seconds=10)
    assert (await client.post("/agent/v1/heartbeat", headers=headers)).status_code == 200
    async with app.state.db.read() as session:
        assert await session.scalar(select(func.count()).select_from(CapacityInterval)) == 1
    clock.now += timedelta(seconds=10)
    changed = clock.now
    assert (
        await api.patch(f"/v1/computers/{computer['id']}", json={"cpu_millis": 4000})
    ).status_code == 200
    clock.now += timedelta(seconds=100)
    path = f"/v1/users/{user['id']}/resources/availability-history"
    report = (
        await api.get(
            path,
            params={"from": (started - timedelta(days=7)).isoformat(), "to": clock.now.isoformat()},
        )
    ).json()
    positive = [point for point in report["points"] if point["cpu_millis"]]
    assert [point["cpu_millis"] for point in positive] == [2000, 4000]
    assert positive[1]["at"] == changed.isoformat().replace("+00:00", "Z")
    assert report["points"][-1]["cpu_millis"] == 0
    assert report["points"][-1]["cpu_occupied_millis"] == 0
    summary = (
        await api.get(f"/v1/users/{user['id']}/resources/summary?only_available=true")
    ).json()
    assert summary["computer_count"] == 0 and summary["resources"] == []


async def test_available_computers_filter_owner_count_and_pagination(
    api, user, company_agent, agent_api, company, other_user
):
    """Apply owner and availability filters before count/pagination and reject foreign owners."""
    for owner in [{"user_id": user["id"]}, {"company_id": company["id"]}]:
        response = await api.get(
            "/v1/computers", params={**owner, "only_available": True, "limit": 1}
        )
        assert response.status_code == 200 and response.headers["x-total-count"] == "1"
        assert response.headers.get("x-organization-membership-id") == (
            company["my_membership_id"] if "company_id" in owner else None
        )
        assert len(response.json()) == 1
        selected = response.json()[0]["id"]
        for identity, count in [(selected, 1), (other_user["id"], 0)]:
            filtered = await api.get(
                "/v1/computers",
                params={**owner, "only_available": True, "computer_id": identity},
            )
            assert filtered.status_code == 200
            assert filtered.headers["x-total-count"] == str(count)
            assert [computer["id"] for computer in filtered.json()] == ([selected] if count else [])
        response = await api.get(
            "/v1/computers", params={**owner, "only_available": True, "offset": 1}
        )
        assert response.json() == [] and response.headers["x-total-count"] == "1"
    assert (await api.get("/v1/computers", params={"user_id": other_user["id"]})).status_code == 404
    assert (
        await api.get("/v1/computers", params={"user_id": user["id"], "company_id": company["id"]})
    ).status_code == 422


async def test_inventory_reports_only_the_requests_verified_membership(
    api, other_api, other_user, company, company_computer
):
    """Return the current membership on denied resource reads and omit it after membership loss."""
    created = await api.post(
        "/v1/memberships",
        json={
            "company_id": company["id"],
            "user_id": other_user["id"],
            "role": "user",
            "permissions": ["members.read"],
        },
    )
    assert created.status_code == 201, created.text
    membership_id = created.json()["id"]
    company_path = f"/v1/companies/{company['id']}"
    metadata = await other_api.get(company_path)
    assert metadata.status_code == 200
    assert metadata.json()["my_membership_id"] == membership_id
    assert int(metadata.headers["x-computer-pool-check-revision"]) >= 0
    team = await other_api.get("/v1/memberships", params={"company_id": company["id"]})
    assert team.status_code == 200
    assert team.headers["x-organization-membership-id"] == membership_id
    assert int(team.headers["x-computer-pool-check-revision"]) >= int(
        metadata.headers["x-computer-pool-check-revision"]
    )
    summary = await api.get(f"{company_path}/resources/summary")
    assert summary.status_code == 200
    assert summary.headers["x-organization-membership-id"] == company["my_membership_id"]
    assert int(summary.headers["x-computer-pool-check-revision"]) >= 0
    requests = [
        ("/v1/computers", {"company_id": company["id"]}),
        (f"/v1/computers/{company_computer['id']}", {}),
        (f"{company_path}/resources/pool-history", {}),
        (f"{company_path}/resources/pool-overview", {}),
        (f"{company_path}/resources/pool-snapshot", {}),
        (f"{company_path}/resources/summary", {}),
    ]
    for route, params in requests:
        allowed = await api.get(route, params=params)
        assert allowed.status_code == 200
        assert allowed.headers["x-organization-membership-id"] == company["my_membership_id"]
        assert allowed.headers["x-organization-id"] == company["id"]
        denied = await other_api.get(route, params=params)
        assert denied.status_code == 403
        assert denied.headers["x-organization-membership-id"] == membership_id
        assert denied.headers["x-organization-id"] == company["id"]
        revision = "x-computer-pool-check-revision"
        if route.startswith(company_path):
            assert int(denied.headers[revision]) >= int(metadata.headers[revision])
        elif not params:
            assert int(allowed.headers[revision]) >= 0
            assert int(denied.headers[revision]) >= int(allowed.headers[revision])
            assert allowed.headers["x-computer-read-allowed"] == "true"
            assert denied.headers["x-computer-read-allowed"] == "false"

    changed = await api.patch(
        f"/v1/memberships/{membership_id}", json={"permissions": ["resources.manage"]}
    )
    assert changed.status_code == 200, changed.text
    denied_team = await other_api.get("/v1/memberships", params={"company_id": company["id"]})
    assert denied_team.status_code == 403
    assert denied_team.headers["x-organization-membership-id"] == membership_id
    assert int(denied_team.headers[revision]) > int(team.headers[revision])
    assert (await api.delete(f"/v1/memberships/{membership_id}")).status_code == 204
    missing = await other_api.get(company_path)
    assert missing.status_code == 404
    revision = "x-computer-pool-check-revision"
    assert int(missing.headers[revision]) > int(metadata.headers[revision])
    assert "x-organization-membership-id" not in missing.headers
    assert "x-organization-id" not in missing.headers
    unavailable_team = await other_api.get("/v1/memberships", params={"company_id": company["id"]})
    assert unavailable_team.status_code == 404
    assert int(unavailable_team.headers[revision]) >= int(missing.headers[revision])
    assert "x-organization-membership-id" not in unavailable_team.headers
    assert "x-organization-id" not in unavailable_team.headers
    for route, params in requests:
        unavailable = await other_api.get(route, params=params)
        assert unavailable.status_code == 404
        assert "x-organization-membership-id" not in unavailable.headers
        assert "x-organization-id" not in unavailable.headers
        if route.startswith(company_path):
            assert int(unavailable.headers[revision]) >= int(missing.headers[revision])
        else:
            assert revision not in unavailable.headers


async def test_empty_history_validation_and_owner_isolation(
    api, user, company, other_api, dashboard_clock
):
    """Bound query windows, exclude future history and authorize each owner independently."""
    clock = dashboard_clock
    path = f"/v1/users/{user['id']}/resources/availability-history"
    period = {"from": (clock.now - timedelta(days=7)).isoformat(), "to": clock.now.isoformat()}
    report = (await api.get(path, params=period)).json()
    assert all(point["cpu_millis"] == point["memory_bytes"] == 0 for point in report["points"])
    assert (await api.get(path)).json() == report
    invalid = [
        {"from": period["from"]},
        {"to": period["to"]},
        {"from": clock.now.isoformat(), "to": clock.now.isoformat()},
        {"from": "2026-01-01", "to": clock.now.isoformat()},
        {"from": (clock.now - timedelta(days=32)).isoformat(), "to": clock.now.isoformat()},
        {"from": "0001-01-01T00:00:00+12:00", "to": "0001-01-02T00:00:00Z"},
    ]
    for bounds in invalid:
        assert (await api.get(path, params=bounds)).status_code == 422
    assert (await other_api.get(path, params=period)).status_code == 404
    company_path = f"/v1/companies/{company['id']}/resources/availability-history"
    chart = await api.get(company_path, params=period)
    missing = await other_api.get(company_path, params=period)
    assert chart.status_code == 200 and missing.status_code == 404
    assert (await api.get(company_path)).json() == chart.json()
    for bounds in invalid:
        assert (await api.get(company_path, params=bounds)).status_code == 422
    revision = "x-computer-pool-check-revision"
    assert int(missing.headers[revision]) >= int(chart.headers[revision])
    assert chart.headers["x-organization-membership-id"] == company["my_membership_id"]
    assert "x-organization-membership-id" not in missing.headers
    future = {
        "from": (clock.now + timedelta(days=1)).isoformat(),
        "to": (clock.now + timedelta(days=2)).isoformat(),
    }
    assert (await api.get(path, params=future)).json()["points"] == []


async def test_history_coalesces_instant_changes_and_keeps_real_reservations(
    api, user, computer, run_task, dashboard_clock
):
    """Zero-duration changes cannot add capacity; a continuing lease retains task reservations."""
    clock = dashboard_clock
    started = clock.now
    clock.now += timedelta(seconds=1)
    for total in [3000, 2000]:
        response = await api.patch(f"/v1/computers/{computer['id']}", json={"cpu_millis": total})
        assert response.status_code == 200, response.text
    clock.now += timedelta(seconds=1)
    report = (
        await api.get(
            f"/v1/users/{user['id']}/resources/availability-history",
            params={"from": started.isoformat(), "to": clock.now.isoformat()},
        )
    ).json()
    assert len(report["points"]) == 2
    for point in report["points"]:
        assert point["cpu_millis"] == 2000 and point["memory_bytes"] == 2048
        assert point["cpu_occupied_millis"] == 1000
        assert point["memory_occupied_bytes"] == 1024


async def test_organization_pool_history_excludes_offline_computers(
    api, other_api, other_user, company, company_agent, dashboard_clock
):
    """Offline inventory contributes to neither offered capacity nor occupancy."""
    clock = dashboard_clock
    active = company_agent["computer"]
    offline_cpu, offline_memory = 6000, 4 * 1024**3
    clock.now += timedelta(seconds=2)
    response = await api.post(
        "/v1/computers",
        json={
            "company_id": company["id"],
            "os": "linux",
            "architecture": "amd64",
            "host_os": "linux",
            "host_architecture": "x86_64",
            "runtime": "oci",
            "cpu_millis": offline_cpu,
            "memory_bytes": offline_memory,
            "disk_bytes": 8192,
        },
    )
    assert response.status_code == 201, response.text
    clock.now += timedelta(seconds=2)
    path = f"/v1/companies/{company['id']}/resources/pool-history"
    report = await api.get(path)
    assert report.status_code == 200, report.text
    assert report.headers["x-organization-membership-id"] == company["my_membership_id"]
    revision = "x-computer-pool-check-revision"
    assert int(report.headers[revision]) > 0
    points = report.json()["points"]
    assert points[-1]["cpu_millis"] == active["cpu_millis"]
    assert points[-1]["memory_bytes"] == active["memory_bytes"]
    assert points[-1]["cpu_occupied_millis"] == 0
    assert points[-1]["memory_occupied_bytes"] == 0
    assert max(point["cpu_millis"] for point in points) == active["cpu_millis"]
    assert max(point["memory_bytes"] for point in points) == active["memory_bytes"]
    assert all(point["cpu_millis"] < offline_cpu for point in points)
    missing = await other_api.get(path)
    assert missing.status_code == 404
    assert int(missing.headers[revision]) >= int(report.headers[revision])
    assert "x-organization-membership-id" not in missing.headers
    assert "x-organization-id" not in missing.headers
    member = await api.post(
        "/v1/memberships",
        json={
            "company_id": company["id"],
            "user_id": other_user["id"],
            "role": "user",
            "permissions": ["members.read"],
        },
    )
    assert member.status_code == 201, member.text
    denied = await other_api.get(path)
    assert denied.status_code == 403
    membership_id = member.json()["id"]
    assert denied.headers["x-organization-membership-id"] == membership_id
    assert int(denied.headers[revision]) > int(report.headers[revision])
    grant = await api.patch(
        f"/v1/memberships/{membership_id}", json={"permissions": ["resources.read"]}
    )
    assert grant.status_code == 200, grant.text
    allowed = await other_api.get(path)
    assert allowed.status_code == 200, allowed.text
    assert allowed.headers["x-organization-membership-id"] == membership_id
    assert int(allowed.headers[revision]) > int(denied.headers[revision])


async def test_org_pool_history_is_zero_without_available_computers(
    api, app, company, dashboard_clock
):
    """An empty company or a company with only offline computers has no capacity."""
    path = f"/v1/companies/{company['id']}/resources/pool-history"
    empty = (await api.get(path)).json()
    assert empty["points"]
    assert all(
        point[field] == 0
        for point in empty["points"]
        for field in (
            "cpu_millis",
            "memory_bytes",
            "cpu_occupied_millis",
            "memory_occupied_bytes",
        )
    )
    assert empty["sampled"] is False

    created = await api.post(
        "/v1/computers",
        json={
            "company_id": company["id"],
            "os": "linux",
            "architecture": "amd64",
            "host_os": "linux",
            "host_architecture": "x86_64",
            "runtime": "oci",
            "cpu_millis": 6000,
            "memory_bytes": 4096,
            "disk_bytes": 8192,
        },
    )
    assert created.status_code == 201, created.text
    dashboard_clock.now += timedelta(seconds=1)
    offline = (await api.get(path)).json()
    assert offline["points"]
    assert all(
        point[field] == 0
        for point in offline["points"]
        for field in (
            "cpu_millis",
            "memory_bytes",
            "cpu_occupied_millis",
            "memory_occupied_bytes",
        )
    )
    assert offline["points"][-1]["at"] == offline["to_time"]
    assert offline["sampled"] is False


async def test_org_pool_history_does_not_invent_data_before_a_future_baseline(
    api, app, company, company_agent, dashboard_clock
):
    """A baseline ahead of the app clock leaves history explicitly unavailable."""
    async with app.state.db.write() as session:
        baseline = await session.get(AvailabilityBaseline, 1)
        baseline.available_from = dashboard_clock.now + timedelta(hours=1)
    history = (await api.get(f"/v1/companies/{company['id']}/resources/pool-history")).json()
    assert history["points"] == []
    assert history["sampled"] is False


async def test_org_pool_history_excludes_online_without_a_session(
    api, app, company, dashboard_clock
):
    """An online computer without a live session is not schedulable capacity."""
    created = await api.post(
        "/v1/computers",
        json={
            "company_id": company["id"],
            "os": "linux",
            "architecture": "amd64",
            "host_os": "linux",
            "host_architecture": "x86_64",
            "runtime": "oci",
            "cpu_millis": 6000,
            "memory_bytes": 4096,
            "disk_bytes": 8192,
        },
    )
    assert created.status_code == 201, created.text
    computer_id = created.json()["id"]
    async with app.state.db.write() as session:
        computer = await session.get(Computer, computer_id)
        computer.online = True
        computer.session_id = None
        computer.lease_expires_at = dashboard_clock.now + timedelta(hours=1)
    dashboard_clock.now += timedelta(seconds=1)
    history = (await api.get(f"/v1/companies/{company['id']}/resources/pool-history")).json()
    assert all(
        point[field] == 0
        for point in history["points"]
        for field in (
            "cpu_millis",
            "memory_bytes",
            "cpu_occupied_millis",
            "memory_occupied_bytes",
        )
    )


async def test_org_pool_history_tracks_target_capacity_and_active_reservations(
    api, client, company, company_agent, dashboard_clock
):
    """Use min(inventory, target) for capacity and reservations for the occupied series."""
    clock = dashboard_clock
    worker = company_agent["computer"]
    offline = await api.post(
        "/v1/computers",
        json={
            "company_id": company["id"],
            "os": "linux",
            "architecture": "amd64",
            "host_os": "linux",
            "host_architecture": "x86_64",
            "runtime": "oci",
            "cpu_millis": 6000,
            "memory_bytes": 4 * 1024**3,
            "disk_bytes": 8192,
        },
    )
    assert offline.status_code == 201, offline.text
    path = f"/v1/companies/{company['id']}/resources/pool-history"

    capacity = {
        "revision": 0,
        "accepting_work": True,
        "mode": "idle",
        "cpu_millis": 1000,
        "memory_bytes": 1024,
        "disk_bytes": 8192,
        "default_isolation": "shared",
        "network_enabled": False,
        "internet_only": True,
        "running_commands": 0,
        "cpu_used_millis": 0,
        "memory_used_bytes": 0,
    }
    reported = await client.post(
        "/agent/v1/capacity",
        headers={**company_agent["headers"], "Idempotency-Key": str(uuid4())},
        json=capacity,
    )
    assert reported.status_code == 200, reported.text
    clock.now += timedelta(seconds=1)
    history = (await api.get(path)).json()
    assert history["points"][-1]["cpu_millis"] == 1000
    assert history["points"][-1]["memory_bytes"] == 1024
    assert history["points"][-1]["cpu_occupied_millis"] == 0
    assert history["points"][-1]["memory_occupied_bytes"] == 0
    assert all(point["cpu_millis"] <= 1000 for point in history["points"])
    for point in history["points"]:
        assert point["cpu_total_millis"] == point["cpu_millis"]
        assert point["memory_total_bytes"] == point["memory_bytes"]
        assert point["cpu_free_millis"] == point["cpu_millis"] - point["cpu_occupied_millis"]
        assert point["memory_free_bytes"] == point["memory_bytes"] - point["memory_occupied_bytes"]

    artifact = await api.post(
        "/v1/artifacts",
        params={"filename": "state.tar", "company_id": company["id"]},
        content=b"initial state",
    )
    assert artifact.status_code == 201, artifact.text
    requested = await api.post(
        "/v1/isolates/test-managed",
        headers={"Idempotency-Key": str(uuid4())},
        json={
            "company_id": company["id"],
            "state_artifact_id": artifact.json()["id"],
            "image": "python:3.12",
            "os": "linux",
            "architecture": "amd64",
            "runtime": "oci",
            "cpu_millis": 1000,
            "memory_bytes": 1024,
            "disk_bytes": 4096,
        },
    )
    assert requested.status_code == 202, requested.text
    isolate = requested.json()
    for _ in range(500):
        state = (await api.get(f"/v1/isolates/{isolate['id']}")).json()
        if state["reserved"]:
            break
        await asyncio.sleep(0.02)
    else:
        pytest.fail(f"Isolate was not reserved in time: {state}")
    assert state["reserved"] is True
    clock.now += timedelta(seconds=1)
    history = (await api.get(path)).json()
    assert history["sampled"] is False
    assert any(
        point["cpu_millis"] == 1000 and point["cpu_occupied_millis"] == 0
        for point in history["points"][:-1]
    )
    assert any(
        point["cpu_millis"] == 1000 and point["cpu_occupied_millis"] == 1000
        for point in history["points"][:-1]
    )
    assert history["points"][-1]["cpu_millis"] == 1000
    assert history["points"][-1]["cpu_occupied_millis"] == 1000
    assert history["points"][-1]["memory_bytes"] == 1024
    assert history["points"][-1]["memory_occupied_bytes"] == 1024

    disabled_at = clock.now
    assert (
        await api.patch(f"/v1/computers/{worker['id']}", json={"enabled": False})
    ).status_code == 200
    clock.now += timedelta(seconds=1)
    history = (await api.get(path)).json()
    assert history["points"][-2]["at"] == disabled_at.isoformat().replace("+00:00", "Z")
    assert history["points"][-2]["cpu_millis"] == 0
    assert history["points"][-2]["cpu_occupied_millis"] == 0
    assert history["points"][-1]["cpu_millis"] == 0
    assert history["points"][-1]["cpu_occupied_millis"] == 0
    assert history["points"][-1]["memory_bytes"] == 0
    assert history["points"][-1]["memory_occupied_bytes"] == 0

    enabled_at = clock.now
    assert (
        await api.patch(f"/v1/computers/{worker['id']}", json={"enabled": True})
    ).status_code == 200
    clock.now += timedelta(seconds=1)
    history = (await api.get(path)).json()
    assert history["points"][-2]["at"] == enabled_at.isoformat().replace("+00:00", "Z")
    assert history["points"][-2]["cpu_millis"] == 1000
    assert history["points"][-2]["cpu_occupied_millis"] == 1000
    assert history["points"][-1]["cpu_millis"] == 1000
    assert history["points"][-1]["cpu_occupied_millis"] == 1000

    for revision, accepting in [(1, False), (2, True)]:
        accepting_at = clock.now
        response = await client.post(
            "/agent/v1/capacity",
            headers={**company_agent["headers"], "Idempotency-Key": str(uuid4())},
            json={**capacity, "revision": revision, "accepting_work": accepting},
        )
        assert response.status_code == 200, response.text
        clock.now += timedelta(seconds=1)
        history = (await api.get(path)).json()
        expected_cpu, expected_memory = (1000, 1024) if accepting else (0, 0)
        assert history["points"][-2]["at"] == accepting_at.isoformat().replace("+00:00", "Z")
        assert history["points"][-2]["cpu_millis"] == expected_cpu
        assert history["points"][-2]["cpu_occupied_millis"] == expected_cpu
        assert history["points"][-1]["cpu_millis"] == expected_cpu
        assert history["points"][-1]["cpu_occupied_millis"] == expected_cpu
        assert history["points"][-1]["memory_bytes"] == expected_memory
        assert history["points"][-1]["memory_occupied_bytes"] == expected_memory

    node = (await api.get(f"/v1/computers/{worker['id']}")).json()
    clock.now = datetime.fromisoformat(node["lease_expires_at"])
    history = (await api.get(path)).json()
    assert history["points"][-1]["at"] == history["to_time"]
    assert history["points"][-1]["cpu_millis"] == 0
    assert history["points"][-1]["cpu_occupied_millis"] == 0


async def test_org_pool_history_sums_capacity_and_reservations_across_computers(
    api, app, client, company, company_agent, dashboard_clock
):
    """Aggregate each available computer's target and reservations independently."""
    clock = dashboard_clock
    first = company_agent["computer"]
    created = await api.post(
        "/v1/computers",
        json={
            "company_id": company["id"],
            "os": "linux",
            "architecture": "amd64",
            "host_os": "linux",
            "host_architecture": "x86_64",
            "runtime": "oci",
            "cpu_millis": 4000,
            "memory_bytes": 4096,
            "disk_bytes": 8192,
        },
    )
    assert created.status_code == 201, created.text
    second = created.json()
    credential = await api.post(f"/v1/computers/{second['id']}/credentials")
    assert credential.status_code == 201, credential.text
    handshake = await client.post(
        "/agent/v1/session",
        headers={
            "Authorization": "Bearer " + credential.json()["token"],
            "Idempotency-Key": str(uuid4()),
        },
        json={"clean_start": True},
    )
    assert handshake.status_code == 200, handshake.text

    sync_at = clock.now
    async with app.state.db.write() as session:
        values = {
            first["id"]: (1000, 1024, 500, 512),
            second["id"]: (2000, 2048, 1500, 1024),
        }
        for computer_id, (cpu, memory, occupied_cpu, occupied_memory) in values.items():
            computer = await session.get(Computer, computer_id)
            computer.target_cpu, computer.target_memory = cpu, memory
            computer.resource(CPU_RESOURCE_ID).occupied = occupied_cpu
            computer.resource(MEMORY_RESOURCE_ID).occupied = occupied_memory
            await sync_capacity(session, computer, clock.now)
    clock.now += timedelta(seconds=1)

    path = f"/v1/companies/{company['id']}/resources/pool-history"
    history = (await api.get(path)).json()
    previous = history["points"][-2]
    assert previous["at"] == sync_at.isoformat().replace("+00:00", "Z")
    assert (
        previous["cpu_millis"],
        previous["memory_bytes"],
        previous["cpu_occupied_millis"],
        previous["memory_occupied_bytes"],
    ) == (3000, 3072, 2000, 1536)
    latest = history["points"][-1]
    assert latest["at"] == history["to_time"]
    assert latest["cpu_millis"] == 3000
    assert latest["memory_bytes"] == 3072
    assert latest["cpu_occupied_millis"] == 2000
    assert latest["memory_occupied_bytes"] == 1536


async def test_org_pool_history_clamps_quota_to_inventory_and_keeps_occupancy(
    api, app, company, company_agent, dashboard_clock
):
    """A target above inventory is capped; a zero target still reports reservations."""
    computer_id = company_agent["computer"]["id"]
    target_at = dashboard_clock.now
    async with app.state.db.write() as session:
        computer = await session.get(Computer, computer_id)
        computer.target_cpu = 9000
        computer.target_memory = 4 * 1024**3
        computer.resource(CPU_RESOURCE_ID).occupied = 500
        computer.resource(MEMORY_RESOURCE_ID).occupied = 512
        await sync_capacity(session, computer, dashboard_clock.now)
    dashboard_clock.now += timedelta(seconds=1)
    path = f"/v1/companies/{company['id']}/resources/pool-history"
    history = (await api.get(path)).json()
    previous = history["points"][-2]
    assert previous["at"] == target_at.isoformat().replace("+00:00", "Z")
    assert previous["cpu_millis"] == 2000
    assert previous["memory_bytes"] == 2048
    latest = history["points"][-1]
    assert latest["cpu_millis"] == 2000
    assert latest["memory_bytes"] == 2048
    assert latest["cpu_occupied_millis"] == 500
    assert latest["memory_occupied_bytes"] == 512

    zero_at = dashboard_clock.now
    async with app.state.db.write() as session:
        computer = await session.get(Computer, computer_id)
        computer.target_cpu = 0
        computer.target_memory = 0
        await sync_capacity(session, computer, dashboard_clock.now)
    dashboard_clock.now += timedelta(seconds=1)
    history = (await api.get(path)).json()
    previous = history["points"][-2]
    assert previous["at"] == zero_at.isoformat().replace("+00:00", "Z")
    assert previous["cpu_millis"] == 0
    assert previous["cpu_occupied_millis"] == 500
    latest = history["points"][-1]
    assert latest["cpu_millis"] == 0
    assert latest["memory_bytes"] == 0
    assert latest["cpu_occupied_millis"] == 500
    assert latest["memory_occupied_bytes"] == 512


async def test_org_history_records_reservation_release(
    api, app, company, company_agent, dashboard_clock
):
    """A reservation release leaves a historical step rather than only a new final point."""
    computer_id = company_agent["computer"]["id"]
    async with app.state.db.write() as session:
        computer = await session.get(Computer, computer_id)
        computer.target_cpu, computer.target_memory = 1000, 1024
        computer.resource(CPU_RESOURCE_ID).occupied = 1000
        computer.resource(MEMORY_RESOURCE_ID).occupied = 1024
        await sync_capacity(session, computer, dashboard_clock.now)
    dashboard_clock.now += timedelta(seconds=1)
    path = f"/v1/companies/{company['id']}/resources/pool-history"
    reserved = (await api.get(path)).json()["points"]
    assert any(
        point["cpu_millis"] == 1000 and point["cpu_occupied_millis"] == 1000 for point in reserved
    )

    release_at = dashboard_clock.now
    async with app.state.db.write() as session:
        computer = await session.get(Computer, computer_id)
        computer.resource(CPU_RESOURCE_ID).occupied = 0
        computer.resource(MEMORY_RESOURCE_ID).occupied = 0
        await sync_capacity(session, computer, dashboard_clock.now)
    dashboard_clock.now += timedelta(seconds=1)
    released = (await api.get(path)).json()["points"]
    assert any(
        point["cpu_millis"] == 1000 and point["cpu_occupied_millis"] == 1000
        for point in released[:-1]
    )
    assert released[-2]["at"] == release_at.isoformat().replace("+00:00", "Z")
    assert released[-2]["cpu_occupied_millis"] == 0
    assert released[-2]["memory_occupied_bytes"] == 0
    assert released[-1]["cpu_millis"] == 1000
    assert released[-1]["cpu_occupied_millis"] == 0
    assert released[-1]["memory_occupied_bytes"] == 0


async def test_org_pool_history_starts_when_capacity_tracking_begins(
    api, app, company, company_agent, dashboard_clock
):
    """Return no fabricated data before the capacity baseline and start exactly there."""
    now = dashboard_clock.now
    path = f"/v1/companies/{company['id']}/resources/pool-history"
    async with app.state.db.write() as session:
        baseline = await session.get(AvailabilityBaseline, 1)
        baseline.available_from = now

    pending = await api.get(path)
    assert pending.status_code == 200, pending.text
    assert pending.json()["points"] == []

    dashboard_clock.now = now + timedelta(seconds=2)
    available = await api.get(path)
    assert available.status_code == 200, available.text
    points = available.json()["points"]
    assert datetime.fromisoformat(points[0]["at"]) == now
    assert points[0]["cpu_millis"] == company_agent["computer"]["cpu_millis"]
    assert points[0]["memory_bytes"] == company_agent["computer"]["memory_bytes"]
    assert points[-1]["at"] == available.json()["to_time"]


async def test_org_history_reads_all_capacity_revisions(
    api, company, company_agent, dashboard_clock
):
    """Apply every capacity revision and preserve chronological capacity without reservations."""
    computer = company_agent["computer"]["id"]
    for cpu in [4000, 5000]:
        dashboard_clock.now += timedelta(seconds=1)
        update = await api.patch(f"/v1/computers/{computer}", json={"cpu_millis": cpu})
        assert update.status_code == 200, update.text
    dashboard_clock.now += timedelta(seconds=1)

    response = await api.get(f"/v1/companies/{company['id']}/resources/pool-history")
    assert response.status_code == 200, response.text
    assert response.json()["sampled"] is False
    points = response.json()["points"]
    assert [(row["cpu_millis"], row["cpu_occupied_millis"]) for row in points] == [
        (0, 0),
        (2000, 0),
        (4000, 0),
        (5000, 0),
        (5000, 0),
    ]


async def test_org_history_preserves_capacity_extremes_after_2000_intervals(
    api, app, company, company_agent, dashboard_clock
):
    """A busy window keeps late capacity and reservation extremes after downsampling."""
    computer_id = company_agent["computer"]["id"]
    start = dashboard_clock.now
    count, cpu_peak, memory_peak = 2105, 2073, 51
    end = start + timedelta(seconds=count)
    async with app.state.db.write() as session:
        (await session.get(AvailabilityBaseline, 1)).available_from = start
        computer = await session.get(Computer, computer_id)
        computer.lease_expires_at = end + timedelta(minutes=1)
        await session.execute(
            update(CapacityInterval)
            .where(CapacityInterval.computer_id == computer_id)
            .values(closed=True, ends_at=start)
        )
        await session.execute(
            insert(CapacityInterval),
            [
                dict(
                    id=str(uuid4()),
                    computer_id=computer_id,
                    company_id=company["id"],
                    closed=True,
                    starts_at=start + timedelta(seconds=step),
                    ends_at=start + timedelta(seconds=step + 1),
                    created_at=start + timedelta(seconds=step),
                    cpu_millis=18000 if step == cpu_peak else 3000 + (step % 2) * 1000,
                    memory_bytes=4096,
                    cpu_occupied_millis=9000 if step == cpu_peak else (step % 2) * 1000,
                    memory_occupied_bytes=3500 if step == memory_peak else (step % 2) * 1024,
                )
                for step in range(1, count + 1)
            ],
        )
    dashboard_clock.now = end
    result = await api.get(f"/v1/companies/{company['id']}/resources/pool-history")
    assert result.status_code == 200, result.text
    chart = result.json()
    assert chart["sampled"] is True
    peak = max(chart["points"], key=lambda point: point["cpu_millis"])
    assert peak["cpu_millis"] == 18000
    assert peak["cpu_occupied_millis"] == 9000
    assert datetime.fromisoformat(peak["at"]) == start + timedelta(seconds=cpu_peak)
    memory = max(chart["points"], key=lambda point: point["memory_occupied_bytes"])
    assert memory["memory_occupied_bytes"] == 3500
    assert datetime.fromisoformat(memory["at"]) == start + timedelta(seconds=memory_peak)
    assert chart["points"][-1]["cpu_millis"] == 2000
    assert chart["points"][-1]["memory_bytes"] == 2048


async def test_org_history_reports_current_capacity_and_half_open_lease(
    api, company, company_agent, dashboard_clock
):
    """The final point excludes capacity and reservations after the lease expires."""
    computer = company_agent["computer"]["id"]
    node = (await api.get(f"/v1/computers/{computer}")).json()
    dashboard_clock.now = datetime.fromisoformat(node["lease_expires_at"])
    assert (
        await api.patch(f"/v1/computers/{computer}", json={"cpu_millis": 5000})
    ).status_code == 200
    history = (await api.get(f"/v1/companies/{company['id']}/resources/pool-history")).json()
    assert history["points"][-2]["cpu_millis"] == 2000
    assert history["points"][-2]["cpu_occupied_millis"] == 0
    assert history["points"][-1]["at"] == history["to_time"]
    assert history["points"][-1]["cpu_millis"] == 0
    assert history["points"][-1]["memory_bytes"] == 0
    assert history["points"][-1]["cpu_occupied_millis"] == 0
    assert history["points"][-1]["memory_occupied_bytes"] == 0
    summary = (await api.get(f"/v1/companies/{company['id']}/resources/pool-summary")).json()[
        "available"
    ]
    assert summary["computer_count"] == 0 and summary["resources"] == []
    assert history["points"][-1]["at"] == summary["as_of"]


async def test_personal_snapshot_reports_capacity_at_the_exact_expiry(
    api, user, agent, dashboard_clock
):
    """Keep the latest capacity reading aligned with the overview at the lease boundary."""
    computer = (await api.get(f"/v1/computers/{agent['computer']['id']}")).json()
    dashboard_clock.now = datetime.fromisoformat(computer["lease_expires_at"])
    report = await api.get(f"/v1/users/{user['id']}/resources/pool-snapshot")
    assert report.status_code == 200, report.text
    snapshot = report.json()
    overview, chart = snapshot["overview"], snapshot["history"]
    assert overview["inventory"]["computer_count"] == 1
    assert overview["available"]["computer_count"] == 0
    assert chart["to_time"] == overview["available"]["as_of"]
    assert chart["points"][-1]["cpu_millis"] == 0
    assert chart["points"][-1]["memory_bytes"] == 0
    assert chart["points"][-2]["cpu_millis"] == 2000


async def test_organization_snapshot_reports_capacity_at_the_exact_expiry(
    api, company, company_agent, dashboard_clock
):
    """Keep the organization snapshot aligned with the overview at the lease boundary."""
    computer = (await api.get(f"/v1/computers/{company_agent['computer']['id']}")).json()
    dashboard_clock.now = datetime.fromisoformat(computer["lease_expires_at"])
    report = await api.get(f"/v1/companies/{company['id']}/resources/pool-snapshot")
    assert report.status_code == 200, report.text
    snapshot = report.json()
    overview, chart = snapshot["overview"], snapshot["history"]
    assert overview["inventory"]["computer_count"] == 1
    assert overview["available"]["computer_count"] == 0
    assert chart["to_time"] == overview["available"]["as_of"] == chart["as_of"]
    assert chart["points"][-1]["at"] == chart["to_time"]
    assert chart["points"][-1]["cpu_millis"] == 0
    assert chart["points"][-1]["memory_bytes"] == 0
    assert chart["points"][-2]["cpu_millis"] == 2000


async def test_personal_snapshot_does_not_invent_history_before_the_baseline(api, user, app, clock):
    """Allow a current overview before an interval of known history has elapsed."""
    async with app.state.db.write() as session:
        baseline = await session.get(AvailabilityBaseline, 1)
        baseline.available_from = clock.now
    report = await api.get(f"/v1/users/{user['id']}/resources/pool-snapshot")
    assert report.status_code == 200, report.text
    snapshot = report.json()
    assert snapshot["overview"]["inventory"]["computer_count"] == 0
    assert snapshot["history"]["points"] == []


async def test_org_history_uses_one_snapshot_during_a_concurrent_resize(
    api, company, company_agent, dashboard_clock, monkeypatch
):
    """An inventory write between the two reads cannot alter half the report."""
    sampled = asyncio.Event()
    release = asyncio.Event()
    read_intervals = resource_history.capacity_history

    async def paused(*args, **kwargs):
        result = await read_intervals(*args, **kwargs)
        sampled.set()
        await release.wait()
        return result

    monkeypatch.setattr(resource_history, "capacity_history", paused)
    dashboard_clock.now += timedelta(seconds=3)
    path = f"/v1/companies/{company['id']}/resources/pool-history"
    reading = asyncio.create_task(api.get(path))
    try:
        await asyncio.wait_for(sampled.wait(), timeout=5)
        computer = company_agent["computer"]["id"]
        response = await api.patch(f"/v1/computers/{computer}", json={"cpu_millis": 1000})
        assert response.status_code == 200, response.text
    finally:
        release.set()
        report = await reading
    assert report.status_code == 200, report.text
    assert report.json()["points"][-1]["cpu_millis"] == 2000
    assert report.json()["points"][-1]["cpu_occupied_millis"] == 0


@pytest.mark.parametrize(
    "scope",
    [
        "personal",
        "personal-snapshot",
        "organization",
        "organization-summary",
        "organization-snapshot",
    ],
)
async def test_pool_summary_reads_both_views_from_one_snapshot(
    api, other_api, user, agent, company, company_agent, dashboard_clock, monkeypatch, scope
):
    """Keep totals, counts and the personal preview together during concurrent changes."""
    sampled = asyncio.Event()
    release = asyncio.Event()
    summarize = resource_history.pool_resource_totals

    async def paused(*args, **kwargs):
        result = await summarize(*args, **kwargs)
        sampled.set()
        await release.wait()
        return result

    organization = scope.startswith("organization")
    scope_path = f"companies/{company['id']}" if organization else f"users/{user['id']}"
    report_kind = {
        "organization-summary": "summary",
        "personal-snapshot": "snapshot",
        "organization-snapshot": "snapshot",
    }.get(scope, "overview")
    path = f"/v1/{scope_path}/resources/pool-{report_kind}"
    denied = await other_api.get(path)
    assert denied.status_code == 404
    assert "x-organization-membership-id" not in denied.headers
    monkeypatch.setattr(resource_history, "pool_resource_totals", paused)
    reading = asyncio.create_task(api.get(path))
    try:
        await asyncio.wait_for(sampled.wait(), timeout=5)
        computer = (company_agent if organization else agent)["computer"]["id"]
        response = await api.patch(f"/v1/computers/{computer}", json={"cpu_millis": 4000})
        assert response.status_code == 200, response.text
        added = await api.post(
            "/v1/computers",
            json={
                **({"company_id": company["id"]} if organization else {}),
                "os": "linux",
                "architecture": "arm64",
                "host_os": "linux",
                "host_architecture": "x86_64",
                "runtime": "docker",
                "cpu_millis": 1000,
                "memory_bytes": 2048,
                "disk_bytes": 4096,
            },
        )
        assert added.status_code == 201, added.text
    finally:
        release.set()
        response = await reading
    assert response.status_code == 200, response.text
    if organization and report_kind != "summary":
        assert response.headers["x-organization-membership-id"] == company["my_membership_id"]
    snapshot = response.json()
    report = snapshot["overview"] if report_kind == "snapshot" else snapshot
    assert report["inventory"]["as_of"] == report["available"]["as_of"]
    assert report["inventory"]["computer_count"] == report["available"]["computer_count"] == 1
    for view in ["inventory", "available"]:
        assert (
            next(row for row in report[view]["resources"] if row["code"] == "cpu")["free"] == 2000
        )
    if report_kind != "summary":
        assert [(row["id"], row["cpu_millis"]) for row in report["computers"]] == [(computer, 2000)]
    if report_kind == "snapshot":
        assert snapshot["history"]["to_time"] == report["inventory"]["as_of"]
        assert snapshot["history"]["points"][-1]["cpu_millis"] == 2000
    refreshed = (await api.get(path)).json()
    updated = refreshed["overview"] if report_kind == "snapshot" else refreshed
    assert updated["inventory"]["computer_count"] == 2
    assert updated["available"]["computer_count"] == 1
    assert (
        next(row for row in updated["available"]["resources"] if row["code"] == "cpu")["free"]
        == 4000
    )
    if report_kind != "summary":
        assert updated["check_revision"] > report["check_revision"]
        assert {row["id"]: row["cpu_millis"] for row in updated["computers"]} == {
            computer: 4000,
            added.json()["id"]: 1000,
        }
    if report_kind == "snapshot":
        assert refreshed["history"]["points"][-1]["cpu_millis"] == 4000


async def test_org_summary_keeps_exact_totals_and_per_computer_free_capacity(
    api, app, company, dashboard_clock
):
    """Combined aggregates agree with the individual reports above the signed 64-bit range."""
    computers = []
    for index in range(10):
        created = await api.post(
            "/v1/computers",
            json={
                "company_id": company["id"],
                "os": "linux",
                "architecture": "arm64",
                "host_os": "linux",
                "host_architecture": "x86_64",
                "runtime": "docker",
                "cpu_millis": 4000,
                "memory_bytes": 2**60 - index,
                "disk_bytes": 4096,
            },
        )
        assert created.status_code == 201, created.text
        computers.append(created.json()["id"])
    async with app.state.db.write() as session:
        for index, computer_id in enumerate(computers[:-1]):
            computer = await session.get(Computer, computer_id)
            computer.online = True
            computer.session_id = computer_id
            computer.lease_expires_at = dashboard_clock.now + timedelta(minutes=30)
            computer.target_cpu = 1000
            computer.resource(CPU_RESOURCE_ID).occupied = 1500 if index == 0 else 250

    base = f"/v1/companies/{company['id']}/resources"
    combined = await api.get(base + "/pool-summary")
    assert combined.status_code == 200, combined.text
    pools = combined.json()
    for name, only_available, count in [("inventory", False, 10), ("available", True, 9)]:
        individual = await api.get(base + "/summary", params={"only_available": only_available})
        assert individual.status_code == 200, individual.text
        assert pools[name] == individual.json()
        assert pools[name]["computer_count"] == count
        memory = next(row for row in pools[name]["resources"] if row["code"] == "memory")
        assert memory["total"] == sum(2**60 - index for index in range(count)) > 2**63
    available_cpu = next(row for row in pools["available"]["resources"] if row["code"] == "cpu")
    assert available_cpu["free"] == 8 * 750
    history = (await api.get(base + "/pool-history")).json()
    assert history["points"][-1]["cpu_free_millis"] == available_cpu["free"]
    available_memory = next(
        row for row in pools["available"]["resources"] if row["code"] == "memory"
    )
    assert history["points"][-1]["memory_free_bytes"] == available_memory["free"]


async def test_both_pool_query_strategies_agree_with_custom_resources_and_lease_expiry(
    api, app, company, company_agent, dashboard_clock
):
    """Exercise SQL and Python aggregation and both range shapes on each database in CI."""
    computer = company_agent["computer"]["id"]
    dashboard_clock.now += timedelta(seconds=1)
    resized = await api.patch(f"/v1/computers/{computer}", json={"cpu_millis": 3000})
    assert resized.status_code == 200, resized.text
    async with app.state.db.write() as session:
        accelerator = ResourceType(name="Accelerator", code="accelerator", unit="device")
        session.add(accelerator)
        await session.flush()
        session.add(
            ComputerResource(
                computer_id=computer, resource_type_id=accelerator.id, total=10, occupied=3
            )
        )

    async with app.state.db.read(snapshot=True) as session:
        for elapsed, capacity in ((timedelta(seconds=1), 3000), (timedelta(hours=2), 0)):
            now = dashboard_clock.now + elapsed
            results = []
            for database in ("sqlite", "postgresql"):
                # Use the real connection for SQL execution and vary only the strategy selector.
                strategy = SimpleNamespace(
                    bind=SimpleNamespace(dialect=SimpleNamespace(name=database)),
                    execute=session.execute,
                    scalar=session.scalar,
                    scalars=session.scalars,
                    get=session.get,
                )
                summary = await resource_history.pool_summary(strategy, (None, company["id"]), now)
                history = await resource_history.pool_history(strategy, company["id"], now)
                results.append((summary, history))
            assert results[0] == results[1]
            summary, history = results[0]
            custom = next(
                row for row in summary["inventory"]["resources"] if row["code"] == "accelerator"
            )
            assert custom["total"] == 10 and custom["free"] == 7
            assert history["points"][-1]["cpu_millis"] == capacity
            assert history["points"][-1]["cpu_occupied_millis"] == 0


async def test_org_history_keeps_a_multi_resource_update_in_one_point(
    api, app, company, company_agent, dashboard_clock, monkeypatch
):
    """Update CPU and memory within the same visible step even while the clock moves."""
    dashboard_clock.now += timedelta(seconds=1)
    start = dashboard_clock.now

    def tick():
        dashboard_clock.now += timedelta(milliseconds=25)
        return dashboard_clock.now

    with monkeypatch.context() as patch:
        patch.setattr(app.state, "clock", tick)
        computer = company_agent["computer"]["id"]
        response = await api.patch(
            f"/v1/computers/{computer}", json={"cpu_millis": 4000, "memory_bytes": 4096}
        )
        assert response.status_code == 200, response.text
    dashboard_clock.now += timedelta(seconds=1)
    path = f"/v1/companies/{company['id']}/resources/pool-history"
    points = (await api.get(path)).json()["points"]
    changes = [point for point in points[:-1] if datetime.fromisoformat(point["at"]) > start]
    assert len(changes) == 1
    point = changes[0]
    assert point["cpu_millis"] == 4000 and point["cpu_occupied_millis"] == 0
    assert point["memory_bytes"] == 4096 and point["memory_occupied_bytes"] == 0


@pytest.mark.parametrize("action", ["delete", "transfer", "unassign"])
async def test_org_history_keeps_an_ownership_change_in_one_point(
    api, app, user, company, company_agent, dashboard_clock, monkeypatch, action
):
    """Disconnection and inventory changes commit as one step when releasing a computer."""
    start = dashboard_clock.now
    dashboard_clock.now += timedelta(seconds=3)

    def tick():
        dashboard_clock.now += timedelta(milliseconds=25)
        return dashboard_clock.now

    worker = company_agent["computer"]
    ownership = f"/v1/computer-ownerships/{worker['ownership']['id']}"
    with monkeypatch.context() as patch:
        patch.setattr(app.state, "clock", tick)
        if action == "delete":
            assert (await api.delete(f"/v1/computers/{worker['id']}")).status_code == 204
        elif action == "transfer":
            assert (await api.patch(ownership, json={"user_id": user["id"]})).status_code == 200
        else:
            assert (await api.delete(ownership)).status_code == 204
    dashboard_clock.now += timedelta(seconds=1)
    path = f"/v1/companies/{company['id']}/resources/pool-history"
    response = await api.get(path)
    assert response.status_code == 200, response.text
    points = response.json()["points"]
    assert {(row["cpu_millis"], row["cpu_occupied_millis"]) for row in points} == {
        (0, 0),
        (2000, 0),
    }
    assert points[-2]["cpu_millis"] == 0 and points[-2]["cpu_occupied_millis"] == 0
    assert datetime.fromisoformat(points[-2]["at"]) > start + timedelta(seconds=2)
    assert all(row["memory_bytes"] in {0, 2048} for row in points)


async def test_org_history_shortens_an_open_interval_when_the_lease_moves_back(
    api, app, company, company_agent, dashboard_clock
):
    """A shorter renewed lease must close the open capacity interval at that lease."""
    start = dashboard_clock.now
    computer_id = company_agent["computer"]["id"]
    original_lease = start + timedelta(hours=2)
    shorter_lease = start + timedelta(hours=1)
    async with app.state.db.write() as session:
        computer = await session.get(Computer, computer_id)
        computer.lease_expires_at = original_lease
        await session.execute(
            update(CapacityInterval)
            .where(
                CapacityInterval.computer_id == computer_id,
                CapacityInterval.closed.is_(False),
            )
            .values(ends_at=original_lease)
        )
    dashboard_clock.now = start - timedelta(hours=1)
    async with app.state.db.write() as session:
        computer = await session.get(Computer, computer_id)
        computer.lease_expires_at = shorter_lease
        await sync_capacity(session, computer, dashboard_clock.now)
    dashboard_clock.now = start + timedelta(hours=2, minutes=30)
    history = (await api.get(f"/v1/companies/{company['id']}/resources/pool-history")).json()
    points = history["points"]
    shorter_iso = shorter_lease.isoformat().replace("+00:00", "Z")
    assert points[-2]["at"] == shorter_iso
    assert points[-2]["cpu_millis"] == 0
    assert all(
        point["cpu_millis"] == 0
        for point in points
        if datetime.fromisoformat(point["at"]) >= shorter_lease
    )
    assert points[-1]["at"] == history["to_time"]
    assert points[-1]["cpu_millis"] == 0


async def test_ownership_transfer_closes_capacity_at_the_app_clock(
    api, user, company, company_agent, dashboard_clock
):
    """A future ledger event must not leave source capacity after a real ownership move."""
    start = dashboard_clock.now
    dashboard_clock.now = start + timedelta(seconds=5)
    future = await api.post(
        "/v1/computers",
        json={
            "company_id": company["id"],
            "os": "linux",
            "architecture": "amd64",
            "host_os": "linux",
            "host_architecture": "x86_64",
            "runtime": "oci",
            "cpu_millis": 1000,
            "memory_bytes": 1024,
            "disk_bytes": 4096,
        },
    )
    assert future.status_code == 201, future.text

    moved_at = start + timedelta(seconds=3)
    dashboard_clock.now = moved_at
    ownership = f"/v1/computer-ownerships/{company_agent['computer']['ownership']['id']}"
    assert (await api.patch(ownership, json={"user_id": user["id"]})).status_code == 200

    dashboard_clock.now = start + timedelta(seconds=6)
    points = (await api.get(f"/v1/companies/{company['id']}/resources/pool-history")).json()[
        "points"
    ]
    moved_iso = moved_at.isoformat().replace("+00:00", "Z")
    assert any(point["at"] == moved_iso and point["cpu_millis"] == 0 for point in points)
    assert not any(
        datetime.fromisoformat(point["at"]) > moved_at and point["cpu_millis"] > 0
        for point in points
    )


async def test_org_history_keeps_interval_when_clock_rolls_back_past_the_lease(
    api, app, company, company_agent, dashboard_clock
):
    """A heartbeat while the app clock is behind cannot collapse history to a gap."""
    start = dashboard_clock.now
    original_lease = start + timedelta(hours=2)
    computer_id = company_agent["computer"]["id"]
    async with app.state.db.write() as session:
        computer = await session.get(Computer, computer_id)
        computer.lease_expires_at = original_lease
        await session.execute(
            update(CapacityInterval)
            .where(
                CapacityInterval.computer_id == computer_id,
                CapacityInterval.closed.is_(False),
            )
            .values(ends_at=original_lease)
        )
    dashboard_clock.now = start - timedelta(hours=2)
    async with app.state.db.write() as session:
        computer = await session.get(Computer, computer_id)
        computer.lease_expires_at = dashboard_clock.now + timedelta(minutes=30)
        await sync_capacity(session, computer, dashboard_clock.now)

    async with app.state.db.read() as session:
        interval = await session.scalar(
            select(CapacityInterval).where(
                CapacityInterval.computer_id == computer_id,
                CapacityInterval.closed.is_(False),
            )
        )
        assert interval is not None
        assert interval.ends_at == original_lease

    async with app.state.db.write() as session:
        computer = await session.get(Computer, computer_id)
        computer.lease_expires_at = start + timedelta(hours=1)
    dashboard_clock.now = start + timedelta(seconds=1)
    async with app.state.db.write() as session:
        computer = await session.get(Computer, computer_id)
        await sync_capacity(session, computer, dashboard_clock.now)
    points = (await api.get(f"/v1/companies/{company['id']}/resources/pool-history")).json()[
        "points"
    ]
    assert points[-1]["cpu_millis"] == 2000
    assert all(
        point["cpu_millis"] == 0 for point in points if datetime.fromisoformat(point["at"]) < start
    )


async def test_org_history_online_transfer_closes_source_and_opens_target(
    api, app, company, company_agent, dashboard_clock
):
    """The receiving company gets capacity from the transfer moment, not before it."""
    target = await api.post("/v1/companies", json={"name": "Receiving company"})
    assert target.status_code == 201, target.text
    target_company = target.json()
    transfer_at = dashboard_clock.now + timedelta(seconds=2)
    dashboard_clock.now = transfer_at
    computer_id = company_agent["computer"]["id"]
    async with app.state.db.write() as session:
        computer = await session.get(Computer, computer_id)
        owner = await session.scalar(
            select(ComputerOwnership).where(ComputerOwnership.computer_id == computer_id)
        )
        before = (owner.user_id, owner.company_id)
        after = (None, target_company["id"])
        owner.company_id, owner.user_id = after[1], after[0]
        await session.flush()
        await transfer_resources(session, computer, before, after, transfer_at, None)
        await sync_capacity(session, computer, transfer_at)
    dashboard_clock.now += timedelta(seconds=1)

    source = (await api.get(f"/v1/companies/{company['id']}/resources/pool-history")).json()[
        "points"
    ]
    received = (
        await api.get(f"/v1/companies/{target_company['id']}/resources/pool-history")
    ).json()["points"]
    transfer_iso = transfer_at.isoformat().replace("+00:00", "Z")
    assert source[-1]["cpu_millis"] == 0
    assert any(
        datetime.fromisoformat(point["at"]) < transfer_at and point["cpu_millis"] > 0
        for point in source
    )
    assert not any(point["at"] > transfer_iso and point["cpu_millis"] > 0 for point in source)
    earlier = [point for point in received if datetime.fromisoformat(point["at"]) < transfer_at]
    assert earlier and all(point["cpu_millis"] == 0 for point in earlier)
    assert any(point["at"] == transfer_iso and point["cpu_millis"] == 2000 for point in received)
    assert received[-1]["cpu_millis"] == 2000
    assert received[-1]["memory_bytes"] == 2048


async def test_org_history_online_transfer_after_a_future_ledger_event(
    api, app, company, company_agent, dashboard_clock
):
    """Availability follows the app clock even when another ledger event is ahead."""
    start = dashboard_clock.now
    target = await api.post("/v1/companies", json={"name": "Clock target company"})
    assert target.status_code == 201, target.text
    target_company = target.json()
    worker_id = company_agent["computer"]["id"]

    dashboard_clock.now = start + timedelta(seconds=5)
    future = await api.post(
        "/v1/computers",
        json={
            "company_id": company["id"],
            "os": "linux",
            "architecture": "amd64",
            "host_os": "linux",
            "host_architecture": "x86_64",
            "runtime": "oci",
            "cpu_millis": 1000,
            "memory_bytes": 1024,
            "disk_bytes": 4096,
        },
    )
    assert future.status_code == 201, future.text

    dashboard_clock.now = start + timedelta(seconds=3)
    async with app.state.db.write() as session:
        computer = await session.get(Computer, worker_id)
        # Keep the lease valid while the controller sees the rolled-back app clock.
        computer.lease_expires_at = start + timedelta(seconds=4)
        await session.execute(
            update(CapacityInterval)
            .where(
                CapacityInterval.computer_id == worker_id,
                CapacityInterval.closed.is_(False),
            )
            .values(ends_at=start + timedelta(seconds=4))
        )
        owner = await session.scalar(
            select(ComputerOwnership).where(ComputerOwnership.computer_id == worker_id)
        )
        before = (owner.user_id, owner.company_id)
        after = (None, target_company["id"])
        owner.company_id, owner.user_id = after[1], after[0]
        await session.flush()
        await transfer_resources(session, computer, before, after, dashboard_clock.now, None)
        await sync_capacity(session, computer, dashboard_clock.now)

    dashboard_clock.now = start + timedelta(seconds=5)
    source = (await api.get(f"/v1/companies/{company['id']}/resources/pool-history")).json()[
        "points"
    ]
    received = (
        await api.get(f"/v1/companies/{target_company['id']}/resources/pool-history")
    ).json()["points"]
    transfer_iso = (start + timedelta(seconds=3)).isoformat().replace("+00:00", "Z")
    lease_iso = (start + timedelta(seconds=4)).isoformat().replace("+00:00", "Z")
    assert any(point["at"] == transfer_iso and point["cpu_millis"] == 0 for point in source), source
    assert not any(point["at"] > transfer_iso and point["cpu_millis"] > 0 for point in source)
    assert any(point["at"] == transfer_iso and point["cpu_millis"] == 2000 for point in received)
    assert any(point["at"] == lease_iso and point["cpu_millis"] == 0 for point in received)


async def test_org_history_bounds_a_busy_week_and_preserves_extremes(
    api, app, company, company_agent, dashboard_clock
):
    """Many reservation steps retain CPU and memory peaks plus the latest point."""
    start = dashboard_clock.now
    count = 1500
    end = start + timedelta(seconds=count)
    computer_id = company_agent["computer"]["id"]
    async with app.state.db.write() as session:
        (await session.get(AvailabilityBaseline, 1)).available_from = start
        computer = await session.get(Computer, computer_id)
        computer.lease_expires_at = end + timedelta(minutes=1)
        await session.execute(
            update(CapacityInterval)
            .where(CapacityInterval.computer_id == computer_id)
            .values(closed=True, ends_at=start)
        )
        await session.execute(
            insert(CapacityInterval),
            [
                dict(
                    id=str(uuid4()),
                    computer_id=computer_id,
                    company_id=company["id"],
                    closed=True,
                    starts_at=start + timedelta(seconds=index),
                    ends_at=start + timedelta(seconds=index + 1),
                    created_at=start + timedelta(seconds=index),
                    cpu_millis=2000,
                    memory_bytes=2048,
                    cpu_occupied_millis=1990 if index == 17 else (index % 2) * 1000,
                    memory_occupied_bytes=1900 if index == 51 else (index % 2) * 1024,
                )
                for index in range(count)
            ],
        )
    dashboard_clock.now = end
    response = await api.get(f"/v1/companies/{company['id']}/resources/pool-history")
    assert response.status_code == 200, response.text
    history = response.json()
    points = history["points"]
    assert history["sampled"] is True
    assert len(points) <= 828
    assert max(row["cpu_occupied_millis"] for row in points) == 1990
    assert max(row["memory_occupied_bytes"] for row in points) == 1900
    assert all(row["cpu_millis"] == 2000 for row in points)
    assert points[-1]["at"] == history["to_time"]
    assert points[-1]["cpu_occupied_millis"] == 0
    assert points[-1]["memory_occupied_bytes"] == 0
    for field, peak, index in [
        ("cpu_occupied_millis", 1990, 17),
        ("memory_occupied_bytes", 1900, 51),
    ]:
        high = next(i for i, row in enumerate(points) if row[field] == peak)
        recovery = next(row for row in points[high + 1 :] if row[field] != peak)
        assert datetime.fromisoformat(recovery["at"]) == start + timedelta(seconds=index + 1)


@pytest.mark.parametrize("operation", ["resize", "unbind"])
async def test_org_history_keeps_capacity_after_clock_corrections(
    api, company, company_agent, dashboard_clock, operation
):
    """Capacity changes follow the application clock after a ledger clock correction."""
    computer = company_agent["computer"]["id"]
    start = dashboard_clock.now
    dashboard_clock.now = start + timedelta(seconds=5)
    other = await api.post(
        "/v1/computers",
        json={
            "os": "linux",
            "architecture": "amd64",
            "host_os": "linux",
            "host_architecture": "x86_64",
            "runtime": "oci",
            "cpu_millis": 1000,
            "memory_bytes": 2048,
            "disk_bytes": 8192,
        },
    )
    assert other.status_code == 201
    dashboard_clock.now = start + timedelta(seconds=3)
    if operation == "resize":
        update = await api.patch(f"/v1/computers/{computer}", json={"cpu_millis": 4000})
        expected = 4000
    else:
        update = await api.post(
            f"/v1/computers/{computer}/unbind",
            headers={"Idempotency-Key": "unbind after clock correction"},
            json={"cleanup_confirmed": True},
        )
        expected = 0
    assert update.status_code == 200, update.text
    dashboard_clock.now = start + timedelta(seconds=6)
    history = (await api.get(f"/v1/companies/{company['id']}/resources/pool-history")).json()
    points = history["points"]
    assert points[-2]["at"] == (start + timedelta(seconds=3)).isoformat().replace("+00:00", "Z")
    assert points[-2]["cpu_millis"] == expected
    assert points[-2]["cpu_occupied_millis"] == 0
    assert not any(
        point["at"] == (start + timedelta(seconds=5)).isoformat().replace("+00:00", "Z")
        for point in points
    )
    assert points[-1]["at"] == history["to_time"]
    assert points[-1]["cpu_millis"] == expected


def test_chart_points_preserves_short_extremes_and_the_sampling_threshold():
    """Downsampling keeps both series' short dips, peaks and recovery edges."""
    start = datetime(2026, 1, 1, tzinfo=UTC)
    end = start + timedelta(days=7)
    points = [
        {
            "at": start + timedelta(minutes=10 * index),
            "cpu_millis": 0 if index == 100 else 5000 if index == 500 else 2000,
            "memory_bytes": 2048,
            "cpu_occupied_millis": 1500 if index == 200 else 0,
            "memory_occupied_bytes": 1500 if index == 300 else 0,
            "cpu_free_millis": 3000 if index == 705 else 0,
            "memory_free_bytes": 3000 if index == 706 else 0,
        }
        for index in range(900)
    ]
    points[705]["memory_bytes"] = 9000
    selected = chart_points(points, start, end)
    assert len(selected) < len(points)
    assert any(point["at"] == points[100]["at"] and point["cpu_millis"] == 0 for point in selected)
    assert any(
        point["at"] == points[101]["at"] and point["cpu_millis"] == 2000 for point in selected
    )
    assert any(
        point["at"] == points[500]["at"] and point["cpu_millis"] == 5000 for point in selected
    )
    assert any(
        point["at"] == points[200]["at"] and point["cpu_occupied_millis"] == 1500
        for point in selected
    )
    assert any(
        point["at"] == points[300]["at"] and point["memory_occupied_bytes"] == 1500
        for point in selected
    )
    assert any(
        point["at"] == points[301]["at"] and point["memory_occupied_bytes"] == 0
        for point in selected
    )
    assert any(
        point["at"] == points[705]["at"] and point["memory_bytes"] == 9000 for point in selected
    )
    assert any(
        point["at"] == points[706]["at"] and point["memory_bytes"] == 2048 for point in selected
    )
    assert any(
        point["at"] == points[705]["at"] and point["cpu_free_millis"] == 3000 for point in selected
    )
    assert any(
        point["at"] == points[706]["at"] and point["memory_free_bytes"] == 3000
        for point in selected
    )
    assert chart_points(points[:828], start, end) == points[:828]
    assert len(chart_points(points[:829], start, end)) < 829
