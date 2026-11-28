"""Account-authorized unbinding and reattachment through the same UUID."""

from hashlib import sha256
from uuid import uuid4

import pytest

from .conftest import connect_device

pytestmark = pytest.mark.anyio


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

    recovery = f"/v1/computers/{computer_id}/unbind"
    data = {
        "cleanup_confirmed": True,
        "expected_credential_hash": sha256(credential.encode()).hexdigest(),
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

    The next local account can connect the detached Mac to its own pool, while
    the previous bearer stays revoked and its former pool loses the computer.
    """
    computer_id = bound_device.binding["computer_id"]
    revision = (await api.get(bound_device.path)).json()["revision"]
    for _ in range(2):
        response = await api.post(
            f"/v1/computers/{computer_id}/unbind",
            headers={"Idempotency-Key": "owner-recovery"},
            json={"cleanup_confirmed": True, "expected_revision": revision},
        )
        assert response.status_code == 200, response.text
    agent = {"Authorization": "Bearer " + bound_device.binding["credential"]}
    assert (await client.get("/agent/v1/session", headers=agent)).status_code == 401

    response = await other_api.get(bound_device.path)
    assert response.status_code == 200, response.text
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


async def test_account_recovery_honors_both_supplied_connection_conditions(
    api, client, bound_device
):
    """A matching fingerprint cannot bypass a stale revision after an inventory update."""
    computer = f"/v1/computers/{bound_device.binding['computer_id']}"
    path = f"{computer}/unbind"
    key = bound_device.binding["credential"]
    revision = (await api.get(bound_device.path)).json()["revision"]
    changed = await api.patch(computer, json={"name": "Renamed Mac"})
    assert changed.status_code == 200, changed.text
    data = {
        "cleanup_confirmed": True,
        "expected_credential_hash": sha256(key.encode()).hexdigest(),
        "expected_revision": revision,
    }
    delayed = await api.post(path, headers={"Idempotency-Key": str(uuid4())}, json=data)
    assert delayed.status_code == 409, delayed.text
    assert delayed.json()["code"] == "computer_connection_changed"
    agent = {"Authorization": f"Bearer {key}"}
    assert (await client.get("/agent/v1/session", headers=agent)).status_code == 200

    data["expected_revision"] = (await api.get(bound_device.path)).json()["revision"]
    headers = {"Idempotency-Key": str(uuid4())}
    for _ in range(2):
        confirmed = await api.post(path, headers=headers, json=data)
        assert confirmed.status_code == 200, confirmed.text
    assert (await client.get("/agent/v1/session", headers=agent)).status_code == 401


@pytest.mark.parametrize("new_owner", [False, True])
async def test_delayed_owner_unbind_leaves_the_new_connection_active(
    api, other_api, client, bound_device, new_owner
):
    """Delayed recovery scoped by an old key or revision leaves its replacement running."""
    computer_id = bound_device.binding["computer_id"]
    old_key = bound_device.binding["credential"]
    old_revision = (await api.get(bound_device.path)).json()["revision"]
    stale = {
        "cleanup_confirmed": True,
        "expected_credential_hash": sha256(old_key.encode()).hexdigest(),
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
        json={"clean_start": True},
    )
    assert active.status_code == 200, active.text

    path = f"/v1/computers/{computer_id}/unbind"
    delayed = await api.post(path, headers={"Idempotency-Key": str(uuid4())}, json=stale)
    assert delayed.status_code == 200, delayed.text
    assert delayed.json() == {"unbound": True, "computer_id": computer_id}
    revision_conflict = await owner_api.post(
        path,
        headers={"Idempotency-Key": str(uuid4())},
        json={"cleanup_confirmed": True, "expected_revision": old_revision},
    )
    assert revision_conflict.status_code == 409, revision_conflict.text
    assert revision_conflict.json()["code"] == "computer_connection_changed"
    unspecified = await owner_api.post(
        path, headers={"Idempotency-Key": str(uuid4())}, json={"cleanup_confirmed": True}
    )
    assert unspecified.status_code == 409, unspecified.text
    session = await client.get("/agent/v1/session", headers=new_agent)
    assert session.status_code == 200, session.text
    assert session.json()["session_id"] == active.json()["session_id"]

    current = {
        "cleanup_confirmed": True,
        "expected_credential_hash": sha256(new_device.binding["credential"].encode()).hexdigest(),
    }
    headers = {"Idempotency-Key": str(uuid4())}
    assert (await owner_api.post(path, headers=headers, json=current)).status_code == 200
    assert (await owner_api.post(path, headers=headers, json=current)).status_code == 200


async def test_delayed_cleanup_preserves_a_reconnection_without_a_pool(api, client, bound_device):
    """Only the replacement's own revoked key can unlink it after its pool is removed.

    A delayed cleanup for the previous connection must leave the newer entry
    connected even when the account is the same and no active credential remains.
    """
    computer_id = bound_device.binding["computer_id"]
    old_key = bound_device.binding["credential"]
    unbound = await client.post(
        "/agent/v1/unbind",
        headers={"Authorization": f"Bearer {old_key}", "Idempotency-Key": str(uuid4())},
        json={"cleanup_confirmed": True},
    )
    assert unbound.status_code == 200, unbound.text
    revision = (await api.get(bound_device.path)).json()["revision"]
    replacement = await connect_device(api, computer_id, revision=revision)
    ownerships = (await api.get("/v1/computer-ownerships")).json()
    ownership = next(row for row in ownerships if row["computer_id"] == computer_id)
    removed = await api.delete(f"/v1/computer-ownerships/{ownership['id']}")
    assert removed.status_code == 204, removed.text

    roster = "/v1/connected-computers"
    for key, expected_total in ((old_key, 1), (replacement.binding["credential"], 0)):
        cleaned = await api.post(
            f"/v1/computers/{computer_id}/unbind",
            headers={"Idempotency-Key": str(uuid4())},
            json={
                "cleanup_confirmed": True,
                "expected_credential_hash": sha256(key.encode()).hexdigest(),
            },
        )
        assert cleaned.json() == {"unbound": True, "computer_id": computer_id}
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
            "expected_credential_hash": sha256(
                bound_device.binding["credential"].encode()
            ).hexdigest(),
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
    response = await api.post(
        f"/v1/computers/{computer_id}/unbind",
        headers={"Idempotency-Key": str(uuid4())},
        json={
            "cleanup_confirmed": True,
            "expected_credential_hash": sha256(key.encode()).hexdigest(),
        },
    )
    assert response.status_code == 200, response.text
    assert response.json() == {"unbound": True, "computer_id": computer_id}
    assert (await api.get(bound_device.path)).json()["revision"] == revision
