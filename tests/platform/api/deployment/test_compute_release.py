"""Publication must be independent of the client repository and any live server."""

import base64
import hashlib
import json
import shutil
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest
import yaml
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi.testclient import TestClient

from deploy import compute_release as publisher
from throng_api.agent_versions import policy, scheduling_restriction
from throng_api.app import create_app
from throng_api.config import Settings


def test_first_deployment_waits_for_the_catalog(tmp_path, monkeypatch):
    """A replacement VPS may already have a restored database at first startup."""
    root = Path(__file__).resolve().parents[4]
    (play,) = yaml.safe_load((root / "infra/playbooks/setup-platform.yml").read_text())
    initial = next(
        task["ansible.builtin.copy"]["content"]
        for task in play["tasks"]
        if task.get("ansible.builtin.copy", {}).get("dest") == "/etc/throng/throng.env"
    )
    monkeypatch.delenv("THRONG_AGENT_RELEASE_MANIFEST", raising=False)
    computer = SimpleNamespace(agent_version="0.1.0-macos", host_os="macos")
    for template in (initial, (root / "deploy/server.env.example").read_text()):
        env = tmp_path / "throng.env"
        env.write_text(template.replace("/opt/mutating", str(tmp_path)))
        settings = Settings(_env_file=env)
        assert scheduling_restriction(settings, computer) == "unavailable"
        assert settings.agent_release_manifest == tmp_path / "compute/live/public/manifest.json"


def test_compute_setup_allows_a_cold_controller_to_catch_up():
    """Give a cold controller the full 15 minutes even when probes fail immediately."""
    playbooks = Path(__file__).resolve().parents[4] / "infra/playbooks"
    for name, result in [
        ("setup-compute-releases", "ready"),
        ("recover-release", "recovery_health"),
    ]:
        play = yaml.safe_load((playbooks / f"{name}.yml").read_text())[0]
        probe = next(task for task in play["tasks"] if task.get("register") == result)
        assert probe["retries"] * probe["delay"] >= 900
        assert probe["ansible.builtin.uri"]["timeout"] <= 5


def test_recovery_only_probes_old_urls_when_installers_are_local():
    """Skip pre-sync download probes when recovery restored only the metadata."""
    playbooks = Path(__file__).resolve().parents[4] / "infra/playbooks"
    tasks = yaml.safe_load((playbooks / "setup-compute-releases.yml").read_text())[0]["tasks"]
    steps = [step for task in tasks for step in task.get("block", [task])]
    scan = next(step for step in steps if step.get("register") == "installers")
    assert scan["ansible.builtin.find"]["patterns"] == "compute-*"
    before, after = [
        step
        for step in steps
        if step.get("ansible.builtin.include_tasks") == "tasks/check-compute-downloads.yml"
    ]
    pull = next(
        step
        for step in steps
        if step.get("ansible.builtin.systemd_service", {}).get("name") == "compute-releases.service"
    )
    assert steps.index(scan) < steps.index(before) < steps.index(pull) < steps.index(after)
    assert "installers.matched > 0" in before["when"]
    assert "when" not in after


def test_repeated_policy_checks_reuse_only_the_current_catalog(tmp_path):
    """Cache the active catalog until its symlink changes or disappears."""
    live = tmp_path / "live"
    for name, urgent in (("old", False), ("new", True)):
        folder = tmp_path / name
        folder.mkdir()
        floor = "1.1.0-test" if urgent else "0.0.0-test"
        row = {"minimum": floor, "emergency": floor, "latest": "1.1.0-test"}
        (folder / "manifest.json").write_text(json.dumps({"build": 105, "releases": {"test": row}}))
    manifest = live / "manifest.json"
    live.symlink_to("old")
    with patch("throng_api.agent_versions.json.loads", wraps=json.loads) as parse:
        for _ in range(10):
            assert policy(manifest, "1.0.0-test") == ("", 105)
        assert parse.call_count == 1
        pending = tmp_path / "next"
        pending.symlink_to("new")
        pending.replace(live)
        assert policy(manifest, "1.0.0-test") == ("emergency", 0)
        live.unlink()
        assert policy(manifest, "1.0.0-test") == ("unavailable", 0)


def test_atomic_publish_and_refresh(tmp_path):
    """A partial rollout never changes the public installer or the signed minimum."""
    root = tmp_path / "compute"
    site = tmp_path / "site"
    key = Ed25519PrivateKey.generate()
    public = tmp_path / "public"
    public.write_bytes(base64.b64encode(key.public_key().public_bytes_raw()))
    root.mkdir()
    live = root / "live"
    checked = []

    def check(item):
        checked.append(item["name"])
        assert not (live / "public" / item["name"]).exists()

    def publish(payload=None, probe=check):
        publisher.publish(payload, root=root, site=site, key=public, check=probe)

    versions = {}
    for channel in ("test", "linux"):
        for lang in ("ru", ""):
            path = site / lang / "downloads" / channel / "index.html"
            path.parent.mkdir(parents=True)
            path.write_text(f'<div data-compute-release="{channel}"><p>Soon</p></div>')

    def prepare(patch, targets):
        for name in targets:
            latest = f"0.1.{patch}-{name}"
            files = []
            for arch in ("arm64", "x64"):
                name_on_disk = f"compute-{latest}-{arch}.zip"
                files.append(
                    {
                        "name": name_on_disk,
                        "arch": arch,
                        "size": len(name_on_disk),
                        "sha256": hashlib.sha256(name_on_disk.encode()).hexdigest(),
                    }
                )
            versions[name] = {
                "build": 101 + patch,
                "latest": latest,
                "minimum": latest if patch else "0.0.0-" + name,
                "emergency": latest if patch else "0.0.0-" + name,
                "severity": "emergency" if patch else "normal",
                "files": files,
            }
        data = {
            "schema": 1,
            "build": 101 + patch,
            "version": f"0.1.{patch}",
            "releases": versions,
        }
        if patch:
            data["cdn"] = publisher.CDN
        payload = json.dumps(data, sort_keys=True, separators=(",", ":")).encode()
        data["signature"] = base64.b64encode(key.sign(payload)).decode()
        return json.dumps(data).encode()

    publish(json.dumps(publisher.EMPTY).encode())
    assert json.loads((live / "public/manifest.json").read_bytes()) == publisher.EMPTY
    first = prepare(0, ["test", "linux"])
    publish(first)
    assert len(checked) == 4
    russian = live / "pages/ru/downloads/test/index.html"
    assert "Версия 0.1.0-test" in russian.read_text()
    assert russian.read_text().count("SHA-256") == 2
    assert "Download · x64" in (live / "pages/downloads/test/index.html").read_text()
    old = live.resolve()
    assert list((live / "public").iterdir()) == [live / "public/manifest.json"]
    item = versions["linux"]["files"][0]
    address = f"{publisher.CDN}/compute-releases/{item['sha256']}/{item['name']}"
    linux = live / "pages/downloads/linux/index.html"
    assert address in linux.read_text()
    publish(first)
    assert live.resolve() == old and len(checked) == 4

    # The new site can be deployed before nginx and the polling service.
    legacy = live / "public" / item["name"]
    legacy.touch()
    if shutil.which("rsync"):
        publish()
        assert legacy.exists()
    with pytest.raises(OSError):
        publish(first, lambda item: (_ for _ in ()).throw(OSError("HTTP 503")))
    assert legacy.exists()
    with (
        patch.object(shutil, "rmtree", side_effect=OSError("busy")),
        pytest.raises(OSError, match="busy"),
    ):
        publish(first, lambda item: None)
    activated = live.resolve()
    assert activated != old and (old / "public" / item["name"]).exists()
    publish(first)
    assert live.resolve() == activated and not old.exists() and len(checked) == 4
    old = live.resolve()
    next_set = prepare(1, ["test"])
    # A replacement VPS starts with no local history and pulls a complete snapshot.
    restored = tmp_path / "restored"
    restored.mkdir()
    manifest = restored / "live/public/manifest.json"
    with pytest.raises(OSError):
        publisher.publish(
            next_set,
            root=restored,
            site=site,
            key=public,
            check=lambda item: (_ for _ in ()).throw(OSError("CDN unavailable")),
        )
    assert not (restored / "live").is_symlink()
    assert policy(manifest, "0.1.0-test")[0] == "unavailable"
    with pytest.raises(InvalidSignature):
        publisher.publish(
            next_set.replace(b"102", b"103"), root=restored, site=site, key=public, check=check
        )
    inconsistent = json.loads(next_set)
    inconsistent["releases"]["linux"]["minimum"] = "0.1.1-linux"
    with pytest.raises(ValueError, match="snapshot"):
        publisher.validate_change(inconsistent, publisher.EMPTY)
    publisher.publish(next_set, root=restored, site=site, key=public, check=check)
    assert policy(manifest, "0.1.0-test")[0] == "emergency"
    assert address in (restored / "live/pages/downloads/linux/index.html").read_text()
    assert "0.1.1-test" in (restored / "live/pages/downloads/test/index.html").read_text()
    with pytest.raises(ValueError, match="Stale"):
        publish(prepare(2, ["test"]))
    localized = site / "ru/downloads/test/index.html"
    original = localized.read_text()
    for broken in ("<p>Soon</p>", original.replace('="test"', '="linux"')):
        localized.write_text(broken)
        with pytest.raises(ValueError, match="translations"):
            publish(next_set)
        assert live.resolve() == old
    localized.write_text(original)
    with pytest.raises(OSError):
        publish(next_set, lambda item: (_ for _ in ()).throw(OSError("HTTP 503")))
    assert live.resolve() == old
    assert "0.1.0-test" in russian.read_text()
    publish(next_set)
    assert not old.exists() and "0.1.1-test" in russian.read_text()
    assert address in linux.read_text()
    assert list((live / "public").iterdir()) == [live / "public/manifest.json"]
    with pytest.raises(ValueError, match="Stale"):
        publish(first)
    (site / "downloads/test/index.html").write_text(
        "<div data-compute-release=test><p>Soon</p></div>FAQ"
    )
    publish()
    assert "FAQ" in (live / "pages/downloads/test/index.html").read_text()
    if shutil.which("rsync"):
        source = tmp_path / "new-hugo"
        shutil.copytree(site, source)
        (site / "obsolete.css").touch()
        (source / "new.css").touch()
        (source / "downloads/test/index.html").write_text(
            '<link href="/new.css"><div data-compute-release=test><p>Soon</p></div>'
        )
        publisher.publish(root=root, site=site, key=public, sync_from=source)
        assert (site / "new.css").is_file() and not (site / "obsolete.css").exists()
        assert "new.css" in (live / "pages/downloads/test/index.html").read_text()
    damaged = json.loads(prepare(2, ["test"]))
    damaged["build"] += 1
    with pytest.raises(InvalidSignature):
        publish(json.dumps(damaged).encode())
    assert list(root.glob("set-*")) == [live.resolve()]


def test_legacy_update_route(tmp_path):
    """Only signed filenames can reach the internal nginx proxy."""
    manifest = tmp_path / "manifest.json"
    settings = Settings(agent_release_manifest=manifest)
    client = TestClient(create_app(settings))
    name = "compute-0.1.1-test-arm64.zip"
    path = f"/compute-releases/{name}"
    assert client.get(path).status_code == 503
    assert client.get("/compute-releases/not-a-package").status_code == 404
    digest = "a" * 64
    item = {"name": name, "sha256": digest}
    manifest.write_text(json.dumps({"releases": {"test": {"files": [item]}}}))
    for method in ("GET", "HEAD"):
        response = client.request(method, path)
        assert response.status_code == 200
        assert response.headers["X-Accel-Redirect"] == f"/compute-releases/{digest}/{name}"
        assert not response.content
    assert client.get(path.replace("arm64", "x64")).status_code == 404
    manifest.write_text(manifest.read_text().replace(digest, "../../private"))
    assert client.get(path).status_code == 404
    manifest.write_text(json.dumps(publisher.EMPTY))
    assert client.get(path).status_code == 404


@pytest.mark.skipif(not shutil.which("nginx"), reason="nginx required")
def test_nginx_streams_legacy_downloads_without_redirects(tmp_path):
    """Exercise the real nginx template against an isolated metadata service and CDN."""
    import socket
    import subprocess
    import time

    import httpx

    name = "compute-0.1.1-linux-arm64.deb"
    path = f"/compute-releases/{name}"
    target = f"/compute-releases/{'a' * 64}/{name}"
    asset = tmp_path / target.lstrip("/")
    asset.parent.mkdir(parents=True)
    asset.write_bytes(b"abcdef")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    origin = f"http://127.0.0.1:{port}"
    routes = Path(publisher.__file__).with_name("compute-downloads.nginx").read_text()
    routes = (
        routes.replace("http://127.0.0.1:8000", origin + "/lookup$uri")
        .replace("{{ compute_resolvers }}", "127.0.0.1")
        .replace("{{ compute_cdn }}", origin + "/cdn")
        .replace(
            "/etc/ssl/certs/ca-certificates.crt",
            "/etc/ssl/cert.pem"
            if Path("/etc/ssl/cert.pem").exists()
            else "/etc/ssl/certs/ca-certificates.crt",
        )
    )
    config = tmp_path / "nginx.conf"
    config.write_text(f"""
        daemon off;
        master_process off;
        pid nginx.pid;
        error_log stderr;
        events {{}}
        http {{
            access_log off;
            server {{
                listen 127.0.0.1:{port};
                location = /lookup{path} {{ add_header X-Accel-Redirect {target}; return 200; }}
                location = /cdn{target} {{ alias {asset}; }}
                {routes}
            }}
        }}
    """)
    (tmp_path / "logs").mkdir()
    server = subprocess.Popen(["nginx", "-p", str(tmp_path), "-c", str(config)])
    try:
        with httpx.Client(base_url=origin, trust_env=False) as client:
            for _ in range(100):
                assert server.poll() is None
                try:
                    result = client.head(path)
                    break
                except httpx.ConnectError:
                    time.sleep(0.02)
            else:
                pytest.fail("nginx did not start")
            assert result.status_code == 200 and result.headers["Content-Length"] == "6"
            assert result.headers["X-Compute-Delivery"] == "cdn"
            assert client.get(path).content == b"abcdef"
            partial = client.get(path, headers={"Range": "bytes=1-3"})
            assert partial.status_code == 206 and partial.content == b"bcd"
            assert client.get(target).status_code == 404
    finally:
        server.terminate()
        server.wait(timeout=5)
