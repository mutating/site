"""Move avatars, organization images and artifacts into the primary database.

Revision ID: 0034
Revises: 0033
"""

import hashlib
import os
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import sqlalchemy as sa
from alembic import op

from throng_api.migrations.billing import billing_migration_schema, payment_owner_schema
from throng_api.models import SQLiteOwnerUUID

revision = "0034"
down_revision = "0033"
branch_labels = None
depends_on = None

FILE_ID = sa.Uuid(as_uuid=False)
OWNER_ID = sa.Uuid(as_uuid=False).with_variant(SQLiteOwnerUUID(as_uuid=False), "sqlite")


def file_table(schema=None):
    return sa.table(
        "files",
        sa.column("id", FILE_ID),
        sa.column("created_at", sa.DateTime(timezone=True)),
        sa.column("filename", sa.String(200)),
        sa.column("sha256", sa.String(64)),
        sa.column("size_bytes", sa.BigInteger()),
        sa.column("content", sa.LargeBinary()),
        schema=schema,
    )


def storage_path():
    """Resolve the legacy artifact directory for a one-time data migration."""
    configured = op.get_context().config.get_main_option("throng_storage_path")
    return Path(configured or os.environ.get("THRONG_STORAGE_PATH", "./data/artifacts"))


def missing_legacy_files_allowed():
    """Allow NULL legacy content only after an explicit operator decision."""
    configured = op.get_context().config.get_main_option("throng_allow_missing_legacy_files")
    value = configured or os.environ.get("THRONG_ALLOW_MISSING_LEGACY_FILES", "")
    return value.strip().lower() in {"1", "true", "yes"}


def insert_file(
    connection,
    files,
    filename,
    content,
    created_at,
    *,
    sha256=None,
    size_bytes=None,
):
    """Insert one legacy value, preserving missing-file metadata when needed."""
    file_id = str(uuid4())
    if content is None:
        digest = sha256 or hashlib.sha256(b"").hexdigest()
        size = size_bytes or 0
    else:
        digest = hashlib.sha256(content).hexdigest()
        size = len(content)
    connection.execute(
        files.insert().values(
            id=file_id,
            created_at=created_at or datetime.now(UTC),
            filename=filename,
            sha256=digest,
            size_bytes=size,
            content=content,
        )
    )
    return file_id


def upgrade():
    connection = op.get_bind()
    with billing_migration_schema(connection, op.get_context(), lock_timeout="1ms") as (
        schema,
        _,
    ):
        users_schema = payment_owner_schema(connection, schema, "user_id")
        companies_schema = payment_owner_schema(connection, schema, "company_id")
        artifacts_schema = schema
        files_schema = schema

        # The table is created before any foreign keys so both SQLite batch
        # rebuilds and PostgreSQL can reference it from the existing tables.
        op.create_table(
            "files",
            sa.Column("id", FILE_ID, nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("filename", sa.String(length=200), nullable=False),
            sa.Column("sha256", sa.String(length=64), nullable=False),
            sa.Column("size_bytes", sa.BigInteger(), nullable=False),
            sa.Column("content", sa.LargeBinary(), nullable=True),
            sa.PrimaryKeyConstraint("id", name=op.f("pk_files")),
            schema=files_schema,
        )
        files = file_table(files_schema)

        with op.batch_alter_table("users", schema=users_schema) as batch:
            batch.add_column(sa.Column("avatar_file_id", FILE_ID, nullable=True))
            batch.create_foreign_key(
                op.f("fk_users_avatar_file_id_files"),
                "files",
                ["avatar_file_id"],
                ["id"],
                referent_schema=files_schema,
                ondelete="SET NULL",
            )
            batch.create_index(op.f("ix_users_avatar_file_id"), ["avatar_file_id"], unique=False)

        with op.batch_alter_table("companies", schema=companies_schema) as batch:
            batch.add_column(sa.Column("avatar_file_id", FILE_ID, nullable=True))
            batch.add_column(sa.Column("background_file_id", FILE_ID, nullable=True))
            batch.create_foreign_key(
                op.f("fk_companies_avatar_file_id_files"),
                "files",
                ["avatar_file_id"],
                ["id"],
                referent_schema=files_schema,
                ondelete="SET NULL",
            )
            batch.create_foreign_key(
                op.f("fk_companies_background_file_id_files"),
                "files",
                ["background_file_id"],
                ["id"],
                referent_schema=files_schema,
                ondelete="SET NULL",
            )
            batch.create_index(
                op.f("ix_companies_avatar_file_id"), ["avatar_file_id"], unique=False
            )
            batch.create_index(
                op.f("ix_companies_background_file_id"),
                ["background_file_id"],
                unique=False,
            )

        with op.batch_alter_table("artifacts", schema=artifacts_schema) as batch:
            batch.add_column(sa.Column("file_id", FILE_ID, nullable=True))
            batch.create_foreign_key(
                op.f("fk_artifacts_file_id_files"),
                "files",
                ["file_id"],
                ["id"],
                referent_schema=files_schema,
            )
            batch.create_index(op.f("ix_artifacts_file_id"), ["file_id"], unique=True)

        users = sa.table(
            "users",
            sa.column("id", OWNER_ID),
            sa.column("created_at", sa.DateTime(timezone=True)),
            sa.column("avatar_data", sa.LargeBinary()),
            sa.column("avatar_file_id", FILE_ID),
            schema=users_schema,
        )
        companies = sa.table(
            "companies",
            sa.column("id", OWNER_ID),
            sa.column("created_at", sa.DateTime(timezone=True)),
            sa.column("avatar_data", sa.LargeBinary()),
            sa.column("background_data", sa.LargeBinary()),
            sa.column("avatar_file_id", FILE_ID),
            sa.column("background_file_id", FILE_ID),
            schema=companies_schema,
        )
        artifacts = sa.table(
            "artifacts",
            sa.column("id", OWNER_ID),
            sa.column("created_at", sa.DateTime(timezone=True)),
            sa.column("filename", sa.String(200)),
            sa.column("storage_key", sa.String(36)),
            sa.column("size_bytes", sa.BigInteger()),
            sa.column("sha256", sa.String(64)),
            sa.column("file_id", FILE_ID),
            schema=artifacts_schema,
        )

        for row in connection.execute(
            sa.select(users.c.id, users.c.created_at, users.c.avatar_data).where(
                users.c.avatar_data.is_not(None)
            )
        ).all():
            file_id = insert_file(connection, files, "avatar.webp", row.avatar_data, row.created_at)
            connection.execute(
                users.update().where(users.c.id == row.id).values(avatar_file_id=file_id)
            )

        for row in connection.execute(
            sa.select(
                companies.c.id,
                companies.c.created_at,
                companies.c.avatar_data,
                companies.c.background_data,
            ).where(
                sa.or_(
                    companies.c.avatar_data.is_not(None),
                    companies.c.background_data.is_not(None),
                )
            )
        ).all():
            avatar_file_id = (
                insert_file(
                    connection,
                    files,
                    "avatar.webp",
                    row.avatar_data,
                    row.created_at,
                )
                if row.avatar_data is not None
                else None
            )
            background_file_id = (
                insert_file(
                    connection,
                    files,
                    "background.webp",
                    row.background_data,
                    row.created_at,
                )
                if row.background_data is not None
                else None
            )
            connection.execute(
                companies.update()
                .where(companies.c.id == row.id)
                .values(
                    avatar_file_id=avatar_file_id,
                    background_file_id=background_file_id,
                )
            )

        # A missing legacy artifact remains a metadata row with NULL content.
        # The storage read then reports unavailable, matching the old 503 path.
        # Refuse a wrong or unmounted storage root unless the operator explicitly
        # accepts losing every referenced legacy file.
        root = storage_path()
        artifact_rows = connection.execute(
            sa.select(
                artifacts.c.id,
                artifacts.c.created_at,
                artifacts.c.filename,
                artifacts.c.storage_key,
                artifacts.c.sha256,
                artifacts.c.size_bytes,
            )
        ).all()
        if artifact_rows:
            found_any = root.is_dir() and any(
                row.storage_key and (root / row.storage_key).is_file() for row in artifact_rows
            )
            if not found_any and not missing_legacy_files_allowed():
                raise RuntimeError(
                    f"Legacy artifact directory {root} does not contain any "
                    "referenced files; set THRONG_STORAGE_PATH or "
                    "THRONG_ALLOW_MISSING_LEGACY_FILES=true explicitly"
                )
        for row in artifact_rows:
            path = root / row.storage_key if row.storage_key else None
            content = path.read_bytes() if path is not None and path.is_file() else None
            file_id = insert_file(
                connection,
                files,
                row.filename,
                content,
                row.created_at,
                sha256=row.sha256,
                size_bytes=row.size_bytes,
            )
            connection.execute(
                artifacts.update().where(artifacts.c.id == row.id).values(file_id=file_id)
            )

        with op.batch_alter_table("users", schema=users_schema) as batch:
            batch.drop_column("avatar_data")

        with op.batch_alter_table("companies", schema=companies_schema) as batch:
            batch.drop_column("avatar_data")
            batch.drop_column("background_data")

        with op.batch_alter_table("artifacts", schema=artifacts_schema) as batch:
            batch.alter_column("file_id", existing_type=FILE_ID, nullable=False)
            batch.drop_column("filename")
            batch.drop_column("storage_key")
            batch.drop_column("size_bytes")
            batch.drop_column("sha256")


def downgrade():
    connection = op.get_bind()
    with billing_migration_schema(connection, op.get_context(), lock_timeout="1ms") as (
        schema,
        _,
    ):
        users_schema = payment_owner_schema(connection, schema, "user_id")
        companies_schema = payment_owner_schema(connection, schema, "company_id")
        artifacts_schema = schema
        files_schema = schema
        files = file_table(files_schema)

        with op.batch_alter_table("users", schema=users_schema) as batch:
            batch.add_column(sa.Column("avatar_data", sa.LargeBinary(), nullable=True))

        with op.batch_alter_table("companies", schema=companies_schema) as batch:
            batch.add_column(sa.Column("avatar_data", sa.LargeBinary(), nullable=True))
            batch.add_column(sa.Column("background_data", sa.LargeBinary(), nullable=True))

        with op.batch_alter_table("artifacts", schema=artifacts_schema) as batch:
            batch.add_column(sa.Column("filename", sa.String(200), nullable=True))
            batch.add_column(sa.Column("storage_key", sa.String(36), nullable=True))
            batch.add_column(sa.Column("size_bytes", sa.BigInteger(), nullable=True))
            batch.add_column(sa.Column("sha256", sa.String(64), nullable=True))

        users = sa.table(
            "users",
            sa.column("id", OWNER_ID),
            sa.column("avatar_data", sa.LargeBinary()),
            sa.column("avatar_file_id", FILE_ID),
            schema=users_schema,
        )
        companies = sa.table(
            "companies",
            sa.column("id", OWNER_ID),
            sa.column("avatar_data", sa.LargeBinary()),
            sa.column("background_data", sa.LargeBinary()),
            sa.column("avatar_file_id", FILE_ID),
            sa.column("background_file_id", FILE_ID),
            schema=companies_schema,
        )
        artifacts = sa.table(
            "artifacts",
            sa.column("id", OWNER_ID),
            sa.column("filename", sa.String(200)),
            sa.column("storage_key", sa.String(36)),
            sa.column("size_bytes", sa.BigInteger()),
            sa.column("sha256", sa.String(64)),
            sa.column("file_id", FILE_ID),
            schema=artifacts_schema,
        )
        file_rows = {
            row.id: row
            for row in connection.execute(
                sa.select(
                    files.c.id,
                    files.c.filename,
                    files.c.sha256,
                    files.c.size_bytes,
                    files.c.content,
                )
            )
        }

        for row in connection.execute(sa.select(users.c.id, users.c.avatar_file_id)).all():
            file = file_rows.get(row.avatar_file_id)
            connection.execute(
                users.update()
                .where(users.c.id == row.id)
                .values(avatar_data=file.content if file is not None else None)
            )

        for row in connection.execute(
            sa.select(
                companies.c.id,
                companies.c.avatar_file_id,
                companies.c.background_file_id,
            )
        ).all():
            avatar = file_rows.get(row.avatar_file_id)
            background = file_rows.get(row.background_file_id)
            connection.execute(
                companies.update()
                .where(companies.c.id == row.id)
                .values(
                    avatar_data=avatar.content if avatar else None,
                    background_data=background.content if background else None,
                )
            )

        root = storage_path()
        root.mkdir(parents=True, exist_ok=True)
        for row in connection.execute(sa.select(artifacts.c.id, artifacts.c.file_id)).all():
            # The artifact -> files foreign key makes the row mandatory.
            file = file_rows[row.file_id]
            key = row.file_id
            if file.content is not None:
                (root / key).write_bytes(file.content)
            connection.execute(
                artifacts.update()
                .where(artifacts.c.id == row.id)
                .values(
                    filename=file.filename,
                    storage_key=key,
                    size_bytes=file.size_bytes,
                    sha256=file.sha256,
                )
            )

        with op.batch_alter_table("artifacts", schema=artifacts_schema) as batch:
            batch.drop_index(op.f("ix_artifacts_file_id"))
            batch.drop_constraint(op.f("fk_artifacts_file_id_files"), type_="foreignkey")
            batch.drop_column("file_id")
            batch.alter_column("filename", existing_type=sa.String(200), nullable=False)
            batch.alter_column("storage_key", existing_type=sa.String(36), nullable=False)
            batch.alter_column("size_bytes", existing_type=sa.BigInteger(), nullable=False)
            batch.alter_column("sha256", existing_type=sa.String(64), nullable=False)
            batch.create_unique_constraint(op.f("uq_artifacts_storage_key"), ["storage_key"])

        with op.batch_alter_table("companies", schema=companies_schema) as batch:
            batch.drop_index(op.f("ix_companies_background_file_id"))
            batch.drop_index(op.f("ix_companies_avatar_file_id"))
            batch.drop_constraint(op.f("fk_companies_background_file_id_files"), type_="foreignkey")
            batch.drop_constraint(op.f("fk_companies_avatar_file_id_files"), type_="foreignkey")
            batch.drop_column("background_file_id")
            batch.drop_column("avatar_file_id")

        with op.batch_alter_table("users", schema=users_schema) as batch:
            batch.drop_index(op.f("ix_users_avatar_file_id"))
            batch.drop_constraint(op.f("fk_users_avatar_file_id_files"), type_="foreignkey")
            batch.drop_column("avatar_file_id")

        op.drop_table("files", schema=files_schema)
