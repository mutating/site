"""Immutable tariff data, publication cutoffs and independent assignment choices."""

import asyncio
import pickle
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from importlib import import_module
from unittest.mock import Mock
from uuid import UUID, uuid4

import anyio
import pytest
from alembic import command
from alembic.util import CommandError
from sqlalchemy import create_engine, delete, event, insert, literal, select, text, update
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.exc import (
    DBAPIError,
    IntegrityError,
    InvalidRequestError,
    SAWarning,
    StatementError,
)
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased, load_only, raiseload, selectinload

from throng_api.migrations.billing import BILLING_VERSION_SCHEMA
from throng_api.models import (
    Base,
    Company,
    Coordination,
    PaymentAccount,
    PaymentAccountTariffPlan,
    PaymentAccountTariffSelection,
    TariffFieldDocumentation,
    TariffPlan,
    TariffPlanType,
    User,
    UserTariffPlan,
    UserTariffSelection,
    check_selection_names,
)
from throng_api.tariff_variations import VariationEncodingError
from throng_api.tariffs import assign_registration_tariffs

pytestmark = pytest.mark.anyio
AT = datetime(2026, 10, 8, 12, tzinfo=UTC)
TICK = timedelta(microseconds=1)
MAGAZINE = 'Журнал "А"/Б 🗞\\'
EXTRA = "_sa_print"
FIELDS = [
    {"name": "id", "kind": "int"},
    {"name": "_sa_price", "kind": "decimal"},
    {"name": "ship", "kind": "bool"},
]
OPTIONS = [
    {"name": "Нет подписки", "key": "none"},
    {"name": "А", "key": "a"},
    {"name": "Б", "key": "b"},
]
FIXED = {
    "kind": "variation",
    "mode": "fixed",
    "fields": FIELDS,
    "options": OPTIONS,
    "default": "none",
}
FREE = {"kind": "variation", "mode": "free", "fields": FIELDS}
PRICE = Decimal("0.12345678901234567890123456789000")


def subscription():
    """Give both variations a key in common, plus scalar siblings of all kinds."""
    return TariffPlanType(
        name="Subscription",
        field_types={
            MAGAZINE: deepcopy(FIXED),
            EXTRA: deepcopy(FREE),
            "active": "bool",
            "n": "int",
            "fee": "decimal",
        },
    )


def edition(group, at=AT, default="none"):
    """Choose a plan-specific default and a different set of free options."""
    return TariffPlan(
        name="2026",
        plan_type=group,
        published_at=at,
        field_values={
            MAGAZINE: {
                "default": default,
                "options": [
                    {**o, "values": {"id": i, "_sa_price": Decimal(i), "ship": bool(i)}}
                    for o, i in zip(OPTIONS, (0, 23242, 7475), strict=True)
                ],
            },
            EXTRA: {
                "default": "none",
                "options": [
                    {**OPTIONS[0], "values": {"id": 0, "_sa_price": Decimal(0), "ship": False}},
                    {
                        "key": "post",
                        "name": "Почта",
                        "values": {"id": 9007199254740993, "_sa_price": PRICE, "ship": True},
                    },
                ],
            },
            "active": False,
            "n": 0,
            "fee": Decimal("0.00"),
        },
    )


async def assign_both(db, plan):
    """Give a user and a personal account independent choices for the same publication."""
    owner = User(email="test@example.org", first_name="A", last_name="B", password_hash="unused")
    async with db.write() as session:
        session.add(UserTariffPlan(user=owner, tariff_plan=plan))
        await session.flush()
        account = PaymentAccount(user_id=owner.id, created_at=AT)
        session.add(account)
    return owner, account


def assignment_cases(owner, account):
    """Apply the same selection invariants to both independently keyed assignment tables."""
    return (
        (UserTariffPlan, UserTariffSelection, {"user_id": owner.id}),
        (
            PaymentAccountTariffPlan,
            PaymentAccountTariffSelection,
            {"payment_account_id": account.id},
        ),
    )


def test_postgres_option_comparison_preserves_the_json_column():
    """Compare projected JSON as jsonb while leaving a read of the full tariff unconverted."""
    dialect = postgresql.dialect()
    column = TariffPlan.field_values
    key = column[MAGAZINE, "options", 0, "key"]
    rendered = str(select(key).where(key == "001").compile(dialect=dialect)).lower()
    # Compare the extracted key and its bound value using PostgreSQL's comparable JSON type.
    assert rendered.split("where")[1].count("::jsonb") == 2
    assert "::jsonb" not in str(select(column).compile(dialect=dialect)).lower()


def test_postgres_choice_names_must_round_trip_as_a_set():
    """Database key order is immaterial, but a substituted character would lose the selection."""
    group = subscription()
    connection = Mock(dialect=postgresql.dialect())
    connection.scalars.return_value = list(reversed(group.field_types))
    check_selection_names(None, connection, group)
    connection.scalars.return_value = [key.replace("🗞", "?") for key in group.field_types]
    with pytest.raises(VariationEncodingError):
        check_selection_names(None, connection, group)


def test_sqlite_json_paths_distinguish_keys_and_array_indexes():
    """SQLite must read punctuation literally and keep numeric keys distinct from indexes."""
    plan = edition(subscription())
    fields = {**plan.field_values, "0": 42, "Папка\\": 7}
    values = literal(fields, type_=TariffPlan.field_values.type)
    options = values[MAGAZINE]["options"]
    with create_engine("sqlite://").connect() as connection:
        assert connection.scalar(select(values["0"])) == 42
        assert connection.scalar(select(values["Папка\\"])) == 7
        assert connection.scalar(select(options[1]["key"].as_string())) == "a"
        assert connection.scalar(select(options[0]["values"]["ship"])) is False
        assert connection.scalar(select(values["missing"])) is None


@pytest.mark.parametrize("title", ['Подписка на "А"', "A\\B", r'Литерал \u0022 и "\u005c"'])
def test_sqlite_option_name_filter_uses_stored_json_escaping(title):
    """A quoted name must match the same JSON path in both SELECT and WHERE."""
    group = subscription()
    plan = edition(group)
    group.field_types[MAGAZINE]["options"][0]["name"] = title
    plan.field_values[MAGAZINE]["options"][0]["name"] = title
    with create_engine("sqlite://").connect() as connection:
        for data, column in (
            (group.field_types, TariffPlanType.field_types),
            (plan.field_values, TariffPlan.field_values),
        ):
            name = literal(data, type_=column.type)[MAGAZINE, "options", 0, "name"]
            assert connection.scalar(select(name)) == title
            assert connection.scalar(select(name).where(name == title)) == title


def test_sqlite_explicit_scalar_conversions_keep_sql_types():
    """Old scalar filters and nested prices need SQL casts even when stored as JSON text."""
    fields = edition(subscription()).field_values
    fields["fee"] = Decimal("1.23")
    values = literal(fields, type_=TariffPlan.field_values.type)
    with create_engine("sqlite://").connect() as connection:
        fee = values["fee"]
        assert connection.scalar(select(fee.as_numeric(5, 2))) == Decimal("1.23")
        assert connection.scalar(select(fee.as_float()).where(fee.as_float() < 2)) == 1.23
        assert connection.scalar(select(values["n"].as_string())) == "0"
        cost = values[MAGAZINE, "options", 1, "values", "_sa_price"]
        assert connection.scalar(select(cost.as_numeric(5, 2))) == Decimal("23242")


def test_sqlite_option_comparisons_preserve_nested_json_types():
    """JSON filters on the full option, its fields and its boolean flags must agree with SELECT."""
    fields = edition(subscription()).field_values
    values = literal(fields, type_=TariffPlan.field_values.type)
    variation = fields[MAGAZINE]
    options = variation["options"]
    with create_engine("sqlite://").connect() as connection:
        for path, expected in (
            ((), variation),
            (("options",), options),
            (("options", 1), options[1]),
            (("options", 1, "values"), options[1]["values"]),
            (("options", 1, "values", "ship"), True),
            (("options", 0, "values", "ship"), False),
        ):
            expr = values[(MAGAZINE, *path)]
            assert connection.scalar(select(expr).where(expr == expected)) == expected
            assert connection.scalar(select(expr.in_([expected])))
            assert not connection.scalar(select(expr != expected))
        assert not connection.scalar(select(values[MAGAZINE, "options", 0, "values", "ship"] == 0))


async def test_option_projections_preserve_text_and_decimals(migration_database):
    """Projecting and filtering by the same JSON path must preserve keys, scalar types and prices."""
    db = migration_database
    plan = edition(subscription())
    extra = plan.field_values[EXTRA]
    extra["options"][1].update(key="001", name="0003")
    extra["options"][1]["values"]["id"] = 2**64 - 1
    extra["default"] = "001"
    async with db.write() as session:
        session.add(plan)
    async with db.read() as session:
        variation = TariffPlan.field_values[EXTRA]
        assert (
            await session.scalar(select(TariffPlan.field_values[MAGAZINE]))
            == plan.field_values[MAGAZINE]
        )
        options = variation["options"]
        option = options[1]
        assert await session.scalar(select(variation["default"])) == "001"
        # Object member order is not semantic. The array of options is ordered.
        reordered = {
            "options": [
                {
                    "values": dict(reversed(item["values"].items())),
                    "key": item["key"],
                    "name": item["name"],
                }
                for item in extra["options"]
            ],
            "default": "001",
        }
        assert reordered == extra
        assert await session.scalar(select(variation == reordered))
        assert await session.scalar(select(option.in_([reordered["options"][1]])))
        assert not await session.scalar(select(options == reordered["options"][::-1]))
        schema = TariffPlanType.field_types[MAGAZINE]
        assert await session.scalar(select(schema == dict(reversed(FIXED.items()))))
        for expr, expected in (
            (option["key"], "001"),
            (option["values"]["ship"], True),
            (option["values"]["_sa_price"], PRICE),
            (options, extra["options"]),
            (variation, extra),
            (TariffPlanType.field_types[MAGAZINE, "options", 1, "name"], "А"),
        ):
            assert await session.scalar(select(expr).where(expr == expected)) == expected
            assert await session.scalar(select(expr.in_([expected])))
            assert not await session.scalar(select(expr != expected))
        assert await session.scalar(select(options)) == extra["options"]
        assert await session.scalar(select(options[0]["key"])) == "none"
        assert await session.scalar(select(option)) == extra["options"][1]
        assert await session.scalar(select(option["name"])) == "0003"
        assert await session.scalar(select(option["values"])) == extra["options"][1]["values"]
        assert await session.scalar(select(option["values"]["_sa_price"])) == PRICE
        assert await session.scalar(select(option["values"]["ship"])) is True
        assert await session.scalar(select(option["values"]["id"])) == 2**64 - 1
        # SQLite converts large numbers to a float when extracting a SQL scalar.
        as_text = option["values"]["id"].as_string()
        expected = str(2**64 - 1)
        assert await session.scalar(select(as_text).where(as_text == expected)) == expected
        path = (EXTRA, "options", 1, "key")
        assert await session.scalar(select(TariffPlan.field_values[path])) == "001"


async def test_registration_cutoff_and_user_choice(client, app, clock, user):
    """Do not backfill older users. Include the latest publication exactly at registration."""
    async with app.state.db.write() as session:
        group = subscription()
        current = edition(group, clock.now, "a")
        previous = edition(group, clock.now - TICK)
        scalar = TariffPlan(
            name="Scalar",
            plan_type=TariffPlanType(name="Storage", field_types={}),
            field_values={},
            published_at=clock.now,
        )
        session.add_all(
            [
                previous,
                current,
                edition(group, clock.now + TICK, "b"),
                edition(subscription(), clock.now + TICK),
                scalar,
            ]
        )
    assert (await client.get("/v1/tariffs", headers=user["headers"])).json() == []
    login = {"email": "new@example.com", "password": "a long enough password"}
    result = await client.post("/v1/users", json=login)
    assert result.status_code == 201, result.text
    token = (await client.post("/v1/auth/login", json=login)).json()
    client.headers["Authorization"] = "Bearer " + token["access_token"]
    response = await client.get("/v1/tariffs")
    assert response.status_code == 200, response.text
    plans = {p["id"]: p for p in response.json()}
    assert plans.keys() == {current.id, scalar.id}
    assert plans[scalar.id]["selections"] == {}
    plan = plans[current.id]
    assert plan["selections"] == {MAGAZINE: "a", EXTRA: "none"}
    assert plan["fields"][0] == {"name": MAGAZINE, **FIXED}
    assert plan["values"][EXTRA]["options"][1]["values"] == {
        "id": "9007199254740993",
        "_sa_price": str(PRICE),
        "ship": True,
    }
    assert plan["values"][MAGAZINE]["default"] == "a"
    assert plan["values"]["active"] is False
    assert plan["values"]["fee"] == "0.00"

    path = f"/v1/tariffs/{current.id}/selection"
    choice = {"variation": MAGAZINE, "option_key": "b"}
    assert (await client.put(path.replace(current.id, previous.id), json=choice)).status_code == 404
    assert (await client.put(path, headers=user["headers"], json=choice)).status_code == 404
    for invalid in (
        {"variation": "active", "option_key": "a"},
        {"variation": "missing", "option_key": "a"},
        {"variation": EXTRA, "option_key": "a"},
        {**choice, "option_key": ["a", "b"]},
        {**choice, "option_key": "B"},
        {**choice, "user_id": user["id"]},
    ):
        assert (await client.put(path, json=invalid)).status_code == 422
    clock.now += timedelta(seconds=1)
    for data in (choice, choice, {"variation": EXTRA, "option_key": "post"}):
        changed = await client.put(path, json=data)
        assert changed.status_code == 200, changed.text
        assert changed.json() == data
    updated = next(p for p in (await client.get("/v1/tariffs")).json() if p["id"] == current.id)
    assert updated == {**plan, "selections": {MAGAZINE: "b", EXTRA: "post"}}
    async with app.state.db.read() as session:
        assert len((await session.scalars(select(UserTariffSelection))).all()) == 2
        stored = await session.get(TariffPlan, current.id)
        assert stored.field_values == current.field_values
        # Each selection must resolve its variation by the stored name, including quotes.
        name = UserTariffSelection.variation
        indexed = await session.execute(
            select(name, TariffPlanType.field_types[name], TariffPlan.field_values[name])
            .select_from(UserTariffSelection)
            .join(TariffPlanType, TariffPlanType.id == UserTariffSelection.tariff_plan_type_id)
            .join(TariffPlan, TariffPlan.tariff_plan_type_id == TariffPlanType.id)
            .where(TariffPlan.id == current.id)
        )
        assert {key: (definition, value) for key, definition, value in indexed} == {
            key: (group.field_types[key], current.field_values[key]) for key in (MAGAZINE, EXTRA)
        }
        assert (
            stored.field_values[EXTRA]["options"][1]["values"]["_sa_price"].as_tuple()
            == PRICE.as_tuple()
        )


async def test_stored_names_do_not_depend_on_reader_unicode_version(app, user, api, monkeypatch):
    """A platform reader must serve names accepted by an Intra process with newer Unicode."""
    plan = edition(subscription())
    async with app.state.db.write() as session:
        session.add(UserTariffPlan(user_id=user["id"], tariff_plan=plan))
    # Simulate a reader unable to classify the characters accepted at publication.
    monkeypatch.setattr("throng_api.tariff_variations.has_text", lambda _: False)
    response = await api.get("/v1/tariffs")
    assert response.status_code == 200, response.text
    (saved,) = response.json()
    assert saved["fields"][0]["options"] == OPTIONS
    assert saved["values"][EXTRA]["options"][1]["name"] == "Почта"


async def test_owner_scoping_and_automatic_selections(
    app, api, client, other_api, user, company, membership, access_token
):
    """Seed both account creation paths, forbid other users, ordinary members and tokens."""
    async with app.state.db.write() as session:
        early = PaymentAccount(user_id=user["id"], created_at=AT - TICK)
        session.add(early)
        await session.flush()
        first = edition(subscription(), AT, "b")
        session.add(first)
        await session.flush()
        second = edition(first.plan_type, AT + TICK, "a")
        session.add(second)
        await session.flush()
        org = PaymentAccount(company_id=company["id"], created_at=AT + TICK)
        session.add_all([org, UserTariffPlan(user_id=user["id"], tariff_plan=first)])
    accounts = await api.get("/v1/payment-accounts")
    assert accounts.status_code == 200, accounts.text
    assert {a["id"]: a["company_id"] for a in accounts.json()} == {
        early.id: None,
        org.id: company["id"],
    }
    assert (await other_api.get("/v1/payment-accounts")).json() == []
    assert (await client.get("/v1/tariffs")).status_code == 401
    headers = {"Authorization": "Bearer " + access_token["token"]}
    assert (await client.get("/v1/tariffs", headers=headers)).status_code == 403
    data = {"variation": MAGAZINE, "option_key": "none"}
    for account, plan, default in [(early, first, "b"), (org, second, "a")]:
        params = {"payment_account_id": account.id}
        path = f"/v1/tariffs/{plan.id}/selection"
        assert (await other_api.get("/v1/tariffs", params=params)).status_code == 404
        assert (await other_api.put(path, params=params, json=data)).status_code == 404
        assert (await api.put(path, params=params, json=data, headers=headers)).status_code == 403
        (before,) = (await api.get("/v1/tariffs", params=params)).json()
        assert before["id"] == plan.id
        assert before["selections"] == {MAGAZINE: default, EXTRA: "none"}
        assert (await api.put(path, params=params, json=data)).status_code == 200
        (after,) = (await api.get("/v1/tariffs", params=params)).json()
        assert after == {**before, "selections": {MAGAZINE: "none", EXTRA: "none"}}
    member_path = f"/v1/memberships/{membership['id']}"
    grant = await api.patch(member_path, json={"permissions": ["company.manage"]})
    assert grant.status_code == 200, grant.text
    assert (await other_api.get("/v1/payment-accounts")).json() == [
        {"id": org.id, "company_id": company["id"]}
    ]
    path = f"/v1/tariffs/{second.id}/selection"
    params = {"payment_account_id": org.id}
    assert (
        await other_api.put(path, params=params, json={**data, "option_key": "a"})
    ).status_code == 200
    assert (await api.patch(member_path, json={"permissions": []})).status_code == 200
    assert (await other_api.get("/v1/payment-accounts")).json() == []
    assert (await other_api.put(path, params=params, json=data)).status_code == 404
    assert (await api.get("/v1/tariffs")).json()[0]["selections"][MAGAZINE] == "b"
    assert (
        await api.get("/v1/tariffs", params={"payment_account_id": str(uuid4())})
    ).status_code == 404
    async with app.state.db.write() as session:
        await session.execute(delete(PaymentAccount).where(PaymentAccount.id == early.id))
        await session.execute(delete(UserTariffPlan))
    async with app.state.db.read() as session:
        assert (
            await session.scalars(select(PaymentAccountTariffSelection.payment_account_id))
        ).all() == [org.id, org.id]
        assert not (await session.scalars(select(UserTariffSelection))).all()


async def test_same_keys_are_isolated_by_owner_type_and_publication(
    app, api, other_api, user, other_user
):
    """Share names and keys across two types, two readers and two accounts of one reader."""
    async with app.state.db.write() as session:
        first = edition(subscription(), AT, "a")
        parallel = edition(subscription(), AT, "b")
        session.add_all([first, parallel])
        await session.flush()
        second = edition(first.plan_type, AT + TICK, "none")
        second.field_values[EXTRA]["options"][1].update(key="pickup", name="Самовывоз")
        second.field_values[EXTRA]["default"] = "pickup"
        session.add(second)
        await session.flush()
        early = PaymentAccount(user_id=user["id"], created_at=AT, balance=Decimal("4.50"))
        late = PaymentAccount(user_id=user["id"], created_at=AT + TICK)
        session.add_all([early, late])
        session.add_all(
            UserTariffPlan(user_id=owner["id"], tariff_plan=plan)
            for owner in (user, other_user)
            for plan in (first, parallel)
        )

    async def choices(client, account=None):
        params = {"payment_account_id": account.id} if account else {}
        response = await client.get("/v1/tariffs", params=params)
        assert response.status_code == 200, response.text
        return {row["id"]: row["selections"] for row in response.json()}

    common = {parallel.id: {MAGAZINE: "b", EXTRA: "none"}}
    original = {**common, first.id: {MAGAZINE: "a", EXTRA: "none"}}
    latest = {**common, second.id: {MAGAZINE: "none", EXTRA: "pickup"}}
    assert await choices(api) == await choices(other_api) == await choices(api, early) == original
    assert await choices(api, late) == latest
    path = f"/v1/tariffs/{first.id}/selection"
    newer = f"/v1/tariffs/{second.id}/selection"
    post = {"variation": EXTRA, "option_key": "post"}
    pickup = {**post, "option_key": "pickup"}
    params = {"payment_account_id": late.id}
    assert (await api.put(path, params=params, json=post)).status_code == 404
    assert (await api.put(newer, params=params, json=post)).status_code == 422
    assert (await api.put(path, json=pickup)).status_code == 422
    assert (await api.put(path, json=post)).status_code == 200
    clear = {"variation": MAGAZINE, "option_key": "none"}
    assert (
        await api.put(path, json=clear, params={"payment_account_id": early.id})
    ).status_code == 200
    assert await choices(api) == {**common, first.id: {MAGAZINE: "a", EXTRA: "post"}}
    assert await choices(api, early) == {**common, first.id: {MAGAZINE: "none", EXTRA: "none"}}
    assert await choices(api, late) == latest
    assert await choices(other_api) == original
    async with app.state.db.read() as session:
        assert (await session.get(PaymentAccount, early.id)).balance == Decimal("4.50")


async def test_concurrent_choices_keep_one_row_and_can_return_to_default(app, api, user):
    """Resolve competing changes without duplicating or losing either variation."""
    async with app.state.db.write() as session:
        plan = edition(subscription())
        session.add(UserTariffPlan(user_id=user["id"], tariff_plan=plan))
    path = f"/v1/tariffs/{plan.id}/selection"
    options = [{"variation": MAGAZINE, "option_key": key} for key in ("a", "b")]
    results = await asyncio.gather(*(api.put(path, json=data) for data in options))
    assert [r.status_code for r in results] == [200, 200]
    assert [r.json() for r in results] == options
    async with app.state.db.read() as session:
        stored = (await session.scalars(select(UserTariffSelection))).all()
        assert len(stored) == 2
        selections = {row.variation: row.option_key for row in stored}
        assert selections[MAGAZINE] in {"a", "b"}
        assert selections[EXTRA] == "none"
    (actual,) = (await api.get("/v1/tariffs")).json()
    assert actual["selections"] == selections
    default = actual["values"][MAGAZINE]["default"]
    assert default == "none"
    reset = {"variation": MAGAZINE, "option_key": default}
    assert (await api.put(path, json=reset)).status_code == 200
    (after,) = (await api.get("/v1/tariffs")).json()
    assert after == {**actual, "selections": {MAGAZINE: "none", EXTRA: "none"}}


async def test_failed_registration_rolls_back_all_generated_choices(app, client, clock):
    """Fail after the database has assigned both plans, then retry the same registration."""
    async with app.state.db.write() as session:
        first = edition(subscription(), clock.now, "a")
        second = edition(subscription(), clock.now, "b")
        session.add_all([first, second])
    login = {"email": "retry@example.org", "password": "a sufficient test password"}

    def fail_after_assignment(connection, cursor, statement, parameters, context, executemany):
        if statement.startswith("INSERT INTO user_tariff_plans"):
            raise RuntimeError("registration interrupted after tariff assignment")

    engine = app.state.db.engine.sync_engine
    event.listen(engine, "after_cursor_execute", fail_after_assignment)
    try:
        assert (await client.post("/v1/users", json=login)).status_code == 500
    finally:
        event.remove(engine, "after_cursor_execute", fail_after_assignment)
    async with app.state.db.read() as session:
        assert await session.scalar(select(User.id).where(User.email == login["email"])) is None
        assert await session.scalar(select(UserTariffPlan)) is None
        assert await session.scalar(select(UserTariffSelection)) is None
    response = await client.post("/v1/users", json=login)
    assert response.status_code == 201, response.text
    async with app.state.db.read() as session:
        rows = (await session.scalars(select(UserTariffSelection))).all()
        assert len(rows) == 4
        assert {(r.user_id, r.tariff_plan_type_id, r.variation, r.option_key) for r in rows} == {
            (response.json()["id"], plan.tariff_plan_type_id, name, key)
            for plan, default in ((first, "a"), (second, "b"))
            for name, key in ((MAGAZINE, default), (EXTRA, "none"))
        }


async def test_integrity_and_rollback(migration_database):
    """Protect both immutable entities and keep exactly one valid choice per variation."""
    db = migration_database
    owner = User(email="test@example.com", first_name="A", last_name="B", password_hash="unused")
    group = subscription()
    first, second = edition(group), edition(group, AT + TICK)
    async with db.write() as session:
        session.add_all([owner, first, second])
        await session.flush()
        account = PaymentAccount(user_id=owner.id, created_at=AT)
        session.add(account)
    for stmt in (
        update(TariffPlan.__table__).values(name="Changed"),
        update(TariffPlanType.__table__).values(field_types={}),
        insert(PaymentAccountTariffSelection).values(
            payment_account_id=account.id,
            tariff_plan_type_id=group.id,
            variation="missing",
            option_key="none",
        ),
        update(PaymentAccountTariffSelection).values(option_key="invalid"),
        delete(PaymentAccountTariffSelection),
        update(PaymentAccountTariffPlan).values(tariff_plan_id=second.id),
    ):
        with pytest.raises(IntegrityError):
            async with db.write() as session:
                await session.execute(stmt)
    async with db.write() as session:
        with pytest.raises(RuntimeError, match="cancel"):
            async with session.begin_nested():
                session.add(UserTariffPlan(user_id=owner.id, tariff_plan=first))
                await session.flush()
                assert len((await session.scalars(select(UserTariffSelection))).all()) == 2
                raise RuntimeError("cancel")
        assert not (await session.scalars(select(UserTariffSelection))).all()
        session.add(UserTariffPlan(user_id=owner.id, tariff_plan=first))
    async with db.write() as session:
        await session.delete(await session.get(PaymentAccount, account.id))
        await session.delete(await session.get(User, owner.id))
    async with db.read() as session:
        assert not (await session.scalars(select(UserTariffSelection))).all()
        assert not (await session.scalars(select(PaymentAccountTariffSelection))).all()


async def test_sql_guards_preserve_choices_for_both_assignment_kinds(migration_database):
    """Even direct writes cannot duplicate, remove, rename or transplant selections."""
    db = migration_database
    owner = User(email="owner@example.org", first_name="A", last_name="B", password_hash="unused")
    first = edition(subscription(), AT, "b")
    second = edition(first.plan_type, AT + TICK, "a")
    async with db.write() as session:
        session.add_all([owner, first, second])
        await session.flush()
        account = PaymentAccount(user_id=owner.id, created_at=AT)
        session.add_all([account, UserTariffPlan(user_id=owner.id, tariff_plan=first)])

    # Even a valid alternative default must not change an existing type or plan.
    with pytest.raises(IntegrityError):
        async with db.write() as session:
            group = await session.get(TariffPlanType, first.tariff_plan_type_id)
            group.field_types[MAGAZINE] = {**group.field_types[MAGAZINE], "default": "a"}
    with pytest.raises(IntegrityError):
        async with db.write() as session:
            plan = await session.get(TariffPlan, first.id)
            plan.field_values[MAGAZINE] = {**plan.field_values[MAGAZINE], "default": "a"}
    async with db.read() as session:
        stored = await session.get(TariffPlan, first.id)
        assert stored.plan_type.field_types[MAGAZINE]["default"] == "none"
        assert stored.field_values[MAGAZINE]["default"] == "b"

    if db.engine.dialect.name == "sqlite":
        # REPLACE is a delete/insert pair in SQLite and does not fire UPDATE triggers.
        for row, attr in ((first.plan_type, "field_types"), (first, "field_values")):
            table = row.__table__
            values = {column.name: getattr(row, column.name) for column in table.columns}
            values[attr] = {**values[attr], MAGAZINE: {**values[attr][MAGAZINE], "default": "a"}}
            with pytest.raises(IntegrityError, match="immutable"):
                async with db.engine.begin() as connection:
                    await connection.execute(insert(table).prefix_with("OR REPLACE").values(values))

    for link, choice, owner_key in assignment_cases(owner, account):
        target = update(choice).where(choice.variation == MAGAZINE)
        duplicate = insert(choice).values(
            **owner_key,
            tariff_plan_type_id=first.tariff_plan_type_id,
            variation=MAGAZINE,
            option_key="a",
        )
        for stmt in (
            duplicate,
            target.values(variation="active"),
            target.values(option_key="post"),
            delete(choice).where(choice.variation == MAGAZINE),
            update(link).values(tariff_plan_id=second.id),
        ):
            with pytest.raises(IntegrityError):
                async with db.write() as session:
                    await session.execute(stmt)
        async with db.read() as session:
            assert await session.scalar(select(link.tariff_plan_id)) == first.id
            rows = (await session.execute(select(choice.variation, choice.option_key))).all()
            assert sorted(rows) == sorted([(MAGAZINE, "b"), (EXTRA, "none")])


@pytest.mark.parametrize("variations", [False, True])
@pytest.mark.parametrize("metadata", [False, True])
async def test_skipping_duplicate_import_keeps_the_original_publication(
    migration_database, variations, metadata
):
    """A retry skips duplicate terms even before the coordination row has been initialized."""
    db = migration_database
    if metadata:
        async with db.engine.begin() as connection:
            await connection.run_sync(Base.metadata.drop_all)
            await connection.run_sync(Base.metadata.create_all)
    if variations:
        plan = edition(subscription())
    else:
        group = TariffPlanType(name="Legacy", field_types={"rate": "decimal"})
        plan = TariffPlan(
            name="Basic", plan_type=group, field_values={"rate": Decimal("1.00")}, published_at=AT
        )
    async with db.sessions.begin() if metadata else db.write() as session:
        session.add(plan)
    dialect = sqlite if db.engine.dialect.name == "sqlite" else postgresql
    async with db.engine.begin() as connection:
        revision = await connection.scalar(select(Coordination.revision))
        for row in (plan.plan_type, plan):
            table = row.__table__
            fields = {
                c.name: getattr(row, c.name)
                for c in table.columns
                if c.name not in ("created_at", "published_at")
            }
            retry = (
                dialect.insert(table).values(fields).on_conflict_do_nothing(index_elements=["id"])
            )
            assert (await connection.execute(retry)).rowcount == 0
        assert await connection.scalar(select(TariffPlan.published_at)) == AT
        assert await connection.scalar(select(Coordination.revision)) == revision


async def test_sqlite_replace_does_not_republish_variations(migration_database):
    """Even identical replacements can delete type docs or repeat the first-plan fan-out."""
    db = migration_database
    if db.engine.dialect.name != "sqlite":
        pytest.skip("SQLite REPLACE semantics")
    plan = edition(subscription())
    owner = User(email="test@example.org", first_name="A", last_name="B", password_hash="unused")
    document = TariffFieldDocumentation(
        plan_type=plan.plan_type, field_name=MAGAZINE, language_code="en", comment="Magazine"
    )
    async with db.write() as session:
        session.add_all([plan, owner, document])
        await session.flush()
        # Created after publication but with an earlier effective date, so there is no assignment.
        session.add(PaymentAccount(user_id=owner.id, created_at=AT - TICK))
    async with db.engine.begin() as connection:
        revision = await connection.scalar(select(Coordination.revision))
        for row in (plan.plan_type, plan):
            table = row.__table__
            fields = {column.name: getattr(row, column.name) for column in table.columns}
            attempts = [{}, {"created_at": row.created_at + TICK}]
            if row is plan:
                # A new UUID can still collide on the type and publication time.
                attempts.append({"id": str(uuid4())})
            for overrides in attempts:
                with pytest.raises(IntegrityError, match="immutable"):
                    await connection.execute(
                        insert(table).prefix_with("OR REPLACE").values({**fields, **overrides})
                    )
                # ABORT must undo the whole statement even when the transaction continues.
                assert await connection.scalar(select(Coordination.revision)) == revision
    async with db.read() as session:
        assert await session.get(TariffFieldDocumentation, document.id)
        assert await session.scalar(select(PaymentAccountTariffPlan)) is None
        assert await session.scalar(select(PaymentAccountTariffSelection)) is None


@pytest.mark.parametrize(
    "representation", [UUID, lambda value: UUID(value).hex], ids=["uuid", "hex"]
)
async def test_selection_merge_uses_one_identity_per_owner(migration_database, representation):
    """A merge using equivalent UUIDs must not create a stale copy that loses the final choice."""
    db = migration_database
    plan = edition(subscription())
    owner, account = await assign_both(db, plan)
    for parent, choice, owner_key in assignment_cases(owner, account):
        key = (*owner_key.values(), plan.tariff_plan_type_id, MAGAZINE)
        incoming = choice(
            **{k: representation(v) for k, v in owner_key.items()},
            tariff_plan_type_id=representation(plan.tariff_plan_type_id),
            variation=MAGAZINE,
            option_key="a",
        )
        async with db.write() as session:
            merged = await session.merge(incoming)
            await session.flush()
            current = await session.get(choice, key)
            current.option_key = "b"
            await session.flush()
            merged.option_key = "a"
        async with db.read() as session:
            assert (await session.get(choice, key)).option_key == "a"
            assert current is merged
        async with db.write() as session:
            cached = await session.merge(incoming)
            await session.flush()
            await session.delete(await session.get(parent, key[:2]))
            await session.flush()
            lookup = (representation(key[0]), representation(key[1]), MAGAZINE)
            assert await session.get(choice, lookup) is None
            assert cached not in session


@pytest.mark.parametrize("writing, reading", [(None, "alias"), ("alias", None)])
async def test_flushed_choice_reloads_other_identity_tokens(migration_database, writing, reading):
    """Switching back via a second copy must write the old key, including after a retry."""
    db = migration_database
    plan = edition(subscription())
    owner, account = await assign_both(db, plan)
    for _, choice, owner_key in assignment_cases(owner, account):
        key = (*owner_key.values(), plan.tariff_plan_type_id, MAGAZINE)
        async with db.write() as session:
            saved = await session.get(choice, key, identity_token=reading)
            attempt = await session.begin_nested()
            # SQLAlchemy may release the writer as soon as the flush completes.
            (await session.get(choice, key, identity_token=writing)).option_key = "a"
            await session.flush()
            assert await session.get(choice, key, identity_token=reading) is saved
            assert saved.option_key == "a"
            await attempt.rollback()
            assert (await session.get(choice, key, identity_token=reading)).option_key == "none"
            (await session.get(choice, key, identity_token=writing)).option_key = "a"
            await session.flush()
            (await session.get(choice, key, identity_token=reading)).option_key = "none"
        async with db.read() as session:
            assert (await session.get(choice, key)).option_key == "none"


async def test_bulk_choices_use_the_routed_connection(migration_database):
    """Reconcile a cached choice in a session that routes models without a default engine."""
    db = migration_database
    plan = edition(subscription())
    owner, account = await assign_both(db, plan)
    for _, choice, owner_key in assignment_cases(owner, account):
        key = (*owner_key.values(), plan.tariff_plan_type_id, MAGAZINE)
        async with AsyncSession(binds={Base: db.engine}) as session, session.begin():
            cached = await session.get(choice, key)
            assert cached.option_key == "none"
            await session.execute(
                update(choice).where(choice.variation == MAGAZINE).values(option_key="a")
            )
            assert (await session.get(choice, key)).option_key == "a"
        async with db.read() as session:
            assert (await session.get(choice, key)).option_key == "a"


async def test_numeric_option_keys_require_text(migration_database):
    """A boolean must never silently select the valid string key '1' in a SQLite TEXT column."""
    db = migration_database
    plan = edition(subscription())
    plan.field_values[EXTRA]["options"][1]["key"] = "1"
    owner, account = await assign_both(db, plan)
    for _, choice, owner_key in assignment_cases(owner, account):
        key = (*owner_key.values(), plan.tariff_plan_type_id, EXTRA)
        for invalid in (True, 1):
            with pytest.raises(StatementError, match="must be text"):
                async with db.write() as session:
                    (await session.get(choice, key)).option_key = invalid
        async with db.write() as session:
            row = await session.get(choice, key)
            assert row.option_key == "none"
            row.option_key = "1"
        async with db.read() as session:
            assert (await session.get(choice, key)).option_key == "1"


async def test_cannot_move_a_choice_out_of_an_existing_assignment(migration_database):
    """Replacing another owner's row would leave the original assignment without a choice."""
    db = migration_database
    plan = edition(subscription())
    users = [
        User(email=email, first_name="A", last_name="B", password_hash="unused")
        for email in ("first@example.org", "second@example.org")
    ]
    async with db.write() as session:
        session.add_all([UserTariffPlan(user=user, tariff_plan=plan) for user in users])
        await session.flush()
        accounts = [PaymentAccount(user_id=user.id, created_at=AT) for user in users]
        session.add_all(accounts)

    for model, column, (source, target) in (
        (UserTariffSelection, UserTariffSelection.user_id, users),
        (PaymentAccountTariffSelection, PaymentAccountTariffSelection.payment_account_id, accounts),
    ):
        statement = (
            update(model)
            # On SQLite a uniqueness conflict alone cannot prevent a replacement.
            .prefix_with("OR REPLACE", dialect="sqlite")
            .where(column == source.id, model.variation == MAGAZINE)
            .values({column: target.id})
        )
        with pytest.raises(IntegrityError, match="Invalid tariff selection"):
            async with db.write() as session:
                await session.execute(statement)
        async with db.read() as session:
            ids = await session.scalars(select(column).where(model.variation == MAGAZINE))
            assert set(ids) == {source.id, target.id}


async def test_postgres_selection_locks_and_joint_reload(migration_database):
    """Serialize choices with billing writes and permit a reload only with the parent links."""
    db = migration_database
    if db.engine.dialect.name != "postgresql":
        pytest.skip("PostgreSQL statement locks and TRUNCATE")
    plan = edition(subscription())
    owner, account = await assign_both(db, plan)

    for parent, choice, owner_key in assignment_cases(owner, account):
        key = (*owner_key.values(), plan.tariff_plan_type_id, MAGAZINE)
        # A plain ORM session does not pre-lock coordination like db.write().
        async with db.sessions.begin() as writer:
            (await writer.get(choice, key)).option_key = "a"
            await writer.flush()
            with pytest.raises(DBAPIError) as busy:
                async with db.engine.begin() as other:
                    await other.exec_driver_sql(
                        "SELECT id FROM coordination WHERE id = 1 FOR UPDATE NOWAIT"
                    )
            assert busy.value.orig.sqlstate == "55P03"
        with pytest.raises(IntegrityError, match="Tariff selection required"):
            async with db.engine.begin() as loader:
                await loader.exec_driver_sql(f"TRUNCATE {choice.__tablename__}")
        async with db.read() as session:
            assert (await session.get(choice, key)).option_key == "a"
        async with db.engine.begin() as loader:
            await loader.exec_driver_sql(f"TRUNCATE {parent.__tablename__}, {choice.__tablename__}")


@pytest.mark.parametrize("dialect", [postgresql.dialect(), sqlite.dialect()])
def test_downgrade_locks_the_target_catalogue_before_checking_it(monkeypatch, dialect):
    """Prevent a concurrent publication between the compatibility check and removal of choices."""
    migration = import_module("throng_api.migrations.versions.0044_tariff_variations")
    operations = Mock()
    monkeypatch.setattr(migration, "op", operations)
    operations.get_context.return_value = Mock(
        version_table="alembic_version", version_table_schema=None
    )
    connection = operations.get_bind.return_value
    connection.dialect = dialect
    connection.info = {BILLING_VERSION_SCHEMA: ('Billing "now"', 42)}
    connection.exec_driver_sql.return_value.first.return_value = (1,)
    with pytest.raises(CommandError, match="variations"):
        migration.downgrade()
    sql = [call.args[0] for call in connection.exec_driver_sql.call_args_list]
    prefix = '"Billing ""now""".' if dialect.name == "postgresql" else ""
    table = prefix + "tariff_plan_types"
    assert sql[-2] == (f"LOCK TABLE {table} IN SHARE MODE NOWAIT" if prefix else "BEGIN IMMEDIATE")
    assert f"FROM {table} t" in sql[-1]
    operations.drop_table.assert_not_called()


async def test_downgrade_protects_unused_variation_types(migration_database, alembic_config):
    """A variation type alone blocks downgrade. Failure leaves the schema fully usable."""
    db = migration_database
    group = TariffPlanType(name="Extra", field_types={EXTRA: deepcopy(FREE)})
    async with db.write() as session:
        session.add(group)
    with pytest.raises(CommandError, match="variations"):
        await anyio.to_thread.run_sync(command.downgrade, alembic_config, "0043")
    await anyio.to_thread.run_sync(command.check, alembic_config)
    with pytest.raises(IntegrityError):
        async with db.write() as session:
            await session.execute(update(TariffPlanType.__table__).values(field_types={}))
    async with db.write() as session:
        assert (await session.get(TariffPlanType, group.id)).field_types == {EXTRA: FREE}
        await session.delete(group)
    await anyio.to_thread.run_sync(command.downgrade, alembic_config, "0043")
    await anyio.to_thread.run_sync(command.upgrade, alembic_config, "head")
    await anyio.to_thread.run_sync(command.check, alembic_config)


async def test_migration_round_trip(migration_database, alembic_config):
    """Preserve old scalar plans and refuse to downgrade away variations."""
    db = migration_database
    await anyio.to_thread.run_sync(command.downgrade, alembic_config, "0043")
    async with db.write() as session:
        scalar = TariffPlan(
            name="Legacy",
            plan_type=TariffPlanType(name="Legacy", field_types={"a": "int"}),
            field_values={"a": 5},
        )
        owner = User(
            email="legacy@example.org", first_name="A", last_name="B", password_hash="unused"
        )
        session.add_all([scalar, owner])
        await session.flush()
        account = PaymentAccount(user_id=owner.id, created_at=scalar.published_at)
        session.add_all([account, UserTariffPlan(user_id=owner.id, tariff_plan=scalar)])
    await anyio.to_thread.run_sync(command.upgrade, alembic_config, "head")
    await anyio.to_thread.run_sync(command.check, alembic_config)
    async with db.write() as session:
        assert (await session.get(TariffPlan, scalar.id)).field_values == {"a": 5}
        assert await session.scalar(select(UserTariffPlan.tariff_plan_id)) == scalar.id
        assert await session.scalar(select(PaymentAccountTariffPlan.tariff_plan_id)) == scalar.id
        assert await session.scalar(select(UserTariffSelection)) is None
        assert await session.scalar(select(PaymentAccountTariffSelection)) is None
        current = edition(subscription())
        session.add(current)
        await session.flush()
        assert await session.scalar(select(UserTariffSelection)) is None
        generated = await session.get(
            PaymentAccountTariffSelection, (account.id, current.tariff_plan_type_id, MAGAZINE)
        )
        assert generated.option_key == "none"
    with pytest.raises(CommandError, match="variations"):
        await anyio.to_thread.run_sync(command.downgrade, alembic_config, "0043")


@pytest.mark.parametrize("database_url", ["latin1"], indirect=True)
async def test_legacy_scalar_names_survive_selection_triggers(migration_database, alembic_config):
    """Escaped Unicode scalar keys in a legacy PostgreSQL JSON column need no choice or decoding."""
    db = migration_database
    if db.engine.dialect.name != "postgresql":
        pytest.skip("PostgreSQL server encoding")
    await anyio.to_thread.run_sync(command.downgrade, alembic_config, "0043")
    # Neither the opening quote of a key nor a literal quote inside it
    # introduces an object-valued field, even if followed by a colon and brace.
    values = {": {Цена}": 12, 'Цена": {"поле"}': 7, 'Путь\\": {': 0}
    group = TariffPlanType(name="Legacy", field_types=dict.fromkeys(values, "int"))
    plan = TariffPlan(name="Basic", plan_type=group, field_values=values, published_at=AT)
    async with db.write() as session:
        session.add(plan)
    await anyio.to_thread.run_sync(command.upgrade, alembic_config, "head")
    async with db.write() as session:
        owner = User(
            email="test@example.org",
            first_name="A",
            last_name="B",
            password_hash="unused",
            created_at=AT,
        )
        session.add(owner)
        await assign_registration_tariffs(session, owner)
        account = PaymentAccount(user_id=owner.id, created_at=AT)
        session.add(account)
        await session.flush()
        for parent, choice, owner_key in assignment_cases(owner, account):
            link = await session.get(parent, (*owner_key.values(), group.id))
            assert link.tariff_plan.field_values == values
            await session.execute(text(f"TRUNCATE {choice.__tablename__}"))
    await anyio.to_thread.run_sync(command.downgrade, alembic_config, "0043")


@pytest.mark.parametrize("database_url", ["latin1"], indirect=True)
async def test_postgres_checks_variation_encoding_before_assignment(migration_database):
    """Unrepresentable terms must not publish a plan that breaks the next registration."""
    db = migration_database
    if db.engine.dialect.name != "postgresql":
        pytest.skip("PostgreSQL server encoding")
    variation = "Édition"
    group = TariffPlanType(name="Delivery", field_types={variation: deepcopy(FREE)})
    options = edition(group).field_values[EXTRA]
    async with db.write() as session:
        session.add(group)
    with pytest.raises(IntegrityError, match="encoding"):
        async with db.write() as session:
            session.add(subscription())
    with pytest.raises(IntegrityError, match="encoding"):
        async with db.write() as session:
            session.add(
                TariffPlan(
                    name="Basic",
                    tariff_plan_type_id=group.id,
                    field_values={variation: options},
                )
            )
    # A valid label in the same encoding must still seed a real choice.
    options["options"][0]["name"] = "Aucune"
    options["options"][1]["name"] = "Expédition"
    async with db.write() as session:
        plan = TariffPlan(
            name="Basic", tariff_plan_type_id=group.id, field_values={variation: options}
        )
        owner = User(
            email="test@example.org", first_name="A", last_name="B", password_hash="unused"
        )
        session.add(UserTariffPlan(user=owner, tariff_plan=plan))
        await session.flush()
        choice = await session.get(UserTariffSelection, (owner.id, group.id, variation))
        assert choice.option_key == "none"


async def test_choices_follow_the_catalogue_after_a_schema_rename(migration_database):
    """Rebuilding account tables after a rename must keep user choice triggers in the same schema."""
    db = migration_database
    if db.engine.dialect.name != "postgresql":
        pytest.skip("PostgreSQL schema rename")
    tables = [PaymentAccountTariffPlan.__table__, PaymentAccountTariffSelection.__table__]
    async with db.engine.begin() as connection:
        await connection.exec_driver_sql("CREATE SCHEMA before_rename")
        await connection.execution_options(schema_translate_map={None: "before_rename"})
        await connection.run_sync(Base.metadata.create_all)
        await connection.run_sync(lambda sync: Base.metadata.drop_all(sync, tables=tables))
        await connection.exec_driver_sql("ALTER SCHEMA before_rename RENAME TO new_catalogue")
        await connection.execution_options(schema_translate_map={None: "new_catalogue"})
        await connection.run_sync(lambda sync: Base.metadata.create_all(sync, tables=tables))
        async with AsyncSession(connection) as session:
            owner = User(email="name@example.org", first_name="A", last_name="B", password_hash="x")
            plan = edition(subscription())
            session.add(UserTariffPlan(user=owner, tariff_plan=plan))
            await session.flush()
            account = PaymentAccount(user_id=owner.id, created_at=AT)
            session.add(account)
            await session.flush()
            for _, choice, owner_key in assignment_cases(owner, account):
                key = (*owner_key.values(), plan.tariff_plan_type_id, MAGAZINE)
                row = await session.get(choice, key)
                assert row.option_key == "none"
                row.option_key = "a"
            await session.flush()


@pytest.mark.parametrize("interrupted", [False, True])
async def test_metadata_schema(migration_database, interrupted):
    """A create_all retry must restore selection triggers even if table creation already committed."""
    async with migration_database.engine.begin() as connection:
        await connection.run_sync(Base.metadata.drop_all)
    if interrupted:

        def stop_before_triggers(_conn, _cursor, sql, *_):
            if "seed_user_tariff_plans" in sql:
                raise RuntimeError("interrupted")

        async with migration_database.engine.connect() as connection:
            await connection.execution_options(isolation_level="AUTOCOMMIT")
            event.listen(connection.sync_connection, "before_cursor_execute", stop_before_triggers)
            with pytest.raises(RuntimeError, match="interrupted"):
                await connection.run_sync(Base.metadata.create_all)
    async with migration_database.engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
        await connection.run_sync(Base.metadata.create_all)
    async with migration_database.sessions.begin() as session:
        owner = User(
            email="first@example.org", first_name="A", last_name="B", password_hash="unused"
        )
        plan = edition(subscription(), AT, "b")
        session.add_all([owner, plan])
        await session.flush()
        session.add_all(
            [
                PaymentAccount(user_id=owner.id, created_at=AT),
                UserTariffPlan(user_id=owner.id, tariff_plan=plan),
            ]
        )
    async with migration_database.sessions.begin() as session:
        for model in (UserTariffSelection, PaymentAccountTariffSelection):
            rows = await session.execute(select(model.variation, model.option_key))
            assert dict(rows.all()) == {MAGAZINE: "b", EXTRA: "none"}
    with pytest.raises(IntegrityError, match="immutable"):
        async with migration_database.sessions.begin() as session:
            (await session.get(TariffPlan, plan.id)).name = "Edited"


async def test_published_nested_terms_cannot_diverge_from_storage(migration_database):
    """Nested edits must not silently change a cached default or field while the DB keeps the old one."""
    db = migration_database
    plan = edition(subscription())
    draft = plan.field_values[MAGAZINE]
    async with db.write() as session:
        session.add(plan)
        await session.flush()
        draft["default"] = "b"
        assert plan.field_values[MAGAZINE]["default"] == "none"
        with pytest.raises(TypeError, match="immutable"):
            plan.plan_type.field_types[MAGAZINE]["options"].pop()
    async with db.read() as session:
        stored = await session.get(TariffPlan, plan.id)
        with pytest.raises(TypeError, match="immutable"):
            stored.field_values[MAGAZINE]["default"] = "b"
        await session.refresh(stored)
        with pytest.raises(TypeError, match="immutable"):
            stored.field_values[MAGAZINE]["options"][0]["values"]["id"] = False

    with pytest.raises(IntegrityError, match="immutable"):
        async with db.write() as session:
            stored = await session.get(TariffPlan, plan.id)
            replacement = deepcopy(stored.field_values)
            # False and 0 compare equal in Python, but they are different tariff values.
            replacement[MAGAZINE]["options"][0]["values"]["id"] = False
            stored.field_values = replacement
    async with db.read() as session:
        saved = (await session.get(TariffPlan, plan.id)).field_values
        assert type(saved[MAGAZINE]["options"][0]["values"]["id"]) is int


@pytest.mark.parametrize("method", ["assign", "merge", "merge_no_load", "pickle", "reattach"])
async def test_equal_copies_keep_published_terms_immutable(migration_database, method):
    """Reusing a published object can skip SQL UPDATE but must still freeze nested values."""
    db = migration_database
    plan = edition(subscription())
    async with db.write() as session:
        session.add(plan)
    async with db.write() as session:
        stored = deepcopy(plan) if method == "reattach" else await session.get(TariffPlan, plan.id)
        if method == "assign":
            stored.field_values = deepcopy(stored.field_values)
            stored.plan_type.field_types = deepcopy(stored.plan_type.field_types)
        elif method == "pickle":
            stored = pickle.loads(pickle.dumps(stored))
        elif method == "reattach":
            session.add(stored)
        else:
            assert await session.merge(deepcopy(plan), load=method == "merge") is stored
        await session.flush()
        with pytest.raises(TypeError, match="immutable"):
            stored.field_values[MAGAZINE]["default"] = "b"
        with pytest.raises(TypeError, match="immutable"):
            stored.plan_type.field_types[MAGAZINE]["options"].pop()


async def test_rolled_back_catalogue_drafts_are_editable_until_retry(migration_database):
    """A cancelled type and a plan with a missing value must be correctable before publication."""
    db = migration_database
    group = subscription()
    async with db.write() as session:
        attempt = await session.begin_nested()
        session.add(group)
        await session.flush()
        await attempt.rollback()
        assert await session.get(TariffPlanType, group.id) is None
        group.field_types[MAGAZINE]["default"] = "b"
        session.add(group)
    plan = edition(group, default="b")
    del plan.field_values[EXTRA]["options"][1]["values"]["id"]
    with pytest.raises(ValueError, match="exactly the declared fields"):
        async with db.write() as session:
            session.add(plan)
    async with db.write() as session:
        assert await session.get(TariffPlan, plan.id) is None
        plan.field_values[EXTRA]["options"][1]["values"]["id"] = 42
        session.add(plan)
    async with db.read() as session:
        saved = await session.get(TariffPlan, plan.id)
        assert saved.field_values[EXTRA]["options"][1]["values"]["id"] == 42
        assert saved.plan_type.field_types[MAGAZINE]["default"] == "b"
        with pytest.raises(TypeError, match="immutable"):
            saved.field_values[MAGAZINE]["default"] = "a"


@pytest.mark.parametrize(
    "field, message",
    [("field_types", "requires a field schema"), ("field_values", "exactly the declared fields")],
)
async def test_missing_terms_preserve_the_validation_error_on_rollback(
    migration_database, field, message
):
    """Rolling back a new publication with cleared terms must leave the session usable."""
    group = subscription()
    row = group if field == "field_types" else edition(group)
    async with migration_database.sessions() as session:
        with pytest.raises(ValueError, match=message):
            async with session.begin():
                session.add(row)
                await session.flush()
                setattr(row, field, None)
                await session.flush()
        assert not session.in_transaction()
        assert await session.get(TariffPlanType, group.id) is None


async def test_retry_of_copied_terms_keeps_original_publication_frozen(migration_database):
    """Rolling back a copied draft must never thaw a published type or plan sharing its input."""
    db = migration_database
    first = edition(subscription())
    async with db.write() as session:
        session.add(first)
    async with db.write() as session:
        original = await session.get(TariffPlan, first.id)
        attempt = await session.begin_nested()
        group = TariffPlanType(name="Copy", field_types=original.plan_type.field_types)
        draft = TariffPlan(name="Second", plan_type=group, field_values=original.field_values)
        session.add(draft)
        await session.flush()
        await attempt.rollback()
        group.field_types[MAGAZINE]["default"] = "b"
        draft.field_values[MAGAZINE]["default"] = "b"
        assert original.field_values[MAGAZINE]["default"] == "none"
        assert original.plan_type.field_types[MAGAZINE]["default"] == "none"
        session.add(draft)
        await session.flush()
        assert original.field_values[MAGAZINE]["default"] == "none"
    async with db.read() as session:
        assert (await session.get(TariffPlan, draft.id)).field_values[MAGAZINE]["default"] == "b"
        assert (await session.get(TariffPlan, first.id)).field_values[MAGAZINE]["default"] == "none"


async def test_copy_before_reattaching_preserves_only_published_terms(migration_database):
    """A detached copy must not give a new owner a cached default that differs from storage."""
    draft = deepcopy(edition(subscription()))
    draft.field_values[MAGAZINE]["default"] = "a"
    async with migration_database.write() as session:
        session.add(draft)
    clone = deepcopy(draft)
    with pytest.raises(TypeError, match="immutable"):
        clone.field_values[MAGAZINE]["default"] = "b"
    with pytest.raises(TypeError, match="immutable"):
        clone.plan_type.field_types[MAGAZINE]["default"] = "b"
    # Copying just the payload is supported when drafting the next publication.
    values = deepcopy(clone.field_values)
    values[MAGAZINE]["default"] = "b"
    owner = User(email="test@example.org", first_name="A", last_name="B", password_hash="unused")
    async with migration_database.write() as session:
        session.add(UserTariffPlan(user=owner, tariff_plan=clone))
        await session.flush()
        choice = await session.get(
            UserTariffSelection, (owner.id, clone.tariff_plan_type_id, MAGAZINE)
        )
        assert choice.option_key == clone.field_values[MAGAZINE]["default"] == "a"


async def test_variation_orm_validation(migration_database):
    """The catalogue's storage rules must apply even outside the Intra forms."""
    db = migration_database

    async def invalid(record):
        with pytest.raises(ValueError):
            async with db.write() as session:
                session.add(record)

    # The full UTF-8 name is stored in the selection primary key.
    await invalid(TariffPlanType(name="Oversized", field_types={"я" * 1025: deepcopy(FREE)}))
    for target, changes in (
        (MAGAZINE, {"default": "unknown"}),
        (MAGAZINE, {"options": OPTIONS + OPTIONS}),
        (MAGAZINE, {"options": [{"key": "none", "name": " "}]}),
        (MAGAZINE, {"options": [{"key": "none", "name": " Trim "}]}),
        (EXTRA, {"fields": FIELDS + FIELDS}),
        (EXTRA, {"options": OPTIONS}),
        (EXTRA, {"fields": []}),
    ):
        group = subscription()
        group.field_types[target].update(changes)
        await invalid(group)
    for value in (
        False,
        {"default": "none", "options": []},
        {"default": "none", "options": [{"key": "none", "name": "None", "values": {"id": "0"}}]},
    ):
        plan = edition(subscription())
        plan.field_values[MAGAZINE] = value
        await invalid(plan)
    for changes in (
        {"name": "Different"},
        {"name": " Spaces "},
        {"key": "a"},
        {"values": {}},
        {"values": {"id": False, "_sa_price": Decimal(0), "ship": True}},
        {"values": {"id": 1, "_sa_price": 2, "ship": True}},
        {"values": {"id": 1, "_sa_price": Decimal("Infinity"), "ship": True}},
    ):
        plan = edition(subscription())
        plan.field_values[MAGAZINE]["options"][0].update(changes)
        await invalid(plan)
    # Free option names are authored with the plan and still require validation.
    for invalid_name in (" Spaced ", "\u034f"):
        plan = edition(subscription())
        plan.field_values[EXTRA]["options"][0]["name"] = invalid_name
        await invalid(plan)
    async with db.read() as session:
        assert await session.scalar(select(TariffPlan.id)) is None


async def test_variation_catalogue_rejects_unvalidated_session_inserts(migration_database):
    """Core and legacy bulk inserts must not bypass fixed options or required fields."""
    db = migration_database
    group = subscription()
    async with db.write() as session:
        session.add(group)
    wrong = edition(group).field_values
    wrong[MAGAZINE]["options"][1]["key"] = "alien"
    wrong[MAGAZINE]["options"][0]["values"]["id"] = False
    async with db.write() as session:
        for statement in (
            insert(TariffPlanType.__table__).values(name="No default", field_types={"v": {}}),
            *(
                insert(TariffPlan.__table__).values(
                    name="Invalid", tariff_plan_type_id=group.id, field_values=values
                )
                for values in ({}, wrong)
            ),
        ):
            with pytest.raises(InvalidRequestError, match="through mapped instances"):
                await session.execute(statement)
        bad = TariffPlan(name="Invalid", tariff_plan_type_id=group.id, field_values=wrong)
        with pytest.raises(InvalidRequestError, match="through mapped instances"):
            await session.run_sync(lambda sync: sync.bulk_save_objects([bad]))
        invalid_type = {"name": "No default", "field_types": {"v": {}}}
        with pytest.raises(InvalidRequestError, match="through mapped instances"):
            await session.run_sync(
                lambda sync: sync.bulk_insert_mappings(TariffPlanType, [invalid_type])
            )
    async with db.read() as session:
        assert await session.scalar(select(TariffPlan.id)) is None


async def test_catalogue_bulk_guard_keeps_unrelated_inserts(migration_database):
    """Bulk creation must still work for a tariff owner and an unrelated company row."""
    common = {"first_name": "A", "last_name": "B", "password_hash": "unused"}
    first = User(email="a@example.org", **common)
    second = {"email": "b@example.org", **common}
    async with migration_database.write() as session:
        await session.run_sync(lambda sync: sync.bulk_save_objects([first]))
        await session.run_sync(lambda sync: sync.bulk_insert_mappings(User, [second]))
        assert set(await session.scalars(select(User.email))) == {first.email, second["email"]}
        owner_id = await session.scalar(select(User.id).where(User.email == first.email))
        company = Company(name="Publisher", created_by_user_id=owner_id)
        await session.run_sync(lambda sync: sync.bulk_save_objects([company]))
        assert await session.scalar(select(Company.created_by_user_id)) == owner_id


async def test_assignment_requires_every_variation_in_the_type(migration_database):
    """Even a malformed imported plan must not produce a link with a missing selection."""
    db = migration_database
    group = subscription()
    owner = User(email="test@example.org", first_name="A", last_name="B", password_hash="unused")
    async with db.write() as session:
        session.add_all([owner, group])
    # Simulate an out-of-band import that omitted one of the two variations.
    values = edition(group).field_values
    del values[MAGAZINE]
    async with db.engine.begin() as connection:
        await connection.execute(
            insert(TariffPlan.__table__).values(
                name="Partial", tariff_plan_type_id=group.id, field_values=values, published_at=AT
            )
        )
    for link in (
        UserTariffPlan(user_id=owner.id, tariff_plan_type_id=group.id),
        PaymentAccount(user_id=owner.id, created_at=AT),
    ):
        with pytest.raises(IntegrityError, match="Invalid tariff selection|option_key"):
            async with db.write() as session:
                if isinstance(link, UserTariffPlan):
                    link.tariff_plan_id = await session.scalar(select(TariffPlan.id))
                session.add(link)


def test_variation_wire_values():
    """Avoid rounding, scientific expansion and confusion between integers and booleans."""
    from throng_api.tariff_variations import wire_value

    assert wire_value(Decimal("1E+1000")) == "1E+1000"
    assert wire_value(0) == "0"
    assert wire_value(False) is False


async def test_orm_selection_lifetime(migration_database):
    """Discard loaded choices along with their assignment or owner, restoring them on rollback."""
    db = migration_database
    owner = User(email="reader@example.com", first_name="A", last_name="B", password_hash="unused")
    plan = edition(subscription(), AT, "b")
    async with db.write() as session:
        session.add_all([owner, plan])
        await session.flush()
        account = PaymentAccount(user_id=owner.id, created_at=AT)
        session.add_all([account, UserTariffPlan(user_id=owner.id, tariff_plan=plan)])
    for parent, selection, owner_id in (
        (UserTariffPlan, UserTariffSelection, owner.id),
        (PaymentAccountTariffPlan, PaymentAccountTariffSelection, account.id),
    ):
        link = (owner_id, plan.tariff_plan_type_id)
        key = (*link, MAGAZINE)
        async with db.write() as session:
            row = await session.get(selection, key)
            row.option_key = "a"
            await session.flush()
            async with session.begin_nested() as savepoint:
                await session.delete(await session.get(parent, link))
                await session.flush()
                assert (await session.get(selection, key)) is None
                await savepoint.rollback()
            restored = await session.get(selection, key)
            assert restored is row and restored.option_key == "a"
    async with db.write() as session:
        account_choice = await session.get(
            PaymentAccountTariffSelection, (account.id, plan.tariff_plan_type_id, MAGAZINE)
        )
        user_choice = await session.get(
            UserTariffSelection, (owner.id, plan.tariff_plan_type_id, MAGAZINE)
        )
        await session.delete(await session.get(PaymentAccount, account.id))
        await session.flush()
        assert account_choice not in session and user_choice in session
        await session.delete(await session.get(User, owner.id))
        await session.flush()
        assert user_choice not in session


@pytest.mark.parametrize("token", [None, "alias"])
async def test_savepoint_invalidates_implicitly_created_choices(migration_database, token):
    """A rollback evicts trigger-created choices even when read under a separate identity token."""
    db = migration_database
    owner = User(email="reader@example.com", first_name="A", last_name="B", password_hash="unused")
    plan = edition(subscription(), AT, "b")
    async with db.write() as session:
        session.add_all([owner, plan])
    async with db.write() as session:
        nested = await session.begin_nested()
        account = PaymentAccount(user_id=owner.id, created_at=AT)
        session.add_all([account, UserTariffPlan(user_id=owner.id, tariff_plan=plan)])
        await session.flush()
        keys = [
            (model, (*identity.values(), plan.tariff_plan_type_id, MAGAZINE))
            for _, model, identity in assignment_cases(owner, account)
        ]
        saved = [await session.get(model, key, identity_token=token) for model, key in keys]
        assert [row.option_key for row in saved] == ["b", "b"]
        await nested.rollback()
        assert all(row not in session for row in saved)
        for model, key in keys:
            assert await session.get(model, key, identity_token=token) is None

        # Reusing the owner keys must not turn a choice of the previous default into a no-op.
        retry = edition(plan.plan_type, AT + TICK, "a")
        session.add(retry)
        await session.flush()
        account.created_at = AT + TICK
        session.add_all([account, UserTariffPlan(user_id=owner.id, tariff_plan=retry)])
        await session.flush()
        for model, key in keys:
            current = await session.get(model, key, identity_token=token)
            assert current.option_key == "a"
            current.option_key = "b"
    async with db.read() as session:
        for model, key in keys:
            assert (await session.get(model, key)).option_key == "b"


async def test_registration_savepoint_discards_loaded_choices(migration_database):
    """A retried registration must not see the choices from its cancelled attempt."""
    db = migration_database
    owner = User(
        email="retry@example.org",
        first_name="A",
        last_name="B",
        password_hash="unused",
        created_at=AT,
    )
    plan = edition(subscription(), AT, "b")
    async with db.write() as session:
        session.add_all([owner, plan])
    key = (owner.id, plan.tariff_plan_type_id, MAGAZINE)
    async with db.write() as session:
        savepoint = await session.begin_nested()
        await assign_registration_tariffs(session, owner)
        old = await session.get(UserTariffSelection, key)
        assert old.option_key == "b"
        await savepoint.rollback()
        assert old not in session
        assert await session.get(UserTariffSelection, key) is None
        await assign_registration_tariffs(session, owner)
        assert (await session.get(UserTariffSelection, key)).option_key == "b"


@pytest.mark.parametrize("method", ["execute", "bulk_save_objects", "bulk_insert_mappings"])
async def test_rolled_back_bulk_assignments_do_not_keep_old_defaults(migration_database, method):
    """After a retry, a cached choice must not hide the replacement plan's default."""

    def insert_batch(sync, model, values):
        if method == "execute":
            sync.execute(insert(model), [values])
        elif method == "bulk_save_objects":
            sync.bulk_save_objects([model(**values)])
        else:
            sync.bulk_insert_mappings(model, [values])

    db = migration_database
    owner = User(email="test@example.org", first_name="A", last_name="B", password_hash="unused")
    group = subscription()
    first, retry = edition(group), edition(group, AT + TICK, "b")
    async with db.write() as session:
        session.add_all([owner, first, retry])
        await session.flush()
        # An account predating publication has no automatic assignment.
        account = PaymentAccount(user_id=owner.id, created_at=AT - TICK)
        session.add(account)
    for parent, choice, owner_key in (
        *assignment_cases(owner, account),
        (PaymentAccount, PaymentAccountTariffSelection, {"id": str(uuid4())}),
    ):
        key = (*owner_key.values(), group.id, MAGAZINE)
        if parent is PaymentAccount:
            # Creating the account itself also inserts an assignment through a trigger.
            before = {**owner_key, "user_id": owner.id, "created_at": AT}
            after = {**before, "created_at": AT + TICK}
        else:
            before = {**owner_key, "tariff_plan_type_id": group.id, "tariff_plan_id": first.id}
            after = {**before, "tariff_plan_id": retry.id}
        async with db.write() as session:
            savepoint = await session.begin_nested()
            await session.run_sync(insert_batch, parent, before)
            link = PaymentAccountTariffPlan if parent is PaymentAccount else parent
            original = await session.get(link, key[:2])
            assert original.tariff_plan_id == first.id
            old = await session.get(choice, key)
            assert old.option_key == "none"
            await savepoint.rollback()
            if method == "execute":
                await session.run_sync(insert_batch, parent, after)
            else:
                assert await session.get(link, key[:2]) is None
                session.add(parent(**after))
                await session.flush()
            assert (await session.get(link, key[:2])).tariff_plan_id == retry.id
            current = await session.get(choice, key)
            assert current.option_key == "b"
            current.option_key = "none"
        async with db.read() as session:
            assert (await session.get(choice, key)).option_key == "none"


@pytest.mark.parametrize("bulk", [False, True])
async def test_retried_assignment_keeps_the_account_and_its_choice_consistent(
    migration_database, bulk
):
    """A reloaded account must show the same publication as its choice after rollback and retry."""
    db = migration_database
    group = subscription()
    first, retry = edition(group), edition(group, AT + TICK, "b")
    owner = User(email="retry@example.org", first_name="A", last_name="B", password_hash="unused")
    async with db.write() as session:
        session.add_all([owner, first, retry])
        await session.flush()
        # Only the second account has an automatic assignment. Its loaded list should stay usable.
        account = PaymentAccount(user_id=owner.id, created_at=AT - TICK)
        other = PaymentAccount(user_id=owner.id, created_at=AT)
        session.add_all([account, other])

    async with db.write() as session:
        accounts = select(PaymentAccount).options(selectinload(PaymentAccount.tariff_assignments))
        other = await session.scalar(accounts.where(PaymentAccount.id == other.id))
        untouched = other.tariff_assignments
        query = accounts.where(PaymentAccount.id == account.id)
        key = (account.id, group.id, MAGAZINE)
        for plan, default in ((first, "none"), (retry, "b")):
            attempt = await session.begin_nested()
            values = dict(
                payment_account_id=account.id, tariff_plan_type_id=group.id, tariff_plan_id=plan.id
            )
            if bulk:
                await session.execute(insert(PaymentAccountTariffPlan).values(values))
            else:
                session.add(PaymentAccountTariffPlan(**values))
                await session.flush()
            loaded = await session.scalar(query)
            assert [link.tariff_plan.id for link in loaded.tariff_assignments] == [plan.id]
            assert (await session.get(PaymentAccountTariffSelection, key)).option_key == default
            if plan is first:
                await attempt.rollback()
                assert await session.get(PaymentAccountTariffSelection, key) is None
                assert (await session.scalar(query)).tariff_assignments == []
            else:
                await attempt.commit()
            assert other.tariff_assignments is untouched


@pytest.mark.parametrize(
    "method",
    ["orm", "core", "returning", "wrapped", "mapping", "save", "refresh", "loaded", "alias"],
)
async def test_bulk_choice_rollback_allows_retry(migration_database, method):
    """Retrying a choice read inside a rolled-back savepoint must issue a real update."""
    db = migration_database
    plan = edition(subscription())
    owner, account = await assign_both(db, plan)
    for _, model, owner_key in assignment_cases(owner, account):
        fields = {
            **owner_key,
            "tariff_plan_type_id": plan.tariff_plan_type_id,
            "variation": MAGAZINE,
        }
        key = tuple(fields.values())
        async with db.write() as session:
            if method == "refresh":
                deferred = await session.get(model, key, options=[load_only(model.variation)])
            elif method in ("loaded", "alias"):
                cached = await session.get(model, key)
                assert cached.option_key == "none"
            transaction = await session.begin_nested()
            if method == "save":
                changed = await session.get(model, key)
                session.expunge(changed)
                changed.option_key = "b"
                await session.run_sync(lambda s, row: s.bulk_save_objects([row]), changed)
            elif method == "mapping":
                await session.run_sync(
                    lambda s, cls, data: s.bulk_update_mappings(cls, [data]),
                    model,
                    {**fields, "option_key": "b"},
                )
            elif method == "alias":
                target = aliased(model)
                await session.execute(
                    update(target).where(target.variation == MAGAZINE).values(option_key="b")
                )
            else:
                target = model.__table__ if method in ("core", "refresh") else model
                query = update(target).filter_by(**fields).values(option_key="b")
                if method in ("returning", "wrapped"):
                    query = query.returning(model)
                    if method == "wrapped":
                        query = select(model).from_statement(query)
                    changed = await session.scalar(query)
                    assert changed.option_key == "b"
                else:
                    await session.execute(query)
                    if method == "refresh":
                        await session.refresh(deferred, ["option_key"])
            # Keep the object in the identity map across rollback.
            cached = await session.get(model, key)
            assert cached.option_key == "b"
            await transaction.rollback()
            restored = await session.get(model, key)
            assert restored.option_key == "none"
            restored.option_key = "b"
        async with db.read() as session:
            assert (await session.get(model, key)).option_key == "b"


@pytest.mark.parametrize("load_first", [True, False])
@pytest.mark.parametrize("variations", [True, False])
async def test_bulk_rollback_keeps_untouched_choices_loaded(
    migration_database, load_first, variations
):
    """Keep unrelated links and choices readable whether loaded before or after a bulk insert."""
    db = migration_database
    first, second = [
        User(email=email, first_name="A", last_name="B", password_hash="unused")
        for email in ("first@example.com", "second@example.com")
    ]
    plan = (
        edition(subscription())
        if variations
        else TariffPlan(
            name="Scalar",
            plan_type=TariffPlanType(name="Type", field_types={"n": "int"}),
            field_values={"n": 0},
        )
    )
    async with db.write() as session:
        session.add_all([UserTariffPlan(user=first, tariff_plan=plan), second])
    async with db.write() as session:
        key = (first.id, plan.tariff_plan_type_id, MAGAZINE)
        if load_first:
            link = await session.get(UserTariffPlan, key[:2])
            saved = await session.get(UserTariffSelection, key)
        async with session.begin_nested() as savepoint:
            await session.execute(
                insert(UserTariffPlan).values(
                    user_id=second.id,
                    tariff_plan_type_id=plan.tariff_plan_type_id,
                    tariff_plan_id=plan.id,
                )
            )
            if not load_first:
                link = await session.get(UserTariffPlan, key[:2])
                saved = await session.get(UserTariffSelection, key)
            await savepoint.rollback()
        assert link.tariff_plan_id == plan.id
    # Closing the async session must not turn a harmless read into a detached load.
    assert link.tariff_plan_id == plan.id
    if variations:
        assert saved.option_key == "none"


@pytest.mark.parametrize("deferred", [False, True])
@pytest.mark.parametrize(
    "target, owner_column",
    [
        (User, "id"),
        (UserTariffPlan, "user_id"),
        (aliased(User), "id"),
        (aliased(UserTariffPlan), "user_id"),
    ],
)
async def test_bulk_delete_preserves_other_users_pending_choices(
    migration_database, deferred, target, owner_column
):
    """Deleting a link or its owner, even via an alias, must invalidate only cascaded choices."""
    db = migration_database
    first, second = [
        User(email=email, first_name="A", last_name="B", password_hash="unused")
        for email in ("first@example.com", "second@example.com")
    ]
    plan = edition(subscription())
    async with db.write() as session:
        session.add_all([UserTariffPlan(user=u, tariff_plan=plan) for u in (first, second)])
    key = (first.id, plan.tariff_plan_type_id, MAGAZINE)
    removed_key = (second.id, plan.tariff_plan_type_id, MAGAZINE)
    async with db.write() as session:
        options = [load_only(UserTariffSelection.variation)] if deferred else []
        row = await session.get(UserTariffSelection, key, options=options)
        untouched = await session.get(UserTariffSelection, (*key[:2], EXTRA))
        removed = await session.get(UserTariffSelection, removed_key)
        removed_link = await session.get(UserTariffPlan, removed_key[:2])
        assert removed_link.tariff_plan_id == plan.id
        assert removed.option_key == "none"
        row.option_key = "a"
        with session.no_autoflush:
            await session.execute(delete(target).where(getattr(target, owner_column) == second.id))
        assert untouched.option_key == "none"
        assert row.option_key == "a"
        assert await session.get(UserTariffSelection, removed_key) is None
        assert await session.get(UserTariffPlan, removed_key[:2]) is None
    async with db.read() as session:
        assert (await session.get(UserTariffSelection, key)).option_key == "a"


@pytest.mark.parametrize("method", ["insert", "update"])
async def test_sqlite_replacing_a_user_evicts_the_previous_choice(migration_database, method):
    """INSERT and UPDATE OR REPLACE delete the old choices even when the owner UUID survives."""
    db = migration_database
    if db.engine.dialect.name != "sqlite":
        pytest.skip("SQLite REPLACE semantics")
    plan = edition(subscription())
    owner, _ = await assign_both(db, plan)
    key = (owner.id, plan.tariff_plan_type_id, MAGAZINE)
    statement = insert(User)
    async with db.write() as session:
        (await session.get(UserTariffSelection, key)).option_key = "a"
        if method == "update":
            # The conflicting row takes the original UUID, so existing account FKs stay valid.
            other = User(
                email="other@example.org", first_name="C", last_name="D", password_hash="unused"
            )
            session.add(other)
            await session.flush()
            statement = update(User).where(User.id == other.id)
    async with db.write() as session:
        old = await session.get(UserTariffSelection, key)
        link = await session.get(UserTariffPlan, key[:2])
        data = {field.name: getattr(owner, field.name) for field in User.__table__.columns}
        await session.execute(statement.prefix_with("OR REPLACE").values(data))
        assert link not in session and await session.get(UserTariffPlan, key[:2]) is None
        assert old not in session and await session.get(UserTariffSelection, key) is None
        session.add(
            UserTariffPlan(user_id=owner.id, tariff_plan_id=plan.id, tariff_plan_type_id=key[1])
        )
        await session.flush()
        current = await session.get(UserTariffSelection, key)
        assert current.option_key == "none"
        current.option_key = "a"
    async with db.read() as session:
        assert (await session.get(UserTariffSelection, key)).option_key == "a"


async def test_postgres_recreated_assignment_in_one_statement_seeds_a_new_choice(
    migration_database,
):
    """An FK cascade must remove the old selection even if the same command reuses its parent key."""
    db = migration_database
    if db.engine.dialect.name != "postgresql":
        pytest.skip("PostgreSQL writable CTE")
    plan = edition(subscription())
    owner, account = await assign_both(db, plan)
    for parent, choice, owner_key in assignment_cases(owner, account):
        key = (*owner_key.values(), plan.tariff_plan_type_id, MAGAZINE)
        async with db.write() as session:
            (await session.get(choice, key)).option_key = "a"
        async with db.engine.begin() as connection:
            table = parent.__tablename__
            await connection.exec_driver_sql(
                f"WITH removed AS (DELETE FROM {table} RETURNING *) "
                f"INSERT INTO {table} SELECT * FROM removed"
            )
        async with db.read() as session:
            assert (await session.get(choice, key)).option_key == "none"


async def test_recreated_assignments_reset_loaded_choices(migration_database):
    """Reusing a link's key must allow choosing the former value again after each reset."""
    db = migration_database
    plan = edition(subscription())
    owner, account = await assign_both(db, plan)
    for parent, choice, owner_key in assignment_cases(owner, account):
        key = (*owner_key.values(), plan.tariff_plan_type_id, MAGAZINE)
        link = {
            **owner_key,
            "tariff_plan_type_id": plan.tariff_plan_type_id,
            "tariff_plan_id": plan.id,
        }
        async with db.write() as session:
            (await session.get(choice, key)).option_key = "a"
        methods = ["orm", "bulk"]
        if db.engine.dialect.name == "sqlite":
            methods.append("replace")
        for method in methods:
            async with db.write() as session:
                old = await session.get(choice, key)
                assert old.option_key == "a"
                if method == "replace":
                    await session.execute(insert(parent).prefix_with("OR REPLACE").values(link))
                elif method == "bulk":
                    # Repeating an unchanged choice marks the row dirty until the next flush.
                    old.option_key = "a"
                    with session.no_autoflush:
                        await session.execute(delete(parent))
                        await session.execute(insert(parent).values(link))
                else:
                    await session.execute(delete(parent))
                    session.add(parent(**link))
                await session.flush()
                current = await session.get(choice, key)
                assert current.option_key == "none"
                current.option_key = "a"
            async with db.read() as session:
                assert (await session.get(choice, key)).option_key == "a"


@pytest.mark.parametrize("method", ["flush", "bulk", "wrapped"])
async def test_choice_cascade_discards_all_loaded_copies(migration_database, method):
    """A second identity token for the same row must not keep a deleted choice alive."""
    db = migration_database
    plan = edition(subscription())
    owner, account = await assign_both(db, plan)
    for parent, choice, owner_key in assignment_cases(owner, account):
        key = (*owner_key.values(), plan.tariff_plan_type_id, MAGAZINE)
        async with db.write() as session:
            first = await session.get(choice, key)
            alias = await session.get(choice, key, identity_token="alias")
            assert first is not alias
            if method == "flush":
                await session.delete(await session.get(parent, key[:2]))
                await session.flush()
            elif method == "wrapped":
                await session.scalar(
                    select(parent).from_statement(delete(parent).returning(parent))
                )
            else:
                await session.execute(delete(parent))
            assert first not in session and alias not in session
            assert await session.get(choice, key) is None
            assert await session.get(choice, key, identity_token="alias") is None


async def test_rollback_after_bulk_delete_preserves_the_callers_error(migration_database):
    """Rolling back an open savepoint must not start a transaction while the outer one closes."""
    db = migration_database
    plan = edition(subscription())
    owner, account = await assign_both(db, plan)
    for parent, choice, owner_key in assignment_cases(owner, account):
        key = (*owner_key.values(), plan.tariff_plan_type_id, MAGAZINE)
        with pytest.raises(RuntimeError, match="cancel transaction"):
            async with db.write() as session:
                original = await session.get(choice, key)
                await session.begin_nested()
                await session.execute(delete(parent))
                assert await session.get(choice, key) is None
                assert original not in session
                raise RuntimeError("cancel transaction")
        async with db.read() as session:
            assert (await session.get(choice, key)).option_key == "none"


async def test_deferred_plan_relation_survives_an_unchanged_bulk_write(migration_database):
    """Use a loaded plan as the baseline when a bulk write preserves a deferred foreign key."""
    db = migration_database
    plan = edition(subscription())
    owner, account = await assign_both(db, plan)
    for parent, _, identity in assignment_cases(owner, account):
        key = (*identity.values(), plan.tariff_plan_type_id)
        async with db.write() as session:
            link = await session.get(parent, key, options=[load_only(parent.tariff_plan_type_id)])
            assert "tariff_plan_id" not in vars(link)
            loaded = link.tariff_plan
            await session.execute(update(parent.__table__).values(tariff_plan_id=plan.id))
            assert link.tariff_plan is loaded and loaded.id == plan.id


@pytest.mark.parametrize("deferred", [False, True])
async def test_sqlite_replacement_reloads_both_assignment_and_choice(migration_database, deferred):
    """A replacement and repeated rollbacks must keep the publication and default together."""
    db = migration_database
    if db.engine.dialect.name != "sqlite":
        pytest.skip("SQLite REPLACE semantics")
    plan = edition(subscription())
    owner, account = await assign_both(db, plan)
    newer = edition(plan.plan_type, AT + TICK, "b")
    async with db.write() as session:
        session.add(newer)
    for parent, choice, owner_key in assignment_cases(owner, account):
        key = (*owner_key.values(), plan.tariff_plan_type_id)
        async with db.write() as session:
            # selectin can populate the plan even when its foreign key is deferred.
            options = [load_only(parent.tariff_plan_type_id)] if deferred else []
            cached = await session.get(parent, key, options=options)
            selected = await session.get(choice, (*key, MAGAZINE))
            assert (cached.tariff_plan.id, selected.option_key) == (plan.id, "none")
            replace = (
                insert(parent)
                .prefix_with("OR REPLACE")
                .values(**owner_key, tariff_plan_type_id=key[1], tariff_plan_id=newer.id)
            )
            # On retry the first rollback has already expired the cached assignment.
            for _ in range(2):
                attempt = await session.begin_nested()
                await session.execute(replace)
                assert (await session.get(choice, (*key, MAGAZINE))).option_key == "b"
                link = await session.get(parent, key)
                assert link.tariff_plan.id == newer.id
                assert link.tariff_plan_id == newer.id
                await attempt.rollback()
            link = await session.get(parent, key)
            assert link.tariff_plan_id == plan.id
            assert link.tariff_plan.id == plan.id
            assert (await session.get(choice, (*key, MAGAZINE))).option_key == "none"


transfer_cases = pytest.mark.parametrize(
    ("parent", "choice", "owner_id"),
    [
        (UserTariffPlan, UserTariffSelection, "user_id"),
        (PaymentAccountTariffPlan, PaymentAccountTariffSelection, "payment_account_id"),
    ],
)


async def setup_transfer(db, parent, choice, owner_id):
    """Only the first owner has an assignment, with a non-default choice to track."""
    first, second = [
        User(email=email, first_name="A", last_name="B", password_hash="unused")
        for email in ("first@example.com", "second@example.com")
    ]
    plan = edition(subscription())
    async with db.write() as session:
        session.add_all([first, second, plan])
        await session.flush()
        if parent is PaymentAccountTariffPlan:
            # These accounts predate publication, so neither has an automatic assignment.
            first, second = [
                PaymentAccount(user_id=user.id, created_at=AT - TICK) for user in (first, second)
            ]
            session.add_all([first, second])
            await session.flush()
        session.add(parent(**{owner_id: first.id}, tariff_plan=plan))
        await session.flush()
        old = (first.id, plan.tariff_plan_type_id, MAGAZINE)
        new = (second.id, plan.tariff_plan_type_id, MAGAZINE)
        (await session.get(choice, old)).option_key = "a"
    return first, second, old, new


@transfer_cases
@pytest.mark.parametrize("reuse", [False, True])
async def test_changed_choice_follows_assignment_in_same_flush(
    migration_database, parent, choice, owner_id, reuse
):
    """A pending choice belongs to the moving assignment, never to a replacement at its old key."""
    db = migration_database
    first, second, old, new = await setup_transfer(db, parent, choice, owner_id)
    async with db.write() as session:
        # An FK-only assignment has no loaded relation to influence SQLAlchemy's write order.
        link = await session.get(parent, old[:2], options=[raiseload("*")])
        (await session.get(choice, old)).option_key = "b"
        setattr(link, owner_id, second.id)
        if reuse:
            session.add(
                parent(
                    **{owner_id: first.id},
                    tariff_plan_type_id=old[1],
                    tariff_plan_id=link.tariff_plan_id,
                )
            )
            # Both instances share a key until the UPDATE moves the existing row.
            with pytest.warns(SAWarning, match="conflicts with persistent instance"):
                await session.flush()
    async with db.read() as session:
        assert (await session.get(choice, new)).option_key == "b"
        previous = await session.get(choice, old)
        if reuse:
            assert previous.option_key == "none"
        else:
            assert previous is None


@transfer_cases
async def test_assignment_transfer_moves_loaded_choices(
    migration_database, parent, choice, owner_id
):
    """An owner change moves the choices with the link, even across a savepoint rollback."""
    db = migration_database
    first, second, old, new = await setup_transfer(db, parent, choice, owner_id)

    # A bulk move bypasses the ORM flush hooks for both the link and the choice.
    async with db.write() as session:
        link = await session.get(parent, old[:2])
        original = await session.get(choice, old)
        savepoint = await session.begin_nested()
        await session.execute(
            update(parent)
            .where(getattr(parent, owner_id) == first.id)
            .values({owner_id: second.id})
        )
        assert await session.get(choice, old) is None
        assert await session.get(parent, old[:2]) is None
        assert (await session.get(choice, new)).option_key == "a"
        await savepoint.rollback()
        assert (await session.get(parent, old[:2])).tariff_plan_id == link.tariff_plan_id
        assert (await session.get(choice, old)).option_key == original.option_key == "a"

    # A round trip restores the link's UUID, but the option can have changed
    # while it belonged to the temporary owner. First load it after the move.
    async with db.write() as session:
        savepoint = await session.begin_nested()
        link = await session.get(parent, old[:2])
        setattr(link, owner_id, second.id)
        await session.flush()
        moved = await session.get(choice, new)
        moved.option_key = "b"
        await session.flush()
        setattr(link, owner_id, first.id)
        await session.flush()
        returned = await session.get(choice, old)
        assert returned.option_key == "b"
        await savepoint.rollback()
        assert (await session.get(choice, old)).option_key == "a"
        assert await session.get(choice, new) is None

    async with db.write() as session:
        link = await session.get(parent, old[:2])
        original = await session.get(choice, old)
        savepoint = await session.begin_nested()
        setattr(link, owner_id, second.id)
        await session.flush()
        assert await session.get(choice, old) is None
        moved = await session.get(choice, new)
        assert moved.option_key == "a"
        await savepoint.rollback()
        assert await session.get(choice, new) is None
        assert await session.get(choice, old) is original
        assert original.option_key == "a"
        assert await session.get(parent, old[:2]) is link
        setattr(link, owner_id, second.id)
        await session.flush()
        assert await session.get(choice, old) is None
        session.add(parent(**{owner_id: first.id}, tariff_plan=link.tariff_plan))
        await session.flush()
        assert (await session.get(choice, old)).option_key == "none"
    async with db.read() as session:
        assert (await session.get(choice, new)).option_key == "a"
        assert (await session.get(choice, old)).option_key == "none"


async def test_first_variation_plan_rollback_and_retry(migration_database):
    """A failed first publication must not cache generated defaults on existing accounts."""
    db = migration_database
    owner = User(email="owner@example.com", first_name="A", last_name="B", password_hash="unused")
    group = subscription()
    async with db.write() as session:
        session.add_all([owner, group])
        await session.flush()
        account = PaymentAccount(user_id=owner.id, created_at=AT - TICK)
        session.add(account)
    async with db.write() as session:
        key = (account.id, group.id, MAGAZINE)
        outer = await session.begin_nested()
        session.add(edition(group, AT, "a"))
        await session.flush()
        async with session.begin_nested():
            choice = await session.get(PaymentAccountTariffSelection, key)
            assert choice.option_key == "a"
            choice.option_key = "none"
        await outer.rollback()
        assert choice not in session
        assert await session.get(PaymentAccountTariffSelection, key) is None
        assert await session.get(PaymentAccountTariffPlan, key[:2]) is None
        session.add(edition(group, AT, "b"))
        await session.flush()
        assert (await session.get(PaymentAccountTariffSelection, key)).option_key == "b"
