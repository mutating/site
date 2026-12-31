"""Failed CI initial-state writes must not leave unaccounted database files."""

import errno

import pytest
from sqlalchemy import func, select
from starlette.requests import Request

from throng_api import ci
from throng_api.file_storage import SqliteFileStorage
from throng_api.models import Artifact, CIRoute, FileRecord

from .test_ci import ci_peer as ci_peer
from .test_ci import github as github

pytestmark = [
    pytest.mark.anyio,
    pytest.mark.parametrize("settings", [{"controller_enabled": False}], indirect=True),
]


async def test_failure_after_file_creation_rolls_back_route_and_file(
    api, ci_peer, app, monkeypatch
):
    """A failure after the file insert still rolls back the whole route transaction.

    Why: the storage abstraction must participate in the caller's transaction;
    a separate file commit would leave an orphan when route metadata fails.
    """

    def fail_revision(*_args, **_kwargs):
        raise RuntimeError("simulated route metadata failure")

    monkeypatch.setattr(ci, "record_revision", fail_revision)
    response = await api.post(
        "/v1/github/routes",
        json={
            "installation_id": 456,
            "repository_id": 42,
            "workflow_path": ".github/workflows/ci.yml",
            "job_key": "test",
        },
    )
    assert 500 <= response.status_code < 600, response.text
    async with app.state.db.read() as session:
        assert await session.scalar(select(func.count()).select_from(CIRoute)) == 0
        assert await session.scalar(select(func.count()).select_from(Artifact)) == 0
        assert await session.scalar(select(func.count()).select_from(FileRecord)) == 0


@pytest.mark.parametrize("boundary", ["component", "http"])
async def test_failed_initial_state_write_leaves_no_orphan(
    api, ci_peer, app, monkeypatch, boundary
):
    """A failed database file write rolls back the route, artifact and file row.

    Why: the empty CI state is now a BLOB in the application database. A write
    failure must leave no partial route or orphan file, and repeated attempts
    must not accumulate hidden storage rows.
    """

    async def fail_create(_storage, _filename, _content, *, checksum=None):
        assert checksum is None
        raise OSError(errno.ENOSPC, "simulated full database")

    monkeypatch.setattr(SqliteFileStorage, "create", fail_create)
    body = {
        "installation_id": 456,
        "repository_id": 42,
        "workflow_path": ".github/workflows/ci.yml",
        "job_key": "test",
    }
    for _ in range(2):
        if boundary == "component":
            request = Request(
                {
                    "type": "http",
                    "app": app,
                    "method": "POST",
                    "path": "/v1/github/routes",
                    "query_string": b"",
                    "headers": [(b"authorization", api.headers["Authorization"].encode())],
                }
            )
            with pytest.raises(OSError) as error:
                await ci.create_route(ci.RouteCreate(**body), request)
            assert error.value.errno == errno.ENOSPC
        else:
            response = await api.post("/v1/github/routes", json=body)
            assert 500 <= response.status_code < 600, response.text
        async with app.state.db.read() as session:
            assert await session.scalar(select(func.count()).select_from(CIRoute)) == 0
            assert await session.scalar(select(func.count()).select_from(Artifact)) == 0
            assert await session.scalar(select(func.count()).select_from(FileRecord)) == 0
