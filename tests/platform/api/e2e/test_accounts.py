"""Account, company, membership and token contracts exercised over real HTTP."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import delete, select, text

from tests.platform.api.e2e.test_database_file_storage import png_bytes
from tests.platform.api.token_helpers import move_to_legacy
from throng_api.models import (
    AccessToken,
    AgentCredential,
    CIRoute,
    CIRouteRevision,
    Company,
    LegacyCredential,
    Membership,
)
from throng_api.security import digest

pytestmark = pytest.mark.anyio


async def test_user_crud_and_case_normalization(client):
    """Register, log in, read, update and delete a user without exposing secrets."""
    response = await client.post(
        "/v1/users",
        json={
            "email": "Mixed@EXAMPLE.com",
            "password": "a sufficiently long password",
            "first_name": " Mixed ",
            "last_name": " Example ",
            "nickname": "MiXeD",
        },
    )
    assert response.status_code == 201
    user = response.json()
    assert user["email"] == "mixed@example.com" and user["nickname"] == "mixed"
    assert user["first_name"] == "Mixed"
    assert "password" not in user and "password_hash" not in user
    response = await client.post(
        "/v1/auth/login",
        json={"email": "MIXED@example.com", "password": "a sufficiently long password"},
    )
    assert response.status_code == 200
    client.headers["Authorization"] = "Bearer " + response.json()["access_token"]
    for path in ["/v1/users/me", f"/v1/users/{user['id']}"]:
        response = await client.get(path)
        assert response.status_code == 200 and response.json() == user
    assert (await client.get("/v1/users")).json() == [user]
    response = await client.patch(
        f"/v1/users/{user['id']}",
        json={
            "email": "NEW@example.com",
            "nickname": "NEW",
            "first_name": "New",
            "last_name": "Name",
        },
    )
    assert response.status_code == 200
    assert response.json()["email"] == "new@example.com" and response.json()["nickname"] == "new"
    assert response.json()["last_name"] == "Name"
    assert (await client.delete(f"/v1/users/{user['id']}")).status_code == 204
    assert (await client.get("/v1/users/me")).status_code == 401


@pytest.mark.parametrize("field,value", [("email", "ALICE@example.com"), ("nickname", "ALICE")])
async def test_registration_uniqueness_is_case_insensitive(client, user, field, value):
    """Case variants cannot create duplicate email addresses or nicknames."""
    payload = {
        "email": "another@example.com",
        "password": user["password"],
        "first_name": "A",
        "last_name": "B",
        "nickname": "another",
    }
    payload[field] = value
    response = await client.post("/v1/users", json=payload)
    assert response.status_code == 409
    assert (await client.get("/v1/users/me", headers=user["headers"])).status_code == 200


@pytest.mark.parametrize(
    "field,value",
    [
        ("password", "short"),
        ("email", "invalid"),
        ("nickname", "has space"),
        ("first_name", "a" * 101),
        ("unexpected", True),
    ],
)
async def test_registration_rejects_invalid_input(client, field, value):
    """Invalid registration fields and unknown properties produce validation errors."""
    payload = {
        "email": "valid@example.com",
        "password": "a sufficiently long password",
        "first_name": "A",
        "last_name": "B",
        "nickname": "valid",
    }
    payload[field] = value
    assert (await client.post("/v1/users", json=payload)).status_code == 422


@pytest.mark.parametrize("settings", [{"allow_registration": False}], indirect=True)
async def test_registration_can_be_disabled(client):
    """Deployment configuration prevents public account creation when disabled."""
    response = await client.post(
        "/v1/users",
        json={
            "email": "new@example.com",
            "password": "a sufficiently long password",
            "first_name": "A",
            "last_name": "B",
            "nickname": "new",
        },
    )
    assert response.status_code == 403


@pytest.mark.parametrize(
    "email,password",
    [
        ("alice@example.com", "correct horse battery staple"),
        ("absent@example.com", "wrong password"),
    ],
)
async def test_login_does_not_trim_passwords_or_disclose_missing_users(
    client, user, email, password
):
    """Wrong passwords, including removed whitespace, and unknown users return the same error."""
    response = await client.post("/v1/auth/login", json={"email": email, "password": password})
    assert response.status_code == 401 and response.json()["detail"] == "Invalid email or password"


@pytest.mark.parametrize(
    "authorization", [None, "Basic abc", "Bearer", "Bearer unknown", "bearer invalid"]
)
async def test_invalid_authorization_is_rejected(client, authorization):
    """Protected endpoints reject missing, malformed and unknown bearer credentials."""
    headers = {"Authorization": authorization} if authorization is not None else {}
    response = await client.get("/v1/users/me", headers=headers)
    assert response.status_code == 401


async def test_users_cannot_read_modify_or_delete_each_other(api, other_user):
    """Personal CRUD hides other users while lists contain only the caller's profile."""
    path = f"/v1/users/{other_user['id']}"
    assert (await api.get(path)).status_code == 404
    assert (await api.patch(path, json={"first_name": "changed"})).status_code == 404
    assert (await api.delete(path)).status_code == 404
    assert all(row["id"] != other_user["id"] for row in (await api.get("/v1/users")).json())


async def test_password_change_revokes_all_previously_issued_tokens(
    api, client, user, access_token
):
    """Changing the password revokes login and delegated tokens and enables the new password."""
    response = await api.patch(
        f"/v1/users/{user['id']}", json={"password": "a completely different password"}
    )
    assert response.status_code == 200
    assert (await api.get("/v1/users/me")).status_code == 401
    assert (
        await client.get(
            "/v1/users/me", headers={"Authorization": "Bearer " + access_token["token"]}
        )
    ).status_code == 401
    assert (
        await client.post(
            "/v1/auth/login", json={"email": user["email"], "password": user["password"]}
        )
    ).status_code == 401
    response = await client.post(
        "/v1/auth/login",
        json={"email": user["email"], "password": "a completely different password"},
    )
    assert response.status_code == 200
    assert (
        await client.get(
            "/v1/users/me",
            headers={"Authorization": "Bearer " + response.json()["access_token"]},
        )
    ).status_code == 200


async def test_company_list_tolerates_concurrent_company_deletion(api, company, app, monkeypatch):
    """A company removed between the list and count queries never yields 500.

    Why: both reads must share one snapshot instead of observing a vanished row.
    """
    from throng_api import accounts

    original = accounts.organization_counts

    async def delete_then_count(session, company_ids):
        async with app.state.db.write() as other:
            await other.execute(delete(Membership).where(Membership.company_id == company["id"]))
            await other.execute(delete(Company).where(Company.id == company["id"]))
        return await original(session, company_ids)

    monkeypatch.setattr(accounts, "organization_counts", delete_then_count)
    response = await api.get("/v1/companies")
    assert response.status_code == 200, response.text
    assert [row["id"] for row in response.json()] == [company["id"]]


async def test_company_crud_and_creator_membership(api, company):
    """Company CRUD creates a creator membership and removes that membership on deletion."""
    path = f"/v1/companies/{company['id']}"
    assert (await api.get(path)).json() == company
    assert (await api.get("/v1/companies", params={"limit": 1})).json() == [company]
    assert (await api.get("/v1/companies", params={"offset": 1})).json() == []
    members = (await api.get("/v1/memberships", params={"company_id": company["id"]})).json()
    assert len(members) == 1 and members[0]["role"] == "creator"
    response = await api.patch(path, json={"name": "Renamed"})
    assert response.status_code == 200 and response.json()["name"] == "Renamed"
    assert response.json()["my_role"] == "creator"
    assert response.json()["my_permissions"] == company["my_permissions"]
    assert response.json()["my_membership_id"] == members[0]["id"]
    assert (await api.delete(path)).status_code == 204
    assert (await api.get(path)).status_code == 404
    assert (await api.get(f"/v1/memberships/{members[0]['id']}")).status_code == 404


async def test_membership_crud_and_last_creator_protection(api, other_api, company, membership):
    """Manage memberships while preventing removal of the company's final creator."""
    path = f"/v1/memberships/{membership['id']}"
    assert (await other_api.get(path)).json() == membership
    duplicate = await api.post(
        "/v1/memberships",
        json={key: membership[key] for key in ["company_id", "user_id", "role"]},
    )
    assert duplicate.status_code == 409
    members = (await api.get("/v1/memberships", params={"company_id": company["id"]})).json()
    creator = next(row for row in members if row["role"] == "creator")
    creator_path = f"/v1/memberships/{creator['id']}"
    assert (await api.delete(creator_path)).status_code == 409
    assert (await api.patch(creator_path, json={"role": "user"})).status_code == 409
    assert (await other_api.patch(path, json={"role": "admin"})).status_code == 403
    assert (await api.patch(path, json={"role": "creator"})).status_code == 200
    assert (await api.delete(creator_path)).status_code == 204
    assert (await api.get(f"/v1/companies/{company['id']}")).status_code == 404
    assert (await other_api.get(path)).json()["role"] == "creator"


@pytest.mark.parametrize("membership", ["user", "admin"], indirect=True)
async def test_member_permissions_and_voluntary_departure(
    api, other_api, company, membership, user
):
    """Members may leave, ordinary members cannot administer, and admins cannot change creators."""
    members = (await api.get("/v1/memberships", params={"company_id": company["id"]})).json()
    creator = next(row for row in members if row["user_id"] == user["id"])
    assert (
        await other_api.patch(f"/v1/memberships/{creator['id']}", json={"role": "user"})
    ).status_code == 403
    response = await other_api.patch(f"/v1/companies/{company['id']}", json={"name": "Updated"})
    assert response.status_code == (200 if membership["role"] == "admin" else 403)
    assert (await other_api.delete(f"/v1/companies/{company['id']}")).status_code == 403
    assert (await other_api.delete(f"/v1/memberships/{membership['id']}")).status_code == 204
    assert (await other_api.get(f"/v1/companies/{company['id']}")).status_code == 404


async def test_membership_requires_an_existing_user(api, company):
    """Membership creation refuses unknown user UUIDs without leaving phantom members."""
    response = await api.post(
        "/v1/memberships", json={"company_id": company["id"], "user_id": str(uuid4())}
    )
    assert response.status_code == 404
    assert len((await api.get("/v1/memberships", params={"company_id": company["id"]})).json()) == 1


async def test_user_deletion_with_membership_is_atomic(api, company, user):
    """A failed deletion of a company member preserves the user and valid login token."""
    assert (await api.delete(f"/v1/users/{user['id']}")).status_code == 409
    assert (await api.get("/v1/users/me")).status_code == 200
    assert (await api.get(f"/v1/companies/{company['id']}")).status_code == 200


async def test_token_crud_and_one_time_secret(api, client, access_token):
    """Tokens expose their secret once, support renaming, and become unusable after deletion."""
    path = f"/v1/access-tokens/{access_token['id']}"
    response = await api.get(path)
    assert response.status_code == 200
    assert "token" not in response.json() and "token_hash" not in response.json()
    rows = (await api.get("/v1/access-tokens")).json()
    assert any(row["id"] == access_token["id"] for row in rows)
    assert all("token_hash" not in row and "token" not in row for row in rows)
    response = await api.patch(path, json={"name": "Renamed token"})
    assert response.status_code == 200 and response.json()["name"] == "Renamed token"
    headers = {"Authorization": "Bearer " + access_token["token"]}
    assert (await client.get("/v1/users/me", headers=headers)).status_code == 200
    assert (await api.delete(path)).status_code == 204
    assert (await api.get(path)).status_code == 404
    assert (await client.get("/v1/users/me", headers=headers)).status_code == 401


@pytest.mark.parametrize("mode", ["revoke", "expire", "delete_owner"])
async def test_token_revocation_expiration_and_owner_deletion(
    api, client, clock, access_token, token_ownership, mode
):
    """Revocation, expiry and deleting token ownership each immediately invalidate the secret."""
    path = f"/v1/access-tokens/{access_token['id']}"
    if mode == "expire":
        clock.now += timedelta(days=1, seconds=1)
    elif mode == "revoke":
        assert (await api.patch(path, json={"revoke": True})).status_code == 200
        assert (await api.patch(path, json={"revoke": False})).json()["revoked_at"] is not None
    else:
        assert (
            await api.delete(f"/v1/token-ownerships/{token_ownership['id']}")
        ).status_code == 204
        assert (await api.get(path)).status_code == 404
    response = await client.get(
        "/v1/users/me", headers={"Authorization": "Bearer " + access_token["token"]}
    )
    assert response.status_code == 401


async def test_token_ownership_crud_preserves_owner_xor(
    api, user, company, token_ownership, access_token
):
    """An ownership can move only after attached tokens are deleted, preserving exactly one owner."""
    path = f"/v1/token-ownerships/{token_ownership['id']}"
    assert (await api.get(path)).json() == token_ownership
    assert any(
        row["id"] == token_ownership["id"] for row in (await api.get("/v1/token-ownerships")).json()
    )
    assert (await api.patch(path, json={"company_id": company["id"]})).status_code == 409
    assert (await api.delete(f"/v1/access-tokens/{access_token['id']}")).status_code == 204
    response = await api.patch(path, json={"company_id": company["id"]})
    assert response.status_code == 200
    assert response.json()["user_id"] is None and response.json()["company_id"] == company["id"]
    response = await api.patch(path, json={"user_id": user["id"]})
    assert response.status_code == 200 and response.json()["company_id"] is None
    assert (await api.delete(path)).status_code == 204
    assert (await api.get(path)).status_code == 404


@pytest.mark.parametrize("both", [False, True])
async def test_token_ownership_rejects_zero_or_two_owners(api, user, company, both):
    """The ownership HTTP schema rejects both missing and simultaneously supplied owners."""
    payload = {"user_id": user["id"], "company_id": company["id"]} if both else {}
    assert (await api.post("/v1/token-ownerships", json=payload)).status_code == 422


@pytest.mark.parametrize("access_token", [{"scopes": ["manage"]}], indirect=True)
async def test_limited_token_cannot_escalate_by_reissue_or_password_change(
    client, user, token_ownership, access_token
):
    """A manage-only token cannot acquire execute/read scopes through reissue or a password reset."""
    headers = {"Authorization": "Bearer " + access_token["token"]}
    response = await client.post(
        "/v1/access-tokens",
        headers=headers,
        json={
            "ownership_id": token_ownership["id"],
            "name": "escalation",
            "scopes": ["manage", "execute"],
        },
    )
    assert response.status_code == 403
    assert (
        await client.patch(
            f"/v1/users/{user['id']}",
            headers=headers,
            json={"password": "attacker chosen password"},
        )
    ).status_code == 403
    assert (await client.get("/v1/users/me", headers=headers)).status_code == 403
    assert (
        await client.post(
            "/v1/auth/login",
            json={"email": user["email"], "password": "attacker chosen password"},
        )
    ).status_code == 401


async def test_company_token_cannot_use_personal_or_other_company_resources(
    client, api, company, company_token, user
):
    """A corporate token stays inside its company even when its issuer owns other resources."""
    second = await api.post("/v1/companies", json={"name": "Other company"})
    assert second.status_code == 201
    headers = {"Authorization": "Bearer " + company_token["token"]}
    assert (await client.get(f"/v1/companies/{company['id']}", headers=headers)).status_code == 200
    assert (
        await client.get(f"/v1/companies/{second.json()['id']}", headers=headers)
    ).status_code == 404
    assert (await client.get("/v1/users/me", headers=headers)).status_code == 403
    assert (
        await client.post("/v1/token-ownerships", headers=headers, json={"user_id": user["id"]})
    ).status_code == 403
    assert (await client.get("/v1/companies", headers=headers)).json() == [company]
    assert (
        await client.post("/v1/companies", headers=headers, json={"name": "Forbidden"})
    ).status_code == 403


@pytest.mark.parametrize("membership", ["admin"], indirect=True)
@pytest.mark.parametrize("remove", [False, True])
@pytest.mark.parametrize("historical", [False, True])
async def test_company_tokens_stay_revoked_after_membership_restore(
    api, other_api, client, company, company_token, membership, other_user, remove, historical, app
):
    """Membership changes must permanently revoke only that issuer's API/legacy secrets, preserving another issuer's CI; restoring rights must never revive the old token."""
    response = await other_api.post("/v1/token-ownerships", json={"company_id": company["id"]})
    assert response.status_code == 201
    response = await other_api.post(
        "/v1/access-tokens",
        json={
            "ownership_id": response.json()["id"],
            "name": "Bob CI",
            "scopes": ["read", "execute"],
        },
    )
    assert response.status_code == 201
    token = response.json()
    if historical:
        async with app.state.db.write() as session:
            for credential in (token, company_token):
                await move_to_legacy(session, credential["id"])
    headers = {"Authorization": "Bearer " + response.json()["token"]}
    peer_headers = {"Authorization": "Bearer " + company_token["token"]}
    company_path = f"/v1/companies/{company['id']}"
    assert (await client.get(company_path, headers=headers)).status_code == 200
    assert (await client.get(company_path, headers=peer_headers)).status_code == 200
    path = f"/v1/memberships/{membership['id']}"
    if remove:
        assert (await api.delete(path)).status_code == 204
    else:
        assert (await api.patch(path, json={"role": "user"})).status_code == 200
    assert (await client.get(company_path, headers=headers)).status_code == 401
    assert (await client.get(company_path, headers=peer_headers)).status_code == 200
    if remove:
        assert (
            await api.post(
                "/v1/memberships",
                json={"company_id": company["id"], "user_id": other_user["id"], "role": "admin"},
            )
        ).status_code == 201
    else:
        assert (await api.patch(path, json={"role": "admin"})).status_code == 200
    response = await client.get(company_path, headers=headers)
    assert response.status_code == 401
    assert response.json()["code"] == "token_invalid"
    assert (await client.get(company_path, headers=peer_headers)).status_code == 200
    # A fresh credential works again: the refusal above must be the old
    # credential's permanent revocation, rather than an unrestored membership.
    fresh = await other_api.post(
        "/v1/access-tokens",
        json={
            "ownership_id": token["ownership_id"],
            "name": "New CI",
            "scopes": ["read", "execute"],
        },
    )
    assert fresh.status_code == 201
    assert (
        await client.get(company_path, headers={"Authorization": "Bearer " + fresh.json()["token"]})
    ).status_code == 200


async def test_company_token_company_delete_does_not_reveal_existence(
    client, company, company_token
):
    """An organization token fails before company lookup for any UUID.

    Why: company-token callers must not distinguish existing and missing
    companies through 403 versus 404.
    """
    headers = {"Authorization": "Bearer " + company_token["token"]}
    existing = await client.delete(f"/v1/companies/{company['id']}", headers=headers)
    missing = await client.delete(f"/v1/companies/{uuid4()}", headers=headers)
    assert existing.status_code == missing.status_code == 403


async def test_uuid_like_user_text_is_not_normalized(api):
    """User-provided strings that look like UUIDs remain unchanged.

    Why: only owner fields may expose legacy UUID spellings; names and nicknames
    are opaque text.
    """
    value = "0123456789abcdef0123456789abcdef"
    me = (await api.get("/v1/users/me")).json()
    profile = await api.patch(f"/v1/users/{me['id']}", json={"nickname": value})
    assert profile.status_code == 200, profile.text
    assert profile.json()["nickname"] == value
    company = await api.post("/v1/companies", json={"name": value})
    assert company.status_code == 201, company.text
    assert company.json()["name"] == value


@pytest.mark.parametrize(("role", "status"), [("creator", 409), ("admin", 404)])
async def test_ambiguous_legacy_company_spellings_do_not_delete_arbitrarily(api, app, role, status):
    """Ambiguous physical companies are never resolved by insertion order.

    Why: the same UUID may exist in multiple SQLite spellings; choosing one
    blindly could delete a company the caller does not administer.
    """
    if app.state.db.engine.dialect.name != "sqlite":
        pytest.skip("distinct physical UUID spellings are a SQLite legacy case")
    me = (await api.get("/v1/users/me")).json()
    async with app.state.db.read() as session:
        stored_user = await session.scalar(
            text("SELECT id FROM users WHERE email = :email"), {"email": me["email"]}
        )
    key = uuid4()
    async with app.state.db.write() as session:
        for index, spelling in enumerate((str(key), "{" + str(key).upper() + "}")):
            await session.execute(
                text(
                    "INSERT INTO companies "
                    "(id, created_at, name, name_search, name_key, created_by_user_id) "
                    "VALUES (:id, CURRENT_TIMESTAMP, :name, '', '', :user)"
                ),
                {"id": spelling, "name": f"Ambiguous {index}", "user": stored_user},
            )
            await session.execute(
                text(
                    "INSERT INTO memberships "
                    "(id, created_at, user_id, company_id, role, permissions) "
                    "VALUES (:id, CURRENT_TIMESTAMP, :user, :company, :role, NULL)"
                ),
                {
                    "id": str(uuid4()),
                    "user": stored_user,
                    "company": spelling,
                    "role": role,
                },
            )
    response = await api.delete(f"/v1/companies/{key}")
    assert response.status_code == status
    assert (await api.get(f"/v1/companies/{key}")).status_code == 409
    assert (await api.patch(f"/v1/companies/{key}", json={"name": "Patched"})).status_code == 409


async def test_legacy_company_read_update_and_delete_use_canonical_uuid(
    api, other_api, other_user, client, app
):
    """A dashed company UUID can be opened, renamed and deleted by its creator.

    Why: company-scoped endpoints must resolve the membership's physical spelling
    and return the canonical UUID without a 404/500.
    """
    if app.state.db.engine.dialect.name != "sqlite":
        pytest.skip("distinct physical UUID spellings are a SQLite legacy case")
    me = (await api.get("/v1/users/me")).json()
    async with app.state.db.read() as session:
        stored_user = await session.scalar(
            text("SELECT id FROM users WHERE email = :email"), {"email": me["email"]}
        )
        stored_other = await session.scalar(
            text("SELECT id FROM users WHERE email = :email"), {"email": other_user["email"]}
        )
    key = uuid4()
    membership_id = uuid4()
    other_membership_id = uuid4()
    filter_user_id = uuid4()
    filter_membership_id = uuid4()
    invitation_id = uuid4()
    async with app.state.db.write() as session:
        await session.execute(
            text(
                "INSERT INTO companies "
                "(id, created_at, name, name_search, name_key, created_by_user_id) "
                "VALUES (:id, CURRENT_TIMESTAMP, 'Legacy', '', '', :user)"
            ),
            {"id": str(key), "user": stored_user},
        )
        await session.execute(
            text(
                "INSERT INTO memberships "
                "(id, created_at, user_id, company_id, role, permissions) "
                "VALUES (:id, CURRENT_TIMESTAMP, :user, :company, 'creator', NULL)"
            ),
            {"id": str(membership_id), "user": stored_user, "company": str(key)},
        )
        await session.execute(
            text(
                "INSERT INTO memberships "
                "(id, created_at, user_id, company_id, role, permissions) "
                "VALUES (:id, CURRENT_TIMESTAMP, :user, :company, 'user', NULL)"
            ),
            {
                "id": str(other_membership_id),
                "user": stored_other,
                "company": str(key),
            },
        )
        await session.execute(
            text(
                "INSERT INTO users "
                "(id, created_at, email, password_hash, first_name, last_name, name_search) "
                "VALUES (:id, CURRENT_TIMESTAMP, 'filter-user@example.com', 'hash', '', '', '')"
            ),
            {"id": str(filter_user_id)},
        )
        await session.execute(
            text(
                "INSERT INTO memberships "
                "(id, created_at, user_id, company_id, role, permissions) "
                "VALUES (:id, CURRENT_TIMESTAMP, :user, :company, 'user', NULL)"
            ),
            {
                "id": str(filter_membership_id),
                "user": str(filter_user_id),
                "company": str(key),
            },
        )
        await session.execute(
            text(
                "INSERT INTO company_invitations "
                "(id, created_at, company_id, company_name, created_by_user_id, email, "
                " role, permissions, token_hash, expires_at, status) "
                "VALUES (:id, CURRENT_TIMESTAMP, :company, 'Legacy', :user, "
                " 'invitee@example.com', 'user', NULL, :token, :expires, 'pending')"
            ),
            {
                "id": str(invitation_id),
                "company": f"urn:uuid:{key}",
                "user": f"urn:uuid:{stored_user}",
                "token": uuid4().hex,
                "expires": datetime.now(UTC).isoformat(),
            },
        )
    path = f"/v1/companies/{key}"
    detail = await api.get(path)
    assert detail.status_code == 200
    assert detail.json()["my_membership_id"] == str(membership_id)
    avatar = await api.put(f"/v1/companies/{key}/images/avatar", content=png_bytes())
    assert avatar.status_code == 200, avatar.text
    assert (await api.get(f"/v1/companies/{key}/images/avatar")).status_code == 200
    assert (await api.delete(f"/v1/companies/{key}/images/avatar")).status_code == 200
    assert (await api.put("/v1/users/me/avatar", content=png_bytes())).status_code == 200
    assert (await api.get(f"/v1/memberships/{membership_id}/avatar")).status_code == 200
    members = await api.get("/v1/memberships", params={"company_id": str(key)})
    assert members.status_code == 200
    assert len(members.json()) == 3
    assert members.headers["x-organization-id"] == str(key)
    assert (await api.get(f"/v1/memberships/{membership_id}")).status_code == 200
    by_member = await api.get(
        "/v1/memberships",
        params={"company_id": str(key), "user_id": other_user["id"]},
    )
    assert by_member.status_code == 200
    assert len(by_member.json()) == 1
    assert by_member.json()[0]["user_id"] == other_user["id"]
    missing_member = await api.get(
        "/v1/memberships",
        params={"company_id": str(key), "user_id": str(uuid4())},
    )
    assert missing_member.status_code == 200
    assert missing_member.json() == []
    by_legacy = await api.get(
        "/v1/memberships",
        params={"company_id": str(key), "user_id": str(filter_user_id)},
    )
    assert by_legacy.status_code == 200
    assert len(by_legacy.json()) == 1
    assert by_legacy.json()[0]["user_id"] == str(filter_user_id)
    assert (await api.delete(f"/v1/memberships/{filter_membership_id}")).status_code == 204
    directory = await api.get("/v1/organization-directory")
    assert directory.status_code == 200
    directory_company = next(
        item["company"]
        for item in directory.json()["items"]
        if item["kind"] == "company" and item["company"]["id"] == str(key)
    )
    assert directory_company["my_membership_id"] == str(membership_id)
    response = await client.post(
        "/v1/users",
        json={
            "email": "legacy-member@example.com",
            "password": "legacy member password",
            "first_name": "Legacy",
            "last_name": "Member",
            "nickname": "legacy-member",
        },
    )
    assert response.status_code == 201, response.text
    new_member = await api.post(
        "/v1/memberships",
        json={
            "company_id": str(key),
            "user_id": response.json()["id"],
            "role": "user",
        },
    )
    assert new_member.status_code == 201, new_member.text
    assert (await api.delete(f"/v1/memberships/{new_member.json()['id']}")).status_code == 204
    invitation = await api.post(
        "/v1/invitations",
        json={
            "company_id": str(key),
            "identifier": "new-invitee@example.com",
            "role": "user",
        },
    )
    assert invitation.status_code == 201, invitation.text
    listed_invitations = await api.get("/v1/invitations", params={"company_id": str(key)})
    assert listed_invitations.status_code == 200
    listed_ids = {row["id"] for row in listed_invitations.json()}
    assert str(invitation_id) in listed_ids
    assert invitation.json()["id"] in listed_ids
    assert all(row["member_count"] >= 1 for row in listed_invitations.json())
    response = await client.post(
        "/v1/users",
        json={
            "email": "new-invitee@example.com",
            "password": "new invitee password",
            "first_name": "New",
            "last_name": "Invitee",
            "nickname": "new-invitee",
        },
    )
    assert response.status_code == 201, response.text
    invitee_login = await client.post(
        "/v1/auth/login",
        json={"email": "new-invitee@example.com", "password": "new invitee password"},
    )
    assert invitee_login.status_code == 200, invitee_login.text
    invitee_headers = {"Authorization": "Bearer " + invitee_login.json()["access_token"]}
    invitee_directory = await client.get("/v1/organization-directory", headers=invitee_headers)
    assert invitee_directory.status_code == 200
    preview = next(
        item["invitation"]
        for item in invitee_directory.json()["items"]
        if item["kind"] == "invitation" and item["invitation"]["company_id"] == str(key)
    )
    assert preview["member_count"] >= 1
    accepted = await client.post(
        f"/v1/invitations/link/{invitation.json()['token']}/accept",
        headers=invitee_headers,
    )
    assert accepted.status_code == 200, accepted.text
    assert (await api.delete(f"/v1/memberships/{accepted.json()['id']}")).status_code == 204
    artifact = await api.post(
        "/v1/artifacts",
        params={"company_id": str(key), "filename": "legacy.tar"},
        content=b"legacy company state",
    )
    assert artifact.status_code == 201, artifact.text
    other_membership_path = f"/v1/memberships/{other_membership_id}"
    promoted = await api.patch(other_membership_path, json={"role": "admin"})
    assert promoted.status_code == 200, promoted.text
    assert promoted.json()["role"] == "admin"
    assert (await api.delete(other_membership_path)).status_code == 204
    async with app.state.db.read() as session:
        assert (
            await session.scalar(
                text("SELECT COUNT(*) FROM memberships WHERE id = :id"),
                {"id": str(other_membership_id)},
            )
            == 0
        )
    renamed = await api.patch(path, json={"name": "Renamed legacy"})
    assert renamed.status_code == 200
    assert renamed.json()["name"] == "Renamed legacy"
    async with app.state.db.read() as session:
        assert (
            await session.scalar(
                text("SELECT company_name FROM company_invitations WHERE id = :id"),
                {"id": str(invitation_id)},
            )
            == "Renamed legacy"
        )
    ownership = await api.post("/v1/token-ownerships", json={"company_id": str(key)})
    assert ownership.status_code == 201, ownership.text
    ownership_path = f"/v1/token-ownerships/{ownership.json()['id']}"
    assert (await api.get(ownership_path)).status_code == 200
    issued = await api.post(
        "/v1/access-tokens",
        json={
            "ownership_id": ownership.json()["id"],
            "name": "Legacy company",
            "scopes": ["read"],
        },
    )
    assert issued.status_code == 201, issued.text
    company_registry = await api.get("/v1/api-tokens", params={"company_id": str(key)})
    assert company_registry.status_code == 200, company_registry.text
    assert any(row["id"] == issued.json()["id"] for row in company_registry.json())
    assert (await api.delete(ownership_path)).status_code == 204
    assert (await api.delete(path)).status_code == 204
    assert (await api.get(f"/v1/artifacts/{artifact.json()['id']}")).status_code == 404
    async with app.state.db.read() as session:
        assert (
            await session.scalar(
                text("SELECT status FROM company_invitations WHERE id = :id"),
                {"id": str(invitation_id)},
            )
            == "revoked"
        )


async def test_non_member_company_delete_returns_not_found(api, other_api, company):
    """A non-member cannot distinguish an existing company from a missing one.

    Why: DELETE must not expose company existence through 403 versus 404.
    """
    assert (await other_api.delete(f"/v1/companies/{company['id']}")).status_code == 404
    assert (await other_api.delete(f"/v1/companies/{uuid4()}")).status_code == 404


async def test_invitation_with_missing_company_still_lists(other_api, other_user, app):
    """A stale invitation to a removed company remains visible without counts.

    Why: an orphaned history row must not make the recipient's inbox fail.
    """
    async with app.state.db.write() as session:
        token = uuid4().hex
        await session.execute(
            text(
                "INSERT INTO company_invitations "
                "(id, created_at, company_id, company_name, created_by_user_id, "
                " invitee_user_id, email, role, permissions, token_hash, expires_at, status) "
                "VALUES (:id, CURRENT_TIMESTAMP, :company, 'Missing', :user, :invitee, "
                " :email, 'user', NULL, :token, :expires, 'pending')"
            ),
            {
                "id": str(uuid4()),
                "company": str(uuid4()),
                "user": other_user["id"],
                "invitee": other_user["id"],
                "email": other_user["email"],
                "token": digest(token),
                "expires": datetime.now(UTC),
            },
        )
    response = await other_api.get("/v1/invitations")
    assert response.status_code == 200, response.text
    assert any(row["company_name"] == "Missing" for row in response.json())
    assert (await other_api.get(f"/v1/invitations/link/{token}")).status_code == 410


async def test_membership_removal_revokes_email_only_invitation(api, client, company, app):
    """An email-only invitation is revoked when its recipient leaves the company.

    Why: the invitation predates registration and has no invitee_user_id.
    """
    email = "late-member@example.com"
    invitation = await api.post(
        "/v1/invitations",
        json={"company_id": company["id"], "identifier": email, "role": "admin"},
    )
    assert invitation.status_code == 201, invitation.text
    registered = await client.post(
        "/v1/users",
        json={
            "email": email,
            "password": "late member password",
            "first_name": "Late",
            "last_name": "Member",
            "nickname": "late-member",
        },
    )
    assert registered.status_code == 201, registered.text
    membership = await api.post(
        "/v1/memberships",
        json={
            "company_id": company["id"],
            "user_id": registered.json()["id"],
            "role": "user",
        },
    )
    assert membership.status_code == 201, membership.text
    assert (await api.delete(f"/v1/memberships/{membership.json()['id']}")).status_code == 204
    async with app.state.db.read() as session:
        assert (
            await session.scalar(
                text("SELECT status FROM company_invitations WHERE email = :email"),
                {"email": email},
            )
            == "revoked"
        )


async def test_email_change_revokes_old_email_invitation(api, client, company, app):
    """Changing the account email revokes invitations sent to the old address.

    Why: the old mailbox may be reassigned and must not retain an admin link.
    """
    old_email, new_email = "old-invite@example.com", "new-invite@example.com"
    invitation = await api.post(
        "/v1/invitations",
        json={
            "company_id": company["id"],
            "identifier": old_email,
            "role": "admin",
        },
    )
    assert invitation.status_code == 201, invitation.text
    registered = await client.post(
        "/v1/users",
        json={
            "email": old_email,
            "password": "email change password",
            "first_name": "Email",
            "last_name": "Change",
            "nickname": "email-change",
        },
    )
    assert registered.status_code == 201, registered.text
    login = await client.post(
        "/v1/auth/login",
        json={"email": old_email, "password": "email change password"},
    )
    assert login.status_code == 200, login.text
    headers = {"Authorization": "Bearer " + login.json()["access_token"]}
    response = await client.patch(
        f"/v1/users/{registered.json()['id']}",
        json={"email": new_email},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    async with app.state.db.read() as session:
        assert (
            await session.scalar(
                text("SELECT status FROM company_invitations WHERE email = :email"),
                {"email": old_email},
            )
            == "revoked"
        )


async def test_email_change_keeps_addressed_invitation(api, other_api, other_user, company, app):
    """Changing email keeps an invitation bound to the account id.

    Why: only email-only invitations belong to the old mailbox; an addressed one
    belongs to the same account and must stay usable.
    """
    invitation = await api.post(
        "/v1/invitations",
        json={
            "company_id": company["id"],
            "identifier": other_user["email"],
            "role": "admin",
        },
    )
    assert invitation.status_code == 201, invitation.text
    changed = await other_api.patch(
        f"/v1/users/{other_user['id']}", json={"email": "bob-new@example.com"}
    )
    assert changed.status_code == 200, changed.text
    async with app.state.db.read() as session:
        assert (
            await session.scalar(
                text("SELECT status FROM company_invitations WHERE email = :email"),
                {"email": other_user["email"]},
            )
            == "pending"
        )
    assert (
        await other_api.get(f"/v1/invitations/link/{invitation.json()['token']}")
    ).status_code == 200
    inbox = await other_api.get("/v1/invitations")
    assert any(row["id"] == invitation.json()["id"] for row in inbox.json())
    duplicate = await api.post(
        "/v1/invitations",
        json={
            "company_id": company["id"],
            "identifier": "bob-new@example.com",
            "role": "user",
        },
    )
    assert duplicate.status_code == 409, duplicate.text
    joined = await other_api.post(f"/v1/invitations/{invitation.json()['id']}/accept")
    assert joined.status_code == 200, joined.text
    assert joined.json()["role"] == "admin"


async def test_email_change_frees_old_address_for_another_account(
    api, client, other_api, other_user, company
):
    """An addressed invitation does not reserve the recipient's old mailbox string.

    Why: the invitation belongs to invitee_user_id, so a new account may use the
    freed address without inheriting the old account's invitation.
    """
    invitation = await api.post(
        "/v1/invitations",
        json={
            "company_id": company["id"],
            "identifier": other_user["email"],
            "role": "admin",
        },
    )
    assert invitation.status_code == 201, invitation.text
    assert (
        await other_api.patch(
            f"/v1/users/{other_user['id']}", json={"email": "bob-new@example.com"}
        )
    ).status_code == 200
    registered = await client.post(
        "/v1/users",
        json={
            "email": other_user["email"],
            "password": "old address password",
            "first_name": "Old",
            "last_name": "Address",
            "nickname": "old-address",
        },
    )
    assert registered.status_code == 201, registered.text
    renewed = await api.post(
        "/v1/invitations",
        json={
            "company_id": company["id"],
            "identifier": other_user["email"],
            "role": "user",
        },
    )
    assert renewed.status_code == 201, renewed.text
    login = await client.post(
        "/v1/auth/login",
        json={"email": other_user["email"], "password": "old address password"},
    )
    assert login.status_code == 200, login.text
    headers = {"Authorization": "Bearer " + login.json()["access_token"]}
    inbox = (await client.get("/v1/invitations", headers=headers)).json()
    assert all(row["id"] != invitation.json()["id"] for row in inbox)
    assert any(row["id"] == renewed.json()["id"] for row in inbox)
    assert (
        await client.post(f"/v1/invitations/{invitation.json()['id']}/accept", headers=headers)
    ).status_code == 404
    assert (
        await client.get(f"/v1/invitations/link/{invitation.json()['token']}", headers=headers)
    ).status_code == 403
    assert (
        await client.post(
            f"/v1/invitations/link/{invitation.json()['token']}/accept",
            headers=headers,
        )
    ).status_code == 403
    joined = await client.post(f"/v1/invitations/{renewed.json()['id']}/accept", headers=headers)
    assert joined.status_code == 200, joined.text
    assert joined.json()["role"] == "user"


async def test_membership_removal_revokes_addressed_invitation(api, other_user, company, app):
    """Removing a member revokes a pending invitation addressed to them.

    Why: an old link must not restore the member with privileges after removal.
    """
    invitation = await api.post(
        "/v1/invitations",
        json={
            "company_id": company["id"],
            "identifier": other_user["email"],
            "role": "admin",
        },
    )
    assert invitation.status_code == 201, invitation.text
    membership = await api.post(
        "/v1/memberships",
        json={
            "company_id": company["id"],
            "user_id": other_user["id"],
            "role": "user",
        },
    )
    assert membership.status_code == 201, membership.text
    assert (await api.delete(f"/v1/memberships/{membership.json()['id']}")).status_code == 204
    async with app.state.db.read() as session:
        assert (
            await session.scalar(
                text("SELECT status FROM company_invitations WHERE email = :email"),
                {"email": other_user["email"]},
            )
            == "revoked"
        )


async def test_user_deletion_revokes_preexisting_email_invitation(api, client, company, app):
    """An invitation created before registration is revoked with that account.

    Why: it has no invitee_user_id, but it must not survive the account's deletion.
    """
    email = "reuse@example.com"
    invitation = await api.post(
        "/v1/invitations",
        json={"company_id": company["id"], "identifier": email, "role": "admin"},
    )
    assert invitation.status_code == 201, invitation.text
    assert (
        await client.post(
            "/v1/users",
            json={
                "email": email,
                "password": "reused email password",
                "first_name": "Reuse",
                "last_name": "Email",
                "nickname": "reuse-email",
            },
        )
    ).status_code == 201
    login = await client.post(
        "/v1/auth/login", json={"email": email, "password": "reused email password"}
    )
    assert login.status_code == 200, login.text
    headers = {"Authorization": "Bearer " + login.json()["access_token"]}
    me_id = (await client.get("/v1/users/me", headers=headers)).json()["id"]
    assert (await client.delete(f"/v1/users/{me_id}", headers=headers)).status_code == 204
    async with app.state.db.read() as session:
        assert (
            await session.scalar(
                text("SELECT status FROM company_invitations WHERE email = :email"),
                {"email": email},
            )
            == "revoked"
        )


async def test_nul_query_parameters_are_rejected(api, company):
    """NUL bytes in search filters are rejected before reaching SQL.

    Why: PostgreSQL rejects them as a 500 and SQLite truncates the pattern.
    """
    assert (await api.get("/v1/organization-directory", params={"q": "\x00"})).status_code == 422
    assert (
        await api.get(
            f"/v1/companies/{company['id']}/users/lookup",
            params={"identifier": "\x00"},
        )
    ).status_code == 422


async def test_user_deletion_revokes_pending_invitations(api, other_api, other_user, company, app):
    """A departing invitee's addressed invitations are revoked.

    Why: a pending row would block a future invitation for the same email and
    point at a deleted account.
    """
    invitation = await api.post(
        "/v1/invitations",
        json={
            "company_id": company["id"],
            "identifier": other_user["email"],
            "role": "user",
        },
    )
    assert invitation.status_code == 201, invitation.text
    assert (await other_api.delete(f"/v1/users/{other_user['id']}")).status_code == 204
    async with app.state.db.read() as session:
        assert (
            await session.scalar(
                text("SELECT status FROM company_invitations WHERE email = :email"),
                {"email": other_user["email"]},
            )
            == "revoked"
        )


async def test_former_creator_can_delete_account_after_creator_transfer(
    api, other_api, other_user, company, membership
):
    """A living company no longer blocks its former founder's account deletion.

    Why: created_by_user_id is a required FK; after creator transfer it must
    point at a current creator rather than the departing former founder.
    """
    response = await api.patch(f"/v1/memberships/{membership['id']}", json={"role": "creator"})
    assert response.status_code == 200, response.text
    me = (await api.get("/v1/users/me")).json()
    members = (await api.get("/v1/memberships", params={"company_id": company["id"]})).json()
    former = next(row for row in members if row["user_id"] == me["id"])
    assert (await api.delete(f"/v1/memberships/{former['id']}")).status_code == 204
    assert (await api.delete(f"/v1/users/{me['id']}")).status_code == 204
    saved = (await other_api.get(f"/v1/companies/{company['id']}")).json()
    assert saved["created_by_user_id"] == other_user["id"]


@pytest.mark.parametrize("historical", [False, True])
@pytest.mark.parametrize("membership", ["admin"], indirect=True)
async def test_revoked_company_token_does_not_block_former_member_deletion(
    api, other_api, other_user, company, membership, app, historical
):
    """A revoked company token created by a former member cannot block deletion.

    Why: leaving a company revokes its tokens; keeping their created_by_user_id
    would otherwise make the account permanently undeletable. Only the departing
    member's revoked rows may be removed, including the legacy credential table.
    """
    owner = await other_api.post("/v1/token-ownerships", json={"company_id": company["id"]})
    assert owner.status_code == 201, owner.text
    token = await other_api.post(
        "/v1/access-tokens",
        json={
            "ownership_id": owner.json()["id"],
            "name": "Company CI",
            "scopes": ["read", "execute"],
        },
    )
    assert token.status_code == 201, token.text
    bob_token_id = token.json()["id"]
    if historical:
        async with app.state.db.write() as session:
            await move_to_legacy(session, bob_token_id)

    alice_owner = await api.post("/v1/token-ownerships", json={"company_id": company["id"]})
    assert alice_owner.status_code == 201, alice_owner.text
    revoked = await api.post(
        "/v1/access-tokens",
        json={"ownership_id": alice_owner.json()["id"], "name": "Revoked", "scopes": ["read"]},
    )
    assert revoked.status_code == 201, revoked.text
    active = await api.post(
        "/v1/access-tokens",
        json={"ownership_id": alice_owner.json()["id"], "name": "Active", "scopes": ["read"]},
    )
    assert active.status_code == 201, active.text
    assert (
        await api.patch(f"/v1/access-tokens/{revoked.json()['id']}", json={"revoke": True})
    ).status_code == 200

    assert (await other_api.delete(f"/v1/memberships/{membership['id']}")).status_code == 204
    assert (await other_api.delete(f"/v1/users/{other_user['id']}")).status_code == 204
    async with app.state.db.read() as session:
        assert await session.get(AccessToken, bob_token_id) is None
        if historical:
            assert await session.get(LegacyCredential, bob_token_id) is None
        assert await session.get(AccessToken, revoked.json()["id"]) is not None
        assert await session.get(AccessToken, active.json()["id"]) is not None
    assert (await api.get(f"/v1/companies/{company['id']}")).status_code == 200


@pytest.mark.parametrize("membership", ["admin"], indirect=True)
async def test_active_company_token_created_by_departing_member_still_blocks_deletion(
    api, other_api, other_user, company, membership, app
):
    """An active company token is not silently deleted with its former issuer.

    Why: only revoked rows may be removed during account cleanup; an active
    company credential still belongs to the organization and must block.
    """
    owner = await other_api.post("/v1/token-ownerships", json={"company_id": company["id"]})
    assert owner.status_code == 201, owner.text
    token = await other_api.post(
        "/v1/access-tokens",
        json={
            "ownership_id": owner.json()["id"],
            "name": "Active company token",
            "scopes": ["read"],
        },
    )
    assert token.status_code == 201, token.text
    async with app.state.db.write() as session:
        await session.execute(delete(Membership).where(Membership.id == membership["id"]))
    response = await other_api.delete(f"/v1/users/{other_user['id']}")
    assert response.status_code == 409
    async with app.state.db.read() as session:
        stored = await session.get(AccessToken, token.json()["id"])
        assert stored is not None and stored.revoked_at is None
    assert (await other_api.get("/v1/users/me")).status_code == 200


async def test_password_change_revokes_pending_invitation(api, other_api, company):
    """Changing a password burns open invitations created by that account.

    Why: an attacker who issued an admin link must not retain access afterwards.
    """
    invitation = await api.post(
        "/v1/invitations",
        json={"company_id": company["id"], "role": "admin"},
    )
    assert invitation.status_code == 201, invitation.text
    me = (await api.get("/v1/users/me")).json()
    changed = await api.patch(f"/v1/users/{me['id']}", json={"password": "a replacement password"})
    assert changed.status_code == 200, changed.text
    assert (
        await other_api.post(f"/v1/invitations/link/{invitation.json()['token']}/accept")
    ).status_code == 410


async def test_company_ci_route_does_not_block_former_creator_deletion(
    api, other_api, other_user, company, membership, app
):
    """A company CI route transfers authorship instead of blocking the account.

    Why: created_by is a required FK, and routes cannot be deleted through the API.
    """
    response = await api.patch(f"/v1/memberships/{membership['id']}", json={"role": "creator"})
    assert response.status_code == 200, response.text
    artifact = await api.post(
        "/v1/artifacts",
        params={"company_id": company["id"], "filename": "state.tar"},
        content=b"route state",
    )
    assert artifact.status_code == 201, artifact.text
    me = (await api.get("/v1/users/me")).json()
    async with app.state.db.write() as session:
        route = CIRoute(
            company_id=company["id"],
            created_by=me["id"],
            authorized_by=me["id"],
            installation_id=1,
            repository_id=2,
            repository_owner_id=3,
            repository="owner/repository",
            workflow_path=".github/workflows/ci.yml",
            ref="refs/heads/main",
            job_key="test",
            computer_ids=[],
            cpu_millis=1000,
            memory_bytes=1024,
            disk_bytes=4096,
            preparation_seconds=60,
            timeout_seconds=600,
            max_parallel=1,
            state_artifact_id=artifact.json()["id"],
        )
        session.add(route)
        await session.flush()
        session.add(
            CIRouteRevision(
                route_id=route.id,
                revision=1,
                actor_id=me["id"],
                action="created",
                configuration={},
            )
        )
        route_id = route.id
    members = (await api.get("/v1/memberships", params={"company_id": company["id"]})).json()
    former = next(row for row in members if row["user_id"] == me["id"])
    assert (await api.delete(f"/v1/memberships/{former['id']}")).status_code == 204
    assert (await api.delete(f"/v1/users/{me['id']}")).status_code == 204
    async with app.state.db.read() as session:
        route = await session.get(CIRoute, route_id)
        revision = await session.scalar(
            select(CIRouteRevision).where(CIRouteRevision.route_id == route_id)
        )
        assert route is not None
        assert route.created_by == other_user["id"]
        assert route.authorized_by is None
        assert revision is not None and revision.actor_id is None


async def test_personal_ci_route_owned_by_other_does_not_block_creator_deletion(
    api, other_api, other_user, app
):
    """A personal route transferred to another owner follows that owner.

    Why: a delegated admin must not be able to make the original author's account
    permanently undeletable by moving the route into a personal pool.
    """
    artifact = await other_api.post(
        "/v1/artifacts", params={"filename": "state.tar"}, content=b"route state"
    )
    assert artifact.status_code == 201, artifact.text
    me = (await api.get("/v1/users/me")).json()
    async with app.state.db.write() as session:
        route = CIRoute(
            user_id=other_user["id"],
            created_by=me["id"],
            authorized_by=me["id"],
            installation_id=1,
            repository_id=2,
            repository_owner_id=3,
            repository="owner/repository",
            workflow_path=".github/workflows/ci.yml",
            ref="refs/heads/main",
            job_key="test",
            computer_ids=[],
            cpu_millis=1000,
            memory_bytes=1024,
            disk_bytes=4096,
            preparation_seconds=60,
            timeout_seconds=600,
            max_parallel=1,
            state_artifact_id=artifact.json()["id"],
        )
        session.add(route)
        await session.flush()
        route_id = route.id
    assert (await api.delete(f"/v1/users/{me['id']}")).status_code == 204
    async with app.state.db.read() as session:
        route = await session.get(CIRoute, route_id)
        assert route is not None
        assert route.created_by == other_user["id"]


async def test_personal_ci_route_owned_by_user_blocks_deletion(api, app):
    """A personal route owned by the departing account is an explicit blocker.

    Why: the account cannot release such a route, so a generic FK conflict would
    hide the only actionable message.
    """
    artifact = await api.post(
        "/v1/artifacts", params={"filename": "state.tar"}, content=b"route state"
    )
    assert artifact.status_code == 201, artifact.text
    me = (await api.get("/v1/users/me")).json()
    async with app.state.db.write() as session:
        session.add(
            CIRoute(
                user_id=me["id"],
                created_by=me["id"],
                authorized_by=me["id"],
                installation_id=1,
                repository_id=2,
                repository_owner_id=3,
                repository="owner/repository",
                workflow_path=".github/workflows/ci.yml",
                ref="refs/heads/main",
                job_key="test",
                computer_ids=[],
                cpu_millis=1000,
                memory_bytes=1024,
                disk_bytes=4096,
                preparation_seconds=60,
                timeout_seconds=600,
                max_parallel=1,
                state_artifact_id=artifact.json()["id"],
            )
        )
    response = await api.delete(f"/v1/users/{me['id']}")
    assert response.status_code == 409, response.text
    assert response.json()["detail"] == "Delete personal CI routes before deleting the user"


async def test_transferred_computer_can_outlive_the_registering_account(
    api, other_api, other_user, company, membership
):
    """A transferred computer no longer blocks the original registrant's deletion.

    Why: registered_by_user_id is a required FK; after ownership transfer it must
    point at a current owner rather than the former registrant.
    """
    response = await api.patch(f"/v1/memberships/{membership['id']}", json={"role": "creator"})
    assert response.status_code == 200, response.text
    computer = (
        await api.post(
            "/v1/computers",
            json={
                "name": "transferred",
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
    ownership = computer["ownership"]
    response = await api.patch(
        f"/v1/computer-ownerships/{ownership['id']}",
        json={"company_id": company["id"]},
    )
    assert response.status_code == 200, response.text
    me = (await api.get("/v1/users/me")).json()
    members = (await api.get("/v1/memberships", params={"company_id": company["id"]})).json()
    former = next(row for row in members if row["user_id"] == me["id"])
    assert (await api.delete(f"/v1/memberships/{former['id']}")).status_code == 204
    assert (await api.delete(f"/v1/users/{me['id']}")).status_code == 204
    saved = (await other_api.get(f"/v1/computers/{computer['id']}")).json()
    assert saved["registered_by_user_id"] == other_user["id"]


async def test_computer_transferred_to_another_person_follows_that_owner(
    api, other_api, client, other_user, company, membership, app
):
    """A company computer claimed by another person records that owner.

    Why: the original registrant must not remain a required reference after the
    machine moves to a personal pool.
    """
    response = await api.patch(f"/v1/memberships/{membership['id']}", json={"role": "creator"})
    assert response.status_code == 200, response.text
    computer = (
        await api.post(
            "/v1/computers",
            json={
                "name": "claimed",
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
    assert (
        await api.patch(
            f"/v1/computer-ownerships/{ownership_id}",
            json={"company_id": company["id"]},
        )
    ).status_code == 200
    assert (
        await other_api.patch(
            f"/v1/computer-ownerships/{ownership_id}",
            json={"user_id": other_user["id"]},
        )
    ).status_code == 200
    credential = (await other_api.post(f"/v1/computers/{computer['id']}/credentials")).json()
    agent_headers = {"Authorization": "Bearer " + credential["token"]}
    assert (await client.get("/agent/v1/session", headers=agent_headers)).status_code == 200
    me = (await api.get("/v1/users/me")).json()
    members = (await api.get("/v1/memberships", params={"company_id": company["id"]})).json()
    former = next(row for row in members if row["user_id"] == me["id"])
    removed = await api.delete(f"/v1/memberships/{former['id']}")
    assert removed.status_code == 204, removed.text
    assert (await api.delete(f"/v1/users/{me['id']}")).status_code == 204
    saved = (await other_api.get(f"/v1/computers/{computer['id']}")).json()
    assert saved["registered_by_user_id"] == other_user["id"]
    assert (await client.get("/agent/v1/session", headers=agent_headers)).status_code == 200
    async with app.state.db.write() as session:
        credential_row = await session.scalar(
            select(AgentCredential).where(AgentCredential.computer_id == computer["id"])
        )
        credential_row.created_by_user_id = None
    assert (
        await other_api.patch(
            f"/v1/users/{other_user['id']}",
            json={"password": "a replacement owner password"},
        )
    ).status_code == 200
    assert (await client.get("/agent/v1/session", headers=agent_headers)).status_code == 401


async def test_transferred_computer_requires_target_company_creator(api, other_user, app):
    """Computer reassignment cannot borrow a creator from another company.

    Why: the replacement lookup must stay scoped to the computer owner; otherwise
    a company without creators could silently receive another company's creator.
    """
    target = Company(name="Target", created_by_user_id=other_user["id"])
    other = Company(name="Other", created_by_user_id=other_user["id"])
    async with app.state.db.write() as session:
        session.add_all([target, other])
        await session.flush()
        session.add_all(
            [
                Membership(user_id=other_user["id"], company_id=target.id, role="creator"),
                Membership(user_id=other_user["id"], company_id=other.id, role="creator"),
            ]
        )
    me = (await api.get("/v1/users/me")).json()
    async with app.state.db.write() as session:
        session.add(Membership(user_id=me["id"], company_id=target.id, role="admin"))
    computer = (
        await api.post(
            "/v1/computers",
            json={
                "name": "cross-company",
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
    assert (
        await api.patch(
            f"/v1/computer-ownerships/{computer['ownership']['id']}",
            json={"company_id": target.id},
        )
    ).status_code == 200
    async with app.state.db.write() as session:
        await session.execute(
            delete(Membership).where(
                Membership.company_id == target.id,
            )
        )
    response = await api.delete(f"/v1/users/{me['id']}")
    assert response.status_code == 409
    assert response.json()["detail"] == "Delete owned computers before deleting the user"


async def test_personal_computer_blocks_deletion_with_actionable_conflict(api):
    """A still-owned personal computer must be deleted before the account.

    Why: the API cannot silently discard a worker; the 409 should name the action.
    """
    await api.post(
        "/v1/computers",
        json={
            "name": "personal",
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
    me = (await api.get("/v1/users/me")).json()
    response = await api.delete(f"/v1/users/{me['id']}")
    assert response.status_code == 409
    assert response.json()["detail"] == "Delete owned computers before deleting the user"
    assert (await api.get("/v1/users/me")).status_code == 200


async def test_orphan_computer_blocks_deletion_with_actionable_conflict(api):
    """An ownerless computer still names its registrant and blocks deletion.

    Why: without an ownership row there is no other account to receive the
    registered_by pointer, so the user must remove the worker first.
    """
    computer = (
        await api.post(
            "/v1/computers",
            json={
                "name": "orphan",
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
    assert (
        await api.delete(f"/v1/computer-ownerships/{computer['ownership']['id']}")
    ).status_code == 204
    me = (await api.get("/v1/users/me")).json()
    response = await api.delete(f"/v1/users/{me['id']}")
    assert response.status_code == 409
    assert response.json()["detail"] == "Delete owned computers before deleting the user"
    assert (await api.get("/v1/users/me")).status_code == 200


@pytest.mark.parametrize("membership", ["admin"], indirect=True)
async def test_expired_company_token_does_not_block_former_member_deletion(
    api, other_api, other_user, company, membership, app, clock
):
    """An expired company token is removed with its departing issuer.

    Why: authentication already rejects expired credentials, so they must not
    keep an account undeletable.
    """
    owner = await other_api.post("/v1/token-ownerships", json={"company_id": company["id"]})
    assert owner.status_code == 201, owner.text
    token = await other_api.post(
        "/v1/access-tokens",
        json={
            "ownership_id": owner.json()["id"],
            "name": "Expired company token",
            "scopes": ["read"],
            "expires_in_seconds": 60,
        },
    )
    assert token.status_code == 201, token.text
    async with app.state.db.write() as session:
        await session.execute(delete(Membership).where(Membership.id == membership["id"]))
    clock.now += timedelta(seconds=61)
    assert (await other_api.delete(f"/v1/users/{other_user['id']}")).status_code == 204
    async with app.state.db.read() as session:
        assert await session.get(AccessToken, token.json()["id"]) is None


async def test_user_deletion_requires_a_current_company_creator(api, client, company, app):
    """A company left without a creator blocks account deletion explicitly.

    Why: reassignment must choose a creator, not an arbitrary surviving member;
    an inconsistent company should fail with an actionable conflict.
    """
    response = await client.post(
        "/v1/users",
        json={
            "email": "charlie@example.com",
            "password": "charlie's sufficiently long password",
            "first_name": "Charlie",
            "last_name": "Example",
            "nickname": "charlie",
        },
    )
    assert response.status_code == 201, response.text
    charlie = response.json()
    assert (
        await api.post(
            "/v1/memberships",
            json={"company_id": company["id"], "user_id": charlie["id"], "role": "user"},
        )
    ).status_code == 201
    me = (await api.get("/v1/users/me")).json()
    async with app.state.db.write() as session:
        other_company = Company(name="Other", created_by_user_id=charlie["id"])
        session.add(other_company)
        await session.flush()
        session.add(Membership(user_id=charlie["id"], company_id=other_company.id, role="creator"))
        await session.execute(
            delete(Membership).where(
                Membership.company_id == company["id"], Membership.user_id == me["id"]
            )
        )
    response = await api.delete(f"/v1/users/{me['id']}")
    assert response.status_code == 409
    assert response.json()["detail"] == "A company must retain a creator"
    assert (await api.get("/v1/users/me")).status_code == 200


async def test_unknown_or_repeated_company_delete_returns_not_found(api, company):
    """Deleting a missing or already removed company reports 404, not 403.

    Why: the creator check must not mask a missing resource; repeated DELETE is
    not an authorization failure.
    """
    assert (await api.delete(f"/v1/companies/{uuid4()}")).status_code == 404
    assert (await api.delete(f"/v1/companies/{company['id']}")).status_code == 204
    assert (await api.delete(f"/v1/companies/{company['id']}")).status_code == 404


@pytest.mark.parametrize(
    "collection", ["companies", "memberships", "token-ownerships", "access-tokens"]
)
async def test_unknown_account_resources_return_not_found(api, collection):
    """Unknown resource UUIDs return an HTTP 404 instead of leaking internal errors."""
    assert (await api.get(f"/v1/{collection}/{uuid4()}")).status_code == 404
