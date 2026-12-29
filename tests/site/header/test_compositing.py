"""Guard against the compositor conditions behind the one-frame header dropout."""

from __future__ import annotations

import json
from collections import Counter

import pytest
from playwright.sync_api import Browser, Page, expect

from conftest import DriverFactory


def _motion_samples(page: Page, marker: str, count: int) -> int:
    # A different animation (even the off-screen pantograph on the home
    # page) can invalidate the same region while the ticker is stationary.
    return page.locator(marker).evaluate("""async (marker, count) => {
      const scroll = scrollY;
      const positions = new Set();
      for (let i = 0; i < count; i++) {
        await new Promise(requestAnimationFrame);
        if (scrollY !== scroll) throw Error("Page scrolled during sampling");
        positions.add(getComputedStyle(marker).transform);
      }
      return positions.size;
    }""", count)


def _compositor_frames(
    browser: Browser, page: Page, marker: str,
) -> tuple[int, list[list[dict]]]:
    # A dropped surface can leave DOM visibility unchanged. Inspect the
    # passes submitted by Chromium without waiting for a random GPU glitch.
    browser.start_tracing(page=page, categories=["disabled-by-default-viz.quads"])
    try:
        positions = _motion_samples(page, marker, 12)
    finally:
        trace = browser.stop_tracing()

    frames = []
    for event in json.loads(trace)["traceEvents"]:
        snapshot = event["args"].get("snapshot", {})
        passes = snapshot.get("frame", {}).get("render_passes")
        if passes:
            frames.append(passes)
    assert frames, "Chromium did not record any compositor frames"
    return positions, frames


def _header_surfaces(page: Page) -> dict[str, list[float]]:
    # Only filters enclosing real controls matter. A decorative sibling
    # can be composited separately without taking the controls with it.
    return page.evaluate("""() => {
      const surfaces = {};
      for (const selector of ['.tmc-brand', '.tmc-nav', '.tmc-platform-link svg']) {
        let node = document.querySelector(selector);
        if (!node) throw Error("Missing header control " + selector);
        while (node && node.closest('.tmc-header-shell')) {
          if (getComputedStyle(node).backdropFilter !== 'none') {
            const {left, top, right, bottom} = node.getBoundingClientRect();
            // Normalize CSS coordinates before comparing them to the trace
            // in compositor pixels (also at non-default browser zoom).
            surfaces[node.classList[0] || selector] = [
              left / innerWidth, top / innerHeight, right / innerWidth, bottom / innerHeight,
            ];
          }
          node = node.parentElement;
        }
      }
      return surfaces;
    }""")


def _updated_backdrops(passes: list[dict], surfaces: dict[str, list[float]]) -> set[str]:
    # Chromium 140 stores filters on the referenced pass. Newer Chrome
    # stores them on the quad that draws that pass into the viewport.
    by_id = {item["id"].split("/")[-1]: item for item in passes}
    viewport = passes[-1]
    _, _, width, height = viewport["output_rect"]
    updated = set()
    for quad in viewport["quad_list"]:
        if "render_pass_id" not in quad:
            continue
        source = by_id[quad["render_pass_id"]["id_ref"]]
        if not (quad.get("backdrop_filters") or source.get("backdrop_filters")):
            continue
        if not quad["intersects_damage_under"]:
            continue
        # Unlike the DOM box, the projected quad includes the shadow.
        x1, y1, _, _, x2, y2, _, _ = quad["rect_as_target_space_quad"]
        for name, (left, top, right, bottom) in surfaces.items():
            if (x1 <= left * width and y1 <= top * height
                    and x2 >= right * width and y2 >= bottom * height):
                updated.add(name)
    return updated


@pytest.mark.parametrize(
    ("path", "background", "marker"),
    [
        pytest.param(
            "/products/compute/", "[data-globe-rendered] [data-globe-material]",
            '[data-hero-pin="A"]', id="compute-globe",
        ),
        pytest.param("/", ".ticker", ".ticker__track", id="home-ticker"),
    ],
)
def test_sticky_header_controls_avoid_repeated_backdrop_updates(
    browser: Browser, driver: DriverFactory, path: str, background: str, marker: str,
) -> None:
    page = driver(initial_path=path, viewport=(1920, 980), stored_theme="light")
    page.evaluate("document.fonts.ready")
    animation = page.locator(background)
    expect(animation).to_be_visible()
    # Check that the actual animation started before testing its overlap.
    # Pausing it specifically while under the header is a valid mitigation.
    initial = page.locator(marker).evaluate("el => getComputedStyle(el).transform")
    page.wait_for_function(
        "([selector, initial]) => getComputedStyle(document.querySelector(selector)).transform !== initial",
        arg=[marker, initial], timeout=5000,
    )
    animation.evaluate("""element => {
      const header = document.querySelector('.tmc-header-shell').getBoundingClientRect();
      const rect = element.getBoundingClientRect();
      // Leave the lower rim of the rotating globe or the middle of the
      // moving ticker behind the sticky header, then stop scrolling.
      const top = element.matches('canvas')
        ? rect.bottom - header.bottom - header.height / 2
        : rect.top + rect.height / 2 - header.top - header.height / 2;
      window.scrollBy({top, behavior: 'instant'});
    }""")
    _motion_samples(page, marker, 4)
    for selector in (".tmc-header", ".tmc-platform-link"):
        expect(page.locator(selector)).to_be_visible()
        assert animation.evaluate("""(element, selector) => {
          const a = element.getBoundingClientRect();
          const b = document.querySelector(selector).getBoundingClientRect();
          return scrollY > 0 && a.top < b.bottom && b.top < a.bottom &&
            a.left < b.right && b.left < a.right;
        }""", selector), f"{background} does not overlap {selector}"

    surfaces = _header_surfaces(page)
    positions, frames = _compositor_frames(browser, page, marker)
    if positions < 3:
        return
    assert len(frames) >= 4, "Insufficient compositor frames for a moving background"
    # Starting a trace can force a full redraw. A single refresh is benign.
    updates = Counter(
        name for frame in frames[1:] for name in _updated_backdrops(frame, surfaces)
    )
    repeated = {name: n for name, n in sorted(updates.items()) if n >= 3}
    assert not repeated, (
        f"{path} stationary header controls share backdrop-filter passes repeatedly "
        f"invalidated by {background} in {len(frames) - 1} sampled frames: {repeated}"
    )
