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
    related_count(TariffPlan.tariff_plan_type_id, TariffPlanType.id),
)
PLANS = (
    select(
        TariffPlan,
        TariffPlanType,
        related_count(UserTariffPlan.tariff_plan_id, TariffPlan.id),
        related_count(PaymentAccountTariffPlan.tariff_plan_id, TariffPlan.id),
    )
    .join(TariffPlan.plan_type)
    .options(raiseload("*"))
)
ACCOUNT_COUNT = select(func.count()).select_from(PaymentAccount)


async def document_versions(session, key=None):
    # Deleting a type cascades to these documents. A changed description
    # must invalidate the confirmation even when the number stays the same.
    doc = TariffFieldDocumentation
    query = select(doc.tariff_plan_type_id, doc.id, doc.field_name, doc.language_code, doc.comment)
    if key is not None:
        query = query.where(doc.tariff_plan_type_id == key)
    versions = defaultdict(list)
    for type_id, doc_id, field_name, language, comment in await session.execute(
        query.order_by(doc.id)
    ):
        # A description may precede its field or survive its removal.
        versions[type_id].append((field_name, version([doc_id, language, comment])))
    return versions


def type_data(item, count, versions):
    data = {
        "id": item.id,
        "name": item.name,
        "fields": [{"name": key, "kind": kind} for key, kind in item.field_types.items()],
        "documents": len(versions[item.id]),
    }
    return {**data, "version": version([data, count, versions[item.id]])}


def plan_data(plan, group, users, accounts):
    # JS cannot safely represent arbitrary integers or decimal amounts as numbers.
    data = {
        "id": plan.id,
        "name": plan.name,
        "published_at": plan.published_at.isoformat(),
        "values": {key: wire_value(value) for key, value in plan.field_values.items()},
        "users": users,
        "accounts": accounts,
    }
    # The editor shows the type name and interprets numbers using its schema.
    context = [group.id, group.name, list(group.field_types.items())]
    return {**data, "version": version([context, data])}


async def catalogue(session):
    types = await session.execute(TYPES.order_by(TariffPlanType.created_at, TariffPlanType.id))
    versions = await document_versions(session)
    plans = await session.execute(PLANS.order_by(TariffPlan.published_at.desc(), TariffPlan.id))
    groups = defaultdict(list)
    for plan, group, users, accounts in plans:
        groups[group.id].append(plan_data(plan, group, users, accounts))
    return {
        "types": [
            {**type_data(item, count, versions), "plans": groups[item.id]} for item, count in types
        ],
        "accounts": await session.scalar(ACCOUNT_COUNT),
    }
