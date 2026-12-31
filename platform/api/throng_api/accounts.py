from datetime import timedelta
from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import UUID4
from sqlalchemy import String, and_, cast, delete, func, or_, select, true, union_all, update
from sqlalchemy.orm import aliased, load_only

from throng_api import outputs as out
from throng_api.artifacts import delete_owned_artifacts
from throng_api.database import (
    COMPUTER_POOL_CHECK_REVISION_HEADER,
    current_revision,
)
from throng_api.execution import invalidate_computer
from throng_api.file_storage import SqliteFileStorage
from throng_api.models import (
    AccessToken,
    AgentCredential,
    CIRoute,
    CIRouteRevision,
    Company,
    CompanyInvitation,
    Computer,
    ComputerOwnership,
    ConnectionState,
    GitHubAccount,
    GitHubOAuthFlow,
    LegacyCredential,
    LoginSession,
    Membership,
    PaymentAccount,
    PaymentLedgerEntry,
    TokenOwnership,
    User,
    visible_uuid,
)
from throng_api.organization_counts import organization_counts
from throng_api.organization_names import normalize_name
from throng_api.permissions import PERMISSIONS, effective_permissions
from throng_api.schemas import (
    CompanyInput,
    Login,
    MembershipCreate,
    MembershipUpdate,
    OwnerInput,
    PaginationOffset,
    TokenCreate,
    TokenUpdate,
    UserCreate,
    UserOut,
    UserUpdate,
)
from throng_api.security import (
    DUMMY_PASSWORD_HASH,
    SCOPES,
    access_token_scheme,
    authenticate,
    authenticated_snapshot,
    check_installation,
    company_access,
    digest,
    hash_password,
    issue_token,
    membership_role,
    modern_personal,
    organization_membership_headers,
    owned,
    owned_filter,
    owner_access,
    owner_by_uuid,
    owner_key_sql,
    personal,
    secret,
    uuid_key_sql,
    verify_password,
)
from throng_api.serialization import public
from throng_api.sharing import (
    MEMBER_PROFILE_COLUMNS,
    check_grant,
    member_view,
    member_with_profile,
    resolve_user,
)
from throng_api.tariffs import assign_registration_tariffs
from throng_api.transport import ProtocolError, platform_redirect
from throng_api.workload_images import POWERCELL_GUESTS

public_router = APIRouter(prefix="/v1", tags=["accounts"])
router = APIRouter(prefix="/v1", tags=["accounts"], dependencies=[Depends(access_token_scheme)])


async def saved(session, row):
    session.add(row)
    await session.flush()
    return public(row)


async def validate_owner(session, principal, data):
    # Explicit owners cannot be used to escape the caller's permissions.
    await owner_access(session, principal, data, admin=True)
    values = {"user_id": None, "company_id": None}
    if data.user_id:
        user = await owner_by_uuid(session, User, data.user_id)
        assert user is not None
        values["user_id"] = user.id
    if data.company_id:
        company = await company_for_user(
            session, data.company_id, principal.user_id or principal.actor_id
        )
        values["company_id"] = company.id
    return values


def reject_personal_company_tokens(principal, company_id):
    if company_id and modern_personal(principal):
        raise HTTPException(403, "Personal API tokens cannot manage organization tokens")


@public_router.get("/registration/browser", response_class=RedirectResponse, status_code=303)
async def registration_browser(request: Request):
    return platform_redirect(request, "/register")


@public_router.post("/users", status_code=201, response_model=UserOut)
async def create_user(data: UserCreate, request: Request):
    if not request.app.state.settings.allow_registration:
        raise HTTPException(403, "Registration is disabled")
    values = data.model_dump(exclude={"password"})
    values["password_hash"] = await hash_password(data.password)
    async with request.app.state.db.write() as session:
        user = User(**values, created_at=request.app.state.clock())
        profile = await saved(session, user)
        await assign_registration_tariffs(session, user)
        return profile


async def issue_login(data: Login, request: Request, installation: UUID4 | None = None):
    async with request.app.state.db.read() as session:
        identifier = data.login.casefold()
        user = await session.scalar(
            select(User).where(or_(User.email == identifier, User.nickname == identifier))
        )
        encoded = user.password_hash if user else DUMMY_PASSWORD_HASH
        user_id = user.id if user else None
    valid = await verify_password(encoded, data.password)
    if not valid or not user_id:
        raise HTTPException(401, "Invalid email or password")
    async with request.app.state.db.write() as session:
        user = await session.get(User, user_id)
        if not user or user.password_hash != encoded:
            raise HTTPException(401, "Credentials changed; retry login")
        if installation is not None:
            check_installation(await session.get(ConnectionState, str(installation)))
        now = request.app.state.clock()
        raw = secret("thr_")
        token = LoginSession(
            user_id=user.id,
            name="login",
            scopes=sorted(SCOPES),
            session_hash=digest(raw),
            expires_at=now + timedelta(seconds=request.app.state.settings.login_token_seconds),
        )
        session.add(token)
        await session.flush()
        return (
            {"access_token": raw, "token_type": "bearer", "token": public(token)},
            UserOut.model_validate(user),
        )


@public_router.post("/auth/login", response_model=out.Login)
async def login(
    data: Login,
    request: Request,
    installation: UUID4 | None = Header(default=None, alias="X-PowerCell-Installation"),
):
    issued, _ = await issue_login(data, request, installation)
    return issued


@router.delete("/auth/sessions/{session_id}", status_code=204)
async def revoke_session(session_id: UUID, request: Request):
    async with request.app.state.db.write() as session:
        principal = await authenticate(session, request, "manage")
        row = await session.get(LoginSession, str(session_id))
        if row is None or row.user_id != personal(principal):
            raise HTTPException(404, "Session not found")
        row.revoked_at = request.app.state.clock()


async def profile_user(session, user_id):
    """Retain the coded 401 contract if the profile disappears after authentication."""
    user = await session.get(User, user_id)
    if user is None:
        raise ProtocolError("token_invalid", "Invalid token issuer", status_code=401)
    return user


@router.get("/users", response_model=list[UserOut])
async def list_users(request: Request):
    async with request.app.state.db.read() as session:
        principal = await authenticate(session, request)
        return [await profile_user(session, personal(principal))]


@router.get("/users/me", response_model=UserOut)
async def me(request: Request):
    async with request.app.state.db.read() as session:
        principal = await authenticate(session, request)
        return await profile_user(session, personal(principal))


@router.get("/users/{user_id}", response_model=UserOut)
async def get_user(user_id: UUID, request: Request):
    async with request.app.state.db.read() as session:
        principal = await authenticate(session, request)
        if visible_uuid(personal(principal)) != str(user_id):
            raise HTTPException(404, "User not found")
        return await profile_user(session, personal(principal))


async def authorize_user_update(session, request, user_id, password_change):
    principal = await authenticate(session, request, "manage")
    if visible_uuid(personal(principal)) != str(user_id):
        raise HTTPException(404, "User not found")
    if password_change and not SCOPES <= principal.scopes:
        raise HTTPException(403, "Changing a password requires a token with all scopes")


@router.patch("/users/{user_id}", response_model=UserOut)
async def update_user(user_id: UUID, data: UserUpdate, request: Request):
    password_change = data.password is not None
    password_hash = None
    if password_change:
        async with request.app.state.db.read() as session:
            await authorize_user_update(session, request, user_id, password_change)
        # Reject unauthorized work before Argon2, without holding the write lock
        # while hashing. Recheck credentials before committing the new password.
        password_hash = await hash_password(data.password)
    async with request.app.state.db.write() as session:
        await authorize_user_update(session, request, user_id, password_change)
        user = await session.get(User, personal(await authenticate(session, request, "manage")))
        previous_email = user.email
        for key, value in data.model_dump(exclude={"password"}, exclude_none=True).items():
            setattr(user, key, value)
        if "nickname" in data.model_fields_set and data.nickname is None:
            user.nickname = None
        if user.email != previous_email:
            await session.execute(
                update(CompanyInvitation)
                .where(
                    CompanyInvitation.invitee_user_id.is_(None),
                    CompanyInvitation.email == previous_email,
                    CompanyInvitation.status == "pending",
                )
                .values(status="revoked")
            )
        if password_hash:
            user.password_hash = password_hash
            user_key = (
                visible_uuid(user.id).replace("-", "").replace("{", "").replace("}", "").lower()
            )
            for model, issuer in (
                (AccessToken, AccessToken.created_by_user_id),
                (LegacyCredential, LegacyCredential.created_by_user_id),
                (LoginSession, LoginSession.user_id),
            ):
                await session.execute(
                    update(model)
                    .where(issuer == user.id)
                    .values(revoked_at=request.app.state.clock())
                )
            await session.execute(
                update(CompanyInvitation)
                .where(
                    uuid_key_sql(CompanyInvitation.created_by_user_id) == user_key,
                    CompanyInvitation.status == "pending",
                )
                .values(status="revoked")
            )
            await revoke_password_agent_credentials(session, user.id, request.app.state.clock())
        return await saved(session, user)


async def delete_empty_payment_accounts(session, owner):
    ledger_history = (
        select(PaymentLedgerEntry.id)
        .where(PaymentLedgerEntry.payment_account_id == PaymentAccount.id)
        .exists()
    )
    await session.execute(
        delete(PaymentAccount).where(owner, PaymentAccount.balance == Decimal(0), ~ledger_history)
    )


@router.delete("/users/{user_id}", status_code=204)
async def delete_user(user_id: UUID, request: Request):
    async with request.app.state.db.write() as session:
        principal = await authenticate(session, request, "manage")
        if visible_uuid(personal(principal)) != str(user_id):
            raise HTTPException(404, "User not found")
        user = await session.get(User, personal(principal))
        assert user is not None
        if await session.scalar(
            select(Membership.id).where(Membership.user_id == user.id).limit(1)
        ):
            raise HTTPException(409, "Leave company memberships before deleting the user")
        # A former creator may still be recorded as the company founder. Transfer
        # that historical pointer to a current creator so a living company does
        # not permanently block account deletion.
        created_companies = await session.scalars(
            select(Company).where(Company.created_by_user_id == user.id)
        )
        for company in created_companies:
            replacement = await session.scalar(
                select(Membership.user_id)
                .where(
                    Membership.company_id == company.id,
                    Membership.role == "creator",
                )
                .limit(1)
            )
            if replacement is None:
                raise HTTPException(409, "A company must retain a creator")
            company.created_by_user_id = replacement
        # A transferred computer keeps its original registrant in a required FK.
        # Point that historical field at the current owner so it cannot block
        # account deletion forever. Revoke before that reassignment so legacy
        # NULL-issuer keys on company/transferred computers are still found.
        await revoke_user_agent_credentials(session, user.id, request.app.state.clock())
        registered_computers = await session.scalars(
            select(Computer).where(Computer.registered_by_user_id == user.id)
        )
        if await session.scalar(
            select(ComputerOwnership.id).where(ComputerOwnership.user_id == user.id).limit(1)
        ):
            raise HTTPException(409, "Delete owned computers before deleting the user")
        for computer in registered_computers:
            ownership = await session.scalar(
                select(ComputerOwnership).where(ComputerOwnership.computer_id == computer.id)
            )
            if ownership is not None and ownership.user_id:
                replacement = ownership.user_id
            elif ownership is not None:
                replacement = await session.scalar(
                    select(Membership.user_id)
                    .where(
                        Membership.company_id == ownership.company_id,
                        Membership.role == "creator",
                    )
                    .limit(1)
                )
            else:
                replacement = None
            if replacement is None or replacement == user.id:
                raise HTTPException(409, "Delete owned computers before deleting the user")
            computer.registered_by_user_id = replacement
        user_key = visible_uuid(user.id).replace("-", "").replace("{", "").replace("}", "").lower()
        await session.execute(
            update(CIRouteRevision)
            .where(uuid_key_sql(CIRouteRevision.actor_id) == user_key)
            .values(actor_id=None)
        )
        await session.execute(
            update(CIRoute)
            .where(uuid_key_sql(CIRoute.authorized_by) == user_key)
            .values(authorized_by=None)
        )
        routes = await session.scalars(
            select(CIRoute).where(uuid_key_sql(CIRoute.created_by) == user_key)
        )
        for route in routes:
            if route.company_id is None:
                if route.user_id is None:
                    raise HTTPException(  # pragma: no cover - owner invariant
                        409, "A CI route must retain an owner"
                    )
                if visible_uuid(route.user_id) == visible_uuid(user.id):
                    raise HTTPException(409, "Delete personal CI routes before deleting the user")
                replacement = route.user_id
            else:
                replacement = await session.scalar(
                    select(Membership.user_id)
                    .where(
                        Membership.company_id == route.company_id,
                        Membership.role == "creator",
                        uuid_key_sql(Membership.user_id) != user_key,
                    )
                    .limit(1)
                )
                if replacement is None:
                    raise HTTPException(
                        409, "A CI route must retain a creator"
                    )  # pragma: no cover - data invariant
            route.created_by = replacement
        await delete_owned_artifacts(session, user_id=user.id)
        avatar_file_id = user.avatar_file_id
        user.avatar_file_id = None
        user.avatar_version = None
        await session.flush()
        if avatar_file_id:
            await SqliteFileStorage(session).delete(avatar_file_id)
        owners = select(TokenOwnership.id).where(TokenOwnership.user_id == user.id)
        await session.execute(delete(GitHubOAuthFlow).where(GitHubOAuthFlow.user_id == user.id))
        await session.execute(delete(GitHubAccount).where(GitHubAccount.user_id == user.id))
        await session.execute(delete(LoginSession).where(LoginSession.user_id == user.id))
        for model in (AccessToken, LegacyCredential):
            await session.execute(delete(model).where(model.ownership_id.in_(owners)))
        await session.execute(delete(TokenOwnership).where(TokenOwnership.user_id == user.id))
        # Revoked or already expired tokens for company owners no longer serve
        # the departing user; keeping created_by_user_id would block account
        # deletion forever after the user leaves the company.
        now = request.app.state.clock()
        for model in (AccessToken, LegacyCredential):
            await session.execute(
                delete(model).where(
                    model.created_by_user_id == user.id,
                    or_(model.revoked_at.is_not(None), model.expires_at <= now),
                )
            )
        await delete_empty_payment_accounts(
            session, PaymentAccount.user_id == visible_uuid(user.id)
        )
        user_key = visible_uuid(user.id).replace("-", "").replace("{", "").replace("}", "").lower()
        await session.execute(
            update(CompanyInvitation)
            .where(
                or_(
                    uuid_key_sql(CompanyInvitation.invitee_user_id) == user_key,
                    uuid_key_sql(CompanyInvitation.created_by_user_id) == user_key,
                    and_(
                        CompanyInvitation.invitee_user_id.is_(None),
                        CompanyInvitation.email == user.email,
                    ),
                ),
                CompanyInvitation.status == "pending",
            )
            .values(status="revoked")
        )
        await session.delete(user)


@router.post("/companies", status_code=201, response_model=out.Company)
async def create_company(data: CompanyInput, request: Request):
    async with request.app.state.db.write() as session:
        principal = await authenticate(session, request, "manage")
        user_id = personal(principal)
        company = Company(name=data.name, created_by_user_id=user_id)
        session.add(company)
        await session.flush()
        member = Membership(user_id=user_id, company_id=company.id, role="creator")
        session.add(member)
        await session.flush()
        return {
            **public(company),
            "my_role": "creator",
            "my_permissions": sorted(PERMISSIONS),
            "my_membership_id": member.id,
            "computer_count": 0,
            "member_count": 1,
        }


@router.get("/companies", response_model=list[out.Company])
async def list_companies(
    request: Request, limit: int = Query(100, ge=1, le=200), offset: PaginationOffset = 0
):
    async with authenticated_snapshot(request) as (session, principal):
        condition = (
            Company.id == principal.company_id
            if principal.company_id
            else Company.id.in_(
                select(Membership.company_id).where(Membership.user_id == principal.user_id)
            )
        )
        rows = (
            await session.execute(
                select(Company, Membership)
                .join(Membership, Membership.company_id == Company.id)
                .where(condition)
                .where(Membership.user_id == (principal.user_id or principal.actor_id))
                .order_by(Company.created_at, Company.id)
                .limit(limit)
                .offset(offset)
            )
        ).all()
        counts = await organization_counts(session, (company.id for company, _ in rows))
        return [
            {
                **public(company),
                **counts[company.id],
                "my_role": member.role,
                "my_permissions": sorted(effective_permissions(member.role, member.permissions)),
                "my_membership_id": member.id,
            }
            for company, member in rows
        ]


@router.get("/companies/{company_id}", response_model=out.Company)
async def get_company(company_id: UUID, request: Request, response: Response):
    async with authenticated_snapshot(request) as (session, principal):
        member = await company_access(
            session, principal, str(company_id), include_check_revision=True
        )
        company = await session.get(Company, member.company_id)
        counts = (await organization_counts(session, [company.id]))[company.id]
        response.headers[COMPUTER_POOL_CHECK_REVISION_HEADER] = str(await current_revision(session))
        return {
            **public(company),
            **counts,
            "my_role": member.role,
            "my_permissions": sorted(effective_permissions(member.role, member.permissions)),
            "my_membership_id": member.id,
        }


async def company_for_user(session, company_id, user_id):
    """Resolve a legacy company spelling to the one this user actually belongs to."""
    normalized = str(company_id).replace("-", "").replace("{", "").replace("}", "").lower()
    rows = (
        await session.scalars(select(Company).where(owner_key_sql(Company) == normalized))
    ).all()
    roles = [(row, await membership_role(session, user_id, row.id)) for row in rows]
    creators = [row for row, role in roles if role == "creator"]
    if len(creators) == 1:
        return creators[0]
    if len(creators) > 1:
        raise HTTPException(
            409, "Ambiguous stored company"
        )  # pragma: no cover - SQLite-only duplicates
    members = [row for row, role in roles if role is not None]
    if len(members) == 1:
        return members[0]
    raise HTTPException(404, "Company not found")


@router.patch("/companies/{company_id}", response_model=out.Company)
async def update_company(company_id: UUID, data: CompanyInput, request: Request):
    async with request.app.state.db.write() as session:
        principal = await authenticate(session, request, "manage")
        member = await company_access(session, principal, str(company_id), admin=True)
        company = await session.get(Company, member.company_id)
        company.name = data.name
        company_key = (
            visible_uuid(company.id).replace("-", "").replace("{", "").replace("}", "").lower()
        )
        await session.execute(
            update(CompanyInvitation)
            .where(
                uuid_key_sql(CompanyInvitation.company_id) == company_key,
                CompanyInvitation.status == "pending",
            )
            .values(company_name=data.name)
        )
        return {
            **public(company),
            **(await organization_counts(session, [company.id]))[company.id],
            "my_role": member.role,
            "my_permissions": sorted(effective_permissions(member.role, member.permissions)),
            "my_membership_id": member.id,
        }


@router.delete("/companies/{company_id}", status_code=204)
async def delete_company(company_id: UUID, request: Request):
    async with request.app.state.db.write() as session:
        principal = await authenticate(session, request, "manage")
        user_id = personal(principal)
        company = await company_for_user(session, company_id, user_id)
        role = await membership_role(session, user_id, company.id)
        if role != "creator":
            raise HTTPException(403, "Company creator required")
        if await session.scalar(
            select(Membership.id)
            .where(Membership.company_id == company.id, Membership.user_id != user_id)
            .limit(1)
        ):
            raise HTTPException(409, "Other members must leave before deleting the company")
        if await session.scalar(
            select(TokenOwnership.id).where(TokenOwnership.company_id == company.id).limit(1)
        ):
            raise HTTPException(409, "Remove company token ownerships before deleting the company")
        # The sole creator membership is intrinsic to an otherwise empty company.
        # Other resources remain protected by their foreign keys; failures roll back
        # this membership deletion together with the attempted company deletion.
        await delete_owned_artifacts(session, company_id=company.id)
        image_file_ids = {
            file_id
            for file_id in (company.avatar_file_id, company.background_file_id)
            if file_id is not None
        }
        company.avatar_file_id = None
        company.background_file_id = None
        company.avatar_version = None
        company.background_version = None
        await session.flush()
        storage = SqliteFileStorage(session)
        for file_id in image_file_ids:
            await storage.delete(file_id)
        await session.execute(
            delete(Membership).where(
                Membership.company_id == company.id, Membership.user_id == user_id
            )
        )
        await delete_empty_payment_accounts(
            session, PaymentAccount.company_id == visible_uuid(company.id)
        )
        await session.delete(company)
        await session.execute(
            update(CompanyInvitation)
            .where(
                uuid_key_sql(CompanyInvitation.company_id)
                == visible_uuid(company.id)
                .replace("-", "")
                .replace("{", "")
                .replace("}", "")
                .lower(),
                CompanyInvitation.status == "pending",
            )
            .values(status="revoked")
        )


async def membership_change_allowed(session, principal, company_id, old_role, new_role):
    member = await company_access(session, principal, company_id, permission="members.manage")
    personal(principal)
    if (
        old_role in {"creator", "admin"} or new_role in {"creator", "admin"}
    ) and member.role != "creator":
        raise HTTPException(403, "Only a creator may manage privileged memberships")
    if old_role == "creator" and new_role != "creator":
        count = await session.scalar(
            select(func.count())
            .select_from(Membership)
            .where(Membership.company_id == company_id, Membership.role == "creator")
        )
        if count <= 1:
            raise HTTPException(409, "A company must retain at least one creator")
    return member


@router.post("/memberships", status_code=201, response_model=out.Membership)
async def create_membership(data: MembershipCreate, request: Request):
    async with request.app.state.db.write() as session:
        principal = await authenticate(session, request, "manage")
        issuer = await membership_change_allowed(
            session, principal, str(data.company_id), None, data.role
        )
        check_grant(issuer, data.role, data.permissions)
        user = (
            await resolve_user(session, data.identifier)
            if data.identifier
            else await owner_by_uuid(session, User, data.user_id)
        )
        if not user:
            raise HTTPException(404, "User not found")
        row = Membership(
            user_id=user.id,
            company_id=issuer.company_id,
            role=data.role,
            permissions=sorted(set(data.permissions)) if data.permissions is not None else None,
        )
        session.add(row)
        await session.flush()
        return member_with_profile(row, user)


def membership_search_cte(matches, dialect):
    matching_members = matches.cte("matching_members")
    if dialect.name == "sqlite" and dialect.server_version_info >= (3, 35):
        # SQLite can otherwise evaluate the CTE separately for each consumer.
        return matching_members.prefix_with("MATERIALIZED")
    return matching_members


def membership_page_statement(page, counts, dialect):
    if dialect.name == "postgresql":
        # Bound profile reads to the selected IDs even with a generic plan and unknown offset.
        profiles = (
            select(Membership, *MEMBER_PROFILE_COLUMNS)
            .join(User, User.id == Membership.user_id)
            .where(Membership.id == page.c.id)
            .correlate(page)
            .limit(1)
            .lateral("page_profile")
        )
        return (
            select(aliased(Membership, profiles), aliased(User, profiles), counts)
            .select_from(counts)
            .outerjoin(page, true())
            .outerjoin(profiles, true())
            .order_by(page.c.id)
        )
    return (
        select(Membership, User, counts)
        .select_from(counts)
        .outerjoin(page, true())
        .outerjoin(Membership, Membership.id == page.c.id)
        .outerjoin(User, User.id == Membership.user_id)
        .options(load_only(*MEMBER_PROFILE_COLUMNS, raiseload=True))
        .order_by(page.c.id)
    )


@router.get("/memberships", response_model=list[out.Membership])
async def list_memberships(
    request: Request,
    response: Response,
    company_id: UUID,
    limit: int = Query(100, ge=1, le=200),
    offset: PaginationOffset = 0,
    user_id: UUID | None = None,
    q: str = Query("", max_length=201, pattern=r"^[^\x00]*$"),
):
    async with authenticated_snapshot(request) as (session, principal):
        member = await company_access(
            session,
            principal,
            str(company_id),
            include_membership_id=True,
            include_check_revision=True,
        )
        conditions = [Membership.company_id == member.company_id]
        if user_id:
            filtered_user = await owner_by_uuid(session, User, user_id)
            if filtered_user is None:
                conditions.append(Membership.user_id.is_(None))
            else:
                conditions.append(Membership.user_id == filtered_user.id)
        matches = select(Membership.id).where(*conditions)
        unfiltered = (
            select(func.count()).select_from(Membership).where(*conditions).scalar_subquery()
        )
        total = unfiltered
        query = normalize_name(" ".join(q.split()))
        if query:
            matching_profile = (
                select(User.id)
                .where(
                    User.id == Membership.user_id,
                    or_(
                        User.name_search.contains(query, autoescape=True),
                        User.nickname.contains(query.removeprefix("@") or query, autoescape=True),
                        and_(
                            User.name_search == "",
                            User.nickname.is_(None),
                            func.substr(cast(User.id, String), 1, 8).contains(
                                query, autoescape=True
                            ),
                        ),
                    ),
                )
                .correlate(Membership)
                .scalar_subquery()
            )
            # Search only profiles of this company's members, then reuse the ID
            # set for the exact total and page, even for a common search term.
            matching_members = membership_search_cte(
                matches.where(matching_profile.is_not(None)), session.bind.dialect
            )
            total = select(func.count()).select_from(matching_members).scalar_subquery()
            matches = select(matching_members.c.id)
        page = matches.order_by(matches.selected_columns.id).limit(limit).offset(offset).subquery()
        # Anchor the response on the totals so even an empty/out-of-range page has counts.
        counts = select(
            total.label("total"), *([unfiltered.label("unfiltered")] if query else [])
        ).subquery()
        rows = (
            await session.execute(membership_page_statement(page, counts, session.bind.dialect))
        ).all()
        response.headers["X-Total-Count"] = str(rows[0].total)
        if query:
            response.headers["X-Total-Unfiltered-Count"] = str(rows[0].unfiltered)
        response.headers.update(organization_membership_headers(principal, member))
        response.headers[COMPUTER_POOL_CHECK_REVISION_HEADER] = str(await current_revision(session))
        return [
            member_with_profile(member, user) for member, user, *_ in rows if member is not None
        ]


async def get_membership(session, membership_id):
    row = await session.get(Membership, str(membership_id))
    if row is None:
        normalized = (
            visible_uuid(membership_id).replace("-", "").replace("{", "").replace("}", "").lower()
        )
        row = await session.scalar(
            select(Membership).where(owner_key_sql(Membership) == normalized).limit(1)
        )
    if not row:
        raise HTTPException(404, "Membership not found")
    return row


async def revoke_membership_tokens(session, membership, now):
    owners = select(TokenOwnership.id).where(TokenOwnership.company_id == membership.company_id)
    for model in (AccessToken, LegacyCredential):
        await session.execute(
            update(model)
            .where(
                model.ownership_id.in_(owners),
                model.created_by_user_id == membership.user_id,
                model.revoked_at.is_(None),
            )
            .values(revoked_at=now)
        )
    user = await session.get(User, membership.user_id)
    assert user is not None
    company_key = (
        visible_uuid(membership.company_id)
        .replace("-", "")
        .replace("{", "")
        .replace("}", "")
        .lower()
    )
    user_key = (
        visible_uuid(membership.user_id).replace("-", "").replace("{", "").replace("}", "").lower()
    )
    conditions = [
        uuid_key_sql(CompanyInvitation.created_by_user_id) == user_key,
        uuid_key_sql(CompanyInvitation.invitee_user_id) == user_key,
        and_(
            CompanyInvitation.invitee_user_id.is_(None),
            CompanyInvitation.email == user.email,
        ),
    ]
    await session.execute(
        update(CompanyInvitation)
        .where(
            uuid_key_sql(CompanyInvitation.company_id) == company_key,
            or_(*conditions),
            CompanyInvitation.status == "pending",
        )
        .values(status="revoked")
    )


async def revoke_agent_credentials(session, condition, now):
    credentials = await session.execute(
        select(Computer, AgentCredential)
        .join(AgentCredential, AgentCredential.computer_id == Computer.id)
        .where(condition, AgentCredential.revoked_at.is_(None))
    )
    for computer, credential in credentials:
        had_session = computer.session_id is not None
        await invalidate_computer(session, computer, now, "credential_rotated")
        computer.session_id = None
        computer.lease_expires_at = None
        state = await session.get(ConnectionState, computer.id)
        if state is not None and computer.runtime in POWERCELL_GUESTS:
            # Keep the binding and attempt hash for explicit recovery or cancellation.
            credential.revoked_at = now
            if not state.cancellable or had_session:
                state.advance()
        else:
            await session.delete(credential)
            if state is not None:
                state.advance()


async def revoke_membership_agent_credentials(session, membership, now):
    """Invalidate agents tied to a member losing company access.

    Why: issuer credentials must die with the member, while legacy rows without
    an issuer fall back to the computer registrant or connection.
    """
    company_key = (
        visible_uuid(membership.company_id)
        .replace("-", "")
        .replace("{", "")
        .replace("}", "")
        .lower()
    )
    user_key = (
        visible_uuid(membership.user_id).replace("-", "").replace("{", "").replace("}", "").lower()
    )
    company_computers = (
        select(Computer.id)
        .join(ComputerOwnership, ComputerOwnership.computer_id == Computer.id)
        .where(uuid_key_sql(ComputerOwnership.company_id) == company_key)
    )
    user_computers = (
        select(Computer.id)
        .join(ComputerOwnership, ComputerOwnership.computer_id == Computer.id)
        .where(
            uuid_key_sql(ComputerOwnership.company_id) == company_key,
            or_(
                uuid_key_sql(Computer.registered_by_user_id) == user_key,
                uuid_key_sql(Computer.connected_user_id) == user_key,
            ),
        )
    )
    condition = and_(
        AgentCredential.computer_id.in_(company_computers),
        or_(
            uuid_key_sql(AgentCredential.created_by_user_id) == user_key,
            and_(
                AgentCredential.created_by_user_id.is_(None),
                AgentCredential.computer_id.in_(user_computers),
            ),
        ),
    )
    await revoke_agent_credentials(session, condition, now)


async def revoke_password_agent_credentials(session, user_id, now):
    """Revoke issued keys and legacy personal keys after a password change.

    Why: legacy rows have no issuer, but a personally owned computer still
    belongs to the account that changed its password.
    """
    user_key = visible_uuid(user_id).replace("-", "").replace("{", "").replace("}", "").lower()
    personal_computers = select(ComputerOwnership.computer_id).where(
        uuid_key_sql(ComputerOwnership.user_id) == user_key
    )
    unowned_computers = select(Computer.id).where(
        uuid_key_sql(Computer.registered_by_user_id) == user_key,
        ~select(ComputerOwnership.id).where(ComputerOwnership.computer_id == Computer.id).exists(),
    )
    condition = or_(
        uuid_key_sql(AgentCredential.created_by_user_id) == user_key,
        and_(
            AgentCredential.created_by_user_id.is_(None),
            or_(
                AgentCredential.computer_id.in_(personal_computers),
                AgentCredential.computer_id.in_(unowned_computers),
            ),
        ),
    )
    await revoke_agent_credentials(session, condition, now)


async def revoke_user_agent_credentials(session, user_id, now):
    """Invalidate agents recorded for a deleted account."""
    user_key = visible_uuid(user_id).replace("-", "").replace("{", "").replace("}", "").lower()
    user_computers = select(Computer.id).where(
        or_(
            uuid_key_sql(Computer.registered_by_user_id) == user_key,
            uuid_key_sql(Computer.connected_user_id) == user_key,
        )
    )
    condition = or_(
        uuid_key_sql(AgentCredential.created_by_user_id) == user_key,
        and_(
            AgentCredential.created_by_user_id.is_(None),
            AgentCredential.computer_id.in_(user_computers),
        ),
    )
    await revoke_agent_credentials(session, condition, now)


async def revoke_open_invitations(session, company_id):
    """Burn open bearer links when a member loses access to the company.

    Why: such links have no recipient, so a departing member who saw one could
    otherwise rejoin with whatever role or custom permissions it grants.
    """
    company_key = (
        visible_uuid(company_id).replace("-", "").replace("{", "").replace("}", "").lower()
    )
    await session.execute(
        update(CompanyInvitation)
        .where(
            uuid_key_sql(CompanyInvitation.company_id) == company_key,
            CompanyInvitation.invitee_user_id.is_(None),
            CompanyInvitation.email.is_(None),
            CompanyInvitation.status == "pending",
        )
        .values(status="revoked")
    )


@router.get("/memberships/{membership_id}", response_model=out.Membership)
async def read_membership(membership_id: UUID, request: Request):
    async with request.app.state.db.read() as session:
        principal = await authenticate(session, request)
        row = await get_membership(session, membership_id)
        await company_access(session, principal, row.company_id)
        return await member_view(session, row)


@router.patch("/memberships/{membership_id}", response_model=out.Membership)
async def update_membership(membership_id: UUID, data: MembershipUpdate, request: Request):
    async with request.app.state.db.write() as session:
        principal = await authenticate(session, request, "manage")
        row = await get_membership(session, membership_id)
        role = data.role or row.role
        permissions = (
            data.permissions
            if "permissions" in data.model_fields_set
            else (row.permissions if role == row.role else None)
        )
        issuer = await membership_change_allowed(session, principal, row.company_id, row.role, role)
        check_grant(issuer, role, permissions)
        before = effective_permissions(row.role, row.permissions)
        after = effective_permissions(role, permissions)
        now = request.app.state.clock()
        if (
            not before <= after
            or (row.role in {"creator", "admin"} and role == "user")
            or (row.role == "creator" and role != "creator")
        ):
            await revoke_membership_tokens(session, row, now)
            await revoke_open_invitations(session, row.company_id)
        if "resources.manage" in before and "resources.manage" not in after:
            await revoke_membership_agent_credentials(session, row, now)
        row.role = role
        row.permissions = sorted(set(permissions)) if permissions is not None else None
        return await member_view(session, row)


@router.delete("/memberships/{membership_id}", status_code=204)
async def delete_membership(membership_id: UUID, request: Request):
    async with request.app.state.db.write() as session:
        principal = await authenticate(session, request, "manage")
        row = await get_membership(session, membership_id)
        if not principal.user_id or (row.user_id == principal.user_id and row.role != "creator"):
            # A non-creator can leave with no grants. Check visibility before rejecting company credentials.
            await company_access(session, principal, row.company_id, permission=None)
            personal(principal)
        else:
            await membership_change_allowed(session, principal, row.company_id, row.role, None)
        now = request.app.state.clock()
        await revoke_membership_tokens(session, row, now)
        await revoke_membership_agent_credentials(session, row, now)
        await revoke_open_invitations(session, row.company_id)
        await session.delete(row)


@router.post("/token-ownerships", status_code=201, response_model=out.TokenOwnership)
async def create_token_owner(data: OwnerInput, request: Request):
    async with request.app.state.db.write() as session:
        principal = await authenticate(session, request, "manage")
        personal(principal)
        values = await validate_owner(session, principal, data)
        reject_personal_company_tokens(principal, values["company_id"])
        return await saved(session, TokenOwnership(**values))


@router.get("/token-ownerships", response_model=list[out.TokenOwnership])
async def list_token_owners(
    request: Request, limit: int = Query(100, ge=1, le=200), offset: PaginationOffset = 0
):
    async with request.app.state.db.read() as session:
        principal = await authenticate(session, request)
        rows = await session.scalars(
            select(TokenOwnership)
            .where(owned_filter(TokenOwnership, principal))
            .order_by(TokenOwnership.id)
            .limit(limit)
            .offset(offset)
        )
        return [public(row) for row in rows]


@router.get("/token-ownerships/{ownership_id}", response_model=out.TokenOwnership)
async def get_token_owner(ownership_id: UUID, request: Request):
    async with request.app.state.db.read() as session:
        principal = await authenticate(session, request)
        return public(await owned(session, TokenOwnership, ownership_id, principal))


@router.patch("/token-ownerships/{ownership_id}", response_model=out.TokenOwnership)
async def update_token_owner(ownership_id: UUID, data: OwnerInput, request: Request):
    async with request.app.state.db.write() as session:
        principal = await authenticate(session, request, "manage")
        personal(principal)
        row = await owned(session, TokenOwnership, ownership_id, principal, admin=True)
        for model in (AccessToken, LegacyCredential):
            if await session.scalar(select(model.id).where(model.ownership_id == row.id).limit(1)):
                raise HTTPException(409, "Delete attached tokens before changing their ownership")
        updates = await validate_owner(session, principal, data)
        reject_personal_company_tokens(principal, row.company_id or updates["company_id"])
        for key, value in updates.items():
            setattr(row, key, value)
        return public(row)


@router.delete("/token-ownerships/{ownership_id}", status_code=204)
async def delete_token_owner(ownership_id: UUID, request: Request):
    async with request.app.state.db.write() as session:
        principal = await authenticate(session, request, "manage")
        personal(principal)
        row = await owned(session, TokenOwnership, ownership_id, principal, admin=True)
        reject_personal_company_tokens(principal, row.company_id)
        for model in (AccessToken, LegacyCredential):
            await session.execute(delete(model).where(model.ownership_id == row.id))
        await session.delete(row)


@router.post("/access-tokens", status_code=201, response_model=out.IssuedToken)
async def create_token(data: TokenCreate, request: Request):
    async with request.app.state.db.write() as session:
        principal = await authenticate(session, request, "manage")
        actor_id = personal(principal)
        owner = await owned(session, TokenOwnership, data.ownership_id, principal, admin=True)
        reject_personal_company_tokens(principal, owner.company_id)
        if not set(data.scopes) <= principal.scopes:
            raise HTTPException(403, "Cannot issue scopes absent from the current token")
        token, raw = await issue_token(
            session,
            owner,
            actor_id,
            data.name,
            set(data.scopes),
            request.app.state.clock() + timedelta(seconds=data.expires_in_seconds)
            if data.expires_in_seconds is not None
            else None,
        )
        return {**public(token), "token": raw}


@router.get("/access-tokens", response_model=list[out.AccessToken])
async def list_tokens(
    request: Request, limit: int = Query(100, ge=1, le=200), offset: PaginationOffset = 0
):
    async with request.app.state.db.read() as session:
        principal = await authenticate(session, request)
        # Project only public fields and apply ownership before paging both stores.
        statement = union_all(
            *(
                select(
                    *(getattr(model, field).label(field) for field in out.AccessToken.model_fields)
                )
                .join(TokenOwnership, model.ownership_id == TokenOwnership.id)
                .where(owned_filter(TokenOwnership, principal))
                for model in (AccessToken, LegacyCredential)
            )
        )
        return (
            (await session.execute(statement.order_by("id").limit(limit).offset(offset)))
            .mappings()
            .all()
        )


async def token_for_user(session, principal, token_id, admin=False):
    token = await session.get(AccessToken, str(token_id))
    if token is None:
        token = await session.get(LegacyCredential, str(token_id))
    if not token:
        raise HTTPException(404, "Token not found")
    await owned(session, TokenOwnership, token.ownership_id, principal, admin=admin)
    return token


async def reject_company_token_management(session, principal, token):
    """A personal credential cannot modify or delete an organization token."""
    company_id = await session.scalar(
        select(TokenOwnership.company_id).where(TokenOwnership.id == token.ownership_id)
    )
    reject_personal_company_tokens(principal, company_id)


@router.get("/access-tokens/{token_id}", response_model=out.AccessToken)
async def get_token(token_id: UUID, request: Request):
    async with request.app.state.db.read() as session:
        return public(await token_for_user(session, await authenticate(session, request), token_id))


@router.patch("/access-tokens/{token_id}", response_model=out.AccessToken)
async def update_token(token_id: UUID, data: TokenUpdate, request: Request):
    async with request.app.state.db.write() as session:
        principal = await authenticate(session, request, "manage")
        token = await token_for_user(session, principal, token_id, admin=True)
        await reject_company_token_management(session, principal, token)
        if data.name is not None:
            token.name = data.name
        if data.revoke:
            token.revoked_at = request.app.state.clock()
        return public(token)


@router.delete("/access-tokens/{token_id}", status_code=204)
async def delete_token(token_id: UUID, request: Request):
    async with request.app.state.db.write() as session:
        principal = await authenticate(session, request, "manage")
        token = await token_for_user(session, principal, token_id, admin=True)
        await reject_company_token_management(session, principal, token)
        await session.delete(token)
