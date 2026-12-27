"""The publisher verifies and atomically switches this local, read-only release set."""

import json
import re
from functools import lru_cache
from pathlib import Path

from fastapi import HTTPException, Request, Response

from throng_api.transport import ProtocolError

# A transient catalog outage suspends dispatch without changing the session's capacity.
MANDATORY = ("critical", "emergency")
VERSION = re.compile(r"(\d{1,9})\.(\d{1,9})\.(\d{1,9})-([a-z0-9]+(?:-[a-z0-9]+)*)")


def number(text):
    return tuple(map(int, text.partition("-")[0].split(".")))


@lru_cache(maxsize=1)
def _catalog(payload: bytes):
    # Long polls recheck after every await. Key by the bytes just read so an
    # atomic switch or a read failure never falls back to an old policy.
    return json.loads(payload)


def policy(manifest: Path, version: str, host_os=None) -> tuple[str, int]:
    try:
        data = _catalog(manifest.read_bytes())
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
        advertised = row.get("build") or data.get("build", 0)
        return "", advertised if current < number(row["latest"]) else 0
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return "unavailable", 0


def scheduling_restriction(settings, computer):
    manifest = settings.agent_release_manifest
    if not manifest:
        return ""
    level, _ = policy(manifest, computer.agent_version or "", computer.host_os)
    return level


def request_policy(request):
    manifest = request.app.state.settings.agent_release_manifest
    if not manifest:
        return "", 0
    return policy(
        manifest, request.headers.get("x-compute-version", ""), request.scope.get("agent_os")
    )


def rejection(request, level):
    path = request.scope["path"]
    opening = path == "/agent/v1/session" and request.method == "POST"
    if not level or (not opening and (level != "emergency" or path == "/agent/v1/disconnect")):
        return
    if level == "unavailable":
        return ProtocolError("update_required", "Update required", 503)

    # Pre-updater clients recover pending receipts before session discovery.
    # They retry 426 every three seconds, but stop on 403 without losing results.
    if path.endswith(("/session", "/receipt")) and not request.headers.get("x-compute-version"):
        return ProtocolError("update_required", "Install the latest Compute Agent", 403)
    if opening:
        return ProtocolError("update_required", "Update required", 426)
    return ProtocolError("session_expired", "Agent must update immediately", 426)


def check_agent_version(request):
    level, _ = request_policy(request)
    if error := rejection(request, level):
        raise error
    return level


def legacy_download(request: Request, name: str):
    """Agents 0.1.0 expect a 200 at the old URL. Only nginx streams installer bytes."""
    manifest = request.app.state.settings.agent_release_manifest
    if not manifest or not re.fullmatch(r"compute-[a-z0-9.-]+\.[a-z0-9]+", name):
        raise HTTPException(404)
    try:
        rows = _catalog(manifest.read_bytes()).get("releases", {}).values()
        for row in rows:
            for item in row["files"]:
                if item["name"] == name and re.fullmatch("[0-9a-f]{64}", item["sha256"]):
                    path = f"/compute-releases/{item['sha256']}/{name}"
                    return Response(headers={"X-Accel-Redirect": path})
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        raise HTTPException(503) from error
    raise HTTPException(404)
