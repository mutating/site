"""Index the legacy SQLite membership check used twice per relay upload."""

import sqlalchemy as sa
from alembic import op

from throng_api.migrations.billing import billing_migration_schema

revision = "0043"
down_revision = "0042"
branch_labels = None
depends_on = None

INDEX = "ix_memberships_user_uuid"


def upgrade():
    with billing_migration_schema(op.get_bind(), op.get_context(), lock_timeout="1ms"):
        if op.get_bind().dialect.name == "sqlite":
            value = sa.cast(sa.column("user_id"), sa.String)
            for token in ("urn:uuid:", "-", "{", "}"):
                value = sa.func.replace(value, token, "")
            op.create_index(INDEX, "memberships", [sa.func.lower(value)])


def downgrade():
    with billing_migration_schema(op.get_bind(), op.get_context(), lock_timeout="1ms"):
        if op.get_bind().dialect.name == "sqlite":
            op.drop_index(INDEX, table_name="memberships")
