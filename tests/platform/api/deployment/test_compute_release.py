"""Publication must be independent of the client repository and any live server."""

import base64
import hashlib
import json
import shutil

import pytest
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi.testclient import TestClient

from deploy import compute_release as publisher
from throng_api.app import create_app
from throng_api.config import Settings


def test_atomic_publish_and_refresh(tmp_path):
    """A partial rollout never changes the public installer or the signed minimum."""
    root = tmp_path / "compute"
    site = tmp_path / "site"
    key = Ed25519PrivateKey.generate()
    public = tmp_path / "public"
    public.write_bytes(base64.b64encode(key.public_key().public_bytes_raw()))
    initial = root / "set-initial/public"
    initial.mkdir(parents=True)
    live = root / "live"
    live.symlink_to("set-initial")
    (initial / "manifest.json").write_text(json.dumps(publisher.EMPTY))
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
                "minimum": "0.0.0-" + name,
                "emergency": "0.0.0-" + name,
                "severity": "normal",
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
    publish(first, lambda item: None)
    assert not legacy.exists() and not old.exists()
    old = live.resolve()
    next_set = prepare(1, ["test"])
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
    from pathlib import Path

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
