from uuid import uuid4

import anyio
import pytest
from alembic import command
from sqlalchemy import inspect, text


@pytest.mark.anyio
async def test_forget_migration_preserves_existing_revisions(migration_database, alembic_config):
    """Round-trip revision 0040 without losing a reserved installation ID."""
    db = migration_database
    await db.close()
    await anyio.to_thread.run_sync(command.downgrade, alembic_config, "0039")
    async with db.engine.begin() as conn:
        await conn.execute(
            text(
                "INSERT INTO computer_connections (computer_id, revision, cancellable) VALUES (:id, 5, false)"
            ),
            {"id": str(uuid4())},
        )
    await db.close()
    await anyio.to_thread.run_sync(command.upgrade, alembic_config, "head")
    await anyio.to_thread.run_sync(command.check, alembic_config)
    async with db.engine.connect() as conn:
        row = (
            await conn.execute(
                text("SELECT revision, forgotten_at, credential_hash FROM computer_connections")
            )
        ).one()
        assert tuple(row) == (5, None, None)
    await db.close()
    await anyio.to_thread.run_sync(command.downgrade, alembic_config, "0039")
    async with db.engine.connect() as conn:
        columns = await conn.run_sync(
            lambda sync: inspect(sync).get_columns("computer_connections")
        )
        assert {col["name"] for col in columns} == {
            "computer_id",
            "revision",
            "cancellable",
        }
        assert await conn.scalar(text("SELECT revision FROM computer_connections")) == 5


@pytest.mark.anyio
async def test_migration_backfills_active_agent_and_wont_drop_a_forgotten_id(
    migration_database, alembic_config
):
    """Backfill the existing key and keep its retirement marker through a refused downgrade."""
    from alembic.util import CommandError
    from sqlalchemy import select

    from throng_api.models import AgentCredential, Computer, ConnectionState, utcnow

    db = migration_database
    identifier = str(uuid4())
    await db.close()
    await anyio.to_thread.run_sync(command.downgrade, alembic_config, "0039")
    async with db.engine.begin() as conn:
        await conn.execute(
            Computer.__table__.insert().values(
                id=identifier,
                os="linux",
                architecture="arm64",
                runtime="powercell-ubuntu-arm64-v1",
                disk_bytes=8192,
                deleted_at=utcnow(),
            )
        )
        await conn.execute(
            AgentCredential.__table__.insert().values(computer_id=identifier, token_hash="b" * 64)
        )
        await conn.execute(
            ConnectionState.__table__.insert().values(computer_id=identifier, revision=3)
        )
    await db.close()
    await anyio.to_thread.run_sync(command.upgrade, alembic_config, "head")
    async with db.engine.begin() as conn:
        assert await conn.scalar(select(ConnectionState.credential_hash)) == "b" * 64
        await conn.execute(ConnectionState.__table__.update().values(forgotten_at=utcnow()))
    await db.close()
    with pytest.raises(CommandError, match="pre-0040 backup"):
        await anyio.to_thread.run_sync(command.downgrade, alembic_config, "0039")
    async with db.engine.connect() as conn:
        assert await conn.scalar(select(ConnectionState.forgotten_at)) is not None
    # SQLite can commit later downgrades before revision 0040 rejects its own.
    await db.close()
    await anyio.to_thread.run_sync(command.upgrade, alembic_config, "head")
    await anyio.to_thread.run_sync(command.check, alembic_config)
    async with db.engine.connect() as conn:
        assert await conn.scalar(select(Computer.agent_version)) is None
