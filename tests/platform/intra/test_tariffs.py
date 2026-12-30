import asyncio
import json
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation, localcontext
from uuid import uuid4

import pytest
from fastapi import HTTPException
from intra_server.catalogue import wire_value
from intra_server.inputs import parse
from sqlalchemy import select

from throng_api.models import (
    Company,
    PaymentAccount,
    PaymentAccountTariffPlan,
    TariffFieldDocumentation,
    TariffPlan,
    TariffPlanType,
    User,
    UserTariffPlan,
)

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
    assert renamed.status_code == 200
    assert (await create(TYPE)).status_code == 412
    current = await group(admin_client)
    assert (await admin_client.delete(path, headers=match(current))).status_code == 200
    assert (await create(TYPE)).status_code == 412
    assert [row["id"] for row in (await admin_client.get("/api/tariffs")).json()["types"]] == [
        new_form.json()["id"]
    ]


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
    assert edit.status_code == 200
    assert (await group(admin_client))["plans"][0]["values"] == values


async def test_optimistic_updates_and_precise_storage(intra, admin_client, created):
    url = "/api/types/" + created["id"]
    updated = {**TYPE, "name": "Вычисления"}
    assert (await admin_client.put(url, json=updated, headers=match(created))).status_code == 200
    assert (await admin_client.put(url, json=TYPE, headers=match(created))).status_code == 412
    current = await group(admin_client)
    assert current["name"] == "Вычисления"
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
    ).status_code == 409
    duplicate = {**PLAN, "published_at": plan["published_at"]}
    assert (
        await admin_client.post(url + "/plans", json=duplicate, headers=match(current))
    ).status_code == 409
    plan_url = "/api/plans/" + plan["id"]
    changed = {**PLAN, "values": {**VALUES, "Ядра": "0", "Цена": "-2,43"}}
    assert (await admin_client.put(plan_url, json=changed, headers=match(plan))).status_code == 200
    assert (await admin_client.delete(plan_url, headers=match(plan))).status_code == 412
    item = (await group(admin_client))["plans"][0]
    assert item["published_at"] == plan["published_at"]
    assert item["values"] == {"Ядра": "0", "Цена": "-2.43", "Сеть": False}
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
        assert (await admin_client.put(url, json=PLAN, headers=match(item))).status_code == 409
        change = {**PLAN, "name": "Изменённый", "confirm_change": True}
        assert (await admin_client.put(url, json=change, headers=match(item))).status_code == 200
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
        result = await admin_client.put(url, json={**TYPE, **invalid}, headers=match(created))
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


async def test_extending_existing_type_preserves_exact_documented_key(admin_client, intra):
    key = "  Объём хранилища 📦 "
    async with intra.state.db.write() as db:
        item = TariffPlanType(name="Storage", field_types={key: "int"})
        db.add(
            TariffFieldDocumentation(
                plan_type=item, field_name=key, language_code="ru", comment="Лимит"
            )
        )
    original = await group(admin_client)
    fields = [*original["fields"], {"name": " units ", "kind": "decimal"}]
    changed = await admin_client.put(
        "/api/types/" + original["id"],
        json={"name": "Storage", "fields": fields},
        headers=match(original),
    )
    assert changed.status_code == 200
    current = await group(admin_client)
    assert current["fields"] == [{"name": key, "kind": "int"}, {"name": "units", "kind": "decimal"}]
    assert current["documents"] == 1
    alias = {"name": key.strip(), "kind": "bool"}
    for duplicates in ([*current["fields"], alias], [alias, *current["fields"]]):
        conflict = await admin_client.put(
            "/api/types/" + original["id"],
            json={"name": "Storage", "fields": duplicates},
            headers=match(current),
        )
        assert conflict.status_code == 422
    assert await group(admin_client) == current

    # Removing the field doesn't remove its documentation. Restoring the
    # original definition must still use the exact key of that description.
    path = "/api/types/" + current["id"]
    empty = {"name": current["name"], "fields": []}
    assert (await admin_client.put(path, json=empty, headers=match(current))).status_code == 200
    removed = await group(admin_client)
    assert removed["documents"] == 1 and not removed["fields"]
    restore = {"name": current["name"], "fields": original["fields"]}
    assert (await admin_client.put(path, json=restore, headers=match(removed))).status_code == 200
    assert await group(admin_client) == original


async def test_version_protects_a_plan_when_numeric_type_changes_but_wire_value_does_not(
    admin_client, intra
):
    async with intra.state.db.write() as db:
        item = TariffPlan(
            name="Starter",
            plan_type=TariffPlanType(name="Subscription", field_types={"limit": "int"}),
            field_values={"limit": 1},
        )
        db.add(item)
    before = (await group(admin_client))["plans"][0]
    async with intra.state.db.write() as db:
        current = await db.get(TariffPlan, item.id)
        current.plan_type.field_types = {"limit": "decimal"}
        current.field_values = {"limit": Decimal("1")}
    after = (await group(admin_client))["plans"][0]
    assert before["values"] == after["values"] == {"limit": "1"}
    target = "/api/plans/" + item.id
    stale = {"name": "Old editor", "values": {"limit": "123"}}
    assert (await admin_client.put(target, json=stale, headers=match(before))).status_code == 412
    assert (await admin_client.delete(target, headers=match(before))).status_code == 412
    assert after["version"] != before["version"]
    assert (await group(admin_client))["plans"][0] == after


async def test_empty_type_schema_changes_and_document_cascade(admin_client, created, intra):
    url = "/api/types/" + created["id"]
    schema = [{"kind": "decimal", "name": "  Стоимость за час 🕐  "}]
    response = await admin_client.put(
        url, json={"name": "  GPU ", "fields": schema}, headers=match(created)
    )
    assert response.status_code == 200
    renamed = await group(admin_client)
    assert renamed["name"] == "GPU"
    assert renamed["fields"] == [{"name": "Стоимость за час 🕐", "kind": "decimal"}]
    async with intra.state.db.write() as db:
        doc = TariffFieldDocumentation(
            tariff_plan_type_id=created["id"],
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


async def test_reordering_an_empty_schema_persists_and_invalidates_the_old_editor(
    admin_client, created
):
    path = "/api/types/" + created["id"]
    fields = [*FIELDS[1:], FIELDS[0]]
    reorder = {**TYPE, "fields": fields}
    assert (await admin_client.put(path, json=reorder, headers=match(created))).status_code == 200
    saved = await group(admin_client)
    assert saved["fields"] == fields
    assert saved["version"] != created["version"]
    assert (await admin_client.put(path, json=TYPE, headers=match(created))).status_code == 412
    assert (
        await admin_client.post(path + "/plans", json=PLAN, headers=match(saved))
    ).status_code == 201
    locked = await group(admin_client)
    assert (await admin_client.put(path, json=TYPE, headers=match(locked))).status_code == 409
    assert (await group(admin_client))["fields"] == fields


@pytest.mark.parametrize(
    ("type_name", "plan_name"), [("  Compute ", " Basic "), ("", " "), ("  ", "")]
)
async def test_unrelated_edits_preserve_platform_names_exactly(
    admin_client, intra, type_name, plan_name
):
    async with intra.state.db.write() as db:
        db.add(TariffPlanType(name=type_name, field_types={"cores": "int"}))
    original = await group(admin_client)
    updated = {
        "name": original["name"],
        "fields": [*original["fields"], {"name": "RAM", "kind": "int"}],
    }
    path = "/api/types/" + original["id"]
    assert (await admin_client.put(path, json=updated, headers=match(original))).status_code == 200
    assert (await group(admin_client))["name"] == type_name
    async with intra.state.db.write() as db:
        db.add(
            TariffPlan(
                name=plan_name,
                tariff_plan_type_id=original["id"],
                field_values={"cores": 1, "RAM": 16},
            )
        )
    before = (await group(admin_client))["plans"][0]
    update = {"name": before["name"], "values": {**before["values"], "cores": "2"}}
    target = "/api/plans/" + before["id"]
    assert (await admin_client.put(target, json=update, headers=match(before))).status_code == 200
    saved = (await group(admin_client))["plans"][0]
    assert saved["name"] == plan_name and saved["values"]["cores"] == "2"
    assert (
        await admin_client.put(target, json={**update, "name": " Basic 2 "}, headers=match(saved))
    ).status_code == 200
    assert (await group(admin_client))["plans"][0]["name"] == "Basic 2"


async def test_plan_editor_cannot_save_after_its_type_is_renamed(admin_client, created):
    url = "/api/types/" + created["id"]
    assert (
        await admin_client.post(url + "/plans", json=PLAN, headers=match(created))
    ).status_code == 201
    current = await group(admin_client)
    before = current["plans"][0]
    rename = {**TYPE, "name": "Monthly"}
    assert (await admin_client.put(url, json=rename, headers=match(current))).status_code == 200
    target = "/api/plans/" + before["id"]
    changed = {**PLAN, "values": {**VALUES, "Цена": "99.00"}}
    assert (await admin_client.put(target, json=changed, headers=match(before))).status_code == 412
    assert (await admin_client.delete(target, headers=match(before))).status_code == 412
    refreshed = (await group(admin_client))["plans"][0]
    assert refreshed["values"] == VALUES
    assert (
        await admin_client.put(target, json=changed, headers=match(refreshed))
    ).status_code == 200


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
    target = "/api/plans/" + newer["id"]
    collision = {**first, "name": "Конфликт", "published_at": original["published_at"]}
    assert (await admin_client.put(target, json=collision, headers=match(newer))).status_code == 409
    partial = {"name": "Не сохранять", "values": {"Сеть": True}}
    assert (await admin_client.put(target, json=partial, headers=match(newer))).status_code == 422
    assert await group(admin_client) == latest
    backdated = {**PLAN, "name": "Ранний", "published_at": "2025-05-01T00:00:00Z"}
    assert (await admin_client.put(target, json=backdated, headers=match(newer))).status_code == 200
    assert [p["id"] for p in (await group(admin_client))["plans"]] == [older["id"], newer["id"]]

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
    assert [len(item["plans"]) for item in groups] == [2, 1]
    assert groups[1]["plans"][0]["values"] == {}


async def test_competing_edits_cannot_overwrite_newer_values(admin_client, created):
    url = "/api/types/" + created["id"]
    assert (await admin_client.put(url, json=TYPE)).status_code == 412
    assert (await admin_client.post(url + "/plans", json=PLAN)).status_code == 412
    assert (
        await admin_client.post(url + "/plans", json=PLAN, headers=match(created))
    ).status_code == 201
    plan = (await group(admin_client))["plans"][0]
    target = "/api/plans/" + plan["id"]
    assert (await admin_client.delete(target)).status_code == 412
    candidates = [{**PLAN, "name": name} for name in ("Раз", "Два")]
    responses = await asyncio.gather(
        *(admin_client.put(target, json=item, headers=match(plan)) for item in candidates)
    )
    statuses = [r.status_code for r in responses]
    assert sorted(statuses) == [200, 412]
    current = (await group(admin_client))["plans"][0]
    assert current["name"] == candidates[statuses.index(200)]["name"]
    assert (await admin_client.delete(target, headers=match(plan))).status_code == 412
    assert (
        await admin_client.delete("/api/plans/" + str(uuid4()), headers=match(current))
    ).status_code == 404
    assert (await admin_client.get("/api/tariffs")).json()["types"][0]["plans"] == [current]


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
    ).status_code == 412
    assert (await admin_client.delete(target, headers=match(latest))).status_code == 412
    assert (await group(admin_client))["plans"][1]["accounts"] == 1
