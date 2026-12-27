"""Exercise service activation failures without administrative access or a live server."""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[4]


def test_proxy_serves_the_public_web_ports():
    """Keep the public HTTP and HTTPS listeners on the proxy."""
    template = (ROOT / "deploy/nginx-stream.conf.j2").read_text()
    assert re.findall(r"(?m)^\s+listen 0\.0\.0\.0:(\d+);", template) == ["80", "443"]


@pytest.mark.parametrize(
    "failure", ["", "space", "backup", "migrate", "health", "concurrent", "cold"]
)
def test_activation_preserves_the_database_and_current_release_on_failure(tmp_path, failure):
    """Recover before startup, preserve accepted writes afterwards and only switch migrated code."""
    deploy_root = tmp_path / "server"
    releases = deploy_root / "releases"
    old = releases / "old"
    new = releases / "new"
    old.mkdir(parents=True)
    new.mkdir()
    (new / "site/public").mkdir(parents=True)
    (new / "site/public/index.html").write_text("site")
    current = deploy_root / "current"
    current.symlink_to(old)
    server_env = tmp_path / "server.env"
    server_env.touch()
    success = failure in {"", "cold"}
    if failure in {"health", "cold"}:
        (deploy_root / "compute").mkdir()
        (deploy_root / "compute/live").symlink_to("set-1")
        (new / "deploy").mkdir()
        (new / "deploy/compute_release.py").touch()
    activation = tmp_path / "activate.sh"
    activation.write_text(
        # Advance Bash's clock without sleeping. A cold API returns fast 503s for seven minutes.
        "sleep() { SECONDS=$((SECONDS + $1)); }\n"
        'curl() { [[ "$FAILURE" != health && ( "$FAILURE" != cold || $SECONDS -ge 420 ) ]]; }\n'
        + (ROOT / "deploy/activate.sh")
        .read_text()
        .replace('deploy_root="/opt/mutating"', f'deploy_root="{deploy_root}"')
        .replace('server_env="/etc/throng/throng.env"', f'server_env="{server_env}"')
    )
    log = tmp_path / "actions.jsonl"
    binary_directory = tmp_path / "bin"
    binary_directory.mkdir()
    stub = binary_directory / "stub"
    stub.write_text(
        f"#!{sys.executable}\n"
        + """import json, os, sys
from pathlib import Path
command = Path(sys.argv[0]).name
args = sys.argv[1:]
with open(os.environ["ACTION_LOG"], "a") as output:
    output.write(json.dumps([command, *args]) + "\\n")
failure = os.environ["FAILURE"]
if command == "stat":
    print("publisher")
if command == "runuser":
    if "--sync" in args:
        sys.exit(1 if failure == "sync" else 0)
    action = "space" if "check-space" in args else "migrate" if "migrate" in args else ("restore" if "restore" in args else "backup")
    sys.exit(1 if failure == action else 0)
if command == "mv":
    os.replace(args[-2], args[-1])
"""
    )
    stub.chmod(0o755)
    for command in (
        "flock",
        "stat",
        "systemctl",
        "runuser",
        "journalctl",
        "mv",
        "rsync",
    ):
        (binary_directory / command).symlink_to(stub)
    result = subprocess.run(
        ["bash", str(activation), "new"],
        env={
            **os.environ,
            "PATH": f"{binary_directory}:{os.environ['PATH']}",
            "ACTION_LOG": str(log),
            "FAILURE": failure,
            "MUTATING_EXPECTED_CURRENT": str(releases / "another")
            if failure == "concurrent"
            else "",
        },
        text=True,
        capture_output=True,
    )
    actions = [json.loads(line) for line in log.read_text().splitlines()]
    assert "Waiting for the deployment lock" in result.stdout
    if failure == "concurrent":
        assert result.returncode == 2, result.stderr
        assert current.resolve() == old
        assert all(action[0] == "flock" for action in actions)
        return
    if failure == "space":
        assert result.returncode == 1, result.stderr
        assert current.resolve() == old
        assert not any(action[0] == "systemctl" for action in actions)
        assert "current service was not stopped" in result.stderr
        return
    maintenance = [
        action for action in actions if action[0] == "runuser" and "check-space" not in action
    ]
    stops = [action for action in actions if action[:2] == ["systemctl", "stop"]]
    starts = [action for action in actions if action[:2] == ["systemctl", "start"]]
    assert stops and actions.index(stops[0]) < actions.index(maintenance[0])
    assert result.returncode == (0 if success else 1), result.stderr
    assert current.resolve() == (old if failure in {"backup", "migrate"} else new)
    assert any("restore" in action for action in maintenance) == (failure == "migrate")
    assert any("migrate" in action for action in maintenance) == (failure != "backup")
    assert "Creating the SQLite backup" in result.stdout
    assert ("Applying database migrations" in result.stdout) == (failure != "backup")
    assert ("Publishing the static site" in result.stdout) == success
    if failure == "cold":
        assert sum("--sync" in action for action in actions) == 1
    assert len(starts) == 1
    # A slow controller must not turn into an outage: readiness failure leaves
    # the already-started service running instead of stopping it again.
    assert len(stops) == 1
    if failure == "health":
        assert "left running for inspection" in result.stderr
        # Recovery must finish publishing downloads without another migration.
        for error, status in [("sync", 1), ("", 0), ("concurrent", 2)]:
            if error == "concurrent":
                current.unlink()
                current.symlink_to(old)
            log.write_text("")
            resumed = subprocess.run(
                ["bash", str(activation), "new", "sync-site"],
                env={
                    **os.environ,
                    "PATH": f"{binary_directory}:{os.environ['PATH']}",
                    "ACTION_LOG": str(log),
                    "FAILURE": error,
                },
                text=True,
                capture_output=True,
            )
            assert resumed.returncode == status, resumed.stderr
            actions = [json.loads(line) for line in log.read_text().splitlines()]
            assert actions[0][0] == "flock"
            if error == "concurrent":
                assert len(actions) == 1
            else:
                assert [action[0] for action in actions] == ["flock", "stat", "runuser"]
                assert actions[-1][-3:] == [
                    "--sync",
                    str(new / "site/public"),
                    "/var/www/mutating.tech",
                ]
