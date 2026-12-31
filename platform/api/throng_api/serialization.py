from pydantic import BaseModel, model_serializer
from sqlalchemy import inspect

from throng_api.models import Computer, visible_uuid

OWNER_FIELDS = {
    "id",
    "user_id",
    "company_id",
    "created_by",
    "created_by_user_id",
    "registered_by_user_id",
    "connected_user_id",
    "device_id",
    "computer_id",
    "pool_membership_id",
    "isolate_id",
    "ownership_id",
    "authorized_by",
    "actor_id",
    "my_membership_id",
    "invitee_user_id",
    "accepted_by_user_id",
}


def _visible_field(value):
    return visible_uuid(value) if isinstance(value, str) else value


class VisibleUUIDs(BaseModel):
    """Serialize internal SQLite stored-owner sentinels as canonical UUIDs."""

    @model_serializer(mode="wrap")
    def _serialize_visible(self, handler):
        return {
            key: _visible_field(item) if key in OWNER_FIELDS else item
            for key, item in handler(self).items()
        }


HIDDEN = {
    "ticket",
    "principal_key",
    "client_candidates",
    "candidates",
    "certificate",
    "password_hash",
    "token_hash",
    "agent_credential_id",
    "archived_revision",
    "storage_key",
    "avatar_data",
    "background_data",
    "avatar_file_id",
    "background_file_id",
    "file_id",
    "name_search",
    "credentials",
    "tokens",
    "state_hash",
    "session_hash",
    "refresh_nonce",
    "unassigned_pool_revision",
    "host_os",
    "host_architecture",
}


def public(row):
    values = {}
    for column in inspect(type(row)).columns:
        if column.key in HIDDEN:
            continue
        value = getattr(row, column.key)
        values[column.key] = visible_uuid(value) if column.key in OWNER_FIELDS else value
    if isinstance(row, Computer):
        for name in (
            "cpu_millis",
            "memory_bytes",
            "reserved_cpu",
            "reserved_memory",
        ):
            values[name] = getattr(row, name)
        for name, total, reserved, target in (
            ("free_cpu", row.cpu_millis, row.reserved_cpu, row.target_cpu),
            ("free_memory", row.memory_bytes, row.reserved_memory, row.target_memory),
            ("free_disk", row.disk_bytes, row.reserved_disk, row.target_disk),
        ):
            values[name] = max(0, min(total, target if target is not None else total) - reserved)
    return values
