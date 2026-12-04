"""An origin upgrade reconciles assets it previously installed."""

import fcntl
import json
import os
import runpy
import shutil
import subprocess
import sys
import time
import urllib.request
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, call

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[4]
ORIGIN_CREDENTIALS_SCRIPT = ROOT / "deploy/cleanup_origin_credentials.py"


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
    assert tasks[0]["no_log"] is True
    assert "become_user" not in tasks[0]
    assert tasks[0]["ansible.builtin.script"] == {
        "cmd": "{{ (project_source + '/deploy/cleanup_origin_credentials.py') | quote }} "
        "/etc/throng/throng.env /var/lib/throng /opt/mutating/releases throng.service",
        "executable": "/usr/bin/python3",
    }
    assert tasks[1]["ansible.builtin.file"] == {
        "path": "/etc/throng/powercell",
        "state": "absent",
    }
    upgrade = (
        (ROOT / "docs/deployment.md")
        .read_text()
        .split("## Обновление Power Cell", 1)[1]
        .split("## CI", 1)[0]
    )
    assert "setup-proxy.yml" in upgrade
    assert upgrade.index("повторное подключение") < upgrade.index("--tags origin-credentials")


@pytest.mark.parametrize("storage_style", ["absolute", "relative", "continued"])
def test_origin_cleans_environment_and_enrollment_fallbacks(tmp_path, storage_style):
    """Remove complete env entries and the fallbacks used by retained API releases."""
    managed = tmp_path / "managed data"
    releases = tmp_path / "releases"
    api_roots = [releases / name / "platform/api" for name in ("retired", "current")]
    configured = Path("configured data")
    if storage_style != "relative":
        configured = tmp_path / configured
    directories = {managed, *(api / "data" for api in api_roots)}
    directories.update(api / configured for api in api_roots)
    for directory in directories:
        directory.mkdir(parents=True)
        (directory / ".enrollment-secret").write_text("retired")
        (directory / "throng.db").write_text("database")

    unrelated = tmp_path / "external/platform/api/data"
    unrelated.mkdir(parents=True)
    unrelated_secret = unrelated / ".enrollment-secret"
    unrelated_secret.write_text("unrelated")
    (releases / "linked-release").symlink_to(tmp_path / "external", target_is_directory=True)
    shared = managed / "shared"
    shared.mkdir()
    shared_secret = shared / ".enrollment-secret"
    shared_secret.write_text("retired")
    linked_api = releases / "managed-alias/platform/api"
    linked_api.mkdir(parents=True)
    (linked_api / "data").symlink_to(shared, target_is_directory=True)

    environment = tmp_path / "throng.env"
    storage = str(configured / "artifacts")
    if storage_style == "continued":
        storage = storage.replace(" ", "\\ ").replace("configured", "configu\\\nred")
    else:
        storage = f'"{storage}"'
    retained = (
        f"THRONG_STORAGE_PATH={storage}\n"
        'THRONG_ENROLLMENT_SECRET_OTHER="keep\nTHRONG_ENROLLMENT_SECRET=part of other value"\n'
        "KEEP_CONTINUED=other\\\nTHRONG_ENROLLMENT_SECRET=also part of other value\n"
        "# Keep this comment\n"
    )
    environment.write_text(
        '  export THRONG_ENROLLMENT_SECRET = "retired\nmultiline value"\n'
        "THRONG_POWERCELL_RELAY_URL=retired\n"
        "THRONG_ENROLLMENT_SECRET=retired\\\nsecond half of the secret\n"
        + retained
        + "throng_enrollment_secret=old\n"
    )
    environment.chmod(0o640)
    argv = [
        sys.executable,
        str(ORIGIN_CREDENTIALS_SCRIPT),
        str(environment),
        str(managed),
        str(releases),
    ]

    assert subprocess.check_output(argv, text=True) == "removed\n"
    assert environment.read_text() == retained
    assert environment.stat().st_mode & 0o777 == 0o640
    assert subprocess.check_output(argv, text=True) == ""
    for directory in directories:
        assert not (directory / ".enrollment-secret").exists()
        assert (directory / "throng.db").read_text() == "database"
    assert unrelated_secret.read_text() == "unrelated"
    assert not shared_secret.exists()


def test_origin_removes_fallback_without_environment(tmp_path):
    """Remove the fallback credential when the environment file is missing."""
    managed = tmp_path / "managed"
    managed.mkdir()
    secret = managed / ".enrollment-secret"
    secret.touch()
    argv = [
        sys.executable,
        str(ORIGIN_CREDENTIALS_SCRIPT),
        str(tmp_path / "missing.env"),
        str(managed),
        str(tmp_path / "releases"),
    ]
    assert subprocess.check_output(argv) == b"removed\n"
    assert not secret.exists()
    assert subprocess.check_output(argv) == b""


def test_origin_cleans_the_managed_environment_backup(tmp_path):
    """Remove retired credentials from the managed backup and its storage."""
    environment = tmp_path / "throng.env"
    environment.write_text("KEEP=current\n")
    old_storage = tmp_path / "previous-storage"
    old_storage.mkdir()
    secret = old_storage / ".enrollment-secret"
    secret.touch()
    retained = f"THRONG_STORAGE_PATH={old_storage}/artifacts\nKEEP=previous\n"
    original = retained + "THRONG_ENROLLMENT_SECRET=fake\n"
    backup = tmp_path / "throng.env.2189.2026-11-25@16:19:00~"
    backup.write_text(original)
    backup.chmod(0o640)
    manual = tmp_path / "throng.env.manual~"
    manual.write_text(original)
    alias = tmp_path / "throng.env.2189.2026-11-25@16:20:00~"
    alias.symlink_to(manual)
    argv = [
        sys.executable,
        str(ORIGIN_CREDENTIALS_SCRIPT),
        str(environment),
        str(tmp_path / "managed"),
        str(tmp_path / "releases"),
    ]
    assert subprocess.check_output(argv) == b"removed\n"
    assert backup.read_text() == retained
    assert backup.stat().st_mode & 0o777 == 0o640
    assert not secret.exists()
    assert environment.read_text() == "KEEP=current\n"
    assert alias.is_symlink()
    assert manual.read_text() == original
    assert subprocess.check_output(argv) == b""


def test_origin_can_run_on_system_python_38(tmp_path):
    """Remove a retired setting when the cleanup runs under Python 3.8."""
    python = shutil.which("python3.8")
    if python is None:
        pytest.skip("System Python 3.8 is unavailable")
    environment = tmp_path / "throng.env"
    environment.write_text("THRONG_ENROLLMENT_SECRET=fake\nKEEP=value\n")
    assert (
        subprocess.check_output(
            [
                python,
                str(ORIGIN_CREDENTIALS_SCRIPT),
                str(environment),
                str(tmp_path),
                str(tmp_path / "releases"),
            ]
        )
        == b"removed\n"
    )
    assert environment.read_text() == "KEEP=value\n"


@pytest.mark.parametrize(
    ("contents", "retained"),
    [
        (
            "KEEP_FIRST='backslash\\'\nTHRONG_ENROLLMENT_SECRET=fake\nKEEP_LAST='keep'\n",
            "KEEP_FIRST='backslash\\'\nKEEP_LAST='keep'\n",
        ),
        ("THRONG_ENROLLMENT_SECRET='backslash\\'\nKEEP='keep'\n", "KEEP='keep'\n"),
    ],
)
def test_origin_single_quotes_treat_backslash_literally(tmp_path, contents, retained):
    """EnvironmentFile single quotes can end immediately after a literal backslash."""
    environment = tmp_path / "throng.env"
    environment.write_text(contents)
    result = subprocess.check_output(
        [
            sys.executable,
            str(ORIGIN_CREDENTIALS_SCRIPT),
            str(environment),
            str(tmp_path),
            str(tmp_path / "releases"),
        ],
        text=True,
    )
    assert result == "removed\n"
    assert environment.read_text() == retained


@pytest.mark.parametrize("first_retired", [True, False])
def test_origin_preserves_crlf_boundaries_after_an_escape(tmp_path, first_retired):
    """Preserve CRLF boundaries around a backslash at the end of an assignment."""
    environment = tmp_path / "throng.env"
    if first_retired:
        retained = b"KEEP=value\r\n"
        environment.write_bytes(b"THRONG_ENROLLMENT_SECRET=fake\\\r\n" + retained)
    else:
        retained = b"KEEP=value\\\r\n"
        environment.write_bytes(retained + b"THRONG_ENROLLMENT_SECRET=fake\r\n")

    assert (
        subprocess.check_output(
            [
                sys.executable,
                str(ORIGIN_CREDENTIALS_SCRIPT),
                str(environment),
                str(tmp_path),
                str(tmp_path / "releases"),
            ]
        )
        == b"removed\n"
    )
    assert environment.read_bytes() == retained


def test_origin_environment_records_can_join_multiple_quoted_segments(tmp_path):
    """Resolve a storage path split across adjacent quoted segments."""
    managed = tmp_path / "managed"
    storage = tmp_path / "custom" / "data directory"
    storage.mkdir(parents=True)
    secret = storage / ".enrollment-secret"
    secret.touch()
    environment = tmp_path / "throng.env"
    retained = (
        f"THRONG_STORAGE_PATH=\"{storage.parent}/\" '{storage.name}/artifacts'\n"
        "KEEP=\"first\" 'second\nTHRONG_ENROLLMENT_SECRET=literal\nthird'\n"
    )
    environment.write_text("THRONG_ENROLLMENT_SECRET=\"first\" 'second\nthird'\n" + retained)

    result = subprocess.check_output(
        [
            sys.executable,
            str(ORIGIN_CREDENTIALS_SCRIPT),
            str(environment),
            str(managed),
            str(tmp_path / "releases"),
        ],
        text=True,
    )
    assert result == "removed\n"
    assert environment.read_text() == retained
    assert not secret.exists()


def test_origin_keeps_a_separator_after_a_continued_comment(tmp_path):
    """Keep the following assignment visible to systemd after a continued comment."""
    environment = tmp_path / "throng.env"
    comment = "# Older systemd continues this comment\\\n"
    setting = "THRONG_ALLOW_REGISTRATION=false\n"
    environment.write_text(comment + "THRONG_ENROLLMENT_SECRET=fake\n" + setting)

    assert (
        subprocess.check_output(
            [
                sys.executable,
                str(ORIGIN_CREDENTIALS_SCRIPT),
                str(environment),
                str(tmp_path),
                str(tmp_path / "releases"),
            ]
        )
        == b"removed\n"
    )
    assert environment.read_text() == comment + "\n" + setting


def test_origin_cleans_configured_paths_for_both_systemd_comment_behaviors(tmp_path):
    """Remove credentials from storage paths reachable under either comment rule."""
    first, second = tmp_path / "first", tmp_path / "second"
    for directory in (first, second):
        directory.mkdir()
        (directory / ".enrollment-secret").touch()
    environment = tmp_path / "throng.env"
    configuration = (
        f"THRONG_STORAGE_PATH={first}/artifacts\n"
        "# Older systemd continues this comment\\\n"
        f"THRONG_STORAGE_PATH={second}/artifacts\n"
    )
    environment.write_text(configuration)

    assert (
        subprocess.check_output(
            [
                sys.executable,
                str(ORIGIN_CREDENTIALS_SCRIPT),
                str(environment),
                str(tmp_path),
                str(tmp_path / "releases"),
            ]
        )
        == b"removed\n"
    )
    assert environment.read_text() == configuration
    assert not any((directory / ".enrollment-secret").exists() for directory in (first, second))


@pytest.mark.parametrize(("version", "legacy"), [("252.39-1~deb12u1", True), ("v254.1", False)])
def test_origin_uses_the_running_systemd_comment_rules(
    tmp_path, monkeypatch, capsys, version, legacy
):
    """Apply the running systemd manager's comment rules to environment cleanup."""
    main = runpy.run_path(str(ORIGIN_CREDENTIALS_SCRIPT))["main"]
    manager = ["systemctl", "show", "--property=Version", "--value"]
    main_pid = ["systemctl", "show", "--property=MainPID", "--value", "throng.service"]
    output = {
        ("systemctl", "--version"): b"systemd 255\n",
        tuple(manager): version + "\n",
        tuple(main_pid): "0\n",
    }
    systemctl = Mock(side_effect=lambda args, **_: output[tuple(args)])
    monkeypatch.setattr(subprocess, "check_output", systemctl)
    environment = tmp_path / "throng.env"
    comment = "# Older systemd continues this comment\\\n"
    first_line = comment + "IGNORED='\n"
    last_line = "finish of example'\n"
    original = first_line + "THRONG_ENROLLMENT_SECRET=fake\n" + last_line
    environment.write_text(original)

    main([str(environment), str(tmp_path), str(tmp_path / "releases"), "throng.service"])
    result = capsys.readouterr().out
    if legacy:
        assert result == "removed\n"
        assert environment.read_text() == first_line + last_line
    else:
        assert result == ""
        assert environment.read_text() == original
    assert systemctl.call_args_list == [
        call(manager, text=True),
        call(main_pid, text=True),
    ]


def test_origin_cleanup_uses_the_activation_lock(tmp_path, monkeypatch):
    """Acquire the activation lock before changing the environment or credentials."""
    main = runpy.run_path(str(ORIGIN_CREDENTIALS_SCRIPT))["main"]
    monkeypatch.setattr(subprocess, "check_output", Mock(side_effect=["252\n", "0\n"]))
    environment = tmp_path / "throng.env"
    original = "THRONG_ENROLLMENT_SECRET=fake\n"
    environment.write_text(original)
    managed = tmp_path / "managed"
    managed.mkdir()
    secret = managed / ".enrollment-secret"
    secret.touch()
    argv = [
        str(environment),
        str(managed),
        str(tmp_path / "releases"),
        "throng.service",
    ]
    with (tmp_path / "deploy.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        with pytest.raises(BlockingIOError):
            main(argv)
        assert environment.read_text() == original
        assert secret.exists()
    main(argv)
    assert environment.read_text() == ""
    assert not secret.exists()


@pytest.mark.parametrize(
    ("pid", "entries", "child_entries", "expected"),
    [
        ("0", b"THRONG_ENROLLMENT_SECRET=fake\0", b"", False),
        ("42", b"THRONG_ENROLLMENT_SECRET_OTHER=keep\0", b"", False),
        ("42", b"THRONG_ENROLLMENT_SECRET=fake\0OTHER=keep\0", b"", True),
        ("42", b"OTHER=keep\0", b"THRONG_ENROLLMENT_SECRET=fake\0", True),
    ],
)
def test_cleanup_refreshes_only_the_active_service_with_retired_environment(
    tmp_path, monkeypatch, pid, entries, child_entries, expected
):
    """Refresh an active unit when its main process or a child has a retired setting."""
    refresh = runpy.run_path(str(ORIGIN_CREDENTIALS_SCRIPT))["refresh_service"]
    process = tmp_path / pid
    process.mkdir()
    (process / "environ").write_bytes(entries)
    task = process / "task" / pid
    task.mkdir(parents=True)
    (task / "children").write_text("43 44")
    child = tmp_path / "44"
    child.mkdir()
    (child / "environ").write_bytes(child_entries)
    show = Mock(return_value=pid + "\n")
    restart = Mock()
    probe = Mock(side_effect=lambda *_args, **_kwargs: nullcontext(SimpleNamespace(status=200)))
    monkeypatch.setattr(subprocess, "check_output", show)
    monkeypatch.setattr(subprocess, "run", restart)
    monkeypatch.setattr(urllib.request, "urlopen", probe)
    environment = tmp_path / "throng.env"
    environment.touch()
    assert refresh("throng.service", environment, tmp_path) is expected
    show.assert_called_once_with(
        ["systemctl", "show", "--property=MainPID", "--value", "throng.service"],
        text=True,
    )
    if expected:
        restart.assert_called_once_with(["systemctl", "try-restart", "throng.service"], check=True)
        assert [request.args[0] for request in probe.call_args_list] == [
            "http://127.0.0.1:8000/health/ready",
            "http://127.0.0.1:8001/login",
        ]
    else:
        restart.assert_not_called()
        probe.assert_not_called()


@pytest.mark.parametrize("dashboard_recovers", [True, False])
def test_cleanup_checks_readiness_after_refresh(tmp_path, monkeypatch, dashboard_recovers):
    """Wait for both the API and dashboard to recover after a refresh."""
    refresh = runpy.run_path(str(ORIGIN_CREDENTIALS_SCRIPT))["refresh_service"]
    environment = tmp_path / "throng.env"
    environment.touch()
    process = tmp_path / "42"
    process.mkdir()
    (process / "environ").write_bytes(b"THRONG_ENROLLMENT_SECRET=fake\0")
    ready = nullcontext(SimpleNamespace(status=200))
    probe = Mock(
        side_effect=[
            ready,
            ConnectionRefusedError(),
            ready,
            ready if dashboard_recovers else ConnectionRefusedError(),
        ]
    )
    restart = Mock()
    monkeypatch.setattr(subprocess, "check_output", Mock(return_value="42\n"))
    monkeypatch.setattr(subprocess, "run", restart)
    monkeypatch.setattr(urllib.request, "urlopen", probe)
    with monkeypatch.context() as fake_time:
        fake_time.setattr(time, "monotonic", Mock(side_effect=[0, 1, 120]))
        fake_time.setattr(time, "sleep", Mock())
        if dashboard_recovers:
            assert refresh("throng.service", environment, tmp_path)
        else:
            with pytest.raises(RuntimeError, match="API and dashboard"):
                refresh("throng.service", environment, tmp_path)
    assert probe.call_count == 4
    restart.assert_called_once()


def test_cleanup_ignores_a_child_exiting_during_inspection(tmp_path, monkeypatch):
    """Handle a child that exits while its environment is being read."""
    refresh = runpy.run_path(str(ORIGIN_CREDENTIALS_SCRIPT))["refresh_service"]
    process = tmp_path / "42"
    process.mkdir()
    (process / "environ").touch()
    task = process / "task" / "42"
    task.mkdir(parents=True)
    (task / "children").write_text("43")
    read = Path.read_bytes

    def read_bytes(path):
        if path == tmp_path / "43" / "environ":
            raise ProcessLookupError
        return read(path)

    monkeypatch.setattr(Path, "read_bytes", read_bytes)
    monkeypatch.setattr(subprocess, "check_output", Mock(return_value="42\n"))
    assert not refresh("throng.service", tmp_path / "throng.env", tmp_path)


def test_cleanup_does_not_stop_the_running_service_without_its_environment(tmp_path, monkeypatch):
    """Require the EnvironmentFile before restarting an active unit."""
    refresh = runpy.run_path(str(ORIGIN_CREDENTIALS_SCRIPT))["refresh_service"]
    process = tmp_path / "42"
    process.mkdir()
    (process / "environ").write_bytes(b"THRONG_ENROLLMENT_SECRET=fake\0")
    monkeypatch.setattr(subprocess, "check_output", Mock(return_value="42\n"))
    restart = Mock()
    monkeypatch.setattr(subprocess, "run", restart)

    with pytest.raises(FileNotFoundError):
        refresh("throng.service", tmp_path / "missing.env", tmp_path)
    restart.assert_not_called()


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
