"""Keep retired installation identities and recognize their last agent key."""

import sqlalchemy as sa
from alembic import op
from alembic.util import CommandError

from throng_api.migrations.billing import billing_migration_schema

revision = "0040"
down_revision = "0039"
branch_labels = None
depends_on = None

TABLE = "computer_connections"
INDEX = "ix_computer_connections_credential_hash"


def upgrade():
    connection = op.get_bind()
    with billing_migration_schema(connection, op.get_context(), lock_timeout="1ms") as (schema, _):
        op.add_column(TABLE, sa.Column("forgotten_at", sa.DateTime(timezone=True)), schema=schema)
        op.add_column(TABLE, sa.Column("credential_hash", sa.String(64)), schema=schema)
        # Ownership changes may remove the live key before the account forgets the device.
        states = sa.table(
            TABLE, sa.column("computer_id"), sa.column("credential_hash"), schema=schema
        )
        keys = sa.table(
            "agent_credentials", sa.column("computer_id"), sa.column("token_hash"), schema=schema
        )
        connection.execute(
            states.update().values(
                credential_hash=sa.select(keys.c.token_hash)
                .where(keys.c.computer_id == states.c.computer_id)
                .scalar_subquery()
            )
        )
        op.create_index(op.f(INDEX), TABLE, ["credential_hash"], schema=schema)


def downgrade():
    with billing_migration_schema(op.get_bind(), op.get_context(), lock_timeout="1ms") as (
        schema,
        _,
    ):
        # Transactional DROP INDEX takes the table lock before the check.
        # SQLite already holds BEGIN IMMEDIATE. Refusal rolls back the DDL.
        op.drop_index(op.f(INDEX), table_name=TABLE, schema=schema)
        states = sa.table(TABLE, sa.column("forgotten_at"), schema=schema)
        if op.get_bind().scalar(sa.select(sa.exists().where(states.c.forgotten_at.is_not(None)))):
            raise CommandError(
                "Cannot downgrade forgotten installations. Restore a pre-0040 backup."
            )
        op.drop_column(TABLE, "credential_hash", schema=schema)
        op.drop_column(TABLE, "forgotten_at", schema=schema)
