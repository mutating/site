"""The publisher verifies and atomically switches this local, read-only release set."""

import json
import re
from pathlib import Path

from starlette.datastructures import Headers, MutableHeaders
from starlette.exceptions import HTTPException
from starlette.requests import Request
from starlette.responses import JSONResponse

from throng_api.availability import sync_capacity
from throng_api.models import Computer
from throng_api.security import agent_auth

VERSION = re.compile(r"(\d{1,9})\.(\d{1,9})\.(\d{1,9})-([a-z0-9]+(?:-[a-z0-9]+)*)")


def number(text):
    return tuple(map(int, text.partition("-")[0].split(".")))


def policy(manifest: Path, version: str, host_os=None) -> tuple[str, int]:
    try:
        data = json.loads(manifest.read_bytes())
        if data == {"schema": 1, "build": 0}:
            return "", 0
        channels = data["releases"]
        match = VERSION.fullmatch(version)
        if not match or match[4] not in channels:
            # Legacy agents have no channel header. Prefer their enrolled OS,
            # then conservatively use the strictest floor if it is unknown.
            rows = [channels[host_os]] if host_os in channels else channels.values()
            if any(number(row["emergency"]) > (0, 0, 0) for row in rows):
                return "emergency", 0
            if version or any(number(row["minimum"]) > (0, 0, 0) for row in rows):
                return "critical", 0
            return "", 0
        row = channels[match[4]]
        current = number(version)
        if current < number(row["emergency"]):
            return "emergency", 0
        if not number(row["minimum"]) <= current <= number(row["latest"]):
            return "critical", 0
        return "", data["build"] if current < number(row["latest"]) else 0
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return "unavailable", 0


def required(request):
    manifest = request.app.state.settings.agent_release_manifest
    return (
        manifest
        and policy(
            manifest, request.headers.get("x-compute-version", ""), request.scope.get("agent_os")
        )[0]
    )


async def restrict_session(scope, level):
    request = Request(scope)
    app = request.app.state
    async with app.db.read() as session:
        try:
            computer = await agent_auth(session, request, require_session=False)
        except HTTPException:
            return level
        scope["agent_os"] = computer.host_os
        level = required(request)
        active = request.headers.get("x-agent-session")
        if not level or not active or computer.session_id != active:
            return level
        if not computer.accepting_work:
            scope["draining"] = True
            return level
        computer_id = computer.id
    async with app.db.write() as session:
        computer = await session.get(Computer, computer_id)
        if computer and computer.session_id == active and computer.accepting_work:
            computer.accepting_work = False
            await sync_capacity(session, computer, app.clock())
    return level


class VersionGate:
    def __init__(self, app, settings):
        self.app = app
        self.settings = settings

    async def __call__(self, scope, receive, send):
        path = scope.get("path", "")
        manifest = self.settings.agent_release_manifest
        if not manifest or not path.startswith("/agent/v1/"):
            return await self.app(scope, receive, send)
        version = Headers(scope=scope).get("x-compute-version", "")
        level, _ = policy(manifest, version)
        if level and level != "unavailable":
            level = await restrict_session(scope, level)
        # Existing sessions can still settle results during a graceful drain.
        opening = path == "/agent/v1/session" and scope["method"] == "POST"
        if level and (opening or level == "emergency" and path != "/agent/v1/disconnect"):
            # Pre-updater versions already know how to stop an expired session.
            error = JSONResponse(
                {"code": "update_required" if opening else "session_expired", "severity": level},
                status_code=503 if level == "unavailable" else 426,
                headers={"X-Compute-Update": level},
            )
            return await error(scope, receive, send)

        async def with_hint(message):
            if message["type"] == "http.response.start":
                # The minimum may have changed during a long poll.
                hint, build = policy(manifest, version, scope.get("agent_os"))
                if hint or build:
                    MutableHeaders(scope=message)["X-Compute-Update"] = hint or f"build-{build}"
            await send(message)

        await self.app(scope, receive, with_hint)
