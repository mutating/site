"""End-to-end coverage for moving every API file into the primary database."""

import io
from datetime import UTC, datetime
from hashlib import sha256

import pytest
from PIL import Image
from sqlalchemy import func, select, text, update

from throng_api.file_storage import DELETE_BATCH_SIZE, SqliteFileStorage
from throng_api.models import Artifact, CIRoute, Company, FileRecord, Isolate, User

pytestmark = pytest.mark.anyio


def png_bytes(size=(40, 20), color="pink"):
    """Build a real PNG so upload paths exercise image normalization."""
    payload = io.BytesIO()
    Image.new("RGB", size, color=color).save(payload, format="PNG")
    return payload.getvalue()


def assert_no_disk_files(settings):
    """Assert the configured legacy artifact directory never receives file bytes."""
    assert not settings.storage_path.exists() or list(settings.storage_path.iterdir()) == []


async def test_user_avatar_round_trips_through_the_file_table(api, app, settings):
    """A user avatar is normalized once and stored as a database file row.

    Why: avatars must use the same centralized storage contract as artifacts,
    while the public profile still exposes only the opaque version.
    """
    me = (await api.get("/v1/users/me")).json()
    original = png_bytes()
    response = await api.put("/v1/users/me/avatar", content=original)
    assert response.status_code == 200, response.text
    version = response.json()["avatar_version"]
    assert version and "avatar_file_id" not in response.json()

    async with app.state.db.read() as session:
        user = await session.get(User, me["id"])
        assert user.avatar_file_id is not None
        row = (
            await session.execute(
                select(
                    FileRecord.id, FileRecord.filename, FileRecord.sha256, FileRecord.content
                ).where(FileRecord.id == user.avatar_file_id)
            )
        ).one()
        assert row.filename == "avatar.webp"
        assert row.sha256 == version
        assert row.content.startswith(b"RIFF") and b"WEBP" in row.content
        assert len(row.content) > 0

    image = await api.get("/v1/users/me/avatar")
    assert image.status_code == 200 and image.headers["content-type"] == "image/webp"
    assert image.content.startswith(b"RIFF")
    assert_no_disk_files(settings)


async def test_deleting_absent_images_is_an_idempotent_noop(api, company, app):
    """Deleting an avatar or company image before upload performs no file work.

    Why: delete endpoints are safe to retry and must not create zero-byte files.
    """
    assert (await api.delete("/v1/users/me/avatar")).status_code == 204
    path = f"/v1/companies/{company['id']}/images"
    assert (await api.delete(f"{path}/avatar")).status_code == 200
    assert (await api.delete(f"{path}/background")).status_code == 200
    async with app.state.db.read() as session:
        assert await session.scalar(select(func.count()).select_from(FileRecord)) == 0


async def test_user_avatar_replacement_and_deletion_manage_the_same_file_row(api, app, settings):
    """Replacing and deleting an avatar keeps the file table in sync.

    Why: stale rows would consume storage forever, while changing the file id on
    every edit would make cleanup harder to reason about.
    """
    me = (await api.get("/v1/users/me")).json()
    assert (await api.put("/v1/users/me/avatar", content=png_bytes())).status_code == 200
    async with app.state.db.read() as session:
        first_id = (await session.get(User, me["id"])).avatar_file_id
        first_content = await session.scalar(
            select(FileRecord.content).where(FileRecord.id == first_id)
        )
    assert first_id is not None

    second = await api.put("/v1/users/me/avatar", content=png_bytes(color="blue"))
    assert second.status_code == 200
    async with app.state.db.read() as session:
        second_id = (await session.get(User, me["id"])).avatar_file_id
        assert second_id == first_id
        content = await session.scalar(select(FileRecord.content).where(FileRecord.id == second_id))
        assert content.startswith(b"RIFF")
        assert content != first_content
        assert (
            await session.scalar(select(FileRecord.sha256).where(FileRecord.id == second_id))
            == second.json()["avatar_version"]
        )
    assert_no_disk_files(settings)

    assert (await api.delete("/v1/users/me/avatar")).status_code == 204
    async with app.state.db.read() as session:
        assert await session.scalar(select(func.count()).select_from(FileRecord)) == 0
    assert (await api.get("/v1/users/me/avatar")).status_code == 404


async def test_isolate_creation_rejects_state_with_missing_content(
    api, artifact, isolate_payload, app
):
    """A legacy state artifact with NULL content cannot create an isolate.

    Why: the agent would fail after allocation, wasting a computer and quota;
    the API must reject an unusable initial state before creating the row.
    """
    async with app.state.db.read() as session:
        row = await session.get(Artifact, artifact["id"])
        file_id = row.file_id
    async with app.state.db.write() as session:
        await session.execute(
            update(FileRecord).where(FileRecord.id == file_id).values(content=None)
        )
    response = await api.post(
        "/v1/isolates/test-managed",
        headers={"Idempotency-Key": "null-state-content"},
        json=isolate_payload,
    )
    assert response.status_code == 503


async def test_isolate_creation_reports_unavailable_when_state_metadata_is_missing(
    api, isolate_payload, monkeypatch
):
    """A missing state-file row cannot be treated as a zero-byte isolate input.

    Why: the size and ownership checks depend on file metadata; a damaged row
    must fail as storage unavailable instead of creating an invalid isolate.
    """
    from throng_api.file_storage import SqliteFileStorage

    async def missing(_storage, _file_id):
        return None

    monkeypatch.setattr(SqliteFileStorage, "read_metadata", missing)
    response = await api.post(
        "/v1/isolates/test-managed",
        headers={"Idempotency-Key": "missing-state-file"},
        json=isolate_payload,
    )
    assert response.status_code == 503


async def test_company_avatar_and_background_are_independent_database_files(
    api, company, app, settings
):
    """Organization image slots point at distinct file rows and delete only their own row.

    Why: replacing a background must never remove the organization avatar, and
    both image slots must use the centralized storage.
    """
    path = f"/v1/companies/{company['id']}"
    avatar = await api.put(f"{path}/images/avatar", content=png_bytes())
    background = await api.put(f"{path}/images/background", content=png_bytes((2000, 1000)))
    assert avatar.status_code == background.status_code == 200
    avatar_version = avatar.json()["avatar_version"]
    background_version = background.json()["background_version"]
    for payload in (avatar.json(), background.json()):
        assert "avatar_file_id" not in payload and "background_file_id" not in payload

    async with app.state.db.read() as session:
        row = (
            await session.execute(
                select(Company.avatar_file_id, Company.background_file_id).where(
                    Company.id == company["id"]
                )
            )
        ).one()
        assert row.avatar_file_id and row.background_file_id
        assert row.avatar_file_id != row.background_file_id
        assert (
            await session.scalar(
                select(FileRecord.sha256).where(FileRecord.id == row.avatar_file_id)
            )
            == avatar_version
        )
        assert (
            await session.scalar(
                select(FileRecord.sha256).where(FileRecord.id == row.background_file_id)
            )
            == background_version
        )

    removed = await api.delete(f"{path}/images/background")
    assert removed.status_code == 200 and removed.json()["background_version"] is None
    async with app.state.db.read() as session:
        remaining_id = await session.scalar(select(FileRecord.id))
        avatar_file_id = await session.scalar(
            select(Company.avatar_file_id).where(Company.id == company["id"])
        )
        assert remaining_id == avatar_file_id
        assert await session.scalar(select(func.count()).select_from(FileRecord)) == 1
    assert (await api.get(f"{path}/images/avatar")).status_code == 200
    assert_no_disk_files(settings)


async def test_member_avatar_reads_the_owner_file_row(api, app, company, membership, other_api):
    """Membership avatar reads use the same file record as the profile image.

    Why: organization members must see the current avatar without a second copy
    of the image being stored for the membership.
    """
    assert (
        await other_api.put("/v1/users/me/avatar", content=png_bytes(color="green"))
    ).status_code == 200
    response = await api.get(f"/v1/memberships/{membership['id']}/avatar")
    assert response.status_code == 200
    assert response.content.startswith(b"RIFF")
    assert response.headers["content-type"] == "image/webp"


async def test_artifact_upload_and_download_use_the_database_blob(api, app, settings):
    """Uploaded artifacts and their bytes are available from the main database only.

    Why: command inputs and results must no longer depend on an external
    directory that can diverge from the transaction.
    """
    content = b"\x00artifact bytes\xff"
    response = await api.post("/v1/artifacts", content=content)
    assert response.status_code == 201, response.text
    artifact = response.json()
    assert artifact["sha256"] == sha256(content).hexdigest()
    assert artifact["size_bytes"] == len(content)

    async with app.state.db.read() as session:
        row = await session.get(Artifact, artifact["id"])
        assert row is not None
        assert (
            await session.scalar(select(FileRecord.content).where(FileRecord.id == row.file_id))
            == content
        )
    assert_no_disk_files(settings)

    downloaded = await api.get(f"/v1/artifacts/{artifact['id']}/content")
    assert downloaded.status_code == 200 and downloaded.content == content
    assert downloaded.headers["x-content-sha256"] == artifact["sha256"]
    assert "state.tar" in downloaded.headers["content-disposition"]


async def test_command_output_artifact_is_stored_in_the_database(
    api, agent_api, run_task, app, settings
):
    """A command-result attachment is persisted as a database BLOB.

    Why: stdout/stderr attachments are the main command-run artifact path and
    must participate in the same transaction and cleanup rules as other files.
    """
    content = b"worker output\n" * 32
    response = await agent_api.put(
        f"/agent/v1/tasks/{run_task['id']}/artifacts/stdout", content=content
    )
    assert response.status_code == 200, response.text
    artifact = response.json()

    async with app.state.db.read() as session:
        artifact_row = await session.get(Artifact, artifact["id"])
        file_row = (
            await session.execute(
                select(FileRecord.sha256, FileRecord.content).where(
                    FileRecord.id == artifact_row.file_id
                )
            )
        ).one()
        assert file_row.content == content
        assert file_row.sha256 == artifact["sha256"]
    assert_no_disk_files(settings)

    downloaded = await api.get(f"/v1/artifacts/{artifact['id']}/content")
    assert downloaded.status_code == 200 and downloaded.content == content


async def test_ambiguous_legacy_artifact_spellings_are_not_deleted_arbitrarily(api, artifact, app):
    """Two physical artifact rows with one canonical UUID are an explicit conflict.

    Why: deleting both would cross owner boundaries and orphan another file.
    """
    if app.state.db.engine.dialect.name != "sqlite":
        pytest.skip("distinct physical UUID spellings are a SQLite legacy case")
    second = await api.post(
        "/v1/artifacts", params={"filename": "second.tar"}, content=b"second state"
    )
    assert second.status_code == 201, second.text
    async with app.state.db.write() as session:
        await session.execute(
            text("UPDATE artifacts SET id = :legacy WHERE id = :stored"),
            {
                "legacy": "{" + artifact["id"].upper() + "}",
                "stored": second.json()["id"].replace("-", "").lower(),
            },
        )
    response = await api.delete(f"/v1/artifacts/{artifact['id']}")
    assert response.status_code == 409, response.text
    listed = await api.get("/v1/artifacts")
    assert len(listed.json()) == 2


async def test_legacy_spelled_artifact_id_remains_addressable(api, artifact, app):
    """An artifact stored with a legacy UUID spelling can still be read and deleted.

    Why: owner cleanup handles it, but individual download/delete must too.
    """
    if app.state.db.engine.dialect.name != "sqlite":
        pytest.skip("distinct physical UUID spellings are a SQLite legacy case")
    legacy = "{" + artifact["id"].upper() + "}"
    async with app.state.db.write() as session:
        await session.execute(
            text("UPDATE artifacts SET id = :legacy WHERE id = :stored"),
            {
                "legacy": legacy,
                "stored": artifact["id"].replace("-", "").lower(),
            },
        )
    listed = await api.get("/v1/artifacts")
    assert any(row["id"] == artifact["id"] for row in listed.json())
    assert (await api.get(f"/v1/artifacts/{artifact['id']}")).status_code == 200
    content = await api.get(f"/v1/artifacts/{artifact['id']}/content")
    assert content.status_code == 200 and content.content == b"initial state"
    assert (await api.delete(f"/v1/artifacts/{artifact['id']}")).status_code == 204


async def test_artifact_with_missing_legacy_content_returns_unavailable(api, artifact, app):
    """A metadata-only legacy file keeps its artifact visible but download returns 503.

    Why: migration must not turn a previously missing artifact into a valid
    empty file that can seed an isolate.
    """
    async with app.state.db.read() as session:
        row = await session.get(Artifact, artifact["id"])
        file_id = row.file_id
    assert (await api.get(f"/v1/artifacts/{artifact['id']}")).status_code == 200
    async with app.state.db.write() as session:
        await session.execute(
            update(FileRecord).where(FileRecord.id == file_id).values(content=None)
        )
    response = await api.get(f"/v1/artifacts/{artifact['id']}/content")
    assert response.status_code == 503
    assert response.json()["detail"] == "Artifact storage is unavailable"


async def test_artifact_delete_removes_the_file_row(api, app):
    """Deleting an artifact removes both the domain row and its file row.

    Why: storage quotas and database size would otherwise keep growing after
    users explicitly delete a command result.
    """
    response = await api.post("/v1/artifacts", content=b"delete me")
    artifact = response.json()
    assert (await api.delete(f"/v1/artifacts/{artifact['id']}")).status_code == 204
    async with app.state.db.read() as session:
        assert await session.get(Artifact, artifact["id"]) is None
        assert await session.scalar(select(func.count()).select_from(FileRecord)) == 0
    assert (await api.get(f"/v1/artifacts/{artifact['id']}/content")).status_code == 404


async def test_referenced_command_artifact_delete_keeps_its_file_row(api, agent_api, run_task, app):
    """A command-result attachment remains protected by its execution reference.

    Why: deleting the file row would break result downloads and violate the
    foreign-key history contract even though the artifact endpoint accepts a
    delete request.
    """
    response = await agent_api.put(
        f"/agent/v1/tasks/{run_task['id']}/artifacts/stderr", content=b"referenced output"
    )
    artifact = response.json()
    async with app.state.db.read() as session:
        before = await session.scalar(select(func.count()).select_from(FileRecord))
    response = await api.delete(f"/v1/artifacts/{artifact['id']}")
    assert response.status_code == 409
    async with app.state.db.read() as session:
        assert await session.get(Artifact, artifact["id"]) is not None
        assert await session.scalar(select(func.count()).select_from(FileRecord)) == before
    assert (
        await api.get(f"/v1/artifacts/{artifact['id']}/content")
    ).content == b"referenced output"


async def test_user_deletion_removes_the_avatar_file(api, app):
    """Deleting an account removes its avatar file row.

    Why: the abstraction must not leave database blobs behind after the owner
    is gone.
    """
    me = (await api.get("/v1/users/me")).json()
    assert (await api.put("/v1/users/me/avatar", content=png_bytes())).status_code == 200
    assert (await api.delete(f"/v1/users/{me['id']}")).status_code == 204
    async with app.state.db.read() as session:
        assert await session.scalar(select(func.count()).select_from(FileRecord)) == 0


async def test_user_deletion_removes_owned_artifacts_and_files(api, app):
    """Deleting an account removes artifacts and their blobs.

    Why: the artifact owner foreign key must not make profile deletion fail
    after a user uploads even one file.
    """
    me = (await api.get("/v1/users/me")).json()
    artifact = (
        await api.post("/v1/artifacts", params={"filename": "state.tar"}, content=b"state")
    ).json()
    assert (await api.delete(f"/v1/users/{me['id']}")).status_code == 204
    async with app.state.db.read() as session:
        assert await session.get(Artifact, artifact["id"]) is None
        assert await session.scalar(select(func.count()).select_from(FileRecord)) == 0


async def test_user_deletion_batches_large_artifact_collections(api, app):
    """Account deletion removes collections larger than one storage delete batch.

    Why: owner cleanup must not issue one statement per file or exceed driver
    parameter limits when a long-lived account has many empty uploads.
    """
    me = (await api.get("/v1/users/me")).json()
    empty = sha256(b"").hexdigest()
    async with app.state.db.write() as session:
        session.add_all(
            [
                FileRecord(filename=f"{index}.bin", sha256=empty, size_bytes=0, content=b"")
                for index in range(DELETE_BATCH_SIZE + 1)
            ]
        )
        await session.flush()
        file_ids = (await session.scalars(select(FileRecord.id))).all()
        session.add_all([Artifact(user_id=me["id"], file_id=file_id) for file_id in file_ids])
    assert (await api.delete(f"/v1/users/{me['id']}")).status_code == 204
    async with app.state.db.read() as session:
        assert await session.scalar(select(func.count()).select_from(Artifact)) == 0
        assert await session.scalar(select(func.count()).select_from(FileRecord)) == 0


async def test_user_deletion_keeps_other_users_artifacts(api, other_api, app):
    """Deleting one account leaves another account's artifacts and blobs intact.

    Why: the owner filter must match the departing user, not every artifact that
    belongs to any user.
    """
    me = (await api.get("/v1/users/me")).json()
    mine = (await api.post("/v1/artifacts", content=b"mine")).json()
    bob = (await other_api.post("/v1/artifacts", content=b"bob")).json()
    assert (await api.delete(f"/v1/users/{me['id']}")).status_code == 204
    async with app.state.db.read() as session:
        assert await session.get(Artifact, mine["id"]) is None
        assert await session.get(Artifact, bob["id"]) is not None
        assert await session.scalar(select(func.count()).select_from(FileRecord)) == 1
    assert (await other_api.get(f"/v1/artifacts/{bob['id']}/content")).content == b"bob"


async def test_user_deletion_rejects_artifacts_used_as_isolate_state(api, app):
    """An artifact backing an isolate blocks deletion with a specific conflict.

    Why: execution state cannot be silently detached from its history, so the
    caller needs an actionable 409 instead of a raw foreign-key failure.
    """
    me = (await api.get("/v1/users/me")).json()
    artifact = (await api.post("/v1/artifacts", content=b"isolate state")).json()
    now = datetime.now(UTC)
    async with app.state.db.write() as session:
        session.add(
            Isolate(
                user_id=me["id"],
                state_artifact_id=artifact["id"],
                status="destroyed",
                image="python:3.12",
                os="linux",
                architecture="amd64",
                runtime="oci",
                cpu_millis=1000,
                memory_bytes=1024,
                disk_bytes=4096,
                expires_at=now,
                provisioning_deadline=now,
                destroyed_at=now,
            )
        )
    response = await api.delete(f"/v1/users/{me['id']}")
    assert response.status_code == 409
    assert response.json()["detail"] == "Artifacts used by isolates must be released first"


async def test_company_deletion_removes_owned_artifacts_and_files(api, company, app):
    """Deleting an organization removes artifacts it owns and their blobs.

    Why: organization deletion must not fail just because the company uploaded
    files through the shared artifact endpoint.
    """
    artifact = (
        await api.post(
            "/v1/artifacts",
            params={"company_id": company["id"], "filename": "state.tar"},
            content=b"company state",
        )
    ).json()
    assert (await api.delete(f"/v1/companies/{company['id']}")).status_code == 204
    async with app.state.db.read() as session:
        assert await session.get(Artifact, artifact["id"]) is None
        assert await session.scalar(select(func.count()).select_from(FileRecord)) == 0


async def test_company_deletion_keeps_personal_artifacts(api, company, app):
    """Deleting an organization leaves the creator's personal artifacts intact.

    Why: the cleanup filter must target exactly one owner and must not delete
    sibling files that the same user owns personally.
    """
    personal = (await api.post("/v1/artifacts", content=b"personal")).json()
    company_artifact = (
        await api.post(
            "/v1/artifacts",
            params={"company_id": company["id"]},
            content=b"company",
        )
    ).json()
    assert (await api.delete(f"/v1/companies/{company['id']}")).status_code == 204
    async with app.state.db.read() as session:
        assert await session.get(Artifact, personal["id"]) is not None
        assert await session.get(Artifact, company_artifact["id"]) is None
        assert await session.scalar(select(func.count()).select_from(FileRecord)) == 1
    assert (await api.get(f"/v1/artifacts/{personal['id']}/content")).content == b"personal"


async def test_company_deletion_keeps_other_companys_artifacts(api, company, app):
    """Deleting one organization leaves another organization's artifacts intact.

    Why: the company filter must target the deleted organization, not every
    company-owned file.
    """
    other = (await api.post("/v1/companies", json={"name": "Other company"})).json()
    mine = (
        await api.post("/v1/artifacts", params={"company_id": company["id"]}, content=b"mine")
    ).json()
    theirs = (
        await api.post("/v1/artifacts", params={"company_id": other["id"]}, content=b"theirs")
    ).json()
    assert (await api.delete(f"/v1/companies/{company['id']}")).status_code == 204
    async with app.state.db.read() as session:
        assert await session.get(Artifact, mine["id"]) is None
        assert await session.get(Artifact, theirs["id"]) is not None
        assert await session.scalar(select(func.count()).select_from(FileRecord)) == 1
    assert (await api.get(f"/v1/artifacts/{theirs['id']}/content")).content == b"theirs"


async def test_user_deletion_removes_legacy_artifact_without_content(api, app):
    """A metadata-only legacy artifact does not block account deletion.

    Why: cleanup must delete rows whose old blob is already missing without
    trying to read or checksum absent bytes.
    """
    me = (await api.get("/v1/users/me")).json()
    artifact = (await api.post("/v1/artifacts", content=b"legacy")).json()
    async with app.state.db.read() as session:
        file_id = await session.scalar(
            select(Artifact.file_id).where(Artifact.id == artifact["id"])
        )
    async with app.state.db.write() as session:
        await session.execute(
            update(FileRecord).where(FileRecord.id == file_id).values(content=None)
        )
    assert (await api.delete(f"/v1/users/{me['id']}")).status_code == 204
    async with app.state.db.read() as session:
        assert await session.get(Artifact, artifact["id"]) is None
        assert await session.scalar(select(func.count()).select_from(FileRecord)) == 0


async def test_failed_company_deletion_preserves_artifacts_and_files(
    api, company, app, monkeypatch
):
    """A blocked organization deletion rolls back artifact and blob cleanup.

    Why: artifacts are removed before the company row is flushed; a later
    foreign-key failure must restore both metadata and bytes.
    """
    artifact = (
        await api.post(
            "/v1/artifacts",
            params={"company_id": company["id"]},
            content=b"company state",
        )
    ).json()
    async with app.state.db.read() as session:
        file_id = await session.scalar(
            select(Artifact.file_id).where(Artifact.id == artifact["id"])
        )
    deleted = []
    original = SqliteFileStorage.delete_many

    async def record_delete(storage, file_ids):
        deleted.extend(file_ids)
        return await original(storage, file_ids)

    monkeypatch.setattr(SqliteFileStorage, "delete_many", record_delete)
    assert (
        await api.post(
            "/v1/computers",
            json={
                "company_id": company["id"],
                "os": "linux",
                "architecture": "amd64",
                "host_os": "linux",
                "host_architecture": "x86_64",
                "runtime": "oci",
                "cpu_millis": 1000,
                "memory_bytes": 1024,
                "disk_bytes": 4096,
            },
        )
    ).status_code == 201
    assert (await api.delete(f"/v1/companies/{company['id']}")).status_code == 409
    assert deleted == [file_id]
    async with app.state.db.read() as session:
        assert await session.get(Artifact, artifact["id"]) is not None
        assert await session.scalar(select(func.count()).select_from(FileRecord)) == 1
    assert (await api.get(f"/v1/artifacts/{artifact['id']}/content")).content == b"company state"


async def test_company_deletion_rejects_artifacts_used_by_ci_routes(api, company, app):
    """An artifact bound to a CI route blocks organization deletion with a conflict.

    Why: route history keeps a required reference to its state artifact, so the
    owner cleanup must explain the conflict instead of leaking an IntegrityError.
    """
    artifact = (
        await api.post(
            "/v1/artifacts",
            params={"company_id": company["id"]},
            content=b"route state",
        )
    ).json()
    me = (await api.get("/v1/users/me")).json()
    async with app.state.db.write() as session:
        session.add(
            CIRoute(
                company_id=company["id"],
                created_by=me["id"],
                installation_id=1,
                repository_id=2,
                repository_owner_id=3,
                repository="owner/repository",
                workflow_path=".github/workflows/ci.yml",
                ref="refs/heads/main",
                job_key="test",
                computer_ids=[],
                cpu_millis=1000,
                memory_bytes=1024,
                disk_bytes=4096,
                preparation_seconds=60,
                timeout_seconds=600,
                max_parallel=1,
                state_artifact_id=artifact["id"],
            )
        )
    response = await api.delete(f"/v1/companies/{company['id']}")
    assert response.status_code == 409
    assert response.json()["detail"] == "Artifacts used by CI routes must be released first"


async def test_company_image_replacement_reuses_file_rows(api, company, app):
    """Replacing organization images updates the same rows without orphans.

    Why: creating a new file on every edit would leak a blob that company
    deletion no longer knows how to remove, and a stale background/version would
    silently keep serving the old image.
    """
    path = f"/v1/companies/{company['id']}/images"
    first_avatar = await api.put(f"{path}/avatar", content=png_bytes())
    first_background = await api.put(f"{path}/background", content=png_bytes((2000, 1000)))
    assert first_avatar.status_code == first_background.status_code == 200
    first_versions = (
        first_avatar.json()["avatar_version"],
        first_background.json()["background_version"],
    )
    first_avatar_bytes = (await api.get(f"{path}/avatar")).content
    first_background_bytes = (await api.get(f"{path}/background")).content
    async with app.state.db.read() as session:
        first = (
            await session.execute(
                select(Company.avatar_file_id, Company.background_file_id).where(
                    Company.id == company["id"]
                )
            )
        ).one()
        first_sha = (
            await session.scalar(
                select(FileRecord.sha256).where(FileRecord.id == first.avatar_file_id)
            ),
            await session.scalar(
                select(FileRecord.sha256).where(FileRecord.id == first.background_file_id)
            ),
        )
    second_avatar = await api.put(f"{path}/avatar", content=png_bytes(color="blue"))
    second_background = await api.put(
        f"{path}/background", content=png_bytes((1600, 900), color="green")
    )
    assert second_avatar.status_code == second_background.status_code == 200
    second_versions = (
        second_avatar.json()["avatar_version"],
        second_background.json()["background_version"],
    )
    second_avatar_bytes = (await api.get(f"{path}/avatar")).content
    second_background_bytes = (await api.get(f"{path}/background")).content
    assert second_avatar_bytes != first_avatar_bytes
    assert second_background_bytes != first_background_bytes
    assert second_versions[0] != first_versions[0]
    assert second_versions[1] != first_versions[1]
    async with app.state.db.read() as session:
        second = (
            await session.execute(
                select(Company.avatar_file_id, Company.background_file_id).where(
                    Company.id == company["id"]
                )
            )
        ).one()
        assert second.avatar_file_id == first.avatar_file_id
        assert second.background_file_id == first.background_file_id
        assert await session.scalar(select(func.count()).select_from(FileRecord)) == 2
        second_sha = (
            await session.scalar(
                select(FileRecord.sha256).where(FileRecord.id == first.avatar_file_id)
            ),
            await session.scalar(
                select(FileRecord.sha256).where(FileRecord.id == first.background_file_id)
            ),
        )
        assert second_sha[0] != first_sha[0]
        assert second_sha[1] != first_sha[1]
    assert second_versions[0] == second_sha[0]
    assert second_versions[1] == second_sha[1]

    third_avatar = await api.put(f"{path}/avatar", content=png_bytes(color="red"))
    assert third_avatar.status_code == 200
    assert third_avatar.json()["avatar_version"] != second_versions[0]
    assert third_avatar.json()["background_version"] == second_versions[1]
    assert (await api.get(f"{path}/background")).content == second_background_bytes
    async with app.state.db.read() as session:
        assert await session.scalar(select(func.count()).select_from(FileRecord)) == 2
        assert (
            await session.scalar(
                select(FileRecord.sha256).where(FileRecord.id == first.avatar_file_id)
            )
            == third_avatar.json()["avatar_version"]
        )

    assert (await api.delete(f"{path}/avatar")).status_code == 200
    assert (await api.get(f"{path}/avatar")).status_code == 404
    assert (await api.get(f"{path}/background")).content == second_background_bytes
    profile = (await api.get(f"/v1/companies/{company['id']}")).json()
    assert profile["avatar_version"] is None
    assert profile["background_version"] == second_versions[1]
    assert (await api.delete(f"{path}/background")).status_code == 200
    async with app.state.db.read() as session:
        assert await session.scalar(select(func.count()).select_from(FileRecord)) == 0


async def test_company_deletion_removes_both_image_files(api, company, app):
    """Deleting an organization removes its avatar and background rows.

    Why: organization image blobs must follow the same owner lifecycle.
    """
    path = f"/v1/companies/{company['id']}"
    assert (await api.put(f"{path}/images/avatar", content=png_bytes())).status_code == 200
    assert (
        await api.put(f"{path}/images/background", content=png_bytes((2000, 1000)))
    ).status_code == 200
    assert (await api.delete(path)).status_code == 204
    async with app.state.db.read() as session:
        assert await session.scalar(select(func.count()).select_from(FileRecord)) == 0


async def test_failed_company_deletion_preserves_image_files(api, company, app):
    """A failed organization deletion rolls back both image file deletions.

    Why: the images are deleted before the company row flush; a later foreign-key
    failure must not leave the company pointing at missing files.
    """
    path = f"/v1/companies/{company['id']}"
    assert (await api.put(f"{path}/images/avatar", content=png_bytes())).status_code == 200
    assert (
        await api.put(f"{path}/images/background", content=png_bytes((2000, 1000)))
    ).status_code == 200
    assert (
        await api.post(
            "/v1/computers",
            json={
                "company_id": company["id"],
                "os": "linux",
                "architecture": "amd64",
                "host_os": "linux",
                "host_architecture": "x86_64",
                "runtime": "oci",
                "cpu_millis": 1000,
                "memory_bytes": 1024,
                "disk_bytes": 4096,
            },
        )
    ).status_code == 201
    assert (await api.delete(path)).status_code == 409
    async with app.state.db.read() as session:
        assert await session.scalar(select(func.count()).select_from(FileRecord)) == 2
        record = (
            await session.execute(
                select(Company.avatar_file_id, Company.background_file_id).where(
                    Company.id == company["id"]
                )
            )
        ).one()
        assert record.avatar_file_id and record.background_file_id
    for kind in ("avatar", "background"):
        assert (await api.get(f"{path}/images/{kind}")).status_code == 200
