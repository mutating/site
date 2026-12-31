"""Additional execution resources created through the live API."""

import json
from contextlib import contextmanager
from uuid import uuid4

import pytest
from sqlalchemy import event

EMPTY_CATALOG = '{"schema":1,"build":0}'


@contextmanager
def query_budget(app, tables, maximum=0):
    """Check SQL while the controller is disabled to isolate the request under test.

    Include writes as well as reads. Remove the listener even if a request fails.
    """
    engine = app.state.db.engine.sync_engine
    queries = []

    def record(_conn, _cursor, sql, *_):
        if tables.intersection(sql.lower().split()):
            queries.append(sql)

    event.listen(engine, "before_cursor_execute", record)
    try:
        yield queries
        assert len(queries) <= maximum, queries
    finally:
        event.remove(engine, "before_cursor_execute", record)


@pytest.fixture
def manifest(app, tmp_path):
    """Start each scenario with an empty release catalog."""
    path = tmp_path / "manifest.json"
    path.write_text(EMPTY_CATALOG)
    app.state.settings.agent_release_manifest = path
    return path


def publish_floor(manifest, level):
    """Publish a Linux version requirement or simulate a missing catalog."""
    if level == "unavailable":
        manifest.unlink()
    else:
        stop = "1.1.0-linux" if level == "emergency" else "0.0.0-linux"
        row = {"minimum": "1.1.0-linux", "emergency": stop, "latest": "1.1.0-linux"}
        manifest.write_text(json.dumps({"releases": {"linux": row}}))


@pytest.fixture
async def paired_isolates(api, agent_api, isolate, isolate_payload):
    """Fill one worker with two ready isolates to exercise cleanup of multiple assignments."""
    response = await api.post(
        "/v1/isolates/test-managed",
        headers={"Idempotency-Key": "second-ready-isolate"},
        json=isolate_payload,
    )
    assert response.status_code == 202, response.text
    second = response.json()
    response = await agent_api.post("/agent/v1/tasks/claim", json={"wait_seconds": 2})
    assert response.status_code == 200, response.text
    tasks = response.json()["tasks"]
    assert len(tasks) == 1 and tasks[0]["isolate_id"] == second["id"]
    response = await agent_api.post(f"/agent/v1/tasks/{tasks[0]['id']}/complete", json={})
    assert response.status_code == 200, response.text
    response = await api.get(f"/v1/isolates/{second['id']}")
    assert response.status_code == 200 and response.json()["status"] == "ready"
    return [isolate, response.json()]


@pytest.fixture
def capacity_report():
    """Offer the same inventory as the regular worker with explicit runtime policy."""
    return {
        "revision": 0,
        "accepting_work": True,
        "mode": "idle",
        "cpu_millis": 2000,
        "memory_bytes": 2048,
        "disk_bytes": 8192,
        "default_isolation": "shared",
        "network_enabled": False,
        "internet_only": True,
        "running_commands": 0,
        "cpu_used_millis": 0,
        "memory_used_bytes": 0,
    }


@pytest.fixture
async def claim_policy_task(request, app, api, agent_api, provisioning_isolate):
    """Build real tasks through HTTP with explicit scheduling and no background tick."""
    from throng_api.controller import run_once

    kind = request.param
    await run_once(app)
    response = await agent_api.post("/agent/v1/tasks/claim", json={"wait_seconds": 0})
    assert response.status_code == 200, response.text
    create = response.json()["tasks"][0]
    assert create["kind"] == "create" and create["isolate_id"] == provisioning_isolate["id"]
    if kind == "create":
        return create
    response = await agent_api.post(f"/agent/v1/tasks/{create['id']}/complete", json={})
    assert response.status_code == 200, response.text
    isolate_id = provisioning_isolate["id"]
    if kind == "snapshot":
        response = await api.post(
            f"/v1/isolates/{isolate_id}/snapshots", headers={"Idempotency-Key": str(uuid4())}
        )
    else:
        assert kind == "run"
        response = await api.post(
            f"/v1/isolates/{isolate_id}/commands",
            headers={"Idempotency-Key": str(uuid4())},
            json={"command": "pytest -q"},
        )
    assert response.status_code == 202, response.text
    await run_once(app)
    response = await agent_api.post("/agent/v1/tasks/claim", json={"wait_seconds": 0})
    assert response.status_code == 200, response.text
    return next(task for task in response.json()["tasks"] if task["kind"] == kind)
