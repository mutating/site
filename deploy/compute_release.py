"""Atomically publish static download pages, the signed policy and immutable files."""

import base64
import fcntl
import hashlib
import html
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from urllib.request import Request, urlopen
from uuid import uuid4

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

ROOT = Path("/opt/mutating/compute")
SITE = Path("/var/www/mutating.tech")
KEY = Path(__file__).with_name("compute.pub")
SLOT = re.compile(
    r'<div data-compute-release=["\x27]?([a-z0-9-]+)["\x27]?><p>.*?</p></div>',
    re.DOTALL,
)
EMPTY = {"schema": 1, "build": 0}


def signed(path, key):
    data = json.loads(path.read_bytes())
    if data != EMPTY:
        body = dict(data)
        signature = base64.b64decode(body.pop("signature"), validate=True)
        public = Ed25519PublicKey.from_public_bytes(base64.b64decode(key.read_bytes()))
        public.verify(signature, json.dumps(body, sort_keys=True, separators=(",", ":")).encode())
        if data["schema"] != 1 or not data["releases"]:
            raise ValueError("Invalid compute manifest")
    return data


def download_block(row, ru):
    title = "Версия" if ru else "Version"
    action = "Скачать" if ru else "Download"
    units = "МБ" if ru else "MB"
    output = [f'<p class="agent-version">{title} {html.escape(row["latest"])}</p>']
    for item in row["files"]:
        name = html.escape(item["name"])
        arch = html.escape(item["arch"])
        ext = Path(name).suffix[1:].upper()
        size = item["size"] / (1024 * 1024)
        output.append(
            f'<div class="agent-file"><a href="/compute-releases/{name}" download>'
            f'{action} · {arch}<span aria-hidden="true">↓</span></a>'
            f"<small>{ext} · {size:.1f} {units}</small>"
            "<details><summary>SHA-256</summary>"
            f"<code>{html.escape(item['sha256'])}</code></details></div>"
        )
    return "".join(output)


def render(site, target, data):
    channels = data.get("releases", {})
    seen = set()
    for pattern in ("downloads/*/index.html", "*/downloads/*/index.html"):
        for source in site.glob(pattern):
            relative = source.relative_to(site)
            text = source.read_text()
            marker = SLOT.search(text)
            if not marker:
                continue
            channel = marker[1]
            if channel in channels:
                seen.add(channel)
                content = download_block(channels[channel], relative.parts[0] == "ru")
                text = text[: marker.start()] + content + text[marker.end() :]
            output = target / relative
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_text(text)
    if channels.keys() - seen:
        raise ValueError(f"Missing static pages for {sorted(channels.keys() - seen)}")


def probe(stage, item):
    url = f"https://mutating.tech/compute-check/{stage.name}/{item['name']}"
    with urlopen(Request(url, method="HEAD"), timeout=45) as response:
        if (
            response.status != 200
            or response.url != url
            or int(response.headers["Content-Length"]) != item["size"]
        ):
            raise ValueError(f"Public file check failed for {item['name']}")


def validate_name(item, latest):
    name = item["name"]
    expected = f"compute-{latest}-{item['arch']}"
    if not re.fullmatch(r"compute-[a-z0-9.-]+\.[a-z0-9]+", name) or Path(name).stem != expected:
        raise ValueError("Unsafe or inconsistent artifact name")
    return name


def version(value):
    return tuple(map(int, value.split("-")[0].split(".")))


def validate_change(data, old):
    expected_build = 101 if old == EMPTY else old["build"] + 1
    if (
        data["build"] != expected_build
        or version(data["version"]) <= version(old.get("version", "0.0.0"))
        or old.get("releases", {}).keys() - data["releases"].keys()
    ):
        raise ValueError("Stale or incomplete release")
    for key, row in data["releases"].items():
        previous = old.get("releases", {}).get(key, {})
        if row == previous:
            continue
        if (
            row["latest"] != data["version"] + "-" + key
            or not row["files"]
            or row["severity"] not in ("normal", "critical", "emergency")
        ):
            raise ValueError("Invalid release channel")
        for floor in ("minimum", "emergency"):
            raised = row["severity"] == "emergency" or (
                floor == "minimum" and row["severity"] == "critical"
            )
            if row[floor] != (row["latest"] if raised else previous.get(floor, "0.0.0-" + key)):
                raise ValueError("Unexpected compatibility floor")


def sync_site(source, destination, *, prune=False):
    # Keep old fingerprinted assets until the new download pages are visible.
    flags = ["--delete-delay"] if prune else []
    subprocess.run(
        [
            "rsync",
            "--archive",
            "--checksum",
            "--delay-updates",
            "--no-links",
            "--chmod=D755,F644",
            *flags,
            f"{source}/",
            f"{destination}/",
        ],
        check=True,
    )


def publish(incoming=None, *, root=ROOT, site=SITE, key=KEY, check=probe, sync_from=None):
    with (root / "publish.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        live = root / "live"
        old = live.resolve(strict=True)
        if old.parent != root or not old.name.startswith("set-"):
            raise ValueError("Unexpected publication path")
        before = signed(old / "public/manifest.json", key)
        data = before if incoming is None else signed(incoming / "manifest.json", key)
        if incoming is not None and data != before:
            validate_change(data, before)
        stage = root / ("set-" + uuid4().hex)
        public = stage / "public"
        public.mkdir(parents=True)
        try:
            names = set()
            for channel, row in data.get("releases", {}).items():
                changed = row != before.get("releases", {}).get(channel)
                for item in row["files"]:
                    name = validate_name(item, row["latest"])
                    if name in names:
                        raise ValueError("Duplicate artifact")
                    names.add(name)
                    uploaded = incoming is not None and (incoming / name).exists()
                    source = (incoming if changed or uploaded else old / "public") / name
                    if (
                        not source.is_file()
                        or source.is_symlink()
                        or source.stat().st_size != item["size"]
                    ):
                        raise ValueError(f"Missing or truncated artifact: {name}")
                    if incoming is not None:
                        with source.open("rb") as stream:
                            if hashlib.file_digest(stream, "sha256").hexdigest() != item["sha256"]:
                                raise ValueError(f"Digest mismatch: {name}")
                    os.link(source, public / name)
                    if incoming is not None:
                        check(stage, item)
            render(sync_from or site, stage / "pages", data)
            if sync_from is not None:
                sync_site(sync_from, site)
            (public / "manifest.json").write_text(
                json.dumps(data, sort_keys=True, separators=(",", ":"))
            )
            pending = root / "live.next"
            pending.unlink(missing_ok=True)
            pending.symlink_to(stage.name)
            os.replace(pending, live)
        finally:
            if live.resolve() != stage:
                shutil.rmtree(stage)
        # Delete superseded packages, also reclaim interrupted staging directories.
        for directory in root.glob("set-*"):
            if directory != stage:
                shutil.rmtree(directory)
        if sync_from is not None:
            sync_site(sync_from, site, prune=True)


if __name__ == "__main__":
    os.umask(0o022)
    if sys.argv[1] == "--sync":
        publish(sync_from=Path(sys.argv[2]), site=Path(sys.argv[3]))
    else:
        publish(None if sys.argv[1] == "--refresh" else Path(sys.argv[1]))
