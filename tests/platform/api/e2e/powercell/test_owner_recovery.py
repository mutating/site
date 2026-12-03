"""Account-authorized unbinding and reattachment through the same UUID."""

from uuid import uuid4

import pytest

from .conftest import connect_device, connection_payload

pytestmark = pytest.mark.anyio


async def test_pool_owner_can_recover_a_mac_registered_by_a_member(
    api, other_api, other_user, client
):
    """A pool administrator can confirm recovery for a member's lost local key.

    The initial conflict and cancellation of a lost PUT reply both provide
    the revision for explicit recovery. Cancellation by the pool owner leaves
    the registration in place until the owner confirms unbinding.
    """
    company = await api.post("/v1/companies", json={"name": "Recovery pool"})
    assert company.status_code == 201, company.text
    company_id = company.json()["id"]
    membership = await api.post(
        "/v1/memberships",
        json={
            "company_id": company_id,
            "user_id": other_user["id"],
            "role": "user",
            "permissions": ["resources.manage"],
        },
    )
    assert membership.status_code == 201, membership.text
    computer_id = str(uuid4())
    device = await connect_device(other_api, computer_id, company_id=company_id)
    observed = await api.get(device.path)
    assert observed.status_code == 200, observed.text
    assert observed.json() == {"connected": True, "revision": 1}
    revision = observed.json()["revision"]
    refused = await api.put(
        device.path, json=connection_payload(f"agt_{uuid4().hex}", revision=revision)
    )
    assert refused.status_code == 409, refused.text
    assert refused.json()["code"] == "computer_recovery_required"
    assert refused.headers["X-PowerCell-Connection-Revision"] == str(revision)

    bearer = device.binding["credential"]
    attempt = connection_payload(bearer)
    survived = await api.request(
        "DELETE",
        device.path,
        json={
            "expected_revision": attempt["expected_revision"],
            "credential_hash": attempt["credential_hash"],
            "protocol_version": attempt["protocol_version"],
        },
    )
    assert survived.status_code == 200, survived.text
    assert survived.json() == {
        "unbound": False,
        "computer_id": computer_id,
        "revision": revision,
    }
    assert (
        await client.get("/agent/v1/session", headers={"Authorization": f"Bearer {bearer}"})
    ).status_code == 200

    confirmed = await api.post(
        f"/v1/computers/{computer_id}/unbind",
        headers={"Idempotency-Key": str(uuid4())},
        json={
            "cleanup_confirmed": True,
            "expected_revision": revision,
            "protocol_version": 1,
        },
    )
    assert confirmed.status_code == 200, confirmed.text
    assert (await api.get(device.path)).json() == {
        "connected": False,
        "revision": revision + 1,
    }


@pytest.mark.parametrize("expected_revision", [1, None])
async def test_versioned_recovery_cannot_unbind_an_unversioned_computer(
    api, computer, expected_revision
):
    """An ordinary computer keeps its owner even if a recovery request omits the revision."""
    path = f"/v1/computers/{computer['id']}"
    payload = {"cleanup_confirmed": True, "protocol_version": 1}
    if expected_revision is not None:
        payload["expected_revision"] = expected_revision
    refused = await api.post(
        f"{path}/unbind",
        headers={"Idempotency-Key": str(uuid4())},
        json=payload,
    )
    assert refused.status_code == 409, refused.text
    assert refused.json()["code"] == "computer_connection_changed"
    owners = (await api.get("/v1/computer-ownerships")).json()
    assert any(owner["id"] == computer["ownership"]["id"] for owner in owners)


@pytest.mark.parametrize("assigned_again", [False, True])
async def test_owner_can_finish_unbinding_after_the_pool_is_removed(
    api, other_api, client, bound_device, assigned_again
):
    """An explicitly detached pool can leave a signed-in Mac without a key.

    The registering account can finish unbinding that entry. A wrong account
    must receive an error so the client can keep the cleanup receipt. A new
    pool assignment must leave the entry in the connected inventory.
    """
    computer_id = bound_device.binding["computer_id"]
    credential = bound_device.binding["credential"]
    ownership = (await api.get("/v1/computer-ownerships")).json()
    owner = next(row for row in ownership if row["computer_id"] == computer_id)
    removed = await api.delete(f"/v1/computer-ownerships/{owner['id']}")
    assert removed.status_code == 204, removed.text
    roster = "/v1/connected-computers"
    assert (await api.get(roster)).json()["items"][0]["pool"] is None
    device = {"Authorization": f"Bearer {credential}"}
    assert (await client.get("/agent/v1/session", headers=device)).status_code == 401
    renamed = await api.patch(f"/v1/computers/{computer_id}", json={"name": "Retained Mac"})
    assert renamed.status_code == 200, renamed.text
    assert (await api.get(bound_device.path)).json() == {
        "revision": 1,
        "connected": True,
    }

    recovery = f"/v1/computers/{computer_id}/unbind"
    data = {
        "cleanup_confirmed": True,
        "protocol_version": 1,
        "expected_revision": 1,
    }
    unrelated = await other_api.post(recovery, headers={"Idempotency-Key": str(uuid4())}, json=data)
    assert unrelated.status_code == 404, unrelated.text
    assert (await api.get(roster)).json()["total"] == 1
    if assigned_again:
        company = await api.post("/v1/companies", json={"name": "Current pool"})
        assert company.status_code == 201, company.text
        assigned = await api.patch(
            f"{roster}/{computer_id}/pool",
            json={"company_id": company.json()["id"], "expected_company_id": None},
        )
        assert assigned.status_code == 200, assigned.text

    headers = {"Idempotency-Key": str(uuid4())}
    for _ in range(2):
        confirmed = await api.post(recovery, headers=headers, json=data)
        assert confirmed.json() == {"unbound": True, "computer_id": computer_id}
    assert (await api.get(roster)).json()["total"] == int(assigned_again)


async def test_account_recovery_revokes_credential_and_reuses_device(
    api, client, bound_device, other_api
):
    """The owner can clean up after losing the bearer and the Mac keeps its ID.

    Recovery advances the UUID revision once across repeated requests. The next
    local account can connect the detached Mac while the old bearer stays revoked.
    """
    computer_id = bound_device.binding["computer_id"]
    revision = (await api.get(bound_device.path)).json()["revision"]
    for _ in range(2):
        response = await api.post(
            f"/v1/computers/{computer_id}/unbind",
            headers={"Idempotency-Key": "owner-recovery"},
            json={
                "cleanup_confirmed": True,
                "expected_revision": revision,
                "protocol_version": 1,
            },
        )
        assert response.status_code == 200, response.text
    agent = {"Authorization": "Bearer " + bound_device.binding["credential"]}
    assert (await client.get("/agent/v1/session", headers=agent)).status_code == 401

    response = await other_api.get(bound_device.path)
    assert response.status_code == 200, response.text
    assert response.json() == {"revision": revision + 1, "connected": False}
    replacement = await connect_device(
        other_api,
        computer_id,
        revision=response.json()["revision"],
        name="Recovered Mac",
    )
    assert replacement.binding["credential"] != bound_device.binding["credential"]
    assert (await api.get("/v1/connected-computers")).json()["items"] == []
    roster = await other_api.get("/v1/connected-computers")
    assert [(item["id"], item["name"]) for item in roster.json()["items"]] == [
        (computer_id, "Recovered Mac")
    ]


async def test_account_recovery_accepts_the_revision_after_an_inventory_edit(
    api, client, bound_device
):
    """Inventory edits preserve the active revision used for accountable cleanup."""
    computer = f"/v1/computers/{bound_device.binding['computer_id']}"
    path = f"{computer}/unbind"
    key = bound_device.binding["credential"]
    revision = (await api.get(bound_device.path)).json()["revision"]
    changed = await api.patch(computer, json={"name": "Renamed Mac"})
    assert changed.status_code == 200, changed.text
    data = {
        "cleanup_confirmed": True,
        "protocol_version": 1,
        "expected_revision": revision,
    }
    assert (await api.get(bound_device.path)).json()["revision"] == revision
    agent = {"Authorization": f"Bearer {key}"}
    headers = {"Idempotency-Key": str(uuid4())}
    for _ in range(2):
        confirmed = await api.post(path, headers=headers, json=data)
        assert confirmed.status_code == 200, confirmed.text
    assert (await client.get("/agent/v1/session", headers=agent)).status_code == 401


@pytest.mark.parametrize("new_owner", [False, True])
async def test_delayed_owner_unbind_leaves_the_new_connection_active(
    api, other_api, client, bound_device, new_owner
):
    """Delayed recovery scoped by an old revision leaves its replacement running."""
    computer_id = bound_device.binding["computer_id"]
    old_key = bound_device.binding["credential"]
    old_revision = (await api.get(bound_device.path)).json()["revision"]
    stale = {
        "cleanup_confirmed": True,
        "protocol_version": 1,
        "expected_revision": old_revision,
    }
    unbound = await client.post(
        "/agent/v1/unbind",
        headers={"Authorization": f"Bearer {old_key}", "Idempotency-Key": str(uuid4())},
        json={"cleanup_confirmed": True},
    )
    assert unbound.status_code == 200, unbound.text
    revision = (await api.get(bound_device.path)).json()["revision"]
    owner_api = other_api if new_owner else api
    new_device = await connect_device(owner_api, computer_id, revision=revision)
    new_agent = {"Authorization": f"Bearer {new_device.binding['credential']}"}
    active = await client.post(
        "/agent/v1/session",
        headers={**new_agent, "Idempotency-Key": str(uuid4())},
        json={"protocol_version": 1, "clean_start": True},
    )
    assert active.status_code == 200, active.text

    path = f"/v1/computers/{computer_id}/unbind"
    delayed = await api.post(path, headers={"Idempotency-Key": str(uuid4())}, json=stale)
    assert delayed.status_code == 200, delayed.text
    assert delayed.json() == {"unbound": True, "computer_id": computer_id}
    future = await owner_api.post(
        path,
        headers={"Idempotency-Key": str(uuid4())},
        json={**stale, "expected_revision": revision + 2},
    )
    assert future.status_code == 409, future.text
    assert future.json()["code"] == "computer_connection_changed"
    unspecified = await owner_api.post(
        path,
        headers={"Idempotency-Key": str(uuid4())},
        json={"cleanup_confirmed": True},
    )
    assert unspecified.status_code == 409, unspecified.text
    session = await client.get("/agent/v1/session", headers=new_agent)
    assert session.status_code == 200, session.text
    assert session.json()["session_id"] == active.json()["session_id"]

    current = {
        "cleanup_confirmed": True,
        "protocol_version": 1,
        "expected_revision": (await owner_api.get(bound_device.path)).json()["revision"],
    }
    headers = {"Idempotency-Key": str(uuid4())}
    assert (await owner_api.post(path, headers=headers, json=current)).status_code == 200
    assert (await owner_api.post(path, headers=headers, json=current)).status_code == 200


async def test_delayed_cleanup_preserves_a_reconnection_without_a_pool(api, client, bound_device):
    """Only the replacement's own revision can unlink it after its pool is removed.

    A delayed cleanup for the previous connection must leave the newer entry
    connected even when the account is the same and no active credential remains.
    """
    computer_id = bound_device.binding["computer_id"]
    old_key = bound_device.binding["credential"]
    old_revision = (await api.get(bound_device.path)).json()["revision"]
    unbound = await client.post(
        "/agent/v1/unbind",
        headers={"Authorization": f"Bearer {old_key}", "Idempotency-Key": str(uuid4())},
        json={"cleanup_confirmed": True},
    )
    assert unbound.status_code == 200, unbound.text
    revision = (await api.get(bound_device.path)).json()["revision"]
    await connect_device(api, computer_id, revision=revision)
    replacement_revision = (await api.get(bound_device.path)).json()["revision"]
    ownerships = (await api.get("/v1/computer-ownerships")).json()
    ownership = next(row for row in ownerships if row["computer_id"] == computer_id)
    removed = await api.delete(f"/v1/computer-ownerships/{ownership['id']}")
    assert removed.status_code == 204, removed.text

    roster = "/v1/connected-computers"
    for target, expected_total in ((old_revision, 1), (replacement_revision, 0)):
        cleaned = await api.post(
            f"/v1/computers/{computer_id}/unbind",
            headers={"Idempotency-Key": str(uuid4())},
            json={
                "cleanup_confirmed": True,
                "protocol_version": 1,
                "expected_revision": target,
            },
        )
        assert cleaned.status_code == 200, cleaned.text
        assert (await api.get(roster)).json()["total"] == expected_total


async def test_account_cleanup_acknowledges_a_deleted_computer(api, bound_device):
    """Deleting the Mac remotely still lets the local client finish signing out."""
    computer_id = bound_device.binding["computer_id"]
    path = f"/v1/computers/{computer_id}"
    assert (await api.delete(path)).status_code == 204
    revision = (await api.get(bound_device.path)).json()["revision"]
    response = await api.post(
        f"{path}/unbind",
        headers={"Idempotency-Key": str(uuid4())},
        json={
            "cleanup_confirmed": True,
            "protocol_version": 1,
            "expected_revision": revision - 1,
        },
    )
    assert response.status_code == 200, response.text
    assert response.json() == {"unbound": True, "computer_id": computer_id}
    assert (await api.get(bound_device.path)).json()["revision"] == revision


async def test_account_cleanup_acknowledges_a_key_already_unbound_elsewhere(
    api, client, bound_device
):
    """A finished unbind can be acknowledged to a Mac that still has the old local key."""
    key = bound_device.binding["credential"]
    computer_id = bound_device.binding["computer_id"]
    unbound = await client.post(
        "/agent/v1/unbind",
        headers={"Authorization": f"Bearer {key}", "Idempotency-Key": str(uuid4())},
        json={"cleanup_confirmed": True},
    )
    assert unbound.status_code == 200, unbound.text
    revision = (await api.get(bound_device.path)).json()["revision"]
    path = f"/v1/computers/{computer_id}/unbind"
    headers = {"Idempotency-Key": str(uuid4())}
    data = {
        "cleanup_confirmed": True,
        "protocol_version": 1,
        "expected_revision": revision - 1,
    }
    response = await api.post(path, headers=headers, json=data)
    assert response.status_code == 200, response.text
    assert response.json() == {"unbound": True, "computer_id": computer_id}
    assert (await api.get(bound_device.path)).json()["revision"] == revision

    replacement = await connect_device(api, computer_id, revision=revision)
    repeated = await api.post(path, headers=headers, json=data)
    assert repeated.status_code == 200, repeated.text
    assert repeated.json() == response.json()
    different = await api.post(
        path, headers=headers, json={**data, "expected_revision": revision + 1}
    )
    assert different.status_code == 409, different.text
    assert different.json()["code"] == "idempotency_conflict"
    agent = {"Authorization": f"Bearer {replacement.binding['credential']}"}
    assert (await client.get("/agent/v1/session", headers=agent)).status_code == 200


@pytest.mark.parametrize("password_login", [True, False])
async def test_removing_a_pool_fences_requests_prepared_before_the_removal(
    api, client, user, password_login
):
    """A delayed PUT or cancel cannot undo pool removal or skip account cleanup.

    A password registration retains its old cleanup revision while unpooled.
    An API-token registration has no such account binding and advances its revision.
    """
    headers = user["headers"]
    if not password_login:
        token = await api.post(
            "/v1/api-tokens",
            json={"user_id": user["id"], "name": "Worker", "scopes": ["manage"]},
        )
        assert token.status_code == 201, token.text
        headers = {"Authorization": "Bearer " + token.json()["token"]}
    path = f"/v1/computers/{uuid4()}/connection"
    assert (
        await client.put(path, headers=headers, json=connection_payload(f"agt_{uuid4().hex}"))
    ).status_code == 200
    revision = (await client.get(path, headers=headers)).json()["revision"]
    pending = connection_payload(f"agt_{uuid4().hex}", revision=revision)
    receipt = {
        key: pending[key] for key in ("protocol_version", "credential_hash", "expected_revision")
    }
    (owner,) = (await api.get("/v1/computer-ownerships")).json()
    assert (await api.delete(f"/v1/computer-ownerships/{owner['id']}")).status_code == 204

    delayed = await client.put(path, headers=headers, json=pending)
    assert delayed.status_code == 409, delayed.text
    assert delayed.json()["code"] == (
        "computer_recovery_required" if password_login else "computer_connection_changed"
    )
    assert (await client.request("DELETE", path, headers=headers, json=receipt)).status_code == 200
    assert (await client.get(path, headers=headers)).json() == {
        "revision": revision + int(not password_login),
        "connected": password_login,
    }
