"""Access regressions exercise real HTTP requests and committed concurrent SQL changes."""

import asyncio
from uuid import uuid4

import pytest

from tests.platform.api.e2e.powercell.conftest import connect_device

pytestmark = pytest.mark.anyio


async def test_computer_list_does_not_mix_authorized_rows_with_new_private_capacities(
    api, other_api, user, shared_review_computer, paused_computer_list
):
    """A list started before ownership transfer may show its authorized snapshot, but must not reveal the new private owner's resource changes; later reads use the same hidden 404 as a missing computer."""
    computer = shared_review_computer
    entered, resume = paused_computer_list
    pending = asyncio.create_task(other_api.get("/v1/computers"))
    try:
        await asyncio.wait_for(entered.wait(), timeout=5)
        response = await api.patch(
            f"/v1/computer-ownerships/{computer['ownership']['id']}",
            json={"user_id": user["id"]},
        )
        assert response.status_code == 200, response.text
        response = await api.patch(f"/v1/computers/{computer['id']}", json={"cpu_millis": 777000})
        assert response.status_code == 200, response.text
    finally:
        resume.set()
        response = await asyncio.wait_for(pending, timeout=5)
    assert response.status_code == 200, response.text
    assert len(response.json()) == 1
    assert response.json()[0]["id"] == computer["id"]
    assert response.json()[0]["cpu_millis"] == computer["cpu_millis"]
    assert response.json()[0]["memory_bytes"] == computer["memory_bytes"]
    response = await other_api.get(f"/v1/computers/{computer['id']}")
    assert response.status_code == 404 and response.json() == {"detail": "Resource not found"}
    response = await other_api.get("/v1/computers")
    assert response.status_code == 200 and response.json() == []


@pytest.mark.parametrize("settings", [{"controller_enabled": False}], indirect=True)
@pytest.mark.parametrize("reattach", [False, True])
async def test_agent_session_rejects_key_retired_during_authentication(
    client, api, agent_api, computer, paused_agent_computer_lookup, reattach
):
    """A started session lookup rejects a key retired before reading its computer.

    Reusing the same UUID for a new connection must not authorize the old key.
    """
    entered, resume = paused_agent_computer_lookup
    path = f"/v1/computers/{computer['id']}"
    pending = asyncio.create_task(agent_api.get("/agent/v1/session"))
    try:
        await asyncio.wait_for(entered.wait(), timeout=5)
        response = await api.delete(path)
        assert response.status_code == 204, response.text
        if reattach:
            revision = (await api.get(f"{path}/connection")).json()["revision"]
            replacement = await connect_device(api, computer["id"], revision=revision)
    finally:
        resume.set()
        response = await asyncio.wait_for(pending, timeout=5)
    assert response.status_code == 401, response.text
    assert response.json() == {"detail": "Invalid agent credential"}
    if reattach:
        agent = {"Authorization": f"Bearer {replacement.binding['credential']}"}
        assert (await client.get("/agent/v1/session", headers=agent)).status_code == 200


@pytest.mark.parametrize(
    "route",
    [
        "/users",
        "/users/me",
        "/users/{user_id}",
        "/invitations",
        "/organization-directory",
        "/api-tokens?user_id={user_id}",
    ],
)
async def test_user_deletion_between_authentication_and_profile_read_returns_401(
    api, user, paused_profile_lookup, route
):
    """Each endpoint reading the issuer profile must retain the token_invalid 401 contract instead of returning 500."""
    entered, resume = paused_profile_lookup
    path = "/v1" + route.format(user_id=user["id"])
    pending = asyncio.create_task(api.get(path))
    try:
        await asyncio.wait_for(entered.wait(), timeout=5)
        response = await api.delete(f"/v1/users/{user['id']}")
        assert response.status_code == 204, response.text
    finally:
        resume.set()
        response = await asyncio.wait_for(pending, timeout=5)
    assert response.status_code == 401, response.text
    assert response.json() == {"detail": "Invalid token issuer", "code": "token_invalid"}


async def test_invitation_link_read_uses_a_consistent_snapshot(
    api, other_api, user, paused_profile_lookup
):
    """A link read that started before deletion finishes from its snapshot without a 500."""
    other_company = (await other_api.post("/v1/companies", json={"name": "Other company"})).json()
    link = (
        await other_api.post("/v1/invitations", json={"company_id": other_company["id"]})
    ).json()
    entered, resume = paused_profile_lookup
    pending = asyncio.create_task(api.get(f"/v1/invitations/link/{link['token']}"))
    try:
        await asyncio.wait_for(entered.wait(), timeout=5)
        # The read started in a snapshot, so the in-flight view stays consistent;
        # deletion commits independently and affects only later requests.
        response = await api.delete(f"/v1/users/{user['id']}")
        assert response.status_code == 204, response.text
    finally:
        resume.set()
        response = await asyncio.wait_for(pending, timeout=5)
    assert response.status_code == 200, response.text


@pytest.mark.parametrize("limit, offset", [(1, 0), (2, 1), (2, 3)])
async def test_computer_list_paginates_computers_without_splitting_their_resources(
    api, paginated_review_computers, limit, offset
):
    """The joined resource read preserves computer-level limits, ordering, empty pages and complete CPU/memory values without duplicate computers."""
    response = await api.get("/v1/computers", params={"limit": limit, "offset": offset})
    assert response.status_code == 200, response.text
    expected = paginated_review_computers[offset : offset + limit]
    assert [row["id"] for row in response.json()] == [row["id"] for row in expected]
    assert [(row["cpu_millis"], row["memory_bytes"]) for row in response.json()] == [
        (row["cpu_millis"], row["memory_bytes"]) for row in expected
    ]


@pytest.mark.parametrize("access_token", [{"scopes": ["manage"]}], indirect=True)
@pytest.mark.parametrize("mode, status", [("anonymous", 401), ("foreign", 404), ("limited", 403)])
async def test_rejected_password_changes_do_not_perform_argon2_work(
    client, user, other_user, access_token, password_hash_observer, mode, status
):
    """Anonymous, foreign-profile and insufficient-scope password changes fail before expensive hashing; foreign profiles retain the same 404 body as absent resources."""
    headers = {}
    target = str(uuid4())
    if mode == "foreign":
        headers = user["headers"]
        target = other_user["id"]
    elif mode == "limited":
        headers = {"Authorization": "Bearer " + access_token["token"]}
        target = user["id"]
    response = await client.patch(
        f"/v1/users/{target}", headers=headers, json={"password": "replacement long password"}
    )
    assert response.status_code == status, response.text
    assert password_hash_observer["calls"] == 0
    if mode == "foreign":
        assert response.json() == {"detail": "Resource not found"}


async def test_authorized_password_change_hashes_once_and_keeps_login_and_revocation_semantics(
    api, client, user, access_token, password_hash_observer
):
    """A permitted password update performs one real hash, accepts the new password and revokes both login and delegated tokens."""
    replacement = "replacement long password"
    response = await api.patch(f"/v1/users/{user['id']}", json={"password": replacement})
    assert response.status_code == 200, response.text
    assert password_hash_observer["calls"] == 1
    assert (await api.get("/v1/users/me")).status_code == 401
    response = await client.get(
        "/v1/users/me", headers={"Authorization": "Bearer " + access_token["token"]}
    )
    assert response.status_code == 401, response.text
    response = await client.post(
        "/v1/auth/login", json={"email": user["email"], "password": user["password"]}
    )
    assert response.status_code == 401, response.text
    response = await client.post(
        "/v1/auth/login", json={"email": user["email"], "password": replacement}
    )
    assert response.status_code == 200, response.text


async def test_password_change_rechecks_revocation_after_hashing_without_holding_write_lock(
    api, client, user, access_token, password_hash_observer
):
    """Revocation can commit while a real password hash is in progress, and its final authorization rejects the update without changing the original password."""
    observer = password_hash_observer
    observer["pause"] = True
    replacement = "replacement long password"
    pending = asyncio.create_task(
        client.patch(
            f"/v1/users/{user['id']}",
            headers={"Authorization": "Bearer " + access_token["token"]},
            json={"password": replacement},
        )
    )
    try:
        await asyncio.wait_for(observer["entered"].wait(), timeout=5)
        response = await asyncio.wait_for(
            api.patch(f"/v1/access-tokens/{access_token['id']}", json={"revoke": True}),
            timeout=3,
        )
        assert response.status_code == 200, response.text
    finally:
        observer["resume"].set()
        response = await asyncio.wait_for(pending, timeout=5)
    assert response.status_code == 401, response.text
    assert observer["calls"] == 1
    assert (await api.get("/v1/users/me")).status_code == 200
    response = await client.post(
        "/v1/auth/login", json={"email": user["email"], "password": replacement}
    )
    assert response.status_code == 401, response.text
    response = await client.post(
        "/v1/auth/login", json={"email": user["email"], "password": user["password"]}
    )
    assert response.status_code == 200, response.text
