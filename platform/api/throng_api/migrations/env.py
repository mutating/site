import asyncio

from alembic import context
from alembic.util import CommandError
from sqlalchemy import event, pool
from sqlalchemy.ext.asyncio import async_engine_from_config

from throng_api.config import Settings
from throng_api.migrations.billing import (
    BILLING_VERSION_TABLE,
    constrain_billing_version_update,
    lock_schema_for_version_read,
)
from throng_api.models import Base

config = context.config
settings = Settings()
if not config.get_main_option("sqlalchemy.url"):
    config.set_main_option("sqlalchemy.url", settings.database_url.replace("%", "%%"))
if not config.get_main_option("throng_storage_path"):
    config.set_main_option("throng_storage_path", str(settings.storage_path).replace("%", "%%"))
if not config.get_main_option("throng_allow_missing_legacy_files"):
    config.set_main_option(
        "throng_allow_missing_legacy_files",
        "true" if settings.allow_missing_legacy_files else "false",
    )


def run(connection):
    # Alembic reads its revision before acquiring migration locks. A later
    # guard needs to see writes that committed before its lock was acquired.
    if connection.dialect.name == "postgresql":
        connection = connection.execution_options(isolation_level="READ COMMITTED")
        event.listen(connection, "before_execute", constrain_billing_version_update, retval=True)

    def include_object(obj, name, type_, reflected, compare_to):
        # Autogenerate ignores ddl_if. Skip only the missing SQLite-only
        # model index, never a different or unexpected index in the DB.
        return not (
            connection.dialect.name == "postgresql"
            and type_ == "index"
            and name == "ix_memberships_user_uuid"
            and not reflected
            and compare_to is None
        )

    context.configure(
        connection=connection,
        target_metadata=Base.metadata,
        compare_type=True,
        include_object=include_object,
        render_as_batch=connection.dialect.name == "sqlite",
    )
    if connection.dialect.name == "postgresql":
        migration = context.get_context()
        connection.info[BILLING_VERSION_TABLE] = (
            migration.version_table_schema,
            migration.version_table,
        )
        event.listen(connection.engine, "do_execute", lock_schema_for_version_read)
    with context.begin_transaction():
        context.run_migrations()


async def online():
    engine = async_engine_from_config(
        config.get_section(config.config_ini_section), prefix="sqlalchemy.", poolclass=pool.NullPool
    )
    async with engine.connect() as connection:
        await connection.run_sync(run)
    await engine.dispose()


if context.is_offline_mode():
    raise CommandError(
        "Migrations require a live database for resource backfill and schema reflection; "
        "--sql is not supported. Run alembic upgrade head or throng-api migrate."
    )
asyncio.run(online())
