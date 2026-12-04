"""Replace hardware attestation with client-generated device identities.

Revision ID: 0028
Revises: 0027

Existing certified computers keep their device row and gain an account
association. Pending enrollments keep their installation UUID as a device key
so they can still finish after the upgrade.
"""

from uuid import UUID, uuid4

import sqlalchemy as sa
from alembic import op

from throng_api.migrations.device_links import legacy_device_link

revision = "0028"
down_revision = "0027"
branch_labels = None
depends_on = None


def upgrade():
    connection = op.get_bind()
    if connection.dialect.name == "sqlite":
        connection.exec_driver_sql("BEGIN IMMEDIATE")
    op.drop_table("device_certificates")
    op.drop_table("protocol_nonces")
    op.rename_table("physical_devices", "devices")
    with op.batch_alter_table("devices") as batch:
        batch.alter_column("identity_hash", new_column_name="client_key")

    op.create_table(
        "device_accounts",
        sa.Column(
            "device_id", sa.Uuid(as_uuid=False), sa.ForeignKey("devices.id"), primary_key=True
        ),
        sa.Column("user_id", sa.Uuid(as_uuid=False), sa.ForeignKey("users.id"), primary_key=True),
        sa.Column("first_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False, index=True),
    )

    with op.batch_alter_table("computers") as batch:
        batch.drop_column("certificate_sha256")
        batch.drop_column("legacy_transfer_user_id")
        batch.drop_column("legacy_transfer_pending")

    with op.batch_alter_table("agent_mutations") as batch:
        batch.drop_column("certificate_sha256")

    with op.batch_alter_table("agent_enrollments") as batch:
        batch.add_column(sa.Column("device_id", sa.Uuid(as_uuid=False)))

    sqlite = connection.dialect.name == "sqlite"
    # SQLite can contain legacy UUID spellings. Keep the actual stored keys in
    # foreign-key values. PostgreSQL already compares UUIDs by their value.
    uuid = sa.String() if sqlite else sa.Uuid(as_uuid=False)
    devices = sa.table(
        "devices",
        sa.column("id", uuid),
        sa.column("client_key", sa.String()),
        sa.column("created_at", sa.DateTime(timezone=True)),
    )
    enrollments = sa.table(
        "agent_enrollments",
        sa.column("id", uuid),
        sa.column("actor_id", uuid),
        sa.column("installation_id", uuid),
        sa.column("device_id", uuid),
    )
    users = sa.table("users", sa.column("id", uuid))
    # The old enrollment table allowed attempts to outlive account deletion.
    connection.execute(
        enrollments.delete().where(enrollments.c.actor_id.not_in(sa.select(users.c.id)))
    )
    computers = sa.table(
        "computers",
        sa.column("device_id", uuid),
        sa.column("registered_by_user_id", uuid),
        sa.column("connected_user_id", uuid),
    )
    accounts = sa.table(
        "device_accounts",
        sa.column("device_id", uuid),
        sa.column("user_id", uuid),
        sa.column("first_seen_at", sa.DateTime(timezone=True)),
        sa.column("last_seen_at", sa.DateTime(timezone=True)),
    )
    seen_accounts = set()

    def link_account(device, user):
        key = (device, user)
        if (
            key in seen_accounts
            or connection.scalar(sa.select(users.c.id).where(users.c.id == user)) is None
        ):
            return
        seen_accounts.add(key)
        connection.execute(
            accounts.insert().values(
                device_id=device,
                user_id=user,
                first_seen_at=sa.func.now(),
                last_seen_at=sa.func.now(),
            )
        )

    known_devices = {}
    for row in connection.execute(
        sa.select(enrollments.c.id, enrollments.c.actor_id, enrollments.c.installation_id)
    ).all():
        if not row.installation_id:
            continue
        try:
            installation = str(UUID(str(row.installation_id)))
        except ValueError:
            installation = str(row.installation_id).lower()
        device = known_devices.get(installation)
        if device is None:
            device = connection.execute(
                sa.select(devices.c.id).where(devices.c.client_key == installation)
            ).scalar_one_or_none()
            if device is None:
                identifier = uuid4()
                device = identifier.hex if sqlite else str(identifier)
                connection.execute(
                    devices.insert().values(
                        id=device, client_key=installation, created_at=sa.func.now()
                    )
                )
            known_devices[installation] = device
        connection.execute(
            enrollments.update().where(enrollments.c.id == row.id).values(device_id=device)
        )
        link_account(device, row.actor_id)

    for row in connection.execute(
        sa.select(
            devices.c.id.label("device_id"),
            computers.c.registered_by_user_id,
            computers.c.connected_user_id,
        ).select_from(computers.join(devices, legacy_device_link(connection, computers, devices)))
    ):
        for user_id in {row.registered_by_user_id, row.connected_user_id} - {None}:
            link_account(row.device_id, user_id)

    with op.batch_alter_table("agent_enrollments") as batch:
        for name in (
            "installation_id",
            "acme_secret",
            "account_jwk",
            "order_created",
            "challenge_token",
            "attested_key",
            "identity_hash",
            "certificate_sha256",
            "csr_sha256",
        ):
            batch.drop_column(name)
        batch.alter_column("device_id", nullable=False)
        batch.create_foreign_key(
            "fk_agent_enrollments_device_id_devices", "devices", ["device_id"], ["id"]
        )


def downgrade():
    # Recreating the removed trust material is intentionally impossible. The
    # downgrade restores the schema shape with nullable legacy fields so an
    # operator can restore a pre-0028 backup when attestation is required.
    connection = op.get_bind()
    if connection.dialect.name == "sqlite":
        connection.exec_driver_sql("BEGIN IMMEDIATE")
    # Preserve the durable device key as the old installation key. Without it
    # an upgrade after a schema-only downgrade could not rebuild device_id for
    # enrollments created after 0028.
    installations = dict(
        connection.execute(
            sa.text(
                "SELECT enrollments.id, devices.client_key "
                "FROM agent_enrollments AS enrollments "
                "JOIN devices ON devices.id = enrollments.device_id"
            )
        ).all()
    )
    with op.batch_alter_table("agent_enrollments") as batch:
        batch.drop_constraint("fk_agent_enrollments_device_id_devices", type_="foreignkey")
        batch.drop_column("device_id")
        batch.add_column(sa.Column("installation_id", sa.Uuid(as_uuid=False)))
        batch.add_column(sa.Column("acme_secret", sa.String(length=64)))
        batch.add_column(sa.Column("account_jwk", sa.JSON()))
        batch.add_column(sa.Column("order_created", sa.Boolean()))
        batch.add_column(sa.Column("challenge_token", sa.String(length=64)))
        batch.add_column(sa.Column("attested_key", sa.LargeBinary()))
        batch.add_column(sa.Column("identity_hash", sa.String(length=64)))
        batch.add_column(sa.Column("certificate_sha256", sa.String(length=64)))
        batch.add_column(sa.Column("csr_sha256", sa.String(length=64)))
    for enrollment_id, installation in installations.items():
        connection.execute(
            sa.text("UPDATE agent_enrollments SET installation_id = :installation WHERE id = :id"),
            {"installation": installation, "id": enrollment_id},
        )
    op.drop_table("device_accounts")
    with op.batch_alter_table("devices") as batch:
        batch.alter_column("client_key", new_column_name="identity_hash")
    op.rename_table("devices", "physical_devices")
    with op.batch_alter_table("computers") as batch:
        batch.add_column(sa.Column("certificate_sha256", sa.String(length=64)))
        batch.add_column(sa.Column("legacy_transfer_user_id", sa.Uuid(as_uuid=False)))
        batch.add_column(
            sa.Column(
                "legacy_transfer_pending", sa.Boolean(), nullable=False, server_default=sa.false()
            )
        )
        batch.create_foreign_key(
            "fk_computers_legacy_transfer_user_id_users",
            "users",
            ["legacy_transfer_user_id"],
            ["id"],
            ondelete="SET NULL",
        )
    with op.batch_alter_table("agent_mutations") as batch:
        batch.add_column(sa.Column("certificate_sha256", sa.String(length=64)))
    op.create_table(
        "device_certificates",
        sa.Column("sha256", sa.String(length=64), primary_key=True),
        sa.Column("device_id", sa.Uuid(as_uuid=False), sa.ForeignKey("physical_devices.id")),
        sa.Column("enrollment_id", sa.Uuid(as_uuid=False), nullable=False, unique=True),
        sa.Column("pem", sa.LargeBinary(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True)),
    )
    op.create_table(
        "protocol_nonces",
        sa.Column("namespace", sa.String(length=80), primary_key=True),
        sa.Column("value", sa.String(length=64), primary_key=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False, index=True),
    )
