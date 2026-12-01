"""The proxy reconciles its own firewall rules based on the listener set."""

import re
from pathlib import Path

import yaml


def test_proxy_removes_only_unused_managed_tcp_rules():
    """Drop obsolete IPv4 and IPv6 rules by descending number and preserve other rules."""
    root = Path(__file__).resolve().parents[4]
    (play,) = yaml.safe_load((root / "infra/playbooks/setup-proxy.yml").read_text())
    variables = play["vars"]
    allowed = "|".join(map(str, variables["proxy_tcp_ports"]))
    pattern = variables["proxy_ufw_retired_rule"].replace(
        "{{ proxy_tcp_ports | join('|') }}", allowed
    )
    rules = """Status: active
[ 1] 80/tcp                     ALLOW IN    Anywhere                   # Nginx TCP proxy
[ 2] 443/tcp                    ALLOW IN    Anywhere                   # Nginx TCP proxy
[ 3] 1443/tcp                   ALLOW IN    Anywhere                   # Nginx TCP proxy
[ 4] 1443/tcp                   ALLOW IN    192.0.2.0/24                # Nginx TCP proxy
[ 5] 1443/tcp                   ALLOW IN    Anywhere                   # Admin rule
[ 6] 443/tcp (v6)               ALLOW IN    Anywhere (v6)              # Nginx TCP proxy
[ 7] 1443/tcp (v6)              ALLOW IN    Anywhere (v6)              # Nginx TCP proxy
[ 8] 1443/udp                   ALLOW IN    Anywhere                   # Nginx TCP proxy
"""
    assert re.findall(pattern, rules, re.M) == ["3", "7"]
    block = next(
        task["block"]
        for task in play["tasks"]
        if any("proxy_ufw_status" == step.get("register") for step in task.get("block", []))
    )
    delete = next(step for step in block if step.get("register") == "proxy_ufw_removed")
    assert "regex_findall(proxy_ufw_retired_rule, multiline=true) | reverse" in delete["loop"]
    assert delete["ansible.builtin.command"]["argv"] == [
        "/usr/sbin/ufw",
        "--force",
        "delete",
        "{{ item }}",
    ]
