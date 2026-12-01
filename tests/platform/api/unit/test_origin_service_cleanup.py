"""An origin upgrade reconciles assets it previously installed."""

import json
import os
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[4]


def origin_cleanup(tag="origin-artifacts"):
    """Return the origin cleanup tasks selected by the Ansible tag."""
    (play,) = yaml.safe_load((ROOT / "infra/playbooks/setup-platform.yml").read_text())
    return [task for task in play["tasks"] if tag in task.get("tags", [])]


def reconcile_origin(env):
    """Run the firewall cleanup task with the fixture environment."""
    shell = next(
        task["ansible.builtin.shell"]
        for task in origin_cleanup()
        if "ansible.builtin.shell" in task
    )
    return subprocess.run(
        ["/bin/bash", "-c", shell["cmd"]],
        env={**os.environ, **env},
        check=True,
        text=True,
        capture_output=True,
    ).stdout


def test_origin_removes_only_superseded_owned_hooks():
    """An upgrade removes the old executable and hook without removing the active renewal hook."""
    removed = {
        item
        for task in origin_cleanup()
        if task.get("ansible.builtin.file", {}).get("state") == "absent"
        for item in task.get("loop", [])
    }
    assert removed == {
        "/etc/letsencrypt/renewal-hooks/deploy/throng-powercell",
        "/usr/local/sbin/throng-powercell-setup",
    }
    assert "--tags origin-artifacts" in (ROOT / "docs/deployment.md").read_text()


def test_origin_credentials_are_retired_after_acceptance():
    """Remove the retired credentials only during the explicit post-cutover operation."""
    tasks = origin_cleanup("origin-credentials")
    assert len(tasks) == 2
    assert all("never" in task["tags"] and "origin-artifacts" not in task["tags"] for task in tasks)
    assert tasks[0]["ansible.builtin.lineinfile"] == {
        "path": "/etc/throng/throng.env",
        "regexp": "^THRONG_POWERCELL_",
        "state": "absent",
    }
    assert tasks[0]["no_log"] is True
    assert tasks[1]["ansible.builtin.file"] == {"path": "/etc/throng/powercell", "state": "absent"}
    upgrade = (
        (ROOT / "docs/deployment.md")
        .read_text()
        .split("## Обновление Power Cell", 1)[1]
        .split("## CI", 1)[0]
    )
    assert "setup-proxy.yml" in upgrade
    assert upgrade.index("повторное подключение") < upgrade.index("--tags origin-credentials")


def test_origin_reconciles_only_labelled_firewall_exceptions(tmp_path):
    """The real reconciliation deletes both IP families by number and is idempotent."""
    rule_file = tmp_path / "rules.json"
    rules = [
        "22/tcp ALLOW IN Anywhere # SSH",
        "1443/tcp ALLOW IN Anywhere # Power Cell relay",
        "1443/tcp ALLOW IN 192.0.2.0/24 # Administrator",
        "1443/tcp (v6) ALLOW IN Anywhere (v6) # Power Cell relay",
        "443/tcp ALLOW IN Anywhere # Nginx TCP proxy",
    ]
    rule_file.write_text(json.dumps(rules))
    ufw = tmp_path / "ufw"
    ufw.write_text(
        f"#!{sys.executable}\n"
        + """
import json, os, sys
from pathlib import Path

path = Path(os.environ["FIXTURE_UFW_RULES"])
rules = json.loads(path.read_text())
if sys.argv[1:] == ["status", "numbered"]:
    print("Status: active")
    for number, rule in enumerate(rules, 1):
        print(f"[{number:2}] {rule}")
else:
    assert sys.argv[1:3] == ["--force", "delete"]
    del rules[int(sys.argv[3]) - 1]
    path.write_text(json.dumps(rules))
    print("Rule deleted")
"""
    )
    ufw.chmod(0o700)
    env = {
        "PATH": f"{tmp_path}:/usr/bin:/bin",
        "FIXTURE_UFW_RULES": str(rule_file),
        "THRONG_ORIGIN_FIREWALL_ZONE": "",
    }
    assert reconcile_origin(env).splitlines() == ["Rule deleted", "Rule deleted"]
    assert json.loads(rule_file.read_text()) == [rules[0], rules[2], rules[4]]
    assert reconcile_origin(env) == ""


def test_origin_firewalld_uses_the_saved_dotenv_relay_port(tmp_path):
    """Remove runtime and permanent allowances for both installed spellings of the origin relay URL."""
    ufw = tmp_path / "ufw"
    ufw.write_text("#!/bin/sh\nexit 0\n")
    ufw.chmod(0o700)
    firewalld = tmp_path / "firewall-cmd"
    firewalld.write_text(
        """#!/bin/sh
case "$*" in
  --state) exit 0 ;;
  '--zone=fixture-zone --query-port=8444/tcp'|'--zone=fixture-zone --permanent --query-port=8444/tcp') exit 0 ;;
  '--zone=fixture-zone --remove-port=8444/tcp'|'--zone=fixture-zone --permanent --remove-port=8444/tcp')
    printf '%s\n' "$*"
    ;;
  *) exit 2 ;;
esac
"""
    )
    firewalld.chmod(0o700)
    settings = tmp_path / "throng.env"
    env = {
        "PATH": f"{tmp_path}:/usr/bin:/bin",
        "THRONG_SERVER_ENV": str(settings),
        "THRONG_ORIGIN_FIREWALL_ZONE": "fixture-zone",
    }
    for value in ("https://relay.example.org:8444", '"https://relay.example.org:8444"'):
        settings.write_text(f"THRONG_POWERCELL_RELAY_URL={value}\n")
        assert reconcile_origin(env).splitlines() == [
            "--zone=fixture-zone --remove-port=8444/tcp",
            "--zone=fixture-zone --permanent --remove-port=8444/tcp",
        ]
    for value in ('"https://relay.example.org:8444', 'https://relay.example.org:8444"'):
        settings.write_text(f"THRONG_POWERCELL_RELAY_URL={value}\n")
        assert reconcile_origin(env) == ""
