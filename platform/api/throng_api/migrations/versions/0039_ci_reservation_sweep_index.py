"""Index the CI reservation sweep by its cleanup marker.

Revision ID: 0039
Revises: 0038
"""

import sqlalchemy as sa
from alembic import op

from throng_api.migrations.billing import billing_migration_schema

revision = "0039"
down_revision = "0038"
branch_labels = None
depends_on = None

INDEX_NAME = "ix_ci_reservations_cleaned_at"


def _index_names(connection, schema):
    return {
        index["name"]
        for index in sa.inspect(connection).get_indexes("ci_reservations", schema=schema)
    }


def upgrade():
    connection = op.get_bind()
    with billing_migration_schema(connection, op.get_context(), lock_timeout="1ms") as (
        schema,
        _,
    ):
        # A hotfix may have created the index before this revision was applied.
        if INDEX_NAME not in _index_names(connection, schema):
            op.create_index(
                INDEX_NAME,
                "ci_reservations",
                ["cleaned_at"],
                schema=schema,
            )


def downgrade():
    connection = op.get_bind()
    with billing_migration_schema(connection, op.get_context(), lock_timeout="1ms") as (
        schema,
        _,
    ):
        if INDEX_NAME in _index_names(connection, schema):
            op.drop_index(
                INDEX_NAME,
                table_name="ci_reservations",
                schema=schema,
            )
