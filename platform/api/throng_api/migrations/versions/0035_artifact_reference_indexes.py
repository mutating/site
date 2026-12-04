"""Index artifact references used by owner cleanup and execution lookups.

Revision ID: 0035
Revises: 0034
"""

from alembic import op

from throng_api.migrations.billing import billing_migration_schema

revision = "0035"
down_revision = "0034"
branch_labels = None
depends_on = None

INDEXES = (
    ("ix_isolates_state_artifact_id", "isolates", "state_artifact_id"),
    ("ix_ci_routes_state_artifact_id", "ci_routes", "state_artifact_id"),
    ("ix_command_results_stdout_artifact_id", "command_results", "stdout_artifact_id"),
    ("ix_command_results_stderr_artifact_id", "command_results", "stderr_artifact_id"),
    ("ix_agent_tasks_artifact_id", "agent_tasks", "artifact_id"),
)


def upgrade():
    connection = op.get_bind()
    with billing_migration_schema(connection, op.get_context(), lock_timeout="1ms") as (
        schema,
        _,
    ):
        for name, table, column in INDEXES:
            op.create_index(op.f(name), table, [column], schema=schema)


def downgrade():
    connection = op.get_bind()
    with billing_migration_schema(connection, op.get_context(), lock_timeout="1ms") as (
        schema,
        _,
    ):
        for name, table, _ in reversed(INDEXES):
            op.drop_index(op.f(name), table_name=table, schema=schema)
