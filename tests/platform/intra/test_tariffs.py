import asyncio
import json
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation, localcontext
from uuid import uuid4

import pytest
from fastapi import HTTPException
from httpx import ASGITransport, AsyncClient
from intra_server.catalogue import wire_value
from intra_server.inputs import parse
from sqlalchemy import event, select

from throng_api.app import create_app as create_platform
from throng_api.models import (
    Company,
    PaymentAccount,
    PaymentAccountTariffPlan,
    PaymentAccountTariffSelection,
    TariffFieldDocumentation,
    TariffPlan,
    TariffPlanType,
    User,
    UserTariffPlan,
    UserTariffSelection,
)
from throng_api.tariff_variations import VariationEncodingError

pytestmark = pytest.mark.anyio
FIELDS = [
    {"name": "Ядра", "kind": "int"},
    {"name": "Цена", "kind": "decimal"},
    {"name": "Сеть", "kind": "bool"},
]
TYPE = {"name": "Compute", "fields": FIELDS}
VALUES = {"Ядра": "9007199254740993", "Цена": "0.0000000001234000", "Сеть": False}
PLAN = {"name": "Базовый", "values": VALUES}


def match(record):
    return {"If-Match": '"' + record["version"] + '"'}


async def group(client):
    response = await client.get("/api/tariffs")
    return response.json()["types"][0]


@pytest.fixture
async def created(admin_client):
    response = await admin_client.post("/api/types", json=TYPE)
    assert response.status_code == 201
    item = await group(admin_client)
    assert item["id"] == response.json()["id"]
    return item


async def test_type_creation_retries_are_scoped_to_the_original_form(admin_client):
    headers = {"Idempotency-Key": str(uuid4())}

    async def create(payload):
        return await admin_client.post("/api/types", json=payload, headers=headers)

    assert (await create({**TYPE, "name": ""})).status_code == 422
    first, retry = await asyncio.gather(create(TYPE), create(TYPE))
    assert first.status_code == retry.status_code == 201
    assert first.json() == retry.json()
    assert (await create({**TYPE, "name": "Другой"})).status_code == 412
    assert (await create({**TYPE, "fields": FIELDS[::-1]})).status_code == 412
    original = await group(admin_client)
    assert original["name"] == TYPE["name"] and original["fields"] == FIELDS
    original_key = headers["Idempotency-Key"]
    headers["Idempotency-Key"] = str(uuid4())
    new_form = await create(TYPE)
    assert new_form.status_code == 201 and new_form.json() != first.json()
    assert len((await admin_client.get("/api/tariffs")).json()["types"]) == 2

    headers["Idempotency-Key"] = original_key
    path = "/api/types/" + original["id"]
    renamed = await admin_client.put(
        path, json={**TYPE, "name": "Обновлён"}, headers=match(original)
    )
    assert renamed.status_code == 405
    assert (await create(TYPE)).json() == first.json()
    current = await group(admin_client)
    assert (await admin_client.delete(path, headers=match(current))).status_code == 200
    assert (await create(TYPE)).status_code == 412
    assert [row["id"] for row in (await admin_client.get("/api/tariffs")).json()["types"]] == [
        new_form.json()["id"]
    ]


async def test_open_legacy_draft_can_publish_but_cannot_edit(admin_client, created):
    """A pre-upgrade tab sends confirm_change=false, even when publishing a new plan."""
    path = "/api/types/" + created["id"] + "/plans"
    headers = {**match(created), "Idempotency-Key": str(uuid4())}
    for invalid in (True, 0, "false", None):
        result = await admin_client.post(
            path, json={**PLAN, "confirm_change": invalid}, headers=headers
        )
        assert result.status_code == 422
    draft = {**PLAN, "confirm_accounts": 0, "confirm_change": False}
    result = await admin_client.post(path, json=draft, headers=headers)
    assert result.status_code == 201
    (plan,) = (await group(admin_client))["plans"]
    assert plan["values"] == VALUES
    assert (
        await admin_client.put("/api/plans/" + plan["id"], json=draft, headers=match(plan))
    ).status_code == 405


async def test_lost_plan_response_cannot_duplicate_a_plan_when_the_count_recovers(
    admin_client, created
):
    path = "/api/types/" + created["id"] + "/plans"
    old = await admin_client.post(path, json=PLAN, headers=match(created))
    assert old.status_code == 201
    before = await group(admin_client)
    headers = {**match(before), "Idempotency-Key": str(uuid4())}
    payload = {**PLAN, "name": "Новый"}
    added = await admin_client.post(path, json=payload, headers=headers)
    assert added.status_code == 201

    # Another editor removes the old plan before the creator retries.
    old_plan = before["plans"][0]
    deleted = await admin_client.delete("/api/plans/" + old_plan["id"], headers=match(old_plan))
    assert deleted.status_code == 200
    remaining = await group(admin_client)
    assert [row["id"] for row in remaining["plans"]] == [added.json()["id"]]
    retry = await admin_client.post(path, json=payload, headers=headers)
    assert retry.status_code == 412
    assert await group(admin_client) == remaining


async def test_schema_and_value_validation(admin_client, created):
    for fields in (
        FIELDS + [{"name": " Ядра ", "kind": "bool"}],
        [{"name": " ", "kind": "int"}],
        [{"name": "\ufeff", "kind": "int"}],
        [{"name": "\u200b \t\ufeff", "kind": "bool"}],
        [{"name": "price", "kind": "float"}],
    ):
        result = await admin_client.post("/api/types", json={"name": "Bad", "fields": fields})
        assert result.status_code == 422
    for values in (
        {},
        {k: v for k, v in VALUES.items() if k != "Сеть"},
        {**VALUES, "Цена": 0.1},
        {**VALUES, "Ядра": 0},
        {**VALUES, "Ядра": True},
        {**VALUES, "Цена": "Inf"},
        {**VALUES, "Цена": "NaN"},
        {**VALUES, "Цена": " "},
        {**VALUES, "Ядра": "0.1"},
        {**VALUES, "Ядра": None},
        {**VALUES, "Сеть": 0},
        {**VALUES, "Сеть": "false"},
        {**VALUES, "extra": "0"},
    ):
        result = await admin_client.post(
            f"/api/types/{created['id']}/plans",
            json={"name": "Bad", "values": values},
            headers=match(created),
        )
        assert result.status_code == 422
    assert await group(admin_client) == created


async def test_user_defined_field_names_round_trip_without_filtering(admin_client):
    fields = [
        {"name": "_sample", "kind": "int"},
        {"name": "_sa_rate", "kind": "decimal"},
        {"name": "_sa", "kind": "bool"},
    ]
    schema = {"name": "Custom", "fields": fields}
    assert (await admin_client.post("/api/types", json=schema)).status_code == 201
    item = await group(admin_client)
    values = {"_sample": "42", "_sa_rate": "0.00010", "_sa": False}
    response = await admin_client.post(
        f"/api/types/{item['id']}/plans",
        json={"name": "Initial", "values": values},
        headers=match(item),
    )
    assert response.status_code == 201
    plan = (await group(admin_client))["plans"][0]
    assert plan["values"] == values
    edit = await admin_client.put(
        f"/api/plans/{plan['id']}",
        json={"name": "Renamed", "values": plan["values"]},
        headers=match(plan),
    )
    assert edit.status_code == 405
    assert (await group(admin_client))["plans"][0]["values"] == values


async def test_immutable_catalogue_and_precise_storage(intra, admin_client, created):
    """Reject edits to published terms and preserve exact values until an unused plan is deleted."""
    url = "/api/types/" + created["id"]
    updated = {**TYPE, "name": "Вычисления"}
    assert (await admin_client.put(url, json=updated, headers=match(created))).status_code == 405
    current = await group(admin_client)
    assert current == created
    response = await admin_client.post(url + "/plans", json=PLAN, headers=match(current))
    assert response.status_code == 201
    current = await group(admin_client)
    plan = current["plans"][0]
    assert plan["values"] == VALUES
    async with intra.state.db.read() as session:
        stored = await session.get(TariffPlan, plan["id"])
        assert stored.field_values == {
            "Ядра": 9007199254740993,
            "Цена": Decimal(VALUES["Цена"]),
            "Сеть": False,
        }
        assert stored.field_values["Сеть"] is False
    assert (await admin_client.delete(url, headers=match(current))).status_code == 409
    assert (
        await admin_client.put(url, json={**TYPE, "fields": []}, headers=match(current))
    ).status_code == 405
    duplicate = {**PLAN, "published_at": plan["published_at"]}
    assert (
        await admin_client.post(url + "/plans", json=duplicate, headers=match(current))
    ).status_code == 409
    plan_url = "/api/plans/" + plan["id"]
    changed = {**PLAN, "values": {**VALUES, "Ядра": "0", "Цена": "-2,43"}}
    assert (await admin_client.put(plan_url, json=changed, headers=match(plan))).status_code == 405
    assert (await admin_client.delete(plan_url, headers=match(created))).status_code == 412
    item = (await group(admin_client))["plans"][0]
    assert item == plan
    assert (await admin_client.delete(plan_url, headers=match(item))).status_code == 200
    assert (
        await admin_client.delete(url, headers=match(await group(admin_client)))
    ).status_code == 200
    assert (await admin_client.get("/api/tariffs")).json()["types"] == []


async def test_confirm_first_assignment_and_protect_used_plans(admin_client, created, intra):
    async with intra.state.db.write() as session:
        user = User(
            email="test@example.org", password_hash="unused", first_name="Test", last_name="User"
        )
        session.add(user)
        await session.flush()
        account = PaymentAccount(user_id=user.id)
        session.add(account)
    url = f"/api/types/{created['id']}/plans"
    for payload, status in ((PLAN, 409), ({**PLAN, "confirm_accounts": 2}, 412)):
        assert (
            await admin_client.post(url, json=payload, headers=match(created))
        ).status_code == status
    assert (await group(admin_client))["plans"] == []
    initial = {**PLAN, "confirm_accounts": 1}
    response = await admin_client.post(url, json=initial, headers=match(created))
    assert response.status_code == 201
    current = await group(admin_client)
    plan = current["plans"][0]
    assert plan["accounts"] == 1
    assert (
        await admin_client.post(url, json={**PLAN, "name": "Другой"}, headers=match(current))
    ).status_code == 201
    newer, older = (await group(admin_client))["plans"]
    assert newer["accounts"] == 0 and older == plan
    async with intra.state.db.write() as session:
        assert (await session.scalar(select(PaymentAccountTariffPlan.tariff_plan_id))) == plan["id"]
        session.add(
            UserTariffPlan(
                user_id=user.id, tariff_plan_id=newer["id"], tariff_plan_type_id=created["id"]
            )
        )
    newer, older = (await group(admin_client))["plans"]
    assert newer["users"] == 1
    for item in (newer, older):
        url = "/api/plans/" + item["id"]
        assert (await admin_client.delete(url, headers=match(item))).status_code == 409
        assert (await admin_client.put(url, json=PLAN, headers=match(item))).status_code == 405
        change = {**PLAN, "name": "Изменённый", "confirm_change": True}
        assert (await admin_client.put(url, json=change, headers=match(item))).status_code == 405
    async with intra.state.db.read() as session:
        assert (await session.get(PaymentAccount, account.id)).balance == 0


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("-0,0000", "-0.0000"),
        ("  +,5  ", "0.5"),
        ("9.0300E+2", "903.00"),
        ("1e-101", "1E-101"),
        ("2E+200", "2E+200"),
    ],
)
def test_wire_decimal_preserves_precision_without_expanding_extremes(raw, expected):
    value = parse("Цена", "decimal", raw)
    assert isinstance(value, Decimal)
    assert wire_value(value) == expected


@pytest.mark.parametrize("trap", [False, True])
def test_decimal_overflow_is_rejected_regardless_of_decimal_context(trap):
    with localcontext() as ctx:
        ctx.traps[InvalidOperation] = trap
        with pytest.raises(HTTPException) as error:
            parse("Цена", "decimal", "1e99999999999999999999999")
        assert error.value.status_code == 422


async def test_unpaired_surrogates_are_rejected_before_writing(admin_client, created):
    path = "/api/types/" + created["id"]
    for url, payload in (
        ("/api/types", {**TYPE, "name": "\ud800"}),
        ("/api/types", {**TYPE, "fields": [{"name": "\udfff", "kind": "int"}]}),
        (path + "/plans", {**PLAN, "name": "Тариф\udc00"}),
    ):
        response = await admin_client.post(
            url,
            content=json.dumps(payload, ensure_ascii=True).encode("ascii"),
            headers={"Content-Type": "application/json", **match(created)},
        )
        assert response.status_code == 422
    assert (await admin_client.get("/api/tariffs")).json()["types"] == [created]


async def test_invalid_input_does_not_mutate_a_type_or_its_plans(admin_client, created):
    url = "/api/types/" + created["id"]
    for invalid in (
        {"name": " "},
        {"name": "я" * 201},
        {"fields": None},
        {"extra": "no"},
        {"fields": [{"name": "a\x00b", "kind": "int"}]},
        {"fields": [{**FIELDS[0], "optional": True}]},
    ):
        result = await admin_client.post("/api/types", json={**TYPE, **invalid})
        assert result.status_code == 422
    for invalid in (
        {"name": ""},
        {"name": "a" * 201},
        {"published_at": "20301231"},
        {"published_at": 20301231},
        {"published_at": "2030-12-31T00:00:00.0000009Z"},
        {"published_at": "2030-12-31T00:00:00,12345601+03:00"},
        {"published_at": "2026-02-10T12:00:00"},
        {"published_at": "0001-01-01T00:00:00+01:00"},
        {"published_at": "9999-12-31T23:00:00-02:00"},
        {"confirm_change": 1},
        {"confirm_accounts": True},
        {"confirm_accounts": -1},
        {"unknown": True},
        {"values": []},
    ):
        result = await admin_client.post(
            url + "/plans", json={**PLAN, **invalid}, headers=match(created)
        )
        assert result.status_code == 422
    assert await group(admin_client) == created


async def test_creating_from_existing_type_preserves_exact_documented_key(admin_client, intra):
    """A new plan must reference the existing field verbatim so its documentation still applies."""
    key = "  Объём хранилища 📦 "
    async with intra.state.db.write() as db:
        item = TariffPlanType(name="Storage", field_types={key: "int"})
        db.add(
            TariffFieldDocumentation(
                plan_type=item, field_name=key, language_code="ru", comment="Лимит"
            )
        )
    original = await group(admin_client)
    assert original["documents"] == 1
    assert original["fields"] == [{"name": key, "kind": "int"}]
    path = "/api/types/" + original["id"] + "/plans"
    payload = {"name": "Test", "values": {key.strip(): "10"}}
    assert (await admin_client.post(path, json=payload, headers=match(original))).status_code == 422
    payload["values"] = {key: "10"}
    assert (await admin_client.post(path, json=payload, headers=match(original))).status_code == 201
    assert (await group(admin_client))["plans"][0]["values"] == payload["values"]


async def test_empty_type_and_document_cascade(admin_client, intra):
    """Remove an unused type with its documents only if the deletion preview is still current."""
    schema = [{"kind": "decimal", "name": "  Стоимость за час 🕐  "}]
    response = await admin_client.post("/api/types", json={"name": "  GPU ", "fields": schema})
    assert response.status_code == 201
    renamed = await group(admin_client)
    url = "/api/types/" + renamed["id"]
    assert renamed["name"] == "GPU"
    assert renamed["fields"] == [{"name": "Стоимость за час 🕐", "kind": "decimal"}]
    async with intra.state.db.write() as db:
        doc = TariffFieldDocumentation(
            tariff_plan_type_id=renamed["id"],
            field_name="Стоимость за час 🕐",
            language_code="ru",
            comment="Цена за один час",
        )
        db.add(doc)
    current = await group(admin_client)
    assert current["documents"] == 1
    assert (await admin_client.delete(url, headers=match(renamed))).status_code == 412
    async with intra.state.db.write() as db:
        edited = await db.get(TariffFieldDocumentation, doc.id)
        edited.comment = "Обновлённое описание"
    assert (await admin_client.delete(url, headers=match(current))).status_code == 412
    async with intra.state.db.read() as db:
        assert (await db.get(TariffFieldDocumentation, doc.id)).comment == "Обновлённое описание"
    current = await group(admin_client)
    assert (await admin_client.delete(url, headers=match(current))).status_code == 200
    async with intra.state.db.read() as db:
        assert await db.get(TariffFieldDocumentation, doc.id) is None
    assert (await admin_client.delete(url, headers=match(current))).status_code == 404


@pytest.mark.parametrize(
    ("type_name", "plan_name"), [("  Compute ", " Basic "), ("", " "), ("  ", "")]
)
async def test_catalogue_preserves_platform_names_exactly(
    admin_client, intra, type_name, plan_name
):
    """Reading the catalogue must leave legacy names intact, including blank names."""
    async with intra.state.db.write() as db:
        db.add(TariffPlanType(name=type_name, field_types={"cores": "int"}))
    original = await group(admin_client)
    assert original["name"] == type_name
    async with intra.state.db.write() as db:
        db.add(
            TariffPlan(
                name=plan_name, tariff_plan_type_id=original["id"], field_values={"cores": 1}
            )
        )
    plan = (await group(admin_client))["plans"][0]
    assert plan["name"] == plan_name and plan["values"] == {"cores": "1"}


async def test_multiple_types_and_stable_publications(admin_client, created):
    url = "/api/types/" + created["id"] + "/plans"
    instant = "2026-10-19T02:00:00.123456+03:00"
    first = {**PLAN, "published_at": instant}
    assert (await admin_client.post(url, json=first, headers=match(created))).status_code == 201
    current = await group(admin_client)
    original = current["plans"][0]
    assert original["published_at"] == "2026-10-18T23:00:00.123456+00:00"
    second = {**PLAN, "name": "Следующий", "published_at": "2026-10-19T02:00:00.123457+03:00"}
    assert (await admin_client.post(url, json=second, headers=match(created))).status_code == 412
    assert (await admin_client.post(url, json=second, headers=match(current))).status_code == 201
    latest = await group(admin_client)
    newer, older = latest["plans"]
    assert older == original
    collision = {**first, "name": "Конфликт", "published_at": original["published_at"]}
    assert (await admin_client.post(url, json=collision, headers=match(latest))).status_code == 409
    partial = {"name": "Не сохранять", "values": {"Сеть": True}}
    assert (await admin_client.post(url, json=partial, headers=match(latest))).status_code == 422
    assert await group(admin_client) == latest
    backdated = {**PLAN, "name": "Ранний", "published_at": "2025-05-01T00:00:00Z"}
    old = await admin_client.post(url, json=backdated, headers=match(latest))
    assert old.status_code == 201
    assert [p["id"] for p in (await group(admin_client))["plans"]] == [
        newer["id"],
        older["id"],
        old.json()["id"],
    ]

    # An independent type may have no fields and may reuse another type's publication time.
    result = await admin_client.post("/api/types", json={"name": "Подписка", "fields": []})
    groups = (await admin_client.get("/api/tariffs")).json()["types"]
    other = next(item for item in groups if item["id"] == result.json()["id"])
    other_url = "/api/types/" + other["id"] + "/plans"
    assert (await admin_client.post(other_url, json=first, headers=match(other))).status_code == 422
    payload = {**first, "values": {}}
    assert (
        await admin_client.post(other_url, json=payload, headers=match(other))
    ).status_code == 201
    groups = (await admin_client.get("/api/tariffs")).json()["types"]
    assert [len(item["plans"]) for item in groups] == [3, 1]
    assert groups[1]["plans"][0]["values"] == {}


async def test_competing_creations_require_a_fresh_type_version(admin_client, created):
    """Only one administrator can publish from the same snapshot of a type."""
    url = "/api/types/" + created["id"] + "/plans"
    assert (await admin_client.post(url, json=PLAN)).status_code == 412
    candidates = [{**PLAN, "name": name} for name in ("Раз", "Два")]
    responses = await asyncio.gather(
        *(admin_client.post(url, json=item, headers=match(created)) for item in candidates)
    )
    statuses = [r.status_code for r in responses]
    assert sorted(statuses) == [201, 412]
    (current,) = (await group(admin_client))["plans"]
    assert current["name"] == candidates[statuses.index(201)]["name"]
    assert (await admin_client.delete("/api/plans/" + current["id"])).status_code == 412
    assert (
        await admin_client.delete("/api/plans/" + str(uuid4()), headers=match(current))
    ).status_code == 404


async def test_scheduled_first_plan_and_account_snapshot(admin_client, created, intra):
    async with intra.state.db.write() as db:
        owner = User(
            email="owner@example.org", first_name="Owner", last_name="Test", password_hash="unused"
        )
        db.add(owner)
        await db.flush()
        org = Company(name="Test", created_by_user_id=owner.id)
        db.add(org)
        await db.flush()
        personal = PaymentAccount(user_id=owner.id, balance=Decimal("2.50"))
        business = PaymentAccount(company_id=org.id, balance=Decimal("1.25"))
        db.add_all([personal, business])

    url = "/api/types/" + created["id"] + "/plans"
    scheduled = {**PLAN, "published_at": "2040-01-01T00:00:00Z", "confirm_accounts": 0}
    # The account count changed after the empty preview. A fresh confirmation is required.
    assert (await admin_client.post(url, json=scheduled, headers=match(created))).status_code == 412
    snapshot = (await admin_client.get("/api/tariffs")).json()
    assert snapshot["accounts"] == 2 and snapshot["types"][0]["plans"] == []
    scheduled["confirm_accounts"] = snapshot["accounts"]
    result = await admin_client.post(url, json=scheduled, headers=match(created))
    assert result.status_code == 201
    scheduled_id = result.json()["id"]
    assert (await group(admin_client))["plans"][0]["accounts"] == 2

    for year in (2021, 2023, 2022):
        payload = {**PLAN, "name": str(year), "published_at": f"{year}-01-01T00:00:00Z"}
        result = await admin_client.post(
            url, json=payload, headers=match(await group(admin_client))
        )
        assert result.status_code == 201

    before = (await group(admin_client))["plans"]
    assert [p["accounts"] for p in before] == [2, 0, 0, 0]
    latest = before[1]
    assert latest["name"] == "2023"
    async with intra.state.db.write() as db:
        new = PaymentAccount(user_id=owner.id, created_at=datetime(2024, 1, 1, tzinfo=UTC))
        db.add(new)
    async with intra.state.db.read() as db:
        rows = await db.execute(
            select(
                PaymentAccountTariffPlan.payment_account_id, PaymentAccountTariffPlan.tariff_plan_id
            )
        )
        assert dict(rows.all()) == {
            personal.id: scheduled_id,
            business.id: scheduled_id,
            new.id: latest["id"],
        }
        assert (await db.get(PaymentAccount, personal.id)).balance == Decimal("2.50")
        assert (await db.get(PaymentAccount, business.id)).balance == Decimal("1.25")
    target = "/api/plans/" + latest["id"]
    assert (
        await admin_client.put(target, json={**PLAN, "confirm_change": True}, headers=match(latest))
    ).status_code == 405
    assert (await admin_client.delete(target, headers=match(latest))).status_code == 412
    assert (await group(admin_client))["plans"][1]["accounts"] == 1


FIXED = {
    "kind": "variation",
    "mode": "fixed",
    "name": "Подписка",
    "options": [{"key": "none", "name": "Нет"}, {"key": "a_1", "name": "Журнал А"}],
    "default": "none",
    "fields": FIELDS,
}
FREE = {"kind": "variation", "mode": "free", "name": "Бонус", "fields": FIELDS}
A = {"key": "a_1", "values": VALUES}
NONE = {"key": "none", "values": {"Цена": "0", "Ядра": "0", "Сеть": False}}
BASIC = {"options": [A, NONE]}
FLEX = {"options": [{**NONE, "name": "Нет"}, {**A, "name": "Почта"}], "default": "a_1"}
VARIATIONS = {"name": "Подписки", "fields": [FIXED, FREE, *FIELDS]}
VARIANT = {"name": "Базовый", "values": {**VALUES, "Подписка": BASIC, "Бонус": FLEX}}


async def test_rejected_choice_name_allows_admin_to_retry(admin_client):
    """Report a lossy key as a form error and allow the same creation request to be corrected."""
    headers = {"Idempotency-Key": str(uuid4())}
    data = {"name": "Подписки", "fields": [FIXED]}

    # Simulate a lossy database conversion at flush time even on a UTF-8 backend.
    def reject(*_):
        raise VariationEncodingError

    event.listen(TariffPlanType, "after_insert", reject)
    try:
        response = await admin_client.post("/api/types", json=data, headers=headers)
    finally:
        event.remove(TariffPlanType, "after_insert", reject)
    assert response.status_code == 422
    assert "кодировк" in response.json()["detail"]
    assert (await admin_client.post("/api/types", json=data, headers=headers)).status_code == 201


@pytest.mark.parametrize("database_url", ["latin1"], indirect=True)
async def test_encoding_error_identifies_unrepresentable_option_labels(admin_client, intra):
    """A label outside the DB encoding is a form error, unrelated to the publication time."""
    if intra.state.db.engine.dialect.name != "postgresql":
        pytest.skip("PostgreSQL server encoding")
    option = {"key": "post", "name": "Курьер"}
    variation = {
        "name": "Delivery",
        "kind": "variation",
        "mode": "free",
        "fields": [{"name": "Price", "kind": "decimal"}],
    }
    fixed = {**variation, "mode": "fixed", "default": "post", "options": [option]}
    result = await admin_client.post("/api/types", json={"name": "Type", "fields": [fixed]})
    assert result.status_code == 422
    assert "кодировк" in result.json()["detail"]
    saved = await admin_client.post("/api/types", json={"name": "Type", "fields": [variation]})
    assert saved.status_code == 201
    current = await group(admin_client)
    url = "/api/types/" + current["id"] + "/plans"
    item = {**option, "values": {"Price": "1.20"}}
    payload = {"name": "Plan", "values": {"Delivery": {"default": "post", "options": [item]}}}
    result = await admin_client.post(url, json=payload, headers=match(current))
    assert result.status_code == 422
    assert "кодировк" in result.json()["detail"]
    item["name"] = "Courrier"
    assert (await admin_client.post(url, json=payload, headers=match(current))).status_code == 201


@pytest.mark.parametrize("database_url", ["euc_jp"], indirect=True)
async def test_choice_names_survive_the_database_encoding_exactly(admin_client, intra):
    """Reject lossy keys and oversized index entries before they can break user registration."""
    if intra.state.db.engine.dialect.name != "postgresql":
        pytest.skip("PostgreSQL server encoding")
    field = {**FREE, "fields": [{"name": "Price", "kind": "int"}]}

    async def create(*names):
        fields = [{**field, "name": name} for name in names]
        return await admin_client.post("/api/types", json={"name": "Shipping", "fields": fields})

    # EUC_JP decodes both bars into U+FFE4. Each À occupies three bytes instead of two.
    for names in (("A ¦",), ("A ¦", "A ￤"), ("À" * 1024,)):
        response = await create(*names)
        assert response.status_code == 422
        assert "кодировк" in response.json()["detail"]
    assert (await create("A ￤", "À")).status_code == 201


async def test_fixed_option_publication_reuses_the_stored_label(admin_client, monkeypatch):
    """An older Unicode database must not prevent publication for an existing fixed option."""
    response = await admin_client.post("/api/types", json={"name": "Журналы", "fields": [FIXED]})
    assert response.status_code == 201
    current = await group(admin_client)
    # The inherited label cannot be edited in the plan form.
    monkeypatch.setattr("throng_api.tariff_variations.has_text", lambda name: name != "Журнал А")
    result = await admin_client.post(
        "/api/types/" + current["id"] + "/plans",
        json={"name": "Базовый", "values": {"Подписка": BASIC}},
        headers=match(current),
    )
    assert result.status_code == 201
    [plan] = (await group(admin_client))["plans"]
    assert plan["values"]["Подписка"]["options"][1]["name"] == "Журнал А"


async def test_error_names_both_variation_and_subfield_positions(admin_client):
    """Identical visible headings need separate positions for the variation and its invalid field."""
    names = ("Цена в день", "Цена  в день")
    fields = [{**FIXED, "name": name} for name in names]
    result = await admin_client.post("/api/types", json={"name": "Доставка", "fields": fields})
    assert result.status_code == 201
    current = await group(admin_client)
    url = "/api/types/" + current["id"] + "/plans"
    wrong = {**A, "values": {**VALUES, "Цена": "1.2.3"}}
    for number, name in enumerate(names, 1):
        values = {**dict.fromkeys(names, BASIC), name: {"options": [wrong, NONE]}}
        response = await admin_client.post(
            url, json={"name": "Тариф", "values": values}, headers=match(current)
        )
        assert response.status_code == 422
        detail = " ".join(response.json()["detail"].split())
        assert f"Вариация №{number} «Цена в день»" in detail
        assert "поля №2 «Цена»" in detail


async def test_error_does_not_name_a_different_field_with_a_literal_number(admin_client):
    """An error for the first price must not quote the valid second field's literal name."""
    fields = [{"name": name, "kind": "decimal"} for name in ("Цена", "Цена · №1")]
    bonus = {"name": "Бонус", "kind": "variation", "mode": "free", "fields": fields}
    result = await admin_client.post("/api/types", json={"name": "Тип", "fields": [bonus]})
    assert result.status_code == 201
    current = await group(admin_client)
    option = {"name": "Нет", "key": "off", "values": {"Цена": "1.2.3", "Цена · №1": "12.34"}}
    response = await admin_client.post(
        "/api/types/" + current["id"] + "/plans",
        json={"name": "Тариф", "values": {"Бонус": {"options": [option], "default": "off"}}},
        headers=match(current),
    )
    assert response.status_code == 422
    detail = response.json()["detail"]
    assert "«Цена · №1»" not in detail
    assert "Вариация №1 «Бонус»" in detail and "поля №1 «Цена»" in detail


async def test_ordered_option_values_fit_large_variations_without_losing_fields(admin_client):
    """Sending shared field names once must keep a valid 500-zone plan below Intra's 1 MiB limit."""
    names = [f"Стоимость доставки в течение {n} дней" for n in range(1, 31)]
    fields = [{"name": name, "kind": "int"} for name in names]
    options = [{"key": f"zone_{n:03d}", "name": f"Регион {n}"} for n in range(500)]
    fixed = {**FIXED, "name": "Зона", "fields": fields, "options": options, "default": "zone_000"}
    result = await admin_client.post("/api/types", json={"name": "Доставка", "fields": [fixed]})
    assert result.status_code == 201
    current = await group(admin_client)
    entries = [
        {"key": item["key"], "values": [str(i + j) for j in range(len(names))]}
        for i, item in enumerate(options)
    ]
    data = {"name": "Тариф", "values": {"Зона": {"options": entries}}}
    url = f"/api/types/{current['id']}/plans"
    # A short or long row must not silently omit values or shift the next row.
    first = entries[0]["values"]
    for invalid in (first[:-1], [*first, "0"]):
        entries[0]["values"] = invalid
        response = await admin_client.post(url, json=data, headers=match(current))
        assert response.status_code == 422
    entries[0]["values"] = first
    result = await admin_client.post(url, json=data, headers=match(current))
    assert len(result.request.content) < 1024**2
    assert result.status_code == 201
    [plan] = (await group(admin_client))["plans"]
    saved = plan["values"]["Зона"]["options"]
    assert len(saved) == len(entries)
    for entry, stored in zip(entries, saved, strict=True):
        assert stored["key"] == entry["key"]
        assert stored["values"] == dict(zip(names, entry["values"], strict=True))


async def test_variations_complete_values_and_defaults(admin_client, intra):
    """Keep fixed option identities and typed values when inheriting or overriding a default."""
    result = await admin_client.post("/api/types", json=VARIATIONS)
    assert result.status_code == 201, result.text
    current = await group(admin_client)
    assert current["fields"] == VARIATIONS["fields"]
    url = "/api/types/" + current["id"] + "/plans"
    for default in (None, "a_1"):
        value = BASIC if default is None else {**BASIC, "default": default}
        payload = {**VARIANT, "values": {**VARIANT["values"], "Подписка": value}}
        result = await admin_client.post(url, json=payload, headers=match(current))
        assert result.status_code == 201, result.text
        current = await group(admin_client)
        item = current["plans"][0]
        assert item["values"] == {
            **VARIANT["values"],
            "Подписка": {
                "default": default or "none",
                "options": [{**NONE, "name": "Нет"}, {**A, "name": "Журнал А"}],
            },
        }
        async with intra.state.db.read() as db:
            plan = await db.get(TariffPlan, item["id"])
            for key in ("Подписка", "Бонус"):
                values = plan.field_values[key]["options"][1]["values"]
                assert type(values["Ядра"]) is int and values["Ядра"] == 9007199254740993
                assert type(values["Цена"]) is Decimal and values["Цена"] == Decimal(VALUES["Цена"])
                assert values["Сеть"] is False
        assert (
            await admin_client.put("/api/plans/" + item["id"], json=payload, headers=match(item))
        ).status_code == 405
    assert current["plans"][1]["values"]["Подписка"]["default"] == "none"


async def test_variation_retries_include_nested_names_defaults_order_and_values(admin_client):
    """A receipt covers the full submitted schema or plan, even after its deletion."""
    headers = {"Idempotency-Key": str(uuid4())}

    async def create_type(fixed):
        data = {**VARIATIONS, "fields": [fixed, FREE, *FIELDS]}
        return await admin_client.post("/api/types", json=data, headers=headers)

    first = await create_type(FIXED)
    assert first.status_code == 201
    retry = await create_type(FIXED)
    assert retry.status_code == 201 and retry.json() == first.json()
    for change in (
        {"default": "a_1"},
        {"fields": FIELDS[::-1]},
        {"options": FIXED["options"][::-1]},
        {"options": [FIXED["options"][0], {"key": "a_1", "name": "Другое название"}]},
    ):
        assert (await create_type({**FIXED, **change})).status_code == 412
    (current,) = (await admin_client.get("/api/tariffs")).json()["types"]
    assert current["fields"] == VARIATIONS["fields"]
    url = f"/api/types/{current['id']}/plans"
    plan_headers = {**match(current), "Idempotency-Key": str(uuid4())}

    async def create_plan(flex):
        data = {**VARIANT, "values": {**VARIANT["values"], "Бонус": flex}}
        return await admin_client.post(url, json=data, headers=plan_headers)

    different = {**FLEX["options"][1], "values": {**VALUES, "Цена": "1.23"}}
    changed = {**FLEX, "options": [FLEX["options"][0], different]}
    assert (await create_plan({**FLEX, "default": "missing"})).status_code == 422
    assert (await create_plan(FLEX)).status_code == 201
    (saved,) = (await group(admin_client))["plans"]
    assert saved["values"]["Бонус"] == FLEX
    assert (await create_plan(FLEX)).status_code == 412
    deletion = await admin_client.delete("/api/plans/" + saved["id"], headers=match(saved))
    assert deletion.status_code == 200
    assert await group(admin_client) == current
    for replay in (FLEX, changed, {**FLEX, "default": "none"}):
        assert (await create_plan(replay)).status_code == 412
    assert await group(admin_client) == current


async def test_variation_options_preserve_order_local_keys_and_scalar_precision(admin_client):
    """Exercise single and many options, reserved-looking names and exact wire scalar types."""
    fields = [
        {"name": "default", "kind": "int"},
        {"name": "options", "kind": "decimal"},
        {"name": "_sa_flag", "kind": "bool"},
    ]
    single = {
        **FIXED,
        "fields": fields,
        "name": "options",
        "default": "0",
        "options": [{"key": "0", "name": " Единственная ☀️ "}],
    }
    data = {"name": "Номера", "fields": [single, {**FREE, "fields": fields, "name": "__proto__"}]}
    assert (await admin_client.post("/api/types", json=data)).status_code == 201
    current = await group(admin_client)
    assert current["fields"][0]["options"] == [{"key": "0", "name": "Единственная ☀️"}]
    choices = [
        {
            "name": f"Опция {i}",
            "key": str(i),
            "values": {
                "default": str(-9007199254740993 - i),
                "options": f"-{i}.000000000000000000000000123400",
                "_sa_flag": bool(i % 2),
            },
        }
        for i in reversed(range(32))
    ]
    fixed_value = {"default": "0", "options": "-0.0000", "_sa_flag": False}
    payload = {
        "name": "Выпуск",
        "values": {
            "options": {"options": [{"key": "0", "values": fixed_value}]},
            "__proto__": {"default": "10", "options": choices},
        },
    }
    response = await admin_client.post(
        f"/api/types/{current['id']}/plans", json=payload, headers=match(current)
    )
    assert response.status_code == 201, response.text
    (plan,) = (await group(admin_client))["plans"]
    assert plan["values"]["__proto__"] == payload["values"]["__proto__"]
    assert plan["values"]["options"] == {
        "default": "0",
        "options": [{"key": "0", "name": "Единственная ☀️", "values": fixed_value}],
    }


async def test_confirmed_first_plan_seeds_only_its_own_account_defaults(admin_client, intra):
    """Confirm the fan-out once. A new publication has a different free option set."""
    assert (await admin_client.post("/api/types", json=VARIATIONS)).status_code == 201
    current = await group(admin_client)
    url = f"/api/types/{current['id']}/plans"
    async with intra.state.db.write() as db:
        owner = User(
            email="owner@example.org", first_name="Owner", last_name="Test", password_hash="unused"
        )
        db.add(owner)
        await db.flush()
        accounts = [PaymentAccount(user_id=owner.id) for _ in range(2)]
        db.add_all(accounts)
    first = {**VARIANT, "published_at": "2040-01-01T00:00:00Z"}
    headers = {**match(current), "Idempotency-Key": str(uuid4())}
    for count, status in ((None, 409), (1, 412)):
        response = await admin_client.post(
            url, json={**first, "confirm_accounts": count}, headers=headers
        )
        assert response.status_code == status
    async with intra.state.db.read() as db:
        assert await db.scalar(select(TariffPlan)) is None
        assert await db.scalar(select(PaymentAccountTariffSelection)) is None
    response = await admin_client.post(url, json={**first, "confirm_accounts": 2}, headers=headers)
    assert response.status_code == 201
    published = await group(admin_client)
    (saved,) = published["plans"]
    assert saved["accounts"] == 2 and saved["users"] == 0
    async with intra.state.db.write() as db:
        choice = await db.get(
            PaymentAccountTariffSelection, (accounts[0].id, current["id"], "Бонус")
        )
        choice.option_key = "none"
    other = {
        **VARIANT,
        "published_at": "2025-01-01T00:00:00Z",
        "values": {
            **VALUES,
            "Подписка": {**BASIC, "default": "a_1"},
            "Бонус": {"default": "new", "options": [{**A, "name": "Новая", "key": "new"}]},
        },
    }
    assert (await admin_client.post(url, json=other, headers=match(published))).status_code == 201
    async with intra.state.db.write() as db:
        later = PaymentAccount(user_id=owner.id, created_at=datetime(2026, 1, 1, tzinfo=UTC))
        db.add(later)
    async with intra.state.db.read() as db:
        assert await db.scalar(select(UserTariffSelection)) is None
        rows = (await db.scalars(select(PaymentAccountTariffSelection))).all()
        assert len(rows) == 6
        assert {(r.payment_account_id, r.variation): r.option_key for r in rows} == {
            (accounts[0].id, "Подписка"): "none",
            (accounts[0].id, "Бонус"): "none",
            (accounts[1].id, "Подписка"): "none",
            (accounts[1].id, "Бонус"): "a_1",
            (later.id, "Подписка"): "a_1",
            (later.id, "Бонус"): "new",
        }
    previous, latest = (await group(admin_client))["plans"]
    assert previous == saved and latest["accounts"] == 1
    for plan in (previous, latest):
        assert (
            await admin_client.delete("/api/plans/" + plan["id"], headers=match(plan))
        ).status_code == 409


async def test_variation_names_fit_the_selection_index(admin_client, intra):
    """Reject oversized names before publication can block registrations or new accounts."""
    name = "я" * 1024
    for field in (FIXED, FREE):
        schema = {"name": "Подписки", "fields": [{**field, "name": name + "x"}]}
        rejected = await admin_client.post("/api/types", json=schema)
        assert rejected.status_code == 422
        assert "2048" in rejected.json()["detail"]
    assert not (await admin_client.get("/api/tariffs")).json()["types"]

    schema = {"name": "Подписки", "fields": [{**FREE, "name": name}]}
    assert (await admin_client.post("/api/types", json=schema)).status_code == 201
    current = await group(admin_client)
    response = await admin_client.post(
        f"/api/types/{current['id']}/plans",
        json={"name": "Первый", "values": {name: FLEX}},
        headers=match(current),
    )
    assert response.status_code == 201
    async with intra.state.db.write() as db:
        owner = User(
            email="owner@example.org", first_name="A", last_name="B", password_hash="unused"
        )
        db.add(owner)
        await db.flush()
        db.add(PaymentAccount(user_id=owner.id))
    async with intra.state.db.read() as db:
        choice = await db.scalar(select(PaymentAccountTariffSelection))
        assert (choice.variation, choice.option_key) == (name, "a_1")


async def test_variation_schema_rejects_ambiguity_and_nesting(admin_client):
    """Reject ambiguous defaults, illegal keys and nested options before saving a type."""
    for field in (
        {**FREE, "default": "a"},
        {**FREE, "options": []},
        {**FREE, "fields": []},
        {**FREE, "fields": [FIXED]},
        {**FREE, "fields": [{"name": " ", "kind": "int"}]},
        {**FREE, "fields": [*FIELDS, {"name": " Цена ", "kind": "bool"}]},
        {**FREE, "mode": "other"},
        {**FIXED, "options": []},
        {k: v for k, v in FIXED.items() if k != "default"},
        {**FIXED, "default": "unknown"},
        {**FIXED, "default": ["none", "a_1"]},
        {**FIXED, "options": FIXED["options"] * 2},
        # A variation selector or a filler alone gives the option no visible name.
        *(
            {**FIXED, "options": [{"key": "none", "name": name}]}
            for name in ("\u200b", "\ufe0f", "\u3164", "\u2800")
        ),
        *(
            {**FIXED, "options": [*FIXED["options"], {"name": "Новая", "key": key}]}
            for key in ("", " ", "ABC", "а", "a-1", "a b", " key", "abc\n")
        ),
    ):
        result = await admin_client.post("/api/types", json={"name": "Invalid", "fields": [field]})
        assert result.status_code == 422, field
    assert (await admin_client.get("/api/tariffs")).json()["types"] == []


async def test_variation_plan_rejects_option_overrides_and_partial_values(admin_client):
    """A plan must fill the whole schema without changing a fixed option's identity."""
    assert (await admin_client.post("/api/types", json=VARIATIONS)).status_code == 201
    current = await group(admin_client)
    url = "/api/types/" + current["id"] + "/plans"
    for field, cases in (
        (
            "Подписка",
            [
                "none",
                {},
                {"options": []},
                {"options": [A]},
                {"options": [NONE, NONE]},
                {"options": [NONE, {**A, "name": "Новое"}]},
                {"options": [NONE, A, {**A, "key": "b"}]},
                {**BASIC, "default": None},
                {**BASIC, "default": "x"},
                {**BASIC, "default": ["none", "a_1"]},
                *(
                    {"options": [NONE, {**A, "values": values}]}
                    for values in (
                        {},
                        {**VALUES, "extra": "1"},
                        {**VALUES, "Цена": "NaN"},
                        {**VALUES, "Цена": 1.5},
                        {**VALUES, "Сеть": "false"},
                        {**VALUES, "Ядра": False},
                        {**VALUES, "Ядра": BASIC},
                    )
                ),
            ],
        ),
        (
            "Бонус",
            [
                BASIC,
                {"options": FLEX["options"]},
                {**FLEX, "default": "b"},
                {**FLEX, "options": []},
                {**FLEX, "options": FLEX["options"] * 2},
                {**FLEX, "options": [{**A, "name": " "}]},
                {**FLEX, "options": [{**A, "name": "\u034f\ufe0f"}]},
                {**FLEX, "options": [{**A, "name": "А", "key": "!"}]},
            ],
        ),
        ("Ядра", [BASIC]),
    ):
        for value in cases:
            payload = {**VARIANT, "values": {**VARIANT["values"], field: value}}
            result = await admin_client.post(url, json=payload, headers=match(current))
            assert result.status_code == 422, (field, value, result.text)
    wrong = {**A, "values": {**VALUES, "Цена": "oops"}}
    payload = {**VARIANT, "values": {**VARIANT["values"], "Подписка": {"options": [wrong, NONE]}}}
    result = await admin_client.post(url, json=payload, headers=match(current))
    assert result.status_code == 422
    assert all(text in result.json()["detail"] for text in ("Подписка", "Журнал А", "a_1", "Цена"))
    assert await group(admin_client) == current


async def test_intra_publication_registration_and_concurrent_browser_choices(
    admin_client, settings
):
    """Publish in Intra, register on the platform and make independent choices via cookie."""
    assert (await admin_client.post("/api/types", json=VARIATIONS)).status_code == 201
    item = await group(admin_client)
    saved = await admin_client.post(
        f"/api/types/{item['id']}/plans", json=VARIANT, headers=match(item)
    )
    assert saved.status_code == 201
    target = f"/v1/tariffs/{saved.json()['id']}/selection"
    app = create_platform(settings)
    origin = settings.browser_origins[0]
    async with (
        app.router.lifespan_context(app),
        AsyncClient(
            transport=ASGITransport(app=app),
            base_url=origin,
            headers={"Origin": origin, "X-Requested-With": "ThrongDashboard"},
        ) as browser,
    ):
        auth = {"email": "reader@example.org", "password": "long enough test phrase"}
        assert (await browser.post("/v1/users", json=auth)).status_code == 201
        assert (await browser.post("/v1/auth/session", json=auth)).status_code == 200
        (initial,) = (await browser.get("/v1/tariffs")).json()
        assert initial["selections"] == {"Подписка": "none", "Бонус": "a_1"}
        select_a = {"variation": "Подписка", "option_key": "a_1"}
        clear_bonus = {"variation": "Бонус", "option_key": "none"}
        invalid = await browser.put(
            target, json=select_a, headers={"Origin": "https://intra.mutating.tech"}
        )
        assert invalid.status_code == 403
        results = await asyncio.gather(
            browser.put(target, json=select_a), browser.put(target, json=clear_bonus)
        )
        assert [r.status_code for r in results] == [200, 200]
        (selected,) = (await browser.get("/v1/tariffs")).json()
        assert selected == {**initial, "selections": {"Подписка": "a_1", "Бонус": "none"}}
    (published,) = (await group(admin_client))["plans"]
    assert published["users"] == 1 and published["accounts"] == 0
    assert published["values"] == initial["values"]
    assert (
        await admin_client.delete("/api/plans/" + published["id"], headers=match(published))
    ).status_code == 409
