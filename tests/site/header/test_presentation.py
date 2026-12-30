"""Check the pixels presented on macOS, downstream of Chromium's compositor trace."""

from __future__ import annotations

import json
import math
import os
import shutil
import struct
import subprocess
import sys
import time
from collections.abc import Iterator
from contextlib import closing, contextmanager
from itertools import chain
from pathlib import Path
from queue import Queue
from threading import Thread

import pytest
from PIL import Image, ImageChops
from playwright.sync_api import Browser, Page

SIZE = (1296, 66)
Frame = tuple[float, Image.Image]
# Inside the calibrated strip, excluding the eye and the outer panel borders.
CONTROLS = {
    "TMC": (83, 14, 184, 52),
    "menu": (678, 17, 1052, 50),
    "theme": (1146, 14, 1207, 52),
    "login": (1250, 21, 1275, 46),
}


def _edges(frame: Image.Image) -> list[Image.Image]:
    # Local contrast survives changes in the tint behind a control. Compare
    # diagonal neighbours so both vertical and horizontal strokes contribute.
    green = frame.getchannel("G")
    return [
        ImageChops.difference(green.crop((x, y, r - 2, b - 2)), green.crop((x + 2, y + 2, r, b)))
        for x, y, r, b in CONTROLS.values()
    ]


@contextmanager
def _frames(capture: subprocess.Popen) -> Iterator[Iterator[Frame]]:
    # Drain the stream even during Playwright calls and pytest reporting.
    # A blocked pipe would lose the next calibration frame.
    pending: Queue[Frame | None] = Queue(maxsize=64)

    def read() -> None:
        size = 4 * SIZE[0] * SIZE[1]
        try:
            while timestamp := capture.stdout.read(8):
                pixels = capture.stdout.read(size)
                if len(pixels) != size:
                    break  # The process may stop mid-frame at teardown.
                frame = Image.frombytes("RGB", SIZE, pixels, "raw", "BGRX")
                pending.put((struct.unpack("d", timestamp)[0], frame))
        finally:
            pending.put(None)

    def samples() -> Iterator[Frame]:
        while (frame := pending.get(timeout=5)) is not None:
            yield frame
        raise RuntimeError("Display capture stopped. Check screen recording and window visibility.")

    reader = Thread(target=read, daemon=True)
    reader.start()
    try:
        yield samples()
    finally:
        if capture.poll() is None:
            capture.terminate()
        capture.wait(timeout=5)
        reader.join(timeout=2)


def _measure(reference: Frame, frames: Iterator[Frame], output: Path) -> tuple[int, float | None]:
    """Stop at the first complete dropout. Only an uninterrupted 12 s run can pass."""
    start, previous = reference
    masks = [edge.point(lambda value: 255 if value >= 90 else 0) for edge in _edges(previous)]
    counts = [mask.histogram()[255] for mask in masks]
    if min(counts) < 60:
        raise RuntimeError(f"Cannot calibrate the four header controls: {counts}")

    missing = None
    visible = 0
    for count, (timestamp, frame) in enumerate(frames, 1):
        # Fraction of the reference edges retaining at least half the
        # calibration threshold. Test every frame, including isolated losses.
        scores = [
            1 - sum(edge.histogram(mask=mask)[:45]) / total
            for edge, mask, total in zip(_edges(frame), masks, counts)
        ]
        if min(scores) >= 0.7:
            visible += 1
            if missing is not None:
                previous.save(output / "before.png")
                missing[1].save(output / "missing.png")
                frame.save(output / "after.png")
                return count, missing[0] - start
            previous = frame
        elif previous is not None and max(scores) < 0.33:
            # Both sharp and blurred text show through between TMC and the
            # menu. A blank whole-tab frame lacks this contrast.
            low, high = frame.crop((210, 10, 602, 55)).getchannel("G").getextrema()
            if high - low > 60:
                missing = missing or (timestamp, frame)
            else:
                previous = missing = None
        else:
            previous = missing = None
        if timestamp - start >= 12:
            if count < 600 or visible < count / 2 or missing is not None:
                raise RuntimeError(f"Incomplete capture: {visible}/{count} visible frames")
            return count, None
    raise RuntimeError("Display capture ended early")


def _prepare(page: Page, base_url: str) -> None:
    page.route("**/*", lambda route: (
        route.continue_() if route.request.url.startswith(base_url + "/") else route.abort()
    ))
    page.goto(base_url + "/products/compute/")
    page.bring_to_front()
    page.evaluate("document.fonts.ready")
    # The static poster is enough to reproduce the dropout. Pause it for
    # calibration, then move only this background in the compositor.
    page.evaluate("""() => {
        scrollTo({top: 275 / devicePixelRatio, behavior: 'instant'});
        window.motion = document.querySelector('.compute-hero__planet').animate(
            [{translate: '-50px 0'}, {translate: '50px 0'}],
            {duration: 840, direction: 'alternate', iterations: Infinity}
        );
        window.motion.pause();
        window.motion.currentTime = 420;
        return window.motion.ready.then(() => true);
    }""")
    # Allow Chrome's opening animation to settle before checking the display.
    page.wait_for_timeout(800)
    page.keyboard.press("Escape")
    crop = page.evaluate("""() => {
        const h = document.querySelector('.tmc-header-shell').getBoundingClientRect();
        const g = window.motion.effect.target.getBoundingClientRect();
        if (!(g.top < h.bottom && g.bottom > h.top && g.left < h.right && g.right > h.left))
            throw Error("Globe does not overlap the header");
        const d = devicePixelRatio;
        return [h.x*d + (outerWidth - innerWidth*d)/2, outerHeight + (h.y - innerHeight)*d,
                h.width*d, h.height*d, d*100].map(Math.round);
    }""")
    if crop != [130, 100, 1296, 67, 90] or len(page.context.pages) != 1:
        raise RuntimeError(f"Unexpected Chrome geometry or extra tab: {crop}")


def _streams(binary: Path, pid: int) -> Iterator[Iterator[Frame]]:
    # macOS stopped a long-running display stream during trial 382. Renew it
    # only at predetermined boundaries. Never retry an interrupted trial.
    while True:
        with (
            subprocess.Popen([binary, str(pid)], stdout=subprocess.PIPE) as capture,
            _frames(capture) as frames,
        ):
            next(frames)  # Wait for the first complete frame before resetting the poster.
            for _ in range(100):
                yield frames


@pytest.fixture(scope="module")
def display(browser: Browser, base_url: str, tmp_path_factory: pytest.TempPathFactory):
    """Use one isolated Chrome window for a series of independent motion trials."""
    tmp_path = tmp_path_factory.mktemp("header-display")
    binary = tmp_path / "capture"
    subprocess.run([
        "swiftc", "-parse-as-library", "-O", Path(__file__).with_name("capture_header.swift"),
        "-o", binary,
    ], check=True)
    profile = tmp_path / "profile"
    prefs = profile / "Default" / "Preferences"
    prefs.parent.mkdir(parents=True)
    prefs.write_text(json.dumps({
        "partition": {"default_zoom_level": {"x": math.log(0.9, 1.2)}},
        "intl": {"accept_languages": "en-US,en"},
        "translate": {"enabled": False},
    }))
    # Chrome's automation banner changes the screen coordinates of the crop.
    context = browser.browser_type.launch_persistent_context(
        profile, channel="chrome", headless=False, no_viewport=True, java_script_enabled=False,
        color_scheme="light", ignore_default_args=True,
        args=[
            "--window-position=1180,25", "--window-size=1571,1295", "--disable-frame-rate-limit",
            "--remote-debugging-pipe", "--no-first-run", "--no-default-browser-check",
            "--disable-search-engine-choice-screen", "--use-mock-keychain",
            f"--user-data-dir={profile}", "about:blank",
        ],
    )
    try:
        cdp = context.browser.new_browser_cdp_session()
        if cdp.send("SystemInfo.getInfo")["gpu"]["featureStatus"]["gpu_compositing"] != "enabled":
            raise RuntimeError("This reproduction requires GPU compositing")
        processes = cdp.send("SystemInfo.getProcessInfo")["processInfo"]
        pid = next(p["id"] for p in processes if p["type"] == "browser")
        page = context.pages[0]
        _prepare(page, base_url)
        with closing(_streams(binary, pid)) as streams:
            yield page, streams
    finally:
        context.close()
        shutil.rmtree(profile)


@pytest.fixture(params=range(1, int(os.environ.get("TMC_HEADER_TRIALS", "1")) + 1))
def presentation(display, tmp_path: Path) -> tuple[int, float | None]:
    """Reset the motion and get a new still reference before every trial."""
    page, streams = display
    frames = next(streams)
    reset = time.monotonic()
    page.evaluate("motion.pause(); motion.currentTime = 0")
    page.wait_for_timeout(100)
    start = time.monotonic()
    page.evaluate("motion.play()")
    # ScreenCaptureKit and time.monotonic use the same host clock on macOS.
    # Discard queued frames from the previous run, never from the new motion.
    reference = None
    for timestamp, frame in frames:
        if timestamp >= start:
            break
        if timestamp >= reset:
            reference = frame
    if reference is None:
        raise RuntimeError("No fresh reference frame after resetting the globe")
    result = _measure((start, reference), chain([(timestamp, frame)], frames), tmp_path)
    if not page.evaluate("motion.playState === 'running' && motion.currentTime > 0"):
        raise RuntimeError("Globe animation stalled during sampling")
    return result


@pytest.mark.skipif(
    sys.platform != "darwin" or os.getenv("TMC_TEST_HEADER_DISPLAY") != "1",
    reason="Opt in with TMC_TEST_HEADER_DISPLAY=1 on a Mac with a visible Chrome window",
)
def test_header_stays_visible_on_display(presentation: tuple[int, float | None], tmp_path: Path) -> None:
    """Keep the entire sticky header visible while content moves behind it.

    The DOM and window capture can stay intact during the reported single-frame
    flash. Require all four controls to disappear and recover on the display.
    """
    frames, missing = presentation
    assert missing is None, (
        f"TMC, menu, theme and login disappeared together at {missing:.3f}s "
        f"({frames} frames sampled). See before.png, missing.png and after.png in {tmp_path}"
    )
