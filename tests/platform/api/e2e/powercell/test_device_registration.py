"""The client-chosen identity is the scheduler's computer ID."""

from uuid import uuid4

import pytest

from .conftest import connect_device

pytestmark = pytest.mark.anyio


async def start_agent(client, binding):
    """Open a normal agent session using only the issued bearer credential."""
    headers = {"Authorization": "Bearer " + binding["credential"]}
    response = await client.post(
        "/agent/v1/session",
        headers={**headers, "Idempotency-Key": str(uuid4())},
        json={"protocol_version": 1, "clean_start": True},
    )
    assert response.status_code == 200, response.text
    session = response.json()
    return {**headers, "X-Agent-Session": session["session_id"]}, session


async def test_unassigned_computer_receives_no_work_until_pool_assignment(client, api, artifact):
    """The device is the routing unit only after an explicit pool binding."""
    binding = (await connect_device(api, uuid4(), assign_pool=False)).binding
    agent_headers, _ = await start_agent(client, binding)
    response = await client.post(
        "/agent/v1/capacity",
        headers={**agent_headers, "Idempotency-Key": str(uuid4())},
        json={
            "image_families": [],
            "revision": 0,
            "accepting_work": True,
            "mode": "idle",
            "cpu_millis": 2000,
            "memory_bytes": 2048,
            "disk_bytes": 8192,
            "running_commands": 0,
            "cpu_used_millis": 0,
            "memory_used_bytes": 0,
        },
    )
    assert response.status_code == 200, response.text
    response = await api.post(
        "/v1/isolates/test-managed",
        headers={"Idempotency-Key": str(uuid4())},
        json={
            "state_artifact_id": artifact["id"],
            "image": "ubuntu:24.04",
            "os": "linux",
            "architecture": "arm64",
            "runtime": "powercell-ubuntu-arm64-v1",
            "cpu_millis": 1000,
            "memory_bytes": 1024,
            "disk_bytes": 4096,
        },
    )
    assert response.status_code == 202, response.text
    response = await client.post(
        "/agent/v1/tasks/claim", headers=agent_headers, json={"wait_seconds": 1}
    )
    assert response.status_code == 200, response.text
    assert response.json()["tasks"] == []

    assigned = await api.patch(
        f"/v1/connected-computers/{binding['computer_id']}/pool",
        headers={"Idempotency-Key": str(uuid4())},
        json={"company_id": None, "expected_company_id": None},
    )
    assert assigned.status_code == 200, assigned.text
    response = await client.post(
        "/agent/v1/tasks/claim", headers=agent_headers, json={"wait_seconds": 2}
    )
    assert response.status_code == 200, response.text
    assert response.json()["computer_id"] == binding["computer_id"]
    assert [task["kind"] for task in response.json()["tasks"]] == ["create"]
