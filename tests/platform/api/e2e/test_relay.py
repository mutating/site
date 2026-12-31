"""Use both authenticated peers against the live HTTP fallback endpoints."""

import asyncio
import hashlib
import json
import sqlite3
from contextlib import asynccontextmanager
from datetime import timedelta
from uuid import uuid4

import pytest
from starlette.requests import Request

from tests.platform.api.e2e.conftest import publish_floor, query_budget
from tests.platform.api.token_helpers import move_to_legacy
from throng_api import controller, relay
from throng_api.models import AccessToken, Computer, DirectExchange, Isolate, LegacyCredential

pytestmark = [
    pytest.mark.anyio,
    pytest.mark.parametrize("settings", [{"controller_enabled": False}], indirect=True),
]

STATE = b"\xff\x00initial"
SHA = hashlib.sha256(STATE).hexdigest()
STATE_HEADER = b"J" + json.dumps({"op": "state", "size": len(STATE), "sha256": SHA}).encode()
HELLO = b'J{"op":"hello"}'


@pytest.fixture
async def channel(api, agent_api, app):
    """Negotiate the personal relay with a separately authenticated worker."""
    return await open_channel(api, agent_api, app)


async def open_channel(api, agent_api, app):
    """Force fallback by publishing an empty UDP offer from an assigned worker."""
    response = await api.post(
        "/v1/isolates",
        headers={"Idempotency-Key": str(uuid4())},
        json={
            "os": "linux",
            "architecture": "amd64",
            "runtime": "oci",
            "cpu_millis": 1000,
            "memory_bytes": 1024,
            "disk_bytes": 4096,
            "transfer": {"size": len(STATE), "sha256": SHA, "client_candidates": []},
        },
    )
    assert response.status_code == 202, response.text
    isolate_id = response.json()["id"]
    base = f"/v1/isolates/{isolate_id}"
    await controller.run_once(app)
    response = await agent_api.post("/agent/v1/tasks/claim", json={"wait_seconds": 0})
    task = response.json()["tasks"][0]
    assert task["isolate_id"] == isolate_id
    response = await agent_api.post(f"/agent/v1/tasks/{task['id']}/ack")
    assert response.status_code == 200, response.text
    assert (await api.get(f"{base}/relay?seq=0")).status_code == 409
    response = await agent_api.post(
        f"/agent{base}/offer", json={"candidates": [], "certificate": ""}
    )
    assert response.status_code == 200, response.text
    response = await api.post(f"{base}/transport", json={"transport": "http"})
    assert response.status_code == 200, response.text
    hello = (
        b"J"
        + json.dumps(
            {
                "op": "hello",
                "isolate_id": isolate_id,
                "ticket": task["payload"]["transfer"]["ticket"],
            }
        ).encode()
    )
    return base + "/relay", hello


async def test_transfer_and_results_survive_uncertain_http_delivery(
    api, agent_api, channel, app, caplog, monkeypatch
):
    """Retry lost HTTP responses across cursor advances. An agent receipt frees
    the delivered archive while allowing the last upload POST to be repeated.
    """
    route, hello = channel
    worker = "/agent" + route
    with monkeypatch.context() as patch:
        patch.setattr(relay, "POLL_SECONDS", 0.01)
        assert (await agent_api.get(worker, params={"seq": 0})).status_code == 204
    # Wait until the receiver is parked, regardless of test machine load.
    polling = asyncio.Event()
    stream = app.state.relay.stream((json.loads(hello[1:])["isolate_id"], False))
    original = stream.available.wait

    async def wait_for_first_frame():
        polling.set()
        return await original()

    monkeypatch.setattr(stream.available, "wait", wait_for_first_frame)
    monkeypatch.setattr(relay, "POLL_SECONDS", 5)
    waiting = asyncio.create_task(agent_api.get(worker, params={"seq": 0}))
    await asyncio.wait_for(polling.wait(), 5)
    for _ in range(2):
        assert (await api.post(route, params={"seq": 0}, content=hello)).json() == {}
    response = await waiting
    assert response.content == hello
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["content-type"] == "application/octet-stream"
    assert (await api.post(route, params={"seq": 0}, content=HELLO)).status_code == 409
    assert (await agent_api.get(worker, params={"seq": 0})).content == hello
    assert (await agent_api.post(worker, params={"seq": 0}, content=HELLO)).json() == {}
    assert (await api.get(route, params={"seq": 0})).content == HELLO
    for seq, frame in enumerate([STATE_HEADER, b"B" + STATE[:1], b"B" + STATE[1:]], 1):
        assert (await api.post(route, params={"seq": seq}, content=frame)).json() == {}
        assert (await agent_api.get(worker, params={"seq": seq})).content == frame
        if seq == 1:
            assert (await api.post(route, params={"seq": 0}, content=hello)).json() == {}
            assert (await agent_api.get(worker, params={"seq": 0})).status_code == 409
    assert (await api.post(route, params={"seq": 4}, content=b"Bextra")).status_code == 422
    frames = [
        b'J{"op":"received"}',
        b'J{"op":"result","stdout":{"size":3},"stderr":{"size":2}}',
        b"B\x00\x01\x02",
        b"B\x03\x04",
        b'J{"op":"snapshot","size":4}',
        b"Bdata",
    ]
    for seq, frame in enumerate(frames, 1):
        assert (await agent_api.post(worker, params={"seq": seq}, content=frame)).json() == {}
        assert (await api.get(route, params={"seq": seq})).content == frame
    assert (await api.post(route, params={"seq": 3}, content=b"B" + STATE[1:])).json() == {}
    await app.state.relay.reap(app)
    assert app.state.relay.buffered == len(frames[-1])
    assert json.loads(hello[1:])["ticket"] not in caplog.text


async def post_with_change(monkeypatch, client, path, change, frame=STATE_HEADER):
    """Change the database while the server reads the second frame.

    Split the real request on the receiving side. Sending two chunks from
    the client could let both checks run after the database change.
    """
    stream = Request.stream

    async def split(request):
        assert b"".join([part async for part in stream(request)]) == frame
        yield frame[:1]
        await change()
        yield frame[1:]

    with monkeypatch.context() as patch:
        patch.setattr(Request, "stream", split)
        return await client.post(path, params={"seq": 1}, content=frame)


@pytest.mark.parametrize("legacy", [False, True])
async def test_frame_checks_token_owner_and_issuer_together(
    api, agent_api, app, access_token, legacy, monkeypatch
):
    """Fetch both identities in each credential lookup, including historical tokens.

    Revoke the credential between chunks of the next frame. The second check
    must still reject it before the relay can deliver the frame.
    """
    key = access_token["id"]
    if legacy:
        async with app.state.db.write() as session:
            await move_to_legacy(session, key)
    api.headers["Authorization"] = "Bearer " + access_token["token"]
    route, hello = await open_channel(api, agent_api, app)
    tables = {"access_tokens", "legacy_credentials", "token_ownerships", "users"}
    with query_budget(app, tables, maximum=4 if legacy else 2) as checks:
        response = await api.post(route, params={"seq": 0}, content=hello)
    assert response.status_code == 200
    store = "legacy_credentials" if legacy else "access_tokens"
    lookups = [sql for sql in checks if store in sql]
    assert len(lookups) == 2
    assert all("token_ownerships" in sql and "users" in sql for sql in lookups)
    assert (await agent_api.get("/agent" + route, params={"seq": 0})).content == hello

    monkeypatch.setattr(relay, "POLL_SECONDS", 0.01)

    async def revoke():
        async with app.state.db.write() as session:
            token = await session.get(LegacyCredential if legacy else AccessToken, key)
            token.revoked_at = app.state.clock()

    response = await post_with_change(monkeypatch, api, route, revoke)
    assert response.status_code == 401
    assert (await agent_api.get("/agent" + route, params={"seq": 1})).status_code == 204


async def test_company_frame_uses_native_membership_keys(
    app, api, client, company_token, company_agent
):
    """Both authorizations of an organization frame must still check live membership.

    Capture the actual joins on a negotiated channel. On PostgreSQL, wrapping
    UUID columns in string operations prevents indexed membership lookups.
    On SQLite, keep the original case of the cast type when explaining both
    statements. Bound replacement tokens prevent matching the expression
    index, so use placeholders only for the UUIDs in the captured SQL.
    """
    api.headers["Authorization"] = "Bearer " + company_token["token"]
    client.headers.update(company_agent["headers"])
    route, hello = await open_channel(api, client, app)
    with query_budget(app, {"memberships"}, maximum=4) as checks:
        response = await api.post(route, params={"seq": 0}, content=hello)
    assert response.status_code == 200
    joins = [sql for sql in checks if "join companies" in sql.lower()]
    assert len(joins) == 2
    if app.state.db.engine.dialect.name == "postgresql":
        for sql in joins:
            where = sql.lower().split("where", 1)[1]
            assert "memberships.user_id =" in where and "companies.id =" in where
    else:
        async with app.state.db.engine.connect() as conn:
            for sql in joins:
                plan = await conn.exec_driver_sql(
                    "EXPLAIN QUERY PLAN " + sql, (None,) * sql.count("?")
                )
                assert any("ix_memberships_user_uuid" in row[-1] for row in plan)
    assert (await client.get("/agent" + route, params={"seq": 0})).content == hello


@pytest.mark.parametrize("suffix", ["", "/offer"])
async def test_missing_offer_checks_each_uuid_spelling_once(api, app, suffix):
    """A missing isolate or offer needs just the primary key on PostgreSQL.

    A second lookup on PostgreSQL scans the entire history of isolates.
    The public 404 masks ownership errors. On SQLite also inspect the second
    lookup so dropping the legacy UUID fallback cannot satisfy the query budget.
    """
    with query_budget(app, {"isolates"}, maximum=2) as checks:
        response = await api.get(f"/v1/isolates/{uuid4()}{suffix}")
    assert response.status_code == 404
    assert response.json()["detail"] == "Resource not found"
    if app.state.db.engine.dialect.name == "sqlite":
        assert len(checks) == 2
        assert "replace(" in checks[1].lower()
    else:
        assert len(checks) == 1
        assert "replace(" not in checks[0].lower()


async def test_client_frames_check_the_current_session(channel, app, api, agent_api, monkeypatch):
    """Load the isolate, exchange and session together on each client check.

    Keep background cleanup out of the SQL counts. Change the session while
    a valid state header is in flight to verify the upload recheck is live.
    """
    route, hello = channel
    worker = "/agent" + route
    monkeypatch.setattr(app.state, "relay", relay.Relay())
    tables = {"isolates", "direct_exchanges", "computers"}
    with query_budget(app, tables, maximum=2) as checks:
        assert (await api.post(route, params={"seq": 0}, content=hello)).status_code == 200
    assert len(checks) == 2
    assert (await agent_api.get(worker, params={"seq": 0})).content == hello
    assert (await agent_api.post(worker, params={"seq": 0}, content=HELLO)).status_code == 200
    with query_budget(app, tables, maximum=1):
        assert (await api.get(route, params={"seq": 0})).content == HELLO

    async def change_session():
        async with app.state.db.write() as session:
            isolate = await session.get(Isolate, json.loads(hello[1:])["isolate_id"])
            computer = await session.get(Computer, isolate.computer_id)
            computer.session_id = str(uuid4())

    response = await post_with_change(monkeypatch, api, route, change_session)
    assert response.status_code == 409
    assert "agent session" in response.json()["detail"]


async def test_frames_need_only_the_assigned_session(
    channel, app, api, agent_api, manifest, monkeypatch
):
    """A critical update drains work while emergency blocks even existing streams.

    Observe SQL for both peers. Each agent check reads the assignment and
    exchange together, without loading the inventory. POST must still check
    twice. Switch sessions mid-upload, then use the new session to verify
    that stale assignments still take precedence over missing exchanges.
    """
    route, hello = channel
    isolate_id = json.loads(hello[1:])["isolate_id"]
    # Keep the periodic reaper out of the per-request query count.
    monkeypatch.setattr(app.state, "relay", relay.Relay())
    publish_floor(manifest, "critical")
    assert (await agent_api.get("/agent/v1/session")).status_code == 200
    async with app.state.db.read() as session:
        isolate = await session.get(Isolate, isolate_id)
        computer_id = isolate.computer_id
        computer = await session.get(Computer, computer_id)
        assert not computer.accepting_work
    with query_budget(app, {"computer_resources"}):
        assert (await api.get(route.removesuffix("/relay") + "/offer")).status_code == 200
        assert (await api.post(route, params={"seq": 0}, content=hello)).status_code == 200
        worker = "/agent" + route
        tables = {"isolates", "direct_exchanges"}
        with query_budget(app, tables, maximum=1):
            response = await agent_api.get(worker, params={"seq": 0})
        assert response.content == hello and response.headers["X-Compute-Update"] == "critical"
        with query_budget(app, tables, maximum=2) as checks:
            response = await agent_api.post(worker, params={"seq": 0}, content=HELLO)
        assert response.status_code == 200
        assert len(checks) == 2
        assert (await api.get(route, params={"seq": 0})).content == HELLO
        await app.state.relay.reap(app)
    assert app.state.relay.buffered
    publish_floor(manifest, "emergency")
    assert (await agent_api.get(worker, params={"seq": 0})).status_code == 426
    publish_floor(manifest, "critical")
    new_session = str(uuid4())

    async def change_session():
        async with app.state.db.write() as session:
            computer = await session.get(Computer, computer_id)
            computer.session_id = new_session

    response = await post_with_change(
        monkeypatch, agent_api, worker, change_session, b'J{"op":"received"}'
    )
    assert response.status_code == 409
    assert (await api.get(route, params={"seq": 0})).status_code == 409
    assert (await agent_api.get(worker, params={"seq": 0})).status_code == 409
    await app.state.relay.reap(app)
    assert not app.state.relay.buffered
    async with app.state.db.write() as session:
        await session.delete(await session.get(DirectExchange, isolate_id))
    response = await agent_api.get(
        worker, params={"seq": 0}, headers={"X-Agent-Session": new_session}
    )
    assert response.status_code == 409
    assert "obsolete session" in response.json()["detail"]


async def test_reap_full_relay_keeps_live_frames_with_bounded_queries(channel, app, monkeypatch):
    """Reap 1,000 stale pairs of streams without losing the live channel.

    A private relay keeps the background reaper out of this check. Enforce
    SQLite's 999-variable limit on fresh connections so both the initial
    query and the locked recheck must split their ID lists.
    """
    connect = sqlite3.connect

    def limited_connection(*args, **kwargs):
        connection = connect(*args, **kwargs)
        connection.setlimit(sqlite3.SQLITE_LIMIT_VARIABLE_NUMBER, 999)
        return connection

    if app.state.db.engine.dialect.name == "sqlite":
        await app.state.db.engine.dispose()
        monkeypatch.setattr(sqlite3, "connect", limited_connection)

    queue = relay.Relay()
    for _ in range(1000):
        isolate_id = str(uuid4())
        for agent in (False, True):
            queue.send((isolate_id, agent), 0, HELLO, None)
    _, hello = channel
    active = (json.loads(hello[1:])["isolate_id"], False)
    queue.send(active, 0, hello, None)
    await queue.reap(app)
    assert set(queue.streams) == {active}
    assert queue.read(queue.streams[active], 0) == hello
    assert queue.buffered == len(hello)


async def test_relay_isolation_and_lease_revocation(
    channel, app, clock, api, client, agent_api, other_agent, other_api
):
    """Changing either token or agent session cannot expose another stream's frames."""
    route, hello = channel
    worker = "/agent" + route
    assert (await api.post(route, params={"seq": 0}, content=hello)).status_code == 200
    assert (await client.get(route, params={"seq": 0})).status_code == 401
    assert (await other_api.get(route, params={"seq": 0})).status_code == 404
    response = await client.get(worker, params={"seq": 0}, headers=other_agent["headers"])
    assert response.status_code == 404
    response = await agent_api.get(
        worker, params={"seq": 0}, headers={"X-Agent-Session": str(uuid4())}
    )
    assert response.status_code == 409
    clock.now += timedelta(hours=2)
    assert (await agent_api.get(worker, params={"seq": 0})).status_code == 409
    assert (await api.post(route, params={"seq": 0}, content=hello)).status_code == 409
    await app.state.relay.reap(app)
    assert not app.state.relay.streams
    assert app.state.relay.buffered == 0


async def test_destroy_releases_pending_frames_and_body_size_is_bounded(channel, app, api):
    """Accept 2,176 KiB of JSON and reject the next byte before buffering it.

    Send the excess byte separately to exercise the cumulative frame limit.
    """
    route, hello = channel
    app.state.relay.uploads = asyncio.Semaphore(1)
    async with app.state.relay.uploads:
        denied = await api.post(route, params={"seq": 0}, content=hello)
        assert denied.status_code == 429 and denied.headers["retry-after"] == "1"
    hello = hello.ljust(1 + 2_228_224, b" ")

    async def oversized():
        yield hello
        yield b" "

    response = await api.post(route, params={"seq": 0}, content=oversized())
    assert response.status_code == 413
    assert (await api.post(route, params={"seq": 0}, content=hello)).status_code == 200
    assert (await api.delete(route.removesuffix("/relay"))).status_code == 202
    await app.state.relay.reap(app)
    assert not app.state.relay.streams
    assert app.state.relay.buffered == 0


@pytest.mark.parametrize("operation", ["reap", "client", "agent", "offer", "transport"])
@pytest.mark.parametrize("heartbeat", [False, True])
async def test_http_reads_wait_for_uncommitted_lease_extension(
    operation, heartbeat, channel, app, api, agent_api, clock, monkeypatch
):
    """A late renewal commit must not erase an active HTTP stream.

    Hold the renewal or heartbeat transaction open across the old expiry.
    Release it after the first read on either side, then verify both cursors.
    """
    route, hello = channel
    endpoint = route.removesuffix("/relay")
    if heartbeat:
        monkeypatch.setattr(app.state.settings, "agent_lease_seconds", 10)
        peer, path = agent_api, "/agent/v1/heartbeat"
    else:
        monkeypatch.setattr(app.state.settings, "isolate_ttl_seconds", 10)
        peer, path = api, endpoint + "/renew"
    assert (await peer.post(path)).status_code == 200
    assert (await api.post(route, params={"seq": 0}, content=hello)).status_code == 200
    assert (await agent_api.get("/agent" + route, params={"seq": 0})).content == hello
    clock.now += timedelta(seconds=9)
    db = app.state.db
    write, read = db.write, db.read
    entered, release = asyncio.Event(), asyncio.Event()

    @asynccontextmanager
    async def hold_renewal():
        async with write() as session:
            yield session
            if not entered.is_set():
                entered.set()
                await asyncio.wait_for(release.wait(), 5)

    @asynccontextmanager
    async def observe_read(**kwargs):
        try:
            async with read(**kwargs) as session:
                yield session
        finally:
            if entered.is_set():
                release.set()

    monkeypatch.setattr(db, "write", hold_renewal)
    monkeypatch.setattr(db, "read", observe_read)
    renewal = asyncio.create_task(peer.post(path))
    try:
        await asyncio.wait_for(entered.wait(), 5)
        clock.now += timedelta(seconds=1)
        if operation == "reap":
            await asyncio.wait_for(app.state.relay.reap(app), 5)
        elif operation == "agent":
            assert (await agent_api.get("/agent" + route, params={"seq": 0})).content == hello
        elif operation == "client":
            assert (await api.post(route, params={"seq": 0}, content=hello)).status_code == 200
        elif operation == "offer":
            assert (await api.get(endpoint + "/offer")).status_code == 200
        else:
            response = await agent_api.get("/agent" + endpoint + "/transport")
            assert response.json() == {"transport": "http"}
    finally:
        release.set()
        response = await renewal
    assert response.status_code == 200
    assert (await api.post(route, params={"seq": 1}, content=STATE_HEADER)).status_code == 200
    assert (await agent_api.get("/agent" + route, params={"seq": 1})).content == STATE_HEADER
