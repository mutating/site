"""Match device keys from the SQLite schema before UUID connections."""

import sqlalchemy as sa


def legacy_device_link(connection, computers, devices):
    exact = devices.c.id == computers.c.device_id
    if connection.dialect.name != "sqlite":
        return exact

    def key(column):
        return sa.func.lower(
            sa.func.replace(sa.func.replace(sa.func.replace(column, "-", ""), "{", ""), "}", "")
        )

    aliases = devices.alias()
    alias_count = (
        sa.select(sa.func.count())
        .select_from(aliases)
        .where(key(aliases.c.id) == key(computers.c.device_id))
        .correlate(computers)
        .scalar_subquery()
    )
    # Honor an exact foreign key when several physical keys spell the same UUID.
    return sa.or_(exact, sa.and_(key(devices.c.id) == key(computers.c.device_id), alias_count == 1))
