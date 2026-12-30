"""Second collection: twenty different constructions of the same work/idle scene."""

from math import sin, cos, pi, sqrt
from pathlib import Path
import sys
import os

sys.path.insert(0, str(Path(__file__).resolve().parent))
import render as g  # noqa: E402
from render import (  # noqa: E402
    a,
    mesh,
    power,
    pad,
    rounded,
    ball,
    coin,
    tube,
    rod,
    sweep,
    face,
    begin,
    move,
    rotate,
    milk,
    sand,
    tea,
    rose,
    petal,
    mulberry,
    biscuit_rose,
    rosewood,
    terra,
    espresso,
    red,
    copper,
    brass,
    chocolate,
    ink,
    tube_glass,
    led,
    neon,
    code,
    creamlight,
    lilaclight,
    glow,
    acrylic,
    claret,
    dusk,
)

# The wrists and shoulders of the original seated model set the desk height.
top = 1.418
salmon = g.biscuit("Salmon", (0.916, 0.325, 0.253))
pink_clay = g.biscuit("Light rhubarb", (0.985, 0.509, 0.55))
cherry = g.glaze("Hot pink enamel", (0.783, 0.012, 0.093), 0.274)
N = 96


def loft(name, mat, rings):
    """Join equal-length contour loops. The first and last rings close the volume."""
    k = len(rings[0])
    polys = []
    for j in range(len(rings) - 1):
        for i in range(k):
            p = j * k + i
            q = j * k + (i + 1) % k
            polys.append((p, q, q + k, p + k))
    polys.extend(
        (tuple(reversed(range(k))), tuple(range((len(rings) - 1) * k, len(rings) * k)))
    )
    return mesh(name, mat, [v for row in rings for v in row], polys)


def turn(mat, x, y, z, spec, flutes=0, depth=0.022):
    # Wheel-thrown feet, vase necks and scalloped columns.
    return loft(
        "Wheel thrown",
        mat,
        [
            [
                (
                    x
                    + (radius + depth * cos(flutes * t) if flutes else radius) * cos(t),
                    y
                    + (radius + depth * cos(flutes * t) if flutes else radius) * sin(t),
                    z + dz,
                )
                for t in angles
            ]
            for dz, radius in spec
        ],
    )


angles = [2 * pi * i / N for i in range(N)]


def outline(kind, w, h):
    points = []
    for t in angles:
        u, v = cos(t), sin(t)
        bx, bz = power(u, 0.43), power(v, 0.43)
        if kind == "circle":
            x, z = u, v
        elif kind == "pebble":
            x, z = power(u, 0.583) * (1 - 0.151 * v), power(v, 0.597) + 0.121 * u
        elif kind == "arch":
            x, z = (u, v) if v >= 0 else (power(u, 0.269), power(v, 0.269))
        elif kind == "flower":
            r = 0.885 + 0.119 * cos(7 * (t - pi / 2))
            x, z = u * r, v * r
        elif kind == "lozenge":
            x, z = power(u, 0.79), power(v, 0.79)
        elif kind == "wide":
            x, z = power(u, 0.354), power(v, 0.602)
        elif kind == "bell":
            x, z = bx * (0.84 - 0.168 * bz), bz
        elif kind == "roof":
            x, z = power(u, 0.29), power(v, 0.313)
            if v >= 0:
                z = z * (1 - 0.544 * (abs(x) ** 1.37))
        elif kind == "chamfer":
            r = 1 / max(0.999 * abs(u), 0.999 * abs(v), 0.666 * (abs(u) + abs(v)))
            x, z = u * r, v * r
        elif kind == "wave":
            x, z = power(u, 0.68), power(v, 0.54)
            if v > 0:
                z *= 0.867 + 0.156 * cos(pi * x * 2.44)
        elif kind == "squircle":
            x, z = power(u, 0.62), power(v, 0.62)
        elif kind == "trapeze":
            x, z = bx * (0.888 + 0.129 * bz), bz
        elif kind == "soft":
            x, z = bx, bz
        else:
            raise ValueError(kind)
        points.append((x * w / 2, z * h / 2))
    return points


def mould(mat, kind, x, y, z, w, h, d, b=0.068, taper=1):
    """A continuous rounded shell with a custom outline and recessed back."""
    path = outline(kind, w, h)
    slope = min(0.68, max(0.04, taper * 0.51))
    b = min(b, d * 0.48, w * 0.244, h * 0.244)
    rings = []
    for dy, t, bevel in [
        (d, taper * 0.86, 1),
        (d - 0.4 * b, taper, 0.34),
        (d - b, taper, 0),
        (d * 0.54, 1 - (1 - taper) * slope, 0),
        (b, 1, 0),
        (0.49 * b, 1, 0.111),
        (0.165 * b, 1, 0.46),
        (0.018 * b, 1, 0.863),
        (0, 1, 1.16),
        (0, 0.3, 0),
    ]:
        rings.append(
            [
                (
                    x + xx * (t - 2 * bevel * b / w),
                    y + dy,
                    z + zz * (t - 2 * bevel * b / h),
                )
                for xx, zz in path
            ]
        )
    item = loft(kind, mat, rings)
    if kind == "chamfer":
        a.smooth(item, 0.026)
    return item


def slab(mat, x, y, z, w, d, h, style=0):
    # Plan view of the table: bean, clover, rounded triangle, ellipse, scallop, racetrack.
    ring = []
    for t in angles:
        u, v = cos(t), sin(t)
        if style == 0:
            u, v = power(u, 0.65), power(v, 0.655) + 0.164 * cos(u * pi)
        elif style == 1:
            r = 1 - 0.103 * cos(4 * t)
            u, v = r * power(u, 0.7), r * power(v, 0.7)
        elif style == 2:
            u, v = u * (0.995 - 0.25 * v), v
        elif style == 4:
            r = 1 + 0.069 * cos(9 * t)
            u, v = r * power(u, 0.7), r * power(v, 0.7)
        elif style == 5:
            u, v = power(u, 0.395), power(v, 0.52)
        ring.append((u * w * 0.5, v * d * 0.5))
    rings = []
    for dz, k in [
        (0, 0.74),
        (0, 0.93),
        (0.05, 0.959),
        (0.2, 0.987),
        (0.4, 1),
        (0.6, 1),
        (0.84, 0.987),
        (0.95, 0.966),
        (1, 0.935),
        (1, 0.48),
    ]:
        rings.append(
            [
                (x + xx * k, y + yy * (1 - (1 - k) * 1.47), z - h * (1 - dz))
                for xx, yy in ring
            ]
        )
    loft("Contoured top", mat, rings)


def dial(x, y, z, r=0.108, mat=chocolate):
    face(rosewood, x, y, z, 1.094 * r, 0.032)
    face(mat, x, y - 0.031, z, r, 0.087)
    face(copper, x, y - 0.078, z, 0.52 * r, 0.015)


def vents(x, y, z, count=3, space=0.11, h=0.199, mat=ink, vertical=True):
    for j in range(count):
        delta = (j - (count - 1) * 0.5) * space
        rounded(
            mat,
            x + (delta if vertical else 0),
            y - 0.004,
            z + (0 if vertical else delta),
            0.047 if vertical else h,
            h if vertical else 0.046,
            0.024,
            0.023,
            0.01,
        )


g.emitter.inputs["Color"].default_value = (1.856, 0.0001, 0.41, 1)


def phosphor(x, y, z, size):
    """Pink phosphor fades into the glass around the original SVG."""
    material = tube_glass.copy()
    nodes = material.node_tree.nodes
    link = material.node_tree.links.new
    tex = nodes.new("ShaderNodeTexCoord")
    dist = nodes.new("ShaderNodeVectorMath")
    dist.operation = "DISTANCE"
    dist.inputs[1].default_value = (x, y, z)
    link(tex.outputs["Object"], dist.inputs[0])
    falloff = nodes.new("ShaderNodeMapRange")
    falloff.interpolation_type = "SMOOTHERSTEP"
    falloff.inputs["From Min"].default_value = size * 0.022
    falloff.inputs["From Max"].default_value = size * 0.837
    falloff.inputs["To Min"].default_value = 0.571
    falloff.inputs["To Max"].default_value = 0
    link(dist.outputs["Value"], falloff.inputs["Value"])
    p = nodes["Principled BSDF"]
    p.inputs["Emission Color"].default_value = (1, 0.0004, 0.215, 1)
    link(falloff.outputs[0], p.inputs["Emission Strength"])
    return material


def glass(idle, x, y, z, w, h, shape="soft", edge=chocolate, tilt=0):
    """The luminous face always stays inside the bezel. One source SVG at every angle."""
    mould(edge, shape, x, y + 0.019, z, w + 0.072, h + 0.072, 0.076, 0.026)
    cy = z - (0.056 * h if shape in ("arch", "egg") else 0)
    size = min(h * 0.606, w * 0.547)
    glass_mat = phosphor(x, y, cy, size) if idle else tube_glass
    mould(glass_mat, shape, x, y, z, w, h, 0.094, 0.052)
    if idle is None:
        # The interactive version paints its text and logo on the glass at runtime.
        return
    if idle:
        # Compensate both yaw and elevation for the sign, then check against the SVG.
        g.glyph(x, y - 0.017, cy, size, tilt)
    else:
        rows = [
            (0.177, 0.134, 0.182),
            (0.232, 0.129),
            (0.128, 0.162, 0.183),
            (0.138, 0.216),
            (0.13, 0.114, 0.12),
            (0.21, 0.205),
        ]
        scale = 0.91 if shape in ("circle", "arch", "lozenge") else 1
        for j, row in enumerate(rows):
            xx = x - w * (0.342 - (j % 3) * 0.045) * scale
            line = cy + h * (0.29 - j * 0.117) * scale
            for k, d in enumerate(row):
                width = d * w * scale
                rounded(
                    [code, creamlight, lilaclight, code, creamlight][(j * 3 + k) % 5],
                    xx + width / 2,
                    y - 0.014,
                    line,
                    width,
                    0.049 * min(h, 1.21),
                    0.02,
                    0.025,
                    0.009,
                )
                xx += width + 0.027 * w
        glow(x, y - 0.25, z, 1.37, 0.189)


def dome_foot(x, y, z, h, mat):
    turn(
        mat,
        x,
        y,
        z,
        [
            (0, 0.533),
            (0.04 * h, 0.598),
            (0.14 * h, 0.592),
            (0.23 * h, 0.531),
            (0.31 * h, 0.314),
            (0.433 * h, 0.204),
            (0.7 * h, 0.154),
            (0.885 * h, 0.199),
            (h, 0.299),
        ],
    )


def terminal(idle, n):
    """Each terminal has a different enclosing silhouette and load-bearing structure."""
    s = 1 if angle < 0 else -1
    k = begin()
    if n == 21:
        # Orb on a flared pedestal. The circular glass is seated in concentric ceramic rings.
        dome_foot(0, 0.934, top, 0.546, sand)
        z = 2.686
        ball(sand, 0, 1.166, z, 1.04, 0.894, 0.914)
        mould(milk, "circle", 0, 0.222, z, 1.811, 1.766, 0.644, 0.162, 0.911)
        glass(idle, 0, 0.184, z, 1.394, 1.394, "circle")
        for dx in [-0.121, 0, 0.121]:
            face(rosewood, dx, 0.194, z - 0.788, 0.025)
    elif n == 22:
        z = 2.438
        mould(sand, "arch", 0, 0.332, z, 1.762, 2.062, 1.068, 0.132, 0.928)
        mould(tea, "arch", 0, 0.281, z + 0.159, 1.521, 1.692, 0.181, 0.077)
        glass(idle, 0, 0.264, z + 0.157, 1.347, 1.498, "arch")
        pad(rosewood, 0, 0.878, top + 0.061, 1.875, 1.186, 0.145, 0.228, 0.063)
        vents(0, 0.327, 1.733, 5, 0.097, 0.169)
        for x in (-0.588, 0.588):
            dial(x, 0.309, 1.739, 0.105)
    elif n == 23:
        pad(sand, 0, 0.837, 1.494, 1.363, 0.753, 0.139, 0.296, 0.061)
        rounded(biscuit_rose, 0, 1.036, 1.899, 0.367, 0.833, 0.204, 0.142, 0.098)
        rounded(copper, 0, 0.903, 1.735, 0.203, 0.088, 0.065, 0.041)
        mould(milk, "wide", 0, 0.651, 2.627, 2.827, 1.373, 0.428, 0.169, 0.914)
        glass(idle, 0, 0.609, 2.657, 2.519, 1.081, "wide")
        face(cherry, 0, 0.625, 2.027, 0.044, 0.03)
        # A separate mini computer under the display.
        pad(sand, s * 0.913, 0.714, 1.651, 0.684, 0.657, 0.461, 0.159, 0.109)
        vents(s * 0.902, 0.384, 1.649)
    elif n == 24:
        for side in (-1, 1):
            for yy in (0.596, 1.192):
                rod(
                    rosewood,
                    (side * 0.988, yy, top + 0.017),
                    (side * 0.826, yy, 1.853),
                    0.094,
                )
        mould(tea, "soft", 0, 0.427, 2.482, 2.436, 1.542, 1.055, 0.172, 0.817)
        mould(sand, "soft", 0, 0.284, 2.482, 2.369, 1.522, 0.382, 0.134)
        glass(idle, -s * 0.21, 0.247, 2.471, 1.506, 1.153, "squircle")
        dial(s * 0.826, 0.269, 2.812, 0.192)
        dial(s * 0.826, 0.269, 2.392, 0.124, terra)
        vents(s * 0.83, 0.276, 2.088, 4, 0.078, 0.161)
    elif n == 25:
        turn(
            sand,
            0,
            0.876,
            top,
            [
                (0, 0.502),
                (0.063, 0.522),
                (0.145, 0.445),
                (0.211, 0.21),
                (0.572, 0.123),
                (0.69, 0.259),
            ],
        )
        mould(rose, "flower", 0, 0.518, 2.733, 2.437, 2.148, 0.699, 0.135, 0.764)
        mould(pink_clay, "flower", 0, 0.367, 2.733, 2.424, 2.127, 0.396, 0.132)
        mould(milk, "circle", 0, 0.304, 2.733, 1.78, 1.62, 0.259, 0.121)
        glass(idle, 0, 0.283, 2.733, 1.442, 1.211, "squircle")
        for side in (-1, 1):
            g.leaf(
                (0, 0.627, 1.604),
                (side * 0.725, 0.634, 1.928),
                0.195,
                rose,
                0.27 * side,
                0.106,
            )
    else:
        other_terminal(n, idle, s)
    rotate(k, (0, 0.85, 2.288), -angle * g.screen_turn)


def bridge(mat, center, y0, y1, half, foot, top_z, thick):
    # A continuous, bent strip, with two legs instead of detached blocks.
    t = thick * 0.5
    rr = min(0.396, half * 0.418)
    path = [(center - half + t, foot), (center - half + t, top_z - t - rr)]
    path += [
        (center - half + t + rr * (1 - cos(q)), top_z - t - rr + rr * sin(q))
        for q in [pi * j / 24 for j in range(1, 13)]
    ]
    path += [
        (center + half - t - rr * (1 - cos(q)), top_z - t - rr + rr * sin(q))
        for q in [pi * j / 24 for j in range(12, -1, -1)]
    ]
    path.append((center + half - t, foot))
    rings = []
    for i, (x, z) in enumerate(path):
        dx = path[min(i + 1, len(path) - 1)][0] - path[max(0, i - 1)][0]
        dz = path[min(i + 1, len(path) - 1)][1] - path[max(0, i - 1)][1]
        length = sqrt(dx * dx + dz * dz)
        rings.append(
            [
                (x + h * dz / length, y, z - h * dx / length)
                for h, y in [(-t, y0), (-t, y1), (t, y1), (t, y0)]
            ]
        )
    a.smooth(loft("Bent frame", mat, rings), min(t * 0.635, (y1 - y0) * 0.364))


def cabinet(x, y, w, d, h, case, front, rows=2):
    gap = 0.069
    pad(case, x, y, h / 2, w, d, h, 0.223, 0.103)
    for j in range(rows):
        z = (j + 0.5) * h / rows
        rounded(front, x, y - d / 2, z, w - 0.117, h / rows - gap, 0.079, 0.114, 0.039)
        rounded(
            rosewood,
            x,
            y - d / 2 - 0.044,
            z + 0.029,
            w * 0.36,
            0.092,
            0.058,
            0.046,
            0.027,
        )


def pin_legs(mat, rx, ry, style=0):
    for s in (-1, 1):
        for k in (-1, 1):
            x, y = s * rx, 0.528 + ry * k
            if style == 0:
                coin(mat, x, y, 0.65, 0.172, 1.298, bevel=0.069)
            elif style == 1:
                rod(
                    mat,
                    (x * 1.071, y + 0.071 * k, 0.004),
                    (x * 0.868, y - 0.086 * k, 1.312),
                    0.114,
                )
            elif style == 2:
                turn(
                    mat,
                    x,
                    y,
                    0,
                    [
                        (0, 0.191),
                        (0.077, 0.188),
                        (0.252, 0.134),
                        (0.816, 0.122),
                        (1.091, 0.179),
                        (1.294, 0.26),
                    ],
                )


def table(style):
    s = 1 if angle < 0 else -1
    if style == 0:
        slab(salmon, 0, 0.531, top, 4.674, 2.353, 0.257, 3)
        turn(
            sand,
            0,
            0.763,
            0,
            [
                (0, 0.846),
                (0.055, 0.908),
                (0.15, 0.893),
                (0.247, 0.772),
                (0.334, 0.546),
                (0.598, 0.405),
                (1.046, 0.405),
                (1.197, 0.653),
            ],
            20,
        )
    elif style == 1:
        bridge(sand, 0, -0.311, 1.391, 2.124, 0, top, 0.315)
        pad(milk, 0, 0.51, top - 0.066, 4.326, 1.966, 0.143, 0.39, 0.066)
        for k in (-1, 1):
            for j in range(3):
                face(rosewood, k * 1.966, -0.318, 0.376 + j * 0.134, 0.032, 0.019)
    elif style == 2:
        slab(sand, 0, 0.447, top, 4.82, 2.402, 0.194, 0)
        for j in (-1, 1):
            for k in (-1, 1):
                x = 1.583 * j
                rod(
                    terra,
                    (x, 0.447 - 0.622 * k, 0.058),
                    (x, 0.447 + 0.597 * k, 1.264),
                    0.091,
                )
                ball(copper, x + 0.08 * j, 0.447, 0.646, 0.066, 0.072, 0.067)
            pad(rosewood, 1.583 * j, 0.451, 0.062, 0.314, 1.628, 0.116, 0.108)
    elif style == 3:
        pad(biscuit_rose, 0, 0.546, 1.304, 4.532, 2.032, 0.228, 0.481, 0.097)
        pin_legs(tea, 1.765, 0.639, 1)
        for k in (-1, 1):
            pad(sand, k * 1.347, 0.423, 1.016, 1.032, 1.616, 0.389, 0.225, 0.103)
            face(rosewood, k * 1.347, -0.391, 1.024, 0.074, 0.04)
    elif style == 4:
        slab(petal, 0, 0.493, top, 4.416, 2.22, 0.251, 1)
        for k in (-1, 1):
            sweep(
                tea,
                [
                    (k * 1.659, 0.53, 0.054, 1.1),
                    (k * 1.302, 0.53, 0.643, 0.84),
                    (k * 1.656, 0.53, 1.281),
                ],
                0.245,
            )
            pad(tea, k * 1.681, 0.53, 0.089, 0.706, 1.405, 0.181, 0.324, 0.08)
            sweep(
                tea,
                [
                    (k * 1.412, 0.53, 0.435, 0.747),
                    (k * 1.239, 0.381, 0.844),
                    (k * 1.014, 0.177, 1.232, 0.8),
                ],
                0.108,
            )
            g.leaf(
                (k * 1.39, 0.373, 0.623),
                (k * 1.953, -0.048, 0.788),
                0.139,
                rose,
                -k * 0.248,
                0.113,
            )
    else:
        other_table(style, s)


def keypad(style):
    def panel(x, y, w, d, theta, cols, outline):
        start = begin()
        if n == 31:
            pad(
                biscuit_rose,
                x,
                y + 0.056,
                1.536,
                w + 0.089,
                d + 0.068,
                0.069,
                0.123,
                0.034,
            )
            y += 0.056
        elif outline:
            slab(
                tea if n == 28 else sand,
                x,
                y,
                1.554 if n == 28 else 1.52,
                w * 1.11,
                d * 1.25,
                0.113,
                5,
            )
        else:
            pad(sand, x, y, 1.473, w, d, 0.111, 0.139, 0.045)
        pitch = (w - 0.114) / cols
        for j in range(3):
            sizes = [1, cols - 2, 1] if j == 0 else [1] * cols
            start_x = x - w * 0.5 + 0.057
            for units in sizes:
                width = units * pitch
                xp = start_x + width * 0.5
                yp = y + (j - 1) * (d - 0.097) / 3
                if style == 1 and j:
                    coin(
                        milk,
                        xp,
                        yp,
                        1.553,
                        min(pitch * 0.46, 0.094),
                        0.097,
                        bevel=0.029,
                    )
                else:
                    pad(
                        milk,
                        xp,
                        yp,
                        1.593 if n == 31 else 1.586 if n == 28 else 1.55,
                        width - 0.016,
                        (d - 0.127) / 3 - 0.012,
                        0.101,
                        0.054,
                        0.043,
                    )
                start_x += width
        rotate(start, (x, y, 1.48), theta)

    if style == 2:
        for k in (-1, 1):
            panel(k * 0.438, -0.016, 0.807, 0.639, k * 13, 4, False)
    else:
        panel(
            0,
            -0.033,
            1.69 if style == 1 else 1.516,
            0.685,
            0,
            7 if style == 1 else 6,
            style == 3,
        )
    if n not in (28, 31):
        ball(sand, 1.064, -0.028, 1.48, 0.105, 0.172, 0.075)


def orbit(mat, x, y, z, rx, rz, d, lo=0, hi=2 * pi):
    tube(
        mat,
        [
            (
                x + rx * cos(lo + (hi - lo) * j / 64),
                y,
                z + rz * sin(lo + (hi - lo) * j / 64),
            )
            for j in range(65)
        ],
        d,
    )


def chair(idle, style, cushion, frame):
    start = begin()
    cy = -1.497 if idle else -1.15
    y = cy - 0.493
    if style in (0, 4, 7):
        turn(
            frame,
            0,
            cy,
            0,
            [
                (0, 0.452),
                (0.043, 0.534),
                (0.111, 0.489),
                (0.169, 0.269),
                (0.272, 0.127),
                (0.622, 0.115),
                (0.749, 0.363),
            ],
        )
    elif style in (1, 3, 6):
        for k in (-1, 1):
            for s in (-1, 1):
                rod(
                    frame,
                    (0.439 * k, cy + s * 0.399, 0.006),
                    (0.339 * k, cy + 0.292 * s, 0.794),
                    0.071,
                )
    elif style == 5:
        for k in (-1, 1):
            x = k * 0.407
            sweep(
                frame,
                [
                    (x, cy - 0.427, 0.07),
                    (x, cy + 0.188, 0.07),
                    (x, cy + 0.377, 0.161),
                    (x, cy + 0.386, 0.649),
                    (x, cy + 0.197, 0.746),
                    (x, cy - 0.374, 0.747),
                ],
                0.077,
            )
            ball(frame, x, cy - 0.427, 0.073, 0.075, 0.074, 0.075)
    else:
        coin(frame, 0, cy, 0.496, 0.076, 0.599)
        for j in range(5):
            t = j * 2 * pi / 5
            dx, dy = 0.507 * cos(t), 0.507 * sin(t)
            ball(frame, dx, cy + dy, 0.093, 0.101, 0.101, 0.095)
            rod(rosewood, (0, cy, 0.259), (dx, cy + dy, 0.173), 0.049)
    if style in (0, 2, 4, 7):
        coin(cushion, 0, cy, 0.828, 0.596, 0.269, bevel=0.122)
    else:
        pad(cushion, 0, cy, 0.831, 1.176, 1.029, 0.261, 0.324, 0.126)
    if style == 0:
        # Half-shell that rises continuously behind the sitter.
        rings = []
        for r, z in [
            (0.481, 0.766),
            (0.561, 0.759),
            (0.664, 0.904),
            (0.681, 1.396),
            (0.632, 1.478),
            (0.552, 1.388),
            (0.531, 0.926),
        ]:
            rings.append(
                [
                    (
                        r * cos(t),
                        cy + r * sin(t),
                        z - max(0, z - 0.899) * (0.5 + 0.499 * sin(t)),
                    )
                    for t in angles
                ]
            )
        loft("Swivel cup", frame, rings)
    elif style == 1:
        for k in (-1, 1):
            rod(frame, (k * 0.37, y, 0.838), (k * 0.37, y, 1.432), 0.065)
        mould(cushion, "arch", 0, y - 0.135, 1.465, 1.046, 0.809, 0.235, 0.105)
        rounded(frame, 0, y - 0.15, 1.405, 0.463, 0.123, 0.038, 0.061, 0.015)
    elif style == 2:
        for k in (-1, 1):
            rod(frame, (k * 0.357, y + 0.024, 0.832), (k * 0.357, y, 1.564), 0.059)
        for j in range(2):
            rounded(
                cushion,
                0,
                y - 0.051,
                1.224 + 0.314 * j,
                1.335,
                0.238,
                0.222,
                0.119,
                0.089,
            )
    elif style == 3:
        rod(frame, (0, y, 0.837), (0, y, 1.399), 0.096)
        mould(cushion, "trapeze", 0, y - 0.171, 1.414, 1.226, 0.821, 0.288, 0.115)
        for k in [-1, 0, 1]:
            face(frame, k * 0.268, y - 0.175, 1.416, 0.042, 0.027)
    elif style == 4:
        for k in (-1, 0, 1):
            pivot = begin()
            ball(cushion if not k else frame, 0.338 * k, y, 1.334, 0.319, 0.126, 0.489)
            rotate(pivot, (0.31 * k, y, 1.25), k * 29, "Y")
    elif style == 5:
        sweep(
            frame,
            [
                (-0.523, y, 0.827),
                (-0.521, y, 1.397),
                (0, y, 1.669),
                (0.521, y, 1.397),
                (0.523, y, 0.827),
            ],
            0.091,
        )
        rounded(cushion, 0, y - 0.044, 1.381, 1.133, 0.309, 0.221, 0.149, 0.105)
    elif style == 6:
        for i in range(-2, 3):
            rounded(
                frame,
                0.224 * i,
                y,
                1.264,
                0.124,
                0.933 - 0.071 * i * i,
                0.144,
                0.061,
                0.055,
            )
        rounded(cushion, 0, y, 1.644, 1.203, 0.222, 0.228, 0.111, 0.099)
    elif style == 9:
        rod(frame, (0, y, 0.821), (0, y, 1.344), 0.139)
        mould(cushion, "chamfer", 0, y - 0.179, 1.364, 1.196, 0.874, 0.361, 0.122)
        for x in (-0.239, 0.239):
            rounded(frame, x, y - 0.194, 1.402, 0.101, 0.44, 0.067, 0.051, 0.033)
    elif style == 10:
        rod(frame, (0, y, 0.812), (0, y, 1.341), 0.138)
        mould(cushion, "wave", 0, y - 0.153, 1.399, 1.238, 0.936, 0.291, 0.117)
        for dx in (-1, 1):
            ball(cushion, dx * 0.522, cy - 0.125, 1.099, 0.199, 0.436, 0.248)
    elif style == 11:
        for dx in (-1, 1):
            rod(frame, (dx * 0.42, y, 0.739), (dx * 0.31, y, 1.736), 0.069)
            sweep(
                frame,
                [
                    (dx * 0.556, cy - 0.39, 0.924),
                    (dx * 0.591, cy - 0.356, 1.174),
                    (dx * 0.59, cy + 0.175, 1.143),
                    (dx * 0.55, cy + 0.221, 0.919),
                ],
                0.059,
            )
        for j in range(3):
            rounded(
                cushion,
                0,
                y - 0.033,
                1.112 + 0.296 * j,
                1.214 - 0.127 * j,
                0.339,
                0.254,
                0.167,
                0.113,
            )
    elif style == 12:
        rod(rosewood, (0, y, 0.839), (0, y, 1.433), 0.093)
        mould(cushion, "soft", 0, y - 0.141, 1.384, 1.156, 0.883, 0.312, 0.142)
    elif style == 7:
        rod(frame, (0, y, 0.815), (0, y, 1.336), 0.087)
        mould(cushion, "circle", 0, y - 0.167, 1.397, 1.041, 0.946, 0.254, 0.111)
    else:
        for k in (-1, 1):
            rod(frame, (k * 0.336, y, 0.833), (k * 0.451, y, 1.555), 0.074)
        mould(cushion, "lozenge", 0, y - 0.146, 1.402, 1.221, 0.695, 0.289, 0.106)
    if idle:
        rotate(start, (0, cy, 0), -angle * 0.63)


def greenery(kind, s):
    i = begin()
    pot = milk if kind % 2 else biscuit_rose
    if kind == 0:
        turn(
            pot,
            0,
            0,
            0,
            [
                (0, 0.163),
                (0.083, 0.231),
                (0.227, 0.253),
                (0.381, 0.179),
                (0.423, 0.173),
            ],
        )
    elif kind == 1:
        pad(petal, 0, 0, 0.193, 0.663, 0.47, 0.388, 0.214, 0.09)
    elif kind == 2:
        turn(
            pot,
            0,
            0,
            0,
            [(0, 0.161), (0.13, 0.129), (0.27, 0.201), (0.389, 0.254)],
            12,
            0.018,
        )
    elif kind == 3:
        ball(pot, 0, 0, 0.219, 0.282, 0.282, 0.239)
        coin(pot, 0, 0, 0.099, 0.233, 0.199, bevel=0.063)
    else:
        turn(
            terra, 0, 0, 0, [(0, 0.202), (0.312, 0.261), (0.325, 0.291), (0.403, 0.295)]
        )
    coin(rosewood, 0, 0, 0.394, 0.177, 0.032, bevel=0.014)
    stems = [
        [(0.493, 0.886), (-0.298, 0.758), (0.252, 1.264)],
        [(-0.388, 1.02), (0.482, 0.981), (0.329, 0.587), (-0.173, 1.34)],
        [(0, 1.149), (-0.377, 0.797), (0.404, 0.722), (-0.345, 1.039), (0.354, 1.063)],
        [(0.502, 0.71), (0.294, 1.208), (-0.403, 1.06), (0.522, 1.392)],
        [
            (-0.364, 0.903),
            (0.47, 0.717),
            (-0.286, 0.546),
            (0.499, 1.074),
            (0.105, 1.201),
        ],
    ]
    for j, (dx, z) in enumerate(stems[kind]):
        x = dx * s * (0.46 if n == 34 and dx < 0 else 1.099)
        y = sin(j * 2.39) * 0.15
        start = (x * 0.177, y, z * 0.753 + 0.067)
        sweep(
            red, [(0, 0, 0.366), (x * 0.132, y * 0.6, 0.34 + z * 0.254), start], 0.024
        )
        g.leaf(
            start,
            (x, y - 0.125, z),
            0.166 if kind != 1 else 0.177,
            [rose, petal, red, rose, petal][j],
            s * (-1) ** j * 0.31,
            0.099,
        )
    rotate(i, (0, 0, 0), -angle)
    px, py, scale = {
        21: (1.782, 0.552, 0.884),
        23: (1.967, 0.506, 0.804),
        24: (1.887, 0.546, 0.834),
        27: (1.97, 0.78, 0.786),
        29: (1.892, 0.542, 0.859),
        28: (1.89, 0.545, 0.86),
        30: (1.974, 0.423, 0.847),
        31: (1.759, 0.611, 0.886),
        32: (1.863, 0.583, 0.763),
        33: (1.944, 0.531, 0.822),
        34: (2.031, 0.057, 0.788),
        35: (1.981, 0.454, 0.83),
        36: (1.948, 0.596, 0.818),
        37: (1.972, 0.567, 0.781),
        38: (2.004, 0.539, 0.802),
        39: (1.976, 0.353, 0.688),
        40: (1.696, 0.263, 0.77),
    }.get(n, (1.765, 0.446, 0.93))
    move(i, s * px, py, 1.963 if n == 31 else top, scale)


def foundation(n, idle):
    k = 4 if idle else 1
    if n in [21, 22, 23, 24, 25]:
        # Round glass, architectural windows, slit, vintage grille and leaves.
        g.apron(idle, {21: 7, 22: 13, 23: 6, 24: 9, 25: 2}[n])
    else:
        platform(n, idle, k)


def other_table(style, s):
    if style == 5:
        # Bookcase at one end and short bent plywood at the other end.
        pad(sand, 0, 0.518, top - 0.099, 4.629, 1.989, 0.198, 0.345, 0.095)
        cabinet(-s * 1.434, 0.53, 0.996, 1.562, 1.261, tea, biscuit_rose, 3)
        x = s * 1.514
        for level in [0.078, 0.634, 1.207]:
            pad(biscuit_rose, x, 0.452, level, 1.065, 1.54, 0.147, 0.134, 0.063)
        for dx in [-0.432, 0.432]:
            pad(sand, x + dx, 0.461, 0.665, 0.154, 1.515, 1.189, 0.071, 0.063)
        i = begin()
        a.volumes(-0.284, 0, 0)
        move(i, x, -0.062, 0.715, 0.726)
        a.volumes(x, 0.12, 0.163, 2, True)
    elif style == 6:
        slab(pink_clay, 0, 0.494, top, 4.761, 2.23, 0.23, 5)
        for k in (-1, 1):
            x = 1.655 * k
            # Cantilever in bent birch.
            sweep(
                sand,
                [
                    (x, -0.302, 0.122),
                    (x, 0.826, 0.122),
                    (x, 1.16, 0.295),
                    (x, 1.17, 1.027),
                    (x, 0.81, 1.178),
                    (x, -0.244, 1.178),
                ],
                0.121,
            )
            for y in (-0.299, 0.797):
                ball(sand, x, y, 0.122, 0.121, 0.121, 0.123)
    elif style == 7:
        pad(sand, 0, 0.51, 1.343, 4.702, 2.209, 0.156, 0.3, 0.075)
        for k in (-1, 1):
            x = k * 1.633
            pad(tea, x, 0.538, 1.209, 0.606, 1.971, 0.22, 0.236, 0.094)
            for j in (-1, 1):
                rod(
                    tea,
                    (x, 0.559 + 0.823 * j, 0.013),
                    (x, 0.549 + 0.27 * j, 1.248),
                    0.13,
                )
            rod(copper, (x, 0.028, 0.544), (x, 1.061, 0.544), 0.078)
    elif style == 8:
        # Separate processor under the desk, including fan, power button and drive.
        pad(sand, 0, 0.499, top - 0.118, 4.529, 2.089, 0.236, 0.425, 0.093)
        x = s * 1.54
        pad(biscuit_rose, x, 0.427, 0.624, 0.971, 1.491, 1.221, 0.249, 0.097)
        mould(tea, "soft", x, -0.398, 0.642, 0.848, 1.12, 0.359, 0.095)
        face(chocolate, x, -0.401, 0.48, 0.285, 0.046)
        face(rosewood, x, -0.43, 0.48, 0.242, 0.064)
        for j in range(8):
            c = begin()
            ball(terra, x, -0.475, 0.635, 0.044, 0.036, 0.069)
            rotate(c, (x, -0.47, 0.48), 45 * j, "Y")
        face(copper, x, -0.474, 0.48, 0.094, 0.033)
        vents(x, -0.398, 0.888, 2, 0.093, 0.463, ink, False)
        face(led, x + s * 0.306, -0.403, 0.943, 0.042, 0.03)
        cabinet(-x, 0.518, 1.035, 1.562, 1.243, biscuit_rose, sand)
    elif style == 9:
        slab(sand, 0, 0.473, top, 4.871, 2.28, 0.28, 4)
        for side in (-1, 1):
            x = side * 1.498
            turn(
                petal,
                x,
                0.56,
                0,
                [
                    (0, 0.477),
                    (0.043, 0.551),
                    (0.149, 0.526),
                    (0.451, 0.261),
                    (0.625, 0.236),
                    (1.027, 0.306),
                    (1.128, 0.554),
                    (1.183, 0.519),
                ],
                11,
            )
    else:
        special_table(style, s)


def other_terminal(n, idle, s):
    if n == 26:
        # Classic compact terminal with a floppy slot and a deep, stepped-in back.
        mould(sand, "bell", 0, 0.387, 2.474, 2.309, 2.115, 1.248, 0.181, 0.776)
        pad(tea, 0, 0.875, 1.469, 2.099, 1.175, 0.102, 0.248, 0.051)
        mould(biscuit_rose, "soft", 0, 0.324, 2.728, 1.671, 1.354, 0.363, 0.113)
        glass(idle, 0, 0.293, 2.743, 1.456, 1.155, "soft")
        vents(-s * 0.589, 0.377, 1.816, 3, 0.126, 0.232)
        rounded(ink, s * 0.316, 0.378, 1.861, 0.829, 0.079, 0.037, 0.041, 0.017)
        dial(s * 0.778, 0.355, 1.704, 0.076)
        face(cherry, s * 0.582, 0.365, 1.692, 0.036, 0.017)
    elif n == 27:
        # Capsule pivoting in a continuous U-shaped yoke.
        dome_foot(0, 0.935, top, 0.51, tea)
        z = 2.69
        sweep(
            sand,
            [
                (-1.288, 0.844, z + 0.158),
                (-1.267, 0.844, 2.228),
                (-1.024, 0.844, 1.968),
                (0, 0.844, 1.797),
                (1.024, 0.844, 1.968),
                (1.267, 0.844, 2.228),
                (1.288, 0.844, z + 0.158),
            ],
            0.101,
        )
        for side in (-1, 1):
            rod(copper, (side * 1.036, 0.854, z), (side * 1.381, 0.854, z), 0.103)
            ball(rosewood, side * 1.33, 0.854, z, 0.109, 0.164, 0.167)
            ball(copper, side * 1.386, 0.854, z, 0.087, 0.1, 0.103)
        mould(milk, "lozenge", 0, 0.285, z, 2.328, 1.545, 1.127, 0.238, 0.779)
        glass(idle, 0, 0.257, z, 1.926, 1.159, "lozenge")
        for dx in (-0.116, 0, 0.116):
            face(rosewood, dx, 0.255, z - 0.669, 0.03, 0.036)
    elif n == 28:
        # A wedge computer. Side rails continue down into a built-in keyboard.
        for k in (-1, 1):
            x = k * 1.071
            sweep(
                tea,
                [
                    (x, -0.264, 1.547),
                    (x, 0.255, 1.6),
                    (x, 0.487, 1.828),
                    (x, 0.546, 2.333),
                    (x, 0.681, 2.57),
                ],
                0.123,
            )
        pad(biscuit_rose, 0, 0.84, 1.598, 2.199, 1.116, 0.36, 0.266, 0.137)
        mould(sand, "trapeze", 0, 0.493, 2.441, 2.468, 1.733, 0.952, 0.202, 0.835)
        glass(idle, 0, 0.463, 2.548, 1.794, 1.123, "wide")
        vents(0, 0.475, 1.834, 8, 0.103, 0.137, rosewood)
        for k in (-1, 1):
            dial(k * 0.772, 0.47, 1.853, 0.09)
    elif n == 29:
        # Square studio monitor and a floor-standing tower.
        pad(biscuit_rose, 0, 0.865, 1.493, 1.26, 0.738, 0.15, 0.216, 0.063)
        rounded(tea, 0, 0.94, 1.906, 0.262, 0.893, 0.18, 0.099, 0.083)
        mould(milk, "soft", 0, 0.607, 2.733, 1.909, 1.766, 0.496, 0.134, 0.89)
        glass(idle, 0, 0.583, 2.778, 1.654, 1.429, "soft")
        for j in range(4):
            face(rosewood, 0.329 + j * 0.106, 0.584, 1.96, 0.025, 0.025)
    elif n == 30:
        # A round screen suspended between concentric hoops.
        z = 2.637
        pad(tea, 0, 0.862, 1.519, 1.474, 0.964, 0.206, 0.461, 0.093)
        orbit(sand, 0, 0.771, z, 1.146, 1.081, 0.11)
        orbit(copper, 0, 0.689, z, 1.159, 1.096, 0.029)
        for k in (-1, 1):
            rod(rosewood, (k * 0.829, 0.764, z), (k * 1.178, 0.764, z), 0.089)
            face(copper, k * 1.154, 0.664, z, 0.087, 0.066)
        mould(biscuit_rose, "circle", 0, 0.362, z, 1.779, 1.779, 0.797, 0.154, 0.91)
        mould(milk, "circle", 0, 0.307, z, 1.697, 1.699, 0.437, 0.149)
        glass(idle, 0, 0.285, z, 1.395, 1.395, "circle")
    else:
        edition_three(n, idle, s)


def platform(n, idle, k):
    if n in (26, 27, 28, 29, 30):
        g.apron(idle, {26: 5, 27: 3, 28: 4, 29: 1, 30: 17}[n])
    else:
        pedestal(n, idle, k)


def special_table(style, s):
    if style == 10:
        # Writing table with a raised round shelf for the pot.
        slab(biscuit_rose, 0, 0.439, top, 4.58, 2.352, 0.216, 5)
        pin_legs(sand, 1.719, 0.607, 2)
        x = s * 1.759
        coin(sand, x, 0.611, 1.646, 0.134, 0.465, bevel=0.025)
        coin(sand, x, 0.611, 1.898, 0.464, 0.131, bevel=0.064)
        pad(tea, 0, 0.41, 1.063, 2.791, 1.57, 0.31, 0.198, 0.093)
        for side in (-1, 1):
            rounded(
                biscuit_rose,
                0.667 * side,
                -0.371,
                1.056,
                1.272,
                0.241,
                0.082,
                0.083,
                0.032,
            )
            face(rosewood, 0.667 * side, -0.425, 1.067, 0.061, 0.039)
    elif style == 11:
        # Radial undercarriage with three thick petal-shaped feet.
        slab(sand, 0, 0.533, top, 4.707, 2.248, 0.242, 4)
        turn(
            tea,
            0,
            0.811,
            0,
            [
                (0, 0.372),
                (0.217, 0.329),
                (0.688, 0.251),
                (0.993, 0.534),
                (1.226, 0.697),
            ],
            14,
        )
        for j in range(3):
            start = begin()
            sweep(
                tea,
                [(0, 0.856, 0.78), (0.549, 0.782, 0.236), (1.177, 0.809, 0.12)],
                0.129,
            )
            ball(biscuit_rose, 1.185, 0.813, 0.125, 0.314, 0.207, 0.126)
            rotate(start, (0, 0.811, 0), 120 * j - 31)
    elif style == 12:
        # Twin arches with a shelf between them.
        pad(sand, 0, 0.536, top - 0.123, 4.703, 2.145, 0.246, 0.454, 0.109)
        for k in (-1, 1):
            x = k * 1.634
            bridge(terra, x, -0.313, 1.279, 0.559, 0, 1.231, 0.233)
            pad(terra, x, 0.521, 0.119, 1.08, 1.572, 0.179, 0.171, 0.077)
            if k == s:
                a.volumes(x, -0.033, 0.211, 2, True)
    elif style == 13:
        slab(sand, 0, 0.554, top, 4.691, 2.25, 0.194, 0)
        cabinet(-s * 1.521, 0.467, 1.098, 1.611, 1.246, biscuit_rose, sand, 2)
        # Fine U-shaped sled with two runners.
        for dx in (-0.27, 0.27):
            x = 1.619 * s + dx
            sweep(
                rosewood,
                [
                    (x, -0.267, 1.24),
                    (x, -0.257, 0.289),
                    (x, -0.059, 0.1),
                    (x, 1.011, 0.1),
                    (x, 1.172, 0.294),
                    (x, 1.171, 1.235),
                ],
                0.106,
            )
    elif style == 14:
        pad(biscuit_rose, 0, 0.528, top - 0.124, 4.721, 2.138, 0.248, 0.295, 0.11)
        for k in (-1, 1):
            x = 1.559 * k
            pad(sand, x, 0.529, 0.636, 1.029, 1.571, 1.194, 0.22, 0.101)
            pad(tea, x, 0.519, 0.073, 1.142, 1.681, 0.146, 0.22, 0.062)
            for j in (-1, 1):
                xx = x + 0.196 * j
                mould(
                    biscuit_rose, "arch", xx, -0.316, 0.659, 0.36, 0.794, 0.101, 0.043
                )
                mould(terra, "arch", xx, -0.341, 0.653, 0.241, 0.653, 0.057, 0.026)
                if k == s:
                    mould(petal, "arch", xx, -0.357, 0.659, 0.187, 0.574, 0.041, 0.019)
    else:
        last_tables(style, s)


def edition_three(n, idle, s):
    if n == 31:
        # Thin, inclined clamshell. Its hinge and base share one axis with the keys.
        pad(tea, 0, 0.101, 1.472, 2.286, 1.156, 0.115, 0.211, 0.075)
        pad(sand, 0, 0.104, 1.514, 2.244, 1.101, 0.075, 0.175, 0.039)
        for k in (-1, 1):
            rod(rosewood, (0.577 * k, 0.553, 1.603), (0.939 * k, 0.553, 1.603), 0.115)
        lid = begin()
        mould(sand, "soft", 0, 0.458, 2.419, 2.339, 1.73, 0.268, 0.087, 0.961)
        glass(idle, 0, 0.433, 2.46, 2.093, 1.381, "soft", tilt=17)
        face(chocolate, 0, 0.451, 3.221, 0.037, 0.018)
        rotate(lid, (0, 0.557, 1.577), -17, "X")
    elif n == 32:
        # Mushroom: fluted stem, rounded cup and an overhanging canopy.
        turn(
            sand,
            0,
            0.879,
            top,
            [(0, 0.518), (0.093, 0.543), (0.342, 0.359), (0.53, 0.377), (0.689, 0.574)],
            15,
        )
        mould(milk, "trapeze", 0, 0.39, 2.589, 2.312, 1.481, 0.943, 0.132, 0.768)
        glass(idle, 0, 0.348, 2.526, 1.676, 1.005, "lozenge")
        cap = begin()
        turn(
            salmon,
            0,
            0,
            3.047,
            [
                (0, 1.214),
                (0.052, 1.288),
                (0.158, 1.32),
                (0.271, 1.261),
                (0.419, 1.011),
                (0.523, 0.676),
                (0.59, 0.301),
                (0.612, 0.071),
            ],
            10,
        )
        a.all_parts[cap].scale.y = 0.622
        a.all_parts[cap].location.y = 0.867
        for dx in (-0.102, 0, 0.102):
            face(rosewood, dx, 0.442, 1.827, 0.031, 0.026)
    elif n == 33:
        # Portable computer with recessed catches, bumper corners and a carrying handle.
        for k in (-1, 1):
            pad(rosewood, k * 0.78, 0.812, 1.499, 0.422, 0.881, 0.159, 0.167, 0.069)
        bridge(tea, 0, 0.751, 0.969, 0.596, 3.02, 3.674, 0.183)
        for k in (-1, 1):
            pad(rosewood, k * 0.492, 0.874, 3.112, 0.329, 0.454, 0.134, 0.101, 0.053)
        mould(biscuit_rose, "soft", 0, 0.431, 2.355, 2.466, 1.641, 1.061, 0.163)
        mould(sand, "soft", 0, 0.329, 2.355, 2.433, 1.597, 0.492, 0.121)
        glass(idle, 0, 0.304, 2.42, 1.715, 1.135, "soft")
        for k in (-1, 1):
            for h in (-1, 1):
                rounded(
                    tea,
                    k * 1.069,
                    0.316,
                    2.356 + h * 0.61,
                    0.247,
                    0.246,
                    0.114,
                    0.083,
                    0.034,
                )
                face(copper, k * 1.073, 0.242, 2.356 + h * 0.612, 0.046, 0.039)
            rounded(rosewood, k * 1.048, 0.33, 2.353, 0.142, 0.416, 0.096, 0.057, 0.044)
            rounded(copper, k * 1.048, 0.277, 2.367, 0.136, 0.267, 0.071, 0.061, 0.023)
        vents(-s * 0.401, 0.324, 1.729, 4, 0.09, 0.125, rosewood)
        dial(s * 0.568, 0.319, 1.73, 0.074)
    elif n == 34:
        # A vertical monitor on the end of a folding arm.
        x = s * 1.348
        pad(tea, x, 0.997, 1.503, 0.759, 0.711, 0.173, 0.269, 0.084)
        line = [
            (x, 0.983, 1.543),
            (1.633 * s, 1.002, 2.462),
            (0.891 * s, 1.034, 3.062),
            (0.216 * s, 1.031, 2.633),
        ]
        for i in range(len(line) - 1):
            rod(biscuit_rose, line[i], line[i + 1], 0.116)
        for xx, yy, zz in line[1:3]:
            face(tea, xx, yy, zz, 0.199, 0.321)
            face(copper, xx, yy - 0.183, zz, 0.096, 0.066)
        sweep(
            rosewood,
            [
                (x - 0.096 * s, 0.892, 1.541),
                (1.352 * s, 0.896, 2.337),
                (0.974 * s, 0.951, 2.775),
                (0.153 * s, 0.978, 2.249),
            ],
            0.041,
        )
        mould(milk, "soft", -0.043 * s, 0.507, 2.716, 1.71, 1.909, 0.491, 0.123, 0.865)
        glass(idle, -0.043 * s, 0.474, 2.781, 1.464, 1.529, "soft")
        pad(biscuit_rose, 0, 0.677, 1.541, 0.98, 0.751, 0.254, 0.249, 0.091)
        for k in (-1, 0, 1):
            face(chocolate, 0.158 * k, 0.296, 1.542, 0.044, 0.029)
    elif n == 35:
        # Small gabled enclosure. Roof and walls surround the screen as a single volume.
        mould(sand, "roof", 0, 0.357, 2.543, 2.13, 2.239, 1.098, 0.132, 0.949)
        for side in (-1, 1):
            e = begin()
            pad(terra, side * 0.59, 0.907, 3.344, 1.482, 1.326, 0.184, 0.104, 0.077)
            rotate(e, (side * 0.59, 0.907, 3.344), side * 28, "Y")
        glass(idle, 0, 0.327, 2.309, 1.68, 1.193, "soft")
        dial(s * 0.697, 0.345, 1.621, 0.088)
        vents(-s * 0.387, 0.344, 1.628, 5, 0.093, 0.173, rosewood)
        face(biscuit_rose, 0, 0.334, 3.231, 0.171, 0.063)
        face(rosewood, 0, 0.291, 3.234, 0.101, 0.051)
        face(copper, 0, 0.256, 3.233, 0.06, 0.044)
    else:
        edition_four(n, idle, s)


def pedestal(n, idle, k):
    # The supports echo the shape of the scene above.
    if n in (31, 32, 33, 34, 35):
        if n in (31, 32, 34):
            g.apron(idle, {31: 19, 32: 20, 34: 12}[n])
            return
        if n == 33:
            y = g.station(tea, biscuit_rose, h=0.863, r=0.417, trim=copper)
            for side in [-1, 1]:
                rounded(
                    rosewood, side * 2.217, y, -0.487, 0.237, 0.644, 0.103, 0.118, 0.039
                )
                for j in (-1, 1):
                    face(
                        copper,
                        side * 2.217,
                        y - 0.062,
                        -0.487 + j * 0.192,
                        0.049,
                        0.047,
                    )
            for i in range(8):
                x = (i - 3.5) * 0.497
                g.jewel(x, y, -0.489, i < k, 0.141, claret, copper)
        else:
            y = g.station(biscuit_rose, sand, h=0.961, r=0.597)
            for i in range(8):
                x = (i - 3.5) * 0.531
                mould(tea, "roof", x, y - 0.056, -0.517, 0.459, 0.586, 0.142, 0.055)
                mould(
                    led if i < k else rosewood,
                    "roof",
                    x,
                    y - 0.079,
                    -0.522,
                    0.337,
                    0.441,
                    0.061,
                    0.025,
                )
                if i < k:
                    glow(x, y - 0.212, -0.509, 2.51, 0.144)
    else:
        final_base(n, idle, k)


def last_tables(style, s):
    if style == 15:
        # Two ribbed drums and a thick bevelled top.
        pad(tea, 0, 0.605, 1.265, 4.656, 2.179, 0.305, 0.57, 0.134)
        pad(sand, 0, 0.605, 1.357, 4.663, 2.183, 0.122, 0.576, 0.061)
        for k in [-1, 1]:
            x = k * 1.532
            turn(
                biscuit_rose,
                x,
                0.569,
                0,
                [
                    (0, 0.481),
                    (0.068, 0.52),
                    (0.154, 0.533),
                    (0.213, 0.462),
                    (0.985, 0.462),
                    (1.063, 0.536),
                    (1.182, 0.553),
                ],
                18,
            )
            coin(rosewood, x, 0.569, 0.169, 0.523, 0.056, bevel=0.021)
    elif style == 16:
        # Rounded cloud table and a pair of sculpted arched supports.
        slab(pink_clay, 0, 0.447, top, 4.644, 2.21, 0.257, 4)
        for k in (-1, 1):
            x = k * 1.574
            bridge(sand, x, -0.149, 1.213, 0.511, 0, 1.221, 0.316)
            for sign in (-1, 1):
                pad(
                    tea,
                    x + sign * 0.348,
                    0.542,
                    0.078,
                    0.405,
                    1.359,
                    0.154,
                    0.184,
                    0.068,
                )
    elif style == 17:
        # Mixing desk with a thick edge and inclined legs.
        slab(biscuit_rose, 0, 0.487, top, 4.921, 2.211, 0.218, 5)
        pad(terra, 0, 0.626, 1.123, 4.39, 1.711, 0.203, 0.244, 0.097)
        for k in (-1, 1):
            part = begin()
            pad(tea, 1.576 * k, 0.573, 0.551, 0.339, 1.488, 1.243, 0.148, 0.09)
            rotate(part, (1.576 * k, 0.596, 0.565), -k * 17, "Y")
            pad(tea, 1.694 * k, 0.523, 0.061, 0.837, 1.595, 0.127, 0.215, 0.053)
            for j in range(3):
                face(copper, k * (1.596 + j * 0.169), -0.237, 1.121, 0.033, 0.051)
    elif style == 18:
        # Bonsai structure from the Compute network illustration.
        slab(sand, 0, 0.51, top, 4.883, 2.341, 0.245, 0)
        for side in (-1, 1):
            x = side * 1.449
            pad(terra, x, 0.518, 0.099, 1.351, 1.434, 0.198, 0.382, 0.088)
            slab(biscuit_rose, x, 0.523, 0.272, 1.177, 1.243, 0.205, 5)
            sweep(
                tea,
                [
                    (x + 0.182 * side, 0.483, 0.09, 1.06),
                    (x - 0.162 * side, 0.58, 0.742, 0.77),
                    (x + 0.094 * side, 0.648, 1.239, 1.31),
                ],
                0.319,
            )
            for dx in (-1, 1):
                sweep(
                    tea,
                    [
                        (x - 0.13 * side, 0.546, 0.641, 1.1),
                        (x + dx * 0.135, 0.427, 0.917, 0.926),
                        (x + dx * 0.522, 0.395, 1.155, 0.618),
                    ],
                    0.179,
                )
            g.leaf(
                (x, 0.391, 0.594),
                (x + side * 0.838, 0.246, 0.783),
                0.176,
                rose,
                0.238 * side,
                0.123,
            )
            sweep(
                neon,
                [
                    (x + 0.282 * side, 0.334, 0.237),
                    (x - 0.134 * side, 0.304, 0.694),
                    (x + 0.065 * side, 0.132, 1.034),
                    (x + 0.284 * side, 0.104, 1.188),
                ],
                0.03,
            )
            glow(x, 0.024, 0.872, 4.76, 0.209)
    elif style == 19:
        # Rounded alcove with a narrow arched window, like the room cutaway.
        pad(sand, 0, 0.493, top - 0.102, 4.666, 1.841, 0.204, 0.383, 0.101)
        cabinet(s * 1.626, 0.521, 0.943, 1.567, 1.252, tea, sand, 2)
        for dy in [0.01, 1.08]:
            coin(biscuit_rose, -s * 1.891, dy, 0.632, 0.195, 1.257, bevel=0.073)
        mould(pink_clay, "soft", 0, 1.297, 2.324, 4.783, 3.052, 0.309, 0.128)
        bridge(sand, 0, 1.125, 1.683, 2.434, 1.197, 3.903, 0.217)
        x = s * 1.648
        mould(biscuit_rose, "arch", x, 1.189, 2.652, 0.925, 1.676, 0.162, 0.071)
        mould(creamlight, "arch", x, 1.134, 2.659, 0.747, 1.473, 0.116, 0.052)
        rounded(sand, x, 1.089, 2.632, 0.089, 1.487, 0.112, 0.044, 0.035)
        rounded(sand, x, 1.086, 2.577, 0.795, 0.092, 0.108, 0.041, 0.034)
        pad(sand, x, 1.091, 1.886, 1.047, 0.473, 0.15, 0.073, 0.069)
        a.light(x, 0.853, 2.446, 8, (1, 0.611, 0.284), 0.446, False)
        pad(sand, -s * 1.776, 0.994, 2.564, 0.889, 0.881, 0.144, 0.066, 0.064)
        a.volumes(-s * 1.812 - 0.178, 0.808, 2.636)
        a.volumes(-s * 1.684, 0.561, top, 2, True)


def edition_four(n, idle, s):
    if n == 36:
        # Eight-sided enclosure with a recessed screen and stepped edge.
        z = 2.561
        pad(tea, 0, 0.846, 1.578, 1.674, 1.122, 0.32, 0.213, 0.12)
        mould(tea, "chamfer", 0, 0.501, z, 2.264, 1.871, 0.979, 0.128, 0.781)
        mould(biscuit_rose, "chamfer", 0, 0.412, z, 2.249, 1.86, 0.329, 0.123)
        mould(milk, "chamfer", 0, 0.321, z, 2.141, 1.759, 0.296, 0.111)
        glass(idle, 0, 0.295, z, 1.615, 1.372, "chamfer")
        for k in (-1, 1):
            for j in (-1, 1):
                face(rosewood, k * 0.937, 0.303, z + j * 0.296, 0.055, 0.047)
                face(copper, k * 0.938, 0.269, z + j * 0.296, 0.026, 0.036)
            dial(k * 0.929, 0.307, z, 0.101)
    elif n == 37:
        # A scalloped crest and asymmetrical plinth in the shape of a cloud.
        pad(biscuit_rose, 0, 0.787, 1.505, 1.831, 1.139, 0.176, 0.344, 0.085)
        for k in [-1, 1]:
            ball(sand, 0.479 * k, 0.896, 1.708, 0.332, 0.46, 0.266)
        mould(petal, "wave", 0, 0.54, 2.681, 2.689, 1.938, 0.807, 0.148, 0.786)
        mould(milk, "wave", 0, 0.362, 2.688, 2.665, 1.953, 0.578, 0.172)
        glass(idle, 0, 0.332, 2.509, 1.912, 1.138, "lozenge")
        for k in (-1, 0, 1):
            face(cherry, k * 0.143, 0.335, 3.359 - 0.071 * abs(k), 0.049, 0.026)
    elif n == 38:
        # A sound workstation with two upright speaker baffles and a lower console.
        pad(tea, 0, 0.891, 1.609, 2.869, 1.023, 0.392, 0.24, 0.132)
        for side in (-1, 1):
            x = side * 1.104
            mould(sand, "arch", x, 0.461, 2.471, 0.662, 1.939, 0.846, 0.106)
            for z, r in ((2.162, 0.234), (2.868, 0.154)):
                face(rosewood, x, 0.447, z, r * 1.161, 0.082)
                face(chocolate, x, 0.399, z, r, 0.067)
                ball(tea, x, 0.366, z, r * 0.543, 0.048, r * 0.543)
                face(copper, x, 0.318, z, r * 0.239, 0.036)
            for j in (-1, 0, 1):
                face(rosewood, x + j * 0.117, 0.441, 2.545, 0.03, 0.043)
            dial(x, 0.43, 1.726, 0.081)
        mould(biscuit_rose, "soft", 0, 0.411, 2.496, 1.754, 1.464, 0.816, 0.133, 0.974)
        glass(idle, 0, 0.381, 2.518, 1.512, 1.155, "soft")
        for j in range(7):
            x = 0.185 * (j - 3)
            rounded(chocolate, x, 0.373, 1.612, 0.061, 0.185, 0.033, 0.025, 0.012)
            rounded(
                copper,
                x,
                0.344,
                1.614 + 0.053 * sin(2 * j),
                0.133,
                0.079,
                0.029,
                0.034,
                0.013,
            )
    elif n == 39:
        # Sloped, asymmetrical CRT on a trunk with two branching supports.
        slab(tea, 0, 0.855, 1.563, 1.544, 1.017, 0.141, 5)
        for k in (-1, 1):
            sweep(
                sand,
                [
                    (0, 0.881, 1.511, 1.523),
                    (0.159 * k, 0.874, 1.867, 0.858),
                    (0.696 * k, 0.814, 2.191, 1.02),
                ],
                0.174,
            )
            g.leaf(
                (k * 0.186, 0.541, 1.852),
                (k * 1.465, 0.388, 2.41),
                0.217,
                rose if k == s else red,
                -0.263 * k,
                0.071,
            )
        sweep(
            neon,
            [
                (0, 0.462, 1.518),
                (0.028, 0.668, 1.722),
                (-0.127, 0.646, 1.931),
                (0, 0.424, 2.135),
            ],
            0.03,
        )
        glow(0, 0.403, 1.871, 4.1, 0.161)
        mould(sand, "pebble", 0, 0.357, 2.842, 2.156, 1.671, 1.017, 0.209, 0.741)
        glass(idle, -s * 0.021, 0.324, 2.863, 1.667, 1.144, "squircle")
        for i in [-1, 0, 1]:
            face(chocolate, 0.149 * i, 0.333, 2.176, 0.043, 0.044)
    elif n == 40:
        # Restate the reference CRT as a built-in workstation below the arched lintel.
        pad(sand, 0, 0.744, 1.641, 1.897, 1.093, 0.441, 0.233, 0.128)
        vents(-s * 0.478, 0.187, 1.639, 3, 0.116, 0.218)
        dial(s * 0.597, 0.169, 1.649, 0.116)
        mould(sand, "squircle", 0, 0.359, 2.554, 1.971, 1.648, 0.858, 0.203, 0.746)
        glass(idle, 0, 0.321, 2.551, 1.598, 1.278, "soft")


def final_base(n, idle, k):
    if n == 36:
        y = g.station(espresso, tea, r=0.748, h=0.936, trim=copper)
        for i in range(8):
            x = (i - 3.5) * 0.493
            mould(copper, "chamfer", x, y - 0.072, -0.527, 0.412, 0.445, 0.127, 0.038)
            mould(
                led if i < k else claret,
                "chamfer",
                x,
                y - 0.109,
                -0.528,
                0.316,
                0.346,
                0.087,
                0.031,
            )
            if i < k:
                glow(x, y - 0.214, -0.515, 2.718, 0.136)
    elif n == 37:
        g.disc(acrylic, pink_clay, h=0.941)
        for i in range(8):
            theta = (i - 3.5) * 0.193
            j = begin()
            mould(rosewood, "wave", 0, -2.995, -0.514, 0.493, 0.373, 0.102, 0.044)
            mould(
                led if i < k else terra,
                "wave",
                0,
                -3.019,
                -0.513,
                0.429,
                0.315,
                0.074,
                0.031,
            )
            if i < k:
                glow(0, -3.133, -0.511, 2.12, 0.167)
            rotate(j, (0, -0.115, 0), theta * 180 / pi)
    elif n == 38:
        # Equalizer made of eight level meters.
        y = g.station(rosewood, biscuit_rose, h=0.958, r=0.451, trim=brass)
        for i in range(8):
            x = (i - 3.5) * 0.532
            rounded(espresso, x, y, -0.527, 0.432, 0.566, 0.114, 0.107, 0.042)
            for j in range(4):
                rounded(
                    led if i < k else dusk,
                    x,
                    y - 0.069,
                    -0.726 + j * 0.13,
                    0.313,
                    0.079,
                    0.033,
                    0.038,
                    0.014,
                )
            if i < k:
                glow(x, y - 0.207, -0.526, 3.39, 0.197)
    elif n == 39:
        y = g.station(terra, biscuit_rose, h=0.971, r=0.827)
        for i in range(8):
            x = (i - 3.5) * 0.531
            sweep(
                rosewood,
                [(x - 0.071, y, -0.797), (x - 0.127, y, -0.616), (x, y, -0.476)],
                0.029,
            )
            g.jewel(x, y, -0.473, i < k, 0.145, rosewood, copper)
        sweep(
            neon,
            [
                (-2.102, y - 0.02, -0.752),
                ((k - 4.5) * 0.531 - 0.071, y - 0.029, -0.752),
            ],
            0.019,
        )
    elif n == 40:
        y = g.station(acrylic, biscuit_rose, h=0.891, r=0.713)
        for i in range(8):
            x = (i - 3.5) * 0.526
            rounded(rosewood, x, y - 0.01, -0.51, 0.419, 0.431, 0.096, 0.121, 0.045)
            rounded(
                led if i < k else claret,
                x,
                y - 0.077,
                -0.51,
                0.338,
                0.351,
                0.108,
                0.091,
                0.038,
            )
            if i < k:
                glow(x, y - 0.231, -0.502, 2.25, 0.138)


# Desk rotation, elevation, tabletop shape, keyboard, chair, plant, cushion, sweater.
scenes = {
    21: (44, 16, 0, 1, 0, 0, petal, red),
    22: (-41, 13, 1, 0, 1, 1, rose, red),
    23: (39, 19, 2, 2, 2, 2, terra, mulberry),
    24: (-46, 12, 3, 3, 3, 3, rose, red),
    25: (38, 16, 4, 0, 4, 4, rose, red),
    26: (46, 13, 5, 0, 6, 4, rose, red),
    27: (-38, 18, 6, 1, 5, 1, rose, mulberry),
    28: (-45, 21, 7, 3, 3, 0, terra, red),
    29: (38, 13, 8, 2, 8, 3, petal, red),
    30: (-48, 16, 9, 1, 7, 0, rose, red),
    31: (-51, 23, 10, 3, 8, 1, rose, red),
    32: (36, 15, 11, 1, 0, 4, terra, red),
    33: (-47, 14, 12, 0, 2, 2, terra, red),
    34: (35, 18, 13, 2, 5, 3, rose, red),
    35: (-48, 13, 14, 0, 1, 3, rose, mulberry),
    36: (46, 15, 15, 0, 9, 1, terra, red),
    37: (-43, 14, 16, 1, 10, 4, rose, red),
    38: (-41, 17, 17, 2, 11, 2, rose, mulberry),
    39: (41, 15, 18, 0, 4, 1, petal, red),
    40: (39, 13, 19, 0, 12, 3, biscuit_rose, red),
}


def model(n, idle):
    s = 1 if angle < 0 else -1
    i = begin()
    a.shell = rose
    table(desk)
    terminal(idle, n)
    if n == 28:
        pad(biscuit_rose, 0, 0.11, 1.486, 2.257, 1.063, 0.142, 0.159, 0.067)
    keypad(keys)
    greenery(leaves, -s if n == 34 else s)
    if n == 29:
        light = begin()
        g.lamp(-s)
        move(light, -0.244 * s, -0.549, 0.138, 0.906)
    elif n == 32:
        a.volumes(-s * 1.71 - 0.184, 0.385, top, 4)
    elif n not in (26, 34, 40):
        a.volumes(-s * 1.728, 0.365, top, 2, True)
    chair(idle, seat, cushion, sand)
    if not idle:
        a.sweater = jumper
        if n in (31, 34, 38):
            # Keep the headset and the same hair colour. Restore the book colour
            # before rebuilding the desk for the idle state or the next scene.
            previous = a.plum
            a.hazel = a.hair
            a.plum = jumper
            a.worker(alt=2)
            a.plum = previous
        else:
            a.worker()
    rotate(i, (0, -0.235, 0), angle)
    foundation(n, idle)


if __name__ == "__main__":
    for n in map(int, g.args or scenes):
        angle, pitch, desk, keys, seat, leaves, cushion, jumper = scenes[n]
        g.angle, g.pitch, g.screen_turn = (
            angle,
            pitch,
            {28: 0.09, 31: 0, 40: 0.337}.get(n, 0.382),
        )
        for idle in (False, True):
            tag = "idle" if idle else "work"
            if os.getenv("STATE") and os.getenv("STATE") != tag:
                continue
            width = 6.322 + max(0, pitch - 14) * 0.047
            if n == 40:
                width = 6.897
            target = {31: 1.093, 35: 1.347, 39: 1.218, 40: 1.599}.get(n, 1.237)
            a.capture(
                f"{n}-{tag}",
                lambda: model(n, idle),
                width,
                (-0.1 if n == 40 else 0, -0.44, target),
                0,
                pitch,
                1060,
                972,
            )
