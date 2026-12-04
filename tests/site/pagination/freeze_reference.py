"""Capture the pagination renderer exactly as it exists before extraction.

This is an explicit one-time operation. Normal test runs only read the
reference and verify its SHA-256 manifest; they never rewrite it.
"""

from __future__ import annotations

import hashlib
import json
import posixpath
import re
import subprocess
import sys
import tempfile
from pathlib import Path


SITE_TESTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SITE_TESTS))

from controlled_content import (  # noqa: E402
    PROJECT_ROOT,
    REPOSITORY_ROOT,
    build_test_content,
)


REFERENCE = Path(__file__).resolve().parent / "reference"
COLLECTIONS = ("blog", "news", "tags/controlled-pagination", "authors/test-author/posts")
RU_COLLECTIONS = ("ru/blog", "ru/news", "ru/tags/controlled-pagination", "ru/authors/test-author/posts")
PAGE_LINK = re.compile(r'class="[^"]*pagination__page[^"]*"\s+href="([^"]+)"')
STYLESHEET = re.compile(r'<link[^>]+rel="stylesheet"[^>]+href="([^"]+)"')
IMAGE = re.compile(r'<img[^>]+src="([^"]+)"')
ICON = re.compile(r'<link[^>]+rel="(?:icon|shortcut icon|apple-touch-icon)"[^>]+href="([^"]+)"')
SCRIPT = re.compile(r'<script\b[^>]*\bsrc=[^>]*>\s*</script>')
CSS_IMPORT = re.compile(r'@import\s+(?:url\()?["\']([^"\')]+)["\']')
CSS_URL = re.compile(r'url\(["\']?([^)"\']+)["\']?\)')
TRACKER_SCRIPT = re.compile(
    r'<script\b[^>]*>(?:(?!</script>).)*?mc\.yandex\.ru(?:(?!</script>).)*?</script>',
    re.IGNORECASE | re.DOTALL,
)
TRACKER_NOSCRIPT = re.compile(
    r'<noscript\b[^>]*>(?:(?!</noscript>).)*?mc\.yandex\.ru(?:(?!</noscript>).)*?</noscript>',
    re.IGNORECASE | re.DOTALL,
)


def save(reference: Path, path: str, data: bytes, hashes: dict[str, str]) -> None:
    relative = path.lstrip("/") or "index.html"
    if relative.endswith("/"):
        relative += "index.html"
    destination = reference / relative
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(data)
    hashes[relative] = hashlib.sha256(data).hexdigest()


def local_asset(source: str, value: str) -> str | None:
    """Resolve a page or stylesheet reference to a root-relative asset path."""

    value = value.strip()
    if not value or value.startswith(("#", "data:", "mailto:")):
        return None
    if value.startswith(("//", "http:", "https:")):
        raise SystemExit(f"External asset cannot enter the frozen reference: {value}")
    if value.startswith("/"):
        return posixpath.normpath(value)
    base = posixpath.dirname(source.lstrip("/"))
    return posixpath.normpath(posixpath.join("/", base, value))


def strip_trackers(html: str) -> str:
    """Remove third-party analytics so the frozen pages stay fully local."""

    return TRACKER_NOSCRIPT.sub("", TRACKER_SCRIPT.sub("", html))


def html_assets(page_path: str, html: str) -> set[str]:
    paths = set(STYLESHEET.findall(html)) | set(IMAGE.findall(html)) | set(ICON.findall(html))
    assets = {local_asset(page_path, path) for path in paths}
    return {asset for asset in assets if asset is not None}


def main() -> None:
    if REFERENCE.exists():
        raise SystemExit("Reference already exists; review any replacement explicitly.")

    with tempfile.TemporaryDirectory(prefix="pagination-reference-") as temporary:
        root = Path(temporary)
        content = root / "content"
        output = root / "public"
        build_test_content(content)
        subprocess.run(
            [
                "hugo",
                "--source",
                str(PROJECT_ROOT),
                "--contentDir",
                str(content),
                "--destination",
                str(output),
                "--baseURL",
                "http://127.0.0.1:18122/",
                "--cleanDestinationDir",
                "--noBuildLock",
                "--panicOnWarning",
            ],
            cwd=REPOSITORY_ROOT,
            check=True,
        )

        pages: dict[str, str] = {}
        for collection in COLLECTIONS + RU_COLLECTIONS:
            index_path = output / collection / "index.html"
            html = index_path.read_text(encoding="utf-8")
            links = set(PAGE_LINK.findall(html))
            if not links:
                raise SystemExit(f"No pagination links found for /{collection}/")
            for link in links:
                relative = link.lstrip("/")
                if relative.endswith("/"):
                    relative += "index.html"
                pages[link] = (output / relative).read_text(encoding="utf-8")

        reference = REFERENCE
        reference.mkdir(parents=True)
        hashes: dict[str, str] = {}
        assets: set[str] = set()
        for path, html in pages.items():
            assets |= html_assets(path, html)
            cleaned = SCRIPT.sub("", strip_trackers(html))
            save(reference, path, cleaned.encode("utf-8"), hashes)

        pending = sorted(assets)
        seen = set()
        while pending:
            path = pending.pop()
            if path in seen:
                continue
            seen.add(path)
            if not path.endswith(".css"):
                continue
            css = (output / path.lstrip("/")).read_text(encoding="utf-8")
            for match in CSS_IMPORT.findall(css) + CSS_URL.findall(css):
                resolved = local_asset(path, match)
                if resolved and resolved not in assets:
                    assets.add(resolved)
                    pending.append(resolved)

        for path in sorted(assets):
            source = output / path.lstrip("/")
            if not source.is_file():
                raise SystemExit(f"Missing referenced asset {path}")
            save(reference, path, source.read_bytes(), hashes)

        manifest = {
            "description": (
                "Pagination rendered by the static site before its markup and "
                "styles moved to @mutating/ui. SHA-256 guards the frozen renderer, "
                "its imported styles and every asset used by the captured pages. "
                "Third-party analytics are removed so the reference stays local."
            ),
            "commit": subprocess.check_output(
                ["git", "rev-parse", "HEAD"], cwd=REPOSITORY_ROOT, text=True
            ).strip(),
            "files": dict(sorted(hashes.items())),
        }
        (reference / "manifest.json").write_text(
            json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
        )
        print(f"Frozen {len(pages)} pages and {len(hashes)} files in {reference}")


if __name__ == "__main__":
    main()
