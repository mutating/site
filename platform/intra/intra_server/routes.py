"""Authenticated API, mounted only by Intra."""

import logging
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request
from sqlalchemy import func, or_, select

from throng_api.models import (
    Computer,
    ComputerOwnership,
    TariffPlan,
    TariffPlanType,
    User,
    visible_uuid,
)

from .catalogue import ACCOUNT_COUNT, PLANS, TYPES, catalogue, plan_data, type_data
from .inputs import PlanInput, TypeInput

router = APIRouter(prefix="/api")
logger = logging.getLogger("uvicorn.error")
USER_COUNT = select(func.count()).select_from(User)
USERS_PER_PAGE = 10


@router.get("/dashboard")
async def dashboard(request: Request):
    async with request.app.state.db.read(snapshot=True) as session:
        users = await session.scalar(USER_COUNT)
        # Token registrations can belong to a pool without connected_user_id.
        # Conversely, users may leave a computer connected after removing its pool.
        pool = select(ComputerOwnership.id).where(ComputerOwnership.computer_id == Computer.id)
        computers = await session.scalar(
            select(func.count())
            .select_from(Computer)
            .where(
                or_(Computer.connected_user_id.is_not(None), pool.exists()),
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
        return await catalogue(session)


async def checked(request, session, query, serialize):
    row = (await session.execute(query)).one_or_none()
    if not row:
        raise HTTPException(404, "Запись не найдена. Обновите страницу.")
    record = serialize(*row)
    if request.headers.get("if-match") != '"' + record["version"] + '"':
        raise HTTPException(412, "Данные изменились. Обновите страницу и проверьте изменения.")
    return row


async def checked_type(request, session, key):
    return await checked(request, session, TYPES.where(TariffPlanType.id == str(key)), type_data)


async def checked_plan(request, session, key):
    item, users, accounts = await checked(
        request, session, PLANS.where(TariffPlan.id == str(key)), plan_data
    )
    return item, users + accounts


def logged(request, key):
    logger.info(
        "Intra %s %s %s %s", request.state.login, request.method, request.scope["route"].path, key
    )
    return {"id": key}


@router.post("/types", status_code=201)
async def create_type(request: Request, data: TypeInput):
    item = TariffPlanType(name=data.name, field_types=data.schema_fields())
    async with request.app.state.db.write() as session:
        session.add(item)
    return logged(request, item.id)


@router.put("/types/{key}")
async def update_type(request: Request, key: UUID, data: TypeInput):
    async with request.app.state.db.write() as session:
        item, _, count = await checked_type(request, session, key)
        item.name = data.name
        if list(item.field_types.items()) != [(field.name, field.kind) for field in data.fields]:
            schema = data.schema_fields()
            if count and item.field_types != schema:
                raise HTTPException(
                    409, "У типа уже есть тарифы. Для других полей создайте новый тип."
                )
            item.field_types = schema
    return logged(request, key)


@router.delete("/types/{key}")
async def delete_type(request: Request, key: UUID):
    async with request.app.state.db.write() as session:
        item, _, count = await checked_type(request, session, key)
        if count:
            raise HTTPException(409, "Сначала удалите тарифы этого типа.")
        await session.delete(item)
    return logged(request, key)


@router.post("/types/{key}/plans", status_code=201)
async def create_plan(request: Request, key: UUID, data: PlanInput):
    async with request.app.state.db.write() as session:
        group, _, count = await checked_type(request, session, key)
        item = TariffPlan(
            name=data.name,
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
        session.add(item)
    return logged(request, item.id)


@router.put("/plans/{key}")
async def update_plan(request: Request, key: UUID, data: PlanInput):
    async with request.app.state.db.write() as session:
        item, assigned = await checked_plan(request, session, key)
        if assigned and not data.confirm_change:
            raise HTTPException(409, "Подтвердите изменение уже назначенного тарифа.")
        item.name = data.name
        item.field_values = data.typed_values(item.plan_type.field_types)
        if data.published_at is not None:
            item.published_at = data.published_at
    return logged(request, key)


@router.delete("/plans/{key}")
async def delete_plan(request: Request, key: UUID):
    async with request.app.state.db.write() as session:
        item, assigned = await checked_plan(request, session, key)
        if assigned:
            raise HTTPException(
                409, "Тариф назначен пользователям или счетам. Удаление недоступно."
            )
        await session.delete(item)
    return logged(request, key)
