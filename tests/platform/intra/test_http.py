"""The browser shell is public, the directory and all billing data are private."""

import json
import secrets
import time
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from intra_server.app import create_app
from intra_server.auth import PASSWORDS, authenticator

from throng_api.models import User


@pytest.mark.parametrize(
    "origin",
    [
        "http://intra.example.org",
        "https://admin@intra.example.org",
        "https://intra.example.org/base",
        "https://intra.example.org?query",
        "https://intra.example.org#fragment",
        "https:///missing-host",
    ],
)
def test_invalid_application_origin(origin):
    with pytest.raises(ValueError):
        create_app(origin=origin)


@pytest.mark.anyio
async def test_deep_links_static_assets_and_loopback_login(tmp_path, settings, monkeypatch):
    origin = "http://127.0.0.1:8002"
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<main>Intra</main>")
    (dist / "assets/app.js").write_text("void 0")
    monkeypatch.setenv("INTRA_ORIGIN", origin + "/")
    monkeypatch.setenv("INTRA_AUTH_DB", str(tmp_path / "local" / "auth.db"))
    app = create_app(settings=settings, dist=dist)
    async with (
        app.router.lifespan_context(app),
        AsyncClient(
            transport=ASGITransport(app=app),
            base_url=origin,
            headers={"Origin": origin, "X-Requested-With": "Intra"},
        ) as client,
    ):
        for path in ["/", "/users?page=2", "/tariffs?type=example"]:
            response = await client.get(path)
            assert response.status_code == 200 and response.text == "<main>Intra</main>"
            assert response.headers["x-frame-options"] == "DENY"
            assert "frame-ancestors 'none'" in response.headers["content-security-policy"]
            assert response.headers["x-content-type-options"] == "nosniff"
            assert response.headers["referrer-policy"] == "no-referrer"
            assert response.headers["x-robots-tag"] == "noindex, nofollow"
            assert response.headers["cache-control"] == "no-store"
        assert (await client.get("/assets/app.js")).text == "void 0"
        for path in ("/openapi.json", "/redoc", "/unknown", "/admin.py"):
            assert (await client.get(path)).status_code == 404
        password = secrets.token_urlsafe()
        seed = secrets.token_bytes(20)
        app.state.auth.set_admin("owner", PASSWORDS.hash(password), seed, -1)
        code = authenticator(seed).generate(int(time.time())).decode()
        result = await client.post(
            "/api/login", json={"login": " Owner ", "password": password, "code": code}
        )
        assert result.json() == {"login": "owner"}
        assert "intra_dev" in client.cookies and "__Host-intra" not in client.cookies
        assert "Max-Age=28800" in result.headers["set-cookie"]
        assert (await client.get("/api/dashboard")).json() == {"users": 0, "computers": 0}


@pytest.mark.anyio
async def test_mutations_require_intra_identity_and_origin(anonymous):
    key = uuid4()
    schema = {"name": "План", "fields": []}
    plan = {"name": "Первая версия", "values": {}}
    for method, path, payload in (
        ("POST", "types", schema),
        ("PUT", f"types/{key}", schema),
        ("DELETE", f"types/{key}", None),
        ("POST", f"types/{key}/plans", plan),
        ("PUT", f"plans/{key}", plan),
        ("DELETE", f"plans/{key}", None),
    ):
        response = await anonymous.request(method, "/api/" + path, json=payload)
        assert response.status_code == 401
        for headers in ({"Origin": "https://platform.mutating.tech"}, {"X-Requested-With": ""}):
            result = await anonymous.request(method, "/api/" + path, headers=headers, json=payload)
            assert result.status_code == 403
    assert (await anonymous.get("/api/users")).status_code == 401


@pytest.mark.anyio
async def test_stale_tab_cannot_act_for_another_admin_or_log_them_out(admin_client):
    stale = {"X-Intra-Login": "previous"}
    assert (await admin_client.get("/api/users", headers=stale)).status_code == 412
    created = await admin_client.post(
        "/api/types", json={"name": "Old tab", "fields": []}, headers=stale
    )
    assert created.status_code == 412
    assert (await admin_client.delete("/api/session", headers=stale)).status_code == 412
    admin_client.headers["X-Intra-Login"] = "owner"
    assert (await admin_client.get("/api/session")).json() == {"login": "owner"}
    assert (await admin_client.get("/api/tariffs")).json()["types"] == []
    assert (await admin_client.delete("/api/session")).status_code == 200


@pytest.mark.anyio
async def test_logout_requires_same_origin_but_is_idempotent(admin_client):
    denied = await admin_client.delete(
        "/api/session", headers={"Origin": "https://platform.mutating.tech"}
    )
    assert denied.status_code == 403
    assert (await admin_client.get("/api/session")).status_code == 200
    for _ in range(2):
        result = await admin_client.delete("/api/session")
        assert result.status_code == 200
        assert "Max-Age=0" in result.headers["set-cookie"]
        assert "__Host-intra" not in admin_client.cookies
        assert (await admin_client.get("/api/session")).status_code == 401


@pytest.mark.anyio
async def test_platform_admin_is_not_an_intra_admin_and_errors_are_redacted(anonymous, intra):
    password = secrets.token_urlsafe()
    async with intra.state.db.write() as session:
        session.add(
            User(
                email="admin@example.org",
                nickname="admin",
                is_system_admin=True,
                password_hash=PASSWORDS.hash(password),
                first_name="Test",
                last_name="User",
            )
        )
    payload = {"login": "admin", "password": password, "code": "012345"}
    for change, status in (
        ({}, 401),
        ({"login": "admin@example.org"}, 401),
        ({"code": "12345"}, 422),
        ({"code": 123456}, 422),
        ({"code": "1234567"}, 422),
        ({"code": "абвгде"}, 422),
        ({"unexpected": "value"}, 422),
        ({"password": "x" * 257}, 422),
        ({"password": "bad\ud800"}, 422),
    ):
        result = await anonymous.post(
            "/api/login",
            content=json.dumps({**payload, **change}, ensure_ascii=True).encode("ascii"),
            headers={"Content-Type": "application/json"},
        )
        assert result.status_code == status
        assert password not in result.text and payload["code"] not in result.text
        assert "set-cookie" not in result.headers
    assert (await anonymous.get("/api/session")).status_code == 401
