from decimal import Decimal

import pytest
from sqlalchemy import select

from throng_api.models import (
    PaymentAccount,
    PaymentAccountTariffPlan,
    TariffPlan,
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
async def created(client):
    response = await client.post("/api/types", json=TYPE)
    assert response.status_code == 201
    item = await group(client)
    assert item["id"] == response.json()["id"]
    return item


async def test_schema_and_value_validation(client, created):
    for fields in (
        FIELDS + [{"name": " Ядра ", "kind": "bool"}],
        [{"name": " ", "kind": "int"}],
        [{"name": "price", "kind": "float"}],
    ):
        result = await client.post("/api/types", json={"name": "Bad", "fields": fields})
        assert result.status_code == 422
    for values in (
        {},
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
        result = await client.post(
            f"/api/types/{created['id']}/plans",
            json={"name": "Bad", "values": values},
            headers=match(created),
        )
        assert result.status_code == 422
    assert await group(client) == created


async def test_optimistic_updates_and_precise_storage(intra, client, created):
    url = "/api/types/" + created["id"]
    updated = {**TYPE, "name": "Вычисления"}
    assert (await client.put(url, json=updated, headers=match(created))).status_code == 200
    assert (await client.put(url, json=TYPE, headers=match(created))).status_code == 412
    current = await group(client)
    assert current["name"] == "Вычисления"
    response = await client.post(url + "/plans", json=PLAN, headers=match(current))
    assert response.status_code == 201
    current = await group(client)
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
    assert (await client.delete(url, headers=match(current))).status_code == 409
    assert (
        await client.put(url, json={**TYPE, "fields": []}, headers=match(current))
    ).status_code == 409
    duplicate = {**PLAN, "published_at": plan["published_at"]}
    assert (
        await client.post(url + "/plans", json=duplicate, headers=match(current))
    ).status_code == 409
    plan_url = "/api/plans/" + plan["id"]
    changed = {**PLAN, "values": {**VALUES, "Ядра": "0", "Цена": "-2,43"}}
    assert (await client.put(plan_url, json=changed, headers=match(plan))).status_code == 200
    assert (await client.delete(plan_url, headers=match(plan))).status_code == 412
    item = (await group(client))["plans"][0]
    assert item["published_at"] == plan["published_at"]
    assert item["values"] == {"Ядра": "0", "Цена": "-2.43", "Сеть": False}
    assert (await client.delete(plan_url, headers=match(item))).status_code == 200
    assert (await client.delete(url, headers=match(await group(client)))).status_code == 200
    assert (await client.get("/api/tariffs")).json()["types"] == []


async def test_confirm_first_assignment_and_protect_used_plans(client, created, intra):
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
        assert (await client.post(url, json=payload, headers=match(created))).status_code == status
    assert (await group(client))["plans"] == []
    initial = {**PLAN, "confirm_accounts": 1}
    response = await client.post(url, json=initial, headers=match(created))
    assert response.status_code == 201
    current = await group(client)
    plan = current["plans"][0]
    assert plan["accounts"] == 1
    assert (
        await client.post(url, json={**PLAN, "name": "Другой"}, headers=match(current))
    ).status_code == 201
    newer, older = (await group(client))["plans"]
    assert newer["accounts"] == 0 and older == plan
    async with intra.state.db.write() as session:
        assert (await session.scalar(select(PaymentAccountTariffPlan.tariff_plan_id))) == plan["id"]
        session.add(
            UserTariffPlan(
                user_id=user.id, tariff_plan_id=newer["id"], tariff_plan_type_id=created["id"]
            )
        )
    newer, older = (await group(client))["plans"]
    assert newer["users"] == 1
    for item in (newer, older):
        url = "/api/plans/" + item["id"]
        assert (await client.delete(url, headers=match(item))).status_code == 409
        assert (await client.put(url, json=PLAN, headers=match(item))).status_code == 409
        change = {**PLAN, "name": "Изменённый", "confirm_change": True}
        assert (await client.put(url, json=change, headers=match(item))).status_code == 200
    async with intra.state.db.read() as session:
        assert (await session.get(PaymentAccount, account.id)).balance == 0
