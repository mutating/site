"""Custom computer ordering for full inventories and dashboard previews."""

from datetime import timedelta
from uuid import UUID, uuid4

import pytest

from throng_api import models

pytestmark = pytest.mark.anyio


def _sequential_uuid4():
    """Return deterministic, monotonically increasing UUIDs for API-created rows."""
    counter = 0

    def next_uuid():
        nonlocal counter
        counter += 1
        return UUID(int=counter)

    return next_uuid


async def create_computer(api, name, *, company_id=None):
    """Register a computer through the public API and return its representation."""
    payload = {
        "name": name,
        "os": "linux",
        "architecture": "amd64",
        "host_os": "linux",
        "host_architecture": "x86_64",
        "runtime": "oci",
        "cpu_millis": 2000,
        "memory_bytes": 2048,
        "disk_bytes": 8192,
    }
    if company_id:
        payload["company_id"] = company_id
    response = await api.post("/v1/computers", json=payload)
    assert response.status_code == 201, response.text
    return response.json()


async def start_session(api, client, computer):
    """Enroll a computer and establish a clean agent session."""
    credential = await api.post(f"/v1/computers/{computer['id']}/credentials")
    assert credential.status_code == 201, credential.text
    response = await client.post(
        "/agent/v1/session",
        headers={
            "Authorization": "Bearer " + credential.json()["token"],
            "Idempotency-Key": str(uuid4()),
        },
        json={"clean_start": True},
    )
    assert response.status_code == 200, response.text


async def listed_ids(api, owner, **params):
    """Read one computer page and return its IDs in server order."""
    response = await api.get("/v1/computers", params={**owner, **params})
    assert response.status_code == 200, response.text
    return [computer["id"] for computer in response.json()]


@pytest.mark.parametrize("settings", [{"controller_enabled": False}], indirect=True)
async def test_online_sort_uses_effective_status_and_paginates_after_ordering(
    api, client, user, clock, other_agent, monkeypatch
):
    """Live sessions lead; expired, disabled and never-connected computers follow by ID."""
    with monkeypatch.context() as patch:
        patch.setattr(models, "uuid4", _sequential_uuid4())
        expired = await create_computer(api, "expired")
        await start_session(api, client, expired)
        clock.now += timedelta(minutes=2)

        online = [await create_computer(api, f"online-{index}") for index in range(2)]
        for computer in online:
            await start_session(api, client, computer)
        offline = await create_computer(api, "offline")
        disabled = await create_computer(api, "disabled")
        await start_session(api, client, disabled)
        assert (
            await api.patch(f"/v1/computers/{disabled['id']}", json={"enabled": False})
        ).status_code == 200

    expired_row = (await api.get(f"/v1/computers/{expired['id']}")).json()
    assert expired_row["online"] is True and expired_row["session_active"] is False
    disabled_row = (await api.get(f"/v1/computers/{disabled['id']}")).json()
    assert disabled_row["online"] is True and disabled_row["session_active"] is True
    assert disabled_row["enabled"] is False

    owner = {"user_id": user["id"]}
    created = [expired["id"], online[0]["id"], online[1]["id"], offline["id"], disabled["id"]]
    ordered = sorted(created)
    baseline = await listed_ids(api, owner, limit=50)
    assert baseline == ordered
    assert other_agent["computer"]["id"] not in baseline
    online_ids = {online[0]["id"], online[1]["id"]}
    expected = [computer_id for computer_id in ordered if computer_id in online_ids] + [
        computer_id for computer_id in ordered if computer_id not in online_ids
    ]
    assert expected != baseline

    for sort in [None, "id"]:
        params = {"limit": 50, **({"sort": sort} if sort else {})}
        assert await listed_ids(api, owner, **params) == ordered

    pages = []
    for offset in range(0, len(expected), 2):
        response = await api.get(
            "/v1/computers",
            params={**owner, "sort": "online", "limit": 2, "offset": offset},
        )
        assert response.status_code == 200, response.text
        assert response.headers["x-total-count"] == str(len(expected))
        pages.extend(computer["id"] for computer in response.json())
    assert pages == expected
    assert pages[:2] == [computer_id for computer_id in ordered if computer_id in online_ids]

    available = await api.get(
        "/v1/computers",
        params={**owner, "sort": "online", "only_available": True, "limit": 50},
    )
    assert available.status_code == 200, available.text
    assert [computer["id"] for computer in available.json()] == [
        computer_id for computer_id in ordered if computer_id in online_ids
    ]
    assert available.headers["x-total-count"] == "2"


@pytest.mark.parametrize("settings", [{"controller_enabled": False}], indirect=True)
@pytest.mark.parametrize("scope", ["personal", "organization"])
async def test_pool_preview_and_snapshot_apply_online_sort_before_the_three_item_limit(
    api, client, user, company, clock, scope, monkeypatch
):
    """Both preview endpoints expose the first three computers of the requested order."""
    company_id = company["id"] if scope == "organization" else None
    with monkeypatch.context() as patch:
        patch.setattr(models, "uuid4", _sequential_uuid4())
        expired = await create_computer(api, "expired", company_id=company_id)
        await start_session(api, client, expired)
        offline = [
            await create_computer(api, f"offline-{index}", company_id=company_id)
            for index in range(2)
        ]
        clock.now += timedelta(minutes=2)
        online = [
            await create_computer(api, f"online-{index}", company_id=company_id)
            for index in range(2)
        ]
        for computer in online:
            await start_session(api, client, computer)

    owner = {"company_id": company_id} if company_id else {"user_id": user["id"]}
    created = [expired["id"], *(computer["id"] for computer in online)]
    created.extend(computer["id"] for computer in offline)
    ordered = sorted(created)
    baseline = await listed_ids(api, owner, limit=50)
    assert baseline == ordered
    online_ids = {computer["id"] for computer in online}
    expected = [computer_id for computer_id in ordered if computer_id in online_ids] + [
        computer_id for computer_id in ordered if computer_id not in online_ids
    ]
    assert expected != baseline
    assert expected[:3] != baseline[:3]

    assert await listed_ids(api, owner, sort="online", limit=50) == expected

    prefix = f"companies/{company_id}" if company_id else f"users/{user['id']}"
    overview = await api.get(f"/v1/{prefix}/resources/pool-overview", params={"sort": "online"})
    assert overview.status_code == 200, overview.text
    assert [computer["id"] for computer in overview.json()["computers"]] == expected[:3]
    assert overview.json()["inventory"]["computer_count"] == 5

    default = await api.get(f"/v1/{prefix}/resources/pool-overview")
    assert default.status_code == 200, default.text
    assert [computer["id"] for computer in default.json()["computers"]] == baseline[:3]
    explicit = await api.get(f"/v1/{prefix}/resources/pool-overview", params={"sort": "id"})
    assert explicit.status_code == 200, explicit.text
    assert explicit.json()["computers"] == default.json()["computers"]

    snapshot = await api.get(f"/v1/{prefix}/resources/pool-snapshot", params={"sort": "online"})
    assert snapshot.status_code == 200, snapshot.text
    assert [computer["id"] for computer in snapshot.json()["overview"]["computers"]] == expected[:3]
    explicit_snapshot = await api.get(
        f"/v1/{prefix}/resources/pool-snapshot", params={"sort": "id"}
    )
    assert explicit_snapshot.status_code == 200, explicit_snapshot.text
    assert explicit_snapshot.json()["overview"]["computers"] == default.json()["computers"]
    assert (await api.get(f"/v1/{prefix}/resources/pool-snapshot")).json()["overview"][
        "computers"
    ] == default.json()["computers"]


@pytest.mark.parametrize("scope", ["personal", "organization"])
async def test_online_sort_handles_empty_pools(api, user, company, scope):
    """Empty personal and company pools stay empty for the online order."""
    company_id = company["id"] if scope == "organization" else None
    owner = {"company_id": company_id} if company_id else {"user_id": user["id"]}
    assert await listed_ids(api, owner, sort="online") == []
    prefix = f"companies/{company_id}" if company_id else f"users/{user['id']}"
    for report in ["pool-overview", "pool-snapshot"]:
        response = await api.get(f"/v1/{prefix}/resources/{report}", params={"sort": "online"})
        assert response.status_code == 200, response.text
        body = response.json() if report == "pool-overview" else response.json()["overview"]
        assert body["computers"] == []


@pytest.mark.parametrize("sort", ["name", "online_desc", "ONLINE", "online ", ""])
async def test_unsupported_computer_sort_values_are_rejected(api, user, company, sort):
    """The sort parameter is a closed contract on inventory, preview and snapshot routes."""
    for path in [
        "/v1/computers",
        f"/v1/users/{user['id']}/resources/pool-overview",
        f"/v1/users/{user['id']}/resources/pool-snapshot",
        f"/v1/companies/{company['id']}/resources/pool-overview",
        f"/v1/companies/{company['id']}/resources/pool-snapshot",
    ]:
        response = await api.get(path, params={"sort": sort})
        assert response.status_code == 422, (path, sort, response.text)
        assert response.json()["detail"][0]["loc"][-1] == "sort"


async def test_sort_does_not_bypass_owner_scope_or_owner_selection(
    api, client, other_api, other_agent, user, company
):
    """Online sorting never widens a pool and foreign or ambiguous owners keep their errors."""
    owned = await create_computer(api, "owned")
    await start_session(api, client, owned)
    listed = await api.get("/v1/computers", params={"sort": "online", "limit": 50})
    assert listed.status_code == 200, listed.text
    ids = {row["id"] for row in listed.json()}
    assert owned["id"] in ids
    assert other_agent["computer"]["id"] not in ids

    for path in [
        f"/v1/users/{user['id']}/resources/pool-overview",
        f"/v1/users/{user['id']}/resources/pool-snapshot",
        f"/v1/companies/{company['id']}/resources/pool-overview",
        f"/v1/companies/{company['id']}/resources/pool-snapshot",
    ]:
        assert (await other_api.get(path, params={"sort": "online"})).status_code == 404
    assert (
        await other_api.get("/v1/computers", params={"user_id": user["id"], "sort": "online"})
    ).status_code == 404
    assert (
        await api.get(
            "/v1/computers",
            params={
                "user_id": user["id"],
                "company_id": company["id"],
                "sort": "online",
            },
        )
    ).status_code == 422
