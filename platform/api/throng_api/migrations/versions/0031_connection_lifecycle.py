"""Retain retired computer identities and bound cancellation records by time."""

import sqlalchemy as sa
from alembic import op
from alembic.util import CommandError

revision = "0031"
down_revision = "0030"
branch_labels = None
depends_on = None
DEADLINE_INDEX = "ix_cancelled_connection_attempts_expires_at"
ACTIVE_REGISTRANT = "ck_computers_registered_while_active"


def upgrade():
    connection = op.get_bind()
    if connection.dialect.name == "sqlite":
        connection.exec_driver_sql("BEGIN IMMEDIATE")
    with op.batch_alter_table("computers") as batch:
        batch.add_column(sa.Column("deleted_at", sa.DateTime(timezone=True)))
        batch.alter_column("registered_by_user_id", existing_type=sa.Uuid(), nullable=True)
        batch.create_check_constraint(
            op.f(ACTIVE_REGISTRANT), "deleted_at IS NOT NULL OR registered_by_user_id IS NOT NULL"
        )
    computers = sa.table(
        "computers",
        sa.column("id"),
        sa.column("runtime"),
        sa.column("connection_revision"),
        sa.column("enabled", sa.Boolean()),
        sa.column("deleted_at"),
        sa.column("registered_by_user_id"),
    )
    owners = sa.table("computer_ownerships", sa.column("computer_id"))
    # Keep the history retired by 0030 without blocking the former registrant's account deletion.
    connection.execute(
        computers.update()
        .where(
            computers.c.runtime == "powercell-ubuntu-arm64-v1",
            computers.c.connection_revision.is_(None),
            computers.c.enabled.is_(False),
            ~sa.exists().where(owners.c.computer_id == computers.c.id),
        )
        .values(deleted_at=sa.func.now(), registered_by_user_id=None)
    )
    resources = sa.table("computer_resources", sa.column("computer_id"))
    # The ledger already holds the snapshots. Remove the retired live inventory.
    removed = sa.select(computers.c.id).where(computers.c.deleted_at.is_not(None))
    connection.execute(resources.delete().where(resources.c.computer_id.in_(removed)))
    op.add_column(
        "cancelled_connection_attempts", sa.Column("expires_at", sa.DateTime(timezone=True))
    )
    op.add_column(
        "coordination", sa.Column("connection_expired_through", sa.DateTime(timezone=True))
    )
    op.create_index(DEADLINE_INDEX, "cancelled_connection_attempts", ["expires_at"])


def downgrade():
    connection = op.get_bind()
    if connection.dialect.name == "sqlite":
        connection.exec_driver_sql("BEGIN IMMEDIATE")
    elif connection.dialect.name == "postgresql":
        connection.exec_driver_sql(
            "LOCK TABLE coordination, computers, cancelled_connection_attempts "
            "IN ACCESS EXCLUSIVE MODE"
        )
    computers = sa.table("computers", sa.column("deleted_at"))
    coordination = sa.table("coordination", sa.column("connection_expired_through"))
    cancellations = sa.table("cancelled_connection_attempts", sa.column("expires_at"))
    retained_history = sa.select(
        sa.or_(
            sa.exists().where(computers.c.deleted_at.is_not(None)),
            sa.exists().where(coordination.c.connection_expired_through.is_not(None)),
            sa.exists().where(cancellations.c.expires_at.is_not(None)),
        )
    )
    if connection.scalar(retained_history):
        raise CommandError(
            "Cannot downgrade retained connection history. Restore a pre-0031 backup."
        )
    op.drop_index(DEADLINE_INDEX, table_name="cancelled_connection_attempts")
    with op.batch_alter_table("coordination") as batch:
        batch.drop_column("connection_expired_through")
    with op.batch_alter_table("cancelled_connection_attempts") as batch:
        batch.drop_column("expires_at")
    with op.batch_alter_table("computers") as batch:
        batch.drop_constraint(op.f(ACTIVE_REGISTRANT), type_="check")
        batch.alter_column("registered_by_user_id", existing_type=sa.Uuid(), nullable=False)
        batch.drop_column("deleted_at")
