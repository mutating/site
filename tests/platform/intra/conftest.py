"""Exercise the actual API migrations against disposable SQLite or PostgreSQL databases."""

import secrets
import time

import pytest
from httpx import ASGITransport, AsyncClient
from intra_server.app import create_app
from intra_server.auth import PASSWORDS, authenticator

from tests.platform.api.conftest import anyio_backend, database_url, settings  # noqa: F401

ORIGIN = "https://intra.mutating.tech"


@pytest.fixture
async def intra(settings, tmp_path):  # noqa: F811
    app = create_app(settings=settings, auth_db=tmp_path / "private/auth.db", origin=ORIGIN)
    async with app.router.lifespan_context(app):
        yield app


@pytest.fixture
async def anonymous(intra):
    async with AsyncClient(
        transport=ASGITransport(app=intra),
        base_url=ORIGIN,
        headers={"Origin": ORIGIN, "X-Requested-With": "Intra"},
    ) as client:
        yield client


@pytest.fixture
def credentials(intra):
    password = secrets.token_urlsafe()
    seed = secrets.token_bytes(20)
    intra.state.auth.set_admin("owner", PASSWORDS.hash(password), seed, -1)
    code = authenticator(seed).generate(int(time.time())).decode()
    return {"login": "owner", "password": password, "code": code}


@pytest.fixture
async def admin_client(anonymous, credentials):
    response = await anonymous.post("/api/login", json=credentials)
    assert response.status_code == 200
    return anonymous
