"""Exercise service activation failures without administrative access or a live server."""

import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[4]


def test_proxy_and_origin_retire_the_old_relay():
    """Check that the TCP proxy serves only the public web ports after cutover.

    The old UFW rule and origin hook also need explicit removal on machines
    that already ran the earlier playbooks.
    """
    template = (ROOT / "deploy/nginx-stream.conf.j2").read_text()
    assert re.findall(r"(?m)^\s+listen 0\.0\.0\.0:(\d+);", template) == ["80", "443"]
    proxy = (ROOT / "infra/playbooks/setup-proxy.yml").read_text()
    assert "format: mtls" not in proxy
    origin = (ROOT / "infra/playbooks/setup-platform.yml").read_text()
    assert re.search(
        r"state: absent\n\s+loop:\n\s+- /etc/letsencrypt/renewal-hooks/deploy/throng-powercell",
        origin,
    )


def test_proxy_removes_only_the_firewall_rule_installed_for_its_old_listener(tmp_path):
    """Remove the numbered IPv4 and IPv6 rules explicitly installed by the proxy.

    Keep unrelated rules on port 8444 and the proxy's current web rules. Delete
    in descending order so UFW does not renumber an upcoming deletion.
    """
    playbook = yaml.safe_load((ROOT / "infra/playbooks/setup-proxy.yml").read_text())[0]
    task = next(
        task
        for task in playbook["tasks"][0]["block"]
        if task["name"] == "Remove the retired Power Cell relay firewall rule"
    )
    log = tmp_path / "commands"
    stub = r"""
ufw() {
    printf '%s\n' "$*" >> "$COMMAND_LOG"
    if [ "$*" = 'status numbered' ]; then
        printf '%s\n' 'Status: active' \
            '[ 1] 8444/tcp ALLOW IN Anywhere' \
            '[ 2] 8444/tcp ALLOW IN Anywhere # Nginx TCP proxy' \
            '[ 3] 443/tcp ALLOW IN Anywhere # Nginx TCP proxy' \
            '[ 4] 8444/tcp ALLOW IN 192.0.2.1 # Nginx TCP proxy' \
            '[ 5] 8444/tcp ALLOW IN Anywhere # Another service' \
            '[ 6] 8444/tcp (v6) ALLOW IN Anywhere (v6) # Nginx TCP proxy'
    fi
}
"""
    if shell := task.get("ansible.builtin.shell"):
        command = shell["cmd"].replace("/usr/sbin/ufw", "ufw")
    else:
        command = shlex.join(["ufw", *task["ansible.builtin.command"]["argv"][1:]])
    result = subprocess.run(
        ["/bin/bash", "-c", stub + command],
        text=True,
        capture_output=True,
        env={"PATH": "/usr/bin:/bin", "COMMAND_LOG": str(log)},
        timeout=15,
    )
    assert result.returncode == 0, result.stderr
    assert log.read_text().splitlines() == [
        "status numbered",
        "--force delete 6",
        "--force delete 2",
    ]


@pytest.mark.parametrize(
    "firewall", ["ufw", "firewalld", "firewalld_unconfirmed", "no_previous_relay"]
)
def test_origin_removes_only_the_previous_powercell_firewall_exception(tmp_path, firewall):
    """Exercise the origin upgrade with numbered UFW and firewalld responses.

    Keep unlabelled UFW rules, including on the old port. Use the saved relay
    URL and the operator's confirmed zone to remove firewalld's unlabelled
    port in both scopes. Leave the rule alone if either is missing.
    """
    playbook = yaml.safe_load((ROOT / "infra/playbooks/setup-platform.yml").read_text())[0]
    task = next(
        t for t in playbook["tasks"] if t["name"] == "Remove retired Power Cell firewall rules"
    )
    shell = task["ansible.builtin.shell"]
    binaries = tmp_path / "bin"
    binaries.mkdir()
    log = tmp_path / "commands"
    log.touch()
    environment = tmp_path / "throng.env"
    if firewall != "no_previous_relay":
        environment.write_text('THRONG_POWERCELL_RELAY_URL="https://origin.example:9444"\n')
    stub = binaries / ("ufw" if firewall == "ufw" else "firewall-cmd")
    stub.write_text(
        f"#!{sys.executable}\n"
        + r"""import json, os, sys
from pathlib import Path

args = sys.argv[1:]
with Path(os.environ["COMMAND_LOG"]).open("a") as log:
    print(json.dumps(args), file=log)
if args == ["status", "numbered"]:
    print("Status: active\n\n[ 1] 22/tcp ALLOW IN Anywhere"
          "\n[ 2] 8444/tcp ALLOW IN Anywhere # Power Cell relay"
          "\n[ 3] 8444/tcp ALLOW IN 192.0.2.1 # Other service"
          "\n[ 4] 8444/tcp (v6) ALLOW IN Anywhere (v6) # Power Cell relay")
elif "--delete" in args or "--force" in args or any(a.startswith("--remove-port=") for a in args):
    print("removed")
elif args == ["--state"]:
    print("running")
elif args == ["--get-default-zone"]:
    print("public")
"""
    )
    stub.chmod(0o755)
    result = subprocess.run(
        [shell["executable"], "-c", shell["cmd"]],
        text=True,
        capture_output=True,
        env={
            "PATH": f"{binaries}:/usr/bin:/bin",
            "COMMAND_LOG": str(log),
            "THRONG_SERVER_ENV": str(environment),
            "THRONG_RETIRED_RELAY_ZONE": "" if firewall == "firewalld_unconfirmed" else "internal",
        },
    )
    assert result.returncode == 0, result.stderr
    commands = [json.loads(line) for line in log.read_text().splitlines()]
    if firewall == "ufw":
        assert commands == [
            ["status", "numbered"],
            ["--force", "delete", "4"],
            ["--force", "delete", "2"],
        ]
    elif firewall == "firewalld":
        assert commands == [
            ["--state"],
            ["--zone=internal", "--query-port=9444/tcp"],
            ["--zone=internal", "--remove-port=9444/tcp"],
            ["--zone=internal", "--permanent", "--query-port=9444/tcp"],
            ["--zone=internal", "--permanent", "--remove-port=9444/tcp"],
        ]
    else:
        assert commands == []
    assert bool(result.stdout) == bool(commands)


@pytest.mark.parametrize("failure", ["", "space", "backup", "migrate", "health", "concurrent"])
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
    activation = tmp_path / "activate.sh"
    activation.write_text(
        (ROOT / "deploy/activate.sh")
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
if command == "runuser":
    action = "space" if "check-space" in args else "migrate" if "migrate" in args else ("restore" if "restore" in args else "backup")
    sys.exit(1 if failure == action else 0)
if command == "curl":
    sys.exit(1 if failure == "health" else 0)
if command == "seq":
    print("1\\n2")
elif command == "mv":
    os.replace(args[-2], args[-1])
"""
    )
    stub.chmod(0o755)
    for command in (
        "flock",
        "systemctl",
        "runuser",
        "curl",
        "seq",
        "sleep",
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
    assert result.returncode == (0 if failure == "" else 1), result.stderr
    assert current.resolve() == (old if failure in {"backup", "migrate"} else new)
    assert any("restore" in action for action in maintenance) == (failure == "migrate")
    assert any("migrate" in action for action in maintenance) == (failure != "backup")
    assert len(starts) == 1
    assert len(stops) == (2 if failure == "health" else 1)
