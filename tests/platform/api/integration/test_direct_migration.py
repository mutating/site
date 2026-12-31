"""The transition to peer transfers preserves previously persisted assignments."""

from pathlib import Path
from types import SimpleNamespace
from uuid import UUID, uuid4

import anyio
import pytest
from alembic import command
from alembic.util import CommandError
from fastapi import HTTPException
from sqlalchemy import select, text

from throng_api import controller
from throng_api.models import Base, DirectExchange, Membership, uuid_key_sql
from throng_api.security import company_access

pytestmark = pytest.mark.anyio


@pytest.mark.parametrize("settings", [{"controller_enabled": False}], indirect=True)
async def test_direct_migration(alembic_config, api, app, provisioning_isolate, agent_api):
    """Round-trip populated schema and prevent destructive downgrade after a direct reservation."""
    await controller.run_once(app)
    claim = await agent_api.post("/agent/v1/tasks/claim", json={"wait_seconds": 0})
    (task,) = claim.json()["tasks"]
    await anyio.to_thread.run_sync(command.downgrade, alembic_config, "0041")
    await anyio.to_thread.run_sync(command.upgrade, alembic_config, "head")
    async with app.state.db.read() as session:
        if app.state.db.engine.dialect.name == "sqlite":
            assert not (await session.execute(text("PRAGMA foreign_key_check"))).all()
    assert (await agent_api.get("/agent/v1/tasks/" + task["id"])).json() == task
    endpoint = "/v1/isolates/" + provisioning_isolate["id"]
    assert (await api.get(endpoint)).json()["state_artifact_id"] == provisioning_isolate[
        "state_artifact_id"
    ]

    result = await api.post(
        "/v1/isolates",
        headers={"Idempotency-Key": "new-style"},
        json={
            "transfer": {"size": 24, "sha256": "a" * 64, "client_candidates": []},
            "os": "linux",
            "architecture": "arm64",
            "runtime": "powercell-ubuntu-arm64-v1",
            "cpu_millis": 1000,
            "memory_bytes": 1 << 30,
            "disk_bytes": 1 << 30,
        },
    )
    assert result.status_code == 202, result.text
    with pytest.raises(CommandError, match="pre-0042 backup"):
        await anyio.to_thread.run_sync(command.downgrade, alembic_config, "0041")
    # SQLite may have committed the preceding index downgrade already.
    await anyio.to_thread.run_sync(command.upgrade, alembic_config, "head")
    async with app.state.db.read() as session:
        assert await session.get(DirectExchange, result.json()["id"])
        if app.state.db.engine.dialect.name == "sqlite":
            assert await session.scalar(
                text("SELECT name FROM sqlite_master WHERE name='ix_memberships_user_uuid'")
            )


async def test_relay_index_on_migrated_and_fresh_schema(migration_database):
    """Check the real schema after Alembic and after a fresh create_all.

    SQLite reflection skips expression indexes, so explain the lookup.
    PostgreSQL must only have its existing native UUID indexes.
    """
    async with migration_database.engine.begin() as conn:

        async def check_index():
            if conn.dialect.name == "postgresql":
                assert (
                    await conn.scalar(text("SELECT to_regclass('ix_memberships_user_uuid')"))
                    is None
                )
                return
            indexes = await conn.exec_driver_sql("PRAGMA index_list('memberships')")
            assert any(row.name == "ix_memberships_user_uuid" and not row.unique for row in indexes)
            query = select(Membership.id).where(uuid_key_sql(Membership.user_id) == "key")
            sql = str(query.compile(dialect=conn.dialect))
            plan = await conn.exec_driver_sql("EXPLAIN QUERY PLAN " + sql, ("key",))
            assert any("ix_memberships_user_uuid" in row[-1] for row in plan)

        await check_index()
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
        await check_index()


@pytest.mark.parametrize("settings", [{"controller_enabled": False}], indirect=True)
async def test_sqlite_membership_index_preserves_legacy_keys(
    alembic_config, app, membership, other_user, company
):
    """Rebuild the relay lookup index over distinct spellings of the same user.

    The index must accept duplicate normalized UUIDs, keep a lone legacy row
    reachable and leave ambiguity detection to the live authorization query.
    """
    if app.state.db.engine.dialect.name != "sqlite":
        pytest.skip("SQLite permits noncanonical UUID keys")
    await anyio.to_thread.run_sync(command.downgrade, alembic_config, "0042")
    key = UUID(other_user["id"])
    legacy = "urn:uuid:{" + str(key).upper() + "}"
    index = text("SELECT name FROM sqlite_master WHERE name='ix_memberships_user_uuid'")
    async with app.state.db.write() as session:
        assert not await session.scalar(index)
        await session.execute(
            text(
                "INSERT INTO users (id, created_at, email, password_hash, first_name, last_name) "
                "VALUES (:user, CURRENT_TIMESTAMP, 'legacy@test.example', 'x', 'A', 'B')"
            ),
            {"user": legacy},
        )
        await session.execute(
            text(
                "INSERT INTO memberships (id, created_at, user_id, company_id, role) "
                "VALUES (:id, CURRENT_TIMESTAMP, :user, :company, 'user')"
            ),
            {"id": str(uuid4()), "user": legacy, "company": UUID(company["id"]).hex},
        )
    await anyio.to_thread.run_sync(command.upgrade, alembic_config, "head")
    principal = SimpleNamespace(user_id=str(key), company_id=None, permission=None)
    async with app.state.db.write() as session:
        assert await session.scalar(index)
        with pytest.raises(HTTPException) as error:
            await company_access(session, principal, company["id"])
        assert error.value.status_code == 409
        await session.execute(
            text("DELETE FROM memberships WHERE id=:id"), {"id": UUID(membership["id"]).hex}
        )
        member = await company_access(session, principal, company["id"])
        assert member.role == "user"


def test_compute_rollout_documents_the_same_upgrade_target():
    """Both manual rollout paths must reach the schema used by the deployment runner."""
    guide = (Path(__file__).resolve().parents[4] / "docs/deployment.md").read_text()
    for title in ("Выпуски Compute Agent", "Переключение Compute на прямой канал"):
        section = guide.split(f"## {title}\n", 1)[1].split("\n##", 1)[0]
        assert "Alembic до `head`" in section, title
