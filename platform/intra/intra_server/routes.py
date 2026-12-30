"""Authenticated API, mounted only by Intra."""

import logging
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Header, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import UUID4
from sqlalchemy import func, or_, select
from sqlalchemy.orm.attributes import flag_modified

from throng_api.execution import remember, replay
from throng_api.models import (
    AgentCredential,
    Computer,
    ComputerOwnership,
    TariffPlan,
    TariffPlanType,
    User,
    new_id,
    visible_uuid,
)

from .catalogue import (
    ACCOUNT_COUNT,
    PLANS,
    TYPES,
    catalogue,
    document_versions,
    plan_data,
    type_data,
    version,
)
from .inputs import PlanInput, TypeInput

router = APIRouter(prefix="/api")
logger = logging.getLogger("uvicorn.error")
USER_COUNT = select(func.count()).select_from(User)
USERS_PER_PAGE = 10


@router.get("/dashboard")
async def dashboard(request: Request):
    async with request.app.state.db.read(snapshot=True) as session:
        users = await session.scalar(USER_COUNT)
        # Token enrollments can have neither a pool nor connected_user_id.
        # As in the platform connection endpoint, a retained credential means
        # the installation is still bound, even while awaiting recovery.
        pool = select(ComputerOwnership.id).where(ComputerOwnership.computer_id == Computer.id)
        binding = select(AgentCredential.id).where(AgentCredential.computer_id == Computer.id)
        computers = await session.scalar(
            select(func.count())
            .select_from(Computer)
            .where(
                or_(Computer.connected_user_id.is_not(None), pool.exists(), binding.exists()),
                Computer.deleted_at.is_(None),
            )
        )
        return {"users": users, "computers": computers}


@router.get("/users")
async def users(request: Request, page: int = Query(1, ge=1)):
    async with request.app.state.db.read(snapshot=True) as session:
        total = await session.scalar(USER_COUNT)
        last_page = max(1, (total + USERS_PER_PAGE - 1) // USERS_PER_PAGE)
        page = min(page, last_page)
        rows = await session.execute(
            select(
                User.id, User.first_name, User.last_name, User.nickname, User.email, User.created_at
            )
            .order_by(User.created_at.desc(), User.id)
            .limit(USERS_PER_PAGE)
            .offset((page - 1) * USERS_PER_PAGE)
        )
        return {
            "page": page,
            "page_size": USERS_PER_PAGE,
            "total": total,
            "items": [{**user, "id": visible_uuid(user["id"])} for user in rows.mappings()],
        }


@router.get("/tariffs")
async def tariffs(request: Request):
    async with request.app.state.db.read(snapshot=True) as session:
        # The catalogue contains only wire values. FastAPI's default ORM
        # filtering would discard user-defined keys such as "_sample".
        return JSONResponse(await catalogue(session))


async def checked(request, session, query, serialize, *context):
    row = (await session.execute(query)).one_or_none()
    if not row:
        raise HTTPException(404, "Запись не найдена. Обновите страницу.")
    record = serialize(*row, *context)
    if request.headers.get("if-match") != '"' + record["version"] + '"':
        raise HTTPException(412, "Данные изменились. Обновите страницу и проверьте изменения.")
    return row


async def checked_type(request, session, key):
    versions = await document_versions(session, str(key))
    item, count = await checked(
        request, session, TYPES.where(TariffPlanType.id == str(key)), type_data, versions
    )
    return item, count, {name for name, _ in versions[item.id]}


async def checked_plan(request, session, key):
    item, group, users, accounts = await checked(
        request, session, PLANS.where(TariffPlan.id == str(key)), plan_data
    )
    return item, group, users + accounts


def logged(request, key):
    logger.info(
        "Intra %s %s %s %s", request.state.login, request.method, request.scope["route"].path, key
    )
    return {"id": key}


async def register_creation(request, session, idempotency_key, operation, payload, item):
    # Save the receipt in the same transaction as the new row. It must
    # outlive a deletion so that a late retry cannot recreate that row.
    if idempotency_key is None:
        return None
    key = version([request.state.login, str(idempotency_key)])
    args = ("intra", operation, key, payload)
    try:
        prior_id = await replay(session, *args)
    except HTTPException as error:
        raise HTTPException(412, "Уже сохранены другие данные. Обновите страницу.") from error
    if not prior_id:
        item.id = new_id()
        remember(session, *args, item.id)
    return prior_id


def type_payload(item):
    return item.name, list(item.field_types.items())


@router.post("/types", status_code=201)
async def create_type(
    request: Request, data: TypeInput, idempotency_key: Annotated[UUID4 | None, Header()] = None
):
    item = TariffPlanType(name=data.stored_name(), field_types=data.schema_fields())
    async with request.app.state.db.write() as session:
        prior_id = await register_creation(
            request, session, idempotency_key, "create_tariff_type", type_payload(item), item
        )
        if prior_id:
            prior = await session.get(TariffPlanType, prior_id)
            if not prior or type_payload(prior) != type_payload(item):
                raise HTTPException(412, "Тип изменён или удалён. Обновите страницу.")
            return {"id": prior_id}
        session.add(item)
    return logged(request, item.id)


@router.put("/types/{key}")
async def update_type(request: Request, key: UUID, data: TypeInput):
    async with request.app.state.db.write() as session:
        item, count, documented = await checked_type(request, session, key)
        item.name = data.stored_name(item.name)
        schema = data.schema_fields(item.field_types.keys() | documented)
        if list(item.field_types.items()) != list(schema.items()):
            if count:
                raise HTTPException(
                    409, "У типа уже есть тарифы. Для других полей создайте новый тип."
                )
            item.field_types = schema
            # SQLAlchemy compares dicts by equality, which ignores display order.
            flag_modified(item, "field_types")
    return logged(request, key)


@router.delete("/types/{key}")
async def delete_type(request: Request, key: UUID):
    async with request.app.state.db.write() as session:
        item, count, _ = await checked_type(request, session, key)
        if count:
            raise HTTPException(409, "Сначала удалите тарифы этого типа.")
        await session.delete(item)
    return logged(request, key)


@router.post("/types/{key}/plans", status_code=201)
async def create_plan(
    request: Request,
    key: UUID,
    data: PlanInput,
    idempotency_key: Annotated[UUID4 | None, Header()] = None,
):
    async with request.app.state.db.write() as session:
        group, count, _ = await checked_type(request, session, key)
        item = TariffPlan(
            name=data.stored_name(),
            tariff_plan_type_id=group.id,
            field_values=data.typed_values(group.field_types),
        )
        if data.published_at is not None:
            item.published_at = data.published_at
        if not count:
            accounts = await session.scalar(ACCOUNT_COUNT)
            if data.confirm_accounts != accounts and (
                accounts or data.confirm_accounts is not None
            ):
                if data.confirm_accounts is not None:
                    raise HTTPException(412, "Число счетов изменилось. Обновите страницу.")
                raise HTTPException(
                    409, "Проверьте число счетов и подтвердите назначение первого тарифа."
                )
        # A successful creation changes the type version. Even if another
        # deletion restored the count, the editor must reload the catalogue.
        if await register_creation(
            request,
            session,
            idempotency_key,
            "create_tariff_plan",
            [group.id, data.model_dump(mode="json")],
            item,
        ):
            raise HTTPException(412, "Запрос уже выполнен. Обновите страницу и проверьте тарифы.")
        session.add(item)
    return logged(request, item.id)


@router.put("/plans/{key}")
async def update_plan(request: Request, key: UUID, data: PlanInput):
    async with request.app.state.db.write() as session:
        item, group, assigned = await checked_plan(request, session, key)
        if assigned and not data.confirm_change:
            raise HTTPException(409, "Подтвердите изменение уже назначенного тарифа.")
        item.name = data.stored_name(item.name)
        item.field_values = data.typed_values(group.field_types)
        if data.published_at is not None:
            item.published_at = data.published_at
    return logged(request, key)


@router.delete("/plans/{key}")
async def delete_plan(request: Request, key: UUID):
    async with request.app.state.db.write() as session:
        item, _, assigned = await checked_plan(request, session, key)
        if assigned:
            raise HTTPException(
                409, "Тариф назначен пользователям или счетам. Удаление недоступно."
            )
        await session.delete(item)
    return logged(request, key)
