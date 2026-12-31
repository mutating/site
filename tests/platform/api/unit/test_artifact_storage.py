"""Storage errors distinct from the per-owner transfer policy."""

import sqlite3
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException
from sqlalchemy.exc import DataError

from throng_api import artifacts


@pytest.mark.anyio
@pytest.mark.parametrize("code", [sqlite3.SQLITE_TOOBIG, sqlite3.SQLITE_MISMATCH])
async def test_only_row_capacity_maps_to_conflict(monkeypatch, code):
    """Inject driver errors on either CI database. Unrelated data errors must propagate."""
    cause = sqlite3.DataError()
    cause.sqlite_errorcode = code
    failure = DataError("insert", {}, cause)
    monkeypatch.setattr(artifacts.SqliteFileStorage, "create", AsyncMock(side_effect=failure))
    if code == sqlite3.SQLITE_TOOBIG:
        with pytest.raises(HTTPException) as caught:
            await artifacts.create_artifact(None, {}, "state", b"x")
        assert caught.value.status_code == 409
        assert "persistent storage" in caught.value.detail
    else:
        with pytest.raises(DataError) as original:
            await artifacts.create_artifact(None, {}, "state", b"x")
        assert original.value is failure
