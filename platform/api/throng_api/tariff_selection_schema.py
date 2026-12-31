"""Database invariants shared by Alembic and metadata-created databases."""

from throng_api.account_tariff_schema import METADATA_CATALOGUE_RELATION, register_tariff_triggers
from throng_api.first_tariff_schema import (
    LOCK_BILLING_WRITES,
    POSTGRES_BILLING_WRITE_BODY,
    postgres_catalog_ddl,
    postgres_catalog_function,
    postgres_drop_table_guards,
    postgres_truncate_marker,
)
from throng_api.tariff_variations import MAX_VARIATION_NAME_BYTES

OWNERS = ("user", "payment_account")


def postgres_fields(column):
    # json_each decodes *every* key, even in an old scalar-only catalogue on
    # a non-UTF8 server. Remove complete JSON strings, including escaped
    # quotes, so punctuation inside a key cannot look like an object value.
    return rf"""CASE WHEN getdatabaseencoding() = 'UTF8'
        OR regexp_replace({column}::text, $re$"(?:[^"\\]|\\.)*"$re$, '', 'g') ~ $re$:\s*\{{$re$
        THEN {column} ELSE '{{}}'::json END"""


def selection_function(name, body):
    # A schema rename leaves a function's static search_path pointing at the
    # former name. Scope the current trigger schema to this call only.
    return postgres_catalog_function(
        f"{name}()",
        "trigger",
        f"""BEGIN
            PERFORM pg_catalog.set_config('search_path',
                'pg_catalog, ' || pg_catalog.quote_ident(TG_TABLE_SCHEMA) || ', pg_temp', true);
            {body}
        END;""",
        search_schema=None,
    )


def selection_ddl(owner, *, schema=None):
    """Seed in the assignment transaction, including assignments made by other triggers."""
    parent = f"{owner}_tariff_plans"
    child = f"{owner}_tariff_selections"
    column = f"{owner}_id"
    sqlite = []
    # Only UPDATE changes a choice independently. Inserts and deletes belong to
    # the parent assignment and must keep its lock order during FK cascades.
    # A metadata drop can retire the account catalogue independently of
    # user selections. Reuse the lock logic without sharing function lifetime.
    guard = f"lock_{child}"
    postgres = [
        selection_function(guard, POSTGRES_BILLING_WRITE_BODY),
        f"CREATE TRIGGER {LOCK_BILLING_WRITES} BEFORE UPDATE ON %1$I.{child} "
        f"FOR EACH STATEMENT EXECUTE FUNCTION %1$I.{guard}()",
        postgres_truncate_marker(child, routine=guard),
    ]
    drop_sqlite = []
    drop_postgres = [postgres_drop_table_guards(child), f"DROP FUNCTION IF EXISTS %1$I.{guard}()"]

    def trigger(table, name, event, sqlite_body, pg_body, *, level="ROW"):
        name = f"{name}_{table}"
        if sqlite_body is not None:
            sqlite.append(
                f"CREATE TRIGGER IF NOT EXISTS {name} {event} ON {table} BEGIN {sqlite_body} END"
            )
            drop_sqlite.append(f"DROP TRIGGER IF EXISTS {name}")
        postgres.extend(
            (
                selection_function(name, pg_body),
                f"CREATE TRIGGER {name} {event} ON %1$I.{table} FOR EACH {level} EXECUTE FUNCTION %1$I.{name}()",
            )
        )
        drop_postgres.extend(
            (
                f"DROP TRIGGER IF EXISTS {name} ON %1$I.{table}",
                f"DROP FUNCTION IF EXISTS %1$I.{name}()",
            )
        )

    # The immutable type determines the required choices. A missing plan
    # value must fail the assignment rather than silently omitting a choice.
    seed = f"""INSERT INTO {child} ({column}, tariff_plan_type_id, variation, option_key)
        SELECT NEW.{column}, NEW.tariff_plan_type_id, field.key, {{default}}
        FROM tariff_plans plan JOIN tariff_plan_types t ON t.id = plan.tariff_plan_type_id,
            json_each({{fields}}) AS field
        WHERE plan.id = NEW.tariff_plan_id AND {{is_object}};"""
    trigger(
        parent,
        "seed",
        "AFTER INSERT",
        seed.format(
            fields="t.field_types",
            default="""(SELECT json_extract(v.value, '$.default') FROM json_each(plan.field_values) v
                WHERE v.key = field.key AND v.type = 'object')""",
            is_object="field.type = 'object'",
        ),
        seed.format(
            fields=postgres_fields("t.field_types"),
            default="plan.field_values->field.key->>'default'",
            is_object="json_typeof(field.value) = 'object'",
        )
        + " RETURN NEW;",
    )

    def reject(table, name, event, condition, message):
        trigger(
            table,
            name,
            event,
            f"SELECT RAISE(ABORT, '{message}') WHERE " + condition[0] + ";",
            f"IF {condition[1]} THEN RAISE EXCEPTION '{message}' USING ERRCODE = '23514'; END IF; RETURN NEW;",
        )

    # An ordinary reassignment has no mapping policy for a free variation.
    # Never carry stale choices into another plan or silently reset them.
    change = """NEW.tariff_plan_id <> OLD.tariff_plan_id AND EXISTS (
        SELECT 1 FROM tariff_plans AS plan, json_each({}) AS field
        WHERE plan.id IN (OLD.tariff_plan_id, NEW.tariff_plan_id) AND {})"""
    reject(
        parent,
        "protect",
        "BEFORE UPDATE",
        (
            change.format("plan.field_values", "field.type = 'object'"),
            change.format(
                postgres_fields("plan.field_values"), "json_typeof(field.value) = 'object'"
            ),
        ),
        "Changing plans with variations requires an explicit transition",
    )
    link = f"link.{column} = OLD.{column} AND link.tariff_plan_type_id = OLD.tariff_plan_type_id"
    present = f"EXISTS (SELECT 1 FROM {parent} link WHERE {link})"
    # A PostgreSQL FK cascade runs inside the parent trigger. A writable CTE
    # may already have reused the key by then, before seeding the new choices.
    trigger(
        child,
        "keep",
        "BEFORE DELETE",
        f"SELECT RAISE(ABORT, 'Tariff selection required') WHERE {present};",
        f"""IF pg_trigger_depth() = 1 AND {present} THEN
            RAISE EXCEPTION 'Tariff selection required' USING ERRCODE = '23514';
        END IF; RETURN OLD;""",
    )
    # PostgreSQL bypasses row triggers on TRUNCATE. Check after all tables
    # in the statement have been cleared so a joint catalogue reload works.
    trigger(
        child,
        "keep_on_truncate",
        "AFTER TRUNCATE",
        None,
        f"""IF EXISTS (
            SELECT 1 FROM {parent} link JOIN tariff_plan_types t ON t.id = link.tariff_plan_type_id,
                json_each({postgres_fields("t.field_types")}) field WHERE json_typeof(field.value) = 'object'
        ) THEN RAISE EXCEPTION 'Tariff selection required' USING ERRCODE = '23514';
        END IF; RETURN NULL;""",
        level="STATEMENT",
    )
    invalid = f"""NOT EXISTS (
        SELECT 1 FROM {parent} link JOIN tariff_plans plan ON plan.id = link.tariff_plan_id,
        {{options}} AS opt
        WHERE link.{column} = NEW.{column} AND link.tariff_plan_type_id = NEW.tariff_plan_type_id
            AND {{matches}})"""
    invalid_choice = (
        invalid.format(
            options="""json_each(plan.field_values) field,
            json_each(CASE WHEN field.type = 'object' THEN field.value END, '$.options')""",
            matches="field.key = NEW.variation AND json_extract(opt.value, '$.key') = NEW.option_key",
        ),
        invalid.format(
            options="json_array_elements(plan.field_values->NEW.variation->'options')",
            matches="opt.value->>'key' = NEW.option_key",
        ),
    )
    reject(child, "validate_new", "BEFORE INSERT", invalid_choice, "Invalid tariff selection")
    # Only an FK cascade can move a choice. Its old assignment is already
    # gone. Otherwise SQLite UPDATE OR REPLACE could leave that link empty.
    moved = f"(NEW.{column} <> OLD.{column} OR NEW.tariff_plan_type_id <> OLD.tariff_plan_type_id)"
    invalid_move = f"NEW.variation <> OLD.variation OR ({moved} AND {present})"
    reject(
        child,
        "validate",
        "BEFORE UPDATE",
        tuple(f"{invalid_move} OR {check}" for check in invalid_choice),
        "Invalid tariff selection",
    )
    if owner == "user":
        for table, column_name, collision in (
            ("tariff_plan_types", "field_types", "id = NEW.id"),
            (
                "tariff_plans",
                "field_values",
                """id = NEW.id OR (
                tariff_plan_type_id = NEW.tariff_plan_type_id AND published_at = NEW.published_at)""",
            ),
        ):
            reject(table, "immutable", "BEFORE UPDATE", ("1", "TRUE"), "Tariffs are immutable")
            # PostgreSQL json accepts escaped text it cannot later extract.
            # Check new variations at publication, before they can break registration.
            fields = postgres_fields("NEW." + column_name)
            trigger(
                table,
                "encoding",
                "BEFORE INSERT",
                None,
                f"""
                IF getdatabaseencoding() <> 'UTF8' THEN
                    PERFORM ({fields})::jsonb;
                    IF EXISTS (
                        SELECT 1 FROM json_each({fields}) AS field GROUP BY field.key
                        HAVING count(*) > 1 OR (octet_length(field.key) > {MAX_VARIATION_NAME_BYTES}
                            AND bool_or(json_typeof(field.value) = 'object'))
                    ) THEN
                        RAISE data_exception;
                    END IF;
                END IF;
                RETURN NEW;
                EXCEPTION WHEN data_exception THEN
                    RAISE EXCEPTION 'Variation incompatible with database encoding'
                        USING ERRCODE = '23514', CONSTRAINT = 'tariff_variation_encoding';""",
            )
            # SQLite propagates outer OR REPLACE into inner OR IGNORE. Only
            # REPLACE writes the same key twice. Abort undoes both changes.
            # If a fresh metadata DB has no coordination row, IGNORE inserts
            # once. Remove that temporary row before continuing the import.
            name = f"immutable_insert_{table}"
            sqlite.append(f"""CREATE TRIGGER IF NOT EXISTS {name} BEFORE INSERT ON {table}
                WHEN EXISTS (SELECT 1 FROM {table} WHERE {collision})
                BEGIN
                    INSERT OR IGNORE INTO coordination (id, revision) VALUES (1, 0), (1, 0);
                    SELECT RAISE(ABORT, 'Tariffs are immutable') WHERE changes() = 2;
                    DELETE FROM coordination WHERE id = 1 AND changes() = 1;
                END""")
            drop_sqlite.append(f"DROP TRIGGER IF EXISTS {name}")

    def ddl(statements, before=""):
        return postgres_catalog_ddl(
            *statements, schema=schema, relation=METADATA_CATALOGUE_RELATION, before=before
        )

    # An autocommit metadata build may fail after creating the tables. Each
    # PostgreSQL trigger group is a single atomic DO block, identified by seed.
    installed = f"""IF billing_schema IS NULL OR EXISTS (
        SELECT 1 FROM pg_catalog.pg_trigger
        WHERE tgrelid = pg_catalog.to_regclass(pg_catalog.format('%I.{parent}', billing_schema))
            AND tgname = 'seed_{parent}'
    ) THEN RETURN; END IF;"""
    return (
        {"sqlite": tuple(sqlite), "postgresql": (ddl(postgres, before=installed),)},
        {"sqlite": tuple(drop_sqlite), "postgresql": (ddl(drop_postgres),)},
    )


def register_selection_triggers(table, owner):
    create, drop = selection_ddl(owner)
    register_tariff_triggers(table, create, drop, retry=create)
