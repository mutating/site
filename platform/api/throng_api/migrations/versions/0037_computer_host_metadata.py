"""Store the host OS and architecture reported at registration.

Revision ID: 0037
Revises: 0036
"""

import sqlalchemy as sa
from alembic import op

from throng_api.migrations.billing import billing_migration_schema

revision = "0037"
down_revision = "0036"
branch_labels = None
depends_on = None

HOST_COLUMNS = ("host_os", "host_architecture")


def upgrade():
    with billing_migration_schema(op.get_bind(), op.get_context(), lock_timeout="1ms") as (
        schema,
        _,
    ):
        for name in HOST_COLUMNS:
            op.add_column("computers", sa.Column(name, sa.String(40), nullable=True), schema=schema)


def downgrade():
    with billing_migration_schema(op.get_bind(), op.get_context(), lock_timeout="1ms") as (
        schema,
        _,
    ):
        for name in HOST_COLUMNS:
            op.drop_column("computers", name, schema=schema)
