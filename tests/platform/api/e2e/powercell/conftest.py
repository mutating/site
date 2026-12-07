"""Connect real HTTP agents with a UUID and client-generated bearer."""

from hashlib import sha256
from secrets import token_urlsafe
from types import SimpleNamespace
from uuid import uuid4

import pytest


def connection_payload(key, *, revision=0, **overrides):
    """Build the account request from the client's locally stored bearer."""
    return {
        "name": "My Mac",
        "os": "linux",
        "architecture": "arm64",
        "runtime": "powercell-ubuntu-arm64-v1",
        "host_os": "macos",
        "host_architecture": "arm64",
        "cpu_millis": 2000,
        "memory_bytes": 4096,
        "disk_bytes": 8192,
        "isolation_modes": ["vm", "shared"],
        "assign_pool": True,
        "credential_hash": sha256(key.encode()).hexdigest(),
        "expected_revision": revision,
        "protocol_version": 1,
        **overrides,
    }


async def connect_device(api, computer_id, **overrides):
    """Submit one durable binding and keep the bearer on the caller side."""
    credential = "agt_" + token_urlsafe(32)
    path = f"/v1/computers/{computer_id}/connection"
    response = await api.put(path, json=connection_payload(credential, **overrides))
    assert response.status_code == 200, response.text
    assert response.json() == {"computer_id": str(computer_id)}
    return SimpleNamespace(binding={**response.json(), "credential": credential}, path=path)


async def report_capacity(client, headers, report):
    """Publish the policy required before a Power Cell session can accept work."""
    response = await client.post(
        "/agent/v1/capacity",
        headers={**headers, "Idempotency-Key": str(uuid4())},
        json={"image_families": [], **report},
    )
    assert response.status_code == 200, response.text


@pytest.fixture
async def bound_device(api):
    """Connect a computer to Alice's personal pool for execution tests."""
    return await connect_device(api, uuid4())
