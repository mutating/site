"""Derive the pool picker's pointer target from the room artwork's alpha channel."""

import re
from itertools import groupby
from pathlib import Path

from PIL import Image


SITE = Path(__file__).resolve().parents[1]
# The WebP has faint background noise up to alpha 15 outside the room.
MIN_ALPHA = 16


def hit_path(alpha: Image.Image) -> str:
    # Coalesce identical scanlines. Each run of visible pixels becomes one
    # rectangle in the same SVG path, including separate runs along the rim.
    mask = alpha.point(lambda value: int(value >= MIN_ALPHA)).tobytes()
    rows = (mask[i:i + alpha.width] for i in range(0, len(mask), alpha.width))
    path = []
    y = 0
    for row, group in groupby(rows):
        height = len(list(group))
        for run in re.finditer(b"\x01+", row):
            x, end = run.span()
            path.append(f"M{x} {y}H{end}v{height}H{x}Z")
        y += height
    return "".join(path)


if __name__ == "__main__":
    with Image.open(SITE / "themes/mutating/static/compute-rooms.webp") as image:
        alpha = image.getchannel("A")
        middle = image.width // 2
        (SITE / "data/compute/rooms.yaml").write_text(
            "# Generated from compute-rooms.webp by site/scripts/generate_room_hit_area.py\n"
            f"width: {image.width}\nheight: {image.height}\n"
            "paths:\n"
            f"  personal: {hit_path(alpha.crop((0, 0, middle, image.height)))}\n"
            f"  organization: {hit_path(alpha.crop((middle, 0, image.width, image.height)))}\n",
            encoding="utf-8",
        )
