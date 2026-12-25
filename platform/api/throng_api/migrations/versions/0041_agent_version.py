"""Retain the session version so scheduling respects a new release floor."""

import sqlalchemy as sa
from alembic import op

from throng_api.migrations.billing import billing_migration_schema

revision = "0041"
down_revision = "0040"
branch_labels = None
depends_on = None


def upgrade():
    with billing_migration_schema(op.get_bind(), op.get_context(), lock_timeout="1ms") as (
        schema,
        _,
    ):
        op.add_column("computers", sa.Column("agent_version", sa.Text()), schema=schema)


def downgrade():
    with billing_migration_schema(op.get_bind(), op.get_context(), lock_timeout="1ms") as (
        schema,
        _,
    ):
        op.drop_column("computers", "agent_version", schema=schema)
