"""Check Intra's deployment contracts without touching a host installation."""

import json
import os
import re
import secrets
import shlex
import shutil
import sqlite3
import subprocess
import sys
import time
from base64 import b64encode
from contextlib import closing
from pathlib import Path

import pytest
import yaml
from argon2 import PasswordHasher
from cryptography.hazmat.primitives.hashes import SHA1
from cryptography.hazmat.primitives.twofactor.totp import TOTP

from tests.platform.api.deployment.test_native import request, unused_port, wait_for
from throng_api.cli import migrate
from throng_api.config import Settings

ROOT = Path(__file__).resolve().parents[4]
PLAYBOOKS = ROOT / "infra/playbooks"
HOST = "intra.mutating.tech"
needs_ansible = pytest.mark.skipif(
    not shutil.which("ansible-playbook"), reason="Ansible is installed in deployment CI"
)


def read_play(name):
    """Read a single play from the versioned deployment files."""
    (play,) = yaml.safe_load((PLAYBOOKS / name).read_text())
    return play


def local_play(directory, tasks, *, check_mode=False, **variables):
    """Run isolated tasks on localhost with no privilege escalation or external inventory."""
    path = directory / "local.yml"
    path.touch(mode=0o600)
    path.write_text(
        yaml.safe_dump(
            [
                {
                    "hosts": "localhost",
                    "gather_facts": False,
                    "become": False,
                    "tasks": tasks,
                    "vars": {"ansible_python_interpreter": sys.executable, **variables},
                }
            ],
            allow_unicode=True,
            sort_keys=False,
        )
    )
    locale = "en_US.UTF-8" if sys.platform == "darwin" else "C.UTF-8"
    return subprocess.run(
        [
            "ansible-playbook",
            "-i",
            "localhost,",
            "-c",
            "local",
            *(["--check"] if check_mode else []),
            str(path),
        ],
        cwd=directory,
        env={
            **os.environ,
            "LC_ALL": locale,
            "LANG": locale,
            "ANSIBLE_NOCOLOR": "1",
            "ANSIBLE_LOG_PATH": os.devnull,
        },
        capture_output=True,
        text=True,
        timeout=60,
    )


def test_local_intra_files_stay_out_of_git_and_the_verification_image(tmp_path):
    """Check private files outside data/, including SQLite's temporary journals."""
    shutil.copyfile(ROOT / ".gitignore", tmp_path / ".gitignore")
    subprocess.run(["git", "init", "--quiet"], cwd=tmp_path, check=True)
    exclusions = (ROOT / "tests/verification.Dockerfile.dockerignore").read_text().splitlines()
    for suffix in (".db", ".key", ".db-journal", ".db-wal", ".db-shm"):
        name = f"platform/intra/private/auth{suffix}"
        subprocess.run(["git", "check-ignore", "-q", name], cwd=tmp_path, check=True)
        assert "**/*" + suffix in exclusions


def test_intra_release_guards_and_service_lifecycle():
    """A missing UI blocks activation and a failed readiness check blocks rotation."""
    unit = (ROOT / "deploy/intra.service").read_text().splitlines()
    assert {
        "User=throng",
        "Group=throng",
        "PartOf=throng.service",
        "After=throng.service",
        "WantedBy=throng.service",
        "UMask=0077",
        "NoNewPrivileges=true",
        "Environment=INTRA_ORIGIN=https://intra.mutating.tech",
        "Environment=INTRA_AUTH_DB=/var/lib/throng/intra/auth.db",
        "ConditionPathExists=/opt/mutating/current/platform/intra/dist/index.html",
    } <= set(unit)
    setup = read_play("setup-intra.yml")
    state = next(
        t["ansible.builtin.file"]
        for t in setup["tasks"]
        if t.get("ansible.builtin.file", {}).get("state") == "directory"
    )
    assert state["path"] == "/var/lib/throng/intra" and state["mode"] == "0700"
    assert state["owner"] == state["group"] == "throng"
    cert = next(
        t["ansible.builtin.command"]["argv"]
        for t in setup["tasks"]
        if "ansible.builtin.command" in t
    )
    assert cert[:2] == ["certbot", "certonly"]
    assert cert[-2:] == ["-d", HOST] and "--keep-until-expiring" in cert
    assert cert[cert.index("--webroot-path") + 1] == "/var/www/letsencrypt"
    for name in ("deploy-platform.yml", "rotate-deployments.yml"):
        tasks = read_play(name)["tasks"]
        verify = next(
            t for t in tasks if t.get("ansible.builtin.include_tasks") == "tasks/verify-intra.yml"
        )
        assert verify["when"] == "intra_service.stat.exists"
        probe = next(t for t in tasks if t.get("register") == "intra_service")
        assert probe["ansible.builtin.stat"]["path"] == "/etc/systemd/system/intra.service"
        activate = next(
            t
            for t in tasks
            if "/usr/local/sbin/mutating-activate"
            in t.get("ansible.builtin.command", {}).get("argv", [])
        )
        if name == "deploy-platform.yml":
            require = next(t for t in tasks if "intra_server/app.py" in t.get("loop", []))
            assert "dist/index.html" in require["loop"] and require["when"] == verify["when"]
            assert (
                tasks.index(probe)
                < tasks.index(require)
                < tasks.index(activate)
                < tasks.index(verify)
            )
        else:
            assert tasks.index(probe) < tasks.index(verify) < tasks.index(activate)


@needs_ansible
def test_intra_staging_rejects_incomplete_bundles_and_server_before_activation(tmp_path):
    """Run the manual release checks against an incomplete UI or missing Python module."""
    tasks = read_play("deploy-platform.yml")["tasks"]
    start = next(i for i, t in enumerate(tasks) if "intra_server/app.py" in t.get("loop", []))
    end = next(i for i, t in enumerate(tasks) if t.get("register") == "activation")
    gate = tasks[start:end]
    require, read, bundles, load = gate
    assert require["ansible.builtin.command"]["argv"][0] == "test"
    assert "ansible.builtin.slurp" in read
    assert bundles["ansible.builtin.include_tasks"] == "tasks/verify-intra-assets.yml"
    argv = load["ansible.builtin.command"]["argv"]
    assert argv[:4] == ["runuser", "-u", "throng", "--"]
    assert argv[4].endswith("/platform/api/.venv/bin/python")
    assert argv[5:8] == ["-I", "-B", "-c"]
    argv[:5] = [sys.executable]
    directory = tmp_path / "release/platform/intra"
    shutil.copytree(
        ROOT / "platform/intra/intra_server",
        directory / "intra_server",
        ignore=shutil.ignore_patterns("__pycache__"),
    )
    assets = directory / "dist/assets"
    assets.mkdir(parents=True)
    index = directory / "dist/index.html"
    index.write_text(
        '<script src="/assets/main.js"></script><link rel="stylesheet" href="/assets/ui.css">'
    )
    (assets / "ui.css").write_text("body {}")
    shutil.copytree(PLAYBOOKS / "tasks", tmp_path / "tasks")

    def check():
        return local_play(
            tmp_path,
            gate,
            release_root=str(tmp_path),
            release_id="release",
            intra_service={"stat": {"exists": True}},
        )

    assert check().returncode != 0
    (assets / "main.js").write_text("void 0")
    ready = check()
    assert ready.returncode == 0, ready.stdout + ready.stderr
    routes = directory / "intra_server/routes.py"
    routes.unlink()
    incomplete = check()
    assert incomplete.returncode != 0 and "intra_server.routes" in incomplete.stdout
    shutil.copyfile(ROOT / "platform/intra/intra_server/routes.py", routes)
    (assets / "ui.css").write_text("")
    assert check().returncode != 0
    index.write_text("<html></html>")
    assert check().returncode != 0


@needs_ansible
def test_intra_admin_playbook_retries_then_revokes(tmp_path):
    """Use the actual retry loop, stdin, Python utility and private SQLite store."""
    play = read_play("intra-admin.yml")
    task_dir = tmp_path / "tasks"
    task_dir.mkdir()
    path = task_dir / "apply-intra-admin.yml"
    tasks = yaml.safe_load((PLAYBOOKS / "tasks" / path.name).read_text())
    prompt, apply, _ = tasks[0]["block"]
    assert prompt["ansible.builtin.pause"]["echo"] is False
    assert prompt["no_log"] and apply["no_log"]
    # Replace the terminal with deterministic input. Only run the unprivileged
    # Python portion of the command, against a fresh store in this test directory.
    prompt.pop("ansible.builtin.pause")
    name = prompt.pop("register")
    prompt["ansible.builtin.set_fact"] = {name: {"user_input": "{{ answers[intra_attempt - 1] }}"}}
    command = apply["ansible.builtin.command"]
    assert command["argv"][:4] == ["runuser", "-u", "throng", "--"]
    assert command["argv"][6] == "/usr/local/lib/mutating/intra_auth.py"
    command["argv"] = [
        sys.executable,
        "-I",
        str(ROOT / "platform/intra/intra_server/auth.py"),
        *command["argv"][-2:],
    ]
    database = tmp_path / "private/auth.db"
    apply["environment"]["INTRA_AUTH_DB"] = str(database)
    path.write_text(yaml.safe_dump(tasks, allow_unicode=True, sort_keys=False))
    checks, install, attempts, confirm, receipt = play["tasks"]
    assert receipt["delegate_to"] == "localhost" and receipt["become"] is False
    assert install["ansible.builtin.copy"]["dest"] == "/usr/local/lib/mutating/intra_auth.py"
    payload = tmp_path / "input.json"
    seed = secrets.token_bytes(20)
    enrollment = {
        "hash": PasswordHasher().hash(secrets.token_urlsafe()),
        "seed": b64encode(seed).decode(),
    }
    payload.touch(mode=0o600)
    payload.write_text(json.dumps(enrollment))

    def run(action, answers, success):
        applied = tmp_path / "input.json.applied"
        applied.unlink(missing_ok=True)
        result = local_play(
            tmp_path,
            [checks, attempts, confirm, receipt],
            intra_action=action,
            intra_login="owner",
            intra_enrollment_file=str(payload),
            answers=answers,
        )
        output = result.stdout + result.stderr
        if any(value in output for value in [*enrollment.values(), *answers]):
            pytest.fail("Ansible exposed enrollment material", pytrace=False)
        assert (result.returncode == 0) == success, output
        assert applied.is_file() == success
        return output

    now = int(time.time())
    code = TOTP(seed, 6, SHA1(), 30).generate(now).decode()
    run("set", ["invalid-code", code], True)
    with closing(sqlite3.connect(database)) as conn:
        row = conn.execute("SELECT login, last_step FROM admins").fetchone()
        assert row == ("owner", now // 30)
        failed = run("set", ["invalid-one", "invalid-two", "invalid-three"], False)
        assert "Учётная запись не изменена" in failed
        assert conn.execute("SELECT login, last_step FROM admins").fetchone() == row
        payload.write_text("{}")
        run("revoke", [], True)
        assert conn.execute("SELECT COUNT(*) FROM admins").fetchone()[0] == 0


@needs_ansible
def test_intra_admin_cli_rejects_empty_inventory(tmp_path):
    """A skipped play must not be reported as an applied account change."""
    inventory = tmp_path / "empty.ini"
    inventory.touch()
    locale = "en_US.UTF-8" if sys.platform == "darwin" else "C.UTF-8"
    result = subprocess.run(
        [
            sys.executable,
            str(ROOT / "platform/intra/admin.py"),
            "revoke",
            "owner",
            "--",
            "-i",
            str(inventory),
            "-c",
            "local",
        ],
        cwd=tmp_path,
        env={**os.environ, "LC_ALL": locale, "LANG": locale, "ANSIBLE_LOG_PATH": os.devnull},
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode != 0
    assert "Ansible не подтвердил" in result.stderr


def render_routes(tmp_path, http, https, backend):
    """Render both stages of the production template and bind them only to loopback."""
    tasks = []
    for enabled in (False, True):
        tasks.append(
            {
                "name": "Render Intra virtual host",
                "ansible.builtin.template": {
                    "src": str(ROOT / "deploy/nginx-intra.conf.j2"),
                    "dest": str(tmp_path / f"site-{enabled}"),
                },
                "vars": {"intra_tls": enabled},
            }
        )
    result = local_play(tmp_path, tasks)
    assert result.returncode == 0, result.stdout + result.stderr
    for enabled in (False, True):
        site = (tmp_path / f"site-{enabled}").read_text()
        assert (f"server_name {HOST};" in site) and (("ssl_certificate " in site) == enabled)
        assert ("proxy_pass " in site) == enabled
        site = re.sub(r"^\s*listen \[::\].*;\n", "", site, flags=re.MULTILINE)
        site = site.replace("listen 80;", f"listen 127.0.0.1:{http};")
        site = site.replace("listen 443 ssl;", f"listen 127.0.0.1:{https} ssl;")
        site = site.replace("127.0.0.1:8002", f"127.0.0.1:{backend}")
        site = site.replace(f"/etc/letsencrypt/live/{HOST}", str(tmp_path))
        site = site.replace("/var/www/letsencrypt", str(tmp_path))
        config = tmp_path / "nginx.conf"
        config.write_text(
            f'pid "{tmp_path}/nginx.pid";\nerror_log "{tmp_path}/error.log";\n'
            "events { worker_connections 128; }\nhttp {\naccess_log off;\n"
            f'client_body_temp_path "{tmp_path}/body";\nproxy_temp_path "{tmp_path}/proxy";\n'
            + site
            + "\n}"
        )
        command = ["nginx", "-p", f"{tmp_path}/", "-c", str(config)]
        subprocess.run([*command, "-t"], check=True, capture_output=True)
    return [*command, "-g", "daemon off;"]


@needs_ansible
@pytest.mark.skipif(
    not shutil.which("nginx")
    or not shutil.which("openssl")
    or not (ROOT / "platform/intra/dist/index.html").is_file(),
    reason="Requires nginx, OpenSSL and npm run build:intra, provided by web CI",
)
def test_intra_nginx_and_release_checks(tmp_path):
    """Serve the real Intra build through nginx and run the Ansible release probes."""
    http, https, backend = [unused_port() for _ in range(3)]
    cert = tmp_path / "fullchain.pem"
    subprocess.run(
        [
            "openssl",
            "req",
            "-x509",
            "-newkey",
            "rsa:2048",
            "-nodes",
            "-days",
            "1",
            "-subj",
            "/CN=localhost",
            "-addext",
            "subjectAltName=IP:127.0.0.1",
            "-keyout",
            str(tmp_path / "privkey.pem"),
            "-out",
            str(cert),
        ],
        check=True,
        capture_output=True,
    )
    challenge = tmp_path / ".well-known/acme-challenge/test"
    challenge.parent.mkdir(parents=True)
    challenge.write_text("intra-proof")
    nginx = render_routes(tmp_path, http, https, backend)
    unit = (ROOT / "deploy/intra.service").read_text()
    command = shlex.split(
        next(line for line in unit.splitlines() if line.startswith("ExecStart=")).split("=", 1)[1]
    )
    assert command[command.index("--host") + 1] == "127.0.0.1"
    assert command[command.index("--port") + 1] == "8002"
    command[0] = sys.executable
    command[command.index("--port") + 1] = str(backend)
    settings = Settings(
        database_url=f"sqlite+aiosqlite:///{tmp_path}/platform.db",
        storage_path=tmp_path / "files",
        _env_file=None,
    )
    migrate(settings)
    environment = {k: v for k, v in os.environ.items() if not k.startswith(("THRONG_", "INTRA_"))}
    environment.update(
        THRONG_DATABASE_URL=settings.database_url,
        THRONG_STORAGE_PATH=str(settings.storage_path),
        INTRA_AUTH_DB=str(tmp_path / "auth/auth.db"),
        INTRA_ORIGIN=f"https://{HOST}",
    )
    processes = []
    try:
        for args in (command, nginx):
            processes.append(
                subprocess.Popen(
                    args,
                    cwd=ROOT / "platform/api",
                    env=environment,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
            )
        wait_for(lambda: request(https, "/health/ready", HOST, True)[0] == 200)
        assert request(http, "/.well-known/acme-challenge/test", HOST)[2] == b"intra-proof"
        status, headers, _ = request(http, "/users?page=2", HOST)
        assert status == 308 and headers["location"] == f"https://{HOST}/users?page=2"
        status, headers, html = request(https, "/users?page=2", HOST, True)
        assert status == 200 and headers["strict-transport-security"] == "max-age=31536000"
        assert headers["cache-control"] == "no-store"
        assets = re.findall(rb'(?:src|href)="(/assets/[^"]+)"', html)
        assert any(asset.endswith(b".js") for asset in assets)
        assert any(asset.endswith(b".css") for asset in assets)
        for asset in assets:
            assert request(https, asset.decode(), HOST, True)[0] == 200

        # The limit is shared by clients with the same source IP. Exercise
        # the local nginx location with GET only, without submitting credentials.
        statuses = [request(https, "/api/login", HOST, True)[0] for _ in range(7)]
        assert statuses == [405] * 6 + [429]
        assert request(https, "/health/ready", HOST, True)[0] == 200

        probes = yaml.safe_load((PLAYBOOKS / "tasks/verify-intra.yml").read_text())
        probe = probes[0]
        expected = {
            "/": 200,
            "/health/ready": 200,
            "/users": 200,
            "/tariffs": 200,
            "/api/session": 401,
            "/api/dashboard": 401,
            "/api/users": 401,
            "/api/tariffs": 401,
        }
        assert {item["path"]: item["status"] for item in probe["loop"]} == expected
        uri = probe["ansible.builtin.uri"]
        assert uri["url"].startswith(f"https://{HOST}") and uri["follow_redirects"] == "none"
        uri.update(
            url=uri["url"].replace(HOST, f"127.0.0.1:{https}"),
            headers={"Host": HOST},
            ca_path=str(cert),
            use_proxy=False,
        )
        assets_file = PLAYBOOKS / "tasks/verify-intra-assets.yml"
        asset_tasks = yaml.safe_load(assets_file.read_text())
        asset_uri = next(
            task["ansible.builtin.uri"] for task in asset_tasks if "ansible.builtin.uri" in task
        )
        assert asset_uri["url"] == f"https://{HOST}{{{{ item }}}}"
        asset_uri.update(
            url=asset_uri["url"].replace(HOST, f"127.0.0.1:{https}"),
            headers={"Host": HOST},
            ca_path=str(cert),
            use_proxy=False,
        )
        (tmp_path / assets_file.name).write_text(yaml.safe_dump(asset_tasks, sort_keys=False))
        preview = local_play(tmp_path, probes, check_mode=True)
        assert preview.returncode == 0, preview.stdout + preview.stderr
        result = local_play(tmp_path, probes)
        assert result.returncode == 0, result.stdout + result.stderr
        assert all(
            asset.decode() in result.stdout for asset in assets if asset.endswith((b".js", b".css"))
        )
    finally:
        for process in reversed(processes):
            process.terminate()
            process.wait(timeout=10)
