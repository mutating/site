import hashlib
import secrets
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import timedelta
from typing import Literal
from uuid import UUID

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import Depends, HTTPException, Request
from fastapi.security import APIKeyCookie, HTTPBearer
from sqlalchemy import String, and_, cast, or_, select
from sqlalchemy.orm import raiseload
from starlette.concurrency import run_in_threadpool

from throng_api.agent_versions import check_agent_version
from throng_api.database import COMPUTER_POOL_CHECK_REVISION_HEADER, current_revision
from throng_api.models import (
    AccessToken,
    AgentCredential,
    Company,
    Computer,
    ConnectionState,
    LegacyCredential,
    LoginSession,
    Membership,
    TokenOwnership,
    User,
    uuid_key_sql,
    visible_uuid,
)
from throng_api.permissions import USER_PERMISSIONS, effective_permissions, request_permission
from throng_api.transport import ProtocolError

PASSWORDS = PasswordHasher()
DUMMY_PASSWORD_HASH = PASSWORDS.hash(secrets.token_urlsafe(32))
SCOPES = frozenset({"read", "manage", "execute"})
REQUEST_PERMISSION = object()
SESSION_COOKIE = "tmc_session"
ORGANIZATION_MEMBERSHIP_HEADER = "X-Organization-Membership-Id"
ORGANIZATION_HEADER = "X-Organization-Id"

# These dependencies describe and parse bearer headers. Database-backed checks
# remain in authenticate()/agent_auth(), inside the endpoint's database sessions.
user_bearer_scheme = HTTPBearer(
    scheme_name="AccessToken",
    auto_error=False,
    description=(
        "Личный API-токен (SELF-…) или токен организации (ORG-…). "
        "Личный токен выполняет команды только в личном пуле; токен организации — в пуле компании. "
        "Выпустите его через /v1/api-tokens либо /v1/access-tokens. "
        "Также принимается access_token сессии из POST /v1/auth/login. "
        "В Authorize вставьте только сам токен, без префикса Bearer."
    ),
)
browser_cookie_scheme = APIKeyCookie(
    name=SESSION_COOKIE,
    scheme_name="BrowserSession",
    auto_error=False,
    description="Host-only HttpOnly cookie issued by POST /v1/auth/session.",
)


async def access_token_scheme(
    token=Depends(user_bearer_scheme), cookie=Depends(browser_cookie_scheme)
):
    return token or cookie


agent_credential_scheme = HTTPBearer(
    scheme_name="AgentCredential",
    auto_error=False,
    description=(
        "Отдельный ключ компьютера (agt_…). Power Cell создаёт его локально "
        "и регистрирует хэш через PUT /v1/computers/{computer_id}/connection. "
        "Для обычного агента ключ выдаёт POST /v1/computers/{computer_id}/credentials. "
        "Вставьте только сам ключ. Для запросов активной сессии передавайте её ID в X-Agent-Session."
    ),
)


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def secret(prefix: str) -> str:
    return prefix + secrets.token_urlsafe(32)


async def hash_password(value: str) -> str:
    return await run_in_threadpool(PASSWORDS.hash, value)


async def verify_password(encoded: str, value: str) -> bool:
    try:
        return await run_in_threadpool(PASSWORDS.verify, encoded, value)
    except VerificationError:
        return False


def bearer(request: Request) -> str:
    if "authorization" not in request.headers and request.url.path.startswith("/v1/"):
        cookie = request.cookies.get(SESSION_COOKIE)
        if cookie:
            return cookie
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise HTTPException(401, "Bearer token required", headers={"WWW-Authenticate": "Bearer"})
    return token


@dataclass(frozen=True)
class Principal:
    user_id: str | None
    company_id: str | None
    actor_id: str
    scopes: frozenset[str]
    permission: str | None = None
    token_kind: Literal["session", "personal", "company"] = "session"
    legacy: bool = False
    password_login: bool = False

    @property
    def key(self):
        return f"user:{self.user_id}" if self.user_id else f"company:{self.company_id}"


async def _credential(session, hashed, snapshot):
    """Only a stable snapshot permits joining reads without changing deletion races."""
    for model in (AccessToken, LegacyCredential):
        query = select(model).where(model.token_hash == hashed)
        if snapshot:
            query = (
                query.add_columns(TokenOwnership, User.id)
                .outerjoin(TokenOwnership, TokenOwnership.id == model.ownership_id)
                .outerjoin(User, User.id == model.created_by_user_id)
            )
            row = (await session.execute(query)).one_or_none()
            if row:
                token, owner, issuer_id = row
                return token, owner, issuer_id is not None
        else:
            token = await session.scalar(query)
            if token:
                return token, await session.get(TokenOwnership, token.ownership_id), None
    raise ProtocolError("token_invalid", "Invalid token", status_code=401)


async def authenticate(session, request: Request, scope="read", *, snapshot=False) -> Principal:
    try:
        raw = bearer(request)
    except HTTPException as error:
        raise ProtocolError(
            "token_invalid", error.detail, status_code=401, headers=error.headers
        ) from error
    hashed = digest(raw)
    token = await session.scalar(select(LoginSession).where(LoginSession.session_hash == hashed))
    legacy = False
    issuer_exists = None
    if token:
        user_id, company_id, actor_id = token.user_id, None, token.user_id
        token_kind = "session"
    else:
        token, owner, issuer_exists = await _credential(session, hashed, snapshot)
        legacy = isinstance(token, LegacyCredential)
        if not owner:
            raise ProtocolError("token_invalid", "Invalid token owner", status_code=401)
        user_id, company_id, actor_id = owner.user_id, owner.company_id, token.created_by_user_id
        token_kind = "company" if company_id else "personal"
        if company_id:
            issuer = await session.scalar(
                select(Membership).where(
                    Membership.user_id == actor_id,
                    Membership.company_id == company_id,
                )
            )
            if not issuer or "tokens.manage" not in effective_permissions(
                issuer.role, issuer.permissions
            ):
                raise ProtocolError(
                    "token_invalid",
                    "Token issuer no longer administers this company",
                    status_code=401,
                )
    if token.revoked_at:
        raise ProtocolError("token_invalid", "Invalid token", status_code=401)
    if issuer_exists is None:
        issuer_exists = await session.get(User, actor_id) is not None
    if not issuer_exists:
        raise ProtocolError("token_invalid", "Invalid token issuer", status_code=401)
    if token.expires_at is not None and token.expires_at <= request.app.state.clock():
        raise ProtocolError("token_expired", "Token has expired", status_code=401)
    if scope not in token.scopes:
        raise HTTPException(403, "Token lacks required scope")
    expected_user = request.headers.get("x-expected-user-id")
    if expected_user is not None and expected_user != visible_uuid(user_id):
        raise ProtocolError("account_session_changed", "Account session changed")
    return Principal(
        user_id,
        company_id,
        actor_id,
        frozenset(token.scopes),
        request_permission(request, scope),
        token_kind,
        legacy,
        password_login=token_kind == "session" or (legacy and token.purpose == "login"),
    )


@asynccontextmanager
async def authenticated_snapshot(request: Request, scope="read"):
    """Check credentials before opening a stable snapshot of the authorized data."""
    database = request.app.state.db
    async with database.read() as session:
        principal = await authenticate(session, request, scope)
    async with database.read(snapshot=True) as session:
        yield session, principal


def personal(principal):
    if not principal.user_id:
        raise HTTPException(403, "A personal token is required")
    return principal.user_id


def modern_personal(principal):
    """A SELF- API token, excluding historical credentials that keep prior rights."""
    return principal.token_kind == "personal" and not principal.legacy


async def system_administrator(session, principal):
    if not principal.user_id:
        raise HTTPException(403, "A personal system administrator token is required")
    user = await session.get(User, principal.user_id)
    if not user or not user.is_system_admin:
        raise HTTPException(403, "System administrator required")


async def membership_role(session, user_id, company_id):
    return await session.scalar(
        select(Membership.role).where(
            Membership.user_id == user_id, Membership.company_id == company_id
        )
    )


def organization_membership_headers(principal, member):
    if principal.user_id and member is not None:
        return {
            ORGANIZATION_HEADER: visible_uuid(member.company_id),
            ORGANIZATION_MEMBERSHIP_HEADER: visible_uuid(member.id),
        }
    return {}


def owner_key_sql(model):
    """Normalize a UUID primary key for spelling-insensitive legacy lookups."""
    return uuid_key_sql(model.id)


async def owner_by_uuid(session, model, value):
    """Find a legacy-spelled owner row by its canonical UUID path value."""
    normalized = visible_uuid(value).replace("-", "").replace("{", "").replace("}", "").lower()
    return await session.scalar(select(model).where(owner_key_sql(model) == normalized).limit(1))


def normalized_uuid(value):
    return visible_uuid(value).replace("-", "").replace("{", "").replace("}", "").lower()


def owner_key_condition(session, column, value):
    """Use spelling-insensitive keys only where legacy SQLite storage exists."""
    if session.bind.dialect.name == "sqlite":
        return uuid_key_sql(column) == normalized_uuid(value)
    return column == value


async def company_access(
    session,
    principal,
    company_id,
    admin=False,
    permission=REQUEST_PERMISSION,
    *,
    include_membership_id=False,
    include_check_revision=False,
):
    company_id = visible_uuid(company_id)
    versioned = include_check_revision and principal.user_id is not None
    if principal.company_id:
        if visible_uuid(principal.company_id) != visible_uuid(company_id):
            raise HTTPException(404, "Company not found")
    user_value = principal.user_id or principal.actor_id
    matches = (
        await session.scalars(
            select(Membership)
            .join(Company, Company.id == Membership.company_id)
            .where(
                owner_key_condition(session, Membership.user_id, user_value),
                owner_key_condition(session, Company.id, company_id),
            )
        )
    ).all()
    if len(matches) > 1:
        raise HTTPException(
            409, "Ambiguous stored company"
        )  # pragma: no cover - SQLite-only duplicates
    member = matches[0] if matches else None
    if member is None:
        headers = (
            {COMPUTER_POOL_CHECK_REVISION_HEADER: str(await current_revision(session))}
            if versioned
            else None
        )
        raise HTTPException(404, "Company not found", headers=headers)
    required = principal.permission if permission is REQUEST_PERMISSION else permission
    if admin and required and required.endswith(".read"):
        required = (
            "execution.run"
            if required == "execution.read"
            else required.replace(".read", ".manage")
        )
    if required:
        if required not in effective_permissions(member.role, member.permissions):
            headers = (
                organization_membership_headers(principal, member)
                if include_membership_id
                else None
            )
            if versioned:
                headers = {
                    **(headers or {}),
                    COMPUTER_POOL_CHECK_REVISION_HEADER: str(await current_revision(session)),
                }
            raise HTTPException(403, "Organization permission required", headers=headers)
    elif admin and member.role not in {"creator", "admin"}:
        raise HTTPException(403, "Company administrator required")
    return member


async def owner_access(session, principal, owner, admin=False, *, include_membership_id=False):
    if owner.company_id:
        return await company_access(
            session,
            principal,
            owner.company_id,
            admin=admin,
            include_membership_id=include_membership_id,
        )
    elif not principal.user_id or visible_uuid(principal.user_id) != visible_uuid(owner.user_id):
        raise HTTPException(404, "Resource not found")


async def owner_values(session, principal, company_id=None, admin=False):
    company_id = str(company_id) if company_id else principal.company_id
    if company_id:
        member = await company_access(session, principal, company_id, admin=admin)
        return {"user_id": None, "company_id": member.company_id}
    return {"user_id": personal(principal), "company_id": None}


def membership_permission(permission):
    """Mirror effective_permissions in SQL using exact quoted enum values in either JSON store."""
    custom = cast(Membership.permissions, String)
    # Explicit JSON null and historical SQL NULL both select the role defaults.
    defaults = or_(custom.is_(None), custom == "null")
    return or_(
        Membership.role == "creator",
        custom.contains(f'"{permission}"'),
        and_(defaults, True if permission in USER_PERMISSIONS else Membership.role == "admin"),
    )


def owned_filter(model, principal, *, company_id=None):
    """Authorize live membership and owner in the same statement that reads resource data."""
    companies = select(Membership.company_id).where(
        Membership.user_id == (principal.user_id or principal.actor_id)
    )
    if principal.permission:
        companies = companies.where(membership_permission(principal.permission))
    if principal.company_id:
        principal_key = (
            visible_uuid(principal.company_id)
            .replace("-", "")
            .replace("{", "")
            .replace("}", "")
            .lower()
        )
        companies = companies.where(
            uuid_key_sql(Membership.company_id) == principal_key,
            membership_permission("tokens.manage"),
        )
        if company_id is None:
            company_id = principal.company_id
    if company_id is not None:
        company_key = (
            visible_uuid(company_id).replace("-", "").replace("{", "").replace("}", "").lower()
        )
        return and_(
            uuid_key_sql(model.company_id) == company_key,
            companies.where(uuid_key_sql(Membership.company_id) == company_key).exists(),
        )
    return or_(
        model.user_id == principal.user_id,
        and_(model.company_id.is_not(None), model.company_id.in_(companies)),
    )


async def owned(session, model, resource_id, principal, admin=False):
    row = await session.get(model, str(resource_id))
    return await owned_row(session, model, resource_id, principal, row, admin)


async def owned_row(session, model, resource_id, principal, row, admin=False):
    """Check a primary-key lookup or joined row with the same legacy UUID fallback."""
    # PostgreSQL already compared native UUIDs. Only SQLite can store legacy spellings.
    if row is None and session.bind.dialect.name == "sqlite":
        row = await owner_by_uuid(session, model, resource_id)
    if row is None:
        raise HTTPException(404, "Resource not found")
    await owner_access(session, principal, row, admin=admin)
    return row


async def issue_token(session, owner, actor_id, name, scopes, expires_at):
    prefix = "ORG-" if owner.company_id else "SELF-"
    raw = prefix + secrets.token_hex(32)
    token = AccessToken(
        ownership_id=owner.id,
        created_by_user_id=actor_id,
        name=name,
        scopes=sorted(scopes),
        token_hash=digest(raw),
        expires_at=expires_at,
    )
    session.add(token)
    await session.flush()
    return token, raw


def check_installation(state):
    if state is not None and state.forgotten_at is not None:
        raise ProtocolError(
            "computer_forgotten",
            "This computer has been forgotten",
            headers={"Cache-Control": "no-store"},
        )


async def reserved_agent_key(session, token_hash, *, assigning_to=None):
    """Retired keys stay reserved. A pool removal can also leave a live account binding."""
    reserved = ConnectionState.forgotten_at.is_not(None)
    if assigning_to is not None:
        other_bindings = select(Computer.id).where(
            Computer.id != assigning_to, Computer.connected_user_id.is_not(None)
        )
        reserved = or_(reserved, ConnectionState.computer_id.in_(other_bindings))
    return await session.scalar(
        select(ConnectionState.computer_id)
        .where(ConnectionState.credential_hash == token_hash, reserved)
        .limit(1)
    )


def agent_installation(request):
    value = request.headers.get("X-PowerCell-Installation")
    if value is None:
        return None
    try:
        return str(UUID(value))
    except ValueError:
        raise HTTPException(401, "Invalid agent credential") from None


async def reject_forgotten_agent(session, request):
    token_hash = digest(bearer(request))
    installation = agent_installation(request)
    if installation is None:
        retired = await reserved_agent_key(session, token_hash)
    else:
        # OS profiles share a UUID but can have different generations of
        # agent keys. Retirement applies to that UUID permanently.
        state = await session.get(ConnectionState, installation)
        retired = state is not None and state.forgotten_at is not None
    if retired:
        raise ProtocolError(
            "computer_forgotten", "This computer has been forgotten", status_code=401
        )


async def agent_identity(session, request, *, load_resources=True):
    token_hash = digest(bearer(request))
    query = select(Computer, AgentCredential).join(
        AgentCredential, AgentCredential.computer_id == Computer.id
    )
    if not load_resources:
        query = query.options(raiseload(Computer.resources))
    result = await session.execute(
        query.where(
            AgentCredential.token_hash == token_hash,
            AgentCredential.revoked_at.is_(None),
            Computer.deleted_at.is_(None),
        )
    )
    row = result.one_or_none()
    installation = agent_installation(request)
    if row is None or (installation is not None and installation != row[0].id):
        await reject_forgotten_agent(session, request)
        raise HTTPException(401, "Invalid agent credential")
    computer, credential = row
    request.scope["agent_os"] = computer.host_os
    return computer, credential


async def authenticated_agent(session, request, require_session=True, *, load_resources=True):
    computer, credential = await agent_identity(session, request, load_resources=load_resources)
    # The release may have changed while waiting for a lock or uploading a file.
    level = check_agent_version(request)
    # Disabled computers may finish and clean up work, but receive no new isolates.
    if require_session:
        if (
            not computer.online
            or not computer.session_id
            or request.headers.get("x-agent-session") != computer.session_id
            or computer.lease_expires_at <= request.app.state.clock()
        ):
            raise ProtocolError(
                "session_expired", "Agent session expired; a clean start is required"
            )
    return computer, credential, level


async def agent_auth(session, request, require_session=True):
    computer, _, _ = await authenticated_agent(session, request, require_session)
    return computer


def renew_agent(computer, now, settings):
    computer.last_seen_at = now
    computer.lease_expires_at = now + timedelta(seconds=settings.agent_lease_seconds)
