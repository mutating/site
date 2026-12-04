"""Track the user who issued each agent credential for offboarding revocation.

Revision ID: 0036
Revises: 0035
"""

import sqlalchemy as sa
from alembic import op

from throng_api.migrations.billing import billing_migration_schema

revision = "0036"
down_revision = "0035"
branch_labels = None
depends_on = None

INDEX = "ix_agent_credentials_created_by_user_id"
FOREIGN_KEY = "fk_agent_credentials_created_by_user_id_users"


def upgrade():
    connection = op.get_bind()
    with billing_migration_schema(connection, op.get_context(), lock_timeout="1ms") as (
        schema,
        _,
    ):
        with op.batch_alter_table("agent_credentials", schema=schema) as batch:
            batch.add_column(sa.Column("created_by_user_id", sa.Uuid(as_uuid=False), nullable=True))
            batch.add_column(sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True))
        # Historical issuers were not stored. Backfill only when the computer
        # is unpooled or personally owned by its registrant; a company-owned or
        # transferred computer stays NULL and uses the runtime legacy fallback.
        normalized = (
            "lower(replace(replace(replace(cast({value} as varchar), '-', ''), "
            "'{{', ''), '}}', ''))"
        )
        registered = normalized.format(
            value="(SELECT registered_by_user_id FROM computers "
            "WHERE computers.id = agent_credentials.computer_id)"
        )
        owner_user = normalized.format(value="computer_ownerships.user_id")
        connection.exec_driver_sql(
            "UPDATE agent_credentials SET created_by_user_id = ("
            "SELECT registered_by_user_id FROM computers "
            "WHERE computers.id = agent_credentials.computer_id"
            ") WHERE created_by_user_id IS NULL AND NOT EXISTS ("
            "SELECT 1 FROM computer_ownerships "
            "WHERE computer_ownerships.computer_id = agent_credentials.computer_id AND ("
            "computer_ownerships.company_id IS NOT NULL OR ("
            "computer_ownerships.user_id IS NOT NULL AND "
            f"{owner_user} != {registered})))"
        )
        with op.batch_alter_table("agent_credentials", schema=schema) as batch:
            batch.create_foreign_key(
                FOREIGN_KEY,
                "users",
                ["created_by_user_id"],
                ["id"],
                referent_schema=schema,
                ondelete="SET NULL",
            )
            batch.create_index(op.f(INDEX), ["created_by_user_id"], unique=False)


def downgrade():
    connection = op.get_bind()
    with billing_migration_schema(connection, op.get_context(), lock_timeout="1ms") as (
        schema,
        _,
    ):
        # An older server must never accept a bearer retired by the new server.
        credentials = sa.table("agent_credentials", sa.column("revoked_at"), schema=schema)
        connection.execute(credentials.delete().where(credentials.c.revoked_at.is_not(None)))
        with op.batch_alter_table("agent_credentials", schema=schema) as batch:
            batch.drop_index(op.f(INDEX))
            batch.drop_constraint(FOREIGN_KEY, type_="foreignkey")
            batch.drop_column("created_by_user_id")
            batch.drop_column("revoked_at")
