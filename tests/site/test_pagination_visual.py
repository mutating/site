"""Pixel and structural contracts for the site's pagination.

The frozen reference in ``pagination/reference`` was captured from the
implementation that existed before pagination moved to ``@mutating/ui``. Normal
runs verify the manifest and compare the reference and the current build in the
same browser; they never regenerate the reference.
"""

from __future__ import annotations

import hashlib
import io
import json
import posixpath
import re
import threading
from functools import partial
from html.parser import HTMLParser
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Callable, Iterator

import pytest
from PIL import Image
from playwright.sync_api import Browser, BrowserContext, Page, expect

from conftest import DriverFactory


REFERENCE = Path(__file__).resolve().parent / "pagination" / "reference"
PAGINATION = ".tmc-pagination, .blog-pagination"
PAGINATION_PAGE = 'a[class*="pagination__page"]'
PAGINATION_DIRECTION = '[class*="pagination__direction"]'

COLLECTION_PAGES = {
    "blog": ["/blog/", "/blog/page/2/", "/blog/page/3/", "/blog/page/4/"],
    "news": ["/news/", "/news/page/2/"],
    "tag": ["/tags/controlled-pagination/", "/tags/controlled-pagination/page/2/"],
    "author": ["/authors/test-author/posts/", "/authors/test-author/posts/page/2/"],
}
CARD_COUNTS = {
    "blog": (10, 10, 10, 2),
    "news": (10, 3),
    "tag": (10, 2),
    "author": (10, 4),
}
EXPECTED_LABELS = {
    ("blog", "en"): "Blog pagination",
    ("blog", "ru"): "Постраничная навигация блога",
    ("news", "en"): "News pagination",
    ("news", "ru"): "Постраничная навигация новостей",
    ("tag", "en"): "Posts tagged Controlled-Pagination pagination",
    ("tag", "ru"): "Постраничная навигация публикаций с тегом Controlled-Pagination",
    ("author", "en"): "Posts by Controlled Human pagination",
    ("author", "ru"): "Постраничная навигация публикаций автора Controlled Human",
}


class _QuietHandler(SimpleHTTPRequestHandler):
    extensions_map = {
        **SimpleHTTPRequestHandler.extensions_map,
        ".css": "text/css",
        ".js": "text/javascript",
        ".svg": "image/svg+xml",
        ".woff2": "font/woff2",
        ".webp": "image/webp",
    }

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002
        return


@pytest.fixture(scope="session")
def reference_url() -> Iterator[str]:
    manifest = json.loads((REFERENCE / "manifest.json").read_text(encoding="utf-8"))
    for relative, digest in manifest["files"].items():
        payload = (REFERENCE / relative).read_bytes()
        if hashlib.sha256(payload).hexdigest() != digest:
            raise RuntimeError(f"Frozen pagination reference changed: {relative}")
    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(_QuietHandler, directory=str(REFERENCE)))
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


REFERENCE_IMPORT = re.compile(r'@import\s+(?:url\()?["\']([^"\')]+)["\']')
REFERENCE_URL = re.compile(r'url\(["\']?([^)"\']+)["\']?\)')
REFERENCE_STYLESHEET = re.compile(
    r'<link[^>]+rel="stylesheet"[^>]+href="([^"]+)"'
)
REFERENCE_PRELOAD = re.compile(r'<link[^>]+rel="preload"[^>]+href="([^"]+)"')
REFERENCE_IMAGE = re.compile(r'<img[^>]+src="([^"]+)"')
REFERENCE_ICON = re.compile(r'<link[^>]+rel="(?:icon|shortcut icon|apple-touch-icon)"[^>]+href="([^"]+)"')
REFERENCE_SCRIPT = re.compile(r'<script[^>]+src="([^"]+)"')


def _is_external(value: str) -> bool:
    return value.startswith(("//", "http:", "https:"))


def _reference_asset(source: str, value: str) -> str | None:
    value = value.strip()
    if not value or value.startswith(("#", "data:", "mailto:")):
        return None
    assert not _is_external(value), (source, value)
    if value.startswith("/"):
        return posixpath.normpath(value)
    return posixpath.normpath(
        posixpath.join("/", posixpath.dirname(source.lstrip("/")), value)
    )


def test_reference_bundle_is_self_contained() -> None:
    """The frozen renderer must not depend on missing files or third parties."""

    html_pages = sorted(REFERENCE.glob("**/index.html"))
    assert len(html_pages) == 20
    for page in html_pages:
        html = page.read_text(encoding="utf-8")
        for tracker in ("mc.yandex", "googletagmanager", "google-analytics"):
            assert tracker not in html, page
        references = (
            REFERENCE_STYLESHEET.findall(html)
            + REFERENCE_PRELOAD.findall(html)
            + REFERENCE_IMAGE.findall(html)
            + REFERENCE_ICON.findall(html)
            + REFERENCE_SCRIPT.findall(html)
        )
        for href in references:
            asset = _reference_asset(str(page), href)
            assert asset is not None, (page, href)
            assert (REFERENCE / asset.lstrip("/")).is_file(), (page, href)

    for stylesheet in REFERENCE.rglob("*.css"):
        css = stylesheet.read_text(encoding="utf-8")
        for tracker in ("mc.yandex", "googletagmanager", "google-analytics"):
            assert tracker not in css, stylesheet
        for value in REFERENCE_IMPORT.findall(css) + REFERENCE_URL.findall(css):
            asset = _reference_asset(
                "/" + stylesheet.relative_to(REFERENCE).as_posix(), value
            )
            if asset is None:
                continue
            assert (REFERENCE / asset.lstrip("/")).is_file(), (stylesheet, value)


def _localized(path: str, language: str) -> str:
    return f"/ru{path}" if language == "ru" else path


def _all_paths(language: str) -> list[str]:
    return [_localized(path, language) for pages in COLLECTION_PAGES.values() for path in pages]


def _pagination(page: Page):
    locator = page.locator(PAGINATION)
    expect(locator).to_have_count(1)
    return locator


def _wait_ready(page: Page) -> None:
    page.evaluate("document.fonts.ready")
    page.evaluate("new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)))")


def _open_page(
    browser: Browser,
    *,
    language: str,
    theme: str,
    width: int = 1440,
    height: int = 1000,
    device_scale_factor: float = 1,
) -> tuple[BrowserContext, Page]:
    context = browser.new_context(
        color_scheme=theme,
        locale="ru-RU" if language == "ru" else "en-US",
        viewport={"width": width, "height": height},
        device_scale_factor=device_scale_factor,
    )
    # The reference is frozen and local; never let a stale analytics snippet
    # turn these pixel checks into a third-party network dependency.
    context.route(
        "**/*",
        lambda route: route.continue_()
        if route.request.url.startswith(("http://127.0.0.1:", "http://localhost:"))
        else route.abort(),
    )
    return context, context.new_page()


def _load(page: Page, base: str, path: str) -> None:
    page.goto(base + path, wait_until="domcontentloaded")
    # The site opts into smooth scrolling. Playwright's scroll_into_view waits
    # for a stable box, and a smooth scroll that is still running can time out.
    page.add_style_tag(content="html { scroll-behavior: auto !important; }")
    _wait_ready(page)
    _pagination(page).evaluate(
        "(node) => node.scrollIntoView({ block: 'center', inline: 'nearest', behavior: 'instant' })"
    )


def _capture(page: Page, action: Callable[[Page, object], None] | None = None) -> bytes:
    navigation = _pagination(page)
    # A locator screenshot scrolls the element into view again, which can move
    # it out from under the pointer and drop :hover. Scroll first, then act,
    # then crop a plain viewport screenshot.
    navigation.scroll_into_view_if_needed()
    if action is None:
        return navigation.screenshot(animations="disabled", caret="hide")
    action(page, navigation)
    box = navigation.bounding_box()
    assert box is not None
    scale = page.evaluate("devicePixelRatio")
    viewport = Image.open(io.BytesIO(page.screenshot(animations="disabled", caret="hide"))).convert("RGB")
    crop = (
        round(box["x"] * scale),
        round(box["y"] * scale),
        round((box["x"] + box["width"]) * scale),
        round((box["y"] + box["height"]) * scale),
    )
    cropped = viewport.crop(crop)
    output = io.BytesIO()
    cropped.save(output, format="PNG")
    return output.getvalue()


def _settle(locator) -> None:
    # Let the hover/focus transition register before waiting for it to finish.
    locator.evaluate(
        """(node) => new Promise((resolve) => requestAnimationFrame(() => {
          Promise.all(node.getAnimations({ subtree: true }).map(
            (animation) => animation.finished.catch(() => {})
          )).then(resolve);
        }))"""
    )


def _hover(locator) -> None:
    for _attempt in range(4):
        locator.hover()
        _settle(locator)
        if locator.evaluate("(node) => node.matches(':hover')"):
            return
    raise AssertionError("The pagination control did not retain its hover state")


def _hover_page(page: Page, navigation) -> None:
    _hover(navigation.locator(PAGINATION_PAGE).nth(0))


def _focus_page(page: Page, navigation) -> None:
    page.keyboard.press("Tab")
    link = navigation.locator(PAGINATION_PAGE).nth(0)
    link.focus()
    _settle(link)
    assert link.evaluate("(node) => node.matches(':focus-visible')")


def _focus_direction(page: Page, navigation) -> None:
    page.keyboard.press("Tab")
    link = navigation.locator(f'a{PAGINATION_DIRECTION}').last
    link.focus()
    _settle(link)
    assert link.evaluate("(node) => node.matches(':focus-visible')")


class _NodeParser(HTMLParser):
    """Parse the navigation into a whitespace-insensitive structural tree."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root: list[object] = []
        self.stack: list[list[object]] = [self.root]

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = []
        for name, value in attrs:
            if name == "class" and value is not None:
                value = " ".join(_normalize_class(token) for token in value.split())
            attributes.append((name, value))
        node: dict[str, object] = {"tag": tag, "attrs": tuple(sorted(attributes)), "children": []}
        self.stack[-1].append(node)
        self.stack.append(node["children"])  # type: ignore[arg-type]

    def handle_endtag(self, tag: str) -> None:
        self.stack.pop()

    def handle_data(self, data: str) -> None:
        text = " ".join(data.split())
        if text:
            self.stack[-1].append(text)


def _normalize_class(token: str) -> str:
    for prefix in ("tmc-pagination", "blog-pagination"):
        if token.startswith(prefix):
            return "pagination" + token[len(prefix) :]
    return token


def _structure(page: Page) -> object:
    parser = _NodeParser()
    parser.feed(_pagination(page).evaluate("(node) => node.outerHTML"))
    return parser.root


@pytest.mark.parametrize("language", ["en", "ru"])
@pytest.mark.parametrize("path", _all_paths("en"))
def test_pagination_markup_matches_frozen_reference(
    browser: Browser, reference_url: str, base_url: str, path: str, language: str
) -> None:
    localized = _localized(path, language)
    context, page = _open_page(browser, language=language, theme="light")
    try:
        _load(page, reference_url, localized)
        before = _structure(page)
        _load(page, base_url, localized)
        assert _structure(page) == before
    finally:
        context.close()


@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("path", _all_paths("en"))
def test_pagination_desktop_pixels(
    browser: Browser, reference_url: str, base_url: str, path: str, theme: str
) -> None:
    context, page = _open_page(browser, language="en", theme=theme)
    try:
        _load(page, reference_url, path)
        before = _capture(page)
        _load(page, base_url, path)
        assert _capture(page) == before
    finally:
        context.close()


@pytest.mark.parametrize("path", _all_paths("en"))
def test_pagination_localized_pixels(
    browser: Browser, reference_url: str, base_url: str, path: str
) -> None:
    localized = _localized(path, "ru")
    context, page = _open_page(browser, language="ru", theme="light")
    try:
        _load(page, reference_url, localized)
        before = _capture(page)
        _load(page, base_url, localized)
        assert _capture(page) == before
    finally:
        context.close()


@pytest.mark.parametrize("language", ["en", "ru"])
@pytest.mark.parametrize("path", [pages[0] for pages in COLLECTION_PAGES.values()])
def test_pagination_mobile_pixels(
    browser: Browser, reference_url: str, base_url: str, path: str, language: str
) -> None:
    localized = _localized(path, language)
    context, page = _open_page(browser, language=language, theme="light", width=390, height=844)
    try:
        _load(page, reference_url, localized)
        before = _capture(page)
        _load(page, base_url, localized)
        assert _capture(page) == before
    finally:
        context.close()


@pytest.mark.parametrize(
    "action",
    [_hover_page, _focus_page, _focus_direction],
    ids=["hover-page", "focus-page", "focus-direction"],
)
def test_pagination_hover_and_focus_pixels(
    browser: Browser, reference_url: str, base_url: str, action: Callable[[Page, object], None]
) -> None:
    path = "/blog/page/2/"
    context, page = _open_page(browser, language="en", theme="light")
    try:
        _load(page, reference_url, path)
        before = _capture(page, action)
        _load(page, base_url, path)
        assert _capture(page, action) == before
    finally:
        context.close()


def test_pagination_retina_pixels(
    browser: Browser, reference_url: str, base_url: str
) -> None:
    context, page = _open_page(
        browser, language="en", theme="dark", device_scale_factor=2
    )
    try:
        _load(page, reference_url, "/blog/page/2/")
        before = _capture(page)
        _load(page, base_url, "/blog/page/2/")
        assert _capture(page) == before
    finally:
        context.close()


@pytest.mark.parametrize("collection", ["blog", "news", "tag", "author"])
def test_collection_pagination_states(
    driver: DriverFactory, collection: str
) -> None:
    pages = COLLECTION_PAGES[collection]
    counts = CARD_COUNTS[collection]
    assert len(pages) == len(counts)
    page = driver(
        stored_language=None,
        device_locale="en-US",
        viewport=(1440, 900),
        load_interactive_visuals=False,
    )
    origin = page.url.rstrip("/")

    for index, path in enumerate(pages):
        page.goto(f"{origin}{path}", wait_until="domcontentloaded")
        navigation = _pagination(page)
        expect(page.locator(".blog-card")).to_have_count(counts[index])
        expect(navigation.locator(f'{PAGINATION_PAGE}[aria-current="page"]')).to_have_text(str(index + 1))
        expect(navigation.locator(PAGINATION_PAGE)).to_have_count(len(pages))
        newer = navigation.get_by_role("link", name="← Newer")
        older = navigation.get_by_role("link", name="Older →")
        disabled = navigation.locator(f'{PAGINATION_DIRECTION}[aria-disabled="true"]')

        if index == 0:
            expect(newer).to_have_count(0)
            expect(disabled).to_have_text("← Newer")
        else:
            expect(newer).to_have_attribute("href", pages[index - 1])

        if index == len(pages) - 1:
            expect(older).to_have_count(0)
            expect(disabled).to_have_text("Older →")
        else:
            expect(older).to_have_attribute("href", pages[index + 1])


@pytest.mark.parametrize("collection", ["blog", "news", "tag", "author"])
def test_collection_pagination_aria_label(driver: DriverFactory, collection: str) -> None:
    page = driver(
        stored_language=None,
        device_locale="en-US",
        viewport=(1440, 900),
        load_interactive_visuals=False,
    )
    origin = page.url.rstrip("/")
    page.goto(f"{origin}{COLLECTION_PAGES[collection][0]}", wait_until="domcontentloaded")
    expect(_pagination(page)).to_have_attribute("aria-label", EXPECTED_LABELS[(collection, "en")])

    page.goto(f"{origin}/ru{COLLECTION_PAGES[collection][0]}", wait_until="domcontentloaded")
    expect(_pagination(page)).to_have_attribute("aria-label", EXPECTED_LABELS[(collection, "ru")])


def test_site_pagination_uses_the_shared_library(driver: DriverFactory) -> None:
    page = driver(viewport=(1440, 900), load_interactive_visuals=False)
    page.goto(f"{page.url.rstrip('/')}/blog/page/2/", wait_until="domcontentloaded")
    expect(page.locator("nav.tmc-pagination")).to_have_count(1)
    expect(page.locator(".blog-pagination")).to_have_count(0)
    shared_styles = page.locator(
        'link[rel="stylesheet"][href^="/ui/styles/pagination."]'
    )
    expect(shared_styles).to_have_count(1)
    expect(shared_styles).to_have_attribute("integrity", re.compile(r"^sha256-"))


def test_single_page_collection_renders_no_pagination(driver: DriverFactory) -> None:
    page = driver(viewport=(1440, 900), load_interactive_visuals=False)
    page.goto(f"{page.url.rstrip('/')}/tags/release-news/", wait_until="domcontentloaded")
    expect(page.locator(".blog-card")).to_have_count(1)
    expect(page.locator(PAGINATION)).to_have_count(0)
    expect(page.locator('.blog-index[data-has-pagination="false"]')).to_have_count(1)
