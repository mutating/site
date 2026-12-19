"""Publication must be independent of the client repository and any live server."""

import base64
import hashlib
import json
import os
import shutil

import pytest
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from deploy import compute_release as publisher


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

    def check(stage, item):
        checked.append((stage, item["name"]))
        assert (stage / "public" / item["name"]).read_bytes() == item["name"].encode()
        assert live.resolve() != stage

    def publish(folder=None, probe=check):
        publisher.publish(folder, root=root, site=site, key=public, check=probe)

    versions = {}
    for channel in ("test", "linux"):
        for lang in ("ru", ""):
            path = site / lang / "downloads" / channel / "index.html"
            path.parent.mkdir(parents=True)
            path.write_text(f'<div data-compute-release="{channel}"><p>Soon</p></div>')

    def prepare(patch, targets):
        folder = tmp_path / str(patch)
        folder.mkdir()
        for name in targets:
            latest = f"0.1.{patch}-{name}"
            files = []
            for arch in ("arm64", "x64"):
                path = folder / f"compute-{latest}-{arch}.zip"
                path.write_bytes(path.name.encode())
                files.append(
                    {
                        "name": path.name,
                        "arch": arch,
                        "size": path.stat().st_size,
                        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                    }
                )
            versions[name] = {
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
        payload = json.dumps(data, sort_keys=True, separators=(",", ":")).encode()
        data["signature"] = base64.b64encode(key.sign(payload)).decode()
        (folder / "manifest.json").write_text(json.dumps(data))
        return folder

    first = prepare(0, ["test", "linux"])
    publish(first)
    assert len(checked) == 4
    russian = live / "pages/ru/downloads/test/index.html"
    assert "Версия 0.1.0-test" in russian.read_text()
    assert russian.read_text().count("SHA-256") == 2
    assert "Download · x64" in (live / "pages/downloads/test/index.html").read_text()
    old = live.resolve()
    linux = live / "public/compute-0.1.0-linux-arm64.zip"
    original = linux.stat().st_ino
    next_set = prepare(1, ["test"])
    candidate = next_set / "compute-0.1.1-test-x64.zip"
    candidate.write_bytes(b"x" * candidate.stat().st_size)
    with pytest.raises(ValueError, match="Digest"):
        publish(next_set)
    candidate.write_bytes(candidate.name.encode())
    with pytest.raises(OSError):
        publish(next_set, lambda *_: (_ for _ in ()).throw(OSError("HTTP 503")))
    assert live.resolve() == old
    assert (live / "public/compute-0.1.0-test-x64.zip").exists()
    publish(next_set)
    assert not old.exists() and not (live / "public/compute-0.1.0-test-x64.zip").exists()
    assert linux.stat().st_ino == original and "0.1.1-test" in russian.read_text()
    with pytest.raises(ValueError, match="Stale"):
        publish(first)
    damaged = live / "public" / candidate.name
    damaged.unlink()  # Keep the incoming retry independent of the damaged inode.
    damaged.write_bytes(b"x" * candidate.stat().st_size)
    with pytest.raises(ValueError, match="Digest"):
        publish(prepare(2, ["linux"]))
    publish(next_set)
    assert damaged.read_bytes() == candidate.read_bytes()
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
    third = prepare(3, ["test"])
    data = json.loads((third / "manifest.json").read_text())
    data["build"] += 1
    (third / "manifest.json").write_text(json.dumps(data))
    with pytest.raises(InvalidSignature):
        publish(third)
    assert os.path.samefile(live, next(root.glob("set-*")))
