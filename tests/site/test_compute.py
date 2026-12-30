"""Visitor-facing contracts for the Mutating Compute landing page."""

from __future__ import annotations

import json
import math
import subprocess
from io import BytesIO

import pytest
from PIL import Image, ImageChops, ImageStat
from playwright.sync_api import Browser, Page, expect

from conftest import PROJECT_ROOT, DriverFactory
from controlled_content import copy_controlled_test_content

DOWNLOAD_BUNDLES = sorted((PROJECT_ROOT / "content/downloads").glob("*/index.md"))
IMPRINT_LIFETIME_MS = 120_000
IMPRINT_HOLD_MS = 2_000
HALF_FADE_MS = (IMPRINT_LIFETIME_MS - IMPRINT_HOLD_MS) // 2


@pytest.mark.parametrize("language", ["en", "ru"])
@pytest.mark.parametrize("theme", ["light", "dark"])
def test_compute_text_and_globe_labels_fit_at_responsive_boundaries(
    driver: DriverFactory, language: str, theme: str,
) -> None:
    page = driver(
        initial_path=f"{'/ru' if language == 'ru' else ''}/products/compute/",
        stored_language=language, stored_theme=theme, reduced_motion="reduce",
    )
    for width in (280, 320, 390, 560, 561, 620, 640, 641, 768, 800, 801,
                  1024, 1100, 1101, 1440, 1920, 2560, 3440):
        page.set_viewport_size({"width": width, "height": 900})
        page.evaluate("() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))")
        problems = page.evaluate("""() => {
          const root = document.querySelector('.compute'), problems = [];
          if (innerWidth <= 1000) {
            const title = root.querySelector('#compute-title');
            if (getComputedStyle(title.querySelector('span')).fontSize !==
                getComputedStyle(title.querySelector('em')).fontSize)
              problems.push('Hero title lines use different font sizes');
          }
          const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
          while (walker.nextNode()) {
            const node = walker.currentNode, parent = node.parentElement;
            if (!node.textContent.trim() || !parent.getClientRects().length ||
                getComputedStyle(parent).visibility === 'hidden' ||
                parent.closest('svg,[aria-hidden="true"]') ||
                (parent.closest('details:not([open])') && !parent.closest('summary'))) continue;
            const range = document.createRange();
            range.selectNodeContents(node);
            for (const rect of range.getClientRects()) {
              if (rect.left < -1 || rect.right > innerWidth + 1)
                problems.push(`Text outside viewport: ${node.textContent.trim()}`);
            }
          }
          const heroLabels = [...root.querySelectorAll('.compute-grid-source,.compute-grid-device')]
            .filter(el => el.getClientRects().length && Number(getComputedStyle(el).opacity) > 0);
          for (const route of root.querySelectorAll('[data-hero-route]')) {
            const length = route.getTotalLength();
            const start = route.getPointAtLength(0), end = route.getPointAtLength(length);
            let lastY = start.y;
            for (let step = 1; step <= 16; step++) {
              const point = route.getPointAtLength(length * step / 16);
              if (point.x < Math.min(start.x, end.x) - 1 ||
                  point.x > Math.max(start.x, end.x) + 1 || point.y < lastY - 1)
                problems.push('CI route folds back on itself');
              lastY = point.y;
            }
          }
          for (let i = 0; i < heroLabels.length; i++) {
            const box = heroLabels[i].getBoundingClientRect();
            if (box.left < -1 || box.right > innerWidth + 1)
              problems.push(`Hero diagram outside viewport: ${i}`);
            if (heroLabels[i].matches('.compute-grid-device')) {
              if (box.height > 30) problems.push('Device label obscures too much of the globe');
              for (const pin of root.querySelectorAll('[data-hero-pin]')) {
                if (Number(getComputedStyle(pin).opacity) < .5) continue;
                const point = pin.querySelector('.p-pin').getBoundingClientRect();
                if (Math.min(box.right, point.right) - Math.max(box.left, point.left) > 2 &&
                    Math.min(box.bottom, point.bottom) - Math.max(box.top, point.top) > 2)
                  problems.push(`Device label covers visible node ${pin.dataset.heroPin}`);
              }
            }
            for (let j = i + 1; j < heroLabels.length; j++) {
              const a = heroLabels[i].getBoundingClientRect(), b = heroLabels[j].getBoundingClientRect();
              if (Math.min(a.right, b.right) - Math.max(a.left, b.left) > 2 &&
                  Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top) > 2)
                problems.push(`Hero labels overlap: ${i}, ${j}`);
            }
          }
          return problems;
        }""")
        assert not problems, f"{language}/{theme}/{width}px: {problems}"


def test_compute_globe_labels_follow_nodes_and_disappear_on_the_far_side(driver: DriverFactory) -> None:
    page = driver(initial_path="/products/compute/", viewport=(1440, 1000), reduced_motion="reduce")
    page.evaluate("() => document.fonts.ready")
    grip = page.locator('[data-globe-grip]')
    expect(grip).to_be_visible()
    pin = page.locator('[data-hero-pin="A"]')
    card = page.locator('[data-hero-device="A"]')
    expect(pin.locator(".p-glyph")).to_be_visible()
    cap_color = pin.locator(".p-pin").evaluate("el => getComputedStyle(el).backgroundColor")
    assert cap_color != "rgba(0, 0, 0, 0)"
    expect(card.locator(".p-tag")).to_have_css("background-color", cap_color)
    initial_pin = pin.bounding_box()
    initial_card = card.bounding_box()
    assert initial_pin and initial_card
    initial_color = card.evaluate("el => getComputedStyle(el).color")
    rear_pins = page.locator('[data-hero-pin][data-hero-rear]')
    expect(rear_pins).to_have_count(2)
    for rear_pin in rear_pins.all():
        expect(rear_pin).to_have_css("opacity", "0")
        key = rear_pin.get_attribute("data-hero-pin")
        expect(page.locator(f'[data-hero-device="{key}"]')).to_have_css("opacity", "0")

    grip.focus()
    # At 165° both rear cities have cleared the limb.
    for _ in range(11):
        page.keyboard.press("ArrowRight")
    page.evaluate("() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))")
    expect(pin).to_have_css("opacity", "0")
    far_pin = pin.bounding_box()
    far_card = card.bounding_box()
    assert far_pin and far_card
    assert abs(far_pin["x"] - initial_pin["x"]) > 50
    assert abs(far_card["x"] - initial_card["x"]) > 20
    # Captions turn inward at the edge and can join either side of the pin.
    seam = max(
        far_card["x"] - (far_pin["x"] + far_pin["width"]),
        far_pin["x"] - (far_card["x"] + far_card["width"]),
    )
    assert -2 <= seam <= 1
    assert abs(far_card["y"] + far_card["height"] / 2 - far_pin["y"] - far_pin["height"] / 2) < 1
    assert card.evaluate("el => getComputedStyle(el).color") != initial_color
    expect(card).to_have_css("opacity", "0")
    for rear_pin in rear_pins.all():
        expect(rear_pin).to_have_css("opacity", "1")
    assert card.evaluate("el => { const t = new DOMMatrix(getComputedStyle(el).transform); return t.is2D && t.a === 1 && t.b === 0 && t.c === 0 && t.d === 1; }")
    expect(page.locator('[data-hero-pulse]')).to_have_attribute("visibility", "hidden")


@pytest.mark.parametrize("width", [320, 1200])
def test_compute_globe_labels_stay_attached_after_resizing_while_scrolled(driver: DriverFactory, width: int) -> None:
    page = driver(initial_path="/ru/products/compute/", viewport=(1440, 900), reduced_motion="reduce")
    expect(page.locator("[data-globe-rendered]")).to_be_visible()
    page.evaluate("() => document.fonts.ready")
    page.evaluate("window.scrollTo({top: 1100, behavior: 'instant'})")
    page.set_viewport_size({"width": width, "height": 900})
    page.evaluate("() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))")
    page.evaluate("window.scrollTo({top: 0, behavior: 'instant'})")

    offsets = page.locator("[data-hero-pin]").evaluate_all("""pins => pins.map(pin => {
      const box = pin.getBoundingClientRect();
      const label = document.querySelector(`[data-hero-device="${pin.dataset.heroPin}"]`).getBoundingClientRect();
      return [pin.dataset.heroPin, (label.top + label.height / 2) - (box.top + box.height / 2)];
    })""")
    for key, vertical_offset in offsets:
        assert abs(vertical_offset) < 1, f"Caption {key} drifted {vertical_offset:.1f}px from its pin"


@pytest.mark.parametrize("width", [280, 390, 1440])
def test_compute_globe_labels_stay_joined_and_turn_inward_at_the_edge(driver: DriverFactory, width: int) -> None:
    page = driver(initial_path="/products/compute/", viewport=(width, 1000), reduced_motion="reduce")
    page.evaluate("() => document.fonts.ready")
    grip = page.locator('[data-globe-grip]')
    grip.focus()
    positions = """() => [...document.querySelectorAll('[data-hero-pin]')].map(pin => {
      const card = document.querySelector(`[data-hero-device="${pin.dataset.heroPin}"]`);
      const point = pin.querySelector('.p-glyph').getBoundingClientRect();
      const cap = pin.querySelector('.p-pin').getBoundingClientRect();
      const label = card.getBoundingClientRect();
      const frame = pin.closest('[data-hero-grid]').getBoundingClientRect();
      const onRight = label.left >= point.right;
      return {
        key: pin.dataset.heroPin,
        onRight,
        seam: onRight ? label.left - cap.right : cap.left - label.right,
        roomOnOtherSide: onRight ? cap.left - frame.left : frame.right - cap.right,
        naturalWidth: card.offsetWidth,
        pin: [point.x + point.width / 2, point.y + point.height / 2],
        pinRect: [cap.x, cap.y, cap.width, cap.height],
        pinVisible: Number(getComputedStyle(pin).opacity) >= .5,
        label: [label.x + label.width / 2, label.y + label.height / 2],
        rect: [label.x, label.y, label.width, label.height],
        readable: Number(getComputedStyle(card).opacity) > .65,
      };
    })"""
    previous = page.evaluate(positions)
    for _ in range(24):
        page.keyboard.press("ArrowRight")
        page.evaluate("() => new Promise(resolve => requestAnimationFrame(resolve))")
        current = page.evaluate(positions)
        for before, after in zip(previous, current):
            pin_movement = math.dist(before["pin"], after["pin"])
            label_movement = math.dist(before["label"], after["label"])
            if before["onRight"] == after["onRight"]:
                assert label_movement <= pin_movement * 1.25 + .5
            else:
                # The old side would clip a full-width caption at the frame edge.
                assert after["roomOnOtherSide"] < after["naturalWidth"] + 6
            assert -2 <= after["seam"] <= 1
            assert abs(after["label"][1] - after["pin"][1]) <= 1
        readable = [node for node in current if node["readable"]]
        for index, a in enumerate(readable):
            ax, ay, aw, ah = a["rect"]
            for pin in (node for node in current if node["pinVisible"]):
                px, py, pw, ph = pin["pinRect"]
                covers_pin = (min(ax + aw, px + pw) - max(ax, px) > 2 and
                              min(ay + ah, py + ph) - max(ay, py) > 2)
                assert not covers_pin, f"Globe label {a['key']} covers device {pin['key']}"
            for b in readable[index + 1:]:
                bx, by, bw, bh = b["rect"]
                overlaps = (min(ax + aw, bx + bw) - max(ax, bx) > 4 and
                            min(ay + ah, by + bh) - max(ay, by) > 4)
                assert not overlaps, f"Globe labels overlap: {a['key']}, {b['key']}"
        previous = current


def test_compute_globe_uses_canvas_when_webgl_reports_a_software_renderer(driver: DriverFactory) -> None:
    # Some Chromium builds accept the performance-caveat flag on SwiftShader.
    page = driver(initial_path="/products/compute/", reduced_motion="reduce", init_scripts=("""(() => {
      const getContext = HTMLCanvasElement.prototype.getContext;
      HTMLCanvasElement.prototype.getContext = function(type, ...options) {
        if (type === 'webgl' && this.hasAttribute('data-globe-material')) {
          return {
            getExtension: name => name === 'WEBGL_debug_renderer_info' ? { UNMASKED_RENDERER_WEBGL: 0x9246 } : null,
            getParameter: key => key === 0x9246 ? 'ANGLE (Google, Vulkan, SwiftShader Device)' : null,
          };
        }
        return getContext.call(this, type, ...options);
      };
    })()""",))
    material = page.locator("[data-globe-rendered] [data-globe-material]")
    expect(material).to_be_visible()
    assert material.evaluate("canvas => !!canvas.getContext('2d')")


def test_compute_globe_surface_matches_poster_and_rotates_with_the_map(driver: DriverFactory) -> None:
    page = driver(initial_path="/products/compute/", viewport=(1200, 900), reduced_motion="reduce")
    planet = page.locator("[data-globe-rendered]")
    expect(planet.locator("[data-globe-material]")).to_be_visible()
    planet.locator("img").evaluate("img => img.decode()")
    grip = page.locator("[data-globe-grip]")
    grip.focus()

    def surface(*, poster: bool = False) -> Image.Image:
        # Sample the interior, with DOM markers and focus ring out of the way.
        style = """
            [data-hero-pin], [data-hero-device] { visibility: hidden !important }
            [data-globe-grip] { outline: 0 !important }
        """
        if poster:
            style += """
                [data-globe-rendered] img { visibility: visible !important }
                [data-globe-material] { visibility: hidden !important }
            """
        frame = planet.screenshot(style=style)
        image = Image.open(BytesIO(frame)).convert("RGB")
        w, h = image.size
        return image.crop((w // 4, h // 4, w * 3 // 4, h * 3 // 4))

    initial = surface()
    diff = ImageChops.difference(initial, surface(poster=True))
    assert max(ImageStat.Stat(diff).mean) < 8, "The globe should keep its appearance when the canvas replaces the poster"
    for _ in range(6):
        grip.press("ArrowRight")
    turned = surface()
    diff = ImageChops.difference(initial, turned)
    assert max(ImageStat.Stat(diff).mean) > 8, "The material stayed fixed while the globe turned"
    for _ in range(6):
        grip.press("ArrowLeft")
    diff = ImageChops.difference(initial, surface())
    assert max(ImageStat.Stat(diff).mean) < 1, "Reversing the turn should restore the same texture"


@pytest.mark.parametrize("has_touch", [False, True])
def test_compute_globe_keeps_an_imprint_after_a_tap_between_frames(driver: DriverFactory, has_touch: bool) -> None:
    page = driver(
        initial_path="/products/compute/", viewport=(1440, 1000),
        reduced_motion="reduce", has_touch=has_touch,
    )
    expect(page.locator("[data-globe-rendered]")).to_be_visible()
    pin = page.locator('[data-hero-pin="A"]')
    page.clock.install(time=0)
    page.clock.pause_at(1000)
    page.emulate_media(reduced_motion="no-preference")
    page.clock.run_for(32)
    before = pin.bounding_box()
    assert before
    # Even when both events happen between frames, the marker below the
    # equator should stay pressed into the sand as the globe starts to turn.
    x = before["x"] + before["width"] / 2
    y = before["y"] + before["height"] / 2
    if has_touch:
        page.touchscreen.tap(x, y)
    else:
        page.mouse.click(x, y)
    page.clock.run_for(64)
    pressed = pin.bounding_box()
    page.clock.run_for(144)
    released = pin.bounding_box()
    assert pressed and released
    assert pressed["y"] < before["y"] - 2
    assert released["y"] == pytest.approx(pressed["y"], abs=.5)


def _globe_with_manual_clock(driver: DriverFactory) -> Page:
    page = driver(initial_path="/products/compute/", viewport=(1440, 1000), reduced_motion="reduce")
    _start_globe_clock(page)
    return page


def _start_globe_clock(page: Page) -> None:
    expect(page.locator("[data-globe-rendered]")).to_be_visible()
    page.clock.install(time=0)
    page.clock.pause_at(1000)
    page.emulate_media(reduced_motion="no-preference")
    page.clock.run_for(32)


def _pin_center(page: Page, key: str) -> tuple[float, float]:
    box = page.locator(f'[data-hero-pin="{key}"]').bounding_box()
    assert box
    return box["x"] + box["width"] / 2, box["y"] + box["height"] / 2


def test_compute_globe_mixed_sand_loses_the_map_even_when_lifted_back_up(browser: Browser, base_url: str) -> None:
    # Change both the luminance and relief of the visible map, leaving the
    # plain sand on the far side identical. Only untouched areas should differ.
    def impressions(color: str) -> list[Image.Image]:
        atlas = f"""<svg xmlns="http://www.w3.org/2000/svg" width="4096" height="2048">
            <rect width="4096" height="2048" fill="#747474"/>
            <rect x="1024" width="2048" height="2048" fill="{color}"/>
        </svg>"""
        page = browser.new_page(viewport={"width": 1440, "height": 1000}, reduced_motion="reduce")
        try:
            page.route("**/compute-globe-*-surface.webp", lambda r: r.fulfill(content_type="image/svg+xml", body=atlas))
            page.goto(f"{base_url}/products/compute/")
            _start_globe_clock(page)
            page.add_style_tag(content="[data-hero-pin], [data-hero-device] { visibility: hidden !important }")
            grip = page.locator("[data-globe-grip]").bounding_box()
            assert grip
            x, y = grip["x"] + grip["width"] / 2, grip["y"] + grip["height"] / 2

            def center() -> Image.Image:
                frame = page.screenshot(clip={"x": x - 12, "y": y - 12, "width": 24, "height": 24})
                return Image.open(BytesIO(frame)).convert("RGB")

            frames = [center()]
            page.mouse.move(x, y)
            page.mouse.down()
            page.clock.run_for(16)
            frames.append(center())
            page.clock.fast_forward(1200)
            frames.append(center())
            page.mouse.up()
            # The pinch nearly cancels the original depth. It must not
            # uncover the image that the first press already erased.
            page.mouse.down(button="right")
            page.clock.run_for(32)
            frames.append(center())
            page.clock.fast_forward(IMPRINT_LIFETIME_MS)
            assert ImageChops.difference(center(), frames[0]).getbbox() is None
            return frames
        finally:
            page.close()

    dark, light = impressions("#394f60"), impressions("#e2b48c")
    before, tap, press, lifted = [
        max(ImageStat.Stat(ImageChops.difference(a, b)).mean) for a, b in zip(dark, light)
    ]
    assert before > 30
    assert tap < .15 * before
    assert press < 1
    assert lifted < 1


def test_compute_globe_dampens_the_hollow_without_a_bright_rim(driver: DriverFactory) -> None:
    page = _globe_with_manual_clock(driver)
    grip = page.locator("[data-globe-grip]")
    # Face the open Pacific and keep the light fixed while pressing.
    for _ in range(9):
        grip.press("ArrowRight")
    page.clock.run_for(32)
    page.add_style_tag(content="[data-hero-pin], [data-hero-device] { visibility: hidden !important }")
    box = grip.bounding_box()
    assert box
    x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2

    def brightness() -> tuple[float, float]:
        frame = page.screenshot(clip={"x": round(x) - 50, "y": round(y) - 50, "width": 100, "height": 100})
        image = Image.open(BytesIO(frame)).convert("L")
        center = ImageStat.Stat(image.crop((40, 40, 60, 60))).mean[0]
        # Average all sides so a naturally lit slope can still catch light.
        rim = (ImageStat.Stat(image).sum[0] - ImageStat.Stat(image.crop((20, 20, 80, 80))).sum[0]) / 6400
        return center, rim

    dry, outside = brightness()
    page.mouse.move(x, y)
    page.mouse.down()
    page.clock.run_for(16)
    tap, low_rim = brightness()
    page.clock.fast_forward(1200)
    held, high_rim = brightness()
    page.mouse.up()
    assert .8 * dry < held < tap < dry - 2
    assert low_rim == pytest.approx(outside, abs=3)
    assert high_rim == pytest.approx(outside, abs=4)


def test_compute_globe_sand_edges_form_uneven_continuous_folds() -> None:
    # Sample equal distances from each pole. Rebuild the projection in the
    # opposite vertex order, as a renderer change can replace the whole mesh.
    script = """
        import { createGlobeProjection } from './themes/mutating/assets/js/compute-globe-material.js';
        function sample(points, mark) {
            const project = createGlobeProjection(points)(p => p, [mark]);
            return points.map((_, i) => project(i)[3]);
        }
        const rings = [];
        for (const pole of [-1, 1]) {
            const points = Array.from({length: 48}, (_, i) => {
                const angle = i * Math.PI / 24;
                return [.12 * Math.cos(angle), pole * Math.sqrt(1 - .12**2), .12 * Math.sin(angle)];
            });
            for (const pinch of [false, true]) {
                const mark = {pinch, center: [0, pole, 0], amount: 1, trail: [0,0,0,0], push: [0,0,0]};
                rings.push([sample(points, mark), sample([...points].reverse(), mark).reverse()]);
            }
        }
        console.log(JSON.stringify(rings));
    """
    result = subprocess.run(
        ["node", "--input-type=module", "-e", script], cwd=PROJECT_ROOT, check=True, capture_output=True, text=True,
    )
    for ring, rebuilt in json.loads(result.stdout):
        assert ring == rebuilt
        # A circle or ellipse would have matching heights on opposite sides.
        differences = [abs(a - b) for a, b in zip(ring[:24], ring[24:])]
        assert sum(differences) / len(differences) > .04
        # A rise and fall costs twice its height. A ring of separate bumps
        # accumulates much more variation than a few connected slopes.
        variation = sum(abs(height - ring[i - 1]) for i, height in enumerate(ring))
        assert variation < 5 * (max(ring) - min(ring))


def test_compute_globe_compacts_locally_and_retains_separate_imprints(driver: DriverFactory) -> None:
    page = _globe_with_manual_clock(driver)
    first, other = _pin_center(page, "A"), _pin_center(page, "E")
    page.mouse.move(*first)
    page.mouse.down()
    page.clock.run_for(64)
    shallow = _pin_center(page, "A")[1]
    page.clock.run_for(448)
    deep = _pin_center(page, "A")[1]
    assert shallow < first[1] - 2
    assert deep < shallow - 1
    assert _pin_center(page, "E") == pytest.approx(other, abs=.1)

    # Keep the globe still between frames. A burst of taps on the other
    # side must not evict the first imprint before it has faded.
    page.mouse.up()
    grip = page.locator("[data-globe-grip]").bounding_box()
    assert grip
    for i in range(16):
        angle = math.tau * i / 16
        page.mouse.click(
            grip["x"] + grip["width"] * (.68 + .14 * math.cos(angle)),
            grip["y"] + grip["height"] * (.53 + .14 * math.sin(angle)),
        )
    page.mouse.move(*other)
    page.mouse.down()
    # The two-minute lifetime includes the initial two-second hold.
    page.clock.fast_forward(IMPRINT_HOLD_MS)
    assert _pin_center(page, "A")[1] == pytest.approx(deep, abs=.2)
    assert _pin_center(page, "E")[1] > other[1] + 2
    page.clock.fast_forward(HALF_FADE_MS)
    assert _pin_center(page, "A")[1] == pytest.approx((deep + first[1]) / 2, abs=.2)
    page.clock.fast_forward(HALF_FADE_MS)
    assert _pin_center(page, "A") == pytest.approx(first, abs=.1)
    assert _pin_center(page, "E")[1] > other[1] + 2
    page.mouse.up()


def test_compute_globe_repeated_presses_deepen_the_same_imprint(driver: DriverFactory) -> None:
    page = _globe_with_manual_clock(driver)
    original = _pin_center(page, "A")
    depths = []
    for i in range(4):
        # Try both a stationary pointer and following the bottom of the dent.
        page.mouse.move(*(original if i < 2 else _pin_center(page, "A")))
        page.mouse.down()
        page.clock.fast_forward(1500)
        depths.append(original[1] - _pin_center(page, "A")[1])
        page.mouse.up()

    assert all(later > earlier + .5 for earlier, later in zip(depths, depths[1:]))
    # Extra taps approach six full presses without moving the globe between frames.
    page.mouse.click(*original, click_count=80)
    page.mouse.move(*_pin_center(page, "E"))
    page.mouse.down()
    page.clock.fast_forward(IMPRINT_HOLD_MS)
    limit = original[1] - _pin_center(page, "A")[1]
    assert limit == pytest.approx(6 * depths[0], rel=.01)
    page.clock.fast_forward(HALF_FADE_MS)
    assert original[1] - _pin_center(page, "A")[1] == pytest.approx(limit / 2, abs=.2)
    page.clock.fast_forward(HALF_FADE_MS)
    assert _pin_center(page, "A") == pytest.approx(original, abs=.1)
    page.mouse.up()


def test_compute_globe_sand_settles_under_a_stationary_press(driver: DriverFactory) -> None:
    page = _globe_with_manual_clock(driver)
    original = _pin_center(page, "A")
    page.mouse.move(*original)
    page.mouse.down()
    page.clock.fast_forward(1500)
    depth = original[1] - _pin_center(page, "A")[1]
    page.clock.fast_forward(4500)
    settled = original[1] - _pin_center(page, "A")[1]
    page.clock.fast_forward(IMPRINT_LIFETIME_MS)
    final = original[1] - _pin_center(page, "A")[1]
    page.mouse.up()
    assert 1.1 * depth < settled < final < 1.3 * depth


@pytest.mark.parametrize("button", ["left", "right"])
def test_compute_globe_grazing_contact_moves_sand_along_the_surface(driver: DriverFactory, button: str) -> None:
    page = _globe_with_manual_clock(driver)
    grip = page.locator("[data-globe-grip]").bounding_box()
    assert grip
    radius = grip["width"] / 2
    cx, cy = grip["x"] + radius, grip["y"] + radius
    x, y = _pin_center(page, "C")
    original = math.hypot(x - cx, y - cy)

    # C is close to the horizon. Probe either side of a stationary contact
    # with the same pin, keeping both the surface and camera angle fixed.
    def displacement(offset: float) -> float:
        scale = offset * radius / original
        page.mouse.move(x + scale * (x - cx), y + scale * (y - cy))
        page.mouse.down(button=button)
        page.clock.fast_forward(1000)
        u, v = _pin_center(page, "C")
        page.mouse.up(button=button)
        return math.hypot(u - cx, v - cy) - original

    far_side = displacement(-.04)
    page.mouse.move(cx, cy)
    page.mouse.down()
    page.clock.fast_forward(IMPRINT_LIFETIME_MS)
    page.mouse.up()
    assert _pin_center(page, "C") == pytest.approx((x, y), abs=.1)
    near_side = displacement(.04)
    # A push carries sand towards the horizon. A pinch draws it back.
    raised, lowered = (far_side, near_side) if button == "left" else (near_side, far_side)
    assert raised > 2 and lowered < -2


@pytest.mark.parametrize("button", ["left", "right"])
def test_compute_globe_can_press_down_a_shifted_ridge_after_turning(driver: DriverFactory, button: str) -> None:
    page = _globe_with_manual_clock(driver)
    grip = page.locator("[data-globe-grip]")
    box = grip.bounding_box()
    assert box
    radius = box["width"] / 2
    cx, cy = box["x"] + radius, box["y"] + radius

    def pin_radius() -> float:
        u, v = _pin_center(page, "C")
        return math.hypot(u - cx, v - cy)

    # Pile sand under C at the horizon, then turn the ridge towards us.
    x, y = _pin_center(page, "C")
    offset = (-.04 if button == "left" else .04) * radius / pin_radius()
    page.mouse.move(x + offset * (x - cx), y + offset * (y - cy))
    for _ in range(5):
        page.mouse.down(button=button)
        page.clock.fast_forward(1100)
        page.mouse.up(button=button)
    for _ in range(4):
        grip.press("ArrowDown")
    page.clock.run_for(16)
    raised = pin_radius()

    def press(button: str) -> float:
        page.mouse.move(*_pin_center(page, "C"))
        page.mouse.down(button=button)
        page.clock.fast_forward(1100)
        page.mouse.up(button=button)
        return pin_radius()

    pressed = press("left")
    lifted = press("right")
    pressed_again = press("left")
    # Wait for the original surface at this angle without spinning the globe.
    page.mouse.move(cx - .6 * radius, cy)
    page.mouse.down()
    page.clock.fast_forward(IMPRINT_LIFETIME_MS)
    original = pin_radius()
    page.mouse.up()
    assert raised > original + 3
    assert pressed < original - 3
    assert lifted > pressed + 3
    assert pressed_again < pressed - 1


def test_compute_globe_drag_piles_sand_ahead_of_the_finger(driver: DriverFactory) -> None:
    page = _globe_with_manual_clock(driver)
    grip = page.locator("[data-globe-grip]").bounding_box()
    assert grip
    radius = grip["width"] / 2
    cx, cy = grip["x"] + radius, grip["y"] + radius

    def pin_radius() -> float:
        x, y = _pin_center(page, "E")
        return math.hypot(x - cx, y - cy)

    # Place E on the left bank. Retrace the same path so that only the
    # direction and speed of the stroke change between measurements.
    x, y = _pin_center(page, "E")
    left, right = x - .165 * radius, x + .165 * radius

    def sweep(start: float, end: float, intervals: list[int]) -> float:
        for step, ms in enumerate(intervals, 1):
            page.clock.fast_forward(ms)
            page.mouse.move(start + (end - start) * step / len(intervals), y)
        page.clock.run_for(32)
        return pin_radius()

    initial = pin_radius()
    page.mouse.move(right, y)
    page.mouse.down()
    # Flick immediately, before the finger has pressed a full hollow.
    fast = sweep(right, left, [12] * 6)
    trailing = sweep(left, right, [12] * 6) / initial - 1
    slow = sweep(right, left, [185] * 6)
    sweep(left, right, [12] * 6)
    slowing = sweep(right, left, [12, 12, 12, 56, 110, 150])
    page.mouse.up()

    # Stop the spin elsewhere and measure the unmarked surface at the new angle.
    page.mouse.move(cx + .45 * radius, cy + .15 * radius)
    page.mouse.down()
    page.clock.fast_forward(1000)
    assert pin_radius() == pytest.approx(slowing, abs=.15)
    page.clock.fast_forward(IMPRINT_LIFETIME_MS // 2 - 1000)
    fading = pin_radius()
    page.clock.fast_forward(IMPRINT_LIFETIME_MS // 2)
    healed = pin_radius()
    page.mouse.up()
    assert healed < fading < slowing
    assert trailing < slow / healed - 1
    assert fast / healed - 1 > .05
    assert fast - healed > 2.5 * (slow - healed)
    assert slowing - healed > .6 * (fast - healed)


def test_compute_globe_right_click_pinches_once_without_dragging(driver: DriverFactory) -> None:
    page = _globe_with_manual_clock(driver)
    start, other = _pin_center(page, "A"), _pin_center(page, "E")
    page.evaluate("""() => {
        window.menus = [];
        window.addEventListener("contextmenu", event => window.menus.push(event.defaultPrevented));
    }""")
    page.mouse.move(*start)
    page.mouse.down(button="right")
    page.clock.run_for(32)
    peak = _pin_center(page, "A")
    assert peak[1] > start[1] + 5
    page.mouse.move(*other, steps=6)
    page.clock.fast_forward(1200)
    assert _pin_center(page, "A") == pytest.approx(peak, abs=.1)
    assert _pin_center(page, "E") == pytest.approx(other, abs=.1)
    page.mouse.up(button="right")

    # Repeat at the original point and then at the visible summit.
    for point in (start, None):
        page.mouse.move(*(point or peak))
        page.mouse.down(button="right")
        page.clock.run_for(32)
        higher = _pin_center(page, "A")
        assert higher[1] > peak[1] + 1
        peak = higher
        page.mouse.up(button="right")
    page.mouse.click(30, 30, button="right")
    assert page.evaluate("window.menus") == [True, True, True, False]


def test_compute_globe_pinches_draw_from_the_rim_and_combine(driver: DriverFactory) -> None:
    page = _globe_with_manual_clock(driver)
    grip = page.locator("[data-globe-grip]").bounding_box()
    assert grip
    radius = grip["width"] / 2
    x, y = _pin_center(page, "E")

    def pinch(offset: float) -> float:
        page.mouse.move(x + offset * radius, y)
        page.mouse.down(button="right")
        page.clock.run_for(32)
        page.mouse.up(button="right")
        return _pin_center(page, "E")[1]

    # E is above the equator. A dip on the rim moves it down on screen.
    dip = pinch(.14)
    assert dip > y + .7
    page.mouse.move(*_pin_center(page, "A"))
    page.mouse.down()
    page.clock.fast_forward(IMPRINT_LIFETIME_MS // 2)
    assert y < _pin_center(page, "E")[1] < dip
    page.clock.fast_forward(IMPRINT_LIFETIME_MS // 2)
    page.mouse.up()
    assert _pin_center(page, "E") == pytest.approx((x, y), abs=.1)
    first = pinch(.045)
    assert first < y - 2
    assert pinch(-.045) < first - 1


def test_compute_globe_pinches_the_visible_floor_of_a_dent(driver: DriverFactory) -> None:
    page = _globe_with_manual_clock(driver)
    original = _pin_center(page, "E")
    page.mouse.move(*original)
    for _ in range(3):
        page.mouse.down()
        page.clock.fast_forward(1450)
        page.mouse.up()
    floor = _pin_center(page, "E")
    assert floor[1] > original[1] + 10
    page.mouse.move(*floor)
    page.mouse.down(button="right")
    page.clock.run_for(32)
    lifted = _pin_center(page, "E")
    page.mouse.up(button="right")
    assert original[1] < lifted[1] < floor[1] - 5


def test_compute_globe_keeps_a_vertical_touch_drag_from_scrolling_the_page(driver: DriverFactory) -> None:
    page = driver(
        initial_path="/products/compute/", viewport=(390, 844),
        reduced_motion="reduce", has_touch=True,
    )
    grip = page.locator("[data-globe-grip]")
    expect(grip).to_be_visible()
    page.evaluate("() => document.fonts.ready")
    grip.evaluate("el => el.scrollIntoView({block: 'center', behavior: 'instant'})")
    box = grip.bounding_box()
    assert box
    x = box["x"] + box["width"] / 2
    touch = page.context.new_cdp_session(page)

    def swipe(start_y: float, end_y: float) -> None:
        touch.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [{"x": x, "y": start_y}]})
        for step in range(1, 7):
            y = start_y + (end_y - start_y) * step / 6
            touch.send("Input.dispatchTouchEvent", {"type": "touchMove", "touchPoints": [{"x": x, "y": y}]})
        touch.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})

    pin = page.locator('[data-hero-pin="A"]')
    initial_transform = pin.evaluate("el => getComputedStyle(el).transform")
    initial_scroll = page.evaluate("scrollY")
    swipe(box["y"] + box["height"] / 2, box["y"] - 16)
    assert abs(page.evaluate("scrollY") - initial_scroll) <= 1
    expect(pin).not_to_have_css("transform", initial_transform)
    expect(grip).not_to_have_attribute("data-dragging", "")

    # A new gesture above the globe should still scroll the page.
    swipe(box["y"] - 20, box["y"] - 116)
    page.wait_for_function("y => scrollY > y + 20", arg=initial_scroll)


def test_compute_globe_spins_after_drag_and_pulses_only_to_available_devices(driver: DriverFactory) -> None:
    page = driver(initial_path="/products/compute/", viewport=(1440, 1000))
    grip = page.locator('[data-globe-grip]')
    expect(grip).to_be_visible()
    pin = page.locator('[data-hero-pin="A"]')
    box = grip.bounding_box()
    assert box
    cx = box["x"] + box["width"] / 2
    cy = box["y"] + box["height"] / 2
    page.mouse.move(cx - 65, cy)
    page.mouse.down()
    before = pin.get_attribute("style")
    page.mouse.move(cx + 70, cy + 35, steps=10)
    expect(pin).not_to_have_attribute("style", before or "")
    page.evaluate("() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))")
    dragged = pin.get_attribute("style")
    page.mouse.up()
    expect(pin).not_to_have_attribute("style", dragged or "")
    destinations = page.evaluate("""() => new Promise(resolve => {
      const pulse = document.querySelector('[data-hero-pulse]'), targets = new Set();
      const read = () => {
        if (pulse.dataset.target) targets.add(pulse.dataset.target);
        if (targets.size >= 6) finish();
      };
      const observer = new MutationObserver(read);
      const finish = () => { clearTimeout(timer); observer.disconnect(); resolve([...targets].sort()); };
      const timer = setTimeout(finish, 18000);
      observer.observe(pulse, {attributes: true, attributeFilter: ['data-target']});
      read();
    })""")
    assert destinations == ["A", "B", "D", "E", "F", "G"]
    expect(page.locator('[data-hero-device]')).to_have_count(7)
    expect(page.locator('[data-hero-device="D"]')).to_contain_text("Windows")
    expect(page.locator('[data-hero-device="E"]')).to_contain_text("TV")
    expect(page.locator('[data-hero-job]')).to_have_text(["Tests / 01", "Tests / 02"])
    shared_sources = page.evaluate("""() => {
      const start = key => {
        const point = document.querySelector(`[data-hero-route="${key}"]`).getPointAtLength(0);
        return [point.x, point.y];
      };
      return [start('A'), start('D'), start('F'), start('B'), start('E'), start('G')];
    }""")
    assert shared_sources[0] == shared_sources[1] == shared_sources[2]
    assert shared_sources[3] == shared_sources[4] == shared_sources[5]
    expect(page.locator('[data-hero-route="C"]')).to_have_count(0)


def test_compute_globe_flick_keeps_moving_and_loses_momentum(driver: DriverFactory) -> None:
    page = driver(initial_path="/products/compute/", viewport=(1440, 1000))
    grip = page.locator('[data-globe-grip]')
    expect(grip).to_be_visible()
    box = grip.bounding_box()
    assert box
    cx = box["x"] + box["width"] / 2
    cy = box["y"] + box["height"] / 2
    page.mouse.move(cx - 70, cy)
    page.mouse.down()
    # Send the flick in one sweep. Ten frame-paced moves can take over a
    # second on software WebGL, turning the gesture into a slow drag.
    page.mouse.move(cx + 70, cy + 25)
    page.mouse.up()
    distances = page.evaluate("""async () => {
      const pins = [...document.querySelectorAll('[data-hero-pin]')];
      const positions = () => pins.map(pin => {
        const box = pin.getBoundingClientRect();
        return [box.x, box.y];
      });
      const wait = ms => new Promise(resolve => setTimeout(resolve, ms));
      const movement = async () => {
        const before = positions();
        await wait(160);
        const after = positions();
        return Math.sqrt(after.reduce((sum, p, i) =>
          sum + (p[0] - before[i][0]) ** 2 + (p[1] - before[i][1]) ** 2, 0) / pins.length);
      };
      const initial = await movement();
      await wait(4200);
      return [initial, await movement()];
    }""")
    assert distances[0] > 5
    assert distances[0] > distances[1] * 6
    assert distances[1] < 2

    page.emulate_media(reduced_motion="reduce")
    page.evaluate("() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))")
    pin = page.locator('[data-hero-pin="A"]')
    stopped = pin.get_attribute("style")
    page.wait_for_timeout(150)
    expect(pin).to_have_attribute("style", stopped or "")


@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("language", ["en", "ru"])
def test_compute_organization_quote_fits_the_card_at_compact_widths(
    driver: DriverFactory, language: str, theme: str,
) -> None:
    page = driver(
        initial_path=f"{'/ru' if language == 'ru' else ''}/products/compute/",
        stored_language=language, stored_theme=theme, reduced_motion="reduce",
    )
    page.locator('[data-pick="organization"]').click()
    page.locator('[data-period="yearly"]').click()
    quote = page.locator('.compute-plan__custom')
    for width in (280, 561, 641, 801):
        page.set_viewport_size({"width": width, "height": 900})
        fits = quote.evaluate("""quote => {
          const card = quote.closest('.compute-plan');
          const box = card.getBoundingClientRect(), style = getComputedStyle(card);
          const range = document.createRange();
          range.selectNodeContents(quote);
          return [...range.getClientRects()].every(rect =>
            rect.left >= box.left + parseFloat(style.paddingLeft) - 2 &&
            rect.right <= box.right - parseFloat(style.paddingRight) + 2);
        }""")
        assert fits, f"{language}/{theme}/{width}px: organization quote overflows"


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_compute_text_has_readable_contrast_in_both_themes(
    driver: DriverFactory, theme: str,
) -> None:
    page = driver(initial_path="/products/compute/", stored_theme=theme)
    failures = page.evaluate("""() => {
      const canvas = document.createElement('canvas');
      canvas.width = canvas.height = 1;
      const context = canvas.getContext('2d', {willReadFrequently: true});
      const parse = color => {
        context.clearRect(0, 0, 1, 1);
        context.fillStyle = color;
        context.fillRect(0, 0, 1, 1);
        const pixel = context.getImageData(0, 0, 1, 1).data;
        return [pixel[0], pixel[1], pixel[2], pixel[3] / 255];
      };
      const composite = (front, back) => front.slice(0, 3)
        .map((value, i) => value * front[3] + back[i] * (1 - front[3])).concat(1);
      const luminance = color => {
        const rgb = color.slice(0, 3).map(channel => {
          channel /= 255;
          return channel <= .04045 ? channel / 12.92 : ((channel + .055) / 1.055) ** 2.4;
        });
        return .2126 * rgb[0] + .7152 * rgb[1] + .0722 * rgb[2];
      };
      const failures = [], walker = document.createTreeWalker(
        document.querySelector('.compute'), NodeFilter.SHOW_TEXT);
      while (walker.nextNode()) {
        const node = walker.currentNode, parent = node.parentElement;
        const style = getComputedStyle(parent);
        if (!node.textContent.trim() || !parent.getClientRects().length ||
            style.visibility === 'hidden' || parent.closest('svg,[aria-hidden="true"],[aria-disabled="true"]') ||
            (parent.closest('details:not([open])') && !parent.closest('summary'))) continue;
        let element = parent, background = [255, 255, 255, 1];
        const ancestors = [];
        while (element) { ancestors.push(element); element = element.parentElement; }
        for (const ancestor of ancestors.reverse())
          background = composite(parse(getComputedStyle(ancestor).backgroundColor), background);
        const foreground = composite(parse(style.color), background);
        const a = luminance(foreground), b = luminance(background);
        const ratio = (Math.max(a, b) + .05) / (Math.min(a, b) + .05);
        const large = parseFloat(style.fontSize) >= 24 ||
          (parseFloat(style.fontSize) >= 18.66 && parseFloat(style.fontWeight) >= 700);
        if (ratio < (large ? 3 : 4.5))
          failures.push({text: node.textContent.trim(), ratio});
      }
      return failures;
    }""")
    assert not failures, f"{theme}: {failures}"


@pytest.mark.parametrize("language", ["en", "ru"])
@pytest.mark.parametrize("theme,width", [("light", 1440), ("dark", 390), ("light", 320)])
def test_compute_preserves_the_shell_and_fits_the_screen(
    driver: DriverFactory, language: str, theme: str, width: int,
) -> None:
    path = f"{'/ru' if language == 'ru' else ''}/products/compute/"
    page = driver(
        initial_path=path, stored_language=language,
        stored_theme=theme, viewport=(width, 900),
    )
    expect(page.locator("html")).to_have_attribute("lang", language)
    expect(page.locator(".tmc-header")).to_be_visible()
    expect(page.locator(".site-footer")).to_have_count(1)
    expect(page.locator("h1")).to_contain_text(
        "суперкомпьютер" if language == "ru" else "supercomputer"
    )
    intro = page.locator("#resources .compute-control__intro")
    expect(intro.locator("button")).to_have_count(1)
    expect(intro.locator('p:last-of-type + [aria-controls="control-guide"]')).to_be_visible()
    expect(page.locator("[data-studio]")).to_be_enabled()
    expect(page.locator('.compute-download__button')).to_have_count(len(DOWNLOAD_BUNDLES))
    expect(page.locator('a.compute-download__button').first).to_be_visible()
    assert not page.locator(".compute-download__button .compute-release-status:empty").count()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    description = page.locator('meta[name="description"]').get_attribute("content")
    assert "Mutating Compute" in description
    assert ("распределённых вычислений" if language == "ru" else "distributed computing") in description
    expect(page.locator('link[rel="alternate"][hreflang="ru-RU"]')).to_have_attribute(
        "href", f"{page.url.split(path)[0]}/ru/products/compute/"
    )


def test_compute_prices_include_two_free_devices_and_use_full_year_totals(
    driver: DriverFactory,
) -> None:
    page = driver(initial_path="/products/compute/", reduced_motion="reduce")
    page.locator('[data-pick="personal"]').click()
    personal = page.locator('[data-plans="personal"]')
    organization = page.locator('[data-plans="organization"]')
    expect(page.locator('#pricing-title')).to_contain_text("Device subscriptions.")
    expect(personal.locator('[data-price]')).to_have_text(["$0", "$1", "$4", "$7.50"])
    expect(personal.locator('[data-annual-hint]:visible')).to_have_count(0)
    expect(personal.locator("h3")).to_have_text(["2 free devices", "Additional devices", "7 devices", "12 devices"])
    expect(personal.locator("h4")).to_have_text([
        "2 personal devices", "Each device after your first 2",
        "2 free + 5 paid devices", "2 free + 10 paid devices",
    ])
    expect(organization).to_be_hidden()

    page.get_by_role("button", name="Yearly", exact=True).click()
    expect(personal.locator('[data-price]')).to_have_text(["$0", "$10", "$39", "$75"])
    expect(personal.locator('[data-price-period]')).to_have_text([
        "Always free", "/ year", "/ year", "/ year",
    ])
    expect(personal.locator('[data-annual-hint]')).to_have_text([
        "", "Save $2 per year", "Save $9 per year", "Save $15 per year",
    ])
    expect(personal.locator('[data-annual-hint]').last).to_be_visible()
    expect(page.locator('[data-billing-status]')).to_contain_text("full year")

    page.locator("#pricing").evaluate("el => el.scrollIntoView({behavior: 'instant'})")
    expect(page.locator(".compute-dock")).to_have_css("opacity", "1")
    page.get_by_role("button", name="For an organization", exact=True).click()
    expect(personal).to_be_hidden()
    expect(page.locator('#pricing-title')).to_contain_text("Organization pricing.")
    expect(page.locator('[data-pricing-copy="description"]')).to_contain_text("Every connected organization device is billed")
    expect(page.locator('.compute-pricing__footer')).to_have_text("Sign up on the platform")
    expect(organization.locator("h3")).to_have_text(["Up to 500 people", "More than 500 people"])
    expect(organization.locator(".compute-plan__custom")).to_have_text("On request")
    expect(organization.locator('[data-price]')).to_have_text("$30")
    expect(organization.locator('[data-price-period]')).to_have_text("/ year")
    expect(organization.locator('[data-annual-hint]')).to_be_visible()
    expect(organization.locator('[data-annual-hint]')).to_have_text("Save $6 per year")
    expect(organization.get_by_role("link", name="contact@mutating.tech")).to_have_attribute(
        "href", "mailto:contact@mutating.tech"
    )
    page.get_by_role("button", name="Monthly", exact=True).click()
    expect(organization.locator('[data-price]')).to_have_text("$3")
    expect(organization.locator('[data-price-period]')).to_have_text("/ month")
    expect(organization.locator('[data-annual-hint]')).to_be_hidden()
    page.get_by_role("button", name="For myself", exact=True).click()
    expect(page.locator('#pricing-title')).to_contain_text("Device subscriptions.")
    expect(page.locator('.compute-pricing__footer')).to_have_text("Sign up on the platform")
    expect(page.locator('.compute-pricing__footer .button')).to_be_visible()
    expect(personal.locator('[data-price]')).to_have_text(["$0", "$1", "$4", "$7.50"])
    expect(personal.locator('[data-annual-hint]:visible')).to_have_count(0)


@pytest.mark.parametrize("language", ["en", "ru"])
@pytest.mark.parametrize("theme", ["light", "dark"])
def test_compute_audience_switch_keeps_tabs_below_the_sticky_header(
    driver: DriverFactory, language: str, theme: str,
) -> None:
    page = driver(
        initial_path=f"{'/ru' if language == 'ru' else ''}/products/compute/",
        stored_language=language, stored_theme=theme,
        viewport=(320, 844), reduced_motion="reduce",
    )
    page.evaluate("() => document.fonts.ready")
    page.locator('[data-pick="personal"] .compute-room__scene').click()
    controls = page.locator('[data-pricing-controls]')
    for audience in ("organization", "personal", "organization", "personal"):
        controls.evaluate("""controls => {
          const tabs = controls.getBoundingClientRect();
          const header = document.querySelector('.tmc-header-shell').getBoundingClientRect();
          window.scrollTo({top: scrollY + tabs.top - header.bottom - 6, behavior: 'instant'});
        }""")
        previous_top = controls.bounding_box()["y"]
        page.locator(f'[data-audience="{audience}"]').click()
        page.evaluate("() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))")
        geometry = controls.evaluate("""controls => ({
          top: controls.getBoundingClientRect().top,
          headerBottom: document.querySelector('.tmc-header-shell').getBoundingClientRect().bottom,
        })""")
        assert abs(geometry["top"] - previous_top) <= 1
        assert geometry["top"] >= geometry["headerBottom"]


@pytest.mark.parametrize("language,width", [("ru", 390), ("en", 1440)])
def test_compute_shows_job_limits_when_you_leave_and_return(
    driver: DriverFactory, language: str, width: int,
) -> None:
    ru = language == "ru"
    page = driver(
        initial_path=f"{'/ru' if ru else ''}/products/compute/#resources",
        stored_language=language, viewport=(width, 900), reduced_motion="reduce",
    )
    section = page.locator("#resources")
    expect(section.locator("h2")).to_have_text(
        "Compute не мешает работать." if ru else "Compute stays out of your way."
    )
    active, idle = ("1 ядро", "4 ядра") if ru else ("1 core", "4 cores")
    example = section.locator("#control-example")
    limits = example.locator("figcaption b")
    stage = example.locator("[data-studio]")
    expect(stage).to_have_accessible_name(
        "Переключиться между компьютером и ноутбуком" if ru else "Switch between the desktop and laptop"
    )
    expect(stage).to_have_attribute("data-action", "still")
    expect(stage).to_have_attribute("data-seat", "desktop")
    expect(stage.locator("canvas")).to_be_visible()
    expect(stage.locator("img")).to_be_hidden()
    expect(limits).to_have_text([active, idle])
    labels = example.locator("figcaption span")
    working = "Вы работаете" if ru else "You’re working"
    away = "В простое" if ru else "Idle"
    waiting = "Ожидание простоя" if ru else "Waiting for idle"
    expect(labels).to_have_text([working, away])

    page.clock.install(time=0)
    page.clock.pause_at(1000)
    stage.dispatch_event("click")
    page.clock.run_for(2900)
    expect(stage).to_have_attribute("data-seat", "laptop")
    expect(labels).to_have_text([waiting, working])
    expect(limits).to_have_text([active, active])
    page.clock.run_for(160)
    expect(limits).to_have_text([idle, active])
    expect(labels).to_have_text([away, working])
    stage.dispatch_event("click")
    page.clock.run_for(3060)
    expect(stage).to_have_attribute("data-seat", "desktop")
    expect(limits).to_have_text([active, idle])
    expect(labels).to_have_text([working, away])
    page.clock.resume()

    help_button = section.locator('[aria-haspopup="dialog"]')
    help_button.click()
    guide = section.get_by_role("dialog")
    expect(guide).to_be_visible()
    expect(guide.locator("h4")).to_have_count(4)
    page.keyboard.press("Escape")
    expect(guide).to_be_hidden()
    expect(help_button).to_be_focused()


def test_compute_studio_pauses_typing_and_finishes_one_walk_per_trip(driver: DriverFactory) -> None:
    page = driver(initial_path="/products/compute/#resources", viewport=(1440, 900), reduced_motion="reduce")
    stage = page.locator("[data-studio]")
    expect(stage).to_have_attribute("data-action", "still")
    expect(stage).to_be_in_viewport()
    page.clock.install(time=0)
    # The browser delivers media changes independently of the simulated clock.
    page.emulate_media(reduced_motion="no-preference")
    expect(stage).to_have_attribute("data-action", "typing")
    page.clock.pause_at(5)  # Absolute time in seconds. Frame steps below are milliseconds.

    def sample(x: int, y: int) -> str:
        return stage.locator("canvas").evaluate("""(canvas, [x, y]) => {
          const sample = document.createElement("canvas");
          sample.width = 150;
          sample.height = 96;
          sample.getContext("2d").drawImage(canvas, x, y, 150, 96, 0, 0, 150, 96);
          return sample.toDataURL();
        }""", [x, y])

    def screen() -> str:
        # Sample just the glass, so head or chair movement cannot pass as typing.
        return sample(268, 180)

    def point(x: int, y: int) -> None:
        stage.evaluate("""(el, [x, y]) => {
          const r = el.getBoundingClientRect();
          el.dispatchEvent(new PointerEvent("pointermove", {
            pointerType: "mouse", clientX: r.left + r.width * x / 1160, clientY: r.top + r.height * y / 556
          }));
        }""", [x, y])
        page.clock.run_for(96)

    point(299, 233)
    expect(stage).to_have_attribute("data-action", "looking")
    paused = screen()
    page.clock.run_for(720)
    assert screen() == paused
    # A vertical sweep after a stationary hover should keep moving between
    # adjacent display frames, even when the typing cycle is paused.
    point(315, 135)
    portraits = [sample(477, 205)]
    for _ in range(3):
        page.clock.run_for(16)
        portraits.append(sample(477, 205))
    assert len(set(portraits)) == len(portraits)
    assert screen() == paused
    point(110, 240)
    expect(stage).to_have_attribute("data-action", "typing")
    page.clock.run_for(480)
    assert screen() != paused

    limits = page.locator("#control-example figcaption b")
    stopped = screen()
    stage.dispatch_event("click")
    page.clock.run_for(400)
    for _ in range(3):
        stage.dispatch_event("click")
    page.clock.run_for(2500)
    expect(stage).to_have_attribute("data-action", "moving")
    expect(limits).to_have_text(["1 core", "4 cores"])
    assert screen() == stopped
    page.clock.run_for(320)
    expect(limits).to_have_text(["4 cores", "1 core"])
    assert screen() != stopped
    page.clock.run_for(400)
    expect(stage).to_have_attribute("data-seat", "laptop")
    expect(stage).to_have_attribute("data-action", "typing")
    point(866, 176)
    expect(stage).to_have_attribute("data-action", "looking")
    point(800, 203)
    expect(stage).to_have_attribute("data-action", "typing")
    stage.dispatch_event("click")
    page.clock.run_for(3600)
    expect(stage).to_have_attribute("data-seat", "desktop")
    expect(stage).to_have_attribute("data-action", "typing")
    expect(limits).to_have_text(["1 core", "4 cores"])


def test_compute_keyboard_focus_survives_short_landscape_and_late_images(driver: DriverFactory) -> None:
    page = driver(initial_path="/products/compute/#resources", viewport=(844, 390), reduced_motion="reduce")
    page.evaluate("() => document.fonts.ready")
    page.locator("#resources .section-index").focus()
    page.keyboard.press("Tab")
    expect(page.locator('[aria-controls="control-guide"]')).to_be_focused()
    page.keyboard.press("Tab")
    stage = page.locator("[data-studio]")
    expect(stage).to_be_focused()
    page.evaluate("window.dispatchEvent(new Event('load'))")
    expect(stage).to_be_in_viewport(ratio=1)
    page.keyboard.press("Enter")
    expect(stage).to_have_attribute("data-seat", "laptop")
    page.keyboard.press("Space")
    expect(stage).to_have_attribute("data-seat", "desktop")
    expect(stage).to_be_focused()

    toggle = page.locator('[aria-controls="network-pytest"]')
    toggle.evaluate("el => el.scrollIntoView({block:'center', behavior:'instant'})")
    toggle.press("Enter")
    close = page.locator("#network-pytest .compute-network__close")
    expect(close).to_be_focused()
    expect(close).to_be_in_viewport(ratio=1)
    close.press("Escape")
    expect(toggle).to_be_focused()
    expect(toggle).to_be_in_viewport(ratio=1)
    toggle.evaluate("el => el.scrollIntoView({block:'center', behavior:'instant'})")
    toggle.click()
    expect(close).to_be_in_viewport(ratio=1)
    expect(page.locator("#network-pytest [data-place=local]")).to_be_in_viewport(ratio=1)


@pytest.mark.parametrize(
    ("language", "prefix", "index", "headings", "methods"),
    [
        (
            "en",
            "",
            "01 / HOW IT WORKS",
            ["Connect all your devices", "Use them as a single cluster"],
            ["CI with GitHub Actions", "Python commands", "Tests with pytest"],
        ),
        (
            "ru",
            "/ru",
            "01 / КАК ЭТО РАБОТАЕТ",
            ["Подключите все свои устройства", "Используйте их как единый кластер"],
            ["CI с GitHub Actions", "Команды из Python", "Тесты из pytest"],
        ),
    ],
)
def test_compute_network_section_precedes_security_and_states_the_model(
    driver: DriverFactory,
    language: str,
    prefix: str,
    index: str,
    headings: list[str],
    methods: list[str],
) -> None:
    page = driver(
        initial_path=f"{prefix}/products/compute/",
        stored_language=language,
        viewport=(1440, 900),
        reduced_motion="reduce",
    )
    section_ids = page.locator(".compute > section").evaluate_all(
        "elements => elements.map(element => element.id || 'hero')"
    )
    assert section_ids[:3] == ["hero", "network", "security"]
    network = page.locator("#network")
    expect(network.locator(".section-index")).to_have_text(index)
    expect(network.locator("h2")).to_have_text(headings, use_inner_text=True)
    expect(network.locator("article h3")).to_have_text(methods)
    expect(network.locator("article p")).to_contain_text(["Python SDK", "throngtest"])
    expect(page.locator('.compute-hero a[href="#network"]')).to_have_count(0)

    network.scroll_into_view_if_needed()
    images = network.locator("img:visible")
    expect(images).to_have_count(4)
    images.evaluate_all("images => Promise.all(images.map(image => image.decode()))")
    for width, stacked in [(1440, False), (768, False), (390, True)]:
        page.set_viewport_size({"width": width, "height": 900})
        setup, guide = network.locator("h2").evaluate_all(
            "headings => headings.map(heading => heading.getBoundingClientRect())"
        )
        assert network.locator("article").evaluate_all("""rows => rows.every(row => {
          const arrow = row.querySelector('.compute-network__chevron').getBoundingClientRect();
          const icon = row.querySelector('img').getBoundingClientRect();
          return arrow.width > 0 && arrow.right < icon.left &&
            Math.abs(arrow.top + arrow.height / 2 - icon.top - icon.height / 2) < 1;
        })""")
        if stacked:
            assert setup["bottom"] < guide["top"]
            # Hidden examples must not stretch the illustration on phones.
            face = network.locator(".compute-network__setup").bounding_box()
            label = network.locator(".section-index").bounding_box()
            tree = network.locator(".compute-network__illustration").bounding_box()
            assert label["y"] - face["y"] < 32
            assert face["y"] + face["height"] - tree["y"] - tree["height"] < 32
        else:
            assert setup["right"] < guide["left"]
            assert abs(setup["top"] - guide["top"]) <= 1

    download = network.get_by_role("link", name="Mutating Compute Agent")
    expect(download).to_have_attribute("href", "#download")
    download.click()
    expect(page.locator("#download")).to_be_in_viewport()


@pytest.mark.parametrize("language,width", [("ru", 1440), ("en", 390)])
def test_compute_network_switches_illustrations_only_on_activation(
    driver: DriverFactory, language: str, width: int,
) -> None:
    page = driver(
        initial_path=f"{'/ru' if language == 'ru' else ''}/products/compute/#network",
        stored_language=language,
        viewport=(width, 900),
        reduced_motion="reduce",
    )
    network = page.locator("#network")
    buttons = network.locator(".compute-network__toggle")
    selected = network.locator('[aria-expanded="true"]')
    visible = network.locator(".compute-network__faces img:visible")

    def expect_chevrons(active: int | None = None) -> None:
        # Read the rendered tip relative to the two ends, including CSS rotations.
        directions = network.locator(".compute-network__chevron path").evaluate_all("""paths => paths.map(path => {
          const point = t => path.getPointAtLength(t * path.getTotalLength()).matrixTransform(path.getScreenCTM());
          const dx = point(.5).x - (point(0).x + point(1).x) / 2;
          const dy = point(.5).y - (point(0).y + point(1).y) / 2;
          return Math.abs(dx) > Math.abs(dy) ? (dx < 0 ? 'left' : 'right') : (dy < 0 ? 'up' : 'down');
        })""")
        closed, opened = ("up", "down") if width == 390 else ("left", "right")
        assert directions == [opened if i == active else closed for i in range(3)]

    def expect_setup() -> None:
        expect(selected).to_have_count(0)
        expect(visible).to_have_attribute("src", "/compute-network-tree.webp")
        expect(network.get_by_role("link", name="Mutating Compute Agent")).to_be_visible()
        expect_chevrons()

    expect_setup()
    buttons.first.hover()
    buttons.nth(1).focus()
    expect_setup()
    guide = network.locator(".compute-network__guide h2")
    guide_top = guide.bounding_box()["y"] - network.bounding_box()["y"]
    for i, method in enumerate(("github", "python", "pytest")):
        buttons.nth(i).click()
        expect(selected).to_have_count(1)
        expect(selected).to_have_attribute("aria-controls", f"network-{method}")
        expect_chevrons(i)
        assert network.locator(".compute-network__faces").evaluate("el => !el.getAnimations().length")
        expect(network.locator(f"#network-{method}")).to_be_in_viewport()
        expect(visible).to_have_count(0)
        if method == "github":
            heading = "Где запускать CI?" if language == "ru" else "Where to run CI?"
            expect(network.locator(".compute-actions__table button")).to_have_count(4)
        else:
            heading = "Python SDK" if method == "python" else "throngtest"
            expect(network.locator(f"#network-{method} p")).to_have_count(2)
        title = network.locator(f"#network-{method} h3")
        expect(title).to_have_text(heading)
        if method == "github":
            label = network.locator(".compute-actions__bar svg").bounding_box()
            close = network.locator("#network-github .compute-network__close").bounding_box()
            text = title.bounding_box()
            assert label["y"] - network.bounding_box()["y"] >= (24 if width == 1440 else 16)
            assert label["y"] + label["height"] < text["y"]
            assert close["x"] > text["x"] + text["width"]
            assert close["y"] + close["height"] / 2 == pytest.approx(text["y"] + text["height"] / 2, abs=1)
        if width == 1440:
            assert abs(title.bounding_box()["y"] - guide.bounding_box()["y"]) <= 1
            assert abs(guide.bounding_box()["y"] - network.bounding_box()["y"] - guide_top) <= 1
        elif method == "pytest":
            face = network.locator("#network-pytest").bounding_box()
            footer = network.locator("#network-pytest .compute-sdk__libraries").bounding_box()
            assert title.bounding_box()["y"] - face["y"] < 32
            assert face["y"] + face["height"] - footer["y"] - footer["height"] < 32
        if method != "github":
            expect(network.locator(f"#network-{method} [data-place=local]")).to_have_text(
                "Локально" if language == "ru" else "Local"
            )

    buttons.last.click()
    expect_setup()
    buttons.first.press("Enter")
    expect(selected).to_have_attribute("aria-controls", "network-github")
    expect(network.locator("#network-github .compute-network__close")).to_be_focused()
    network.locator(".compute-network__close:visible").click()
    expect_setup()
    expect(buttons.first).to_be_focused()
    buttons.last.press("Space")
    expect(selected).to_have_attribute("aria-controls", "network-pytest")
    buttons.last.press("Escape")
    expect_setup()


def test_compute_mobile_network_animates_the_boundary_even_when_interrupted(driver: DriverFactory) -> None:
    page = driver(initial_path="/ru/products/compute/#network", stored_language="ru", viewport=(390, 844))
    page.evaluate("() => document.fonts.ready")
    # Measure relative to the panel so the simultaneous page scroll has no effect.
    sizes = page.locator("#network").evaluate("""network => {
      const faces = network.querySelector('.compute-network__faces');
      const guide = network.querySelector('.compute-network__guide');
      const boundary = () => guide.getBoundingClientRect().top - faces.getBoundingClientRect().top;
      function switchTo(method) {
        network.querySelector('[aria-controls="network-' + method + '"]').click();
        const [resize] = faces.getAnimations();
        resize.pause();
        const duration = resize.effect.getTiming().duration;
        const start = boundary();
        resize.currentTime = duration / 2;
        return {start, middle: boundary(), duration};
      }
      const initial = boundary();
      const opening = switchTo('python');
      const closing = switchTo('python');
      faces.getAnimations()[0].finish();
      return {initial, opening, closing, final: boundary()};
    }""")
    opening, closing = sizes["opening"], sizes["closing"]
    assert 0 < opening["duration"] <= 300
    assert 0 < closing["duration"] <= 300
    assert opening["start"] == pytest.approx(sizes["initial"], abs=1)
    assert opening["middle"] > opening["start"]
    assert closing["start"] == pytest.approx(opening["middle"], abs=1)
    assert sizes["final"] < closing["middle"] < closing["start"]
    assert sizes["final"] == pytest.approx(sizes["initial"], abs=1)


def test_compute_escape_when_pointer_does_not_focus_buttons(driver: DriverFactory) -> None:
    page = driver(initial_path="/products/compute/#network", reduced_motion="reduce")
    # Simulate WebKit's pointer behaviour in the Chromium test harness.
    page.locator("#network").evaluate("""el => el.addEventListener('mousedown', event => {
        if (event.target.closest('button')) event.preventDefault();
    })""")
    toggle = page.locator('[aria-controls="network-github"]')
    toggle.click()
    page.keyboard.press("Escape")
    expect(toggle).to_have_attribute("aria-expanded", "false")
    toggle.click()
    page.locator('.compute-actions [data-open="compute"]').click()
    page.keyboard.press("Escape")
    expect(page.locator(".compute-actions-dialog")).to_be_hidden()
    expect(toggle).to_have_attribute("aria-expanded", "true")
    page.keyboard.press("Escape")
    expect(toggle).to_have_attribute("aria-expanded", "false")


def test_compute_example_fragments_stay_aligned_through_flip(driver: DriverFactory) -> None:
    page = driver(initial_path="/products/compute/#network-github", viewport=(1280, 466))
    page.evaluate("() => document.fonts.ready")
    for method in ("github", "python", "pytest"):
        page.evaluate("method => { location.hash = 'network-' + method }", method)
        face = page.locator(f"#network-{method}")
        expect(face).not_to_have_attribute("inert", "")
        face.evaluate("el => Promise.all(el.getAnimations({subtree: true}).map(a => a.finished))")
        expect(face.locator("h3")).to_be_in_viewport(ratio=1)
        header = page.locator(".tmc-header-shell").bounding_box()
        assert face.bounding_box()["y"] >= header["y"] + header["height"]


def test_compute_sdk_clears_wrapped_header_without_a_fragment(driver: DriverFactory) -> None:
    page = driver(initial_path="/products/compute/", viewport=(360, 800), reduced_motion="reduce")
    page.evaluate("() => document.fonts.ready")
    page.locator('[aria-controls="network-python"]').click()
    header = page.locator(".tmc-header-shell").bounding_box()
    assert page.locator("#network-python h3").bounding_box()["y"] > header["y"] + header["height"]


def test_compute_actions_keeps_six_digits_visible_and_rejects_overflow(driver: DriverFactory) -> None:
    page = driver(initial_path="/products/compute/#network-github", viewport=(390, 844), reduced_motion="reduce")
    minutes = page.locator(".compute-actions input[type=number]")
    minutes.click()
    minutes.press_sequentially("500000")
    minutes.press("End")
    expect(minutes).to_have_value("500000")
    assert minutes.evaluate("el => el.scrollWidth <= el.clientWidth + 1 && !el.scrollLeft")
    minutes.blur()
    for paste in (False, True):
        minutes.focus()
        if paste:
            minutes.fill("600000")
        else:
            minutes.press_sequentially("600000")
        minutes.blur()
        expect(minutes).to_have_value("500000")
        expect(page.locator('.compute-actions [data-input="minutes"][type="range"]')).to_have_value("500000")


def test_compute_actions_prices_follow_minutes_and_capacity(driver: DriverFactory) -> None:
    page = driver(initial_path="/products/compute/#network-github", reduced_motion="reduce")
    card = page.locator(".compute-actions")
    dialog = page.locator(".compute-actions-dialog")
    expect(card).to_be_in_viewport()
    expect(card.locator('[data-value="personal"]')).to_have_attribute("aria-pressed", "true")
    expect(card.locator('[data-result="runners"]')).to_have_text("2 runners 24/7")
    expect(card.locator('[data-result="pool"]')).to_have_text("7 devices Compute")
    prices = card.locator(".compute-actions__table strong")
    expect(prices).to_have_text(["$506.40", "$88", "$63.07", "$20.30"])

    card.locator('[data-open="buy"]').click()
    dialog.locator('[data-view="buy"] [data-value="12"]').click()
    expect(dialog.locator('[data-result="buyTotal"]')).to_have_text("$1,276.88")
    page.set_viewport_size({"width": 320, "height": 600})
    assert dialog.evaluate("el => el.getBoundingClientRect().right <= innerWidth")
    page.keyboard.press("Escape")
    expect(dialog).to_be_hidden()
    expect(card.locator('[data-result="buyResources"]')).to_have_text("2 PCs · 12 mo")
    expect(prices.nth(2)).to_have_text("$106.41")

    minutes = card.locator('input[type=number]')
    minutes.fill("12000")
    minutes.press("Enter")
    expect(card.locator('input[type=range][data-input="minutes"]')).to_have_value("12000")
    expect(card.locator('[data-result="pool"]')).to_have_text("1 device Compute")
    expect(prices).to_have_text(["$60", "$44", "$47.31", "$2.26"])
    card.locator('[data-value="org"]').click()
    expect(prices.last).to_have_text("$5.26")
    minutes.fill("43200")
    slider = card.locator('input[type=range][data-input="minutes"]')
    slider.press("ArrowRight")
    expect(card.locator('[data-result="runners"]')).to_have_text("2 runners 24/7")
    expect(card.locator('[data-result="pool"]')).to_have_text("4 devices Compute")
    card.locator('[data-input="availability"]').press("Home")
    expect(prices.last).to_have_text("—")
    expect(prices.nth(1)).to_have_text("$88")
    slider.press("Home")
    expect(prices).to_have_text(["$0"] * 4)


@pytest.mark.parametrize("language,width", [("ru", 320), ("en", 1440)])
def test_compute_actions_idle_profile_is_a_separate_example(
    driver: DriverFactory, language: str, width: int,
) -> None:
    page = driver(
        initial_path=f"{'/ru' if language == 'ru' else ''}/products/compute/#network-github",
        stored_language=language, viewport=(width, 850), reduced_motion="reduce",
    )
    card = page.locator(".compute-actions")
    dialog = page.locator(".compute-actions-dialog")
    help_button = card.locator('[data-open="availability"]')
    expect(help_button).to_have_text("Время простоя?" if language == "ru" else "Idle time?")
    card.locator('[data-input="availability"]').fill("50")
    prices = card.locator(".compute-actions__table strong")
    before = prices.all_text_contents()
    help_button.press("Enter")
    example = dialog.locator('[data-view="availability"]')
    expect(example).to_be_visible()
    expect(example.locator("[data-average]")).to_have_text("30%")
    slider = example.get_by_role("slider")
    slider.press("Home")
    slider.click(position={"x": round(slider.bounding_box()["width"] * 0.625), "y": 30})
    expect(example.locator("[data-hour]")).to_have_text("03:00")
    expect(example.locator("[data-share]").first).to_have_text("60%")
    expect(example.locator("[data-machines]")).to_have_text(
        "4 устройства" if language == "ru" else "4 devices"
    )
    expect(card.locator('[data-input="availability"]')).to_have_value("50")
    expect(prices).to_have_text(before)
    dialog.locator("[data-reset]").click()
    expect(example.locator("[data-hour]")).to_have_text("18:00")
    expect(example.locator("[data-machines]")).to_have_text(
        "10 устройств" if language == "ru" else "10 devices"
    )
    page.keyboard.press("Escape")
    expect(help_button).to_be_focused()
    card.locator('[data-open="capacity"]').click()
    capacity = dialog.locator('[data-view="capacity"]')
    capacity.locator('[data-input="availability"]').fill("50")
    capacity.locator('[data-open="availability"]').click()
    expect(example).to_be_visible()
    slider.press("End")
    dialog.locator("[data-back]").click()
    expect(capacity).to_be_visible()
    expect(capacity.locator('[data-input="availability"]')).to_have_value("50")
    dialog.locator("[data-close]").click()
    expect(prices).to_have_text(before)


def test_compute_actions_cost_breakdown_and_shared_power_price(driver: DriverFactory) -> None:
    page = driver(
        initial_path="/ru/products/compute/#network", viewport=(390, 844),
        stored_language="ru", reduced_motion="reduce",
    )
    page.locator('[aria-controls="network-github"]').click()
    card = page.locator(".compute-actions")
    dialog = page.locator(".compute-actions-dialog")
    card.locator('[data-open="all"]').click()
    dialog.locator('[data-view="all"] [data-open="energy"]').click()
    energy = dialog.locator('[data-view="energy"]')
    expect(energy.locator("h4 + p")).to_contain_text("Бонайре")
    expect(energy.locator(".compute-actions__line ~ .compute-actions__input")).to_have_count(0)
    expect(energy.locator('[data-result="power"]')).to_have_text("$16,30")
    expect(energy.locator('[data-result="comparison"]')).to_contain_text("$486,10")
    expect(energy.locator('a[href*="webbonaire.com"]')).to_be_visible()
    expect(energy).to_contain_text("с 1 января по 30 июня 2027")
    subtraction = energy.locator("[data-idle-subtraction]")
    off = energy.locator('[data-input="off"]')
    expect(subtraction).to_be_visible()
    off.check()
    expect(subtraction).to_be_hidden()
    expect(energy.locator('[data-result="power"]')).to_have_text("$19,74")
    off.uncheck()
    expect(subtraction).to_be_visible()
    watts = energy.locator('[data-input="watts"]')
    idle = energy.locator('[data-input="idle"]')
    watts.select_text()
    watts.press_sequentially("30")
    watts.press("Enter")
    expect(idle).to_have_value("4.4")
    expect(energy.locator('[data-result="power"]')).to_have_text("$19,97")
    watts.press("ArrowDown")
    expect(watts).to_have_value("29.9")
    watts.fill("25,3")
    expect(energy.locator('[data-result="power"]')).to_have_text("$16,30")
    rate = energy.locator('[data-input="kwh"]')
    expect(rate).to_have_value("0.5417")
    rate.fill("0.3125")  # 30.096 kWh × $0.3125 = $9.405
    expect(energy.locator('[data-result="power"]')).to_have_text("$9,41")
    expect(card.locator('[data-result="compute"]')).to_have_text("$13,41")
    rate.fill("0,1")
    expect(energy.locator('[data-result="power"]')).to_have_text("$3,01")
    energy.locator('[data-restore-rate]').click()
    expect(rate).to_have_value("0.5417")
    dialog.locator('[data-back]').click()
    dialog.locator('[data-view="all"] [data-open="compute"]').click()
    compute = dialog.locator('[data-view="compute"]')
    expect(compute.locator('[data-offer="personal"]')).to_contain_text(
        "7 устройств за $4 или 12 устройств за $7,50"
    )
    compute.locator('[data-value="org"]').click()
    expect(compute.locator('[data-result="monthly"]')).to_have_text("$21")
    expect(compute.locator('[data-result="power"]')).to_have_text("$16,30")
    compute.locator('[data-open="energy"]').click()
    expect(energy.locator('[data-result="comparison"]')).to_contain_text("$469,10")
    dialog.locator('[data-close]').click()
    expect(card.locator('[data-result="compute"]')).to_have_text("$37,30")
    card.locator('input[type=number]').fill("1000")
    card.locator('[data-open="compute"]').click()
    compute.locator('[data-open="energy"]').click()
    expect(energy.locator('[data-result="comparison"]')).to_contain_text("раннеры GitHub дешевле")
    dialog.locator('[data-reset]').click()
    page.keyboard.press("Escape")
    expect(card.locator('[data-result="compute"]')).to_have_text("$20,30")


def test_compute_actions_price_fits_narrow_table(driver: DriverFactory) -> None:
    page = driver(
        initial_path="/ru/products/compute/#network-github", viewport=(280, 653),
        stored_language="ru", reduced_motion="reduce",
    )
    card = page.locator(".compute-actions")
    card.locator('[data-input="minutes"][type="range"]').press("End")
    card.locator('[data-input="availability"]').fill("1")
    card.locator('[data-open="compute"]').click()
    page.locator('[data-view="compute"] [data-open="energy"]').click()
    page.locator('[data-input="watts"]').fill("3000")
    page.keyboard.press("Escape")
    expect(card.locator('[data-result="compute"]')).to_have_text("$15 215,77")
    assert card.locator(".compute-actions__table button > span").evaluate_all(
        "items => items.every(el => el.scrollWidth <= el.clientWidth + 1)"
    )


def _example_page(driver: DriverFactory, language: str, width: int) -> Page:
    return driver(
        initial_path=f"{'/ru' if language == 'ru' else ''}/products/compute/#network",
        stored_language=language,
        viewport=(width, 900),
        reduced_motion="reduce",
        init_scripts=("""
            Object.defineProperty(navigator, 'clipboard', {
              value: {writeText: async text => { window.copied = text; }}
            });
        """,),
    )


@pytest.mark.parametrize("language,width", [("ru", 280), ("ru", 320), ("en", 1440)])
def test_compute_python_sdk_walkthrough_and_copy(
    driver: DriverFactory, language: str, width: int,
) -> None:
    page = _example_page(driver, language, width)
    toggle = page.locator('[aria-controls="network-python"]')
    sdk = page.locator("#network-python")
    toggle.press("Enter")
    expect(sdk.locator(".compute-network__close")).to_be_focused()
    for library in ("throng", "mutacomp"):
        expect(sdk.locator(f'a[href="https://github.com/mutating/{library}"]')).to_be_visible()

    note = sdk.locator("[data-help]:visible")
    for mode, plugin, setup in [
        ("cluster", "mutacomp", "pip install throng mutacomp\nmutacomp init"),
        ("local", "directories", "pip install throng"),
    ]:
        if mode == "local":
            sdk.locator('[data-place="local"]').click()
        expect(sdk.locator('[data-place][aria-pressed="true"]')).to_have_attribute("data-place", mode)
        expect(note).to_contain_text(plugin)
        expect(sdk.locator(".is-current")).to_have_text(f'"{plugin}"')
        assert sdk.locator("pre:visible").evaluate_all(
            "blocks => blocks.every(block => block.scrollWidth <= block.clientWidth + 1)"
        )
        sdk.locator('[data-copy="shell"]').click()
        assert page.evaluate("window.copied") == setup
        sdk.locator('[data-copy="python"]').click()
        assert page.evaluate("window.copied") == (
            "from throng import throng\n\n"
            f'runner = throng()["{plugin}"]\n'
            'print(runner.run("python3 script.py").stdout)'
        )
        sdk.locator('[data-mark="command"]').click()
        expect(note).to_contain_text("python3 script.py")
        expect(note).to_have_attribute("data-target", mode)
        expect(sdk.locator('[data-step="command"]')).to_have_attribute("aria-pressed", "true")
        sdk.locator('[data-step="result"]').press("Space")
        expect(sdk.locator(".is-current")).to_have_text(".stdout")
        expect(note).to_contain_text("42")

    sdk.locator('[data-place="cluster"]').click()
    expect(note).to_contain_text("mutacomp")
    page.keyboard.press("Escape")
    expect(toggle).to_be_focused()
    expect(sdk).to_be_hidden()


@pytest.mark.parametrize("language,width", [("ru", 280), ("en", 390), ("ru", 1440)])
def test_compute_pytest_walkthrough_and_copy(
    driver: DriverFactory, language: str, width: int,
) -> None:
    page = _example_page(driver, language, width)
    toggle = page.locator('[aria-controls="network-pytest"]')
    card = page.locator("#network-pytest")
    toggle.press("Enter")
    expect(card.locator(".compute-network__close")).to_be_focused()
    expect(card.locator('a[href="https://github.com/mutating/throngtest"]')).to_be_visible()
    plugin = card.locator('a[href="https://github.com/mutating/mutacomp"]')
    expect(plugin).to_be_visible()

    note = card.locator("[data-help]:visible")
    for mode, setup, run in [
        ("cluster", "pip install throngtest mutacomp\nmutacomp init",
         "pytest --backend=mutacomp --python=python3 --isolates=2"),
        ("local", "pip install throngtest", "pytest --isolates=2"),
    ]:
        if mode == "local":
            card.locator('[data-place="local"]').click()
            expect(plugin).to_be_hidden()
        expect(note).to_have_attribute("data-target", mode)
        expect(card.locator(".is-current:visible")).to_have_text(
            ["--backend=mutacomp", "--python=python3"] if mode == "cluster" else ["pytest"]
        )
        assert card.locator("pre:visible").evaluate_all(
            "blocks => blocks.every(block => block.scrollWidth <= block.clientWidth + 1)"
        )
        for block, text in [("shell", setup), ("pytest", run)]:
            card.locator(f'[data-copy="{block}"]').click()
            assert page.evaluate("window.copied") == text

        card.locator('[data-mark="isolates"]:visible').click()
        expect(note).to_contain_text("12")
        expect(card.locator('[data-step="isolates"]')).to_have_attribute("aria-pressed", "true")
        expect(card.locator(".is-current:visible")).to_have_text("--isolates=2")
        card.locator('[data-step="report"]').press("Space")
        expect(note).to_contain_text("12 passed")

    page.locator('[aria-controls="network-python"]').click()
    expect(page.locator("#network-python .is-current")).to_have_text('"mutacomp"')
    toggle.click()
    expect(card.locator('[data-place="local"]')).to_have_attribute("aria-pressed", "true")
    card.locator('[data-place="cluster"]').click()
    expect(note).to_contain_text("mutacomp")
    page.keyboard.press("Escape")
    expect(toggle).to_be_focused()


@pytest.mark.parametrize(
    ("language", "prefix", "title", "text"),
    [
        (
            "en",
            "",
            "Only your network",
            "Nothing leaks to other machines",
        ),
        (
            "ru",
            "/ru",
            "Только ваша сеть",
            "Данные не уходят на чужие машины",
        ),
    ],
)
def test_compute_security_first_card_describes_the_private_network(
    driver: DriverFactory, language: str, prefix: str, title: str, text: str,
) -> None:
    page = driver(
        initial_path=f"{prefix}/products/compute/",
        stored_language=language,
        viewport=(1440, 900),
        reduced_motion="reduce",
    )
    cards = page.locator(".compute-security__card")
    expect(cards.locator(".compute-security__visual:first-child")).to_have_count(3)
    card = cards.first
    expect(card.locator("h3")).to_have_text(title)
    expect(card.locator("p")).to_contain_text(text)
    expect(card.locator(".compute-security__card-meta")).to_have_count(0)


def download_metadata(page):
    # Hugo permits a Markdown guide after the JSON front matter.
    return json.JSONDecoder().raw_decode(page.read_text().lstrip())[0]


@pytest.mark.parametrize("language", ["en", "ru"])
@pytest.mark.parametrize("slug", [
    path.parent.name for path in DOWNLOAD_BUNDLES
    if not download_metadata(path).get("planned")
])
def test_compute_downloads_open_localized_static_guides(driver, slug, language):
    prefix = "/ru" if language == "ru" else ""
    page = driver(initial_path=f"{prefix}/products/compute/", stored_language=language)
    card = page.locator(f'.compute-download a[href="{prefix}/downloads/{slug}/"]')
    bundle = PROJECT_ROOT / "content/downloads" / slug
    metadata = download_metadata(bundle / "index.md")
    translation = bundle / f"translation.{language}.md"
    local = download_metadata(translation) if translation.exists() else metadata
    status = local.get("status", metadata.get("status"))
    badge = card.locator(".compute-release-status")
    if status:
        expect(badge).to_have_text(status)
    else:
        expect(badge).to_have_count(0)
    card.click()
    expect(page.locator(".agent-page h1")).to_be_visible()
    expect(page.locator(".agent-stores a")).to_have_count(len(metadata.get("stores", [])))
    if not metadata.get("stores"):
        expect(page.locator(".agent-stores")).to_have_count(0)
    expect(page.locator(".agent-steps > li")).to_have_count(len(local.get("steps", [])))
    expect(page.locator(".agent-section details")).to_have_count(len(local.get("faq", [])))
    if slug == "android-tv":
        expect(page.locator(".agent-meta dd").first).to_contain_text("64")
        expect(page.locator(".agent-meta dd").nth(1)).to_have_text("ARM64")
        compatibility = page.locator(".agent-section details").first
        compatibility.locator("summary").click()
        expect(compatibility.locator("div")).to_be_visible()
        expect(compatibility).to_contain_text("Xiaomi TV Box S")
        expect(compatibility).to_contain_text("32-бит" if language == "ru" else "32-bit")
        expect(compatibility).to_contain_text("64-битные гостевые ОС" if language == "ru" else "64-bit guest operating systems")
    elif slug == "windows":
        expect(page.locator(".agent-steps")).to_contain_text("Выйти" if language == "ru" else "Quit")
        qemu = page.locator(".agent-section details").filter(has_text="qemu-img.exe")
        qemu.locator("summary").click()
        for folder in [r"%ProgramFiles%\qemu", *(rf"C:\msys64\{env}\bin" for env in ("clangarm64", "ucrt64", "mingw64"))]:
            expect(qemu).to_contain_text(folder)
        runtime = page.locator(".agent-section details").filter(has_text="VCRUNTIME140.dll")
        runtime.locator("summary").click()
        expect(runtime.get_by_role("link", name="Visual C++ Redistributable v14")).to_have_attribute(
            "href", f"https://learn.microsoft.com/{'ru-ru' if language == 'ru' else 'en-us'}/cpp/windows/latest-supported-vc-redist?view=msvc-170"
        )
    elif slug == "macos":
        guide = page.locator(".agent-section details").filter(has_text="SHA-256")
        guide.locator("summary").click()
        expect(guide.get_by_role("link")).to_have_attribute(
            "href", f"https://support.apple.com/{'ru-ru/' if language == 'ru' else ''}guide/mac-help/mh40616/mac"
        )
    expect(page.locator("[data-compute-release]")).to_have_attribute(
        "data-compute-release", metadata.get("channel", slug)
    )
    for width in (320, 768, 1440):
        page.set_viewport_size({"width": width, "height": 900})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


@pytest.mark.parametrize("translated_status", ["Бета", ""])
def test_downloads_accept_new_platform_status_icon_and_store_links(tmp_path, translated_status):
    content = tmp_path / "content"
    copy_controlled_test_content(content)
    bundle = content / "downloads/experimental"
    bundle.mkdir()
    stores = [
        {"url": f"https://store.test/{i}", "logo": f"/logo-{i}.svg", "name": f"Store {i}"}
        for i in range(9)
    ]
    (bundle / "index.md").write_text(json.dumps({
        "layout": "agent", "title": "Experimental agent", "name": "Experimental",
        "logo": "/system.svg", "status": "Public preview", "stores": stores,
    }) + "\n\n## Additional notes\n")
    assert download_metadata(bundle / "index.md")["stores"] == stores
    (bundle / "translation.ru.md").write_text(
        json.dumps({"title": "Агент", "status": translated_status}) + "\n\n## Примечания\n"
    )
    output = tmp_path / "public"
    subprocess.run([
        "hugo", "--contentDir", str(content), "--destination", str(output),
        "--cacheDir", str(tmp_path / "cache"), "--noBuildLock", "--minify",
    ], cwd=PROJECT_ROOT, check=True)
    for lang, status in (("", "Public preview"), ("ru", translated_status)):
        landing = (output / lang / "products/compute/index.html").read_text()
        guide = (output / lang / "downloads/experimental/index.html").read_text()
        assert "/downloads/experimental/" in landing
        for text in (landing, guide):
            assert "/system.svg" in text
            assert (status in text if status else "Public preview" not in text)
        assert ("Примечания" if lang else "Additional notes") in guide
        assert "data-compute-release=experimental" in guide
        for store in stores:
            assert all(value in guide for value in store.values())


def test_compute_content_and_all_prices_work_without_javascript(
    browser: Browser, base_url: str,
) -> None:
    context = browser.new_context(java_script_enabled=False)
    try:
        page = context.new_page()
        page.goto(f"{base_url}/products/compute/")
        expect(page.locator("h1")).to_contain_text("supercomputer")
        expect(page.locator('[data-plans="personal"]')).to_be_visible()
        expect(page.locator('[data-plans="organization"]')).to_be_visible()
        expect(page.locator('.compute-branch a.section-index .compute-step')).to_have_count(0)
        expect(page.locator('[data-plans="personal"] [data-annual-hint]')).to_have_text([
            "", "or $10 / year", "or $39 / year", "or $75 / year",
        ])
        expect(page.locator('#control-example figcaption b')).to_have_text(["1 core", "4 cores"])
        expect(page.locator('[data-studio]')).to_be_disabled()
        expect(page.locator('[data-studio] img')).to_be_visible()
        expect(page.locator('[data-pricing-controls]')).to_be_hidden()
        expect(page.locator('#applications, #pool, #economics, #electricity')).to_have_count(0)
        expect(page.locator('.compute-branch + #download')).to_be_visible()
        expect(page.locator('.compute-faq__item')).to_have_count(10)
        question = page.locator('.compute-faq__item').filter(has_text="Whose machines run my jobs?")
        expect(question).to_contain_text("Your personal devices")
        expect(question.locator('.compute-faq__answer')).to_be_hidden()
        question.locator('summary').focus()
        page.keyboard.press("Enter")
        expect(question.locator('.compute-faq__answer')).to_be_visible()
        expect(page.locator('.compute-faq__item[open]')).to_have_count(1)

        pin = page.locator('[data-hero-pin="A"]')
        name = pin.get_attribute("data-device-name")
        assert name
        assert name in pin.evaluate("el => getComputedStyle(el, '::after').content")
        page.set_viewport_size({"width": 320, "height": 800})
        compact_name = page.locator('[data-hero-device="A"] .p-name')
        expect(compact_name).to_be_visible()
        expect(compact_name).to_have_text(name)
    finally:
        context.close()


@pytest.mark.parametrize("language", ["en", "ru"])
def test_compute_monthly_estimate_and_workday(driver: DriverFactory, language: str) -> None:
    page = driver(
        initial_path=f"{'/ru' if language == 'ru' else ''}/products/compute/",
        stored_language=language, reduced_motion="reduce",
    )
    separator = "," if language == "ru" else "."
    total = page.locator("[data-fee-total]")
    page.locator('[data-pick="personal"]').click()
    expect(total).to_have_text(f"$7{separator}50")
    devices = page.locator(".compute-ledger__seeds")
    devices.scroll_into_view_if_needed()
    expect(devices.locator(".is-lit img")).to_have_count(12)
    assert devices.locator("img").evaluate_all("""async images => {
        await Promise.all(images.map(image => image.decode()));
        return new Set(images.map(image => image.currentSrc)).size;
    }""") == 6
    # Read the bars from the rendered shape, independently of SVG path minification.
    widths = page.locator(".compute-receipt__barcode path").evaluate("""path => {
        const { width, height } = path.ownerSVGElement.viewBox.baseVal;
        const row = Array.from({ length: width }, (_, x) =>
            path.isPointInFill(new DOMPoint(x + 0.5, height / 2)) ? "1" : "0"
        ).join("");
        return row.match(/1+/g).map(bar => bar.length);
    }""")
    assert widths == [5 if bit == "1" else 2 for byte in b"i love you" for bit in f"{byte:08b}"]
    for count, fee in [(2, "$0"), (7, "$4")]:
        page.locator(f'[data-devices="{count}"]').click()
        expect(devices.locator(".is-lit img")).to_have_count(count)
        expect(devices.locator("span:not(.is-lit) img")).to_have_count(12 - count)
        expect(page.locator(".compute-receipt h3")).to_contain_text(str(count))
        expect(total).to_have_text(fee)

    page.locator("#calculator").evaluate("e => e.scrollIntoView({behavior:'instant'})")
    page.locator('[data-audience="organization"]').click()
    expect(page.locator("#calculator")).to_be_hidden()
    hour = page.locator("#office-hour")
    expect(page.locator("#office output")).to_have_text("42 / 60")
    page.set_viewport_size({"width": 320, "height": 568})
    scale = page.locator(".compute-office__scale")
    assert scale.evaluate("""el => {
        const start = el.firstElementChild.getBoundingClientRect();
        const end = el.lastElementChild.getBoundingClientRect();
        return start.y === end.y && end.right >= el.getBoundingClientRect().right - 1;
    }""")
    page.set_viewport_size({"width": 375, "height": 667})
    hour.evaluate("el => el.scrollIntoView({block:'center', behavior:'instant'})")
    top = hour.bounding_box()["y"]
    for value in ("9", "12", "18"):
        hour.fill(value)
        assert hour.bounding_box()["y"] == pytest.approx(top, abs=1)
    hour.press("End")
    expect(page.locator("#office output")).to_have_text("59 / 60")
    expect(page.locator(".compute-office__windows .is-lit")).to_have_count(59)
    expect(hour).to_have_attribute("aria-valuetext", "23:00")

    page.locator('[data-audience="personal"]').click()
    expect(page.locator("#office")).to_be_hidden()
    expect(page.locator("#calculator")).to_be_in_viewport()
    expect(page.locator('[data-devices="7"]')).to_have_attribute("aria-pressed", "true")
    expect(total).to_have_text("$4")
    position_choice_bottom(page, -5)
    expect(page.locator(".compute-dock")).to_have_css("opacity", "1")
    page.locator('[data-audience="organization"]').click()
    expect(page.locator("#team")).to_be_in_viewport()
    expect(hour).to_have_value("23")

    last = page.locator(".compute-faq__item").last
    expect(last.locator(".compute-faq__number")).to_have_text("10")
    last.locator("summary").click()
    answer = last.locator(".compute-faq__answer p").first
    expect(answer).to_be_visible()
    body_size = page.locator("#download .section-lede").evaluate("el => getComputedStyle(el).fontSize")
    expect(answer).to_have_css("font-size", body_size)
    assert answer.evaluate("el => el.getBoundingClientRect().right") == pytest.approx(
        last.evaluate("el => el.getBoundingClientRect().right"), abs=1,
    )


def position_choice_bottom(page: Page, top: int) -> None:
    page.locator("#selection").evaluate("""(room, top) => {
        window.scrollBy({top: room.getBoundingClientRect().bottom - top, behavior: 'instant'});
    }""", top)


@pytest.mark.parametrize("width,pool", [(390, "personal"), (1440, "organization")])
def test_compute_dock_only_appears_within_the_selected_branch(
    driver: DriverFactory, width: int, pool: str,
) -> None:
    page = driver(initial_path="/products/compute/#selection", viewport=(width, 850), reduced_motion="reduce")
    page.evaluate("() => document.fonts.ready")
    dock = page.locator(".compute-dock")
    position_choice_bottom(page, -5)
    expect(dock).to_be_hidden()
    room = page.locator(f'[data-pick="{pool}"]')
    room.locator(".compute-room__scene").click()
    position_choice_bottom(page, -1)
    expect(dock).to_have_css("opacity", "1")
    expect(dock).to_be_in_viewport()
    box = dock.bounding_box()
    fade_distance = box["height"] * 1.5
    halfway = fade_distance / 2

    def opacity_at(selector: str, bottom: float) -> float:
        return dock.evaluate("""async (dock, [selector, bottom]) => {
            const section = document.querySelector(selector);
            window.scrollBy({top: section.getBoundingClientRect().bottom - bottom, behavior: 'instant'});
            await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
            return Number(getComputedStyle(dock).opacity);
        }""", [selector, bottom])

    # Reduced motion keeps the dock stationary while its opacity still follows the scroll.
    assert opacity_at("#selection", halfway) == pytest.approx(0.5, abs=0.025)
    assert dock.bounding_box()["y"] == box["y"]
    page.emulate_media(reduced_motion="no-preference")

    # The dock finishes rising as the last pixels of the room leave the viewport.
    assert opacity_at("#selection", 0) == pytest.approx(1, abs=0.001)
    assert dock.bounding_box()["y"] == pytest.approx(box["y"], abs=0.05)
    dock_bottom = box["y"] + box["height"]
    for selector, edge, direction in (("#selection", fade_distance, -1), (".compute-branch__outline", dock_bottom, 1)):
        middle = edge + direction * halfway
        assert opacity_at(selector, middle) == pytest.approx(0.5, abs=0.025)
        assert 0 < opacity_at(selector, edge + direction * 3) < 0.02
        expect(dock).to_have_attribute("inert", "")
        expect(dock).to_have_css("pointer-events", "none")
        assert opacity_at(selector, edge - direction * 3) == 0
        expect(dock).to_be_hidden()
        expect(dock).to_have_attribute("inert", "")
        expect(dock).to_have_css("pointer-events", "none")

        assert 0 < opacity_at(selector, edge + direction * 3) < 0.02
        assert opacity_at(selector, middle) == pytest.approx(0.5, abs=0.025)
        shift = 7 if selector == "#selection" else 0
        assert dock.bounding_box()["y"] == pytest.approx(box["y"] + shift, abs=0.5)
        expect(dock).to_be_visible()
        expect(dock.locator(f'[data-audience="{pool}"]')).to_have_attribute("aria-pressed", "true")

    expect(page.locator(".compute-pricing__footer")).to_be_in_viewport()

    # The dock moves when only the viewport height changes.
    page.set_viewport_size({"width": width, "height": 910})
    expect(dock).to_be_hidden()
    page.set_viewport_size({"width": width, "height": 850})
    expect(dock).to_be_visible()

    page.evaluate("window.scrollTo({top: 0, behavior: 'instant'})")
    expect(dock).to_be_hidden()
    position_choice_bottom(page, -20)
    dock.locator(".compute-dock__return").click()
    expect(room).to_be_focused()
    expect(dock).to_be_hidden()


@pytest.mark.parametrize("language,width", [("ru", 390), ("en", 1440)])
def test_compute_pool_choice_separates_examples_and_rejoins_at_download(
    driver: DriverFactory, language: str, width: int,
) -> None:
    page = driver(
        initial_path=f"{'/ru' if language == 'ru' else ''}/products/compute/",
        stored_language=language, viewport=(width, 850), reduced_motion="reduce",
    )
    page.evaluate("() => document.fonts.ready")
    common = ["network", "security", "resources", "selection"]

    def assert_path(*sections: str) -> None:
        ids = page.locator(".compute section.compute-section[id]:visible").evaluate_all(
            "sections => sections.map(section => section.id)"
        )
        assert ids == [*common, *sections, "download", "faq"]
        expect(page.locator(".compute-branch + #download")).to_be_visible()
        expect(page.locator('[aria-controls~="download"]')).to_have_count(0)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        expect(page.locator(".compute-wire__glow")).to_be_hidden()
        if sections:
            assert_compute_branch_outline(page, resting=True)
            plans = page.locator(".compute-plans:visible").bounding_box()
            left = plans["x"]
            assert left - page.locator("#pricing").bounding_box()["x"] >= 16
            assert width - left - plans["width"] == pytest.approx(left, abs=1)
            for section in sections:
                heading = page.locator(f"#{section} .section-index").bounding_box()
                assert heading["x"] == pytest.approx(left, abs=1)
            for row in page.locator(".compute-office__floor:visible, .compute-pricing__footer").all():
                box = row.bounding_box()
                assert box["x"] == pytest.approx(left, abs=1)
                assert box["width"] == pytest.approx(plans["width"], abs=1)
        else:
            expect(page.locator(".compute-branch__outline")).to_be_hidden()
            expect(page.locator(".compute-wire__line")).to_be_hidden()
        expect(page.locator(".compute-faq__number")).to_have_text([f"{i:02d}" for i in range(1, 11)])
        expect(page.locator(".compute-download__button")).to_have_count(len(DOWNLOAD_BUNDLES))

    assert_path()
    expect(page.locator(".compute-dock")).to_be_hidden()
    page.locator("#resources + #selection .section-index").press("Tab")
    expect(page.locator("#selection")).to_be_in_viewport()
    personal = page.locator('[data-pick="personal"]')
    expect(personal).to_be_focused()
    personal.press("Enter")
    assert_path("calculator", "pricing")
    expect(page.locator("#calculator")).to_be_in_viewport()
    expect(page.locator('[data-plans="personal"]')).to_be_visible()
    expect(page.locator('[data-plans="organization"]')).to_be_hidden()
    position_choice_bottom(page, -20)
    expect(page.locator(".compute-dock")).to_be_visible()
    expect(page.locator(".compute-dock")).to_be_in_viewport()

    page.locator('[data-audience="organization"]').click()
    assert_path("team", "office", "pricing")
    expect(page.locator("#team")).to_be_in_viewport()
    expect(page.locator('[data-plans="personal"]')).to_be_hidden()
    expect(page.locator('[data-plans="organization"]')).to_be_visible()
    for section in ("download", "faq"):
        page.locator(f"#{section}").evaluate("e => e.scrollIntoView({behavior:'instant'})")
        expect(page.locator(".compute-dock")).to_be_hidden()
    page.locator("#office").evaluate("e => e.scrollIntoView({behavior:'instant'})")
    expect(page.locator(".compute-dock")).to_be_visible()
    page.locator(".compute-dock__return").click()
    expect(page.locator(".compute-dock")).to_be_hidden()
    expect(page.locator('[data-pick="organization"]')).to_be_focused()
    expect(page.locator('[data-pick="organization"]')).to_have_attribute("aria-pressed", "true")
    personal.locator("strong").click()
    assert_path("calculator", "pricing")


@pytest.mark.parametrize("language,width", [("en", 1440), ("ru", 390)])
def test_compute_section_links_match_home_and_restore_the_selected_pricing(
    driver: DriverFactory, language: str, width: int,
) -> None:
    prefix = "/ru" if language == "ru" else ""
    page = driver(
        initial_path=f"{prefix}/", stored_language=language, viewport=(width, 850),
        reduced_motion="reduce", load_interactive_visuals=False,
    )
    typography = """link => {
        const style = getComputedStyle(link);
        return {family: style.fontFamily, size: style.fontSize, weight: style.fontWeight,
                height: style.lineHeight, spacing: style.letterSpacing, color: style.color,
                transform: style.textTransform, offset: style.textUnderlineOffset};
    }"""
    home = page.locator('#complexity a.section-index').evaluate(typography)
    page.goto(f"{page.url.rstrip('/')}/products/compute/")
    page.evaluate("() => document.fonts.ready")
    links = page.locator(".compute a.section-index:visible")
    shared = ["network", "security", "resources", "selection"]

    def check_links(*branch: str) -> None:
        targets = [*shared, *branch, "download", "faq"]
        assert links.evaluate_all("els => els.map(el => el.hash)") == [f"#{key}" for key in targets]
        assert links.evaluate_all("els => els.every(el => document.getElementById(el.hash.slice(1)))")
        setup, *others = links.evaluate_all(f"els => els.map({typography})")
        # The setup panel keeps its light background in both themes.
        assert setup == {**home, "color": "rgb(103, 35, 59)"}
        assert all(style == home for style in others)
        titles = links.all_text_contents()
        assert len(titles) == len(targets)
        number = 0
        for target, title in zip(targets, titles):
            if target in branch:
                assert title and title[0].isalpha()
            else:
                number += 1
                assert title.startswith(f"{number:02} / ")
        label = page.locator("#download .section-index").bounding_box()
        heading = page.locator("#download-title").bounding_box()
        assert label["x"] + label["width"] / 2 == pytest.approx(heading["x"] + heading["width"] / 2, abs=1)

    check_links()
    first = links.first
    expect(first).to_have_css("text-decoration-line", "none")
    first.hover()
    expect(first).to_have_css("text-decoration-line", "underline")
    first.click()
    assert page.url.endswith("#network")
    for pool, sections in [("personal", ["calculator"]), ("organization", ["team", "office"])]:
        page.locator(f'[data-pick="{pool}"] .compute-room__scene').click()
        check_links(*sections, f"pricing-{pool}")
        page.locator("#pricing a.section-index").press("Enter")
        assert page.url.endswith(f"#pricing-{pool}")
        page.reload()
        expect(page.locator(f'[data-pick="{pool}"]')).to_have_attribute("aria-pressed", "true")
        expect(page.locator(f'[data-plans="{pool}"]')).to_be_visible()
        expect(page.locator("#pricing a.section-index")).to_be_in_viewport()
        header = page.locator(".tmc-header-shell").bounding_box()
        assert page.locator("#pricing").bounding_box()["y"] >= header["y"] + header["height"]


@pytest.mark.parametrize("section,steps", [("selection", 1), ("download", 2), ("faq", 4)])
def test_compute_reverse_tab_clears_header(driver: DriverFactory, section: str, steps: int) -> None:
    page = driver(
        initial_path=f"/ru/products/compute/#{section}", viewport=(667, 320),
        stored_language="ru", reduced_motion="reduce",
    )
    page.evaluate("() => document.fonts.ready")
    if section == "faq":
        page.locator("#faq summary").last.focus()
    else:
        page.keyboard.press("Tab")
    for _ in range(steps):
        page.keyboard.press("Shift+Tab")
    if section == "download":
        expect(page.locator('[data-pick="personal"]')).to_be_focused()
    page.wait_for_function("""() => {
        // A pool button is taller than the available space in landscape. Its label includes the arrow.
        const label = document.querySelector('.compute-room:focus .compute-room__label');
        const focus = (label || document.activeElement).getBoundingClientRect();
        return focus.top >= document.querySelector('.tmc-header-shell').getBoundingClientRect().bottom
            && focus.bottom <= innerHeight;
    }""")


def test_compute_download_focus_shows_the_entire_platform_card(driver: DriverFactory) -> None:
    page = driver(initial_path="/products/compute/#download", viewport=(1024, 540), reduced_motion="reduce")
    page.evaluate("() => document.fonts.ready")
    link = page.locator("#download a.section-index")
    link.evaluate("el => el.scrollIntoView({block: 'center', behavior: 'instant'})")
    link.press("Tab")
    first = page.locator(".compute-download__button").first
    expect(first).to_be_focused()
    expect(first).to_be_in_viewport(ratio=1)


def test_compute_pool_labels_stay_visible_with_keyboard_in_landscape(driver: DriverFactory) -> None:
    page = driver(
        initial_path="/ru/products/compute/#selection", stored_language="ru",
        viewport=(915, 412), reduced_motion="reduce",
    )
    page.evaluate("() => document.fonts.ready")
    page.locator("#selection .section-index").press("Tab")
    label = page.locator(".compute-room:focus .compute-room__label")
    expect(label).to_be_in_viewport(ratio=1)
    for key in ("Tab", "Shift+Tab"):
        page.keyboard.press(key)
        expect(label).to_be_in_viewport(ratio=1)
    page.keyboard.press("Enter")
    back = page.locator(".compute-dock:not([inert]) .compute-dock__return")
    back.press("Enter")
    expect(label).to_be_in_viewport(ratio=1)


@pytest.mark.parametrize("section, viewport, selector", [
    ("office", (1366, 768), "#office-hour"),
    ("office", (1280, 720), "#office-hour"),
    ("office", (412, 915), "#office-hour"),
    ("office", (390, 844), "#office-hour"),
    ("calculator", (720, 480), '[data-devices="12"]'),
])
def test_compute_branch_link_keeps_controls_above_switch(
    driver: DriverFactory, section: str, viewport: tuple[int, int], selector: str,
) -> None:
    page = driver(
        initial_path=f"/ru/products/compute/#{section}", stored_language="ru",
        viewport=viewport, reduced_motion="reduce",
    )
    page.evaluate("() => document.fonts.ready")
    dock = page.locator(".compute-dock")
    expect(dock).to_be_visible()
    control = page.locator(selector).bounding_box()
    assert control["y"] + control["height"] < dock.bounding_box()["y"]


def test_compute_branch_headings_clear_switch_in_landscape(driver: DriverFactory) -> None:
    page = driver(
        initial_path="/ru/products/compute/#selection", stored_language="ru",
        viewport=(667, 315), reduced_motion="reduce",
    )
    page.evaluate("() => document.fonts.ready")
    page.locator('[data-pick="personal"] .compute-room__arrow').click()
    for section in ("calculator", "team", "office"):
        if section != "calculator":
            page.evaluate("id => { location.hash = id }", section)
        expect(page.locator(f"#{section} a.section-index")).to_be_in_viewport()
        heading = page.locator(f"#{section} h2").bounding_box()
        assert heading["y"] + heading["height"] <= page.locator(".compute-dock").bounding_box()["y"]


def test_compute_pool_fragments_open_the_matching_sections(driver: DriverFactory) -> None:
    page = driver(initial_path="/products/compute/#pricing", reduced_motion="reduce")
    page.evaluate("() => document.fonts.ready")
    expect(page.locator("#selection")).to_be_in_viewport()
    expect(page.locator("#pricing")).to_be_hidden()
    page.evaluate("location.hash = 'download'")
    expect(page.locator("#download")).to_be_in_viewport()
    expect(page.locator('[data-pick][aria-pressed="true"]')).to_have_count(0)
    for section, pool in [("office", "organization"), ("download", "organization"), ("calculator", "personal")]:
        page.evaluate("id => { location.hash = id }", section)
        expect(page.locator(f"#{section}")).to_be_in_viewport()
        expect(page.locator(f'[data-pick="{pool}"]')).to_have_attribute("aria-pressed", "true")
        expect(page.locator(f'[data-plans="{pool}"]')).to_be_visible()
        expect(page.locator(".compute-wire__glow")).to_be_hidden()

    page.locator('[data-audience="organization"]').click()
    assert page.url.endswith("#team")
    page.evaluate("location.hash = 'office'")
    expect(page.locator("#office a.section-index")).to_be_in_viewport()
    page.locator('[data-audience="personal"]').click()
    assert page.url.endswith("#calculator")

    page.evaluate("location.hash = 'pricing-personal'")
    expect(page.locator("#pricing a.section-index")).to_be_in_viewport()
    page.locator('[data-audience="organization"]').click()
    assert page.url.endswith("#pricing-organization")
    page.reload()
    expect(page.locator('[data-plans="organization"]')).to_be_visible()


@pytest.mark.parametrize("width", [390, 1280])
def test_compute_room_pointer_target_follows_the_artwork(driver: DriverFactory, width: int) -> None:
    page = driver(initial_path="/products/compute/#selection", viewport=(width, 850), reduced_motion="reduce")
    rooms = page.locator(".compute-rooms")
    rooms.evaluate("""async rooms => {
        await document.fonts.ready;
        rooms.scrollIntoView({block: 'center', behavior: 'instant'});
        await Promise.all([...rooms.querySelectorAll('img')].map(img => img.decode()));
    }""")
    left, right = rooms.locator(".compute-room__scene").all()
    for scene, other, mirrored in [(left, right, False), (right, left, True)]:
        box = scene.bounding_box()

        def point(x: float, y: float) -> tuple[int, int]:
            return (round(box["x"] + (1 - x if mirrored else x) * box["width"]),
                    round(box["y"] + y * box["height"]))

        # The base projects past the wall. The same x must respond only on the base.
        page.mouse.move(*point(0.03, 0.83))
        expect(other).not_to_have_css("opacity", "1")
        for x, y in [(0.03, 0.5), (0.08, 0.1), (0.5, 0.02), (0.5, 0.99), (0.5, 1.02)]:
            page.mouse.click(*point(x, y))
            expect(other).to_have_css("opacity", "1")
            expect(rooms.locator("[data-pick]:hover")).to_have_count(0)
            expect(rooms.locator('[aria-pressed="true"]')).to_have_count(0)
        page.mouse.move(*point(0.06, 0.5))
        expect(other).not_to_have_css("opacity", "1")

    rooms.locator(".compute-room__arrow").first.hover()
    expect(right).to_have_css("opacity", "1")
    rooms.locator(".compute-room__arrow").first.click()
    expect(page.locator("#calculator")).to_be_visible()


def test_compute_room_hover_dims_the_other_half_without_moving_the_artwork(driver: DriverFactory) -> None:
    page = driver(initial_path="/products/compute/#selection", viewport=(1280, 850), reduced_motion="reduce")
    page.evaluate("() => document.fonts.ready")
    rooms = page.locator(".compute-rooms")
    left, right = rooms.locator(".compute-room__scene").all()

    page.locator("#selection-title").hover()
    for half in (left, right):
        expect(half).to_have_css("opacity", "1")
    bounds = left.bounding_box(), right.bounding_box()
    assert bounds[0]["x"] + bounds[0]["width"] >= bounds[1]["x"]
    for active, other in [(left, right), (right, left)]:
        active.hover()
        expect(active).to_have_css("opacity", "1")
        assert 0 < other.evaluate("el => Number(getComputedStyle(el).opacity)") < 1
        assert (left.bounding_box(), right.bounding_box()) == bounds
        expect(rooms.locator('[aria-pressed="true"]')).to_have_count(0)
        expect(page.locator("#pricing")).to_be_hidden()

    left.click()
    page.locator(".compute-dock__return").click()
    bounds = left.bounding_box(), right.bounding_box()
    wire = page.locator(".compute-wire__line")
    path = wire.get_attribute("d")
    right.hover()
    assert (left.bounding_box(), right.bounding_box()) == bounds
    expect(right).to_have_css("opacity", "1")
    expect(left).not_to_have_css("opacity", "1")
    expect(page.locator("#calculator")).to_be_visible()
    expect(page.locator("#team")).to_be_hidden()
    page.locator("#selection-title").hover()
    assert (left.bounding_box(), right.bounding_box()) == bounds
    expect(left).to_have_css("opacity", "1")
    expect(right).to_have_css("opacity", "1")
    assert wire.get_attribute("d") == path
    expect(rooms.locator('[data-pick="personal"]')).to_have_attribute("aria-pressed", "true")

    right.click()
    page.locator(".compute-dock__return").click()
    left.hover()
    expect(left).to_have_css("opacity", "1")
    expect(right).not_to_have_css("opacity", "1")
    page.locator("#selection-title").hover()
    expect(left).to_have_css("opacity", "1")
    expect(right).to_have_css("opacity", "1")
    assert wire.get_attribute("d") != path
    expect(rooms.locator('[data-pick="organization"]')).to_have_attribute("aria-pressed", "true")


def test_compute_arrow_completes_one_smooth_turn_even_if_scrolling_stops(driver: DriverFactory) -> None:
    page = driver(initial_path="/products/compute/#selection", viewport=(510, 820))
    # Sample the real CSS transition at equal intervals regardless of CI frame rate.
    angles = page.locator('[data-pick="organization"]').evaluate("""room => {
      const arrow = room.querySelector('.compute-room__arrow');
      room.click();
      const turn = arrow.getAnimations().find(a => a.transitionProperty === 'transform');
      turn.pause();
      const duration = turn.effect.getTiming().duration;
      return Array.from({length: 25}, (_, i) => {
        turn.currentTime = duration * i / 24;
        if (i === 8) window.dispatchEvent(new WheelEvent('wheel', {deltaY: 24}));
        const matrix = new DOMMatrixReadOnly(getComputedStyle(arrow).transform);
        return Math.atan2(matrix.b, matrix.a) * 180 / Math.PI;
      });
    }""")
    assert angles[0] == pytest.approx(0)
    assert angles[-1] == pytest.approx(90)
    assert all(0 < end - start < 12 for start, end in zip(angles, angles[1:]))
    expect(page.locator(".compute-wire__glow")).to_be_hidden()
    assert_compute_branch_outline(page, resting=True)


def assert_compute_branch_outline(page: Page, *, resting: bool = False) -> None:
    personal = page.locator('[data-plans="personal"]').is_visible()
    sections = ("calculator",) if personal else ("team", "office")
    rim = page.locator(".compute-branch__outline" if resting else ".compute-pulse__rim")
    frame = rim.bounding_box()
    assert frame and rim.evaluate("el => Number(getComputedStyle(el).opacity)") > 0.5
    expect(rim).to_have_css("border-bottom-style", "solid")
    expect(rim).to_have_css("pointer-events", "none")
    bottom = frame["y"] + frame["height"]
    for section in (*sections, "pricing"):
        box = page.locator(f"#{section}").bounding_box()
        assert box and frame["y"] <= box["y"] and box["y"] + box["height"] <= bottom
        assert frame["x"] <= box["x"] and box["x"] + box["width"] <= frame["x"] + frame["width"]
    assert bottom < page.locator("#download").bounding_box()["y"]
    if resting:
        wire = page.locator(".compute-wire__line")
        expect(wire).to_be_visible()
        expect(wire).to_have_css("opacity", "1")
        expect(wire).to_have_css("stroke", rim.evaluate("el => getComputedStyle(el).borderTopColor"))
        expect(wire).to_have_css("stroke-width", rim.evaluate("el => getComputedStyle(el).borderTopWidth"))
        start, end = wire.evaluate("""path => [0, path.getTotalLength()].map(length => {
          const point = path.getPointAtLength(length).matrixTransform(path.getScreenCTM());
          return [point.x, point.y];
        })""")
        # Scrolling can interrupt the fold while the arrow is still pulsing.
        arrow_button = page.locator('.compute-room[aria-pressed="true"] .compute-room__arrow')
        expect(arrow_button).to_have_css("scale", "none")
        arrow = arrow_button.bounding_box()
        assert start == pytest.approx([arrow["x"] + arrow["width"] / 2, arrow["y"] + arrow["height"]], abs=1)
        assert end == pytest.approx([frame["x"] + frame["width"] / 2, frame["y"]], abs=1)


def test_compute_branch_outline_tracks_pricing_after_scroll_and_resize(driver: DriverFactory) -> None:
    page = driver(initial_path="/ru/products/compute/#calculator", stored_language="ru", viewport=(1440, 900))
    page.evaluate("() => document.fonts.ready")
    page.locator('[data-period="yearly"]').click()
    page.locator(".compute-pricing__footer").scroll_into_view_if_needed()
    assert_compute_branch_outline(page, resting=True)
    page.set_viewport_size({"width": 390, "height": 844})
    page.locator(".compute-pricing__footer").scroll_into_view_if_needed()
    assert_compute_branch_outline(page, resting=True)


@pytest.mark.parametrize("pool,target", [("personal", "calculator"), ("organization", "team")])
def test_compute_choice_folds_the_current_pool_before_revealing_the_next(
    driver: DriverFactory, pool: str, target: str,
) -> None:
    page = driver(initial_path="/products/compute/#selection", viewport=(1280, 850))
    page.evaluate("() => document.fonts.ready")
    room = page.locator(f'[data-pick="{pool}"]')
    arrow = room.locator(".compute-room__arrow")
    room.hover()
    expect(arrow).to_have_css("transform", "none")
    expect(room).to_have_attribute("aria-pressed", "false")
    expect(page.locator(".compute-wire__glow")).to_be_hidden()
    expect(page.locator("#pricing")).to_be_hidden()

    page.clock.install(time=0)
    page.clock.pause_at(1000)
    room.press("Enter")
    expect(room).to_have_attribute("aria-pressed", "true")
    page.clock.run_for(110)
    expect(page.locator("#pricing")).to_be_hidden()
    page.clock.run_for(740)
    expect(page.locator(".compute-wire__glow")).to_be_visible()
    expect(page.locator(".compute-branch__outline")).to_have_css("opacity", "0")
    expect(page.locator(".compute-wire__line")).to_have_css("opacity", "0")
    destination = page.locator(f"#{target}")
    expect(page.locator("[data-unfolding]")).to_have_count(2 if pool == "personal" else 3)
    expect(page.locator("#download[data-unfolding]")).to_have_count(0)
    assert page.locator("[data-unfolding]").evaluate_all(
        "els => els.every(el => el.style.clipPath.startsWith('inset('))"
    )
    page.clock.run_for(120)
    assert_compute_branch_outline(page)
    page.clock.run_for(580)
    expect(page.locator(".compute-wire__glow")).to_be_hidden()
    assert_compute_branch_outline(page, resting=True)
    expect(destination).to_have_css("clip-path", "none")
    expect(destination).to_be_in_viewport()
    expect(arrow).to_have_css("transform", "matrix(0, 1, -1, 0, 0, 0)")
    # Late media and resize events must not pull the page back to #selection.
    position = page.evaluate("scrollY")
    page.evaluate("window.dispatchEvent(new Event('resize'))")
    page.clock.run_for(80)
    assert page.evaluate("scrollY") == position

    other = page.locator(f'[data-audience]:not([data-audience="{pool}"])')
    alternative = page.locator("#team" if pool == "personal" else "#calculator")
    wire = page.locator(".compute-wire__glow path").first
    rim = page.locator(".compute-pulse__rim")
    for button, outgoing, incoming in [(other, destination, alternative), (room, alternative, destination)]:
        if button is room:
            page.locator(".compute-dock__return").press("Enter")
        button.press("Enter")
        expect(button).to_have_attribute("aria-pressed", "true")
        page.clock.run_for(80)
        assert_compute_branch_outline(page)
        page.clock.run_for(80)
        expect(outgoing).to_be_visible()
        expect(incoming).to_be_hidden()
        expect(wire).to_be_visible()
        old_path = wire.get_attribute("d")
        height = rim.bounding_box()["height"]
        page.clock.run_for(150)
        assert 0 < rim.bounding_box()["height"] < height
        expect(page.locator(".compute-branch__outline")).to_have_css("opacity", "0")
        expect(page.locator("#selection")).to_be_in_viewport()
        expect(page.locator(".compute-dock")).to_be_hidden()

        page.clock.run_for(540)
        expect(outgoing).to_be_hidden()
        expect(incoming).to_be_visible()
        assert wire.get_attribute("d") != old_path
        height = rim.bounding_box()["height"]
        page.clock.run_for(160)
        assert rim.bounding_box()["height"] > height > 0
        page.clock.run_for(180)
        assert_compute_branch_outline(page)
        page.clock.run_for(270)
        expect(page.locator(".compute-wire__glow")).to_be_hidden()
        expect(page.locator("[data-unfolding]")).to_have_count(0)
        expect(incoming).to_be_in_viewport()
        assert_compute_branch_outline(page, resting=True)
        for panel in (outgoing, incoming):
            assert panel.evaluate("el => !el.style.clipPath")


@pytest.mark.parametrize("pool,target,width", [("personal", "calculator", 1280), ("organization", "team", 390)])
def test_compute_active_room_retraces_its_wire_without_folding_the_panel(
    driver: DriverFactory, pool: str, target: str, width: int,
) -> None:
    page = driver(initial_path="/products/compute/#selection", viewport=(width, 850))
    page.evaluate("() => document.fonts.ready")
    room = page.locator(f'[data-pick="{pool}"]')
    panel = page.locator(f"#{target}")
    wire = page.locator(".compute-wire__glow path").first
    rim = page.locator(".compute-pulse__rim")
    back = page.locator(".compute-dock__return")
    page.clock.install(time=0)
    page.clock.pause_at(1000)
    room.press("Enter")
    page.clock.run_for(1300)
    geometry = "el => [el.getPointAtLength(0).x, el.getTotalLength()]"
    path = wire.evaluate(geometry)
    position_choice_bottom(page, -20)
    expect(back).to_be_visible()
    back.press("Enter")
    start = page.evaluate("scrollY")
    room.press("Enter")
    assert page.evaluate("scrollY") == start
    page.clock.run_for(130)
    expect(wire).to_be_visible()
    assert_compute_branch_outline(page, resting=True)
    assert page.locator(".compute-wire__line").get_attribute("d") == wire.get_attribute("d")
    assert wire.evaluate(geometry) == pytest.approx(path, abs=0.5)
    assert 0 < wire.evaluate("el => Number(el.style.strokeDashoffset)") < 1
    expect(panel).to_have_css("clip-path", "none")
    page.clock.run_for(410)
    expect(rim).to_be_visible()
    assert rim.evaluate("el => Number(el.style.opacity)") > 0
    expect(panel).to_have_css("clip-path", "none")
    expect(room).to_have_attribute("aria-pressed", "true")
    page.clock.run_for(210)
    assert_compute_branch_outline(page)
    page.clock.run_for(290)
    expect(page.locator(".compute-pulse")).to_be_hidden()
    assert_compute_branch_outline(page, resting=True)
    expect(panel).to_be_in_viewport()

    # A new selection halfway through the highlight must fold a fully open panel.
    position_choice_bottom(page, -20)
    expect(back).to_be_visible()
    back.press("Enter")
    room.press("Enter")
    page.clock.run_for(160)
    page.locator(f'[data-pick]:not([data-pick="{pool}"])').press("Enter")
    page.clock.run_for(120)
    expect(panel).to_be_visible()
    assert panel.evaluate("el => el.style.clipPath.startsWith('inset(')")
    assert rim.evaluate("el => !el.style.clipPath")
    page.clock.run_for(1300)
    expect(panel).to_be_hidden()
    expect(page.locator(".compute-pulse")).to_be_hidden()


def test_compute_keyboard_focus_clears_dock_as_it_appears(driver: DriverFactory) -> None:
    page = driver(initial_path="/products/compute/#calculator", viewport=(360, 640), reduced_motion="reduce")
    page.locator("#calculator a.section-index").focus()
    for _ in range(5):
        page.keyboard.press("Tab")
    expect(page.locator('[data-period="monthly"]')).to_be_focused()
    page.wait_for_function("""() => document.activeElement.getBoundingClientRect().bottom
        <= document.querySelector('.compute-dock').getBoundingClientRect().top""")


def test_compute_dock_leaves_contact_link_clear_and_returns_to_room(driver: DriverFactory) -> None:
    page = driver(initial_path="/products/compute/#pricing-organization", reduced_motion="reduce")
    page.evaluate("() => document.fonts.ready")
    dock = page.locator(".compute-dock")
    contact = page.locator(".compute-plan__action")
    # A user scroll stops automatic realignment to #pricing-organization on resize.
    page.mouse.wheel(0, -1)
    for width in (1366, 1201, 1101, 1025, 1024, 961, 861, 860, 820, 768, 761, 760, 641, 561):
        page.set_viewport_size({"width": width, "height": 768})
        # Check the point where the link passes the dock, regardless of the pricing section's height.
        contact.evaluate("""link => {
            const dock = document.querySelector('.compute-dock').getBoundingClientRect();
            window.scrollBy({top: link.getBoundingClientRect().top - dock.top, behavior: 'instant'});
        }""")
        expect(dock).to_have_css("opacity", "1")
        box = dock.bounding_box()
        link = contact.bounding_box()
        assert link["y"] <= box["y"] + box["height"] / 2 <= link["y"] + link["height"]
        assert link["x"] > box["x"] + box["width"]
    dock.locator(".compute-dock__return").click()
    page.evaluate("window.dispatchEvent(new Event('load'))")
    expect(page.locator('[data-pick="organization"]')).to_be_in_viewport()
    expect(dock).to_be_hidden()


def test_compute_interrupted_pool_switch_keeps_pricing_in_place(driver: DriverFactory) -> None:
    page = driver(initial_path="/products/compute/#pricing-organization", viewport=(1366, 768))
    page.evaluate("() => document.fonts.ready")
    controls = page.locator("[data-pricing-controls]")
    before = controls.bounding_box()["y"]
    expect(page.locator(".compute-dock")).to_be_visible()
    page.evaluate("""() => {
        document.querySelector('[data-audience="personal"]').click();
        window.dispatchEvent(new WheelEvent('wheel', { deltaY: 6 }));
    }""")
    expect(page.locator('[data-plans="personal"]')).to_be_visible()
    assert controls.bounding_box()["y"] == pytest.approx(before, abs=1)


def test_compute_dock_reverses_an_unfinished_fold_in_place(driver: DriverFactory) -> None:
    page = driver(initial_path="/products/compute/#office", viewport=(390, 844))
    page.evaluate("() => document.fonts.ready")
    page.locator("#office-hour").press("End")
    personal = page.locator('[data-audience="personal"]')
    organization = page.locator('[data-audience="organization"]')
    calculator = page.locator("#calculator")
    office = page.locator("#office")
    rim = page.locator(".compute-pulse__rim")
    page.clock.install(time=0)
    page.clock.pause_at(1000)

    personal.press("Enter")
    page.clock.run_for(125)
    expect(office).to_be_in_viewport()
    expect(calculator).to_be_hidden()
    height = rim.bounding_box()["height"]
    organization.press("Enter")
    assert rim.bounding_box()["height"] == pytest.approx(height, abs=0.001)
    page.clock.run_for(60)
    assert rim.bounding_box()["height"] > height > 0
    expect(calculator).to_be_hidden()

    personal.press("Enter")
    page.clock.run_for(330)
    expect(calculator).to_be_in_viewport()
    expect(office).to_be_hidden()
    height = rim.bounding_box()["height"]
    organization.press("Enter")
    page.clock.run_for(40)
    assert 0 < rim.bounding_box()["height"] < height
    page.clock.run_for(700)
    expect(office).to_be_in_viewport()
    expect(page.locator("#office-hour")).to_have_value("23")
    expect(page.locator(".compute-pulse")).to_be_hidden()
    expect(page.locator("[data-unfolding], [data-opening]")).to_have_count(0)
