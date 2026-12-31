"""Immutable tariff catalogue and one persisted choice per assigned variation."""

import sqlalchemy as sa
from alembic import op
from alembic.util import CommandError

from throng_api.migrations.billing import billing_migration_schema
from throng_api.tariff_selection_schema import OWNERS, postgres_fields, selection_ddl

revision = "0044"
down_revision = "0043"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    with billing_migration_schema(bind, op.get_context(), lock_timeout="1ms") as (schema, prefix):
        # All existing plans contain only scalars and require no selection rows.
        for owner in OWNERS:
            parent = (schema + "." if schema is not None else "") + f"{owner}_tariff_plans"
            column = f"{owner}_id"
            op.create_table(
                f"{owner}_tariff_selections",
                sa.Column(column, sa.Uuid(), primary_key=True),
                sa.Column("tariff_plan_type_id", sa.Uuid(), primary_key=True),
                sa.Column("variation", sa.Text(), primary_key=True),
                sa.Column("option_key", sa.Text(), nullable=False),
                sa.ForeignKeyConstraint(
                    [column, "tariff_plan_type_id"],
                    [f"{parent}.{column}", f"{parent}.tariff_plan_type_id"],
                    ondelete="CASCADE",
                    onupdate="CASCADE",
                ),
                schema=schema,
            )
            create, _ = selection_ddl(owner, schema=schema)
            for sql in create[bind.dialect.name]:
                bind.execute(sa.DDL(sql.replace("%", "%%")))


def downgrade():
    bind = op.get_bind()
    with billing_migration_schema(bind, op.get_context(), lock_timeout="1ms") as (schema, prefix):
        table = f"{prefix}tariff_plan_types"
        if schema is not None:
            bind.exec_driver_sql(f"LOCK TABLE {table} IN SHARE MODE NOWAIT")
        fields, predicate = {
            "sqlite": ("t.field_types", "field.type = 'object'"),
            "postgresql": (postgres_fields("t.field_types"), "json_typeof(field.value) = 'object'"),
        }[bind.dialect.name]
        if bind.exec_driver_sql(
            f"SELECT 1 FROM {table} t, json_each({fields}) field WHERE {predicate} LIMIT 1"
        ).first():
            raise CommandError("Cannot downgrade a catalogue with tariff variations")
        for owner in OWNERS:
            _, drop = selection_ddl(owner, schema=schema)
            for sql in drop[bind.dialect.name]:
                bind.execute(sa.DDL(sql.replace("%", "%%")))
            op.drop_table(f"{owner}_tariff_selections", schema=schema)
