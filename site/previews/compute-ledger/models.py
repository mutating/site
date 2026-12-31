"""Blender / Cycles miniatures for the personal pool calculator."""
import os
from pathlib import Path
import sys
from math import sin

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "compute-desk"))
import studios as s  # noqa: E402
from studios import (  # noqa: E402
    a, g, rounded, ball, face, pad, rod, coin, sweep, begin, rotate, move,
    mould, milk, sand, biscuit_rose, tea, copper, brass, terra, ink, chocolate,
    rose, petal, rosewood, tube_glass, neon, led,
)

# The same clay, lights, glass and original vector emblem as the desks.
berry = g.biscuit("Raspberry clay", (0.895, 0.04, 0.216))
sorbet = g.biscuit("Watermelon", (0.98, 0.097, 0.244))
size = int(os.getenv("TILE", "320"))


def sign(x, y, z, diameter, material=neon):
    # Model in the actual local panel plane, before tilting the screen.
    points = [(x + u * diameter / 15.5, y, z + v * diameter / 15.5) for u, v in g.mark]
    return g.mesh("Compute Agent", material, points, [tuple(range(len(points)))])


def screen(x, y, z, width, height, radius, symbol=0, on=True):
    rounded(chocolate, x, y + 0.013, z, width + 0.064, height + 0.064, 0.051, radius + 0.025)
    glass = s.phosphor(0, 0, 0, symbol or height * 0.72) if on else tube_glass
    rounded(glass, x, y, z, width, height, 0.055, radius)
    if on:
        sign(x, y - 0.031, z, symbol or height * 0.63)
        g.glow(x, y - 0.13, z, 1.45, 0.17)


def crt(on=True):
    # Slightly tapered shell, low plinth and a recessed speaker, like the tree.
    pad(tea, 0, 0, 0.08, 1.41, 1.04, 0.15, 0.215, 0.061)
    pad(sand, 0, 0, 0.318, 1.666, 1.182, 0.495, 0.222, 0.147)
    mould(milk, "soft", 0, -0.548, 1.159, 1.769, 1.382, 1.161, 0.197, 0.882)
    screen(0, -0.584, 1.168, 1.376, 1.008, 0.251, 0.626, on)
    s.vents(-0.362, -0.593, 0.301, 3, 0.132, 0.229)
    face(chocolate, 0.466, -0.585, 0.308, 0.105, 0.073)
    face(led if on else rosewood, 0.466, -0.623, 0.308, 0.058)


def laptop():
    pad(biscuit_rose, 0, -0.068, 0.108, 2.414, 1.376, 0.16, 0.174, 0.07)
    pad(milk, 0, -0.068, 0.189, 2.408, 1.368, 0.123, 0.162, 0.053)
    pad(tea, 0, -0.009, 0.249, 2.1, 0.781, 0.057, 0.085, 0.024)
    for row in range(3):
        for i in range(9):
            pad(milk, (i - 4) * 0.225, row * 0.236 - 0.203, 0.288, 0.193, 0.186, 0.071, 0.036, 0.024)
    pad(sand, 0, -0.552, 0.249, 0.685, 0.22, 0.017, 0.036, 0.007)
    part = begin()
    rounded(sand, 0, 0.518, 1.023, 2.374, 1.659, 0.18, 0.173, 0.075)
    screen(0, 0.415, 1.024, 2.085, 1.357, 0.126, 0.828)
    rotate(part, (0, 0.518, 0.222), -13, "X")


def phone():
    part = begin()
    rounded(sand, 0, 0, 1.061, 1.20, 2.08, 0.262, 0.219, 0.082)
    screen(0, -0.143, 1.06, 1.002, 1.879, 0.159, 0.686)
    rounded(chocolate, 0, -0.18, 1.945, 0.33, 0.137, 0.031, 0.059, 0.01)
    face(brass, 0, -0.203, 1.931, 0.037)
    rounded(terra, 0.591, 0, 1.32, 0.051, 0.378, 0.118, 0.018)
    rotate(part, (0, 0, 1.061), -12, "X")
    rotate(part, (0, 0, 1.061), 8, "Y")


def monitor():
    pad(sand, 0, 0, 0.095, 1.438, 0.754, 0.182, 0.218, 0.079)
    rounded(biscuit_rose, 0, 0.124, 0.512, 0.336, 0.863, 0.211, 0.149, 0.096)
    mould(milk, "wide", 0, -0.236, 1.224, 2.436, 1.417, 0.427, 0.164, 0.911)
    screen(0, -0.271, 1.236, 2.061, 1.096, 0.244, 0.701)
    face(led, 0, -0.249, 0.605, 0.036)


def tv():
    for k in (-1, 1):
        rod(rosewood, (k * 0.856, -0.181, 0.079), (k * 0.674, 0, 0.428), 0.088)
        rod(rosewood, (k * 0.856, 0.33, 0.079), (k * 0.674, 0, 0.428), 0.088)
    mould(sand, "soft", 0, -0.337, 0.979, 2.362, 1.518, 0.919, 0.176, 0.854)
    screen(-0.175, -0.374, 0.984, 1.614, 1.167, 0.244, 0.723)
    s.dial(0.848, -0.359, 1.332, 0.128)
    s.dial(0.848, -0.359, 0.956, 0.122, s.cherry)
    s.vents(0.841, -0.341, 0.604, 3, 0.117, 0.18)


def mini():
    pad(tea, 0, 0, 0.146, 1.896, 1.53, 0.205, 0.278, 0.085)
    pad(sand, 0, 0, 0.583, 2.086, 1.711, 0.937, 0.346, 0.172)
    s.vents(-0.481, -0.855, 0.52, 4, 0.154, 0.286)
    face(chocolate, 0.583, -0.857, 0.531, 0.127, 0.06)
    face(led, 0.583, -0.894, 0.531, 0.077)
    i = begin()
    sign(0, 0, 0, 1.0, berry)
    rotate(i, (0, 0, 0), -90, "X")
    move(i, 0, 0, 1.055)


def keycap():
    pad(rosewood, 0, 0, 0.125, 1.992, 1.992, 0.216, 0.326, 0.076)
    pad(petal, 0, 0, 0.18, 1.947, 1.947, 0.241, 0.334, 0.069)
    # A gently tapered key with a shallow dish.
    outline = s.outline("soft", 2, 2)
    rings = [(0.225, 0.962), (0.278, 0.982), (0.394, 0.938), (0.771, 0.849),
             (0.85, 0.797), (0.89, 0.729), (0.877, 0.617), (0.852, 0.394), (0.846, 0.14)]
    s.loft("Keycap", milk, [[(x * f, y * f, z) for x, y in outline] for z, f in rings])
    pad(berry, 0, -0.493, 0.886, 0.376, 0.078, 0.019, 0.039, 0.008)


def cpu():
    for i in range(-2, 3):
        for k in (-1, 1):
            offset = i * 0.315
            pad(copper, offset, k * 0.944, 0.22, 0.145, 0.485, 0.141, 0.063, 0.047)
            pad(copper, k * 0.944, offset, 0.22, 0.485, 0.145, 0.141, 0.063, 0.047)
    pad(biscuit_rose, 0, 0, 0.254, 1.906, 1.906, 0.38, 0.25, 0.106)
    pad(milk, 0, 0, 0.43, 1.841, 1.841, 0.262, 0.237, 0.094)
    pad(chocolate, 0, 0, 0.584, 1.394, 1.394, 0.109, 0.192, 0.038)
    pad(tube_glass, 0, 0, 0.627, 1.31, 1.31, 0.091, 0.163, 0.029)
    for x in (-0.261, 0.261):
        for y in (-0.261, 0.261):
            pad(neon, x, y, 0.699, 0.431, 0.431, 0.047, 0.081, 0.021)
            g.glow(x, y, 0.763, 0.54, 0.144)


def rack():
    rounded(rosewood, 0, 0.06, 0.466, 4.352, 0.851, 0.598, 0.211, 0.119)
    rounded(sand, 0, -0.091, 0.492, 4.322, 0.839, 0.481, 0.216, 0.111)
    rounded(milk, 0, -0.302, 0.506, 4.19, 0.738, 0.131, 0.171, 0.059)
    rounded(chocolate, -1.323, -0.381, 0.496, 0.94, 0.33, 0.064, 0.155, 0.029)
    rounded(led, -1.323, -0.425, 0.496, 0.798, 0.208, 0.063, 0.097, 0.028)
    rounded(g.peachlight, -1.323, -0.463, 0.498, 0.707, 0.083, 0.012, 0.039, 0.005)
    g.glow(-1.321, -0.483, 0.495, 2.97, 0.174)
    for i in range(7):
        rounded(ink, -0.288 + 0.19 * i, -0.371, 0.496, 0.085, 0.335, 0.027, 0.04, 0.011)
    for x in (1.377, 1.691):
        face(rosewood, x, -0.388, 0.495, 0.104, 0.059)
        face(copper, x, -0.426, 0.495, 0.068)


def lamp():
    # A small rose glass bulb in a warm ceramic socket.
    s.turn(sand, 0, 0, 0, [(0.026,0.523),(0.046,0.673),(0.124,0.712),(0.186,0.667),
                            (0.243,0.512),(0.298,0.497),(0.396,0.448)])
    for z in (0.368, 0.49, 0.612):
        coin(copper, 0, 0, z, 0.4 - z * 0.045, 0.134, bevel=0.044)
    glass = g.glaze("Blown glass", (1, 0.247, 0.392), 0.215, 0.072, 0.366)
    shader = glass.node_tree.nodes["Principled BSDF"]
    shader.inputs["Transmission Weight"].default_value = 0.24
    shader.inputs["Alpha"].default_value = 0.39
    s.turn(glass, 0, 0, 0, [(0.579, 0.314),(0.821,0.398),(1,0.612),(1.206,0.769),
                             (1.484,0.815),(1.776,0.785),(2.003,0.651),(2.194,0.423),
                             (2.288,0.206),(2.315,0.034)])
    for k in (-1, 1):
        rod(copper, (k * 0.155, 0.018, 0.453), (k * 0.262, 0.022, 1.246), 0.029)
    wire = g.mat("Tungsten", (1, 0.42, 0.196), False, 0.28, 6.3)
    sweep(wire, [(-0.262, 0, 1.2), (-0.451, 0, 1.61), (-0.377, 0, 1.783),
                  (-0.169, 0, 1.568), (0, 0, 1.793), (0.169, 0, 1.568),
                  (0.377, 0, 1.783), (0.451, 0, 1.61), (0.262, 0, 1.2)], 0.044)
    g.glow(0, -0.094, 1.514, 8.4, 0.24)


def badge():
    # A rounded, dimensional casting of the original Compute contour.
    loops = [(0.32, 0.83), (0.299, 0.921), (0.228, 0.983), (0.122, 1),
             (-0.122, 1),(-0.211,0.97),(-0.292,0.918),(-0.337,0.845)]
    points = [(x / 8, z / 8) for x, z in g.mark]
    s.loft("Compute", sorbet, [[(k * x, y, k * z) for x,z in points] for y,k in loops])


def shoot(count):
    # The bud positions follow the same two rows and six columns at all sizes.
    # Start from the centre and grow towards both ends as devices join.
    pairs = (8, 4, 0, 2, 6, 10)
    stem = [(x, 0.2, 0.077 * sin(x * 1.49)) for x in (-4.735, -3, -1, 1, 3, 4.735)]
    sweep(sand, [(*p, 1 - abs(p[0]) * 0.104) for p in stem], 0.136)
    sweep(neon, [(x, 0.067 + 0.011 * abs(x), z) for x, _, z in stem], 0.028)
    for k in (-1, 1):
        ball(sand, 4.73 * k, 0.139, 0.055 * k, 0.103, 0.089, 0.083)
    for i, rank in enumerate(pairs):
        x = 2 * i - 5
        direction = 1 if x > 0 else -1
        z = 0.077 * sin(x * 1.49)
        for j, up in enumerate((1, -1)):
            enabled = rank + j < count
            sign_x = direction if up == 1 else -direction
            sign_x = direction if abs(x) == 5 else sign_x
            root = (x - sign_x * 0.263, 0.125, z)
            base = (x - sign_x * 0.34, -0.053, z + up * 0.37)
            tip = (x + sign_x * (0.615 + 0.119 * (i % 3)), 0, up * (1.744 - 0.09 * ((i + j) % 3)))
            sweep(biscuit_rose, [root, (x - sign_x * 0.414, 0.035, z + up * 0.22), base], 0.067)
            if enabled:
                g.leaf(base, tip, 0.54, [rose, sorbet, petal][(i*2+j)%3], sign_x * 0.34, up * 0.047)
                ball(led, *base, 0.101, 0.092, 0.097)
                g.glow(base[0], -0.27, base[2] + up * 0.09, 1.944, 0.121)
            else:
                ball(sand, *base, 0.125, 0.113, 0.165)


# name, builder, physical width, height of centre, camera yaw and elevation
studies = [
    ("desktop", crt, 2.49, 0.925, 22, 13),
    ("laptop", laptop, 3.048, 0.912, 19, 20),
    ("phone", phone, 2.45, 1.066, 20, 14),
    ("monitor", monitor, 2.939, 0.979, 21, 14),
    ("tv", tv, 2.912, 0.887, 19, 13),
    ("mini", mini, 2.913, 0.54, 24, 28),
    ("key", keycap, 2.24, 0.414, 0, 64),
    ("chip", cpu, 2.714, 0.422, -5, 66),
    ("server", rack, 4.458, 0.489, 0, 9),
    ("lamp", lamp, 2.624, 1.153, 0, 10),
    ("mark", badge, 2.373, -0.021, 13, 10),
]

if __name__ == "__main__":
    names = set(g.args)
    for count in (2, 7, 12):
        name = f"branch-{count}"
        if not names or name in names:
            a.capture(name, lambda: shoot(count), 12.21, (0, 0, 0), 0, 4, size * 4, round(size * 1.32))
    for name, model, w, z, angle, pitch in studies:
        if not names or name in names:
            ratio = 4 if name == "server" else 1
            a.capture(name, model, w, (0, 0, z), angle, pitch, size * (2 if ratio == 4 else 1), size // (2 if ratio == 4 else 1))
