"""Publish signed release metadata and static pages. Installers stay in object storage."""

import base64
import fcntl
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
DELIVERY = json.loads(Path(__file__).with_name("compute-cdn.json").read_bytes())
CDN = DELIVERY["cdn"]
SLOT = re.compile(
    r'<div data-compute-release=["\x27]?([a-z0-9-]+)["\x27]?><p>.*?</p></div>',
    re.DOTALL,
)
EMPTY = {"schema": 1, "build": 0}


def signed(payload, key):
    data = json.loads(payload)
    if data != EMPTY:
        body = dict(data)
        signature = base64.b64decode(body.pop("signature"), validate=True)
        public = Ed25519PublicKey.from_public_bytes(base64.b64decode(key.read_bytes()))
        public.verify(signature, json.dumps(body, sort_keys=True, separators=(",", ":")).encode())
        if data["schema"] != 1 or not data["releases"]:
            raise ValueError("Invalid compute manifest")
        # Build 101 predates the signed CDN field. Do not change its signed bytes.
        if data.get("cdn", CDN if data["build"] == 101 else None) != CDN:
            raise ValueError("Unexpected Compute CDN")
    return data


def fetch():
    # Read the small, mutable pointer from S3, outside the installer CDN cache.
    url = DELIVERY["manifest"]
    with urlopen(url, timeout=15) as response:
        if response.status != 200 or response.url != url:
            raise ValueError("Unexpected S3 catalog response")
        return response.read(1024 * 1024)


def download_url(item):
    return f"{CDN}/compute-releases/{item['sha256']}/{item['name']}"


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
            f'<div class="agent-file"><a href="{download_url(item)}" download>'
            f'{action} · {arch}<span aria-hidden="true">↓</span></a>'
            f"<small>{ext} · {size:.1f} {units}</small>"
            "<details><summary>SHA-256</summary>"
            f"<code>{html.escape(item['sha256'])}</code></details></div>"
        )
    return "".join(output)


def render(site, target, data):
    channels = data.get("releases", {})
    pages = {}
    for pattern in ("downloads/*/index.html", "*/downloads/*/index.html"):
        for source in site.glob(pattern):
            relative = source.relative_to(site)
            text = source.read_text()
            marker = SLOT.search(text)
            if not marker:
                continue
            channel = marker[1]
            if channel in channels:
                language = relative.parts[0] if len(relative.parts) == 4 else "en"
                pages.setdefault((relative.parent.name, channel), set()).add(language)
                content = download_block(channels[channel], language == "ru")
                text = text[: marker.start()] + content + text[marker.end() :]
            output = target / relative
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_text(text)
    for (slug, channel), languages in pages.items():
        if not {"en", "ru"} <= languages:
            raise ValueError(f"Missing or inconsistent translations for {slug} ({channel})")
    missing = channels.keys() - {channel for _, channel in pages}
    if missing:
        raise ValueError(f"Missing static pages for {sorted(missing)}")


def probe(item):
    url = download_url(item)
    with urlopen(Request(url, method="HEAD"), timeout=45) as response:
        if (
            response.status != 200
            or response.url != url
            or response.headers.get("Content-Length") != str(item["size"])
            or response.headers.get("Content-Encoding", "identity") != "identity"
        ):
            raise ValueError(f"Public file check failed for {item['name']}")


def validate_name(item, latest):
    name = item["name"]
    expected = f"compute-{latest}-{item['arch']}"
    if not re.fullmatch(r"compute-[a-z0-9.-]+\.[a-z0-9]+", name) or Path(name).stem != expected:
        raise ValueError("Unsafe or inconsistent artifact name")
    if not re.fullmatch("[0-9a-f]{64}", item["sha256"]) or item["size"] <= 0:
        raise ValueError("Invalid artifact digest or size")
    return name


def version(value):
    return tuple(map(int, value.split("-")[0].split(".")))


def validate_snapshot(key, row, data):
    # A replacement server has no prior floors to compare with. Only a complete
    # signed snapshot can seed it, including channels last built in older releases.
    versions = [row[name] for name in ("emergency", "minimum", "latest")]
    if not all(re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+-" + re.escape(key), v) for v in versions):
        raise ValueError("Invalid release channel version")
    emergency, minimum, latest = map(version, versions)
    current = version(data["version"])
    if not (
        (0, 0, 0) < latest <= current
        and emergency <= minimum <= latest
        and 101 <= row["build"] <= data["build"]
        and (row["build"] == data["build"]) == (latest == current)
        and (row["severity"] == "emergency") == (emergency == latest)
        and (row["severity"] != "normal") == (minimum == latest)
    ):
        raise ValueError("Inconsistent release snapshot")


def validate_change(data, old):
    restoring = old == EMPTY and data["build"] > 101
    if (
        data["build"] < 101
        or (old != EMPTY and data["build"] != old["build"] + 1)
        or version(data["version"]) <= version(old.get("version", "0.0.0"))
        or old.get("releases", {}).keys() - data["releases"].keys()
        or not any(row["build"] == data["build"] for row in data["releases"].values())
    ):
        raise ValueError("Stale or incomplete release")
    for key, row in data["releases"].items():
        previous = old.get("releases", {}).get(key, {})
        if row == previous:
            continue
        if not row["files"] or row["severity"] not in ("normal", "critical", "emergency"):
            raise ValueError("Invalid release channel")
        if restoring:
            validate_snapshot(key, row, data)
            continue
        if row["latest"] != data["version"] + "-" + key or row["build"] != data["build"]:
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


def retire_inactive(root, active):
    for directory in root.glob("set-*"):
        if directory != active:
            shutil.rmtree(directory)


def publish(payload=None, *, root=ROOT, site=SITE, key=KEY, check=probe, sync_from=None):
    with (root / "publish.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        live = root / "live"
        # Only a successful pull may initialize live. Until then the API
        # must treat missing policy as unavailable, even on a replacement VPS.
        old = None
        before = EMPTY
        if payload is None or live.is_symlink() or live.exists():
            old = live.resolve(strict=True)
            if old.parent != root or not old.name.startswith("set-"):
                raise ValueError("Unexpected publication path")
            before = signed((old / "public/manifest.json").read_bytes(), key)
        data = before if payload is None else signed(payload, key)
        legacy = old is not None and any((old / "public").glob("compute-*"))
        if data != before:
            validate_change(data, before)
        elif payload is not None and old is not None and not legacy:
            # An interrupted switch may have left a retired set on disk.
            retire_inactive(root, old)
            return  # No new catalog. A timer tick must not rebuild the site.
        names = set()
        for row in data.get("releases", {}).values():
            for item in row["files"]:
                name = validate_name(item, row["latest"])
                if name in names:
                    raise ValueError("Duplicate artifact")
                names.add(name)
                if payload is not None:
                    check(item)

        stage = root / ("set-" + uuid4().hex)
        public = stage / "public"
        public.mkdir(parents=True)
        try:
            pages = stage / "pages"
            render(sync_from or site, pages, data)
            if sync_from is not None:
                sync_site(sync_from, site)
            if legacy and payload is None:
                # A site deployment can precede the one-time nginx migration.
                # Only a verified pull may retire that original set.
                sync_site(pages, old / "pages", prune=True)
                if sync_from is not None:
                    sync_site(sync_from, site, prune=True)
                return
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
        # Retire the previous set only after the atomic switch.
        retire_inactive(root, stage)
        if sync_from is not None:
            sync_site(sync_from, site, prune=True)


if __name__ == "__main__":
    os.umask(0o022)
    if sys.argv[1] == "--sync":
        publish(sync_from=Path(sys.argv[2]), site=Path(sys.argv[3]))
    elif sys.argv[1:] == ["--pull"]:
        publish(fetch())
    elif sys.argv[1:] == ["--refresh"]:
        publish()
    else:
        sys.exit("Expected --pull, --refresh or --sync SOURCE DESTINATION")
