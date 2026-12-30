"""Guard against the compositor conditions behind the one-frame header dropout."""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Callable

import pytest
from conftest import DriverFactory
from playwright.sync_api import Browser, Page, Route, expect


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
    browser: Browser, page: Page, sample: Callable[[], int],
) -> tuple[int, list[list[dict]]]:
    # A dropped surface can leave DOM visibility unchanged. Inspect the
    # passes submitted by Chromium without waiting for a random GPU glitch.
    browser.start_tracing(page=page, categories=["disabled-by-default-viz.quads"])
    try:
        positions = sample()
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


def _repeated_updates(frames: list[list[dict]], surfaces: dict[str, list[float]]) -> dict[str, int]:
    updates = Counter(name for frame in frames for name in _updated_backdrops(frame, surfaces))
    return {name: n for name, n in sorted(updates.items()) if n >= 3}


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
    positions, frames = _compositor_frames(browser, page, lambda: _motion_samples(page, marker, 12))
    if positions < 3:
        return
    assert len(frames) >= 4, "Insufficient compositor frames for a moving background"
    # Starting a trace can force a full redraw. A single refresh is benign.
    repeated = _repeated_updates(frames[1:], surfaces)
    assert not repeated, (
        f"{path} stationary header controls share backdrop-filter passes repeatedly "
        f"invalidated by {background} in {len(frames) - 1} sampled frames: {repeated}"
    )


def _sweep_globe(page: Page) -> int:
    # Step through the same path as the display test, independent of wall-clock speed.
    return page.evaluate("""async () => {
      const globe = document.querySelector('.compute-hero__planet');
      const motion = globe.animate([{translate: '-50px 0'}, {translate: '50px 0'}],
                                   {duration: 840, fill: 'both'});
      motion.pause();
      await motion.ready;
      const positions = new Set();
      for (const tick of [1, 2, 3, 4, 5, 6, 5, 4, 3, 2, 1, 0]) {
        motion.currentTime = tick * 140;
        await new Promise(requestAnimationFrame);
        positions.add(globe.getBoundingClientRect().left);
      }
      await new Promise(requestAnimationFrame);
      return positions.size;
    }""")


def test_globe_motion_does_not_repeatedly_invalidate_backdrops_under_header(
    browser: Browser, base_url: str,
) -> None:
    """Keep a moving globe from repeatedly refreshing a blur under stationary controls.

    Even a separate pseudo-element behind either part of the header triggered
    visible dropouts on macOS. Headless Chromium exposes the triggering updates
    in its render passes, but cannot tell us which frames vanished on screen.
    """
    def isolate(route: Route) -> None:
        # Stop page scripts (including the animated eye) while keeping rAF for the probe.
        response = route.fetch()
        route.fulfill(response=response, headers={
            **response.headers, "content-security-policy": "script-src 'none'",
        })

    with browser.new_page(viewport={"width": 1745, "height": 960}, color_scheme="light") as page:
        url = base_url + "/products/compute/"
        page.route(url, isolate)
        page.goto(url)
        controls = page.evaluate("""async () => {
          await document.fonts.ready;
          await document.querySelector('.compute-globe__poster').decode();
          scrollTo({top: 275, behavior: 'instant'});
          await new Promise(requestAnimationFrame);
          const globe = document.querySelector('.compute-hero__planet').getBoundingClientRect();
          const header = document.querySelector('.tmc-header-shell').getBoundingClientRect();
          if (globe.top >= header.bottom || globe.bottom <= header.top ||
              globe.left >= header.right || globe.right <= header.left)
            throw Error('Globe does not overlap the header');
          const selectors = ['.tmc-brand__wordmark', '.tmc-nav',
                             '.tmc-theme-toggle', '.tmc-platform-link svg'];
          return Object.fromEntries(selectors.map(selector => {
            const rect = document.querySelector(selector).getBoundingClientRect();
            if (!rect.width || !rect.height) throw Error('Hidden control ' + selector);
            return [selector, [rect.left / innerWidth, rect.top / innerHeight,
                               rect.right / innerWidth, rect.bottom / innerHeight]];
          }));
        }""")

        positions, frames = _compositor_frames(browser, page, lambda: _sweep_globe(page))

    assert positions == 7, "The globe did not complete the prescribed sweep"
    # A full initial redraw can touch unrelated parts of the viewport.
    partial = [f for f in frames[1:] if f[-1]["damage_rect"] != f[-1]["output_rect"]]
    assert len(partial) >= 3, "Insufficient partial redraws during globe motion"
    repeated = _repeated_updates(partial, controls)
    assert not repeated, f"Globe motion repeatedly updated a backdrop under header controls: {repeated}"
