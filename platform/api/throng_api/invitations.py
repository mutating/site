"""Addressed inbox invitations and revocable, expiring, single-use share links."""

from datetime import timedelta
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import EmailStr, TypeAdapter, ValidationError
from sqlalchemy import and_, func, or_, select

from throng_api import outputs as out
from throng_api.accounts import get_membership, membership_change_allowed, profile_user
from throng_api.database import (
    COMPUTER_POOL_CHECK_REVISION_HEADER,
    current_revision,
)
from throng_api.file_storage import SqliteFileStorage
from throng_api.models import Company, CompanyInvitation, Membership, User, visible_uuid
from throng_api.organization_counts import organization_counts
from throng_api.permissions import effective_permissions
from throng_api.schemas import InvitationCreate, PaginationOffset
from throng_api.security import (
    SCOPES,
    Principal,
    access_token_scheme,
    authenticate,
    authenticated_snapshot,
    company_access,
    digest,
    organization_membership_headers,
    owner_by_uuid,
    owner_key_sql,
    personal,
    secret,
    uuid_key_sql,
)
from throng_api.serialization import public
from throng_api.sharing import check_grant, grant_allowed, member_profile, member_view, resolve_user

router = APIRouter(
    prefix="/v1", tags=["organization sharing"], dependencies=[Depends(access_token_scheme)]
)


def invitation_view(row, now, link_check_revision=None):
    view = {
        **public(row),
        "status": "expired" if row.status == "pending" and row.expires_at <= now else row.status,
        "effective_permissions": sorted(effective_permissions(row.role, row.permissions)),
    }
    if link_check_revision is not None:
        view["link_version"] = digest(f"invitation-link:{row.token_hash}")
        view["link_check_revision"] = link_check_revision
    return view


def recipient_condition(user):
    user_key = visible_uuid(user.id).replace("-", "").replace("{", "").replace("}", "").lower()
    return or_(
        uuid_key_sql(CompanyInvitation.invitee_user_id) == user_key,
        and_(CompanyInvitation.invitee_user_id.is_(None), CompanyInvitation.email == user.email),
    )


def addressed_to(row, user):
    return (
        visible_uuid(row.invitee_user_id) == visible_uuid(user.id)
        if row.invitee_user_id
        else (row.email is None or row.email == user.email)
    )


def pending(row, now):
    if row.status != "pending" or row.expires_at <= now:
        raise HTTPException(410, "Invitation is no longer available")


async def invitation_for_manager(session, principal, invitation_id, now):
    row = await session.get(CompanyInvitation, str(invitation_id))
    if not row:
        raise HTTPException(404, "Invitation not found")
    issuer = await membership_change_allowed(session, principal, row.company_id, None, row.role)
    pending(row, now)
    return row, issuer


@router.get("/companies/{company_id}/users/lookup", response_model=out.MemberProfile)
async def lookup_user(
    company_id: UUID,
    request: Request,
    identifier: str = Query(min_length=1, max_length=320, pattern=r"^[^\x00]*$"),
):
    async with authenticated_snapshot(request, "manage") as (session, principal):
        await company_access(session, principal, str(company_id), permission="members.manage")
        user = await resolve_user(session, identifier)
        if not user:
            raise HTTPException(404, "User not found")
        return member_profile(user)


@router.get("/memberships/{membership_id}/avatar", response_class=Response)
async def member_avatar(membership_id: UUID, request: Request):
    async with authenticated_snapshot(request) as (session, principal):
        row = await get_membership(session, membership_id)
        await company_access(session, principal, row.company_id, permission="members.read")
        file_id = await session.scalar(select(User.avatar_file_id).where(User.id == row.user_id))
        file = await SqliteFileStorage(session).read(file_id) if file_id else None
        if file is None:
            raise HTTPException(404, "Avatar not found")
        return Response(
            file.content,
            media_type="image/webp",
            headers={"Cache-Control": "private, no-store"},
        )


@router.post("/invitations", status_code=201, response_model=out.CreatedInvitation)
async def create_invitation(data: InvitationCreate, request: Request):
    async with request.app.state.db.write() as session:
        principal = await authenticate(session, request, "manage")
        company_id = str(data.company_id)
        issuer = await grant_allowed(session, principal, company_id, data.role, data.permissions)
        company_id = issuer.company_id
        company = await session.get(Company, company_id)
        invitation_company = visible_uuid(company_id)
        invitation_company_key = (
            invitation_company.replace("-", "").replace("{", "").replace("}", "").lower()
        )
        invitee = await resolve_user(session, data.identifier) if data.identifier else None
        email = invitee.email if invitee else None
        if data.identifier and not invitee:
            try:
                email = str(TypeAdapter(EmailStr).validate_python(data.identifier)).casefold()
            except ValidationError:
                raise HTTPException(404, "User not found") from None
        now = request.app.state.clock()
        if invitee:
            if await session.scalar(
                select(Membership.id).where(
                    Membership.company_id == company_id, Membership.user_id == invitee.id
                )
            ):
                raise HTTPException(409, "User is already a member")
        if email:
            duplicate_conditions = [
                and_(
                    CompanyInvitation.invitee_user_id.is_(None),
                    CompanyInvitation.email == email,
                )
            ]
            if invitee:
                invitee_key = (
                    visible_uuid(invitee.id)
                    .replace("-", "")
                    .replace("{", "")
                    .replace("}", "")
                    .lower()
                )
                duplicate_conditions.append(
                    uuid_key_sql(CompanyInvitation.invitee_user_id) == invitee_key
                )
            if await session.scalar(
                select(CompanyInvitation.id).where(
                    uuid_key_sql(CompanyInvitation.company_id) == invitation_company_key,
                    or_(*duplicate_conditions),
                    CompanyInvitation.status == "pending",
                    CompanyInvitation.expires_at > now,
                )
            ):
                raise HTTPException(409, "An active invitation already exists")
        raw = secret("inv_")
        row = CompanyInvitation(
            company_id=invitation_company,
            company_name=company.name,
            created_by_user_id=visible_uuid(personal(principal)),
            invitee_user_id=visible_uuid(invitee.id) if invitee else None,
            email=email,
            role=data.role,
            permissions=sorted(set(data.permissions)) if data.permissions is not None else None,
            token_hash=digest(raw),
            expires_at=now + timedelta(seconds=data.expires_in_seconds),
        )
        session.add(row)
        await session.flush()
        return {
            **invitation_view(row, now, await current_revision(session)),
            **(await organization_counts(session, [company_id]))[company_id],
            "token": raw,
        }


@router.get("/invitations", response_model=list[out.Invitation])
async def list_invitations(
    request: Request,
    response: Response,
    company_id: UUID | None = None,
    limit: int = Query(100, ge=0, le=200),
    offset: PaginationOffset = 0,
    include_counts: bool = True,
):
    """List invitations. With limit zero, return only the total in X-Total-Count."""
    async with authenticated_snapshot(request) as (session, principal):
        user_id = personal(principal)
        now = request.app.state.clock()
        revision = None
        if company_id:
            member = await company_access(
                session,
                principal,
                str(company_id),
                permission="members.manage",
                include_membership_id=True,
                include_check_revision=True,
            )
            revision = await current_revision(session)
            response.headers.update(organization_membership_headers(principal, member))
            response.headers[COMPUTER_POOL_CHECK_REVISION_HEADER] = str(revision)
            company_key = (
                visible_uuid(company_id).replace("-", "").replace("{", "").replace("}", "").lower()
            )
            condition = uuid_key_sql(CompanyInvitation.company_id) == company_key
        else:
            user = await profile_user(session, user_id)
            # Open links are never listed publicly; addressed invitations appear only in their recipient's inbox.
            condition = and_(
                recipient_condition(user),
                CompanyInvitation.status == "pending",
                CompanyInvitation.expires_at > now,
            )
        if include_counts or not limit:
            response.headers["X-Total-Count"] = str(
                await session.scalar(
                    select(func.count()).select_from(CompanyInvitation).where(condition)
                )
            )
        if not limit:
            return []
        rows = (
            await session.scalars(
                select(CompanyInvitation)
                .where(condition)
                .order_by(CompanyInvitation.created_at.desc(), CompanyInvitation.id)
                .limit(limit)
                .offset(offset)
            )
        ).all()
        counts = {}
        if include_counts and rows:
            company_keys = {
                visible_uuid(row.company_id)
                .replace("-", "")
                .replace("{", "")
                .replace("}", "")
                .lower()
                for row in rows
            }
            companies = (
                await session.scalars(
                    select(Company).where(owner_key_sql(Company).in_(company_keys))
                )
            ).all()
            by_key = {
                visible_uuid(company.id)
                .replace("-", "")
                .replace("{", "")
                .replace("}", "")
                .lower(): company
                for company in companies
            }
            total_counts = (
                await organization_counts(session, [company.id for company in companies])
                if companies
                else {}
            )
            for row in rows:
                company = by_key.get(
                    visible_uuid(row.company_id)
                    .replace("-", "")
                    .replace("{", "")
                    .replace("}", "")
                    .lower()
                )
                if company is not None:
                    counts[row.company_id] = total_counts.get(company.id, {})
        return [
            {**invitation_view(row, now, revision), **counts.get(row.company_id, {})}
            for row in rows
        ]


@router.get("/invitations/link/{token}", response_model=out.Invitation)
async def read_link(token: str, request: Request):
    async with request.app.state.db.read(snapshot=True) as session:
        principal = await authenticate(session, request)
        row = await session.scalar(
            select(CompanyInvitation).where(CompanyInvitation.token_hash == digest(token))
        )
        if not row:
            raise HTTPException(404, "Invitation not found")
        user = await profile_user(session, personal(principal))
        if not addressed_to(row, user):
            raise HTTPException(403, "Invitation belongs to another account")
        pending(row, request.app.state.clock())
        company = await owner_by_uuid(session, Company, row.company_id)
        if company is None:
            raise HTTPException(410, "Invitation is no longer available")
        counts = (await organization_counts(session, [company.id])).get(company.id, {})
        return {
            **invitation_view(row, request.app.state.clock()),
            **counts,
        }


ALREADY_MEMBER = object()


async def accept(session, principal, row, now):
    pending(row, now)
    user_id = personal(principal)
    user = await profile_user(session, user_id)
    if not addressed_to(row, user):
        raise HTTPException(403, "Invitation belongs to another account")
    # Revalidate the issuer's live membership and grant ceiling, including pending invitations issued before demotion.
    issuer = Principal(row.created_by_user_id, None, row.created_by_user_id, SCOPES)
    issuer_member = await grant_allowed(session, issuer, row.company_id, row.role, row.permissions)
    company_id = issuer_member.company_id
    if await session.scalar(
        select(Membership.id).where(
            Membership.company_id == company_id, Membership.user_id == user.id
        )
    ):
        row.status = "revoked"
        await session.flush()
        return ALREADY_MEMBER
    member = Membership(
        company_id=company_id, user_id=user.id, role=row.role, permissions=row.permissions
    )
    session.add(member)
    row.status = "accepted"
    row.accepted_by_user_id = visible_uuid(user.id)
    await session.flush()
    return await member_view(session, member)


@router.post("/invitations/link/{token}/accept", response_model=out.Membership)
async def accept_link(token: str, request: Request):
    async with request.app.state.db.write() as session:
        principal = await authenticate(session, request, "manage")
        row = await session.scalar(
            select(CompanyInvitation).where(CompanyInvitation.token_hash == digest(token))
        )
        if not row:
            raise HTTPException(404, "Invitation not found")
        result = await accept(session, principal, row, request.app.state.clock())
    if result is ALREADY_MEMBER:
        raise HTTPException(409, "User is already a member")
    return result


@router.post("/invitations/{invitation_id}/accept", response_model=out.Membership)
async def accept_addressed(invitation_id: UUID, request: Request):
    async with request.app.state.db.write() as session:
        principal = await authenticate(session, request, "manage")
        user = await profile_user(session, personal(principal))
        row = await session.scalar(
            select(CompanyInvitation).where(
                CompanyInvitation.id == str(invitation_id), recipient_condition(user)
            )
        )
        if not row:
            raise HTTPException(404, "Invitation not found")
        result = await accept(session, principal, row, request.app.state.clock())
    if result is ALREADY_MEMBER:
        raise HTTPException(409, "User is already a member")
    return result


@router.post("/invitations/{invitation_id}/decline", status_code=204)
async def decline_invitation(invitation_id: UUID, request: Request):
    async with request.app.state.db.write() as session:
        principal = await authenticate(session, request, "manage")
        user = await profile_user(session, personal(principal))
        row = await session.scalar(
            select(CompanyInvitation).where(
                CompanyInvitation.id == str(invitation_id), recipient_condition(user)
            )
        )
        if not row:
            raise HTTPException(404, "Invitation not found")
        pending(row, request.app.state.clock())
        row.status = "declined"


@router.post("/invitations/{invitation_id}/link", response_model=out.CreatedInvitation)
async def rotate_link(invitation_id: UUID, request: Request):
    async with request.app.state.db.write() as session:
        principal = await authenticate(session, request, "manage")
        now = request.app.state.clock()
        row, issuer = await invitation_for_manager(session, principal, invitation_id, now)
        check_grant(issuer, row.role, row.permissions)
        raw = secret("inv_")
        row.token_hash = digest(raw)
        row.created_by_user_id = personal(principal)
        return {**invitation_view(row, now, await current_revision(session)), "token": raw}


@router.delete("/invitations/{invitation_id}", status_code=204)
async def revoke_invitation(invitation_id: UUID, request: Request):
    async with request.app.state.db.write() as session:
        principal = await authenticate(session, request, "manage")
        row, _ = await invitation_for_manager(
            session, principal, invitation_id, request.app.state.clock()
        )
        row.status = "revoked"
