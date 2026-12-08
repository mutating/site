"""Existing CI configuration and executions survive the editable-binding migration."""

import asyncio

import anyio
import pytest
from alembic import command as alembic
from sqlalchemy import event, inspect, select, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import DBAPIError

from tests.platform.api.e2e.powercell.test_repository_bindings import (
    catalog_peer as catalog_peer_fixture,
)
from tests.platform.api.e2e.powercell.test_repository_bindings import (
    ci_peer as ci_peer_fixture,
)
from tests.platform.api.e2e.powercell.test_repository_bindings import (
    create,
    execution,
)
from tests.platform.api.e2e.powercell.test_repository_bindings import (
    github as github_fixture,
)
from throng_api.models import CIRoute, CIRouteRevision

catalog_peer = catalog_peer_fixture
ci_peer = ci_peer_fixture
github = github_fixture
pytestmark = [
    pytest.mark.anyio,
    pytest.mark.parametrize("settings", [{"controller_enabled": False}], indirect=True),
]


async def test_legacy_ci_bindings_are_imported_without_changing_scope_or_execution_history(
    api, catalog_peer, app, clock, http_server, migration_database, alembic_config
):
    """Upgrade backfills an auditable legacy snapshot; downgrade must preserve routes, state and runs."""
    binding = await create(
        api, workflow_paths=None, workflow_path=".github/workflows/deploy.yml", job_key="deploy"
    )
    await execution(app, clock, binding)
    http_server.server.should_exit = True
    await asyncio.wait_for(http_server.task, timeout=10)
    await migration_database.close()
    await anyio.to_thread.run_sync(alembic.downgrade, alembic_config, "0014")
    async with migration_database.engine.connect() as connection:
        assert (
            await connection.execute(text("SELECT workflow_path FROM ci_routes"))
        ).scalar() == ".github/workflows/deploy.yml"
        assert (
            await connection.execute(text("SELECT COUNT(*) FROM ci_reservations"))
        ).scalar() == 1
    await migration_database.close()
    await anyio.to_thread.run_sync(alembic.upgrade, alembic_config, "head")
    await anyio.to_thread.run_sync(alembic.check, alembic_config)
    async with migration_database.read() as session:
        route = await session.get(CIRoute, binding["id"])
        history = (await session.scalars(select(CIRouteRevision))).one()
        assert route.authorized_by == route.created_by == binding["created_by"]
        assert route.workflow_paths is None and route.repository_binding is False
        assert route.workflow_profiles == {}
        assert route.revision == 1 and route.state_artifact_id == binding["state_artifact_id"]
        assert history.action == "imported" and history.configuration["workflow_paths"] is None
        assert history.configuration["user_id"] == binding["user_id"]
        assert history.configuration["memory_bytes"] == binding["memory_bytes"]
        assert history.configuration["enabled"] is True


async def test_workflow_profile_upgrade_preserves_default_policy_and_immutable_history(
    api, catalog_peer, app, clock, http_server, migration_database, alembic_config
):
    """Adding profiles must keep existing resource defaults, route identity and audit/started-run evidence intact."""
    binding = await create(api, cpu_millis=750, memory_bytes=1024**3, preparation_seconds=120)
    await execution(app, clock, binding, started=True)
    old_history = (await api.get(f"/v1/github/routes/{binding['id']}/revisions")).json()
    http_server.server.should_exit = True
    await asyncio.wait_for(http_server.task, timeout=10)
    await migration_database.close()
    await anyio.to_thread.run_sync(alembic.downgrade, alembic_config, "0015")
    await anyio.to_thread.run_sync(alembic.upgrade, alembic_config, "head")
    await anyio.to_thread.run_sync(alembic.check, alembic_config)
    async with migration_database.read() as session:
        route = await session.get(CIRoute, binding["id"])
        history = (await session.scalars(select(CIRouteRevision))).one()
        assert route.workflow_profiles == {} and route.revision == 1
        assert (route.cpu_millis, route.memory_bytes, route.preparation_seconds) == (
            750,
            1024**3,
            120,
        )
        assert history.configuration == old_history["revisions"][0]["configuration"]
        assert (
            await session.execute(
                text(
                    "SELECT COUNT(*) FROM ci_reservations "
                    "WHERE started_at IS NOT NULL AND github_completed_at IS NULL "
                    "AND github_started_at IS NULL "
                    "AND github_outcome_deadline IS NULL AND github_assignment_deadline IS NULL "
                    "AND check_requested = false"
                )
            )
        ).scalar() == 1


async def test_webhook_migration_follows_the_postgres_revision_schema(
    migration_database, alembic_config
):
    """Keep webhook columns and index in the schema that owns the Alembic revision."""
    if migration_database.engine.dialect.name != "postgresql":
        pytest.skip("SQLite has no PostgreSQL search path")
    await anyio.to_thread.run_sync(alembic.downgrade, alembic_config, "0037")
    async with migration_database.engine.begin() as connection:
        await connection.exec_driver_sql("CREATE SCHEMA other_ci")
        for table in ("ci_reservations", "github_deliveries"):
            await connection.exec_driver_sql(
                f"CREATE TABLE other_ci.{table} (LIKE public.{table} INCLUDING ALL)"
            )

    def change_search_path(connection, _cursor, statement, *_args):
        if statement.startswith("SELECT alembic_version.version_num"):
            connection.exec_driver_sql("SET LOCAL search_path TO other_ci, public")

    def features(connection, schema):
        database = inspect(connection)
        return (
            {
                "github_job_id",
                "github_completed_at",
                "github_started_at",
                "github_outcome_deadline",
                "github_assignment_deadline",
                "check_requested",
            }.issubset(
                column["name"] for column in database.get_columns("ci_reservations", schema)
            ),
            "completed_attempt"
            in {column["name"] for column in database.get_columns("github_deliveries", schema)},
            "ix_github_deliveries_completed_attempt"
            in {index["name"] for index in database.get_indexes("github_deliveries", schema)},
        )

    event.listen(Engine, "before_cursor_execute", change_search_path)
    try:
        for migrate, revision, present in (
            (alembic.upgrade, "0038", True),
            (alembic.downgrade, "0037", False),
        ):
            await anyio.to_thread.run_sync(migrate, alembic_config, revision)
            async with migration_database.engine.connect() as connection:
                assert await connection.run_sync(features, "public") == (present,) * 3
                assert await connection.run_sync(features, "other_ci") == (False,) * 3
    finally:
        event.remove(Engine, "before_cursor_execute", change_search_path)


@pytest.mark.parametrize("downgrade", [False, True])
async def test_webhook_migration_aborts_when_a_postgres_reader_holds_a_lock(
    migration_database, alembic_config, downgrade
):
    """Bound the DDL wait and leave a retryable revision while GitHub history is being read."""
    if migration_database.engine.dialect.name != "postgresql":
        pytest.skip("Requires PostgreSQL DDL locks")
    before, after = ("0038", "0037") if downgrade else ("0037", "0038")
    migrate = alembic.downgrade if downgrade else alembic.upgrade
    await anyio.to_thread.run_sync(alembic.downgrade, alembic_config, before)
    async with migration_database.engine.begin() as reader:
        await reader.exec_driver_sql("SET TRANSACTION READ ONLY")
        await reader.exec_driver_sql("SELECT id FROM github_deliveries LIMIT 1")
        with anyio.fail_after(5), pytest.raises(DBAPIError, match="lock timeout"):
            await anyio.to_thread.run_sync(migrate, alembic_config, after, abandon_on_cancel=True)
        assert (
            await reader.exec_driver_sql("SELECT version_num FROM alembic_version")
        ).scalar() == before
    await anyio.to_thread.run_sync(migrate, alembic_config, after)
