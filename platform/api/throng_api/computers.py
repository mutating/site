from dataclasses import replace
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response
from fastapi.responses import RedirectResponse
from sqlalchemy import and_, case, delete, func, literal, or_, select, update
from sqlalchemy.orm import joinedload, raiseload

from throng_api import outputs as out
from throng_api.accounts import saved, validate_owner
from throng_api.availability import (
    active_computer_session,
    active_computer_session_filter,
    available_computer_filter,
    sync_capacity,
)
from throng_api.database import (
    COMPUTER_POOL_CHECK_REVISION_HEADER,
    current_revision,
)
from throng_api.execution import invalidate_computer, remember, replay
from throng_api.models import (
    CPU_RESOURCE_ID,
    MEMORY_RESOURCE_ID,
    AgentCredential,
    BenchmarkResult,
    Company,
    Computer,
    ComputerOwnership,
    ConnectionState,
    Membership,
    visible_uuid,
)
from throng_api.permissions import effective_permissions
from throng_api.resource_history import report_owner
from throng_api.resource_ledger import (
    add_resource,
    change_resource,
    transfer_resources,
)
from throng_api.schemas import (
    ComputerCreate,
    ComputerOwnerCreate,
    ComputerPoolUpdate,
    ComputerSort,
    ComputerUpdate,
    OwnerInput,
    PaginationOffset,
)
from throng_api.security import (
    ORGANIZATION_MEMBERSHIP_HEADER,
    access_token_scheme,
    authenticate,
    authenticated_snapshot,
    company_access,
    digest,
    organization_membership_headers,
    owned,
    owned_filter,
    owner_access,
    owner_values,
    personal,
    secret,
    uuid_key_sql,
)
from throng_api.serialization import public
from throng_api.transport import ProtocolError, platform_redirect
from throng_api.workload_images import POWERCELL_GUESTS

router = APIRouter(prefix="/v1", tags=["computers"], dependencies=[Depends(access_token_scheme)])
public_router = APIRouter(prefix="/v1", tags=["computers"])
COMPUTER_READ_ALLOWED_HEADER = "X-Computer-Read-Allowed"
COMPUTER_POOL_ASSIGNED_HEADER = "X-Computer-Pool-Assigned"


@public_router.get("/connected-computers/browser", response_class=RedirectResponse, status_code=303)
async def connected_computers_browser(request: Request):
    return platform_redirect(request, "/compute/computers")


def computer_host(computer):
    return {"host_os": computer.host_os, "host_architecture": computer.host_architecture}


def computer_view(computer, now):
    return {
        **public(computer),
        **computer_host(computer),
        "session_active": active_computer_session(computer, now),
    }


async def add_pi_equivalents(session, rows, readable_ids):
    """Load the latest saved suite score for each readable computer on the page."""
    if not readable_ids:
        return
    score = BenchmarkResult.aggregated_scores["pi_equivalent"].as_float()
    ranked = (
        select(
            BenchmarkResult.computer_id,
            score.label("score"),
            func.row_number()
            .over(
                partition_by=BenchmarkResult.computer_id,
                order_by=(BenchmarkResult.created_at.desc(), BenchmarkResult.run_id.desc()),
            )
            .label("position"),
        )
        .where(
            BenchmarkResult.computer_id.in_(readable_ids),
            BenchmarkResult.archived_revision == 0,
            score.is_not(None),
        )
        .subquery()
    )
    scores = dict(
        (
            await session.execute(
                select(ranked.c.computer_id, ranked.c.score).where(ranked.c.position == 1)
            )
        ).all()
    )
    for row in rows:
        if row["id"] in scores:
            row["pi_equivalent"] = scores[row["id"]]


def connected_to_account(user_id):
    """Computers connected to an account, including installations not yet pooled."""
    user_key = visible_uuid(user_id).replace("-", "").replace("{", "").replace("}", "").lower()
    return (
        select(Computer, ComputerOwnership)
        .outerjoin(ComputerOwnership, ComputerOwnership.computer_id == Computer.id)
        .where(
            uuid_key_sql(Computer.connected_user_id) == user_key,
            or_(
                ComputerOwnership.id.is_(None),
                ComputerOwnership.user_id.is_(None),
                uuid_key_sql(ComputerOwnership.user_id) == user_key,
            ),
        )
    )


@router.get(
    "/connected-computers", response_model=out.ConnectedComputers, response_model_exclude_unset=True
)
async def list_connected_computers(
    request: Request,
    response: Response,
    limit: int = Query(100, ge=1, le=200),
    offset: PaginationOffset = 0,
    computer_id: UUID | None = None,
):
    async with authenticated_snapshot(request) as (session, principal):
        user_id = personal(principal)
        now = request.app.state.clock()
        inventory = connected_to_account(user_id)
        if computer_id is not None:
            inventory = inventory.where(Computer.id == str(computer_id))
        total, online = (
            await session.execute(
                inventory.with_only_columns(
                    func.count(),
                    func.count().filter(active_computer_session_filter(now)),
                    maintain_column_froms=True,
                )
            )
        ).one()
        rows = await session.execute(
            inventory.add_columns(
                Company.name,
                Membership.id,
                Membership.role,
                Membership.permissions,
                ConnectionState.revision,
            )
            .outerjoin(
                Membership,
                and_(
                    Membership.company_id == ComputerOwnership.company_id,
                    Membership.user_id == user_id,
                ),
            )
            .outerjoin(Company, Company.id == Membership.company_id)
            .outerjoin(ConnectionState, ConnectionState.computer_id == Computer.id)
            .options(raiseload(Computer.resources))
            .order_by(Computer.created_at, Computer.id)
            .limit(limit)
            .offset(offset)
        )
        items = []
        readable_ids = []
        for (
            computer,
            owner,
            company_name,
            membership_id,
            role,
            permissions,
            connection_revision,
        ) in rows:
            pool = None
            can_move = False
            can_read = False
            revision = 0
            if owner is None:
                can_read = can_move = computer.registered_by_user_id == user_id
                revision = computer.unassigned_pool_revision
            elif owner.user_id == user_id:
                pool = {"company_id": None, "name": None}
                can_read = can_move = True
                revision = owner.revision
            elif company_name is not None:
                pool = {"company_id": owner.company_id, "name": company_name}
                granted = effective_permissions(role, permissions)
                can_move = "resources.manage" in granted
                can_read = "resources.read" in granted
                revision = owner.revision
            if can_read:
                readable_ids.append(computer.id)
            items.append(
                {
                    "id": computer.id,
                    "name": computer.name,
                    "os": computer.os,
                    "architecture": computer.architecture,
                    "runtime": computer.runtime,
                    **(computer_host(computer) if can_read else {}),
                    "online": active_computer_session(computer, now),
                    "pool": pool,
                    "pool_membership_id": membership_id,
                    "pool_revision": revision,
                    "connection_revision": connection_revision or 0,
                    "can_move": can_move and "manage" in principal.scopes,
                }
            )
        await add_pi_equivalents(session, items, readable_ids)
        response.headers[COMPUTER_POOL_CHECK_REVISION_HEADER] = str(await current_revision(session))
        return {"items": items, "total": total, "online": online}


@router.get("/connected-computers/{computer_id}/position", response_model=int | None)
async def connected_computer_position(computer_id: UUID, request: Request):
    """Return the zero-based list position of the account's computer, or null if absent."""
    async with authenticated_snapshot(request) as (session, principal):
        inventory = connected_to_account(personal(principal))
        identity = str(computer_id)
        created_at = await session.scalar(
            inventory.with_only_columns(Computer.created_at).where(Computer.id == identity)
        )
        if created_at is None:
            return None
        return await session.scalar(
            inventory.with_only_columns(func.count(), maintain_column_froms=True).where(
                or_(
                    Computer.created_at < created_at,
                    and_(Computer.created_at == created_at, Computer.id < identity),
                )
            )
        )


POOL_CHANGE = "move_connected_computer"
CANCELLED_POOL_CHANGE = str(UUID(int=0))


async def computer_read_headers(session, *, allowed):
    return {
        # A permission or membership change has its own write revision even
        # when the computer's ownership has stayed in the same pool.
        COMPUTER_POOL_CHECK_REVISION_HEADER: str(await current_revision(session)),
        COMPUTER_READ_ALLOWED_HEADER: "true" if allowed else "false",
    }


def pool_change_payload(computer_id, data):
    payload = data.model_dump(mode="json")
    if data.expected_revision is None:
        payload.pop("expected_revision")
    if data.assign_pool:
        # Preserve idempotency for requests saved before unassignment was supported.
        payload.pop("assign_pool")
    return {"computer_id": str(computer_id), **payload}


def check_expected_account(principal, expected_user_id):
    user_id = personal(principal)
    if expected_user_id is not None and visible_uuid(expected_user_id) != visible_uuid(user_id):
        raise HTTPException(403, "The operation belongs to another account")
    return user_id


@router.post("/connected-computers/{computer_id}/pool/reconcile", response_model=bool)
async def reconcile_pool_change(
    computer_id: UUID,
    data: ComputerPoolUpdate,
    request: Request,
    response: Response,
    idempotency_key: str = Header(),
):
    async with request.app.state.db.write() as session:
        principal = await authenticate(session, request, "manage")
        check_expected_account(principal, data.expected_user_id)
        payload = pool_change_payload(computer_id, data)
        previous = await replay(session, principal.key, POOL_CHANGE, idempotency_key, payload)
        if previous is None:
            # Serialize with the original PATCH. If it has yet to arrive, it
            # must no longer apply after the browser confirms the old pool.
            remember(
                session, principal.key, POOL_CHANGE, idempotency_key, payload, CANCELLED_POOL_CHANGE
            )
        if previous is None or previous == CANCELLED_POOL_CHANGE:
            response.headers[COMPUTER_POOL_CHECK_REVISION_HEADER] = str(
                await current_revision(session)
            )
            return False
        # Resolve access against the same rules as the computer detail view.
        # An account can still read a computer after it leaves its connected list.
        if "read" in principal.scopes:
            try:
                await computer_for_user(
                    session,
                    replace(principal, permission="resources.read"),
                    computer_id,
                    response=response,
                )
                return True
            except HTTPException as error:
                if error.headers:
                    response.headers.update(error.headers)
                    return True
        response.headers.update(await computer_read_headers(session, allowed=False))
        return True


@router.patch("/connected-computers/{computer_id}/pool", response_model=out.ConnectedPool)
async def move_connected_computer(
    computer_id: UUID,
    data: ComputerPoolUpdate,
    request: Request,
    response: Response,
    idempotency_key: str | None = Header(None),
):
    async with request.app.state.db.write() as session:
        principal = await authenticate(session, request, "manage")
        try:
            return await apply_connected_pool_move(
                session, principal, computer_id, data, request, response, idempotency_key
            )
        except HTTPException as error:
            # The write lock reserves the next revision. A rejected transfer
            # rolls it back, so the check observed the preceding revision.
            revision = await current_revision(session) - 1
            error.headers = {
                **(error.headers or {}),
                COMPUTER_POOL_CHECK_REVISION_HEADER: str(revision),
            }
            raise


async def apply_connected_pool_move(
    session, principal, computer_id, data, request, response, idempotency_key
):
    user_id = check_expected_account(principal, data.expected_user_id)
    payload = pool_change_payload(computer_id, data)
    previous = None
    if idempotency_key is not None:
        previous = await replay(session, principal.key, POOL_CHANGE, idempotency_key, payload)
        if previous == CANCELLED_POOL_CHANGE:
            raise HTTPException(409, "Computer pool change was cancelled")
    row = (
        await session.execute(connected_to_account(user_id).where(Computer.id == str(computer_id)))
    ).one_or_none()
    if row is None:
        raise HTTPException(404, "Connected computer not found")
    computer, owner = row
    member = await owner_access(session, principal, owner, admin=True) if owner else None
    before = (owner.user_id, owner.company_id) if owner else (None, None)
    after = before
    if previous is None:
        revision = owner.revision if owner is not None else computer.unassigned_pool_revision
        if data.expected_revision is not None and data.expected_revision != revision:
            raise ProtocolError("computer_pool_changed", "Computer pool changed")
        if not data.assign_pool or data.company_id is None:
            member = None
            after = (user_id if data.assign_pool else None, None)
        else:
            member = await company_access(session, principal, data.company_id, admin=True)
            after = (None, member.company_id)
    if before != after:
        current = UUID(owner.company_id) if owner and owner.company_id is not None else None
        if current != data.expected_company_id:
            raise HTTPException(409, "Computer pool changed")
        if computer.reserved_disk or any(resource.occupied for resource in computer.resources):
            raise HTTPException(409, "Computer has reserved resources")
        revision = await current_revision(session)
        if after == (None, None):
            await session.delete(owner)
            owner = None
            computer.unassigned_pool_revision = revision
        elif owner is None:
            owner = ComputerOwnership(
                computer_id=computer.id,
                user_id=after[0],
                company_id=after[1],
                revision=revision,
            )
            session.add(owner)
        else:
            owner.user_id, owner.company_id = after
            owner.revision = revision
        await session.flush()
        now = request.app.state.clock()
        # Preserve the key and refuse a restart prepared for the previous pool.
        await advance_connection(session, computer.id, if_unbound=True)
        await transfer_resources(session, computer, before, after, now, principal.actor_id)
        await sync_capacity(session, computer, now)
    if idempotency_key is not None and previous is None:
        remember(session, principal.key, POOL_CHANGE, idempotency_key, payload, computer.id)
    company_id = owner.company_id if owner else None
    company = await session.get(Company, company_id) if company_id else None
    response.headers.update(organization_membership_headers(principal, member))
    response.headers[COMPUTER_POOL_ASSIGNED_HEADER] = "true" if owner else "false"
    readable = "read" in principal.scopes and (
        member is None or "resources.read" in effective_permissions(member.role, member.permissions)
    )
    response.headers.update(await computer_read_headers(session, allowed=readable))
    return {"company_id": company_id, "name": company.name if company else None}


async def computer_for_user(session, principal, computer_id, admin=False, *, response=None):
    computer = await session.get(Computer, str(computer_id))
    if not computer or computer.deleted_at is not None:
        raise HTTPException(404, "Computer not found")
    owner = await session.scalar(
        select(ComputerOwnership).where(ComputerOwnership.computer_id == computer.id)
    )
    member = None
    if owner:
        try:
            member = await owner_access(
                session, principal, owner, admin=admin, include_membership_id=response is not None
            )
        except HTTPException as error:
            if error.headers and ORGANIZATION_MEMBERSHIP_HEADER in error.headers:
                error.headers.update(await computer_read_headers(session, allowed=False))
            raise
    elif principal.user_id != computer.registered_by_user_id:
        raise HTTPException(404, "Computer not found")
    if response is not None:
        response.headers.update(organization_membership_headers(principal, member))
        response.headers.update(await computer_read_headers(session, allowed=True))
        response.headers[COMPUTER_POOL_ASSIGNED_HEADER] = "true" if owner else "false"
    return computer


async def disconnect_idle(session, computer, now):
    if any(row.occupied for row in computer.resources) or computer.reserved_disk:
        raise HTTPException(
            409, "Destroy assigned isolates before changing computer ownership or credentials"
        )
    computer.online = False
    await sync_capacity(session, computer, now)
    computer.session_id = None
    computer.lease_expires_at = None
    await session.execute(delete(AgentCredential).where(AgentCredential.computer_id == computer.id))


async def retire_idle_computer(session, computer, now, actor_id):
    """Retire the registration and live inventory while keeping its history."""
    await disconnect_idle(session, computer, now)
    for row in computer.resources:
        if row.deleted_at is None:
            await change_resource(
                session, row, now, "computer_deleted", deleted=True, actor_id=actor_id
            )
    computer.resources.clear()
    await session.execute(
        delete(ComputerOwnership).where(ComputerOwnership.computer_id == computer.id)
    )
    computer.connected_user_id = None
    computer.registered_by_user_id = None
    computer.enabled = False
    computer.deleted_at = now


async def has_unpooled_account_binding(session, computer_id):
    """A password registration remains attached to its account after pool removal."""
    return (
        await session.scalar(
            select(Computer.id).where(
                Computer.id == computer_id,
                Computer.connected_user_id.is_not(None),
                ~select(ComputerOwnership.id)
                .where(ComputerOwnership.computer_id == computer_id)
                .exists(),
            )
        )
        is not None
    )


async def advance_connection(session, computer_id, *, if_unbound=False):
    """Fence earlier attempts. Ordinary edits to an attached computer keep its revision."""
    state = await session.get(ConnectionState, computer_id)
    if state is None:
        return
    if if_unbound and (
        await session.scalar(
            select(AgentCredential.id).where(AgentCredential.computer_id == computer_id)
        )
        or await has_unpooled_account_binding(session, computer_id)
    ):
        state.cancellable = False
    else:
        state.advance()


async def mark_connection_used(session, computer_id):
    """Fence draft cancellation once the server accepts data for the connection."""
    await session.execute(
        update(ConnectionState)
        .where(ConnectionState.computer_id == computer_id, ConnectionState.cancellable.is_(True))
        .values(cancellable=False)
    )


@router.post("/computers", status_code=201, response_model=out.RegisteredComputer)
async def create_computer(data: ComputerCreate, request: Request):
    async with request.app.state.db.write() as session:
        principal = await authenticate(session, request, "manage")
        if data.runtime in POWERCELL_GUESTS:
            raise HTTPException(422, "Use the connection endpoint for Power Cell computers")
        owner = await owner_values(session, principal, data.company_id, admin=True)
        computer = Computer(
            **data.model_dump(exclude={"company_id", "cpu_millis", "memory_bytes"}),
            registered_by_user_id=principal.actor_id,
            resources=[],
        )
        session.add(computer)
        await session.flush()
        ownership = ComputerOwnership(computer_id=computer.id, **owner)
        session.add(ownership)
        await session.flush()
        now = request.app.state.clock()
        for type_id, total in (
            (CPU_RESOURCE_ID, data.cpu_millis),
            (MEMORY_RESOURCE_ID, data.memory_bytes),
        ):
            await add_resource(session, computer, type_id, total, now, principal.actor_id)
        return {**computer_view(computer, now), "ownership": public(ownership)}


def online_rank(now):
    """Rank the status the dashboard shows as online above every other status."""
    return case(
        (and_(Computer.enabled.is_(True), active_computer_session_filter(now)), 0),
        else_=1,
    )


async def computer_page(
    session,
    eligible,
    now,
    *,
    limit,
    offset=0,
    sort: ComputerSort = "id",
    only_available=False,
):
    if only_available or sort == "online":
        eligible = eligible.join(Computer, Computer.id == ComputerOwnership.computer_id)
    if only_available:
        eligible = eligible.where(available_computer_filter(now))
    rank = online_rank(now).label("online_rank") if sort == "online" else None
    if rank is not None:
        eligible = eligible.add_columns(rank)
    page = (
        eligible.order_by(
            *([rank] if rank is not None else []),
            ComputerOwnership.computer_id,
        )
        .limit(literal(limit, literal_execute=True))
        .offset(offset)
        .subquery()
    )
    statement = (
        select(Computer)
        .join(page, page.c.computer_id == Computer.id)
        .options(joinedload(Computer.resources))
        .order_by(
            *([page.c.online_rank] if rank is not None else []),
            page.c.computer_id,
        )
    )
    rows = await session.scalars(statement)
    return [computer_view(row, now) for row in rows.unique()]


@router.get(
    "/computers", response_model=list[out.ComputerListItem], response_model_exclude_unset=True
)
async def list_computers(
    request: Request,
    response: Response,
    limit: int = Query(100, ge=1, le=200),
    offset: PaginationOffset = 0,
    user_id: UUID | None = None,
    company_id: UUID | None = None,
    only_available: bool = False,
    sort: ComputerSort = "id",
    computer_id: UUID | None = None,
):
    async with authenticated_snapshot(request) as (session, principal):
        if user_id is not None and company_id is not None:
            raise HTTPException(422, "Choose one owner")
        if company_id is not None:
            membership = await company_access(
                session, principal, company_id, include_membership_id=True
            )
            response.headers.update(organization_membership_headers(principal, membership))
            ownership = owned_filter(ComputerOwnership, principal, company_id=membership.company_id)
        elif user_id is not None:
            owner_user, _ = await report_owner(session, principal, user_id=user_id)
            ownership = ComputerOwnership.user_id == owner_user
        else:
            ownership = owned_filter(ComputerOwnership, principal)
        now = request.app.state.clock()
        eligible = select(ComputerOwnership.computer_id).where(ownership)
        if computer_id is not None:
            eligible = eligible.where(ComputerOwnership.computer_id == str(computer_id))

        rows = await computer_page(
            session,
            eligible,
            now,
            limit=limit,
            offset=offset,
            sort=sort,
            only_available=only_available,
        )
        await add_pi_equivalents(session, rows, [row["id"] for row in rows])
        # A foreign key and a unique computer_id make ownership rows sufficient
        # for exact counts unless availability has to inspect the computer.
        count = eligible
        if only_available:
            count = count.join(Computer, Computer.id == ComputerOwnership.computer_id).where(
                available_computer_filter(now)
            )
        count = select(func.count()).select_from(count.subquery())
        response.headers["X-Total-Count"] = str(await session.scalar(count))
        response.headers.update(await computer_read_headers(session, allowed=True))
        return rows


@router.get(
    "/computers/{computer_id}",
    response_model=out.ComputerSnapshot,
    response_model_exclude_unset=True,
)
async def get_computer(computer_id: UUID, request: Request, response: Response):
    async with authenticated_snapshot(request) as (session, principal):
        computer = await computer_for_user(session, principal, computer_id, response=response)
        details = computer_view(computer, request.app.state.clock())
        if computer.connected_user_id and visible_uuid(computer.connected_user_id) == visible_uuid(
            principal.user_id
        ):
            state = await session.get(ConnectionState, computer.id)
            details["connection_revision"] = state.revision if state else 0
        return details


@router.patch("/computers/{computer_id}", response_model=out.Computer)
async def update_computer(computer_id: UUID, data: ComputerUpdate, request: Request):
    async with request.app.state.db.write() as session:
        principal = await authenticate(session, request, "manage")
        computer = await computer_for_user(session, principal, computer_id, admin=True)
        now = request.app.state.clock()
        if data.model_fields_set:
            await advance_connection(session, computer.id, if_unbound=True)
        for key, value in data.model_dump(exclude_unset=True).items():
            if value is None and key != "name":
                raise HTTPException(422, f"{key} cannot be null")
            if key in {"cpu_millis", "memory_bytes"}:
                type_id = CPU_RESOURCE_ID if key == "cpu_millis" else MEMORY_RESOURCE_ID
                row = computer.resource(type_id)
                if row:
                    await change_resource(
                        session,
                        row,
                        now,
                        "capacity_changed",
                        total=value,
                        actor_id=principal.actor_id,
                    )
                else:
                    await add_resource(
                        session,
                        computer,
                        type_id,
                        value,
                        now,
                        principal.actor_id,
                    )
            else:
                setattr(computer, key, value)
        # The database also enforces that capacity cannot fall below reservations.
        await session.flush()
        await sync_capacity(session, computer, now)
        return computer_view(computer, now)


@router.delete("/computers/{computer_id}", status_code=204)
async def delete_computer(computer_id: UUID, request: Request):
    async with request.app.state.db.write() as session:
        principal = await authenticate(session, request, "manage")
        computer = await computer_for_user(session, principal, computer_id, admin=True)
        await advance_connection(session, computer.id)
        await retire_idle_computer(session, computer, request.app.state.clock(), principal.actor_id)


@router.post(
    "/computers/{computer_id}/credentials", status_code=201, response_model=out.AgentCredential
)
async def rotate_credential(
    computer_id: UUID,
    request: Request,
    expected_company_id: UUID | None = None,
    expected_user_id: UUID | None = None,
    expected_revision: int | None = Query(default=None, ge=0),
):
    async with request.app.state.db.write() as session:
        principal = await authenticate(session, request, "manage")
        computer = await computer_for_user(session, principal, computer_id, admin=True)
        owner = await session.scalar(
            select(ComputerOwnership).where(ComputerOwnership.computer_id == computer.id)
        )
        if owner is None:
            raise HTTPException(409, "Computer needs an owner")
        check_expected_owner(owner, expected_company_id, expected_user_id, expected_revision)
        if computer.runtime in POWERCELL_GUESTS:
            raise HTTPException(422, "Use the connection endpoint for Power Cell computers")
        await invalidate_computer(
            session, computer, request.app.state.clock(), "credential_rotated"
        )
        await advance_connection(session, computer.id)
        computer.session_id = None
        computer.lease_expires_at = None
        await session.execute(
            delete(AgentCredential).where(AgentCredential.computer_id == computer.id)
        )
        raw = secret("agt_")
        session.add(
            AgentCredential(
                computer_id=computer.id,
                token_hash=digest(raw),
                created_by_user_id=principal.actor_id,
            )
        )
        return {"computer_id": computer.id, "token": raw}


@router.post("/computer-ownerships", status_code=201, response_model=out.ComputerOwnership)
async def create_owner(data: ComputerOwnerCreate, request: Request):
    async with request.app.state.db.write() as session:
        principal = await authenticate(session, request, "manage")
        computer = await computer_for_user(session, principal, data.computer_id, admin=True)
        if await session.scalar(
            select(ComputerOwnership.id).where(ComputerOwnership.computer_id == computer.id)
        ):
            raise HTTPException(409, "Computer already has an owner; update the ownership")
        ownership = await saved(
            session,
            ComputerOwnership(
                computer_id=computer.id,
                revision=await current_revision(session),
                **await validate_owner(session, principal, data),
            ),
        )
        await advance_connection(session, computer.id, if_unbound=True)
        await transfer_resources(
            session,
            computer,
            (None, None),
            (ownership["user_id"], ownership["company_id"]),
            request.app.state.clock(),
            principal.actor_id,
        )
        return ownership


@router.get("/computer-ownerships", response_model=list[out.ComputerOwnership])
async def list_owners(
    request: Request, limit: int = Query(100, ge=1, le=200), offset: PaginationOffset = 0
):
    async with request.app.state.db.read() as session:
        principal = await authenticate(session, request)
        rows = await session.scalars(
            select(ComputerOwnership)
            .where(owned_filter(ComputerOwnership, principal))
            .order_by(ComputerOwnership.id)
            .limit(limit)
            .offset(offset)
        )
        return [public(row) for row in rows]


@router.get("/computer-ownerships/{ownership_id}", response_model=out.ComputerOwnership)
async def get_owner(ownership_id: UUID, request: Request):
    async with request.app.state.db.read() as session:
        return public(
            await owned(
                session, ComputerOwnership, ownership_id, await authenticate(session, request)
            )
        )


@router.patch("/computer-ownerships/{ownership_id}", response_model=out.ComputerOwnership)
async def update_owner(
    ownership_id: UUID,
    data: OwnerInput,
    request: Request,
    expected_company_id: UUID | None = None,
    expected_user_id: UUID | None = None,
    expected_revision: int | None = Query(default=None, ge=0),
):
    async with request.app.state.db.write() as session:
        principal = await authenticate(session, request, "manage")
        row = await owned(session, ComputerOwnership, ownership_id, principal, admin=True)
        check_expected_owner(row, expected_company_id, expected_user_id, expected_revision)
        values = await validate_owner(session, principal, data)
        computer = await session.get(Computer, row.computer_id)
        now = request.app.state.clock()
        before = (row.user_id, row.company_id)
        after = (values["user_id"], values["company_id"])
        changed = before != after
        if changed:
            await disconnect_idle(session, computer, now)
            await advance_connection(session, computer.id)
        for key, value in values.items():
            setattr(row, key, value)
        row.revision = await current_revision(session)
        await session.flush()
        if changed:
            await transfer_resources(
                session,
                computer,
                before,
                after,
                now,
                principal.actor_id,
            )
        return public(row)


def check_expected_owner(owner, company_id, user_id, revision):
    if company_id is not None and user_id is not None:
        raise HTTPException(422, "Specify a single expected computer owner")
    if (
        (company_id is not None and visible_uuid(owner.company_id) != visible_uuid(company_id))
        or (user_id is not None and visible_uuid(owner.user_id) != visible_uuid(user_id))
        or (revision is not None and owner.revision != revision)
    ):
        raise ProtocolError("computer_pool_changed", "Computer pool changed")


@router.delete("/computer-ownerships/{ownership_id}", status_code=204)
async def delete_owner(ownership_id: UUID, request: Request):
    async with request.app.state.db.write() as session:
        principal = await authenticate(session, request, "manage")
        row = await owned(session, ComputerOwnership, ownership_id, principal, admin=True)
        computer = await session.get(Computer, row.computer_id)
        now = request.app.state.clock()
        await disconnect_idle(session, computer, now)
        if computer.connected_user_id is None:
            await advance_connection(session, computer.id)
        else:
            computer.unassigned_pool_revision = await current_revision(session)
        await transfer_resources(
            session,
            computer,
            (row.user_id, row.company_id),
            (None, None),
            now,
            principal.actor_id,
        )
        await session.delete(row)
