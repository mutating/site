"""Public UUID normalization for legacy SQLite owner spellings."""

from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy.dialects.sqlite import dialect

from throng_api.ci_bindings import actor_summary
from throng_api.ci_policy import snapshot, visible_configuration
from throng_api.models import (
    CIRoute,
    CIRouteRevision,
    SQLiteOwnerUUID,
    SQLiteStoredOwnerKey,
    User,
    visible_uuid,
)
from throng_api.schemas import UserOut
from throng_api.serialization import _visible_field, public


def test_visible_uuid_normalizes_sentinels_and_opaque_strings():
    """Sentinel, UUID and opaque values all leave through the public contract."""
    value = str(uuid4())
    assert visible_uuid(SQLiteStoredOwnerKey(value)) == value
    assert visible_uuid(UUID(value)) == value
    assert visible_uuid(value.upper()) == value
    assert visible_uuid("First Last") == "First Last"
    assert visible_uuid("not-a-uuid") == "not-a-uuid"


def test_visible_uuid_tolerates_invalid_sentinel_storage():
    """A corrupt legacy key is returned as stored rather than raising a 500."""
    assert visible_uuid(SQLiteStoredOwnerKey("not-a-uuid")) == "not-a-uuid"
    assert _visible_field(None) is None
    assert _visible_field(7) == 7


def test_sqlite_owner_key_retains_a_compact_uuid_urn():
    """Reading a legacy URN must preserve the key needed for a later SQL lookup."""
    value = f"urn:uuid:{uuid4().hex}"
    adapter = SQLiteOwnerUUID(as_uuid=False)
    db_dialect = dialect()
    read = adapter.result_processor(db_dialect, None)(value)
    assert adapter.bind_processor(db_dialect)(read) == value
    assert visible_uuid(read) == str(UUID(value))


def test_user_out_serializes_legacy_owner_ids_canonically():
    """Pydantic responses never expose the internal urn:uuid sentinel."""
    value = str(uuid4())
    model = UserOut(
        id=SQLiteStoredOwnerKey(value),
        email="legacy@example.com",
        first_name="Legacy",
        last_name="Owner",
        nickname=None,
        avatar_version=None,
        is_system_admin=False,
        created_at=datetime.now(UTC),
    )
    assert model.model_dump()["id"] == value
    assert model.model_dump(mode="json")["id"] == value


def test_public_ci_route_normalizes_legacy_creator_fields():
    """CI route responses never expose the internal urn:uuid creator sentinel."""
    value = str(uuid4())
    company_value = str(uuid4())
    route = CIRoute(
        company_id=SQLiteStoredOwnerKey(company_value),
        created_by=SQLiteStoredOwnerKey(value),
        authorized_by=SQLiteStoredOwnerKey(value),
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
        state_artifact_id=str(uuid4()),
    )
    result = public(route)
    assert result["created_by"] == value
    assert result["authorized_by"] == value
    configured = snapshot(route)
    assert configured["company_id"] == company_value
    assert configured["user_id"] is None
    assert visible_configuration(
        {
            "company_id": SQLiteStoredOwnerKey(company_value),
            "user_id": SQLiteStoredOwnerKey(value),
            "cpu_millis": 1000,
        }
    ) == {"company_id": company_value, "user_id": value, "cpu_millis": 1000}


def test_ci_revision_actor_and_actor_id_hide_legacy_sentinels():
    """CI revision responses normalize the nested actor and top-level actor_id."""
    value = str(uuid4())
    revision = CIRouteRevision(
        route_id=str(uuid4()),
        revision=1,
        actor_id=SQLiteStoredOwnerKey(value),
        action="updated",
        configuration={},
    )
    actor = User(
        id=SQLiteStoredOwnerKey(value),
        email="legacy-actor@example.com",
        password_hash="hash",
        first_name="Legacy",
        last_name="Actor",
        nickname=None,
        avatar_version=None,
    )
    assert public(revision)["actor_id"] == value
    assert actor_summary(actor)["id"] == value
    assert actor_summary(None) is None
