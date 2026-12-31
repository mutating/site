"""Direct transfer metadata and command receipts for peer-managed isolates."""

import sqlalchemy as sa
from alembic import op
from alembic.util import CommandError

from throng_api.migrations.billing import billing_migration_schema

revision = "0042"
down_revision = "0041"
branch_labels = None
depends_on = None


def stored_state(schema, *, nullable):
    with op.batch_alter_table("isolates", schema=schema) as batch:
        batch.alter_column(
            "state_artifact_id", existing_type=sa.Uuid(as_uuid=False), nullable=nullable
        )


def upgrade():
    with billing_migration_schema(op.get_bind(), op.get_context(), lock_timeout="1ms") as (
        schema,
        _,
    ):
        key_prefix = f"{schema}." if schema is not None else ""
        stored_state(schema, nullable=True)
        op.create_table(
            "direct_exchanges",
            sa.Column("isolate_id", sa.Uuid(as_uuid=False), primary_key=True),
            sa.Column("principal_key", sa.String(64), nullable=False),
            sa.Column("size", sa.BigInteger(), nullable=False),
            sa.Column("sha256", sa.String(64), nullable=False),
            sa.Column("client_candidates", sa.JSON(), nullable=False),
            sa.Column("transfer_timeout", sa.Integer(), nullable=False),
            sa.Column("provisioning_timeout", sa.Integer(), nullable=False),
            sa.Column("limit", sa.BigInteger(), nullable=False),
            sa.Column("ticket", sa.String(64)),
            sa.Column("candidates", sa.JSON()),
            sa.Column("certificate", sa.Text()),
            sa.Column("transport", sa.String(4)),
            sa.ForeignKeyConstraint(
                ["isolate_id"], [f"{key_prefix}isolates.id"], ondelete="CASCADE"
            ),
            schema=schema,
        )
        op.create_table(
            "direct_events",
            sa.Column("isolate_id", sa.Uuid(as_uuid=False), primary_key=True),
            sa.Column("id", sa.Uuid(as_uuid=False), primary_key=True),
            sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("finished_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("status", sa.String(24), nullable=False),
            sa.Column("returncode", sa.Integer()),
            sa.Column("sent_bytes", sa.BigInteger(), nullable=False),
            sa.Column("received_bytes", sa.BigInteger(), nullable=False),
            sa.Column("transport", sa.String(4), nullable=False),
            sa.ForeignKeyConstraint(
                ["isolate_id"], [f"{key_prefix}direct_exchanges.isolate_id"], ondelete="CASCADE"
            ),
            schema=schema,
        )


def downgrade():
    with billing_migration_schema(op.get_bind(), op.get_context(), lock_timeout="1ms") as (
        schema,
        _,
    ):
        isolates = sa.table("isolates", sa.column("state_artifact_id"), schema=schema)
        if op.get_bind().scalar(
            sa.select(sa.exists().where(isolates.c.state_artifact_id.is_(None)))
        ):
            raise CommandError(
                "Direct isolates have no server-side archive. Restore a pre-0042 backup."
            )
        op.drop_table("direct_events", schema=schema)
        op.drop_table("direct_exchanges", schema=schema)
        stored_state(schema, nullable=False)
