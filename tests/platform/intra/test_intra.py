import secrets
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from intra_server.auth import PASSWORDS

from tests.platform.api.e2e.powercell.conftest import connection_payload
from throng_api.app import create_app as create_platform
from throng_api.models import Company, Computer, ComputerOwnership, User

pytestmark = pytest.mark.anyio


async def test_separate_auth_and_origin_checks(anonymous, credentials, intra):
    client = anonymous
    client.cookies.set("tmc_session", secrets.token_urlsafe())
    for path in ("dashboard", "users", "tariffs", "session"):
        response = await client.get("/api/" + path)
        assert response.status_code == 401
        assert response.headers["cache-control"] == "no-store"
    assert (await client.get("/health/ready")).status_code == 200
    assert (await client.get("/docs")).status_code == 404
    assert (
        await client.get("/api/session", headers={"Host": "api.mutating.tech"})
    ).status_code == 400
    for headers in ({"Origin": "https://platform.mutating.tech"}, {"X-Requested-With": ""}):
        assert (
            await client.post("/api/login", json=credentials, headers=headers)
        ).status_code == 403
    for changed in ({"login": "stranger"}, {"password": "wrong"}):
        response = await client.post("/api/login", json={**credentials, **changed})
        assert response.status_code == 401
    response = await client.post("/api/login", json={**credentials, "code": ""})
    assert response.status_code == 422 and credentials["password"] not in response.text
    response = await client.post("/api/login", json=credentials)
    assert response.json() == {"login": "owner"}
    cookie = response.headers["set-cookie"].lower()
    assert "domain=" not in cookie
    assert all(part in cookie for part in ("__host-intra", "httponly", "samesite=strict", "secure"))
    assert (await client.get("/api/session")).json() == {"login": "owner"}
    assert (await client.post("/api/login", json=credentials)).status_code == 401
    token = client.cookies["__Host-intra"]
    assert (await client.delete("/api/session")).status_code == 200
    assert intra.state.auth.lookup(token) is None
    assert (await client.get("/api/session")).status_code == 401


@pytest.mark.parametrize("operation", ["reset", "expire", "revoke"])
async def test_invalidation(admin_client, intra, operation):
    store = intra.state.auth
    if operation == "reset":
        store.set_admin(
            "owner", PASSWORDS.hash(secrets.token_urlsafe()), secrets.token_bytes(20), -1
        )
    elif operation == "expire":
        with store.connection() as db:
            db.execute("UPDATE sessions SET expires=0")
    else:
        store.revoke("owner")
    assert (await admin_client.get("/api/dashboard")).status_code == 401


async def test_dashboard(admin_client, intra):
    assert (await admin_client.get("/api/dashboard")).json() == {"users": 0, "computers": 0}
    async with intra.state.db.write() as session:
        owner = User(
            email="test@example.org", password_hash="unused", first_name="Test", last_name="User"
        )
        session.add(owner)
        await session.flush()
        company = Company(name="Test", created_by_user_id=owner.id)
        session.add(company)
        await session.flush()
        for linked, pool, deleted, online in (
            (True, "personal", False, False),
            (True, None, False, False),
            (False, "personal", False, False),
            (False, None, False, True),
            (False, None, True, False),
            (False, "organization", False, True),
            (True, "organization", False, True),
            (True, "personal", True, False),
        ):
            computer = Computer(
                registered_by_user_id=owner.id if not deleted else None,
                connected_user_id=owner.id if linked else None,
                os="linux",
                architecture="arm64",
                runtime="test",
                disk_bytes=1024,
                deleted_at=datetime.now(UTC) if deleted else None,
                online=online,
            )
            session.add(computer)
            await session.flush()
            if pool == "personal":
                session.add(ComputerOwnership(computer_id=computer.id, user_id=owner.id))
            elif pool == "organization":
                session.add(ComputerOwnership(computer_id=computer.id, company_id=company.id))
    assert (await admin_client.get("/api/dashboard")).json() == {"users": 1, "computers": 5}


async def test_dashboard_includes_token_connections_outside_pools(settings, admin_client):
    app = create_platform(settings.model_copy(update={"controller_enabled": False}))
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as api,
    ):
        user = {"email": "worker@example.org", "password": secrets.token_urlsafe()}
        account = await api.post("/v1/users", json=user)
        assert account.status_code == 201
        login = await api.post("/v1/auth/login", json=user)
        assert login.status_code == 200
        issued = await api.post(
            "/v1/api-tokens",
            headers={"Authorization": "Bearer " + login.json()["access_token"]},
            json={"user_id": account.json()["id"], "name": "Local", "scopes": ["manage"]},
        )
        assert issued.status_code == 201
        api.headers["Authorization"] = "Bearer " + issued.json()["token"]
        for pooled in (False, True):
            path = f"/v1/computers/{uuid4()}/connection"
            payload = connection_payload("agt_" + secrets.token_urlsafe(32), assign_pool=pooled)
            assert (await api.put(path, json=payload)).status_code == 200
            assert (await api.get(path)).json()["connected"] is True
            assert (await admin_client.get("/api/dashboard")).json() == {
                "users": 1,
                "computers": 2 if pooled else 1,
            }


async def test_platform_users(admin_client, intra):
    assert (await admin_client.get("/api/users")).json() == {
        "items": [],
        "page": 1,
        "page_size": 10,
        "total": 0,
    }
    for invalid in ("0", "-1", "abc"):
        assert (await admin_client.get("/api/users?page=" + invalid)).status_code == 422

    # Equal timestamps on the page boundary must still give a stable ordering.
    created = datetime(2026, 1, 1, tzinfo=UTC)
    async with intra.state.db.write() as session:
        for i in range(12):
            session.add(
                User(
                    id=str(UUID(int=i + 1)),
                    email=f"user{i}@example.org",
                    first_name="Анна",
                    last_name="Иванова",
                    nickname="anna" if i == 11 else None,
                    password_hash="unused",
                    created_at=created + timedelta(days=i == 11),
                )
            )

    first = (await admin_client.get("/api/users")).json()
    second = (await admin_client.get("/api/users?page=2")).json()
    assert (
        first["total"]
        == second["total"]
        == (await admin_client.get("/api/dashboard")).json()["users"]
    )
    assert first["page"] == 1 and len(first["items"]) == 10
    assert second["page"] == 2 and len(second["items"]) == 2
    assert (await admin_client.get("/api/users?page=999")).json() == second
    records = first["items"] + second["items"]
    assert [user["email"] for user in records] == [f"user{i}@example.org" for i in [11, *range(11)]]
    assert set(records[0]) == {"id", "email", "first_name", "last_name", "nickname", "created_at"}
    assert records[0]["nickname"] == "anna" and records[1]["nickname"] is None
    assert datetime.fromisoformat(records[0]["created_at"]) == created + timedelta(days=1)

    # Deleting the last two users leaves exactly one page, even for an old link.
    async with intra.state.db.write() as session:
        for user in second["items"]:
            await session.delete(await session.get(User, user["id"]))
    remaining = (await admin_client.get("/api/users?page=2")).json()
    assert remaining == {**first, "total": 10}
    assert (await admin_client.get("/api/dashboard")).json()["users"] == 10
    assert (await admin_client.post("/api/users", json={})).status_code == 405
