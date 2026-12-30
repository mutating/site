import secrets
from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest
from intra_server.auth import PASSWORDS

from throng_api.models import Computer, ComputerOwnership, User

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
async def test_invalidation(client, intra, operation):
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
    assert (await client.get("/api/dashboard")).status_code == 401


async def test_dashboard(client, intra):
    assert (await client.get("/api/dashboard")).json() == {"users": 0, "computers": 0}
    async with intra.state.db.write() as session:
        owner = User(
            email="test@example.org", password_hash="unused", first_name="Test", last_name="User"
        )
        session.add(owner)
        await session.flush()
        for linked, pooled, deleted in (
            (True, True, False),
            (True, False, False),
            (False, True, False),
            (False, False, False),
            (False, False, True),
        ):
            computer = Computer(
                registered_by_user_id=owner.id if not deleted else None,
                connected_user_id=owner.id if linked else None,
                os="linux",
                architecture="arm64",
                runtime="test",
                disk_bytes=1024,
                deleted_at=datetime.now(UTC) if deleted else None,
                online=False,
            )
            session.add(computer)
            await session.flush()
            if pooled:
                session.add(ComputerOwnership(computer_id=computer.id, user_id=owner.id))
    assert (await client.get("/api/dashboard")).json() == {"users": 1, "computers": 3}


async def test_platform_users(client, intra):
    assert (await client.get("/api/users")).json() == {
        "items": [],
        "page": 1,
        "page_size": 10,
        "total": 0,
    }
    for invalid in ("0", "-1", "abc"):
        assert (await client.get("/api/users?page=" + invalid)).status_code == 422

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

    first = (await client.get("/api/users")).json()
    second = (await client.get("/api/users?page=2")).json()
    assert first["total"] == second["total"] == (await client.get("/api/dashboard")).json()["users"]
    assert first["page"] == 1 and len(first["items"]) == 10
    assert second["page"] == 2 and len(second["items"]) == 2
    assert (await client.get("/api/users?page=999")).json() == second
    records = first["items"] + second["items"]
    assert [user["email"] for user in records] == [f"user{i}@example.org" for i in [11, *range(11)]]
    assert set(records[0]) == {"id", "email", "first_name", "last_name", "nickname", "created_at"}
    assert records[0]["nickname"] == "anna" and records[1]["nickname"] is None
    assert datetime.fromisoformat(records[0]["created_at"]) == created + timedelta(days=1)
