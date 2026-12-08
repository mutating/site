"""Persist exact GitHub Actions jobs and completed webhook attempts.

Revision ID: 0038
Revises: 0037
"""

import sqlalchemy as sa
from alembic import op

from throng_api.migrations.billing import billing_migration_schema

revision = "0038"
down_revision = "0037"
branch_labels = None
depends_on = None


def upgrade():
    with billing_migration_schema(op.get_bind(), op.get_context(), lock_timeout="1ms") as (
        schema,
        _,
    ):
        columns = (
            sa.Column("github_job_id", sa.BigInteger(), nullable=True),
            sa.Column("github_assignment_deadline", sa.DateTime(timezone=True), nullable=True),
            sa.Column("github_created_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("github_started_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("github_completed_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("github_pending_conclusion", sa.String(50), nullable=True),
            sa.Column("github_outcome_deadline", sa.DateTime(timezone=True), nullable=True),
            sa.Column("check_requested", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column(
                "runner_cleanup_pending", sa.Boolean(), nullable=False, server_default=sa.false()
            ),
        )
        for column in columns:
            op.add_column("ci_reservations", column, schema=schema)
        op.add_column(
            "github_deliveries",
            sa.Column("completed_attempt", sa.String(72), nullable=True),
            schema=schema,
        )
        op.create_index(
            "ix_github_deliveries_completed_attempt",
            "github_deliveries",
            ["completed_attempt"],
            schema=schema,
        )


def downgrade():
    with billing_migration_schema(op.get_bind(), op.get_context(), lock_timeout="1ms") as (
        schema,
        _,
    ):
        op.drop_index(
            "ix_github_deliveries_completed_attempt", table_name="github_deliveries", schema=schema
        )
        op.drop_column("github_deliveries", "completed_attempt", schema=schema)
        for column in (
            "runner_cleanup_pending",
            "check_requested",
            "github_outcome_deadline",
            "github_pending_conclusion",
            "github_completed_at",
            "github_started_at",
            "github_created_at",
            "github_assignment_deadline",
            "github_job_id",
        ):
            op.drop_column("ci_reservations", column, schema=schema)
