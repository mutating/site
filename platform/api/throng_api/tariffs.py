"""Read assigned plans and change a single choice in the caller's own assignment."""

from collections import defaultdict
from datetime import datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import literal, or_, select
from sqlalchemy.orm import raiseload

from throng_api.models import (
    Membership,
    PaymentAccount,
    PaymentAccountTariffPlan,
    PaymentAccountTariffSelection,
    TariffPlan,
    TariffPlanType,
    User,
    UserTariffPlan,
    UserTariffSelection,
)
from throng_api.security import access_token_scheme, authenticate, membership_permission, personal
from throng_api.tariff_variations import (
    CatalogueName,
    OptionIdentity,
    OptionKey,
    OptionList,
    ScalarField,
    StrictRecord,
    VariationSchema,
    map_values,
    wire_fields,
    wire_value,
)

router = APIRouter(prefix="/v1", tags=["tariffs"], dependencies=[Depends(access_token_scheme)])


async def assign_registration_tariffs(session, user):
    """Take the latest already published plan per type in the registration transaction."""
    latest = (
        select(TariffPlan.id)
        .where(
            TariffPlan.tariff_plan_type_id == TariffPlanType.id,
            TariffPlan.published_at <= user.created_at,
        )
        .order_by(TariffPlan.published_at.desc())
        .limit(1)
        .correlate(TariffPlanType)
        .scalar_subquery()
    )
    # Track the assignments in the unit of work so rolling back a savepoint
    # also discards any trigger-generated choices loaded in the meantime.
    plans = await session.execute(select(TariffPlanType.id, latest))
    session.add_all(
        UserTariffPlan(user_id=user.id, tariff_plan_type_id=type_id, tariff_plan_id=plan_id)
        for type_id, plan_id in plans
        if plan_id is not None
    )
    await session.flush()


class AccountOut(BaseModel):
    id: str
    company_id: str | None


# Validate visibility when writing. A reader can have an older Unicode database
# than the administrator who published the option or field name.
class FixedFieldOut(VariationSchema, OptionList[OptionIdentity]):
    name: CatalogueName
    mode: Literal["fixed"]


class FreeFieldOut(VariationSchema):
    name: CatalogueName
    mode: Literal["free"]


class OptionOut(OptionIdentity):
    values: dict[str, str | bool]


class VariationOut(BaseModel):
    options: list[OptionOut]
    default: OptionKey


class AssignedTariff(BaseModel):
    id: str
    name: str
    published_at: datetime
    type_id: str
    type_name: str
    fields: list[ScalarField | FixedFieldOut | FreeFieldOut]
    values: dict[str, str | bool | VariationOut]
    selections: dict[str, OptionKey]


class Choice(StrictRecord):
    variation: CatalogueName
    option_key: OptionKey


async def caller(session, request, scope):
    principal = await authenticate(session, request, scope)
    if not principal.password_login:
        raise HTTPException(403, "Sign in to manage tariffs")
    # Bind the exact stored owner spelling, including legacy SQLite user IDs.
    return literal(personal(principal), type_=User.id.type)


def accessible_accounts(user_id):
    companies = select(Membership.company_id).where(
        Membership.user_id == user_id, membership_permission("company.manage")
    )
    return select(PaymentAccount.id, PaymentAccount.company_id).where(
        or_(PaymentAccount.user_id == user_id, PaymentAccount.company_id.in_(companies))
    )


@router.get("/payment-accounts")
async def payment_accounts(request: Request) -> list[AccountOut]:
    """List personal accounts and accounts of organizations the caller manages."""
    async with request.app.state.db.read(snapshot=True) as session:
        user_id = await caller(session, request, "read")
        return (
            await session.execute(accessible_accounts(user_id).order_by(PaymentAccount.id))
        ).all()


async def assignment_scope(session, request, permission, account_id):
    user_id = await caller(session, request, permission)
    if account_id is None:
        return (
            UserTariffPlan,
            UserTariffSelection,
            UserTariffPlan.user_id == user_id,
            UserTariffSelection.user_id == user_id,
        )
    key = str(account_id)
    if not await session.scalar(accessible_accounts(user_id).where(PaymentAccount.id == key)):
        raise HTTPException(404, "Payment account not found")
    return (
        PaymentAccountTariffPlan,
        PaymentAccountTariffSelection,
        PaymentAccountTariffPlan.payment_account_id == key,
        PaymentAccountTariffSelection.payment_account_id == key,
    )


@router.get("/tariffs")
async def assigned_tariffs(
    request: Request, payment_account_id: UUID | None = None
) -> list[AssignedTariff]:
    """Read personal assignments or give a payment_account_id for that account's assignments."""
    async with request.app.state.db.read(snapshot=True) as session:
        link, choice, owned, selected = await assignment_scope(
            session, request, "read", payment_account_id
        )
        selections = defaultdict(dict)
        for row in await session.scalars(select(choice).where(selected)):
            selections[row.tariff_plan_type_id][row.variation] = row.option_key
        plans = await session.execute(
            select(TariffPlan, TariffPlanType)
            .select_from(link)
            .join(link.tariff_plan)
            .join(TariffPlan.plan_type)
            .where(owned)
            .order_by(TariffPlanType.id)
            .options(raiseload("*"))
        )
        return [
            AssignedTariff(
                id=plan.id,
                name=plan.name,
                published_at=plan.published_at,
                type_id=group.id,
                type_name=group.name,
                fields=wire_fields(group.field_types),
                values=map_values(plan.field_values, wire_value),
                selections=selections[group.id],
            )
            for plan, group in plans
        ]


@router.put("/tariffs/{plan_id}/selection")
async def choose_option(
    request: Request, plan_id: UUID, data: Choice, payment_account_id: UUID | None = None
) -> Choice:
    """Set one option without changing the tariff or any other variation."""
    async with request.app.state.db.write() as session:
        link, choice, owned, selected = await assignment_scope(
            session, request, "manage", payment_account_id
        )
        plan = await session.scalar(
            select(TariffPlan)
            .select_from(link)
            .join(link.tariff_plan)
            .where(owned, TariffPlan.id == str(plan_id))
            .options(raiseload("*"))
        )
        if plan is None:
            raise HTTPException(404, "Assigned tariff not found")
        value = plan.field_values.get(data.variation)
        if not isinstance(value, dict) or not any(
            option["key"] == data.option_key for option in value["options"]
        ):
            raise HTTPException(422, "Unknown variation or option")
        row = (
            await session.scalars(
                select(choice).where(
                    selected,
                    choice.tariff_plan_type_id == plan.tariff_plan_type_id,
                    choice.variation == data.variation,
                )
            )
        ).one()
        row.option_key = data.option_key
    return data
