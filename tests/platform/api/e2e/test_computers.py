"""Computer inventory, ownership, capacity and enrollment exercised through HTTP."""

from datetime import datetime, timedelta
from uuid import uuid4

import pytest
from pydantic import ValidationError
from sqlalchemy import select, text

from throng_api.config import Settings
from throng_api.models import AgentCredential, Computer, ConnectionState
from throng_api.security import digest, hash_password, secret

pytestmark = pytest.mark.anyio


@pytest.mark.parametrize(
    ("path", "destination"),
    [("connected-computers/browser", "/compute/computers"), ("registration/browser", "/register")],
)
@pytest.mark.parametrize(
    ("settings", "origin"),
    [
        ({}, ""),
        (
            {
                "browser_origins": ["https://dev.example", "https://office.example:9443"],
                "platform_origin": "https://office.example:9443",
            },
            "https://office.example:9443",
        ),
    ],
    indirect=["settings"],
)
async def test_native_browser_link_uses_the_platform_origin(
    client, settings, origin, path, destination
):
    """Open the native Compute and registration links on the cabinet or shared origin."""
    response = await client.get(
        f"/v1/{path}",
        headers={"Host": "unrelated.example"},
        params={"next": "https://unrelated.example"},
        follow_redirects=False,
    )
    assert response.status_code == 303, response.text
    assert response.headers["location"] == origin + destination
    assert response.headers["cache-control"] == "no-store"


@pytest.mark.parametrize("suffix", ["/dashboard", "?view=compute", "#compute"])
def test_native_browser_link_rejects_non_origin_configuration(suffix):
    """Reject paths, query strings and fragments in a platform origin."""
    with pytest.raises(ValidationError, match="Use the dashboard origin"):
        Settings(platform_origin=f"https://office.example{suffix}", _env_file=None)


def test_native_browser_link_rejects_credentials_in_the_origin():
    """Keep platform origin credentials out of the browser redirect."""
    with pytest.raises(ValidationError, match="Use the dashboard origin"):
        Settings(platform_origin="https://user:password@office.example", _env_file=None)


async def test_manual_registration_requires_and_stores_host_metadata(api, app):
    """Manually registered workers supply the host metadata as well."""
    path = "/v1/computers"
    host = {"host_os": "linux", "host_architecture": "arm64"}
    body = {
        "os": "linux",
        "architecture": "amd64",
        "runtime": "oci",
        "cpu_millis": 2000,
        "memory_bytes": 2048,
        "disk_bytes": 8192,
        **host,
    }
    for field in host:
        rejected = await api.post(
            path, json={key: value for key, value in body.items() if key != field}
        )
        assert rejected.status_code == 422, rejected.text
        assert [error["loc"] for error in rejected.json()["detail"]] == [["body", field]]
    assert (await api.get(path)).json() == []

    created = await api.post(path, json=body)
    assert created.status_code == 201, created.text
    inventory = created.json()
    assert set(host).isdisjoint(inventory)
    listed = (await api.get(path)).json()[0]
    assert {field: listed[field] for field in host} == host
    async with app.state.db.read() as session:
        row = await session.get(Computer, inventory["id"])
        assert {field: getattr(row, field) for field in host} == host
        assert row.architecture == body["architecture"]


async def test_computer_crud_and_ownership_lifecycle(
    api, other_api, computer, company, user, agent_api
):
    """Update a computer, transfer and detach ownership, reattach it and remove the idle machine."""
    path = f"/v1/computers/{computer['id']}"
    owner_path = f"/v1/computer-ownerships/{computer['ownership']['id']}"
    assert (await api.get(path)).status_code == 200
    assert (await api.get("/v1/computers")).json()[0]["id"] == computer["id"]
    assert (await api.get(owner_path)).json() == computer["ownership"]
    assert (await api.get("/v1/computer-ownerships")).json() == [computer["ownership"]]
    response = await api.patch(
        path,
        json={
            "name": None,
            "enabled": False,
            "cpu_millis": 4000,
            "memory_bytes": 4096,
            "disk_bytes": 16384,
        },
    )
    assert response.status_code == 200 and response.json()["name"] is None
    assert response.json()["cpu_millis"] == 4000 and not response.json()["enabled"]
    invalid_expectation = await api.patch(
        owner_path,
        params={"expected_company_id": company["id"], "expected_user_id": user["id"]},
        json={"company_id": company["id"]},
    )
    assert invalid_expectation.status_code == 422, invalid_expectation.text
    assert invalid_expectation.json()["detail"] == "Specify a single expected computer owner"
    response = await api.patch(owner_path, json={"company_id": company["id"]})
    assert response.status_code == 200 and response.json()["user_id"] is None
    assert (await agent_api.post("/agent/v1/heartbeat")).status_code == 401
    assert (await api.delete(owner_path)).status_code == 204
    assert (await api.get("/v1/computers")).json() == []
    assert (await api.get(path)).status_code == 200
    assert (await other_api.get(path)).status_code == 404
    assert (await api.post(path + "/credentials")).status_code == 409
    response = await api.post(
        "/v1/computer-ownerships", json={"computer_id": computer["id"], "user_id": user["id"]}
    )
    assert response.status_code == 201
    assert (await api.delete(path)).status_code == 204
    assert (await api.get(path)).status_code == 404
    assert (await api.get(f"/v1/computer-ownerships/{response.json()['id']}")).status_code == 404


@pytest.mark.parametrize("field", ["enabled", "cpu_millis", "memory_bytes", "disk_bytes"])
async def test_nullable_patch_fields_do_not_erase_required_capacity(api, computer, field):
    """Only a computer's optional name accepts null; required capacity and enabled state remain intact."""
    path = f"/v1/computers/{computer['id']}"
    assert (await api.patch(path, json={field: None})).status_code == 422
    assert (await api.get(path)).json()[field] == computer[field]


@pytest.mark.parametrize("settings", [{"controller_enabled": False}], indirect=True)
async def test_inventory_reports_session_expiry_before_controller_sweep(
    api, agent, computer, clock
):
    """Both reads report the server's effective session state without rewriting online."""
    path = f"/v1/computers/{computer['id']}"
    assert (await api.get(path)).json()["session_active"]
    assert (await api.get("/v1/computers", params={"only_available": True})).json()[0][
        "session_active"
    ]
    clock.now = datetime.fromisoformat(agent["session"]["lease_expires_at"])
    detail = (await api.get(path)).json()
    row = (await api.get("/v1/computers")).json()[0]
    assert detail["online"] and row["online"]
    assert not detail["session_active"] and not row["session_active"]
    assert (await api.get("/v1/computers", params={"only_available": True})).json() == []


async def test_busy_computer_cannot_lose_owner_or_reserved_capacity(
    api, agent_api, computer, isolate, company
):
    """Rejected ownership, deletion and capacity changes preserve the active worker and reservation."""
    path = f"/v1/computers/{computer['id']}"
    owner_path = f"/v1/computer-ownerships/{computer['ownership']['id']}"
    for field in ["cpu_millis", "memory_bytes", "disk_bytes"]:
        assert (await api.patch(path, json={field: 1})).status_code == 409
    assert (await api.delete(path)).status_code == 409
    assert (await api.delete(owner_path)).status_code == 409
    assert (await api.patch(owner_path, json={"company_id": company["id"]})).status_code == 409
    assert (await agent_api.post("/agent/v1/heartbeat")).status_code == 200
    assert (await api.get(path)).json()["reserved_cpu"] == 1000
    assert (await api.get(owner_path)).json() == computer["ownership"]


async def test_membership_removal_revokes_company_agent_credentials(
    api, other_api, client, company, membership
):
    """Removing a member invalidates agent credentials for company computers they registered.

    Why: agent authentication checks only the credential, so it must die with access.
    """
    assert (
        await api.patch(f"/v1/memberships/{membership['id']}", json={"role": "admin"})
    ).status_code == 200
    computer = (
        await other_api.post(
            "/v1/computers",
            json={
                "name": "member-worker",
                "os": "linux",
                "architecture": "amd64",
                "host_os": "linux",
                "host_architecture": "x86_64",
                "runtime": "oci",
                "cpu_millis": 1000,
                "memory_bytes": 1024,
                "disk_bytes": 4096,
                "company_id": company["id"],
            },
        )
    ).json()
    credential = (await other_api.post(f"/v1/computers/{computer['id']}/credentials")).json()
    headers = {"Authorization": "Bearer " + credential["token"]}
    assert (await client.get("/agent/v1/session", headers=headers)).status_code == 200
    assert (await api.delete(f"/v1/memberships/{membership['id']}")).status_code == 204
    assert (await client.get("/agent/v1/session", headers=headers)).status_code == 401


async def test_demotion_revokes_company_agent_credentials(
    api, other_api, client, company, membership
):
    """Demoting a member removes agent credentials for company computers they registered.

    Why: the agent credential must not outlive the resource-management grant.
    """
    assert (
        await api.patch(f"/v1/memberships/{membership['id']}", json={"role": "admin"})
    ).status_code == 200
    computer = (
        await other_api.post(
            "/v1/computers",
            json={
                "name": "demoted-worker",
                "os": "linux",
                "architecture": "amd64",
                "host_os": "linux",
                "host_architecture": "x86_64",
                "runtime": "oci",
                "cpu_millis": 1000,
                "memory_bytes": 1024,
                "disk_bytes": 4096,
                "company_id": company["id"],
            },
        )
    ).json()
    credential = (await other_api.post(f"/v1/computers/{computer['id']}/credentials")).json()
    headers = {"Authorization": "Bearer " + credential["token"]}
    assert (await client.get("/agent/v1/session", headers=headers)).status_code == 200
    assert (
        await api.patch(f"/v1/memberships/{membership['id']}", json={"role": "user"})
    ).status_code == 200
    assert (await client.get("/agent/v1/session", headers=headers)).status_code == 401


async def test_membership_removal_revokes_credentials_issued_for_another_registrant(
    api, other_api, client, company, membership
):
    """An issuer's agent credential dies even when another member registered the computer.

    Why: issuance is a company grant, and offboarding must revoke it by issuer.
    """
    assert (
        await api.patch(f"/v1/memberships/{membership['id']}", json={"role": "creator"})
    ).status_code == 200
    computer = (
        await other_api.post(
            "/v1/computers",
            json={
                "name": "issuer-worker",
                "os": "linux",
                "architecture": "amd64",
                "host_os": "linux",
                "host_architecture": "x86_64",
                "runtime": "oci",
                "cpu_millis": 1000,
                "memory_bytes": 1024,
                "disk_bytes": 4096,
                "company_id": company["id"],
            },
        )
    ).json()
    credential = (await api.post(f"/v1/computers/{computer['id']}/credentials")).json()
    headers = {"Authorization": "Bearer " + credential["token"]}
    assert (await client.get("/agent/v1/session", headers=headers)).status_code == 200
    me = (await api.get("/v1/users/me")).json()
    members = (await api.get("/v1/memberships", params={"company_id": company["id"]})).json()
    former = next(row for row in members if row["user_id"] == me["id"])
    assert (await api.delete(f"/v1/memberships/{former['id']}")).status_code == 204
    assert (await client.get("/agent/v1/session", headers=headers)).status_code == 401
    assert (await api.delete(f"/v1/users/{me['id']}")).status_code == 204
    assert (await client.get("/agent/v1/session", headers=headers)).status_code == 401


async def test_membership_removal_keeps_personal_agent_credentials(
    api, other_api, client, company, membership
):
    """Leaving one company does not revoke a personal computer's agent credential.

    Why: only credentials tied to that company's computers may be revoked.
    """
    personal = (
        await other_api.post(
            "/v1/computers",
            json={
                "name": "personal-worker",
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
    ).json()
    credential = (await other_api.post(f"/v1/computers/{personal['id']}/credentials")).json()
    headers = {"Authorization": "Bearer " + credential["token"]}
    assert (await client.get("/agent/v1/session", headers=headers)).status_code == 200
    assert (await api.delete(f"/v1/memberships/{membership['id']}")).status_code == 204
    assert (await client.get("/agent/v1/session", headers=headers)).status_code == 200


@pytest.mark.parametrize("has_connection_state", [False, True])
async def test_password_change_revokes_agent_credentials(api, client, app, has_connection_state):
    """Changing a password revokes agent credentials issued by that account.

    Why: a compromised session could otherwise leave a durable machine key.
    """
    computer = (
        await api.post(
            "/v1/computers",
            json={
                "name": "password-worker",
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
    ).json()
    credential = (await api.post(f"/v1/computers/{computer['id']}/credentials")).json()
    if has_connection_state:
        async with app.state.db.write() as session:
            session.add(ConnectionState(computer_id=computer["id"], revision=7, cancellable=True))
    headers = {"Authorization": "Bearer " + credential["token"]}
    assert (await client.get("/agent/v1/session", headers=headers)).status_code == 200
    me = (await api.get("/v1/users/me")).json()
    assert (
        await api.patch(f"/v1/users/{me['id']}", json={"password": "a replacement password"})
    ).status_code == 200
    assert (await client.get("/agent/v1/session", headers=headers)).status_code == 401
    if has_connection_state:
        async with app.state.db.read() as session:
            state = await session.get(ConnectionState, computer["id"])
            assert state.revision == 8 and not state.cancellable


async def test_empty_computer_edit_preserves_pending_connection(api, app, computer):
    """Reading an empty patch must not retire the revision of an unbound computer."""
    computer_id = computer["id"]
    async with app.state.db.write() as session:
        session.add(ConnectionState(computer_id=computer_id, revision=7, cancellable=True))

    url = f"/v1/computers/{computer_id}"
    assert (await api.patch(url, json={})).status_code == 200
    async with app.state.db.read() as session:
        state = await session.get(ConnectionState, computer_id)
        assert state.revision == 7 and state.cancellable

    assert (await api.patch(url, json={"name": "Updated worker"})).status_code == 200
    async with app.state.db.read() as session:
        state = await session.get(ConnectionState, computer_id)
        assert state.revision == 8 and not state.cancellable


async def test_user_deletion_revokes_transferred_legacy_credential(
    api, other_api, client, company, membership, app
):
    """A NULL-issuer credential on a transferred computer dies with the registrant.

    Why: the fallback must run before registered_by_user_id is reassigned.
    """
    assert (
        await api.patch(f"/v1/memberships/{membership['id']}", json={"role": "creator"})
    ).status_code == 200
    computer = (
        await api.post(
            "/v1/computers",
            json={
                "name": "transferred-legacy",
                "os": "linux",
                "architecture": "amd64",
                "host_os": "linux",
                "host_architecture": "x86_64",
                "runtime": "oci",
                "cpu_millis": 1000,
                "memory_bytes": 1024,
                "disk_bytes": 4096,
                "company_id": company["id"],
            },
        )
    ).json()
    assert (
        await other_api.patch(
            f"/v1/computer-ownerships/{computer['ownership']['id']}",
            json={"user_id": membership["user_id"]},
        )
    ).status_code == 200
    credential = (await other_api.post(f"/v1/computers/{computer['id']}/credentials")).json()
    me = (await api.get("/v1/users/me")).json()
    members = (await api.get("/v1/memberships", params={"company_id": company["id"]})).json()
    former = next(row for row in members if row["user_id"] == me["id"])
    assert (await api.delete(f"/v1/memberships/{former['id']}")).status_code == 204
    async with app.state.db.write() as session:
        saved = await session.scalar(
            select(AgentCredential).where(AgentCredential.computer_id == computer["id"])
        )
        saved.created_by_user_id = None
    agent_headers = {"Authorization": "Bearer " + credential["token"]}
    assert (await client.get("/agent/v1/session", headers=agent_headers)).status_code == 200
    assert (await api.delete(f"/v1/users/{me['id']}")).status_code == 204
    assert (await client.get("/agent/v1/session", headers=agent_headers)).status_code == 401


async def test_membership_removal_revokes_legacy_credential_without_issuer(
    api, other_api, client, company, membership, app
):
    """A legacy credential without an issuer is revoked by its computer registrant.

    Why: pre-migration rows must still die with the member who registered them.
    """
    assert (
        await api.patch(f"/v1/memberships/{membership['id']}", json={"role": "admin"})
    ).status_code == 200
    computer = (
        await other_api.post(
            "/v1/computers",
            json={
                "name": "legacy-issued",
                "os": "linux",
                "architecture": "amd64",
                "host_os": "linux",
                "host_architecture": "x86_64",
                "runtime": "oci",
                "cpu_millis": 1000,
                "memory_bytes": 1024,
                "disk_bytes": 4096,
                "company_id": company["id"],
            },
        )
    ).json()
    credential = (await other_api.post(f"/v1/computers/{computer['id']}/credentials")).json()
    async with app.state.db.write() as session:
        saved = await session.scalar(
            select(AgentCredential).where(AgentCredential.computer_id == computer["id"])
        )
        saved.created_by_user_id = None
    headers = {"Authorization": "Bearer " + credential["token"]}
    assert (await client.get("/agent/v1/session", headers=headers)).status_code == 200
    assert (await api.delete(f"/v1/memberships/{membership['id']}")).status_code == 204
    assert (await client.get("/agent/v1/session", headers=headers)).status_code == 401


async def test_membership_removal_keeps_credentials_in_another_company(
    api, other_api, client, company, membership, app
):
    """Leaving company A does not revoke an agent credential issued in company B.

    Why: revocation must be scoped to the membership's own company.
    """
    other_company = (await api.post("/v1/companies", json={"name": "Other"})).json()
    other_membership = await api.post(
        "/v1/memberships",
        json={
            "company_id": other_company["id"],
            "user_id": membership["user_id"],
            "role": "admin",
        },
    )
    assert other_membership.status_code == 201, other_membership.text
    computer = (
        await other_api.post(
            "/v1/computers",
            json={
                "name": "other-company-worker",
                "os": "linux",
                "architecture": "amd64",
                "host_os": "linux",
                "host_architecture": "x86_64",
                "runtime": "oci",
                "cpu_millis": 1000,
                "memory_bytes": 1024,
                "disk_bytes": 4096,
                "company_id": other_company["id"],
            },
        )
    ).json()
    credential = (await other_api.post(f"/v1/computers/{computer['id']}/credentials")).json()
    async with app.state.db.write() as session:
        saved = await session.scalar(
            select(AgentCredential).where(AgentCredential.computer_id == computer["id"])
        )
        saved.created_by_user_id = None
    headers = {"Authorization": "Bearer " + credential["token"]}
    assert (await api.delete(f"/v1/memberships/{membership['id']}")).status_code == 204
    assert (await client.get("/agent/v1/session", headers=headers)).status_code == 200


async def test_user_deletion_revokes_issued_agent_credentials(api, other_api, client, app):
    """Deleting an account revokes agent credentials it issued elsewhere.

    Why: the issuer path is independent of the computer registrant.
    """
    computer = (
        await other_api.post(
            "/v1/computers",
            json={
                "name": "issued-elsewhere",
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
    ).json()
    me = (await api.get("/v1/users/me")).json()
    raw = secret("agt_")
    async with app.state.db.write() as session:
        session.add(
            AgentCredential(
                computer_id=computer["id"],
                token_hash=digest(raw),
                created_by_user_id=me["id"],
            )
        )
    headers = {"Authorization": "Bearer " + raw}
    assert (await client.get("/agent/v1/session", headers=headers)).status_code == 200
    assert (await api.delete(f"/v1/users/{me['id']}")).status_code == 204
    assert (await client.get("/agent/v1/session", headers=headers)).status_code == 401


async def test_legacy_company_computers_and_resources_are_visible(api, app, clock):
    """Dashed company storage is visible through company filters and resource views.

    Why: ownership rows keep the membership's physical UUID spelling.
    """
    if app.state.db.engine.dialect.name != "sqlite":
        pytest.skip("distinct physical UUID spellings are a SQLite legacy case")
    me = (await api.get("/v1/users/me")).json()
    async with app.state.db.read() as session:
        stored_user = await session.scalar(
            text("SELECT id FROM users WHERE email = :email"), {"email": me["email"]}
        )
    company_id, membership_id = uuid4(), uuid4()
    async with app.state.db.write() as session:
        await session.execute(
            text(
                "INSERT INTO companies "
                "(id, created_at, name, name_search, name_key, created_by_user_id) "
                "VALUES (:id, CURRENT_TIMESTAMP, 'Legacy Compute', '', '', :user)"
            ),
            {"id": str(company_id), "user": stored_user},
        )
        await session.execute(
            text(
                "INSERT INTO memberships "
                "(id, created_at, user_id, company_id, role, permissions) "
                "VALUES (:id, CURRENT_TIMESTAMP, :user, :company, 'creator', NULL)"
            ),
            {
                "id": str(membership_id),
                "user": stored_user,
                "company": str(company_id),
            },
        )
    computer = await api.post(
        "/v1/computers",
        json={
            "name": "legacy-company-worker",
            "os": "linux",
            "architecture": "amd64",
            "host_os": "linux",
            "host_architecture": "x86_64",
            "runtime": "oci",
            "cpu_millis": 1000,
            "memory_bytes": 1024,
            "disk_bytes": 4096,
            "company_id": str(company_id),
        },
    )
    assert computer.status_code == 201, computer.text
    detail = await api.get(f"/v1/companies/{company_id}")
    assert detail.json()["computer_count"] == 1
    summary = await api.get(f"/v1/companies/{company_id}/resources/summary")
    assert summary.status_code == 200, summary.text
    assert summary.json()["computer_count"] == 1
    listed = await api.get("/v1/computers", params={"company_id": str(company_id)})
    assert [row["id"] for row in listed.json()] == [computer.json()["id"]]
    overview = await api.get(f"/v1/companies/{company_id}/resources/pool-overview")
    assert overview.status_code == 200, overview.text
    assert [row["id"] for row in overview.json()["computers"]] == [computer.json()["id"]]
    assert (
        await api.patch(f"/v1/computers/{computer.json()['id']}", json={"cpu_millis": 1500})
    ).status_code == 200
    now = app.state.clock()
    initial = await api.get(
        f"/v1/companies/{company_id}/resources/history",
        params={
            "from": (now + timedelta(minutes=1)).isoformat(),
            "to": (now + timedelta(minutes=2)).isoformat(),
        },
    )
    assert initial.status_code == 200, initial.text
    assert {row["code"]: row["total"] for row in initial.json()["initial"]} == {
        "cpu": 1500,
        "memory": 1024,
    }
    points = await api.get(
        f"/v1/companies/{company_id}/resources/history",
        params={
            "from": (now - timedelta(minutes=1)).isoformat(),
            "to": (now + timedelta(minutes=1)).isoformat(),
        },
    )
    assert points.status_code == 200, points.text
    assert points.json()["points"]
    assert {row["code"]: row["total"] for row in points.json()["points"][-1]["resources"]} == {
        "cpu": 1500,
        "memory": 1024,
    }
    async with app.state.db.write() as session:
        await session.execute(
            text("UPDATE availability_baseline SET available_from = :from_time"),
            {"from_time": now - timedelta(days=1)},
        )
        await session.execute(
            text(
                "INSERT INTO capacity_intervals "
                "(id, created_at, computer_id, user_id, company_id, starts_at, ends_at, "
                " closed, cpu_millis, memory_bytes, cpu_occupied_millis, "
                " memory_occupied_bytes) "
                "VALUES (:id, :created, :computer, NULL, :company, :starts, :ends, "
                " FALSE, 1000, 1024, 0, 0)"
            ),
            {
                "id": str(uuid4()),
                "created": now,
                "computer": computer.json()["id"].replace("-", ""),
                "company": str(company_id).replace("-", ""),
                "starts": now - timedelta(hours=3),
                "ends": now + timedelta(hours=1),
            },
        )
    availability = await api.get(
        f"/v1/companies/{company_id}/resources/availability-history",
        params={
            "from": (now - timedelta(hours=2)).isoformat(),
            "to": (now + timedelta(hours=1)).isoformat(),
        },
    )
    assert availability.status_code == 200, availability.text
    assert any(
        point["cpu_millis"] == 1000 and point["memory_bytes"] == 1024
        for point in availability.json()["points"]
    )
    first_at = datetime.fromisoformat(availability.json()["points"][0]["at"].replace("Z", "+00:00"))
    assert first_at == now - timedelta(hours=2)
    legacy = "{" + str(company_id).upper() + "}"
    key = str(company_id).replace("-", "").lower()
    async with app.state.db.write() as session:
        await session.execute(
            text(
                "UPDATE computer_resource_changes SET before_company_id = :legacy, "
                "after_company_id = :legacy, created_at = :old_time WHERE "
                "lower(replace(replace(replace(replace(cast(before_company_id as varchar), "
                "'urn:uuid:', ''), '-', ''), '{', ''), '}', '')) = :key OR "
                "lower(replace(replace(replace(replace(cast(after_company_id as varchar), "
                "'urn:uuid:', ''), '-', ''), '{', ''), '}', '')) = :key"
            ),
            {"legacy": legacy, "key": key, "old_time": now - timedelta(days=2)},
        )
    clock.now += timedelta(minutes=30)
    history_after = await api.get(
        f"/v1/companies/{company_id}/resources/history",
        params={
            "from": (clock.now - timedelta(hours=1)).isoformat(),
            "to": (clock.now + timedelta(hours=1)).isoformat(),
        },
    )
    assert history_after.status_code == 200, history_after.text
    assert {row["code"]: row["total"] for row in history_after.json()["initial"]} == {
        "cpu": 1500,
        "memory": 1024,
    }
    pool = await api.get(f"/v1/companies/{company_id}/resources/pool-history")
    assert pool.status_code == 200, pool.text
    pool_points = pool.json()["points"]
    assert [(point["cpu_millis"], point["memory_bytes"]) for point in pool_points] == [
        (0, 0),
        (1000, 1024),
        (0, 0),
    ]
    assert pool_points[1]["cpu_total_millis"] == 1000
    assert pool_points[1]["memory_total_bytes"] == 1024


async def test_legacy_dashed_user_resources_and_expected_owner(client, app):
    """Dashed users can read personal resources and use expected-owner guards.

    Why: Canonial path UUIDs must compare equal to the stored physical spelling.
    """
    if app.state.db.engine.dialect.name != "sqlite":
        pytest.skip("distinct physical UUID spellings are a SQLite legacy case")
    user_id = uuid4()
    email = "legacy-compute@example.com"
    password = "legacy compute password"
    async with app.state.db.write() as session:
        await session.execute(
            text(
                "INSERT INTO users "
                "(id, created_at, email, password_hash, first_name, last_name, name_search) "
                "VALUES (:id, CURRENT_TIMESTAMP, :email, :hash, 'Legacy', 'Compute', '')"
            ),
            {
                "id": str(user_id),
                "email": email,
                "hash": await hash_password(password),
            },
        )
    login = await client.post("/v1/auth/login", json={"email": email, "password": password})
    assert login.status_code == 200, login.text
    headers = {"Authorization": "Bearer " + login.json()["access_token"]}
    computer = await client.post(
        "/v1/computers",
        headers=headers,
        json={
            "name": "legacy-personal",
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
    assert computer.status_code == 201, computer.text
    computer_id = computer.json()["id"]
    credential = await client.post(f"/v1/computers/{computer_id}/credentials", headers=headers)
    assert credential.status_code == 201, credential.text
    listed = await client.get("/v1/computers", headers=headers, params={"user_id": str(user_id)})
    assert [row["id"] for row in listed.json()] == [computer_id]
    summary = await client.get(f"/v1/users/{user_id}/resources/summary", headers=headers)
    assert summary.status_code == 200, summary.text
    assert summary.json()["computer_count"] == 1
    overview = await client.get(f"/v1/users/{user_id}/resources/pool-overview", headers=headers)
    assert overview.status_code == 200, overview.text
    assert [row["id"] for row in overview.json()["computers"]] == [computer_id]
    now = app.state.clock()
    history = await client.get(
        f"/v1/users/{user_id}/resources/history",
        headers=headers,
        params={
            "from": (now + timedelta(minutes=1)).isoformat(),
            "to": (now + timedelta(minutes=2)).isoformat(),
        },
    )
    assert history.status_code == 200, history.text
    assert {row["code"]: row["total"] for row in history.json()["initial"]} == {
        "cpu": 1000,
        "memory": 1024,
    }
    legacy_user = "{" + str(user_id).upper() + "}"
    async with app.state.db.write() as session:
        await session.execute(
            text("UPDATE availability_baseline SET available_from = :from_time"),
            {"from_time": now - timedelta(days=1)},
        )
        await session.execute(
            text(
                "INSERT INTO capacity_intervals "
                "(id, created_at, computer_id, user_id, company_id, starts_at, ends_at, "
                " closed, cpu_millis, memory_bytes, cpu_occupied_millis, "
                " memory_occupied_bytes) "
                "VALUES (:id, :created, :computer, :user, NULL, :starts, :ends, "
                " FALSE, 1000, 1024, 0, 0)"
            ),
            {
                "id": str(uuid4()),
                "created": now,
                "computer": computer_id.replace("-", ""),
                "user": legacy_user,
                "starts": now - timedelta(hours=3),
                "ends": now + timedelta(hours=1),
            },
        )
    availability = await client.get(
        f"/v1/users/{user_id}/resources/availability-history",
        headers=headers,
        params={
            "from": (now - timedelta(hours=2)).isoformat(),
            "to": (now + timedelta(hours=1)).isoformat(),
        },
    )
    assert availability.status_code == 200, availability.text
    assert any(
        point["cpu_millis"] == 1000 and point["memory_bytes"] == 1024
        for point in availability.json()["points"]
    )
    first_at = datetime.fromisoformat(availability.json()["points"][0]["at"].replace("Z", "+00:00"))
    assert first_at == now - timedelta(hours=2)
    async with app.state.db.write() as session:
        await session.execute(
            text("DELETE FROM capacity_intervals WHERE user_id = :user"),
            {"user": legacy_user},
        )
        await session.execute(
            text(
                "UPDATE computers SET connected_user_id = :user WHERE "
                "lower(replace(replace(replace(cast(id as varchar), '-', ''), "
                "'{', ''), '}', '')) = :key"
            ),
            {
                "user": str(user_id),
                "key": computer_id.replace("-", "").lower(),
            },
        )
    moved = await client.patch(
        f"/v1/connected-computers/{computer_id}/pool",
        headers=headers,
        json={
            "company_id": None,
            "expected_company_id": None,
            "expected_user_id": str(user_id),
        },
    )
    assert moved.status_code == 200, moved.text
    rotated = await client.post(
        f"/v1/computers/{computer_id}/credentials",
        headers=headers,
        params={"expected_user_id": str(user_id)},
    )
    assert rotated.status_code == 201, rotated.text
    agent_headers = {"Authorization": "Bearer " + rotated.json()["token"]}
    changed = await client.patch(
        f"/v1/users/{user_id}",
        headers=headers,
        json={"password": "a replacement legacy password"},
    )
    assert changed.status_code == 200, changed.text
    assert (await client.get("/agent/v1/session", headers=agent_headers)).status_code == 401


async def test_password_change_keeps_company_legacy_credential(
    api, other_api, client, other_user, company, membership, app
):
    """A company-owned NULL-issuer credential is not personal and survives password change.

    Why: only the account's personal computers fall back to the registrant.
    """
    assert (
        await api.patch(f"/v1/memberships/{membership['id']}", json={"role": "admin"})
    ).status_code == 200
    computer = (
        await other_api.post(
            "/v1/computers",
            json={
                "name": "company-legacy-password",
                "os": "linux",
                "architecture": "amd64",
                "host_os": "linux",
                "host_architecture": "x86_64",
                "runtime": "oci",
                "cpu_millis": 1000,
                "memory_bytes": 1024,
                "disk_bytes": 4096,
                "company_id": company["id"],
            },
        )
    ).json()
    credential = (await other_api.post(f"/v1/computers/{computer['id']}/credentials")).json()
    async with app.state.db.write() as session:
        saved = await session.scalar(
            select(AgentCredential).where(AgentCredential.computer_id == computer["id"])
        )
        saved.created_by_user_id = None
    agent_headers = {"Authorization": "Bearer " + credential["token"]}
    assert (await client.get("/agent/v1/session", headers=agent_headers)).status_code == 200
    assert (
        await other_api.patch(
            f"/v1/users/{other_user['id']}",
            json={"password": "a replacement company password"},
        )
    ).status_code == 200
    assert (await client.get("/agent/v1/session", headers=agent_headers)).status_code == 200


async def test_company_token_issued_agent_credential_is_revoked(
    api, other_api, client, company, membership, company_token
):
    """A credential issued by a company token is revoked by the issuer's offboarding.

    Why: company-token principals have no user_id, so actor_id must be recorded.
    """
    assert (
        await api.patch(f"/v1/memberships/{membership['id']}", json={"role": "creator"})
    ).status_code == 200
    computer = (
        await other_api.post(
            "/v1/computers",
            json={
                "name": "company-token-worker",
                "os": "linux",
                "architecture": "amd64",
                "host_os": "linux",
                "host_architecture": "x86_64",
                "runtime": "oci",
                "cpu_millis": 1000,
                "memory_bytes": 1024,
                "disk_bytes": 4096,
                "company_id": company["id"],
            },
        )
    ).json()
    credential = await client.post(
        f"/v1/computers/{computer['id']}/credentials",
        headers={"Authorization": "Bearer " + company_token["token"]},
    )
    assert credential.status_code == 201, credential.text
    agent_headers = {"Authorization": "Bearer " + credential.json()["token"]}
    assert (await client.get("/agent/v1/session", headers=agent_headers)).status_code == 200
    me = (await api.get("/v1/users/me")).json()
    members = (await api.get("/v1/memberships", params={"company_id": company["id"]})).json()
    former = next(row for row in members if row["user_id"] == me["id"])
    assert (await api.delete(f"/v1/memberships/{former['id']}")).status_code == 204
    assert (await client.get("/agent/v1/session", headers=agent_headers)).status_code == 401


async def test_membership_removal_keeps_credential_issued_by_another_admin(
    api, other_api, client, company, membership
):
    """A known-issuer credential survives the registrant's removal.

    Why: the registrant fallback applies only to legacy NULL-issuer rows.
    """
    assert (
        await api.patch(f"/v1/memberships/{membership['id']}", json={"role": "admin"})
    ).status_code == 200
    computer = (
        await other_api.post(
            "/v1/computers",
            json={
                "name": "other-admin-issued",
                "os": "linux",
                "architecture": "amd64",
                "host_os": "linux",
                "host_architecture": "x86_64",
                "runtime": "oci",
                "cpu_millis": 1000,
                "memory_bytes": 1024,
                "disk_bytes": 4096,
                "company_id": company["id"],
            },
        )
    ).json()
    credential = (await api.post(f"/v1/computers/{computer['id']}/credentials")).json()
    headers = {"Authorization": "Bearer " + credential["token"]}
    assert (await api.delete(f"/v1/memberships/{membership['id']}")).status_code == 204
    assert (await client.get("/agent/v1/session", headers=headers)).status_code == 200


async def test_password_change_revokes_legacy_personal_credential(api, client, app):
    """A legacy personal credential without an issuer dies with the password.

    Why: rolling-deploy rows have NULL issuer but a personal owner.
    """
    computer = (
        await api.post(
            "/v1/computers",
            json={
                "name": "legacy-password-worker",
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
    ).json()
    credential = (await api.post(f"/v1/computers/{computer['id']}/credentials")).json()
    async with app.state.db.write() as session:
        saved = await session.scalar(
            select(AgentCredential).where(AgentCredential.computer_id == computer["id"])
        )
        saved.created_by_user_id = None
        await session.execute(
            text(
                "DELETE FROM computer_ownerships WHERE "
                "lower(replace(replace(replace(cast(computer_id as varchar), '-', ''), "
                "'{', ''), '}', '')) = :key"
            ),
            {"key": computer["id"].replace("-", "").lower()},
        )
    headers = {"Authorization": "Bearer " + credential["token"]}
    assert (await client.get("/agent/v1/session", headers=headers)).status_code == 200
    me = (await api.get("/v1/users/me")).json()
    assert (
        await api.patch(f"/v1/users/{me['id']}", json={"password": "a replacement password"})
    ).status_code == 200
    assert (await client.get("/agent/v1/session", headers=headers)).status_code == 401


async def test_legacy_spelled_computer_ownership_can_be_changed_and_deleted(api, company, app):
    """A legacy ownership PK remains writable and deletable through the API.

    Why: normalized lookup must not turn PATCH/DELETE into silent no-ops.
    """
    if app.state.db.engine.dialect.name != "sqlite":
        pytest.skip("distinct physical UUID spellings are a SQLite legacy case")
    computer = (
        await api.post(
            "/v1/computers",
            json={
                "name": "legacy-ownership",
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
    ).json()
    ownership_id = computer["ownership"]["id"]
    async with app.state.db.write() as session:
        await session.execute(
            text("UPDATE computer_ownerships SET id = :legacy WHERE id = :stored"),
            {
                "legacy": "{" + ownership_id.upper() + "}",
                "stored": ownership_id.replace("-", "").lower(),
            },
        )
    changed = await api.patch(
        f"/v1/computer-ownerships/{ownership_id}",
        json={"user_id": computer["ownership"]["user_id"]},
    )
    assert changed.status_code == 200, changed.text
    assert (await api.delete(f"/v1/computer-ownerships/{ownership_id}")).status_code == 204
    assert (await api.get(f"/v1/computer-ownerships/{ownership_id}")).status_code == 404


async def test_credential_rotation_retains_capacity_until_full_clean_start(
    api, client, agent_api, computer, running_command
):
    """Credential rotation revokes the old agent and fails work without releasing uncleaned sandboxes."""
    response = await api.post(f"/v1/computers/{computer['id']}/credentials")
    assert response.status_code == 201
    headers = {"Authorization": "Bearer " + response.json()["token"]}
    assert (await agent_api.post("/agent/v1/heartbeat")).status_code == 401
    current = (await client.get("/agent/v1/session", headers=headers)).json()
    assert current["session_id"] is None and not current["active"]
    assert (await api.get(f"/v1/computers/{computer['id']}")).json()["reserved_cpu"] == 1000
    result = (await api.get(f"/v1/commands/{running_command['command']['id']}/result")).json()
    assert result["status"] == "isolate_failed"
    response = await client.post(
        "/agent/v1/session",
        headers={**headers, "Idempotency-Key": "rotated-start"},
        json={"clean_start": True, "previous_session_id": None},
    )
    assert response.status_code == 200
    assert (await api.get(f"/v1/computers/{computer['id']}")).json()["reserved_cpu"] == 0


async def test_duplicate_and_invalid_computer_ownership_is_rejected(
    api, computer, user, company, other_user
):
    """Computer ownership enforces uniqueness, exactly one owner and authorization of the target owner."""
    base = {"computer_id": computer["id"]}
    assert (
        await api.post("/v1/computer-ownerships", json={**base, "user_id": user["id"]})
    ).status_code == 409
    for payload in [base, {**base, "user_id": user["id"], "company_id": company["id"]}]:
        assert (await api.post("/v1/computer-ownerships", json=payload)).status_code == 422
    path = f"/v1/computer-ownerships/{computer['ownership']['id']}"
    assert (await api.patch(path, json={"user_id": other_user["id"]})).status_code == 404
    assert (await api.get(path)).json() == computer["ownership"]


async def test_company_deletion_failure_preserves_memberships_and_tokens(
    api, client, company, company_token
):
    """A company referenced by a computer cannot be deleted and rollback preserves its members and tokens."""
    response = await api.post(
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
    assert response.status_code == 201
    assert (await api.delete(f"/v1/companies/{company['id']}")).status_code == 409
    assert len((await api.get("/v1/memberships", params={"company_id": company["id"]})).json()) == 1
    headers = {"Authorization": "Bearer " + company_token["token"]}
    assert (await client.get(f"/v1/companies/{company['id']}", headers=headers)).status_code == 200


@pytest.mark.parametrize(
    "computer",
    [
        {"architecture": "arm64"},
        {"os": "windows"},
        {"runtime": "other"},
        {"cpu_millis": 500},
        {"memory_bytes": 512},
        {"disk_bytes": 2048},
    ],
    indirect=True,
)
async def test_scheduler_requires_matching_capabilities_and_sufficient_capacity(
    api, agent_api, computer, provisioning_isolate
):
    """No assignment is sent to a computer with incompatible capabilities or insufficient resources."""
    response = await agent_api.post("/agent/v1/tasks/claim", json={"wait_seconds": 0.05})
    assert response.status_code == 200 and response.json()["tasks"] == []
    state = (await api.get(f"/v1/isolates/{provisioning_isolate['id']}")).json()
    assert state["status"] == "provisioning" and state["computer_id"] is None
    assert (await api.get(f"/v1/computers/{computer['id']}")).json()["reserved_cpu"] == 0


async def test_disabled_worker_finishes_work_but_receives_no_new_isolates(
    api, agent_api, computer, isolate, isolate_payload, run_task
):
    """Disabling a worker stops new allocation while still allowing current results and cleanup."""
    assert (
        await api.patch(f"/v1/computers/{computer['id']}", json={"enabled": False})
    ).status_code == 200
    assert (
        await agent_api.post(f"/agent/v1/tasks/{run_task['id']}/complete", json={"returncode": 0})
    ).status_code == 200
    response = await api.post(
        "/v1/isolates", headers={"Idempotency-Key": "waiting"}, json=isolate_payload
    )
    assert response.status_code == 202
    assert (await agent_api.post("/agent/v1/tasks/claim", json={"wait_seconds": 0.05})).json()[
        "tasks"
    ] == []
    assert (
        await api.patch(f"/v1/computers/{computer['id']}", json={"enabled": True})
    ).status_code == 200
    task = (await agent_api.post("/agent/v1/tasks/claim", json={"wait_seconds": 2})).json()[
        "tasks"
    ][0]
    assert task["isolate_id"] == response.json()["id"]


async def test_other_owner_worker_does_not_join_personal_pool(
    client, api, other_agent, provisioning_isolate
):
    """An otherwise suitable computer owned by another user cannot claim a personal isolate."""
    response = await client.post(
        "/agent/v1/tasks/claim", headers=other_agent["headers"], json={"wait_seconds": 0.05}
    )
    assert response.status_code == 200 and response.json()["tasks"] == []
    assert (await api.get(f"/v1/isolates/{provisioning_isolate['id']}")).json()[
        "computer_id"
    ] is None


async def test_unknown_computer_resources_return_not_found(api):
    """Unknown computers and ownership IDs return 404 for inventory and credential operations."""
    key = str(uuid4())
    for path in [f"/v1/computers/{key}", f"/v1/computer-ownerships/{key}"]:
        assert (await api.get(path)).status_code == 404
    assert (await api.post(f"/v1/computers/{key}/credentials")).status_code == 404
