from collections import defaultdict
from contextlib import nullcontext
from copy import deepcopy
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Context, Decimal, localcontext
from functools import reduce
from operator import getitem
from typing import Self
from uuid import UUID, uuid4
from weakref import WeakKeyDictionary, ref

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    LargeBinary,
    MetaData,
    Numeric,
    String,
    Table,
    Text,
    UniqueConstraint,
    Uuid,
    and_,
    case,
    cast,
    event,
    false,
    func,
    inspect,
    literal,
    literal_column,
    or_,
    select,
    table,
    text,
    tuple_,
    update,
)
from sqlalchemy import (
    column as sql_column,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.engine.base import OptionEngine
from sqlalchemy.exc import DBAPIError, InvalidRequestError, NoResultFound
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.ext.hybrid import hybrid_property
from sqlalchemy.ext.mutable import MutableDict
from sqlalchemy.orm import (
    DeclarativeBase,
    FromStatement,
    Mapped,
    MapperProperty,
    ORMExecuteState,
    Session,
    mapped_column,
    relationship,
    unitofwork,
    validates,
)
from sqlalchemy.orm.attributes import set_committed_value
from sqlalchemy.orm.state import InstanceState
from sqlalchemy.sql import operators
from sqlalchemy.sql.dml import UpdateBase
from sqlalchemy.sql.elements import BinaryExpression, ClauseElement, ClauseList, Grouping, Null
from sqlalchemy.sql.selectable import (
    CompoundSelect,
    SelectBase,
    SelectStatementGrouping,
    TextualSelect,
)
from sqlalchemy.types import TypeDecorator, TypeEngine

from throng_api.account_tariff_schema import (
    PUBLICATION_STORAGE_CHECKS,
    PUBLICATION_UNIQUE,
    PostgreSQLExactTimestamp,
    normalize_utc,
    stored_utc,
)
from throng_api.billing_schema import (
    FIELD_DOCUMENTATION_TABLE,
    billing_text_check,
    billing_uuid_check,
    field_documentation_checks,
)
from throng_api.first_tariff_schema import register_first_tariff_triggers
from throng_api.organization_names import name_key, normalize_name
from throng_api.tariff_documentation_schema import (
    register_billing_index_creation,
    register_field_documentation_triggers,
    sqlite_documentation_lookup_schema,
    sqlite_documentation_schema,
    sqlite_documentation_storage,
)
from throng_api.tariff_selection_schema import register_selection_triggers
from throng_api.tariff_variations import (
    DEFINITION,
    MAX_VARIATION_NAME_BYTES,
    SCALARS,
    ScalarKind,
    StoredVariation,
    VariationEncodingError,
    map_option,
    map_values,
    map_variation,
    same_values,
    stored_terms,
    validate_values,
)


def utcnow() -> datetime:
    return datetime.now(UTC)


def new_id() -> str:
    return str(uuid4())


class UTCDateTime(TypeDecorator):
    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        return normalize_utc(value)

    def process_result_value(self, value, dialect):
        return stored_utc(value)


PUBLICATION_TIMESTAMP = UTCDateTime().with_variant(PostgreSQLExactTimestamp(), "postgresql")


class Base(DeclarativeBase):
    metadata = MetaData(
        naming_convention={
            "ix": "ix_%(table_name)s_%(column_0_name)s",
            "uq": "uq_%(table_name)s_%(column_0_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
            "pk": "pk_%(table_name)s",
        }
    )


class Identity:
    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=new_id)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class SQLiteStoredOwnerKey(str):
    """A UUID whose hyphenated legacy spelling must stay distinct from compact keys."""

    stored: str

    def __new__(cls, value):
        instance = super().__new__(cls, f"urn:uuid:{value}")
        instance.stored = value
        return instance


class SQLiteOwnerUUID(Uuid):
    """Keep distinct physical SQLite owner keys distinct in the ORM."""

    def bind_processor(self, dialect):
        bind = super().bind_processor(dialect)

        def bind_key(value):
            if isinstance(value, SQLiteStoredOwnerKey):
                return value.stored
            return bind(value)

        return bind_key

    def result_processor(self, dialect, coltype):
        normalize = super().result_processor(dialect, coltype)

        def read_key(value):
            normalized = normalize(value)
            if value is None or value == normalized.replace("-", ""):
                return normalized
            if "-" in value or "{" in value:
                # Distinguish a raw legacy spelling from the dashed display of a
                # compact key; serialization strips this internal sentinel.
                return SQLiteStoredOwnerKey(value)
            if len(value) != 32:
                return value
            return "-".join((value[:8], value[8:12], value[12:16], value[16:20], value[20:]))

        return read_key


def visible_uuid(value):
    """Return a canonical external UUID for any legacy stored spelling."""
    if isinstance(value, SQLiteStoredOwnerKey):
        try:
            return str(UUID(value.stored))
        except (AttributeError, TypeError, ValueError):
            return value.stored
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, str):
        try:
            return str(UUID(value))
        except (AttributeError, TypeError, ValueError):
            return value
    return value


class OwnerIdentity(Identity):
    id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False).with_variant(SQLiteOwnerUUID(as_uuid=False), "sqlite"),
        primary_key=True,
        default=new_id,
    )


class Ownership:
    user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), index=True)
    company_id: Mapped[str | None] = mapped_column(ForeignKey("companies.id"), index=True)


def owner_check():
    return CheckConstraint(
        "(user_id IS NOT NULL AND company_id IS NULL) OR "
        "(user_id IS NULL AND company_id IS NOT NULL)",
        name="exactly_one_owner",
    )


class Coordination(Base):
    """A transactional lock shared by all API/controller processes in the MVP."""

    __tablename__ = "coordination"
    id: Mapped[int] = mapped_column(primary_key=True)
    revision: Mapped[int] = mapped_column(BigInteger, default=0)


class User(OwnerIdentity, Base):
    __tablename__ = "users"
    email: Mapped[str] = mapped_column(String(320), unique=True)
    password_hash: Mapped[str] = mapped_column(Text)
    first_name: Mapped[str] = mapped_column(String(100))
    last_name: Mapped[str] = mapped_column(String(100))
    name_search: Mapped[str] = mapped_column(Text, server_default="", deferred=True)
    nickname: Mapped[str | None] = mapped_column(String(64), unique=True)
    avatar_file_id: Mapped[str | None] = mapped_column(
        ForeignKey("files.id", ondelete="SET NULL"), index=True
    )
    avatar_version: Mapped[str | None] = mapped_column(String(64))
    is_system_admin: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())

    @validates("first_name", "last_name")
    def prepare_name(self, key, value):
        first_name = value if key == "first_name" else self.first_name
        last_name = value if key == "last_name" else self.last_name
        self.name_search = normalize_name(" ".join(f"{first_name or ''} {last_name or ''}".split()))
        return value


class Company(OwnerIdentity, Base):
    __tablename__ = "companies"
    name: Mapped[str] = mapped_column(String(200))
    name_search: Mapped[str] = mapped_column(Text, server_default="")
    name_key: Mapped[str] = mapped_column(Text, server_default="")
    created_by_user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    avatar_file_id: Mapped[str | None] = mapped_column(
        ForeignKey("files.id", ondelete="SET NULL"), index=True
    )
    background_file_id: Mapped[str | None] = mapped_column(
        ForeignKey("files.id", ondelete="SET NULL"), index=True
    )
    avatar_version: Mapped[str | None] = mapped_column(String(64))
    background_version: Mapped[str | None] = mapped_column(String(64))

    @validates("name")
    def prepare_name(self, _, value):
        self.name_search = normalize_name(value)
        self.name_key = name_key(value)
        return value


def uuid_key_sql(column):
    """Keep the fixed separators literal so SQLite can match its expression index."""
    value = cast(column, String)
    for token in ("'urn:uuid:'", "'-'", "'{'", "'}'"):
        value = func.replace(value, literal_column(token), literal_column("''"))
    return func.lower(value)


class Membership(OwnerIdentity, Base):
    __tablename__ = "memberships"
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    __table_args__ = (
        UniqueConstraint("user_id", "company_id"),
        CheckConstraint("role IN ('creator', 'admin', 'user')", name="valid_role"),
        Index("ix_memberships_company_order", "company_id", "id"),
        Index("ix_memberships_user_uuid", uuid_key_sql(user_id)).ddl_if(dialect="sqlite"),
    )
    company_id: Mapped[str] = mapped_column(ForeignKey("companies.id"))
    role: Mapped[str] = mapped_column(String(16))
    permissions: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)


class CompanyInvitation(Identity, Base):
    """Single-use links. IDs remain as history after accounts or companies are removed."""

    __tablename__ = "company_invitations"
    __table_args__ = (
        CheckConstraint("role IN ('creator', 'admin', 'user')", name="valid_role"),
        CheckConstraint(
            "status IN ('pending', 'accepted', 'declined', 'revoked')", name="valid_status"
        ),
    )
    company_id: Mapped[str] = mapped_column(Uuid(as_uuid=False))
    company_name: Mapped[str] = mapped_column(String(200))
    created_by_user_id: Mapped[str] = mapped_column(Uuid(as_uuid=False))
    invitee_user_id: Mapped[str | None] = mapped_column(Uuid(as_uuid=False), index=True)
    email: Mapped[str | None] = mapped_column(String(320), index=True)
    role: Mapped[str] = mapped_column(String(16))
    permissions: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime())
    status: Mapped[str] = mapped_column(String(16), default="pending")
    accepted_by_user_id: Mapped[str | None] = mapped_column(Uuid(as_uuid=False))


Index(
    "ix_company_invitations_company_order",
    CompanyInvitation.company_id,
    CompanyInvitation.created_at.desc(),
    CompanyInvitation.id,
)


class TokenOwnership(OwnerIdentity, Ownership, Base):
    __tablename__ = "token_ownerships"
    __table_args__ = (owner_check(),)


class TokenCredential(Identity):
    ownership_id: Mapped[str] = mapped_column(ForeignKey("token_ownerships.id"), index=True)
    created_by_user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    name: Mapped[str] = mapped_column(String(100))
    purpose: Mapped[str] = mapped_column(String(16), default="api", server_default="api")
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    scopes: Mapped[list] = mapped_column(JSON)
    expires_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    revoked_at: Mapped[datetime | None] = mapped_column(UTCDateTime())


class AccessToken(TokenCredential, Base):
    __tablename__ = "access_tokens"
    __table_args__ = (CheckConstraint("purpose = 'api'", name="token_purpose"),)


class LegacyCredential(TokenCredential, Base):
    """Historical credentials keep their owner and scopes; personal ones follow execution policy."""

    __tablename__ = "legacy_credentials"
    __table_args__ = (CheckConstraint("purpose IN ('login', 'legacy')", name="credential_purpose"),)
    purpose: Mapped[str] = mapped_column(String(16), default="legacy", server_default="legacy")
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime())


class LoginSession(Identity, Base):
    __tablename__ = "login_sessions"
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    name: Mapped[str] = mapped_column(String(100), default="login")
    scopes: Mapped[list] = mapped_column(JSON)
    session_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime())
    revoked_at: Mapped[datetime | None] = mapped_column(UTCDateTime())


class Computer(Identity, Base):
    __tablename__ = "computers"
    __table_args__ = (
        CheckConstraint("disk_bytes > 0", name="positive_capacity"),
        CheckConstraint("reserved_disk >= 0", name="nonnegative_reservation"),
        CheckConstraint("reserved_disk <= disk_bytes", name="reservation_within_capacity"),
        CheckConstraint(
            "deleted_at IS NOT NULL OR registered_by_user_id IS NOT NULL",
            name="registered_while_active",
        ),
        Index(
            "ix_computers_connected_account_order",
            "connected_user_id",
            "created_at",
            "id",
        ),
    )
    name: Mapped[str | None] = mapped_column(String(200))
    registered_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    connected_user_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    unassigned_pool_revision: Mapped[int] = mapped_column(BigInteger, server_default="0")
    os: Mapped[str] = mapped_column(String(40))
    architecture: Mapped[str] = mapped_column(String(40))
    runtime: Mapped[str] = mapped_column(String(80))
    # Registrations from before the host inventory was collected have unknown values.
    host_os: Mapped[str | None] = mapped_column(String(40))
    host_architecture: Mapped[str | None] = mapped_column(String(40))
    disk_bytes: Mapped[int] = mapped_column(BigInteger)
    reserved_disk: Mapped[int] = mapped_column(BigInteger, default=0)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    online: Mapped[bool] = mapped_column(Boolean, default=False)
    session_id: Mapped[str | None] = mapped_column(Uuid(as_uuid=False))
    last_seen_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    lease_expires_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), index=True)
    agent_version: Mapped[str | None] = mapped_column(Text)
    # Inventory remains a hard upper bound. A session's offered target may fall below reservations.
    accepting_work: Mapped[bool] = mapped_column(Boolean, default=True, server_default="1")
    capacity_revision: Mapped[int] = mapped_column(BigInteger, default=-1, server_default="-1")
    capacity_report: Mapped[dict | None] = mapped_column(JSON)
    target_cpu: Mapped[int | None] = mapped_column(BigInteger)
    target_memory: Mapped[int | None] = mapped_column(BigInteger)
    target_disk: Mapped[int | None] = mapped_column(BigInteger)
    default_isolation: Mapped[str] = mapped_column(String(8), default="vm", server_default="vm")
    isolation_modes: Mapped[list | None] = mapped_column(JSON)
    network_enabled: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    internet_only: Mapped[bool] = mapped_column(Boolean, default=True, server_default="1")
    deleted_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    resources: Mapped[list["ComputerResource"]] = relationship(
        lazy="selectin", cascade="all, delete-orphan", passive_deletes=True
    )

    def reset_capacity_report(self):
        self.capacity_revision = -1
        self.capacity_report = None
        self.target_cpu = self.target_memory = self.target_disk = None

    @property
    def can_start_work(self):
        return self.accepting_work and all(
            target is None or reserved <= target
            for target, reserved in (
                (self.target_cpu, self.reserved_cpu),
                (self.target_memory, self.reserved_memory),
                (self.target_disk, self.reserved_disk),
            )
        )

    def resource(self, resource_type_id):
        return next(
            (
                row
                for row in self.resources
                if row.resource_type_id == resource_type_id and row.deleted_at is None
            ),
            None,
        )

    @property
    def cpu_millis(self):
        row = self.resource(CPU_RESOURCE_ID)
        return row.total if row else 0

    @property
    def memory_bytes(self):
        row = self.resource(MEMORY_RESOURCE_ID)
        return row.total if row else 0

    @property
    def reserved_cpu(self):
        row = self.resource(CPU_RESOURCE_ID)
        return row.occupied if row else 0

    @property
    def reserved_memory(self):
        row = self.resource(MEMORY_RESOURCE_ID)
        return row.occupied if row else 0


CPU_RESOURCE_ID = "00000000-0000-0000-0000-000000000001"
MEMORY_RESOURCE_ID = "00000000-0000-0000-0000-000000000002"


class ResourceType(Identity, Base):
    __tablename__ = "resource_types"
    name: Mapped[str] = mapped_column(String(100))
    description: Mapped[str] = mapped_column(Text, default="")
    code: Mapped[str] = mapped_column(String(64), unique=True)
    unit: Mapped[str] = mapped_column(String(40))
    builtin: Mapped[bool] = mapped_column(Boolean, default=False)
    deleted_at: Mapped[datetime | None] = mapped_column(UTCDateTime())


class BenchmarkResult(Identity, Base):
    __tablename__ = "benchmark_results"
    __table_args__ = (
        UniqueConstraint("computer_id", "benchmark_name", "run_id", "archived_revision"),
        CheckConstraint("number >= 0", name="nonnegative_score"),
    )
    computer_id: Mapped[str] = mapped_column(
        ForeignKey("computers.id", ondelete="CASCADE"), index=True
    )
    benchmark_name: Mapped[str] = mapped_column(String(200))
    number: Mapped[float] = mapped_column(Float)
    benchmarker_version: Mapped[str] = mapped_column(String(200))
    run_id: Mapped[str] = mapped_column(Uuid(as_uuid=False), default=new_id)
    # Zero marks results in the current connection's history.
    archived_revision: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0")
    pi_equivalent: Mapped[float | None] = mapped_column(Float)
    reference_machine: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))
    reference_run: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))
    aggregated_scores: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))


class BenchmarkAggregateInvalidation(Base):
    """Remember an invalidated aggregate even after all run results are deleted."""

    __tablename__ = "benchmark_aggregate_invalidations"
    computer_id: Mapped[str] = mapped_column(
        ForeignKey("computers.id", ondelete="CASCADE"), primary_key=True
    )
    run_id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True)


class ComputerResource(Identity, Base):
    __tablename__ = "computer_resources"
    __table_args__ = (
        UniqueConstraint("computer_id", "resource_type_id"),
        CheckConstraint("total >= 0 AND total <= 1152921504606846976", name="valid_total"),
        CheckConstraint("occupied >= 0 AND occupied <= total", name="valid_occupation"),
        CheckConstraint("version >= 1", name="positive_version"),
        CheckConstraint("deleted_at IS NULL OR occupied = 0", name="deleted_unoccupied"),
    )
    computer_id: Mapped[str] = mapped_column(
        ForeignKey("computers.id", ondelete="CASCADE"), index=True
    )
    resource_type_id: Mapped[str] = mapped_column(ForeignKey("resource_types.id"), index=True)
    total: Mapped[int] = mapped_column(BigInteger)
    occupied: Mapped[int] = mapped_column(BigInteger, default=0)
    version: Mapped[int] = mapped_column(BigInteger, default=1)
    deleted_at: Mapped[datetime | None] = mapped_column(UTCDateTime())


class ConnectionState(Base):
    """A revision belongs to the UUID even before a computer is registered."""

    __tablename__ = "computer_connections"
    computer_id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True)
    revision: Mapped[int] = mapped_column(BigInteger)
    cancellable: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())

    forgotten_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    credential_hash: Mapped[str | None] = mapped_column(String(64), index=True)

    def advance(self, *, cancellable: bool = False) -> None:
        """Start the next revision and retire requests addressed to this one."""
        self.revision += 1
        self.cancellable = cancellable


class ComputerResourceChange(Identity, Base):
    """Immutable snapshots: historical identities deliberately survive computer deletion."""

    __tablename__ = "computer_resource_changes"
    __table_args__ = (
        UniqueConstraint("computer_resource_id", "version"),
        Index("ix_resource_history_revision", "revision"),
        Index("ix_resource_history_created_at", "created_at"),
        Index("ix_resource_history_reason_created_at", "reason", "created_at"),
        Index("ix_resource_history_before_user", "before_user_id", "created_at"),
        Index("ix_resource_history_before_company", "before_company_id", "created_at"),
        Index("ix_resource_history_after_user", "after_user_id", "created_at"),
        Index("ix_resource_history_after_company", "after_company_id", "created_at"),
        CheckConstraint(
            "before_user_id IS NULL OR before_company_id IS NULL", name="before_single_owner"
        ),
        CheckConstraint(
            "after_user_id IS NULL OR after_company_id IS NULL", name="after_single_owner"
        ),
        CheckConstraint(
            "before_total >= 0 AND before_occupied >= 0 AND before_occupied <= before_total",
            name="valid_before",
        ),
        CheckConstraint(
            "after_total >= 0 AND after_occupied >= 0 AND after_occupied <= after_total",
            name="valid_after",
        ),
    )
    computer_resource_id: Mapped[str] = mapped_column(Uuid(as_uuid=False))
    computer_id: Mapped[str] = mapped_column(Uuid(as_uuid=False))
    resource_type_id: Mapped[str] = mapped_column(ForeignKey("resource_types.id"))
    version: Mapped[int] = mapped_column(BigInteger)
    revision: Mapped[int] = mapped_column(BigInteger)
    before_total: Mapped[int] = mapped_column(BigInteger)
    before_occupied: Mapped[int] = mapped_column(BigInteger)
    after_total: Mapped[int] = mapped_column(BigInteger)
    after_occupied: Mapped[int] = mapped_column(BigInteger)
    before_user_id: Mapped[str | None] = mapped_column(Uuid(as_uuid=False))
    before_company_id: Mapped[str | None] = mapped_column(Uuid(as_uuid=False))
    after_user_id: Mapped[str | None] = mapped_column(Uuid(as_uuid=False))
    after_company_id: Mapped[str | None] = mapped_column(Uuid(as_uuid=False))
    actor_id: Mapped[str | None] = mapped_column(Uuid(as_uuid=False))
    reason: Mapped[str] = mapped_column(String(32))


COMPANY_OWNERSHIP_CHANGED = ComputerResourceChange.before_company_id.is_distinct_from(
    ComputerResourceChange.after_company_id
)
USER_OWNERSHIP_CHANGED = ComputerResourceChange.before_user_id.is_distinct_from(
    ComputerResourceChange.after_user_id
)
INVENTORY_CHANGED = or_(
    ComputerResourceChange.before_total != ComputerResourceChange.after_total,
    USER_OWNERSHIP_CHANGED,
    COMPANY_OWNERSHIP_CHANGED,
)
for side, owner, changed in (
    ("before", ComputerResourceChange.before_company_id, INVENTORY_CHANGED),
    ("after", ComputerResourceChange.after_company_id, COMPANY_OWNERSHIP_CHANGED),
):
    predicate = and_(owner.is_not(None), changed)
    Index(
        f"ix_inventory_history_{side}_company_time",
        owner,
        ComputerResourceChange.created_at,
        sqlite_where=predicate,
        postgresql_where=predicate,
    )


class ComputerOwnership(OwnerIdentity, Ownership, Base):
    __tablename__ = "computer_ownerships"
    __table_args__ = (
        owner_check(),
        Index("ix_computer_ownerships_company_order", "company_id", "computer_id"),
    )
    company_id: Mapped[str | None] = mapped_column(ForeignKey("companies.id"))
    computer_id: Mapped[str] = mapped_column(ForeignKey("computers.id"), unique=True)
    revision: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0")


class AvailabilityBaseline(Base):
    __tablename__ = "availability_baseline"
    id: Mapped[int] = mapped_column(primary_key=True)
    available_from: Mapped[datetime] = mapped_column(UTCDateTime())


class CapacityInterval(Identity, Base):
    """Historical ownership and capacity; lease renewal extends an open interval."""

    __tablename__ = "capacity_intervals"
    __table_args__ = (
        Index("ix_capacity_intervals_user_time", "user_id", "ends_at"),
        Index("ix_capacity_intervals_company_time", "company_id", "ends_at"),
        CheckConstraint("ends_at >= starts_at", name="ordered_interval"),
        CheckConstraint("cpu_millis >= 0 AND memory_bytes >= 0", name="positive_capacity"),
        owner_check(),
    )
    computer_id: Mapped[str] = mapped_column(Uuid(as_uuid=False), index=True)
    user_id: Mapped[str | None] = mapped_column(Uuid(as_uuid=False))
    company_id: Mapped[str | None] = mapped_column(Uuid(as_uuid=False))
    starts_at: Mapped[datetime] = mapped_column(UTCDateTime())
    ends_at: Mapped[datetime] = mapped_column(UTCDateTime())
    closed: Mapped[bool] = mapped_column(Boolean, default=False)
    cpu_millis: Mapped[int] = mapped_column(BigInteger)
    memory_bytes: Mapped[int] = mapped_column(BigInteger)
    cpu_occupied_millis: Mapped[int] = mapped_column(BigInteger)
    memory_occupied_bytes: Mapped[int] = mapped_column(BigInteger)


class AgentCredential(Identity, Base):
    __tablename__ = "agent_credentials"
    computer_id: Mapped[str] = mapped_column(ForeignKey("computers.id"), unique=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    created_by_user_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    revoked_at: Mapped[datetime | None] = mapped_column(UTCDateTime())


class FileRecord(Identity, Base):
    """Binary file content stored in the application's primary database."""

    __tablename__ = "files"
    filename: Mapped[str] = mapped_column(String(200))
    sha256: Mapped[str] = mapped_column(String(64))
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    # NULL is reserved for legacy artifacts whose old file was already missing.
    content: Mapped[bytes | None] = mapped_column(LargeBinary, deferred=True)


class Artifact(Identity, Ownership, Base):
    __tablename__ = "artifacts"
    __table_args__ = (owner_check(),)
    file_id: Mapped[str] = mapped_column(ForeignKey("files.id"), unique=True, index=True)


class Isolate(Identity, Ownership, Base):
    __tablename__ = "isolates"
    __table_args__ = (owner_check(),)
    status: Mapped[str] = mapped_column(String(24), default="provisioning", index=True)
    computer_id: Mapped[str | None] = mapped_column(ForeignKey("computers.id"), index=True)
    session_id: Mapped[str | None] = mapped_column(Uuid(as_uuid=False))
    # A direct isolate has an exchange instead of a server-hosted state file.
    state_artifact_id: Mapped[str | None] = mapped_column(ForeignKey("artifacts.id"), index=True)
    image: Mapped[str] = mapped_column(String(300))
    os: Mapped[str] = mapped_column(String(40))
    architecture: Mapped[str] = mapped_column(String(40))
    runtime: Mapped[str] = mapped_column(String(80))
    cpu_millis: Mapped[int] = mapped_column(Integer)
    memory_bytes: Mapped[int] = mapped_column(BigInteger)
    disk_bytes: Mapped[int] = mapped_column(BigInteger)
    reserved: Mapped[bool] = mapped_column(Boolean, default=False)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime(), index=True)
    provisioning_deadline: Mapped[datetime] = mapped_column(UTCDateTime())
    error: Mapped[str | None] = mapped_column(Text)
    destroyed_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    next_sequence: Mapped[int] = mapped_column(Integer, default=0)
    isolation_mode: Mapped[str | None] = mapped_column(String(8))
    effective_isolation: Mapped[str | None] = mapped_column(String(8))
    retry_allowed: Mapped[bool] = mapped_column(Boolean, default=True, server_default="1")
    network_enabled: Mapped[bool | None] = mapped_column(Boolean)
    internet_only: Mapped[bool | None] = mapped_column(Boolean)

    @property
    def is_direct(self) -> bool:
        """Peer-managed isolates use neither the server command queue nor CI reservations."""
        return self.state_artifact_id is None


class DirectExchange(Base):
    """Rendezvous for one reservation. Never store archive bytes or commands here."""

    __tablename__ = "direct_exchanges"
    isolate_id: Mapped[str] = mapped_column(
        ForeignKey("isolates.id", ondelete="CASCADE"), primary_key=True
    )
    principal_key: Mapped[str] = mapped_column(String(64))
    size: Mapped[int] = mapped_column(BigInteger)
    sha256: Mapped[str] = mapped_column(String(64))
    client_candidates: Mapped[list[str]] = mapped_column(JSON)
    transfer_timeout: Mapped[int] = mapped_column(Integer)
    provisioning_timeout: Mapped[int] = mapped_column(Integer)
    limit: Mapped[int] = mapped_column(BigInteger)
    ticket: Mapped[str | None] = mapped_column(String(64))
    candidates: Mapped[list[str] | None] = mapped_column(JSON(none_as_null=True))
    certificate: Mapped[str | None] = mapped_column(Text)
    transport: Mapped[str | None] = mapped_column(String(4))


class DirectEvent(Base):
    """Completion metadata, keyed by isolate and client-generated command ID."""

    __tablename__ = "direct_events"
    isolate_id: Mapped[str] = mapped_column(
        ForeignKey("direct_exchanges.isolate_id", ondelete="CASCADE"), primary_key=True
    )
    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True)
    started_at: Mapped[datetime] = mapped_column(UTCDateTime())
    finished_at: Mapped[datetime] = mapped_column(UTCDateTime())
    status: Mapped[str] = mapped_column(String(24))
    returncode: Mapped[int | None] = mapped_column(Integer)
    sent_bytes: Mapped[int] = mapped_column(BigInteger)
    received_bytes: Mapped[int] = mapped_column(BigInteger)
    transport: Mapped[str] = mapped_column(String(4))


class AgentMutation(Base):
    """Exact bounded retries, including disconnect and revoked-credential unbinding."""

    __tablename__ = "agent_mutations"
    credential_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    operation: Mapped[str] = mapped_column(String(80), primary_key=True)
    key: Mapped[str] = mapped_column(String(128), primary_key=True)
    request_hash: Mapped[str] = mapped_column(String(64))
    session_id: Mapped[str | None] = mapped_column(Uuid(as_uuid=False))
    response: Mapped[dict] = mapped_column(JSON)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime(), index=True)


class AgentDiagnostic(Base):
    __tablename__ = "agent_diagnostics"
    __table_args__ = (owner_check(),)
    user_id: Mapped[str | None] = mapped_column(Uuid(as_uuid=False))
    company_id: Mapped[str | None] = mapped_column(Uuid(as_uuid=False))
    computer_id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True)
    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True)
    session_id: Mapped[str | None] = mapped_column(Uuid(as_uuid=False))
    task_id: Mapped[str | None] = mapped_column(Uuid(as_uuid=False))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime())
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime(), index=True)
    sha256: Mapped[str] = mapped_column(String(64))
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    # Bounded records in the database make acceptance/retention atomic with deduplication.
    content: Mapped[bytes] = mapped_column(LargeBinary, deferred=True)


class Command(Identity, Base):
    __tablename__ = "commands"
    __table_args__ = (UniqueConstraint("isolate_id", "sequence"),)
    isolate_id: Mapped[str] = mapped_column(ForeignKey("isolates.id"), index=True)
    sequence: Mapped[int] = mapped_column(Integer)
    command: Mapped[str] = mapped_column(Text)
    shell: Mapped[bool] = mapped_column(Boolean, default=False)
    cwd: Mapped[str] = mapped_column(String(1024), default=".")
    env: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(24), default="queued", index=True)
    timeout_seconds: Mapped[int] = mapped_column(Integer)
    queued_deadline: Mapped[datetime] = mapped_column(UTCDateTime())
    dispatched_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    cancel_requested_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    cancel_reason: Mapped[str | None] = mapped_column(String(40))


class CommandResult(Base):
    __tablename__ = "command_results"
    command_id: Mapped[str] = mapped_column(ForeignKey("commands.id"), primary_key=True)
    success: Mapped[bool] = mapped_column(Boolean)
    returncode: Mapped[int | None] = mapped_column(Integer)
    stdout: Mapped[str | None] = mapped_column(Text)
    stderr: Mapped[str | None] = mapped_column(Text)
    error: Mapped[str | None] = mapped_column(Text)
    stdout_artifact_id: Mapped[str | None] = mapped_column(ForeignKey("artifacts.id"), index=True)
    stderr_artifact_id: Mapped[str | None] = mapped_column(ForeignKey("artifacts.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class AgentTask(Identity, Base):
    __tablename__ = "agent_tasks"
    __table_args__ = (Index("ix_agent_tasks_delivery", "computer_id", "session_id", "status"),)
    computer_id: Mapped[str] = mapped_column(ForeignKey("computers.id"))
    session_id: Mapped[str] = mapped_column(Uuid(as_uuid=False))
    # A delivered task retains its issuing key's identity after that key is revoked.
    agent_credential_id: Mapped[str | None] = mapped_column(Uuid(as_uuid=False))
    isolate_id: Mapped[str] = mapped_column(ForeignKey("isolates.id"), index=True)
    command_id: Mapped[str | None] = mapped_column(ForeignKey("commands.id"), index=True)
    kind: Mapped[str] = mapped_column(String(24))
    status: Mapped[str] = mapped_column(String(24), default="pending")
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    deadline: Mapped[datetime] = mapped_column(UTCDateTime())
    delivered_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    accepted_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    completion_hash: Mapped[str | None] = mapped_column(String(64))
    artifact_id: Mapped[str | None] = mapped_column(ForeignKey("artifacts.id"), index=True)
    error: Mapped[str | None] = mapped_column(Text)


class TaskArtifact(Base):
    __tablename__ = "task_artifacts"
    task_id: Mapped[str] = mapped_column(ForeignKey("agent_tasks.id"), primary_key=True)
    purpose: Mapped[str] = mapped_column(String(16), primary_key=True)
    artifact_id: Mapped[str] = mapped_column(ForeignKey("artifacts.id"), unique=True)


class Idempotency(Base):
    __tablename__ = "idempotency"
    principal: Mapped[str] = mapped_column(String(80), primary_key=True)
    operation: Mapped[str] = mapped_column(String(80), primary_key=True)
    key: Mapped[str] = mapped_column(String(128), primary_key=True)
    request_hash: Mapped[str] = mapped_column(String(64))
    resource_id: Mapped[str] = mapped_column(Uuid(as_uuid=False))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class GitHubAccount(Base):
    """User tokens are encrypted; App credentials are kept in server configuration."""

    __tablename__ = "github_accounts"
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), primary_key=True)
    github_user_id: Mapped[int] = mapped_column(BigInteger, unique=True)
    login: Mapped[str] = mapped_column(String(100))
    tokens: Mapped[str] = mapped_column(Text)
    expires_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    refresh_nonce: Mapped[str | None] = mapped_column(String(64))
    refresh_until: Mapped[datetime | None] = mapped_column(UTCDateTime())


class GitHubOAuthFlow(Base):
    """One-time state tied to the initiating user session, including installation flows."""

    __tablename__ = "github_oauth_flows"
    state_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    session_hash: Mapped[str] = mapped_column(String(64))
    purpose: Mapped[str] = mapped_column(String(16))
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime(), index=True)


class CIRoute(Identity, Ownership, Base):
    """An explicitly authorized repository/workflow/job to resource-pool binding."""

    __tablename__ = "ci_routes"
    __table_args__ = (owner_check(),)
    created_by: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    installation_id: Mapped[int] = mapped_column(BigInteger)
    repository_id: Mapped[int] = mapped_column(BigInteger)
    repository_owner_id: Mapped[int] = mapped_column(BigInteger)
    repository: Mapped[str] = mapped_column(String(250))
    workflow_path: Mapped[str] = mapped_column(String(250))
    ref: Mapped[str] = mapped_column(String(250))
    job_key: Mapped[str] = mapped_column(String(100))
    computer_ids: Mapped[list] = mapped_column(JSON)
    cpu_millis: Mapped[int] = mapped_column(Integer)
    memory_bytes: Mapped[int] = mapped_column(BigInteger)
    disk_bytes: Mapped[int] = mapped_column(BigInteger)
    preparation_seconds: Mapped[int] = mapped_column(Integer)
    timeout_seconds: Mapped[int] = mapped_column(Integer)
    max_parallel: Mapped[int] = mapped_column(Integer)
    state_artifact_id: Mapped[str] = mapped_column(ForeignKey("artifacts.id"), index=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    workflow_paths: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)
    workflow_profiles: Mapped[dict] = mapped_column(JSON, default=dict, server_default="{}")
    repository_binding: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    revision: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    authorized_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)


class CIRouteRevision(Identity, Base):
    """Immutable configuration history; execution history keeps its original route ID."""

    __tablename__ = "ci_route_revisions"
    __table_args__ = (UniqueConstraint("route_id", "revision"),)
    route_id: Mapped[str] = mapped_column(ForeignKey("ci_routes.id"), index=True)
    revision: Mapped[int] = mapped_column(Integer)
    actor_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    action: Mapped[str] = mapped_column(String(30))
    configuration: Mapped[dict] = mapped_column(JSON)


class CIReservation(Identity, Base):
    """Durable decision; runner credentials are encrypted separately from Command/env."""

    __tablename__ = "ci_reservations"
    __table_args__ = (UniqueConstraint("route_id", "run_id", "run_attempt", "instance"),)
    route_id: Mapped[str] = mapped_column(ForeignKey("ci_routes.id"), index=True)
    route_revision: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    workflow_path: Mapped[str | None] = mapped_column(String(250), nullable=True)
    run_id: Mapped[int] = mapped_column(BigInteger)
    run_attempt: Mapped[int] = mapped_column(Integer)
    github_job_id: Mapped[int | None] = mapped_column(BigInteger)
    github_assignment_deadline: Mapped[datetime | None] = mapped_column(UTCDateTime())
    github_created_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    github_started_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    github_completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    github_pending_conclusion: Mapped[str | None] = mapped_column(String(50))
    github_outcome_deadline: Mapped[datetime | None] = mapped_column(UTCDateTime())
    instance: Mapped[str] = mapped_column(String(100))
    status: Mapped[str] = mapped_column(String(24), default="preparing", index=True)
    reason: Mapped[str | None] = mapped_column(String(100))
    label: Mapped[str] = mapped_column(String(100), unique=True)
    isolate_id: Mapped[str | None] = mapped_column(ForeignKey("isolates.id"), unique=True)
    command_id: Mapped[str | None] = mapped_column(ForeignKey("commands.id"), unique=True)
    runner_id: Mapped[int | None] = mapped_column(BigInteger)
    runner_cleanup_pending: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=false()
    )
    credentials: Mapped[str | None] = mapped_column(Text)
    deadline: Mapped[datetime] = mapped_column(UTCDateTime())
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime())
    lease_nonce: Mapped[str | None] = mapped_column(String(64))
    lease_until: Mapped[datetime | None] = mapped_column(UTCDateTime())
    next_check: Mapped[datetime] = mapped_column(UTCDateTime())
    check_requested: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    cleaned_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), index=True)

    def request_check(self, now):
        """Record an event-driven check even while a provider request is in flight."""
        self.check_requested = True
        self.next_check = min(self.next_check, now)

    @classmethod
    def check_request_values(cls, now):
        """Apply the same scheduling change in a bulk update."""
        due_at = literal(now, type_=UTCDateTime())
        return {
            cls.check_requested: True,
            cls.next_check: case((cls.next_check > due_at, due_at), else_=cls.next_check),
        }

    @hybrid_property
    def run_created_at(self):
        return self.github_created_at or self.created_at

    @run_created_at.expression
    def run_created_at(cls):
        return func.coalesce(cls.github_created_at, cls.created_at)


class GitHubDelivery(Base):
    __tablename__ = "github_deliveries"
    id: Mapped[str] = mapped_column(String(100), primary_key=True)
    payload_hash: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), index=True)
    completed_attempt: Mapped[str | None] = mapped_column(String(72), index=True)


OPERATION_ID_WHITESPACE = " \t\n\r\v\f"


def canonical_uuid(value):
    return str(UUID(str(value))) if value is not None else None


def is_canonical_sqlite_owner_key(value, normalized):
    return str(value).replace("-", "") == normalized.replace("-", "")


def normalize_billing_owner_key(value, *, sqlite):
    normalized = canonical_uuid(value)
    if sqlite and value is not None and not is_canonical_sqlite_owner_key(value, normalized):
        raise ValueError(
            "The owner's stored SQLite UUID must use lowercase hexadecimal for billing"
        )
    return normalized


def prepare_billing_owner_key(row, value):
    normalized = canonical_uuid(value)
    if value is None or is_canonical_sqlite_owner_key(value, normalized):
        return normalized
    state = inspect(row)
    if state.session is None:
        # Preserve the actual input until a session knows the target dialect, including merge().
        return str(value)
    sqlite = state.session.get_bind(mapper=state.mapper).dialect.name == "sqlite"
    return normalize_billing_owner_key(value, sqlite=sqlite)


class BillingUUID(TypeDecorator):
    impl = Uuid(as_uuid=False)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        return canonical_uuid(value)


class BillingOwnerUUID(BillingUUID):
    cache_ok = True

    def process_bind_param(self, value, dialect):
        return normalize_billing_owner_key(value, sqlite=dialect.name == "sqlite")


class BillingIdentity(Identity):
    id: Mapped[str] = mapped_column(BillingUUID(), primary_key=True, default=new_id)

    @validates("id")
    def normalize_id(self, _, value):
        return canonical_uuid(value)


class BillingText(TypeDecorator):
    impl = Text
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is not None and not isinstance(value, str):
            raise ValueError("Billing names, keys, operation IDs and comments must be text")
        return value


class TariffFields(MutableDict):
    def __ior__(self, other):
        # SQLAlchemy 2.0's MutableDict does not track the in-place dict union.
        self.update(other)
        return self


class TariffItem(BinaryExpression):
    """A JSON index operation whose result retains its position in the tariff."""

    inherit_cache = True


@compiles(TariffItem, "postgresql")
def postgres_tariff_item(item, compiler, **kwargs):
    # PostgreSQL supports equality on jsonb only. Convert the first projection
    # and leave the original JSON column and explicit scalar casts unchanged.
    value = compiler.visit_binary(item, **kwargs)
    if isinstance(item.type, TariffJSON) and item.type.depth == 1:
        return f"({value})::jsonb"
    return value


@compiles(TariffItem, "sqlite")
def sqlite_tariff_item(item, compiler, **kwargs):
    # Before SQLite 3.45 a JSON path must match the original Unicode escapes.
    # Match the decoded key but extract by fullkey, keeping bool and large int exact.
    entry = func.json_each(item.left).table_valued("key", "json", "fullkey", "type", "value")

    def quoted(expr):
        # The path parser treats even a backslash-escaped quote as a delimiter.
        return func.replace(func.replace(expr, r"\\", r"\u005c"), r"\"", r"\u0022")

    value = quoted(entry.c.json).op("->")(quoted(entry.c.fullkey))
    if isinstance(item.type, TariffJSON):
        # Restore the serializer's escapes in the result. JSON equality on
        # SQLite compares the encoded text, including literal backslashes.
        value = func.replace(func.replace(value, r"\u0022", r"\""), r"\u005c", r"\\")
    elif isinstance(item.type, String):
        # json_each.value rounds integers outside the signed 64-bit range.
        value = case((entry.c.type == "integer", value), else_=entry.c.value).cast(item.type)
    else:
        # Decimal prices are stored as text, including in numeric WHERE clauses.
        value = entry.c.value.cast(item.type)
    query = select(value).where(entry.c.key == item.right).correlate_except(entry)
    return compiler.process(query.scalar_subquery(), **kwargs)


class SQLiteTariffProjection(TypeDecorator):
    """Compare bound objects and arrays in the compact form produced by SQLite's ->."""

    impl = JSON
    cache_ok = True

    def bind_expression(self, bindvalue):
        return func.json(bindvalue)


def ordered_record(value):
    if isinstance(value, dict):
        return {key: ordered_record(value[key]) for key in sorted(value)}
    if isinstance(value, list):
        return [ordered_record(item) for item in value]
    return value


class TariffJSON(TypeDecorator):
    """Use the same JSON paths for a type's schema and its plans' values."""

    impl = JSON(none_as_null=True)
    cache_ok = True

    def __init__(self, depth=0):
        super().__init__()
        self.depth = depth

    def load_dialect_impl(self, dialect):
        if self.depth and dialect.name == "sqlite":
            return SQLiteTariffProjection(none_as_null=True)
        if self.depth and dialect.name == "postgresql":
            return JSONB(none_as_null=True)
        return super().load_dialect_impl(dialect)

    def process_bind_param(self, value, dialect):
        # SQLite compares JSON as text. Use the same key order for stored
        # records and query operands, retaining field and option display order.
        if dialect.name != "sqlite" or value is None:
            return value
        if self.depth:
            return ordered_record(value)
        return {name: ordered_record(item) for name, item in value.items()}

    class comparator_factory(TypeDecorator.Comparator, JSON.Comparator):
        def __getitem__(self, index):
            if isinstance(index, (tuple, list)):
                return reduce(getitem, index, self.expr)
            return TariffItem(
                self.expr,
                literal(index) if isinstance(index, (str, int)) else index,
                operators.json_getitem_op,
                type_=type(self.type)(self.type.depth + 1),
            )


class TariffValues(TariffJSON):
    """Encode decimals as JSON strings so their precision survives a round trip."""

    cache_ok = True

    def compare_values(self, x, y):
        if not isinstance(x, dict) or not isinstance(y, dict):
            return super().compare_values(x, y)
        return same_values(x, y)

    def map_projection(self, value, scalar):
        # JSON paths have a fixed shape: field / options / index / values / field.
        # Only the two field positions hold decimals. A key like "001" is text.
        if isinstance(value, list):
            return [map_option(option, scalar) for option in value]
        if isinstance(value, dict):
            transform = {1: map_variation, 3: map_option}.get(self.depth, map_values)
            return transform(value, scalar)
        return scalar(value) if self.depth in (1, 5) else value

    def process_bind_param(self, value, dialect):
        encoded = self.map_projection(
            value, lambda item: str(item) if isinstance(item, Decimal) else item
        )
        return super().process_bind_param(encoded, dialect)

    def process_result_value(self, value, dialect):
        return self.map_projection(
            value, lambda item: Decimal(item) if isinstance(item, str) else item
        )


class CatalogueRecord(BillingIdentity):
    def __setstate__(self, state):
        # Copying an ORM row keeps its published identity. Only a copy of
        # the field payload by itself is an editable draft.
        vars(self).update(state)
        if inspect(self).has_identity:
            self.map_variations(stored_terms)

    def map_variations(self, transform):
        # MutableDict tracks the top level only. Detach nested terms without
        # marking the row dirty when it changes between draft and published.
        attr = "field_types" if isinstance(self, TariffPlanType) else "field_values"
        # A missing mapping may itself have caused the validation rollback.
        fields = vars(self).get(attr) or {}
        for name, value in fields.items():
            if isinstance(value, dict):
                dict.__setitem__(fields, name, transform(value))


class TariffPlanType(CatalogueRecord, Base):
    __tablename__ = "tariff_plan_types"
    __table_args__ = (
        billing_uuid_check(),
        billing_text_check("name"),
        CheckConstraint("length(name) <= 200", name="name_length"),
    )
    name: Mapped[str] = mapped_column(BillingText())
    field_types: Mapped[dict[str, ScalarKind | dict]] = mapped_column(
        TariffFields.as_mutable(TariffJSON())
    )


DOCUMENTATION_SCHEMA_SCOPE = "billing_documentation_schema_scope"
DOCUMENTATION_BIND_SCOPE = "billing_documentation_bind_scope"
DOCUMENTATION_QUERY_CONNECTION = "billing_documentation_query_connection"
POSTGRES_DOCUMENTATION_TEMP_CONNECTION = "billing_documentation_postgres_temp_connection"
POSTGRES_DOCUMENTATION_RELATION = """
    SELECT n.nspname, c.relname, c.oid FROM pg_catalog.pg_class AS c
    JOIN pg_catalog.pg_namespace AS n ON n.oid = c.relnamespace
"""


@dataclass(frozen=True)
class DocumentationRelation:
    table_name: str | None
    schema: str | None = None
    identifier_name: str = "id"
    identifier_type: TypeEngine | None = field(default=None, compare=False)
    sqlite_storage: tuple[str, str] | None = None
    postgres_temp_connection: str | None = None
    postgres_relation_oid: int | None = None


class DocumentationSchemaScope(MapperProperty):
    """Carry the loaded schema through ORM merges without mapping another column."""

    def merge(
        self,
        _session,
        source_state,
        _source_dict,
        dest_state,
        _dest_dict,
        load,
        _recursive,
        _resolve_conflict_map,
    ):
        if load or DOCUMENTATION_SCHEMA_SCOPE in dest_state.info:
            return
        dest_state.info[DOCUMENTATION_SCHEMA_SCOPE] = source_state.info.get(
            DOCUMENTATION_SCHEMA_SCOPE
        )


class TariffFieldDocumentation(Base):
    __tablename__ = FIELD_DOCUMENTATION_TABLE
    __table_args__ = field_documentation_checks()

    id: Mapped[str] = mapped_column(BillingUUID(), primary_key=True, default=new_id)
    tariff_plan_type_id: Mapped[str] = mapped_column(
        ForeignKey("tariff_plan_types.id", ondelete="CASCADE"), index=True
    )
    field_name: Mapped[str] = mapped_column(BillingText())
    language_code: Mapped[str] = mapped_column(BillingText())
    comment: Mapped[str] = mapped_column(BillingText())
    plan_type: Mapped[TariffPlanType] = relationship(lazy="selectin")
    _schema_scope = DocumentationSchemaScope()

    @validates("id", "tariff_plan_type_id")
    def normalize_id(self, _, value):
        return canonical_uuid(value)


class TariffPlan(CatalogueRecord, Base):
    __tablename__ = "tariff_plans"
    __table_args__ = (
        UniqueConstraint("id", "tariff_plan_type_id"),
        UniqueConstraint("tariff_plan_type_id", "published_at", name=PUBLICATION_UNIQUE),
        *(
            CheckConstraint(sql, name=name).ddl_if(dialect=dialect)
            for dialect, (name, sql) in PUBLICATION_STORAGE_CHECKS.items()
        ),
        billing_uuid_check(),
        billing_text_check("name"),
        CheckConstraint("length(name) <= 200", name="name_length"),
    )
    name: Mapped[str] = mapped_column(BillingText())
    tariff_plan_type_id: Mapped[str] = mapped_column(ForeignKey("tariff_plan_types.id"), index=True)
    published_at: Mapped[datetime] = mapped_column(
        PUBLICATION_TIMESTAMP.evaluates_none(), default=utcnow
    )
    field_values: Mapped[dict[str, int | Decimal | bool | dict]] = mapped_column(
        TariffFields.as_mutable(TariffValues())
    )
    plan_type: Mapped[TariffPlanType] = relationship(lazy="selectin")

    @validates("tariff_plan_type_id")
    def normalize_type_id(self, _, value):
        return canonical_uuid(value)

    @validates("published_at")
    def normalize_publication(self, _, value):
        return normalize_utc(value)


@event.listens_for(TariffPlanType, "after_insert")
def check_selection_names(_, connection, row):
    # A legacy PostgreSQL encoding can map one Unicode character to another
    # without raising an error. The trigger extracts text, while JSON retains
    # the original escapes. The two sets of keys must agree before publication.
    if connection.dialect.name == "postgresql" and any(
        isinstance(kind, dict) and not name.isascii() for name, kind in row.field_types.items()
    ):
        names = select(func.json_object_keys(TariffPlanType.field_types)).where(
            TariffPlanType.id == row.id
        )
        if set(connection.scalars(names)) != row.field_types.keys():
            raise VariationEncodingError("Database encoding changes a variation name")


@event.listens_for(TariffPlanType.field_types, "set", retval=True)
@event.listens_for(TariffPlan.field_values, "set", retval=True)
def separate_tariff_fields(_row, value, previous, _initiator):
    # MutableDict reuses a mapped dictionary as-is. A new draft needs its own
    # terms so a rollback cannot unfreeze the original catalogue entry.
    if isinstance(value, TariffFields) and value is not previous:
        return deepcopy(value)
    return value


def protect_variations(row, *_):
    row.map_variations(stored_terms)


@event.listens_for(Session, "pending_to_persistent")
def publish_catalogue_row(_session, row):
    # Wait for the after_flush schema checks before freezing a draft.
    if isinstance(row, CatalogueRecord):
        row.map_variations(stored_terms)


@event.listens_for(Session, "persistent_to_transient")
def restore_catalogue_draft(_session, row):
    if isinstance(row, CatalogueRecord):
        row.map_variations(deepcopy)


for catalogue_model in (TariffPlanType, TariffPlan):
    # merge(load=False) has its own event, also used by SQLAlchemy MutableDict.
    for action in ("load", "refresh", "_sa_event_merge_wo_load"):
        event.listen(catalogue_model, action, protect_variations)
    # after_update also runs when equal copies replaced the data without issuing an UPDATE.
    event.listen(catalogue_model, "after_update", lambda _, _conn, row: protect_variations(row))


class UserTariffPlan(Base):
    __tablename__ = "user_tariff_plans"
    __table_args__ = (
        billing_uuid_check("user_id"),
        ForeignKeyConstraint(
            ("tariff_plan_id", "tariff_plan_type_id"),
            ("tariff_plans.id", "tariff_plans.tariff_plan_type_id"),
        ),
    )
    user_id: Mapped[str] = mapped_column(
        BillingOwnerUUID(), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    tariff_plan_type_id: Mapped[str] = mapped_column(BillingUUID(), primary_key=True)
    tariff_plan_id: Mapped[str] = mapped_column(BillingUUID(), index=True)
    tariff_plan: Mapped[TariffPlan] = relationship(lazy="selectin")
    user: Mapped[User] = relationship(lazy="raise")

    @validates("tariff_plan_type_id", "tariff_plan_id")
    def normalize_id(self, _, value):
        return canonical_uuid(value)

    @validates("user_id")
    def normalize_owner_id(self, _, value):
        return prepare_billing_owner_key(self, value)


def check_bulk_write(table):
    if table in (TariffPlanType.__table__, TariffPlan.__table__):
        raise InvalidRequestError("Write tariff types and plans through mapped instances")


def billing_write_table(state):
    # A DML RETURNING statement can be wrapped in select(...).from_statement(...)
    # or address an ORM/Core alias of the mapped table.
    statement = state.statement.element if state.is_from_statement else state.statement
    table = getattr(statement, "table", None)
    return getattr(table, "original", table)


@event.listens_for(Session, "do_orm_execute")
def require_tariff_unit_of_work(state):
    if state.is_insert or state.is_update:
        for mapper in state.all_mappers:
            check_bulk_write(mapper.local_table)
    # A Core insert can target the same table without an ORM mapper.
    if state.is_insert:
        check_bulk_write(billing_write_table(state))


def validate_tariff_field_name_encoding(name: str):
    if "\0" in name or any("\ud800" <= char <= "\udfff" for char in name):
        raise ValueError("Tariff field names must be valid Unicode without NUL")


@event.listens_for(Session, "before_flush")
def validate_billing_input(session: Session, flush_context, _instances):
    pending = session.new
    dirty = session.dirty
    plans = []
    for row in (pending | dirty) - session.deleted:
        if isinstance(row, (UserTariffPlan, UserTariffSelection, PaymentAccount)):
            fields = ("user_id", "company_id") if isinstance(row, PaymentAccount) else ("user_id",)
            state = inspect(row)
            for name in fields:
                value = state.dict.get(name)
                if value != canonical_uuid(value):
                    setattr(row, name, value)
        elif isinstance(row, TariffPlanType):
            if row not in pending and not inspect(row).attrs.field_types.history.has_changes():
                continue
            if row.field_types is None:
                raise ValueError("Tariff plan type requires a field schema")
            for name, kind in row.field_types.items():
                if not isinstance(name, str) or not name.strip():
                    raise ValueError("Tariff field names must be nonempty strings")
                validate_tariff_field_name_encoding(name)
                if isinstance(kind, dict):
                    if len(name.encode()) > MAX_VARIATION_NAME_BYTES:
                        raise ValueError("Variation name too long for a selection key")
                    if DEFINITION.validate_python(kind).model_dump() != kind:
                        raise ValueError("Variation field and option names must be trimmed")
                elif not isinstance(kind, str) or kind not in SCALARS:
                    raise ValueError(f"Unsupported tariff field type for {name!r}")
        elif isinstance(row, TariffPlan):
            if row in pending or inspect(row).attrs.field_values.history.has_changes():
                if row.field_values is None:
                    raise ValueError("Tariff values must include exactly the declared fields")
                for name, value in row.field_values.items():
                    if not isinstance(name, str):
                        raise ValueError("Tariff field names must be strings")
                    validate_tariff_field_name_encoding(name)
                    if isinstance(value, dict):
                        StoredVariation.model_validate(value)
                    elif type(value) not in SCALARS.values():
                        raise ValueError(f"Tariff field {name!r} must be int, decimal or bool")
            plans.append(row)
    flush_context.attributes["tariff_changes"] = plans
    # Selections are created by triggers, without an ORM relationship. Save
    # edits at the original key before an ownership change cascades to them.
    changed = {type(row) for row in dirty}
    for parent, choice in SELECTION_MODEL.items():
        if parent in changed and choice in changed:
            # SQLAlchemy 2.1 renamed the unit-of-work action used in 2.0.
            save = getattr(unitofwork, "_SaveUpdateAll", None) or unitofwork.SaveUpdateAll
            flush_context.dependencies.add(
                (save(flush_context, choice.__mapper__), save(flush_context, parent.__mapper__))
            )


@event.listens_for(Session, "after_flush")
def validate_stored_tariffs(session: Session, flush_context):
    plans = flush_context.attributes["tariff_changes"]
    if not plans:
        return
    # Types are immutable. Read the exact schema referenced by the stored plan
    # instead of using a possibly stale relationship on the inserting session.
    connection = session.connection(bind_arguments={"mapper": TariffPlan})
    rows = connection.execute(
        select(TariffPlanType.field_types, TariffPlan.field_values)
        .join_from(TariffPlan, TariffPlanType)
        .where(TariffPlan.id.in_([plan.id for plan in plans]))
    )
    for schema, values in rows:
        validate_values(schema, values)


def documentation_connection_scope(connection, identifier, translated):
    if identifier is None:
        return DocumentationRelation(None)
    table = identifier.table
    namespace = table.schema
    table_name = table.name
    if namespace in translated:
        namespace = translated[namespace] or connection.dialect.default_schema_name
    storage = None
    temp_connection = None
    relation_oid = None
    if connection.dialect.name == "sqlite":
        if namespace is None:
            namespace = sqlite_documentation_schema(connection, table_name)
        if namespace is not None:
            storage = sqlite_documentation_storage(connection, namespace)
    elif connection.dialect.name == "postgresql":
        preparer = connection.dialect.identifier_preparer
        relation = preparer.format_table(table, use_schema=False)
        if namespace is not None:
            relation = f"{preparer.quote_schema(namespace)}.{relation}"
        location = connection.execute(
            text(
                POSTGRES_DOCUMENTATION_RELATION + "WHERE c.oid = pg_catalog.to_regclass(:relation)"
            ),
            {"relation": relation},
        ).one_or_none()
        if location is not None:
            namespace, table_name, relation_oid = location
            if namespace.startswith("pg_temp_"):
                temp_connection = connection.info.setdefault(
                    POSTGRES_DOCUMENTATION_TEMP_CONNECTION, new_id()
                )
    return DocumentationRelation(
        table_name,
        namespace,
        identifier.name,
        identifier.type,
        storage,
        temp_connection,
        relation_oid,
    )


def documentation_selectable_identifier(selectable):
    mapped = TariffFieldDocumentation.__table__.c.id
    if isinstance(selectable, Table):
        return selectable.c.get(mapped.key, mapped)
    identifier = selectable.corresponding_column(mapped)
    if identifier is None:
        identifier = selectable.exported_columns.get(mapped.key, mapped)
    # An ORM alias can read a physical table different from its mapper's table.
    sources = {
        (column.table, column.name): column
        for column in identifier.proxy_set
        if isinstance(getattr(column, "table", None), Table)
    }
    return next(iter(sources.values())) if len(sources) == 1 else None


def preferred_documentation_relation(scopes):
    # Prefer the mapped UUID codec when reflected aliases describe the same key.
    return next(
        (scope for scope in scopes if isinstance(scope.identifier_type, BillingUUID)),
        scopes[0],
    )


def documentation_statement_identifier(source):
    if isinstance(source, SelectStatementGrouping):
        return documentation_statement_identifier(source.element)
    if isinstance(source, CompoundSelect):
        # Compound SELECT exports the first branch's columns. Inspect each branch for lineage.
        identifiers = {documentation_statement_identifier(branch) for branch in source.selects}
        return next(iter(identifiers)) if len(identifiers) == 1 else None
    if isinstance(source, (SelectBase, UpdateBase)) and not isinstance(source, TextualSelect):
        return documentation_selectable_identifier(source)
    return None


def documentation_load_scope(state, context, resolve):
    mapped = TariffFieldDocumentation.__table__
    if context.refresh_state is not None:
        return resolve(mapped.c.id)
    statement = context.user_passed_query
    if isinstance(statement, FromStatement):
        return resolve(documentation_statement_identifier(statement.element))
    selectables = {
        entity.selectable
        for entity in context.compile_state._entities
        if getattr(entity, "mapper", None) is state.mapper
    }
    scopes = [
        resolve(documentation_selectable_identifier(selectable))
        for selectable in selectables or (mapped,)
    ]
    if len(set(scopes)) == 1:
        return preferred_documentation_relation(scopes)
    if context.populate_existing:
        # This mode can retain a path from an older query. Do not guess between relations.
        return DocumentationRelation(None)
    selectable = state.load_path.path[-1].selectable
    return resolve(documentation_selectable_identifier(selectable))


@event.listens_for(TariffFieldDocumentation, "after_insert", raw=True)
def remember_inserted_documentation_schema(_mapper, connection, state):
    translated = connection.get_execution_options().get("schema_translate_map") or {}
    state.info[DOCUMENTATION_SCHEMA_SCOPE] = documentation_connection_scope(
        connection, TariffFieldDocumentation.__table__.c.id, translated
    )
    state.session.info.setdefault(DOCUMENTATION_BIND_SCOPE, WeakKeyDictionary())[state] = (
        documentation_origin_binding(connection)
    )


def documentation_origin_binding(connection):
    engine = connection.engine
    while isinstance(engine, OptionEngine):
        engine = engine._proxied
    return ref(engine), ref(connection.engine.pool)


@event.listens_for(Session, "do_orm_execute")
def mark_documentation_query(execution: ORMExecuteState):
    if TariffFieldDocumentation.__mapper__ in execution.all_mappers:
        execution.update_execution_options(**{DOCUMENTATION_QUERY_CONNECTION: {}})


@event.listens_for(Engine, "before_cursor_execute")
def remember_documentation_query_connection(connection, _cursor, _sql, _params, context, _many):
    capture = context.execution_options.get(DOCUMENTATION_QUERY_CONNECTION)
    if capture is not None:
        capture["connection"] = connection


@event.listens_for(TariffFieldDocumentation, "load", raw=True)
@event.listens_for(TariffFieldDocumentation, "refresh", raw=True)
def remember_documentation_schema(state, context, *_):
    if context is None:
        return
    if DOCUMENTATION_BIND_SCOPE not in context.attributes:
        capture = context.execution_options.get(DOCUMENTATION_QUERY_CONNECTION, {})
        connection = capture.get("connection")
        if connection is None:
            connection = context.session.connection(bind_arguments=context.bind_arguments)
        statement_options = context.user_passed_query.get_execution_options()
        bound_options = connection.get_execution_options()
        option = "schema_translate_map"
        translated = (
            context.execution_options.get(
                option, bound_options.get(option, statement_options.get(option))
            )
            or {}
        )
        context.attributes[DOCUMENTATION_BIND_SCOPE] = (
            connection,
            translated,
            documentation_origin_binding(connection),
        )
    connection, translated, binding = context.attributes[DOCUMENTATION_BIND_SCOPE]

    def resolve(identifier):
        key = DOCUMENTATION_SCHEMA_SCOPE, identifier
        if key not in context.attributes:
            context.attributes[key] = documentation_connection_scope(
                connection, identifier, translated
            )
        return context.attributes[key]

    state.info[DOCUMENTATION_SCHEMA_SCOPE] = documentation_load_scope(state, context, resolve)
    context.session.info.setdefault(DOCUMENTATION_BIND_SCOPE, WeakKeyDictionary())[state] = binding


def documentation_state_pool(session, state):
    origin = session.info.get(DOCUMENTATION_BIND_SCOPE, {}).get(state)
    if origin is not None:
        engine, pool = (reference() for reference in origin)
        return engine.pool if engine is not None else pool
    # A merged or reattached snapshot has the destination session's binding.
    return session.get_bind(mapper=TariffFieldDocumentation).engine.pool


def documentation_lookup_id(value, sql_type):
    # A reflected UUID may load as a UUID object while the mapped key loads as a string.
    if isinstance(sql_type, Uuid) and sql_type.as_uuid:
        return UUID(str(value))
    if isinstance(sql_type, (BillingUUID, Uuid)):
        return canonical_uuid(value)
    return value


def postgres_documentation_location(connection, scope):
    if scope.postgres_temp_connection is not None and (
        connection.info.get(POSTGRES_DOCUMENTATION_TEMP_CONNECTION)
        != scope.postgres_temp_connection
    ):
        return None
    return connection.execute(
        text(POSTGRES_DOCUMENTATION_RELATION + "WHERE c.oid = :oid"),
        {"oid": scope.postgres_relation_oid},
    ).one_or_none()


def postgres_documentation_matches(connection, table, relation_oid):
    relation = connection.dialect.identifier_preparer.format_table(table)
    return (
        connection.scalar(
            text("SELECT pg_catalog.to_regclass(:relation)::oid"), {"relation": relation}
        )
        == relation_oid
    )


def documentation_lookup_column(connection, scope):
    if scope is None:
        return TariffFieldDocumentation.id, {}
    if scope.table_name is None:
        return None
    namespace, table_name = scope.schema, scope.table_name
    if scope.sqlite_storage is not None:
        namespace = sqlite_documentation_lookup_schema(connection, scope.sqlite_storage, table_name)
        if namespace is None:
            return None
    if scope.postgres_relation_oid is not None:
        location = postgres_documentation_location(connection, scope)
        if location is None:
            return None
        namespace, table_name, _ = location
    physical = table(
        table_name,
        sql_column(
            scope.identifier_name, scope.identifier_type or TariffFieldDocumentation.id.type
        ),
        schema=namespace,
    )
    return physical.c[scope.identifier_name], {"schema_translate_map": {}}


def missing_documentation_states(connection, scope, states):
    relation_oid = scope.postgres_relation_oid if scope is not None else None
    # Retry from the same OID if a concurrent rename invalidates its first location.
    for _ in range(2 if relation_oid is not None else 1):
        lookup = documentation_lookup_column(connection, scope)
        if lookup is None:
            return ()
        identifier, options = lookup
        documents = defaultdict(list)
        for state in states:
            documents[documentation_lookup_id(state.identity[0], identifier.type)].append(state)
        ids = tuple(documents)
        savepoint = connection.begin_nested() if relation_oid is not None else nullcontext()
        try:
            with savepoint:
                for start in range(0, len(ids), 500):
                    statement = select(identifier).where(identifier.in_(ids[start : start + 500]))
                    for saved_id in connection.scalars(statement, execution_options=options):
                        documents.pop(documentation_lookup_id(saved_id, identifier.type), None)
                if relation_oid is None or postgres_documentation_matches(
                    connection, identifier.table, relation_oid
                ):
                    return [state for aliases in documents.values() for state in aliases]
        except DBAPIError as error:
            if (
                relation_oid is None
                or error.connection_invalidated
                or postgres_documentation_matches(connection, identifier.table, relation_oid)
            ):
                raise
    return ()


def cascaded_field_documentation(session: Session):
    document_states = [
        state
        for state in session.identity_map.all_states()
        if state.mapper.class_ is TariffFieldDocumentation
    ]
    if not document_states:
        return ()
    connection = session.connection(bind_arguments={"mapper": TariffPlanType})
    scopes = defaultdict(list)
    for state in document_states:
        if documentation_state_pool(session, state) is connection.engine.pool:
            scopes[state.info.get(DOCUMENTATION_SCHEMA_SCOPE)].append(state)
    missing = []
    # Check the stored rows so deferred foreign keys and documents moved in this flush work alike.
    for scope, states in scopes.items():
        if scope is not None:
            scope = preferred_documentation_relation(
                [state.info[DOCUMENTATION_SCHEMA_SCOPE] for state in states]
            )
        missing.extend(missing_documentation_states(connection, scope, states))
    return missing


@event.listens_for(Session, "after_flush_postexec")
def mark_cascaded_billing_rows_deleted(session: Session, flush_context):
    for account in flush_context.attributes.get("accounts_to_expire", ()):
        # The caller's collection can omit links that were inserted or retained by the database.
        expire_account_tariffs(session, account)
    if "accounts_excluded_from_tariff_expiry" in flush_context.attributes:
        expire_loaded_account_tariffs(
            session, exclude=flush_context.attributes["accounts_excluded_from_tariff_expiry"]
        )
    expire_replaced_account_links(session, flush_context.attributes.get("replaced_account_ids", ()))
    deleted_users = {
        state.identity[0]
        for state, (deleted, list_only) in flush_context.states.items()
        if state.mapper.class_ is User and deleted and not list_only
    }
    deleted_accounts = {
        state.identity[0]
        for state, (deleted, list_only) in flush_context.states.items()
        if state.mapper.class_ is PaymentAccount and deleted and not list_only
    }
    deleted_types = any(
        state.mapper.class_ is TariffPlanType and deleted and not list_only
        for state, (deleted, list_only) in flush_context.states.items()
    )
    removed_assignments = flush_context.attributes.get("removed_assignments", ())
    if deleted_users:
        # The legacy SQLite owner column stores case-sensitive text. Billing IDs are lowercase.
        sqlite = session.get_bind(mapper=User).dialect.name == "sqlite"
        deleted_users = {
            canonical_uuid(key)
            for key in deleted_users
            if not sqlite or is_canonical_sqlite_owner_key(key, canonical_uuid(key))
        }
    if deleted_users or deleted_accounts or deleted_types or removed_assignments:
        # ON DELETE and ON UPDATE both vacate the old selection keys.
        deleted_owners = {
            UserTariffPlan: deleted_users,
            UserTariffSelection: deleted_users,
            PaymentAccountTariffPlan: deleted_accounts,
            PaymentAccountTariffSelection: deleted_accounts,
        }
        states = [
            state
            for state in session.identity_map.all_states()
            if state.identity[0] in deleted_owners.get(state.mapper.class_, ())
            or (state.mapper.class_, state.identity[:2]) in removed_assignments
        ]
        if deleted_types:
            states.extend(cascaded_field_documentation(session))
        for state in states:
            record_billing_delete(session, state)
        # Drop the keys now and let the ORM restore the deleted states on rollback.
        session._remove_newly_deleted(states)
    # A regular flush updates only the instance that was edited. Reconcile
    # other copies even if the writer has already left the weak identity map.
    written = {state.mapper.class_ for state in flush_context.states} & ASSIGNMENT_MODELS
    if written:
        aliases = {
            state.mapper.class_
            for state in (*flush_context.states, *session.identity_map.all_states())
            if state.identity_token is not None
        }
        for model in written & (aliases | {PaymentAccountTariffPlan}):
            sync_loaded_assignments(
                session,
                current_billing_changes(session),
                model,
                collections_only=model not in aliases,
            )


class PaymentAmount(TypeDecorator):
    """Store exact amounts. Explicit SQL operands use PaymentAmount units.

    SQLite's generic SQL functions see integer millionths.
    """

    impl = Numeric(18, 6).with_variant(BigInteger(), "sqlite")
    cache_ok = True

    class Comparator(TypeDecorator.Comparator):
        def check_scale(self, op, operands):
            if op in (operators.mul, operators.truediv, operators.floordiv, operators.mod):
                raise TypeError(
                    "Use Decimal arithmetic on loaded payment amounts for this operation"
                )
            for operand in operands:
                # RETURNING compilation compares physical columns from the same table.
                if (
                    op in (operators.eq, operators.ne)
                    and isinstance(operand, Column)
                    and operand.table is getattr(self.expr, "table", None)
                ):
                    continue
                sql_type = getattr(operand, "type", None)
                if (
                    sql_type is not None
                    and not isinstance(sql_type, PaymentAmount)
                    and not isinstance(operand, Null)
                ):
                    raise TypeError("Use PaymentAmount SQL operands or Python Decimal values")

        def operate(self, op, *other, **kwargs):
            if op not in (operators.in_op, operators.not_in_op):
                self.check_scale(op, other)
                return super().operate(op, *other, **kwargs)
            # SQLAlchemy gives literal lists and subqueries their operand types here.
            expression = super().operate(op, *other, **kwargs)
            right = expression.right
            if isinstance(right, Grouping):
                right = right.element
            self.check_scale(op, right.clauses if isinstance(right, ClauseList) else (right,))
            return expression

        def reverse_operate(self, op, other, **kwargs):
            self.check_scale(op, (other,))
            return super().reverse_operate(op, other, **kwargs)

    comparator_factory = Comparator

    def compare_values(self, x, y):
        if type(x) is not type(y):
            return False
        if isinstance(x, Decimal):
            return x.is_finite() and y.is_finite() and x == y
        return super().compare_values(x, y)

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        if not isinstance(value, Decimal) or not value.is_finite():
            raise ValueError("Payment amounts must be finite Decimals")
        if value.copy_abs() >= Decimal("1000000000000"):
            raise ValueError("Payment amount exceeds NUMERIC(18, 6)")
        with localcontext(Context(prec=19)):
            quantized = value.quantize(Decimal("0.000001"))
            if quantized != value:
                raise ValueError("Payment amounts support up to six fractional digits")
            return int(quantized.scaleb(6)) if dialect.name == "sqlite" else quantized

    def process_result_value(self, value, dialect):
        if value is not None and dialect.name == "sqlite":
            return Decimal(value).scaleb(-6, context=Context(prec=19))
        return value


def payment_amount_checks(column):
    return (
        CheckConstraint(
            f"typeof({column}) = 'integer' AND "
            f"{column} BETWEEN -999999999999999999 AND 999999999999999999",
            name=f"{column}_storage",
        ).ddl_if(dialect="sqlite"),
        CheckConstraint(f"{column} <> 'NaN'", name=f"{column}_finite").ddl_if(dialect="postgresql"),
    )


class PaymentAccount(BillingIdentity, Base):
    __tablename__ = "payment_accounts"
    __table_args__ = (
        billing_uuid_check(),
        billing_uuid_check("user_id", nullable=True),
        billing_uuid_check("company_id", nullable=True),
        owner_check(),
        CheckConstraint("balance >= 0", name="nonnegative_balance"),
        *payment_amount_checks("balance"),
    )
    user_id: Mapped[str | None] = mapped_column(
        BillingOwnerUUID(), ForeignKey("users.id"), index=True
    )
    company_id: Mapped[str | None] = mapped_column(
        BillingOwnerUUID(), ForeignKey("companies.id"), index=True
    )
    balance: Mapped[Decimal] = mapped_column(PaymentAmount(), server_default="0")
    user: Mapped[User | None] = relationship(lazy="raise")
    company: Mapped[Company | None] = relationship(lazy="raise")
    tariff_assignments: Mapped[list["PaymentAccountTariffPlan"]] = relationship(
        back_populates="payment_account",
        passive_deletes="all",
        lazy="raise",
    )

    @validates("user_id", "company_id")
    def normalize_owner_id(self, _, value):
        return prepare_billing_owner_key(self, value)


class PaymentAccountTariffPlan(Base):
    __tablename__ = "payment_account_tariff_plans"
    __table_args__ = (
        ForeignKeyConstraint(
            ("tariff_plan_id", "tariff_plan_type_id"),
            ("tariff_plans.id", "tariff_plans.tariff_plan_type_id"),
        ),
    )
    payment_account_id: Mapped[str] = mapped_column(
        BillingUUID(), ForeignKey("payment_accounts.id", ondelete="CASCADE"), primary_key=True
    )
    tariff_plan_type_id: Mapped[str] = mapped_column(BillingUUID(), primary_key=True)
    tariff_plan_id: Mapped[str] = mapped_column(BillingUUID(), index=True)
    payment_account: Mapped[PaymentAccount] = relationship(
        back_populates="tariff_assignments", lazy="raise"
    )
    tariff_plan: Mapped[TariffPlan] = relationship(lazy="selectin")

    @validates("payment_account_id", "tariff_plan_type_id", "tariff_plan_id")
    def normalize_id(self, _, value):
        return canonical_uuid(value)


BILLING_TRANSACTION_CHANGES = "billing_transaction_changes"


@dataclass(frozen=True)
class AuthoredTariffLink:
    link: PaymentAccountTariffPlan
    values: dict[str, str | PaymentAccount | TariffPlan]


@dataclass
class BillingTransactionChanges:
    account_ids: set[str] = field(default_factory=set)
    replaced_account_ids: set[str] = field(default_factory=set)
    seeded_tariff_types: set[str] = field(default_factory=set)
    assignment_connections: dict[type, Connection] = field(default_factory=dict)
    refresh_tariff_collections: bool = False
    inserted_states: set[InstanceState] = field(default_factory=set)
    authored_tariff_links: dict[InstanceState, AuthoredTariffLink | None] = field(
        default_factory=dict
    )
    loaded_tariff_owners: dict[tuple[InstanceState, str], PaymentAccount] = field(
        default_factory=dict
    )
    detached_tariff_accounts: set[InstanceState] = field(default_factory=set)
    original_keys: dict[InstanceState, tuple | None] = field(default_factory=dict)
    loaded_keys: dict[InstanceState, tuple[tuple, tuple]] = field(default_factory=dict)
    # Map affected keys to their prior identity. Reloads of new or replaced rows are temporary.
    row_origins: dict[tuple, tuple | None] = field(default_factory=dict)
    rolled_back: bool = False

    def assignment_connection(self, session, model):
        # During savepoint rollback the session cannot acquire another connection.
        return self.assignment_connections.get(model) or session.connection(
            bind_arguments={"mapper": model}
        )


def current_billing_changes(session: Session):
    transaction = session.get_nested_transaction() or session.get_transaction()
    changes = session.info.setdefault(BILLING_TRANSACTION_CHANGES, {})
    return changes.setdefault(transaction, BillingTransactionChanges())


def active_billing_changes(session: Session):
    changes = session.info.get(BILLING_TRANSACTION_CHANGES)
    transaction = session.get_nested_transaction() or session.get_transaction()
    while changes and transaction is not None:
        posted = changes.get(transaction)
        if posted is not None:
            yield posted
        transaction = transaction.parent


@event.listens_for(Session, "persistent_to_detached")
def remember_detached_tariff_account(session: Session, row):
    if isinstance(row, PaymentAccount):
        state = inspect(row)
        for posted in active_billing_changes(session):
            if posted.seeded_tariff_types and "tariff_assignments" in state.dict:
                posted.detached_tariff_accounts.add(state)


def billing_row_key(key):
    # A trigger acts on the physical assignment and all its choices, regardless
    # of the identity token used to read any one copy in this session.
    model, identity, _ = key
    if model in SELECTION_MODEL or model in SELECTION_PARENT:
        return model, identity, None
    return key


def selection_parent_key(key):
    model, identity, _ = key
    return SELECTION_PARENT[model], identity[:2], None


def billing_row_origin(changes: BillingTransactionChanges, key):
    if key is None:
        return None
    lookup = billing_row_key(key)
    if lookup in changes.row_origins:
        origin = changes.row_origins[lookup]
        # Restore each copy under its own token, including after an owner change.
        return (*origin[:2], key[2]) if origin is not None else None
    # A trigger or FK cascade populated this key. Rollback must discard
    # choices read at the destination of an insert or owner change.
    if key[0] in SELECTION_PARENT:
        parent = selection_parent_key(key)
        if billing_row_origin(changes, parent) != parent:
            return None
    if key[0] is PaymentAccountTariffPlan and key[1][1] in changes.seeded_tariff_types:
        return None
    return key


def merge_billing_changes(parent: BillingTransactionChanges, child: BillingTransactionChanges):
    parent.account_ids.update(child.account_ids)
    parent.replaced_account_ids.update(child.replaced_account_ids)
    parent.refresh_tariff_collections |= child.refresh_tariff_collections
    parent.inserted_states.update(child.inserted_states)
    parent.authored_tariff_links.update(child.authored_tariff_links)
    parent.loaded_tariff_owners.update(child.loaded_tariff_owners)
    parent.detached_tariff_accounts.update(child.detached_tariff_accounts)
    for state, original_key in child.original_keys.items():
        if state in parent.original_keys or state in parent.inserted_states:
            continue
        if state in child.loaded_keys:
            loaded_key, origin = child.loaded_keys[state]
            earlier = billing_row_origin(parent, origin)
            if earlier is None:
                parent.inserted_states.add(state)
                continue
            parent.loaded_keys[state] = (loaded_key, earlier)
            original_key = loaded_key if loaded_key == earlier else None
        parent.original_keys[state] = original_key
    parent.row_origins.update(
        {key: billing_row_origin(parent, origin) for key, origin in child.row_origins.items()}
    )
    parent.seeded_tariff_types.update(child.seeded_tariff_types)
    parent.assignment_connections.update(child.assignment_connections)


@event.listens_for(Session, "after_commit")
def commit_billing_changes(session: Session):
    changes = session.info.get(BILLING_TRANSACTION_CHANGES)
    if changes:
        transaction = session.get_nested_transaction() or session.get_transaction()
        posted = changes.pop(transaction, None)
        if posted is not None and transaction.parent is not None:
            parent = changes.setdefault(transaction.parent, BillingTransactionChanges())
            merge_billing_changes(parent, posted)


@event.listens_for(Session, "after_rollback")
def mark_billing_rollback(session: Session):
    transaction = session.get_nested_transaction() or session.get_transaction()
    changes = session.info.get(BILLING_TRANSACTION_CHANGES, {}).get(transaction)
    if changes is not None:
        changes.rolled_back = True
        for state in changes.inserted_states:
            account = state.object
            if (
                isinstance(account, PaymentAccount)
                and session.identity_map.get(state.key) is account
            ):
                # The active account may differ from an authored link's original backreference.
                remember_loaded_tariff_owners(changes, account, state)


def discard_billing_state(session: Session, state: InstanceState):
    row = state.object
    if row is not None and state.session is session:
        session.expunge(row)
    else:
        # ORM rollback can restore a detached state at its previous identity key.
        session.identity_map.safe_discard(state)


def restore_billing_key(session: Session, state: InstanceState, original_key):
    row = state.object
    attached = row is not None and state.session is session and (state.persistent or state.deleted)
    occupant = session.identity_map.get(original_key) if original_key is not None else None
    if original_key is not None and attached and (occupant is None or occupant is row):
        # Use the outer scope's key and the ORM's normal rollback path for deleted states.
        state.key = original_key
        if state.deleted:
            session._update_impl(state, revert_deletion=True)
        elif occupant is None:
            session.identity_map.add(state)
        session.expire(row)
        # An outer savepoint can still own the row just restored in this one.
        remember_reloaded_billing_state(state, None)
        return
    discard_billing_state(session, state)
    if original_key is not None and state.session is None:
        # Keep its old key available to a surviving parent that tracked the inserted row.
        state.key = original_key


def expire_replaced_account_links(session: Session, account_ids):
    if not account_ids:
        return
    for link in session.identity_map.values():
        if not isinstance(link, PaymentAccountTariffPlan):
            continue
        state = inspect(link)
        account_id = state.identity[0]
        if account_id not in account_ids:
            continue
        # A row switch keeps the FK but replaces the object behind that identity.
        account = session.identity_map.get(session.identity_key(PaymentAccount, account_id))
        if state.dict.get("payment_account", account) is not account:
            session.expire(link, ["payment_account"])


def remember_loaded_tariff_owners(changes, account: PaymentAccount, state: InstanceState):
    account_id = state.identity[0]
    changes.loaded_tariff_owners.update(
        ((inspect(link), account_id), account) for link in state.dict.get("tariff_assignments", ())
    )


def expire_account_tariffs(session: Session, account: PaymentAccount):
    state = inspect(account)
    for posted in active_billing_changes(session):
        if state in posted.inserted_states:
            # Keep the collection with this account instance, even if its links span savepoints.
            remember_loaded_tariff_owners(posted, account, state)
            break
    session.expire(account, ["tariff_assignments"])


def expire_loaded_account_tariffs(session: Session, *, exclude=()):
    for account in session.identity_map.values():
        if (
            isinstance(account, PaymentAccount)
            and account not in exclude
            and "tariff_assignments" in inspect(account).dict
        ):
            expire_account_tariffs(session, account)


def remove_rolled_back_tariff_links(changes: BillingTransactionChanges):
    implicit = changes.inserted_states.copy()
    authored = defaultdict(list)
    authored_owners = {}
    for link_state, draft in changes.authored_tariff_links.items():
        if draft is None:
            continue
        implicit.discard(link_state)
        account = changes.loaded_tariff_owners.get(
            (link_state, draft.values["payment_account_id"]), draft.values.get("payment_account")
        )
        if account is not None and link_state in changes.inserted_states:
            account_state = inspect(account)
            authored[account_state].append(draft)
            authored_owners[link_state] = account_state

    for state in changes.inserted_states | changes.detached_tariff_accounts:
        account = state.object
        if not isinstance(account, PaymentAccount):
            continue
        assignments = state.dict.get("tariff_assignments", ())
        retained = [
            link
            for link in assignments
            if (link_state := inspect(link)) not in implicit
            and authored_owners.get(link_state, state) is state
        ]
        if state in changes.inserted_states:
            # Internal expiration may have removed the whole collection, including draft links.
            for draft in authored.get(state, ()):
                inspect(draft.link).dict.pop("tariff_plan", None)
                for name, value in (draft.values | {"payment_account": account}).items():
                    set_committed_value(draft.link, name, value)
                if draft.link not in retained:
                    retained.append(draft.link)
        if retained != list(assignments):
            # An account can be added to a session again after rollback. Keep its explicit inputs
            # and discard links read back from the rolled-back trigger.
            set_committed_value(account, "tariff_assignments", retained)


@event.listens_for(Session, "after_transaction_end")
def discard_rolled_back_billing_changes(session: Session, transaction):
    changes = session.info.get(BILLING_TRANSACTION_CHANGES)
    posted = changes.pop(transaction, None) if changes else None
    if posted is None:
        return
    if not posted.rolled_back:
        # SQLAlchemy closes descendants before rolling back an ancestor's snapshot.
        if transaction.parent is not None:
            # Restore deleted rows as part of that snapshot. Reattaching them
            # after the root transaction closes would implicitly begin another.
            transaction.parent._deleted.update(transaction._deleted)
            parent = changes.setdefault(transaction.parent, BillingTransactionChanges())
            merge_billing_changes(parent, posted)
        return
    if transaction.parent is not None:
        # Rows and collections loaded after the write have no pre-write snapshot.
        for model in posted.assignment_connections:
            sync_loaded_assignments(session, posted, model)
    remove_rolled_back_tariff_links(posted)
    for state in posted.inserted_states:
        discard_billing_state(session, state)
    # Vacate changed keys before restoring any of them. Two states can exchange keys.
    for state, original_key in posted.original_keys.items():
        if state.key != original_key or state.session is not session:
            session.identity_map.safe_discard(state)
    for state, original_key in posted.original_keys.items():
        if state not in posted.inserted_states:
            restore_billing_key(session, state, original_key)
    expire_replaced_account_links(session, posted.replaced_account_ids)
    if posted.seeded_tariff_types or posted.refresh_tariff_collections:
        expire_loaded_account_tariffs(session)
        if transaction.parent is not None:
            # A collection reloaded after this rollback can reflect uncommitted parent edits.
            parent = changes.setdefault(transaction.parent, BillingTransactionChanges())
            parent.refresh_tariff_collections = True
    for account_id in posted.account_ids:
        account = session.identity_map.get(session.identity_key(PaymentAccount, account_id))
        if account is not None:
            session.expire(account)


SQLITE_SAVEPOINT_WITHOUT_BEGIN = "billing_sqlite_savepoint_without_begin"


def sqlite_supports_transactions(connection):
    driver = connection.connection.driver_connection
    if connection.dialect.driver == "aiosqlite":
        # aiosqlite does not expose autocommit. Read it on its SQLite worker thread.
        autocommit = connection.connection.dbapi_connection.run_async(
            lambda driver: driver._execute(lambda: getattr(driver._conn, "autocommit", None))
        )
    else:
        autocommit = getattr(driver, "autocommit", None)
    if autocommit is True or (
        driver.isolation_level is None
        and getattr(connection.dialect, "skip_autocommit_rollback", False)
    ):
        return False
    if autocommit is False or driver.isolation_level is not None:
        return True
    # Engines that disable implicit BEGIN can open the parent transaction themselves.
    unguarded = connection.info.get(SQLITE_SAVEPOINT_WITHOUT_BEGIN)
    return driver.in_transaction and (
        unguarded is None or unguarded() is not connection.get_transaction()
    )


@event.listens_for(Engine, "savepoint")
def begin_sqlite_savepoint(connection, _):
    """Give a SQLite savepoint a physical parent transaction in legacy driver mode."""
    if (
        connection.dialect.name != "sqlite"
        or connection.connection.driver_connection.in_transaction
    ):
        return
    if sqlite_supports_transactions(connection):
        isolation_level = connection.connection.driver_connection.isolation_level
        connection.exec_driver_sql(f"BEGIN {isolation_level}" if isolation_level else "BEGIN")
    else:
        # An outermost SAVEPOINT alone makes in_transaction true without a parent BEGIN.
        connection.info[SQLITE_SAVEPOINT_WITHOUT_BEGIN] = ref(connection.get_transaction())


class PaymentLedgerEntry(BillingIdentity, Base):
    __tablename__ = "payment_ledger_entries"
    __table_args__ = (
        billing_uuid_check(),
        CheckConstraint(
            "length(operation_id) BETWEEN 1 AND 128 "
            f"AND trim(operation_id, '{OPERATION_ID_WHITESPACE}') <> ''",
            name="valid_operation_id",
        ),
        billing_text_check("operation_id"),
        billing_text_check("comment"),
        *payment_amount_checks("amount"),
    )
    payment_account_id: Mapped[str] = mapped_column(ForeignKey("payment_accounts.id"), index=True)
    operation_id: Mapped[str] = mapped_column(BillingText(), index=True)
    amount: Mapped[Decimal] = mapped_column(PaymentAmount())
    comment: Mapped[str | None] = mapped_column(BillingText())
    payment_account: Mapped[PaymentAccount] = relationship(lazy="raise")

    @validates("payment_account_id")
    def normalize_account_id(self, _, value):
        return canonical_uuid(value)

    @classmethod
    async def post(
        cls,
        session: AsyncSession,
        *,
        payment_account_id: str,
        operation_id: str,
        amount: Decimal,
        comment: str | None = None,
        entry_id: str | None = None,
    ) -> Self:
        """Apply a signed amount and persist its ledger entry in the caller's transaction."""
        if not isinstance(amount, Decimal):
            raise TypeError("Posting amount must be a Decimal")
        entry = cls(
            id=entry_id,
            payment_account_id=payment_account_id,
            operation_id=operation_id,
            amount=amount,
            comment=comment,
        )
        conn = await session.connection(bind_arguments={"mapper": PaymentAccount})
        if conn.dialect.name == "sqlite" and not await conn.run_sync(sqlite_supports_transactions):
            raise InvalidRequestError("Posting requires a transactional SQLite connection")
        # Starting a savepoint flushes pending work before changing money. It also lets
        # the caller catch a posting failure without aborting other work in the transaction.
        async with session.begin_nested():
            account_id = entry.payment_account_id
            # Look for the account before PostgreSQL takes the billing write lock.
            if conn.dialect.name == "postgresql":
                account_id = await session.scalar(
                    select(PaymentAccount.id).where(PaymentAccount.id == account_id)
                )
            statement = (
                update(PaymentAccount)
                .where(PaymentAccount.id == account_id)
                .values(balance=PaymentAccount.balance + amount)
                .returning(PaymentAccount.balance)
                .execution_options(synchronize_session=False)
            )
            balance = await session.scalar(statement) if account_id is not None else None
            if balance is None:
                raise NoResultFound("Payment account not found")
            session.add(entry)
            await session.flush()
        current_billing_changes(session.sync_session).account_ids.add(account_id)
        account = session.identity_map.get(session.identity_key(PaymentAccount, account_id))
        # Preserve a full expiration so an async lookup reloads every account field.
        if account is not None and not inspect(account).expired:
            set_committed_value(account, "balance", balance)
        return entry


class UserTariffSelection(Base):
    __tablename__ = "user_tariff_selections"
    __table_args__ = (
        ForeignKeyConstraint(
            ("user_id", "tariff_plan_type_id"),
            ("user_tariff_plans.user_id", "user_tariff_plans.tariff_plan_type_id"),
            ondelete="CASCADE",
            onupdate="CASCADE",
        ),
    )
    user_id: Mapped[str] = mapped_column(BillingOwnerUUID(), primary_key=True)
    tariff_plan_type_id: Mapped[str] = mapped_column(BillingUUID(), primary_key=True)
    variation: Mapped[str] = mapped_column(BillingText(), primary_key=True)
    option_key: Mapped[str] = mapped_column(BillingText())

    @validates("user_id", "tariff_plan_type_id")
    def normalize_id(self, field, value):
        # The identity map and the FK cascade must agree on the parent's key.
        return (
            prepare_billing_owner_key(self, value) if field == "user_id" else canonical_uuid(value)
        )


class PaymentAccountTariffSelection(Base):
    __tablename__ = "payment_account_tariff_selections"
    __table_args__ = (
        ForeignKeyConstraint(
            ("payment_account_id", "tariff_plan_type_id"),
            (
                "payment_account_tariff_plans.payment_account_id",
                "payment_account_tariff_plans.tariff_plan_type_id",
            ),
            ondelete="CASCADE",
            onupdate="CASCADE",
        ),
    )
    payment_account_id: Mapped[str] = mapped_column(BillingUUID(), primary_key=True)
    tariff_plan_type_id: Mapped[str] = mapped_column(BillingUUID(), primary_key=True)
    variation: Mapped[str] = mapped_column(BillingText(), primary_key=True)
    option_key: Mapped[str] = mapped_column(BillingText())

    @validates("payment_account_id", "tariff_plan_type_id")
    def normalize_id(self, _, value):
        return canonical_uuid(value)


# Drop documentation before retiring the catalogue guards, while the guarded tables still exist.
PaymentAccountTariffPlan.__table__.add_is_dependent_on(PaymentLedgerEntry.__table__)
PaymentAccountTariffPlan.__table__.add_is_dependent_on(UserTariffPlan.__table__)
TariffFieldDocumentation.__table__.add_is_dependent_on(PaymentAccountTariffPlan.__table__)
register_first_tariff_triggers(PaymentAccountTariffPlan.__table__)
register_selection_triggers(UserTariffSelection.__table__, "user")
register_selection_triggers(PaymentAccountTariffSelection.__table__, "payment_account")
register_field_documentation_triggers(TariffFieldDocumentation.__table__)
register_billing_index_creation(PaymentAccountTariffPlan.__table__)
register_billing_index_creation(TariffFieldDocumentation.__table__)


@event.listens_for(PaymentAccount.balance, "set")
@event.listens_for(PaymentLedgerEntry.amount, "set")
def validate_payment_amount_assignment(_target, value, _previous, _initiator):
    # SQL expressions bypass the target column's bind processor during an ORM flush.
    if isinstance(value, ClauseElement) or hasattr(value, "__clause_element__"):
        raise TypeError("Payment amount assignments require a Python Decimal")


SELECTION_MODEL = {
    UserTariffPlan: UserTariffSelection,
    PaymentAccountTariffPlan: PaymentAccountTariffSelection,
}
SELECTION_PARENT = {choice: parent for parent, choice in SELECTION_MODEL.items()}
ASSIGNMENT_MODELS = SELECTION_PARENT.keys() | SELECTION_MODEL.keys()
SELECTION_SOURCES = {
    **{parent.__table__: (choice, parent) for parent, choice in SELECTION_MODEL.items()},
    **{choice.__table__: (choice,) for choice in SELECTION_PARENT},
    # SQLite can cascade an owner deletion during both INSERT and UPDATE OR REPLACE.
    User.__table__: (UserTariffSelection, UserTariffPlan),
    PaymentAccount.__table__: (PaymentAccountTariffSelection, PaymentAccountTariffPlan),
}


def sync_bulk_selections(session, table):
    affected = SELECTION_SOURCES.get(table)
    if not affected:
        return
    changes = current_billing_changes(session)
    # A replacement can change the plan and all its choices in one statement.
    for model in affected:
        sync_loaded_assignments(session, changes, model)


def sync_account_collections(session, changes):
    """FK-only writes can leave an eagerly loaded account pointing at a discarded assignment."""
    model = PaymentAccountTariffPlan
    accounts = [
        account
        for account in session.identity_map.values()
        if isinstance(account, PaymentAccount)
        and "tariff_assignments" in vars(account)
        and not inspect(account).attrs.tariff_assignments.history.has_changes()
    ]
    for start in range(0, len(accounts), 500):
        batch = accounts[start : start + 500]
        ids = [inspect(account).identity[0] for account in batch]
        query = select(model.payment_account_id, model.tariff_plan_type_id).where(
            model.payment_account_id.in_(ids)
        )
        connection = changes.assignment_connection(session, model)
        stored = defaultdict(set)
        for owner, kind in connection.execute(query):
            stored[owner].add((owner, kind))
        for account, owner in zip(batch, ids, strict=True):
            links = account.tariff_assignments
            cached = {inspect(link).identity for link in links if link in session}
            if len(cached) != len(links) or stored[owner] != cached:
                expire_account_tariffs(session, account)


def sync_loaded_assignments(session, changes, model, *, collections_only=False):
    if not changes.rolled_back and session.in_nested_transaction():
        changes.assignment_connections[model] = changes.assignment_connection(session, model)
    if model is PaymentAccountTariffPlan:
        sync_account_collections(session, changes)
    if collections_only:
        return
    column = model.option_key if model in SELECTION_PARENT else model.tariff_plan_id
    # Compare the database to the value at load time. Expiring every cached
    # choice would discard unrelated pending edits when autoflush is disabled.
    # More than one identity token can refer to the same physical key.
    rows = [row for row in session.identity_map.values() if isinstance(row, model)]
    pk = model.__mapper__.primary_key
    for start in range(0, len(rows), 250):
        batch = rows[start : start + 250]
        keys = [inspect(row).identity for row in batch]
        query = select(*pk, column).where(tuple_(*pk).in_(keys))
        connection = changes.assignment_connection(session, model)
        stored = {row[:-1]: row[-1] for row in connection.execute(query)}
        for row in batch:
            state = inspect(row)
            if changes.rolled_back and state in changes.original_keys:
                continue
            key = state.identity
            original = state.committed_state.get(column.key, state.dict.get(column.key))
            if original is None and state.dict.get("tariff_plan") is not None:
                # selectin can load the related plan despite a deferred FK.
                identity = inspect(state.dict["tariff_plan"]).identity
                original = identity and identity[0]
            if key not in stored:
                if changes.rolled_back:
                    changes.inserted_states.add(state)
                    continue
                # Let SQLAlchemy restore a deleted identity during rollback,
                # before the enclosing transaction has closed.
                record_billing_delete(session, state)
                session._remove_newly_deleted([state])
            elif isinstance(original, str) and stored[key] != original:
                changes.original_keys.setdefault(state, state.key)
                session.expire(row)


@event.listens_for(Session, "do_orm_execute")
def expire_cascaded_selections(state):
    """Bulk DML bypasses the flush hooks that track cascades on individual assignments."""
    if not (state.is_delete or state.is_update or state.is_insert):
        return
    table = billing_write_table(state)
    if table not in SELECTION_SOURCES:
        return
    result = state.invoke_statement()
    sync_bulk_selections(state.session, table)
    return result


BILLING_MODELS = (
    TariffPlanType,
    TariffFieldDocumentation,
    TariffPlan,
    UserTariffPlan,
    UserTariffSelection,
    PaymentAccount,
    PaymentAccountTariffPlan,
    PaymentAccountTariffSelection,
    PaymentLedgerEntry,
)


def billing_key_after_flush(state: InstanceState):
    mapper = state.mapper
    if state.key is None:
        return mapper.identity_key_from_instance(state.object)
    primary_key = tuple(
        state.dict.get(mapper.get_property_by_column(column).key, value)
        for column, value in zip(mapper.primary_key, state.identity, strict=True)
    )
    return mapper.identity_key_from_primary_key(primary_key, identity_token=state.identity_token)


def remember_authored_tariff_link(session: Session, changes, state, key):
    previous = next(
        (
            posted.authored_tariff_links[state]
            for posted in active_billing_changes(session)
            if state in posted.authored_tariff_links
        ),
        None,
    )
    if state.key is not None and previous is None:
        return
    # A refresh or a savepoint rollback can unload attributes of this draft before it is retried.
    original = previous.values if previous else {}
    account_id, type_id = key[1]
    values = {
        "payment_account_id": account_id,
        "tariff_plan_type_id": type_id,
        "tariff_plan_id": state.dict.get("tariff_plan_id", original.get("tariff_plan_id")),
    }
    for relation, column in (
        ("payment_account", "payment_account_id"),
        ("tariff_plan", "tariff_plan_id"),
    ):
        row = state.dict.get(relation, original.get(relation))
        if row is not None and billing_key_after_flush(inspect(row))[1][0] == values[column]:
            values[relation] = row
    changes.authored_tariff_links[state] = AuthoredTariffLink(state.object, values)


def seeded_tariff_types(session: Session, inserted_tariffs, origins):
    connection = session.connection(bind_arguments={"mapper": TariffPlan})
    known_accounts = defaultdict(set)
    for model, key, _ in origins:
        if model is PaymentAccountTariffPlan:
            account_id, type_id = key
            known_accounts[type_id].add(account_id)

    linked_accounts = select(PaymentAccountTariffPlan.payment_account_id)
    for start in range(0, len(inserted_tariffs), 500):
        # A link to a genuinely new plan cannot predate this flush. EXISTS avoids
        # loading a potentially large fan-out just to discover the affected types.
        plans_with_links = connection.execute(
            select(TariffPlan.id, TariffPlan.tariff_plan_type_id).where(
                TariffPlan.id.in_(inserted_tariffs[start : start + 500]),
                linked_accounts.where(
                    PaymentAccountTariffPlan.tariff_plan_id == TariffPlan.id
                ).exists(),
            )
        )
        for plan_id, type_id in plans_with_links:
            tracked = known_accounts.get(type_id)
            if not tracked or any(
                account_id not in tracked
                for account_id in connection.scalars(
                    linked_accounts.where(PaymentAccountTariffPlan.tariff_plan_id == plan_id).limit(
                        len(tracked) + 1
                    )
                )
            ):
                yield type_id


@event.listens_for(Session, "after_flush")
def remember_billing_flush(session: Session, flush_context):
    rows = [
        (state, deleted)
        for state, (deleted, list_only) in flush_context.states.items()
        if state.mapper.class_ in BILLING_MODELS and not list_only
    ]
    if not rows:
        return
    changes = current_billing_changes(session)
    removed_keys = set()
    origins = {}
    new_accounts = {}
    inserted_tariffs = []
    for state, deleted in rows:
        old_key = state.key
        if deleted:
            changes.original_keys.setdefault(state, old_key)
            removed_keys.add(old_key)
            if state.mapper.class_ is PaymentAccountTariffPlan:
                changes.authored_tariff_links[state] = None
            continue
        key = billing_key_after_flush(state)
        if state.mapper.class_ is PaymentAccountTariffPlan:
            remember_authored_tariff_link(session, changes, state, key)
        if old_key is None:
            changes.inserted_states.add(state)
            previous = session.identity_map.get(key)
            row_switch = previous is not None and flush_context.states.get(inspect(previous)) == (
                True,
                True,
            )
            if row_switch:
                # The ORM replaced the instance but updated the existing database row.
                previous_state = inspect(previous)
                changes.original_keys.setdefault(previous_state, key)
                if isinstance(previous, PaymentAccountTariffPlan):
                    changes.authored_tariff_links[previous_state] = None
            if state.mapper.class_ is PaymentAccount:
                new_accounts[key[1][0]] = (state.object, not row_switch)
            if state.mapper.class_ is TariffPlan and not row_switch:
                inserted_tariffs.append(key[1][0])
            origins[key] = None
            continue
        changes.original_keys.setdefault(state, old_key)
        origins[key] = billing_row_origin(changes, old_key)
        if key != old_key:
            removed_keys.add(old_key)
    if new_accounts:
        expired = set()
        replaced = {
            account_id for account_id, (_, inserted) in new_accounts.items() if not inserted
        }
        changes.replaced_account_ids.update(replaced)
        flush_context.attributes["replaced_account_ids"] = replaced
        connection = session.connection(bind_arguments={"mapper": PaymentAccount})
        ids = tuple(new_accounts)
        # Bound the IN lists below SQLite's variable limit, even in large flushes.
        for start in range(0, len(ids), 500):
            assignments = connection.execute(
                select(
                    PaymentAccountTariffPlan.payment_account_id,
                    PaymentAccountTariffPlan.tariff_plan_type_id,
                ).where(PaymentAccountTariffPlan.payment_account_id.in_(ids[start : start + 500]))
            )
            for account_id, type_id in assignments:
                identity = session.identity_key(PaymentAccountTariffPlan, (account_id, type_id))
                if identity in origins:
                    continue
                account, inserted = new_accounts[account_id]
                expired.add(account)
                if inserted:
                    origins[identity] = None
        flush_context.attributes["accounts_to_expire"] = expired
    if inserted_tariffs and (types := set(seeded_tariff_types(session, inserted_tariffs, origins))):
        # All implicit links of a newly populated type are new. Track the type once,
        # including for loads that defer tariff_plan_id, without reading the whole fan-out.
        changes.seeded_tariff_types.update(types)
        flush_context.attributes["accounts_excluded_from_tariff_expiry"] = {
            account for account, _ in new_accounts.values()
        }
    # Resolve all rows from the pre-flush keys before publishing the resulting keys.
    if removed_keys:
        flush_context.attributes["removed_assignments"] = {
            (SELECTION_MODEL[model], pk)
            for model, pk, _ in removed_keys
            if model in SELECTION_MODEL
        }
    changes.row_origins.update(dict.fromkeys(map(billing_row_key, removed_keys)))
    changes.row_origins.update((billing_row_key(key), value) for key, value in origins.items())


def record_billing_delete(session: Session, state: InstanceState):
    changes = current_billing_changes(session)
    changes.original_keys.setdefault(state, state.key)
    changes.row_origins[billing_row_key(state.key)] = None


def remember_reloaded_billing_state(state: InstanceState, *_):
    for posted in active_billing_changes(state.session):
        # The latest write at this key identifies the row, even when a UUID was reused.
        original_key = billing_row_origin(posted, state.key)
        if original_key == state.key and billing_row_key(state.key) not in posted.row_origins:
            # A link moved away and back can have the same key with a different
            # choice. Invalidate newly loaded values even after this round trip.
            model = state.mapper.class_
            if model in SELECTION_PARENT and selection_parent_key(state.key) in posted.row_origins:
                posted.original_keys.setdefault(state, state.key)
            continue
        if original_key is None:
            posted.inserted_states.add(state)
            return
        posted.loaded_keys.setdefault(state, (state.key, original_key))
        if original_key != state.key:
            posted.original_keys.setdefault(state, None)
            return
        posted.original_keys.setdefault(state, original_key)


for billing_model in BILLING_MODELS:
    event.listen(billing_model, "load", remember_reloaded_billing_state, raw=True)
for billing_model in ASSIGNMENT_MODELS:
    event.listen(billing_model, "refresh", remember_reloaded_billing_state, raw=True)
