"""Read and edit the platform's tariff catalogue through its normal unit of work."""

import hashlib
import json
from collections import defaultdict
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import raiseload

from throng_api.models import (
    PaymentAccount,
    PaymentAccountTariffPlan,
    TariffFieldDocumentation,
    TariffPlan,
    TariffPlanType,
    UserTariffPlan,
)


def version(record):
    encoded = json.dumps(record, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(encoded).hexdigest()


def wire_value(value):
    if isinstance(value, bool):
        return value
    # Keep prices in fixed-point notation, without expanding extreme exponents.
    if isinstance(value, Decimal) and -100 <= value.as_tuple().exponent <= 0:
        return format(value, "f")
    return str(value)


def related_count(column, key):
    return select(func.count()).where(column == key).scalar_subquery()


# The same projections serve list reads and single-record version checks. During
# writes the platform coordinator is locked, so only read the affected record.
TYPES = select(
    TariffPlanType,
    related_count(TariffFieldDocumentation.tariff_plan_type_id, TariffPlanType.id),
    related_count(TariffPlan.tariff_plan_type_id, TariffPlanType.id),
)
PLANS = select(
    TariffPlan,
    related_count(UserTariffPlan.tariff_plan_id, TariffPlan.id),
    related_count(PaymentAccountTariffPlan.tariff_plan_id, TariffPlan.id),
)
ACCOUNT_COUNT = select(func.count()).select_from(PaymentAccount)


def type_data(item, documents, count):
    data = {
        "id": item.id,
        "name": item.name,
        "fields": [{"name": key, "kind": kind} for key, kind in item.field_types.items()],
        "documents": documents,
    }
    return {**data, "version": version([data, count])}


def plan_data(plan, users, accounts):
    # JS cannot safely represent arbitrary integers or decimal amounts as numbers.
    data = {
        "id": plan.id,
        "name": plan.name,
        "published_at": plan.published_at.isoformat(),
        "values": {key: wire_value(value) for key, value in plan.field_values.items()},
        "users": users,
        "accounts": accounts,
    }
    return {**data, "version": version([plan.tariff_plan_type_id, data])}


async def catalogue(session):
    types = await session.execute(TYPES.order_by(TariffPlanType.created_at, TariffPlanType.id))
    plans = await session.execute(
        PLANS.options(raiseload("*")).order_by(TariffPlan.published_at.desc(), TariffPlan.id)
    )
    groups = defaultdict(list)
    for plan, users, accounts in plans:
        groups[plan.tariff_plan_type_id].append(plan_data(plan, users, accounts))
    return {
        "types": [
            {**type_data(item, documents, count), "plans": groups[item.id]}
            for item, documents, count in types
        ],
        "accounts": await session.scalar(ACCOUNT_COUNT),
    }
