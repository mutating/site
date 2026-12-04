"""Contract tests for the centralized database-backed file storage."""

from hashlib import sha256
from pathlib import Path
from uuid import UUID, uuid4

import anyio
import pytest
from alembic import command
from sqlalchemy import event, func, inspect, select, text

from throng_api.artifacts import delete_owned_artifacts
from throng_api.cli import migration_config
from throng_api.file_storage import (
    FileMetadata,
    FileStorage,
    SqliteFileStorage,
    StoredFile,
)
from throng_api.models import Artifact, FileRecord, User

pytestmark = pytest.mark.anyio


async def test_file_storage_is_abstract():
    """The abstraction cannot be instantiated without a concrete storage backend.

    Why: callers should depend on the full CRUD contract rather than accidentally
    binding to a partial implementation.
    """
    with pytest.raises(TypeError):
        FileStorage()


async def test_create_reads_back_metadata_and_raw_blob(memory_database):
    """Created files round-trip all declared attributes and live in the main database.

    Why: the storage is the single source of truth for id, filename, bytes and
    checksum; keeping bytes in the same database must not change that contract.
    """
    content = b"\x00\xffbinary payload\n"
    async with memory_database.write() as session:
        storage = SqliteFileStorage(session)
        created = await storage.create("payload.bin", content)

        assert isinstance(created, StoredFile)
        assert isinstance(created, FileMetadata)
        UUID(created.id)
        assert created.filename == "payload.bin"
        assert created.content == content
        assert created.size_bytes == len(content)
        assert created.sha256 == sha256(content).hexdigest()

        stored = await storage.read(created.id)
        assert stored == created

        persisted = await session.scalar(
            select(FileRecord.content).where(FileRecord.id == created.id)
        )
        assert persisted == content


async def test_update_recomputes_hash_and_size_without_changing_identity(memory_database):
    """Updating bytes changes checksum and size but preserves the file id.

    Why: callers may replace an avatar in place; the file identity referenced by
    a profile must remain stable while integrity metadata tracks the new bytes.
    """
    async with memory_database.write() as session:
        storage = SqliteFileStorage(session)
        created = await storage.create("avatar.webp", b"old")
        updated = await storage.update(created.id, filename="new-avatar.webp", content=b"new bytes")

        assert updated.id == created.id
        assert updated.filename == "new-avatar.webp"
        assert updated.size_bytes == len(b"new bytes")
        assert updated.sha256 != created.sha256

        stored = await storage.read(created.id)
        assert stored is not None
        assert stored.content == b"new bytes"
        assert stored.sha256 == updated.sha256


async def test_update_filename_only_preserves_content_and_hash(memory_database):
    """A metadata-only update does not rewrite or rehash the stored bytes.

    Why: renaming an existing file must not accidentally corrupt its content.
    """
    async with memory_database.write() as session:
        storage = SqliteFileStorage(session)
        created = await storage.create("old.log", b"same bytes")
        updated = await storage.update(created.id, filename="new.log")

        assert updated.filename == "new.log"
        assert updated.size_bytes == created.size_bytes
        assert updated.sha256 == created.sha256
        assert (await storage.read(created.id)).content == b"same bytes"


async def test_update_missing_or_empty_change_is_rejected(memory_database):
    """Updating an unknown file or asking for no changes fails explicitly.

    Why: silent no-ops hide caller bugs, while a missing file must not create a
    phantom row.
    """
    async with memory_database.write() as session:
        storage = SqliteFileStorage(session)
        with pytest.raises(FileNotFoundError):
            await storage.update(str(uuid4()), content=b"missing")
        created = await storage.create("file.bin", b"bytes")
        with pytest.raises(ValueError):
            await storage.update(created.id)
        with pytest.raises(ValueError):
            await storage.update(created.id, filename="")


async def test_delete_removes_the_row_and_is_idempotent(memory_database):
    """Deletion removes the blob and reports whether a row existed.

    Why: cleanup paths need a deterministic result and must tolerate repeated
    deletion after a retry.
    """
    async with memory_database.write() as session:
        storage = SqliteFileStorage(session)
        created = await storage.create("delete-me.bin", b"bytes")

        assert await storage.delete(created.id) is True
        assert await storage.read(created.id) is None
        assert await storage.read_metadata(created.id) is None
        assert await storage.delete(created.id) is False


async def test_delete_many_removes_files_in_bounded_batches(memory_database, monkeypatch):
    """Bulk deletion deduplicates ids, ignores unknown ones and splits SQL batches.

    Why: owner cleanup must release many blobs without one statement per file and
    without building an unbounded SQL parameter list.
    """
    monkeypatch.setattr("throng_api.file_storage.DELETE_BATCH_SIZE", 2)
    statements = []

    def record_delete(connection, cursor, statement, parameters, context, executemany):
        if statement.startswith("DELETE FROM files"):
            statements.append(statement)

    engine = memory_database.engine.sync_engine
    event.listen(engine, "before_cursor_execute", record_delete)
    try:
        async with memory_database.write() as session:
            storage = SqliteFileStorage(session)
            files = [await storage.create(f"{index}.bin", bytes([index])) for index in range(5)]
            keep = await storage.create("keep.bin", b"keep")

            assert await storage.delete_many([]) == 0
            assert statements == []
            assert (
                await storage.delete_many(
                    [row.id for row in files] + [files[0].id, "not-a-uuid", str(uuid4())]
                )
                == 5
            )
            assert len(statements) == 3
            assert all(" IN (" in statement for statement in statements)
            for row in files:
                assert await storage.read_metadata(row.id) is None
            assert (await storage.read(keep.id)).content == b"keep"
    finally:
        event.remove(engine, "before_cursor_execute", record_delete)


async def test_owner_cleanup_uses_subqueries_instead_of_artifact_id_lists(memory_database):
    """Owner cleanup keeps artifact membership in SQL rather than parameter lists.

    Why: a long-lived owner can exceed a driver's limit for one IN (...) list;
    only the final file deletion may batch bound ids.
    """
    statements = []
    async with memory_database.write() as session:
        user = User(
            email="owner@example.com",
            password_hash="hash",
            first_name="Owner",
            last_name="Example",
        )
        session.add(user)
        await session.flush()
        storage = SqliteFileStorage(session)
        for index in range(3):
            file = await storage.create(f"{index}.bin", bytes([index]))
            session.add(Artifact(user_id=user.id, file_id=file.id))
        await session.flush()

        def record(connection, cursor, statement, parameters, context, executemany):
            statements.append(statement)

        engine = memory_database.engine.sync_engine
        event.listen(engine, "before_cursor_execute", record)
        try:
            await delete_owned_artifacts(session, user_id=user.id)
        finally:
            event.remove(engine, "before_cursor_execute", record)

        assert await session.scalar(select(func.count()).select_from(Artifact)) == 0
        assert await session.scalar(select(func.count()).select_from(FileRecord)) == 0

    scoped = [
        statement
        for statement in statements
        if any(
            table in statement
            for table in (
                "isolates",
                "ci_routes",
                "task_artifacts",
                "command_results",
                "agent_tasks",
                "artifacts",
            )
        )
    ]
    assert scoped
    for statement in scoped:
        if " IN (" in statement:
            assert "IN (SELECT" in statement


async def test_read_and_delete_tolerate_invalid_ids(memory_database):
    """Invalid UUID strings are treated as absent rather than leaking driver errors.

    Why: file ids may come from stale clients or corrupted links; lookup must
    return a normal not-found result.
    """
    async with memory_database.write() as session:
        storage = SqliteFileStorage(session)
        assert await storage.read("not-a-uuid") is None
        assert await storage.read_metadata("not-a-uuid") is None
        assert await storage.delete("not-a-uuid") is False
        assert await storage.read_metadata_many(["not-a-uuid", str(uuid4())]) == {}
        assert await storage.read_metadata_many([]) == {}


async def test_list_and_bulk_metadata_are_paginated_and_content_free(memory_database):
    """Collection reads return metadata in stable id order without loading blobs.

    Why: artifact lists must stay bounded and must not materialize large BLOBs
    just to display filenames and checksums.
    """
    async with memory_database.write() as session:
        storage = SqliteFileStorage(session)
        created = [await storage.create(f"{index}.bin", bytes([index]) * 3) for index in range(3)]

        page = await storage.list(limit=2, offset=1)
        assert [row.id for row in page] == sorted(row.id for row in created)[1:3]
        assert all(isinstance(row, FileMetadata) and not hasattr(row, "content") for row in page)

        metadata = await storage.read_metadata_many([created[0].id, created[2].id])
        assert set(metadata) == {created[0].id, created[2].id}
        assert metadata[created[0].id].filename == "0.bin"

        with pytest.raises(ValueError):
            await storage.list(limit=-1)
        with pytest.raises(ValueError):
            await storage.list(offset=-1)


async def test_empty_and_identical_files_get_distinct_ids(memory_database):
    """Empty payloads are valid and identical payloads are not silently deduplicated.

    Why: each upload is an independent resource; replacing/deleting one must not
    affect another.
    """
    async with memory_database.write() as session:
        storage = SqliteFileStorage(session)
        first = await storage.create("empty.bin", b"")
        second = await storage.create("empty-copy.bin", b"")
        same = await storage.create("same.bin", b"same")
        other = await storage.create("same-copy.bin", b"same")

        assert first.id != second.id and same.id != other.id
        assert first.size_bytes == 0
        assert first.sha256 == "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
        assert same.sha256 == other.sha256


@pytest.mark.parametrize("filename", ["", "x" * 201, "bad\x00name"])
async def test_invalid_original_filenames_are_rejected(memory_database, filename):
    """Invalid names fail before a row is inserted.

    Why: storage is the common boundary for avatars and artifacts, so it must
    enforce the portable filename limit even when callers forget validation.
    """
    async with memory_database.write() as session:
        storage = SqliteFileStorage(session)
        with pytest.raises(ValueError):
            await storage.create(filename, b"bytes")


async def test_non_bytes_content_is_rejected(memory_database):
    """Mutable or text payloads cannot be stored under a bytes checksum contract.

    Why: accepting a bytearray or string would make the hash and persisted value
    depend on implicit coercion, which is unsafe for binary artifacts.
    """
    async with memory_database.write() as session:
        storage = SqliteFileStorage(session)
        with pytest.raises(TypeError):
            await storage.create("payload.bin", bytearray(b"mutable"))
        created = await storage.create("payload.bin", b"immutable")
        with pytest.raises(TypeError):
            await storage.update(created.id, content="text")


async def test_read_returns_none_for_legacy_row_without_content(memory_database):
    """A metadata-only legacy row is missing for reads but still visible to metadata queries.

    Why: migration 0034 must preserve the old 503/404 behavior for artifacts
    whose bytes were already unavailable before the move into SQLite.
    """
    async with memory_database.write() as session:
        row = FileRecord(filename="missing.bin", sha256="a" * 64, size_bytes=10, content=None)
        session.add(row)
        await session.flush()
        storage = SqliteFileStorage(session)
        assert await storage.read(row.id) is None
        metadata = await storage.read_metadata(row.id)
        assert metadata is not None and metadata.size_bytes == 10
        assert metadata.has_content is False
        bulk = await storage.read_metadata_many([row.id])
        assert bulk[row.id].has_content is False
        renamed = await storage.update(row.id, filename="renamed-missing.bin")
        assert renamed.has_content is False
        assert await storage.delete(row.id) is True


async def test_file_rows_participate_in_the_caller_transaction(memory_database):
    """A rolled-back caller transaction leaves no file row behind.

    Why: file metadata and bytes must be atomic with the domain row that refers
    to them, otherwise a failed avatar/artifact write creates orphans.
    """

    class Rollback(Exception):
        pass

    with pytest.raises(Rollback):
        async with memory_database.write() as session:
            storage = SqliteFileStorage(session)
            await storage.create("rollback.bin", b"bytes")
            raise Rollback

    async with memory_database.read() as session:
        assert await session.scalar(select(FileRecord.id)) is None


async def test_alembic_env_falls_back_to_settings_storage_path(
    alembic_config, settings, monkeypatch
):
    """Direct alembic runs pick the legacy path from Settings/.env, not only shell env.

    Why: the documented `alembic upgrade head` path must import artifacts from
    the configured directory even when the caller did not pass a custom Config.
    """
    monkeypatch.setenv("THRONG_STORAGE_PATH", str(settings.storage_path))
    alembic_config.set_main_option("throng_storage_path", "")
    await anyio.to_thread.run_sync(command.check, alembic_config)
    assert alembic_config.get_main_option("throng_storage_path") == str(settings.storage_path)


async def test_migration_config_carries_the_legacy_missing_file_flag(settings):
    """A CLI migration passes the Settings flag into Alembic.

    Why: migration 0034 must see the operator's opt-in even when it came from
    .env rather than the process environment.
    """
    configured = settings.model_copy(update={"allow_missing_legacy_files": True})
    assert (
        migration_config(configured).get_main_option("throng_allow_missing_legacy_files") == "true"
    )


def test_migration_config_reads_the_flag_from_an_env_file(tmp_path):
    """A .env-only setting reaches the Alembic option, not just os.environ.

    Why: local migration instructions point at .env, whose values are loaded by
    Settings and are not present in the process environment.
    """
    from throng_api.config import Settings

    env_file = tmp_path / ".env"
    env_file.write_text("THRONG_ALLOW_MISSING_LEGACY_FILES=true\n")
    configured = Settings(_env_file=env_file)
    assert (
        migration_config(configured).get_main_option("throng_allow_missing_legacy_files") == "true"
    )


async def test_alembic_env_carries_the_missing_legacy_flag(alembic_config, monkeypatch):
    """Direct alembic runs derive the flag from Settings, not only os.environ.

    Why: .env-backed deployments must be able to opt into metadata-only legacy
    artifacts without exporting the variable in the shell.
    """
    monkeypatch.setenv("THRONG_ALLOW_MISSING_LEGACY_FILES", "true")
    alembic_config.set_main_option("throng_allow_missing_legacy_files", "")
    await anyio.to_thread.run_sync(command.check, alembic_config)
    assert alembic_config.get_main_option("throng_allow_missing_legacy_files") == "true"


async def test_alembic_env_reads_the_missing_legacy_flag_from_dotenv(
    alembic_config, tmp_path, monkeypatch
):
    """Direct alembic runs read the opt-in from a .env in the working directory.

    Why: local migration instructions rely on .env, which does not populate
    os.environ; env.py must build Settings from it.
    """
    monkeypatch.delenv("THRONG_ALLOW_MISSING_LEGACY_FILES", raising=False)
    (tmp_path / ".env").write_text("THRONG_ALLOW_MISSING_LEGACY_FILES=true\n")
    monkeypatch.chdir(tmp_path)
    alembic_config.set_main_option("throng_allow_missing_legacy_files", "")
    await anyio.to_thread.run_sync(command.check, alembic_config)
    assert alembic_config.get_main_option("throng_allow_missing_legacy_files") == "true"


async def test_alembic_env_reads_database_url_and_storage_path_from_dotenv(
    alembic_config, settings, tmp_path, monkeypatch
):
    """Direct alembic runs take URL and legacy path from .env, not only os.environ.

    Why: a local upgrade pointed at the wrong database or artifact directory can
    migrate the wrong data; env.py must build full Settings from .env.
    """
    monkeypatch.delenv("THRONG_DATABASE_URL", raising=False)
    monkeypatch.delenv("THRONG_STORAGE_PATH", raising=False)
    storage = tmp_path / "legacy-artifacts"
    (tmp_path / ".env").write_text(
        f"THRONG_DATABASE_URL={settings.database_url}\nTHRONG_STORAGE_PATH={storage}\n"
    )
    monkeypatch.chdir(tmp_path)
    alembic_config.set_main_option("sqlalchemy.url", "")
    alembic_config.set_main_option("throng_storage_path", "")
    await anyio.to_thread.run_sync(command.check, alembic_config)
    assert alembic_config.get_main_option("sqlalchemy.url") == settings.database_url.replace(
        "%", "%%"
    )
    assert alembic_config.get_main_option("throng_storage_path") == str(storage)


async def test_failed_file_migration_rolls_back_and_can_retry(
    migration_database, alembic_config, settings, monkeypatch
):
    """A failure after 0034 starts leaves no half-created schema and can be retried.

    Why: SQLite's legacy DDL behavior is not transactional by default; the
    migration must open an immediate transaction so files/_alembic_tmp tables
    do not survive a failed run.
    """
    await anyio.to_thread.run_sync(command.downgrade, alembic_config, "0033")
    user_id = uuid4()
    artifact_id = uuid4()
    storage_key = uuid4().hex
    content = b"retry me"
    settings.storage_path.mkdir(parents=True, exist_ok=True)
    (settings.storage_path / storage_key).write_bytes(content)
    async with migration_database.engine.begin() as connection:
        await connection.execute(
            text(
                "INSERT INTO users "
                "(id, created_at, email, password_hash, first_name, last_name, name_search) "
                "VALUES (:id, CURRENT_TIMESTAMP, 'retry@example.com', 'hash', '', '', '')"
            ),
            {"id": str(user_id)},
        )
        await connection.execute(
            text(
                "INSERT INTO artifacts "
                "(id, created_at, filename, storage_key, size_bytes, sha256, user_id, company_id) "
                "VALUES (:id, CURRENT_TIMESTAMP, 'state.tar', :key, :size, :sha, :user, NULL)"
            ),
            {
                "id": str(artifact_id),
                "key": storage_key,
                "size": len(content),
                "sha": sha256(content).hexdigest(),
                "user": str(user_id),
            },
        )

    original = Path.read_bytes

    def fail_read(_path):
        raise OSError("simulated artifact read failure")

    monkeypatch.setattr(Path, "read_bytes", fail_read)
    try:
        with pytest.raises(OSError):
            await anyio.to_thread.run_sync(command.upgrade, alembic_config, "head")
    finally:
        monkeypatch.setattr(Path, "read_bytes", original)

    async with migration_database.engine.connect() as connection:
        assert await connection.scalar(text("SELECT version_num FROM alembic_version")) == "0033"
        tables = await connection.run_sync(lambda sync: set(inspect(sync).get_table_names()))
        assert "files" not in tables
        assert "_alembic_tmp_users" not in tables

    await anyio.to_thread.run_sync(command.upgrade, alembic_config, "head")
    async with migration_database.engine.connect() as connection:
        file_id = await connection.scalar(
            text("SELECT file_id FROM artifacts WHERE id = :id"), {"id": str(artifact_id)}
        )
        assert (
            await connection.scalar(
                text("SELECT content FROM files WHERE id = :id"), {"id": file_id}
            )
            == content
        )


@pytest.mark.parametrize("root_state", ["missing", "empty", "wrong-file"])
async def test_file_migration_refuses_to_null_all_artifacts_from_a_wrong_storage_root(
    migration_database, alembic_config, settings, root_state
):
    """0034 fails closed when no referenced legacy file exists under the root.

    Why: an unmounted, empty or unrelated storage path must not silently turn
    every artifact into a metadata-only 503 row.
    """
    await anyio.to_thread.run_sync(command.downgrade, alembic_config, "0033")
    user_id, artifact_id = uuid4(), uuid4()
    storage_key = uuid4().hex
    root = settings.storage_path.parent / f"missing-{uuid4().hex}"
    if root_state == "empty":
        root.mkdir(parents=True)
    elif root_state == "wrong-file":
        root.mkdir(parents=True)
        (root / "unrelated.txt").write_text("not an artifact")
    alembic_config.set_main_option("throng_storage_path", str(root))
    alembic_config.set_main_option("throng_allow_missing_legacy_files", "false")
    async with migration_database.engine.begin() as connection:
        await connection.execute(
            text(
                "INSERT INTO users "
                "(id, created_at, email, password_hash, first_name, last_name, name_search) "
                "VALUES (:id, CURRENT_TIMESTAMP, 'missing-root@example.com', 'hash', '', '', '')"
            ),
            {"id": str(user_id)},
        )
        await connection.execute(
            text(
                "INSERT INTO artifacts "
                "(id, created_at, filename, storage_key, size_bytes, sha256, user_id, company_id) "
                "VALUES (:id, CURRENT_TIMESTAMP, 'state.tar', :key, 13, :sha, :user, NULL)"
            ),
            {
                "id": str(artifact_id),
                "key": storage_key,
                "sha": sha256(b"missing bytes").hexdigest(),
                "user": str(user_id),
            },
        )

    with pytest.raises(RuntimeError, match="Legacy artifact directory"):
        await anyio.to_thread.run_sync(command.upgrade, alembic_config, "head")

    async with migration_database.engine.connect() as connection:
        assert await connection.scalar(text("SELECT version_num FROM alembic_version")) == "0033"
        assert (
            await connection.scalar(
                text("SELECT storage_key FROM artifacts WHERE id = :id"),
                {"id": str(artifact_id)},
            )
            == storage_key
        )
        tables = await connection.run_sync(lambda sync: set(inspect(sync).get_table_names()))
        assert "files" not in tables


async def test_file_migration_allows_missing_files_with_explicit_operator_flag(
    migration_database, alembic_config, settings
):
    """An explicit flag preserves the documented metadata-only migration path.

    Why: an operator may know the legacy files were already deleted; that decision
    must be recorded instead of inferred from an empty directory.
    """
    await anyio.to_thread.run_sync(command.downgrade, alembic_config, "0033")
    user_id, artifact_id = uuid4(), uuid4()
    storage_key = uuid4().hex
    root = settings.storage_path.parent / f"missing-{uuid4().hex}"
    alembic_config.set_main_option("throng_storage_path", str(root))
    alembic_config.set_main_option("throng_allow_missing_legacy_files", "true")
    async with migration_database.engine.begin() as connection:
        await connection.execute(
            text(
                "INSERT INTO users "
                "(id, created_at, email, password_hash, first_name, last_name, name_search) "
                "VALUES (:id, CURRENT_TIMESTAMP, 'allowed-missing@example.com', 'hash', '', '', '')"
            ),
            {"id": str(user_id)},
        )
        await connection.execute(
            text(
                "INSERT INTO artifacts "
                "(id, created_at, filename, storage_key, size_bytes, sha256, user_id, company_id) "
                "VALUES (:id, CURRENT_TIMESTAMP, 'state.tar', :key, 13, :sha, :user, NULL)"
            ),
            {
                "id": str(artifact_id),
                "key": storage_key,
                "sha": sha256(b"missing bytes").hexdigest(),
                "user": str(user_id),
            },
        )

    await anyio.to_thread.run_sync(command.upgrade, alembic_config, "head")
    async with migration_database.engine.connect() as connection:
        file_id = await connection.scalar(
            text("SELECT file_id FROM artifacts WHERE id = :id"), {"id": str(artifact_id)}
        )
        assert (
            await connection.scalar(
                text("SELECT content FROM files WHERE id = :id"), {"id": file_id}
            )
            is None
        )


async def test_migration_moves_existing_avatars_backgrounds_and_artifacts_into_files(
    migration_database, alembic_config, settings
):
    """Upgrade 0034 imports old BLOB images and disk artifacts and downgrade reverses it.

    Why: the abstraction replaces existing storage rather than only new writes;
    operators must not lose profile images or command inputs while crossing the
    schema boundary.
    """
    await anyio.to_thread.run_sync(command.downgrade, alembic_config, "0033")
    dialect = migration_database.engine.dialect.name
    user_id = uuid4()
    company_id = uuid4()
    avatar_only_id = uuid4()
    background_only_id = uuid4()
    empty_company_id = uuid4()
    artifact_id = uuid4()
    missing_artifact_id = uuid4()
    missing_sha = sha256(b"missing legacy bytes").hexdigest()

    def database_id(value):
        # SQLite deliberately receives a braced uppercase spelling here: the
        # legacy schema accepted several physical keys and migration must keep them.
        return f"{{{str(value).upper()}}}" if dialect == "sqlite" else str(value)

    storage_key = uuid4().hex
    avatar = b"legacy avatar"
    background = b"legacy background"
    artifact = b"legacy initial state"
    settings.storage_path.mkdir(parents=True, exist_ok=True)
    (settings.storage_path / storage_key).write_bytes(artifact)

    async with migration_database.engine.begin() as connection:
        await connection.execute(
            text(
                "INSERT INTO users "
                "(id, created_at, email, password_hash, first_name, last_name, "
                "name_search, avatar_data, avatar_version) "
                "VALUES (:id, CURRENT_TIMESTAMP, 'legacy@example.com', 'hash', '', '', '', "
                ":avatar, :version)"
            ),
            {"id": database_id(user_id), "avatar": avatar, "version": sha256(avatar).hexdigest()},
        )
        await connection.execute(
            text(
                "INSERT INTO companies "
                "(id, created_at, name, name_search, name_key, created_by_user_id, "
                "avatar_data, background_data, avatar_version, background_version) "
                "VALUES (:id, CURRENT_TIMESTAMP, 'Legacy', '', '', :user, :avatar, "
                ":background, :avatar_version, :background_version)"
            ),
            {
                "id": database_id(company_id),
                "user": database_id(user_id),
                "avatar": avatar,
                "background": background,
                "avatar_version": sha256(avatar).hexdigest(),
                "background_version": sha256(background).hexdigest(),
            },
        )
        for identifier, name, avatar_data, background_data in (
            (avatar_only_id, "Avatar only", avatar, None),
            (background_only_id, "Background only", None, background),
            (empty_company_id, "No images", None, None),
        ):
            await connection.execute(
                text(
                    "INSERT INTO companies "
                    "(id, created_at, name, name_search, name_key, created_by_user_id, "
                    "avatar_data, background_data, avatar_version, background_version) "
                    "VALUES (:id, CURRENT_TIMESTAMP, :name, '', '', :user, :avatar, "
                    ":background, NULL, NULL)"
                ),
                {
                    "id": database_id(identifier),
                    "name": name,
                    "user": database_id(user_id),
                    "avatar": avatar_data,
                    "background": background_data,
                },
            )
        await connection.execute(
            text(
                "INSERT INTO artifacts "
                "(id, created_at, filename, storage_key, size_bytes, sha256, user_id, company_id) "
                "VALUES (:id, CURRENT_TIMESTAMP, 'state.tar', :key, :size, :sha, :user, NULL)"
            ),
            {
                "id": database_id(artifact_id),
                "key": storage_key,
                "size": len(artifact),
                "sha": sha256(artifact).hexdigest(),
                "user": database_id(user_id),
            },
        )
        await connection.execute(
            text(
                "INSERT INTO artifacts "
                "(id, created_at, filename, storage_key, size_bytes, sha256, user_id, company_id) "
                "VALUES (:id, CURRENT_TIMESTAMP, 'missing.tar', :key, 20, :sha, :user, NULL)"
            ),
            {
                "id": database_id(missing_artifact_id),
                "key": uuid4().hex,
                "sha": missing_sha,
                "user": database_id(user_id),
            },
        )

    await anyio.to_thread.run_sync(command.upgrade, alembic_config, "head")

    async with migration_database.engine.connect() as connection:
        user_avatar_id = await connection.scalar(
            text("SELECT avatar_file_id FROM users WHERE id = :id"), {"id": database_id(user_id)}
        )
        company_files = (
            await connection.execute(
                text("SELECT avatar_file_id, background_file_id FROM companies WHERE id = :id"),
                {"id": database_id(company_id)},
            )
        ).one()
        partial_companies = {}
        for identifier in (avatar_only_id, background_only_id, empty_company_id):
            partial_companies[identifier] = (
                await connection.execute(
                    text("SELECT avatar_file_id, background_file_id FROM companies WHERE id = :id"),
                    {"id": database_id(identifier)},
                )
            ).one()
        artifact_file = await connection.scalar(
            text("SELECT file_id FROM artifacts WHERE id = :id"), {"id": database_id(artifact_id)}
        )
        missing_file = await connection.scalar(
            text("SELECT file_id FROM artifacts WHERE id = :id"),
            {"id": database_id(missing_artifact_id)},
        )

        async def content(file_id):
            return await connection.scalar(
                text("SELECT content FROM files WHERE id = :id"), {"id": file_id}
            )

        assert user_avatar_id and company_files.avatar_file_id
        assert company_files.avatar_file_id != company_files.background_file_id
        assert user_avatar_id != company_files.avatar_file_id
        assert await content(user_avatar_id) == avatar
        assert await content(company_files.avatar_file_id) == avatar
        assert await content(company_files.background_file_id) == background
        avatar_only = partial_companies[avatar_only_id]
        assert avatar_only.avatar_file_id and avatar_only.background_file_id is None
        assert await content(avatar_only.avatar_file_id) == avatar
        background_only = partial_companies[background_only_id]
        assert background_only.avatar_file_id is None and background_only.background_file_id
        assert await content(background_only.background_file_id) == background
        empty_company = partial_companies[empty_company_id]
        assert empty_company.avatar_file_id is None
        assert empty_company.background_file_id is None
        assert await content(artifact_file) == artifact
        assert await content(missing_file) is None
        assert (
            await connection.scalar(
                text("SELECT sha256 FROM files WHERE id = :id"), {"id": missing_file}
            )
            == missing_sha
        )
        columns = await connection.run_sync(
            lambda sync: {column["name"] for column in inspect(sync).get_columns("users")}
        )
        assert "avatar_data" not in columns

    # The original disk file must not satisfy the downgrade assertion by
    # accident; downgrade writes the restored artifact under its stored key.
    (settings.storage_path / storage_key).unlink()
    await anyio.to_thread.run_sync(command.downgrade, alembic_config, "0033")
    async with migration_database.engine.connect() as connection:
        assert (
            await connection.scalar(
                text("SELECT avatar_data FROM users WHERE id = :id"), {"id": database_id(user_id)}
            )
            == avatar
        )
        assert (
            await connection.scalar(
                text("SELECT background_data FROM companies WHERE id = :id"),
                {"id": database_id(company_id)},
            )
            == background
        )
        restored = (
            await connection.execute(
                text(
                    "SELECT filename, storage_key, size_bytes, sha256 FROM artifacts WHERE id = :id"
                ),
                {"id": database_id(artifact_id)},
            )
        ).one()
        assert restored.filename == "state.tar"
        assert restored.storage_key != storage_key
        assert restored.size_bytes == len(artifact)
        assert restored.sha256 == sha256(artifact).hexdigest()
        assert (settings.storage_path / restored.storage_key).read_bytes() == artifact
