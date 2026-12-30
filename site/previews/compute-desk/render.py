"""Render matching work/idle miniatures from the same workstation geometry."""

import os
import sys
from xml.etree import ElementTree
from math import cos, sin, radians, pi, copysign, tan
from pathlib import Path
from mathutils import Vector
from mathutils.geometry import interpolate_bezier
import bpy

# The original atelier selects render jobs at import time. Load its modelling
# primitives and the actual character from scene 61 without running those jobs.
argv = sys.argv
args = argv[argv.index("--") + 1 :] if "--" in argv else []
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "compute-idle-4"))
sys.argv = [sys.argv[0], "--", "load-models"]
import atelier as a  # noqa: E402
from atelier import (  # noqa: E402
    ball,
    coin,
    rod,
    face,
    sweep,
    tube,
    rounded,
    pad,
    rotate,
    begin,
    move,
    mat,
)

sys.argv = argv
a.chosen = []
a.scene.render.threads = int(os.getenv("THREADS", "7"))
a.scene.cycles.max_bounces = 5
a.scene.cycles.transparent_max_bounces = 4
a.scene.cycles.use_adaptive_sampling = True
a.scene.view_settings.exposure = -0.411
a.scene.view_settings.view_transform = "AgX"
a.scene.view_settings.look = "AgX - Medium High Contrast"
for (lamp, _), tint in zip(
    a.lights, [(1, 0.97, 0.98), (1, 0.98, 0.95), (1, 0.81, 0.85), (1, 0.26, 0.53)]
):
    lamp.data.color = tint


def biscuit(name, color):
    """Warm, slightly uneven clay like the other Compute miniatures."""
    m = mat(name, color, True, 0.65)
    for node in m.node_tree.nodes:
        if node.type == "TEX_NOISE":
            node.inputs["Scale"].default_value = 43
            node.inputs["Detail"].default_value = 3.4
        if node.type == "BUMP":
            node.inputs["Strength"].default_value = 0.33
            node.inputs["Distance"].default_value = 0.014
        if node.type == "VALTORGB":
            ramp = node.color_ramp
            ramp.elements[0].position = 0.23
            ramp.elements[0].color = tuple(v * 0.71 for v in color) + (1,)
            ramp.elements[1].position = 0.69
            ramp.elements[1].color = tuple(v * 1.18 for v in color) + (1,)
    return m


def glaze(name, color, gloss=0.3, power=0, coat=0.36, metal=0):
    m = mat(name, color, False, gloss, power, metal)
    p = m.node_tree.nodes["Principled BSDF"]
    p.inputs["Coat Weight"].default_value = coat
    p.inputs["Coat Roughness"].default_value = 0.2
    return m


sand = biscuit("Shortbread", (0.92, 0.655, 0.425))
milk = biscuit("Vanilla", (1, 0.843, 0.659))
biscuit_rose = biscuit("Almond", (0.835, 0.492, 0.36))
tea = biscuit("Oat", (0.663, 0.357, 0.206))
terra = biscuit("Unglazed ceramic", (0.646, 0.201, 0.131))
petal = biscuit("Rose quartz", (0.994, 0.408, 0.43))
rose = biscuit("Pink felt", (0.921, 0.178, 0.298))
red = biscuit("Raspberry velvet", (0.654, 0.043, 0.15))
mulberry = biscuit("Plum silk", (0.21, 0.048, 0.108))
orchid = biscuit("Heather", (0.471, 0.17, 0.331))
espresso = biscuit("Cordovan", (0.105, 0.028, 0.04))
coral = biscuit("Coral", (0.981, 0.29, 0.227))
rosewood = biscuit("Rosewood", (0.4, 0.115, 0.093))
chocolate = glaze("Bakelite", (0.098, 0.023, 0.039), 0.43, coat=0.12)
ink = mat("Vent slots", (0.057, 0.012, 0.013), True, 0.7)
tube_glass = glaze("Aubergine glass", (0.054, 0.007, 0.033), 0.43, coat=0.048)
berry = glaze("Berry resin", (0.475, 0.016, 0.113), 0.38)
copper = glaze("Champagne gold", (0.97, 0.51, 0.288), 0.34, metal=0.74)
brass = glaze("Burnished rose gold", (0.692, 0.229, 0.102), 0.35, metal=0.66)
acrylic = glaze("Blush acrylic", (0.942, 0.245, 0.294), 0.25)
dusk = glaze("Muted enamel", (0.293, 0.069, 0.095), 0.35)
claret = glaze("Wine glass", (0.207, 0.032, 0.083), 0.32)
neon = glaze("Compute pink", (0.76, 0.0001, 0.173), 0.5, 0.65, 0)
emitter = neon.node_tree.nodes.new("ShaderNodeEmission")
emitter.inputs["Color"].default_value = (1.27, 0, 0.242, 1)
neon.node_tree.links.new(
    emitter.outputs[0], neon.node_tree.nodes["Material Output"].inputs[0]
)
led = glaze("Ruby cabochon", (1, 0.0004, 0.194), 0.2, 0.74, 0.7)
peachlight = glaze("Hot centre", (1, 0.077, 0.274), 0.27, 3)
lilaclight = mat("Violet syntax", (0.554, 0.239, 0.817), False, 0.44, 0.85)
code = mat("Rose syntax", (1, 0.019, 0.185), False, 0.44, 1.25)
creamlight = mat("Cream syntax", (1, 0.625, 0.428), False, 0.44, 1.4)


# A continuous outline with a shallow convex face, rather than a flat screen.
def mesh(name, material, points, polys):
    data = bpy.data.meshes.new(name)
    data.from_pydata(points, [], polys)
    data.update()
    item = bpy.data.objects.new(name, data)
    bpy.context.collection.objects.link(item)
    a.all_parts.append(item)
    data.materials.append(material)
    for poly in data.polygons:
        poly.use_smooth = True
    return item


def power(v, e):
    return copysign(abs(v) ** e, v)


def profile(material, x, y, z, w, h, loops, rounding=0.48, n=64):
    # Rings from the rear of the case to the front, facing the operator.
    points = []
    polys = []
    for i, (depth, r, size) in enumerate(loops):
        for j in range(n):
            t = j * 2 * pi / n
            points.append(
                (
                    x + w * r * 0.5 * power(cos(t), rounding),
                    y - depth,
                    z + h * size * 0.5 * power(sin(t), rounding),
                )
            )
            if i:
                c = (i - 1) * n + j
                b = (i - 1) * n + (j + 1) % n
                polys.append((c, b, b + n, c + n))
    polys.extend(
        [tuple(reversed(range(n))), tuple(range(len(points) - n, len(points)))]
    )
    return mesh("Hand-formed profile", material, points, polys)


def glow(x, y, z, power=1.3, r=0.18):
    return a.light(x, y, z, power, (1, 0.001, 0.16), r, False)


def compute_mark():
    # Reuse the actual Compute Agent path shared with the Actions gallery.
    svg = Path(__file__).resolve().parents[1] / "compute-actions" / "mark.svg"
    path = ElementTree.parse(svg).find("{*}path").attrib["d"]
    segments = path.removeprefix("M ").removesuffix(" Z").split(" C ")
    point = Vector(tuple(map(float, segments[0].split())))
    outline = []
    for segment in segments[1:]:
        a1, b1, a2, b2, a3, b3 = map(float, segment.split())
        end = Vector((a3, b3))
        outline.extend(
            interpolate_bezier(point, Vector((a1, b1)), Vector((a2, b2)), end, 25)[:-1]
        )
        point = end
    return [(p.x - 9, 8.5 - p.y) for p in reversed(outline)]


mark = compute_mark()
screen_turn = 0.316


def glyph(x, y, z, size, tilt=0):
    # Invert the orthographic projection of the monitor plane. In the final
    # image both axes of the SVG have exactly the same scale at every angle.
    az = radians(angle * (1 - screen_turn))
    el = radians(pitch)
    lean = radians(tilt)
    # Project the two edges of the panel, including the hinge on the laptop.
    xx, xz = cos(az), -sin(az) * sin(lean)
    zx = sin(az) * sin(el)
    zz = cos(az) * sin(lean) * sin(el) + cos(lean) * cos(el)
    det = xx * zz - xz * zx
    unit = size / 17
    points = []
    for u, v in mark:
        dx = unit * (u * zz - v * xz) / det
        dz = unit * (v * xx - u * zx) / det
        points.append((x + dx, y, z + dz))
    mesh("Compute Agent", neon, points, [tuple(range(len(points)))])
    glow(x, y - 0.165, z, 13 * size, 0.236 * size)


def display(x, y, z, w, h, idle, mode):
    if idle:
        if mode in (0, 3):
            glyph(x, y, z, h * 0.751)
        elif mode == 1:
            a.chip(x, y, z, h * 0.65)
        else:
            # A die containing the same mark, with traces on the two sides.
            rounded(code, x, y, z, h * 0.535, h * 0.535, 0.026, h * 0.12, 0.01)
            rounded(
                tube_glass,
                x,
                y - 0.023,
                z,
                h * 0.463,
                h * 0.463,
                0.031,
                h * 0.096,
                0.011,
            )
            # Centre the mark over the die even though it lies closer to the camera.
            az = radians(angle * (1 - screen_turn))
            glyph(
                x - 0.027 * tan(az),
                y - 0.05,
                z + 0.027 * tan(radians(pitch)) / cos(az),
                h * 0.318,
            )
        if mode in (1, 2):
            for side in (-1, 1):
                for k in (-1, 0, 1):
                    end = x + side * w * (0.415 - 0.027 * abs(k))
                    tip = z + k * h * 0.218
                    tube(
                        code,
                        [
                            (
                                x + side * h * (0.32 if mode == 1 else 0.259),
                                y,
                                z + k * h * 0.11,
                            ),
                            (x + side * w * 0.284, y, z + k * h * 0.11),
                            (x + side * w * 0.343, y, tip),
                            (end, y, tip),
                        ],
                        0.012,
                    )
                    face(code, end, y, tip, 0.029, 0.018)
        return
    lines = [
        (0.17, 0.13, 0.16),
        (0.235, 0.118),
        (0.12, 0.15, 0.164),
        (0.15, 0.206),
        (0.116, 0.102, 0.124),
        (0.218, 0.199),
    ]
    mark_left = mode == 3 and angle > 0
    if mode == 3:
        glyph(x + (-0.235 if mark_left else 0.243) * w, y, z, h * 0.426)
    for i, segments in enumerate(lines):
        xpos = x - w * (0.388 - (i % 3) * 0.043) + (0.334 * w if mark_left else 0)
        ypos = z + h * (0.294 - 0.116 * i)
        for j, fraction in enumerate(segments):
            length = w * fraction * (0.68 if mode == 3 else 1.06)
            rounded(
                [code, creamlight, lilaclight, code, creamlight][(i * 3 + j) % 5],
                xpos + length / 2,
                y,
                ypos,
                length,
                0.048 * h,
                0.021,
                0.024,
                0.009,
            )
            xpos += length + 0.036


def computer(idle, style, body, angle, mode):
    start = begin()
    x = 0
    y = 0.893
    w = [1.94, 2.048, 1.91, 1.98][style]
    h = [1.493, 1.42, 1.56, 1.511][style]
    bottom = 1.419
    pad(body, x, y, bottom + 0.216, w * 0.993, 1.015, 0.45, 0.21, 0.118)
    front = y - 0.508
    controls = style % 3
    knob_x = 0.542 if controls == 0 else -0.548
    if controls == 0 or controls == 2:
        for k in (-1, 0, 1):
            rounded(
                ink,
                x - knob_x + 0.125 * k,
                front - 0.003,
                bottom + 0.222,
                0.057,
                0.19,
                0.018,
                0.028,
            )
        face(chocolate, knob_x, front - 0.018, bottom + 0.235, 0.102, 0.063)
    else:
        for k in range(2):
            face(
                chocolate,
                knob_x + k * 0.241,
                front - 0.019,
                bottom + 0.24,
                0.082,
                0.065,
            )
            rounded(
                ink,
                0.473,
                front - 0.004,
                bottom + 0.172 + k * 0.113,
                0.327,
                0.048,
                0.014,
                0.023,
            )
    z = bottom + 0.43 + h * 0.5
    # A tapered CRT back, cushioned bezel and convex, inset wine-coloured glass.
    profile(
        body,
        x,
        y,
        z,
        w,
        h,
        [
            (-0.727, 0.047, 0.047),
            (-0.718, 0.566, 0.58),
            (-0.653, 0.68, 0.68),
            (-0.405, 0.812, 0.823),
            (-0.211, 0.962, 0.957),
            (-0.102, 0.992, 0.99),
            (0.204, 1, 1),
            (0.36, 0.994, 0.992),
            (0.439, 0.963, 0.969),
            (0.492, 0.914, 0.914),
            (0.505, 0.841, 0.852),
            (0.501, 0.79, 0.79),
            (0.485, 0.765, 0.76),
            (0.436, 0.738, 0.727),
            (0.393, 0.72, 0.695),
            (0.383, 0.04, 0.04),
        ],
        [0.48, 0.416, 0.53, 0.44][style],
    )
    profile(
        ink,
        x,
        y,
        z,
        w,
        h,
        [
            (0.395, 0.767, 0.764),
            (0.442, 0.749, 0.755),
            (0.448, 0.724, 0.728),
            (0.424, 0.24, 0.24),
        ],
        0.446,
    )
    profile(
        tube_glass,
        x,
        y,
        z,
        w,
        h,
        [
            (0.404, 0.746, 0.749),
            (0.459, 0.723, 0.724),
            (0.48, 0.693, 0.698),
            (0.493, 0.623, 0.62),
            (0.507, 0.48, 0.49),
            (0.511, 0.1, 0.1),
        ],
        0.483,
    )
    display(x, y - 0.52, z, w * 0.712, h * 0.721, idle, mode)
    for side in [-1, 1]:
        for j in range(3):
            slot = rounded(
                a.cocoa,
                side * w * 0.493,
                y - 0.074,
                z - 0.176 + 0.096 * j,
                0.335,
                0.043,
                0.016,
                0.022,
            )
            slot.rotation_euler.z = pi * 0.5
    rotate(start, (x, y, z), -angle * screen_turn)


def leaf(p, q, span, color, twist, arch):
    """Cupped, gently curled leaf with a raised silk midrib."""
    p, q = Vector(p), Vector(q)
    stem = (q - p).normalized()
    across = stem.cross(Vector((0, -1, 0.28))).normalized()
    normal = across.cross(stem).normalized()
    surface = []
    polys = []
    vein = []
    for u in range(15):
        t = 0.008 + 0.986 * u / 14
        origin = p.lerp(q, t) + Vector((0, -arch * 0.74, arch)) * sin(pi * t)
        vein.append(origin + normal * 0.018)
        amp = span * (sin(pi * t) ** 0.68) * (1.2 - 0.45 * t)
        for j in range(9):
            r = j / 4 - 1
            surface.append(
                origin
                + amp
                * (
                    across * r
                    + normal * (0.39 * abs(r) - 0.522 * r * r + twist * r * (1.4 - t))
                )
            )
            if j and u:
                i = len(surface) - 1
                polys.append((i - 10, i - 9, i, i - 1))
    obj = mesh("Rose leaf", color, surface, polys)
    solid = obj.modifiers.new("Fold", "SOLIDIFY")
    solid.thickness = 0.028
    solid.offset = 0
    a.smooth(obj, 0.011)
    sweep(petal, [(*vein[i], 1 - i / 14) for i in (0, 4, 8, 13)], 0.015)


def plant(x, y, z, style, angle, pot):
    start = begin()
    # Small round pot, soil and a rolled lip.
    ball(pot, 0, 0, 0.188, 0.284, 0.284, 0.218)
    coin(pot, 0, 0, 0.206, 0.271, 0.373, bevel=0.117)
    coin(pot, 0, 0, 0.354, 0.237, 0.093, bevel=0.044)
    coin(espresso, 0, 0, 0.393, 0.184, 0.018)
    plants = [
        [
            (-0.08, 0.93, -0.48, 0.82),
            (0.06, 1.126, 0.457, 0.98),
            (-0.035, 1.254, -0.355, 1.24),
            (0.06, 0.732, 0.433, 0.593),
        ],
        [
            (-0.057, 0.762, -0.387, 0.55),
            (0.058, 0.881, 0.483, 0.753),
            (-0.085, 0.99, -0.537, 1.185),
            (0.05, 1.112, 0.316, 1.388),
            (0.004, 0.924, 0.309, 0.904),
        ],
        [
            (-0.088, 0.735, -0.54, 0.681),
            (0.046, 0.765, 0.468, 0.544),
            (-0.048, 0.78, -0.314, 1.152),
            (0.012, 0.841, 0.372, 1.105),
            (0.04, 1.042, 0.044, 1.367),
        ],
        [
            (-0.065, 0.89, -0.477, 1.171),
            (0.041, 0.69, 0.499, 0.923),
            (0.032, 1.103, 0.432, 1.332),
        ],
        [
            (-0.092, 0.702, -0.566, 0.553),
            (0.07, 0.762, 0.576, 0.593),
            (-0.105, 0.947, -0.523, 0.94),
            (0.108, 0.989, 0.501, 1.031),
            (-0.016, 1.101, -0.244, 1.374),
        ],
    ]
    for i, (sx, sz, ex, ez) in enumerate(plants[style]):
        depth = (i % 3 - 1) * 0.136
        anchor = (sx, depth, sz)
        sweep(red, [(0, 0, 0.354), (sx * 0.64, depth * 0.57, sz * 0.79), anchor], 0.022)
        leaf(
            anchor,
            (ex, depth - 0.091, ez),
            0.163 if style != 3 else 0.185,
            [rose, red, petal, rose, rose][i],
            (-1) ** i * 0.328,
            0.086 if sz > ez else 0.04,
        )
    rotate(start, (0, 0, 0), -angle)
    move(start, x, y, z, scale=0.933)


def keyboard():
    # Match the compact cream keyboard and oversized space bar in the rooms illustration.
    pad(biscuit_rose, 0, -0.026, 1.466, 1.573, 0.681, 0.109, 0.15, 0.052)
    pad(tea, 0, -0.026, 1.511, 1.454, 0.583, 0.04, 0.111, 0.019)
    for row in range(3):
        layout = [1, 1, 4, 1, 1] if row == 0 else [1] * 8
        x = -0.704
        for units in layout:
            w = units * 0.176
            pad(
                milk,
                x + 0.5 * w,
                -0.209 + 0.184 * row,
                1.556,
                w - 0.018,
                0.163,
                0.096,
                0.048,
                0.038,
            )
            x += w
    ball(sand, 0.973, -0.047, 1.479, 0.113, 0.179, 0.086)


def furniture(kind, top, base):
    # Top and drawers have the same soft bevels as the paired rooms on the page.
    pad(
        top,
        0,
        0.492,
        1.298,
        4.238,
        1.902,
        0.24,
        [0.43, 0.66, 0.478, 0.415, 0.713][kind],
        0.111,
    )
    for side in (-1, 1):
        x = 1.477 * side
        if kind == 0 or (kind == 1 and side == -1) or (kind == 3 and side == 1):
            pad(base, x, 0.513, 0.596, 0.916, 1.585, 1.204, 0.217, 0.126)
            for k in range(2):
                rounded(
                    top, x, -0.267, 0.344 + 0.512 * k, 0.747, 0.484, 0.12, 0.102, 0.04
                )
                rounded(
                    rosewood,
                    x,
                    -0.34,
                    0.393 + 0.512 * k,
                    0.341,
                    0.089,
                    0.062,
                    0.045,
                    0.023,
                )
        elif kind == 2:
            pad(base, x, 0.497, 0.607, 0.412, 1.514, 1.221, 0.198, 0.102)
        else:
            for y in (0.018, 0.994):
                coin(base, x, y, 0.61, 0.191, 1.22, bevel=0.064)


def seat(idle, cover, accent, angle):
    start = begin()
    y = -1.52 if idle else -1.15
    for i in range(5):
        t = i * 2 * pi / 5
        dx = 0.49 * cos(t)
        dy = 0.49 * sin(t)
        ball(accent, dx, y + dy, 0.093, 0.102, 0.102, 0.095)
        rod(rosewood, (0, y, 0.255), (dx, y + dy, 0.172), 0.044)
    coin(rosewood, 0, y, 0.514, 0.072, 0.611)
    coin(accent, 0, y, 0.242, 0.15, 0.139, bevel=0.043)
    pad(accent, 0, y, 0.838, 1.158, 1.087, 0.244, 0.42, 0.12)
    rod(rosewood, (0, y - 0.435, 0.776), (0, y - 0.53, 1.4), 0.079)
    rounded(cover, 0, y - 0.492, 1.446, 1.13, 0.84, 0.304, 0.317, 0.14)
    if idle:
        rotate(start, (0, y, 0), -angle * 0.72)


def workstation(
    idle, angle, shell, desk, wood, leafage, form, case, mode, chair, shirt
):
    i = begin()
    furniture(desk, wood, shell)
    computer(idle, form, case, angle, mode)
    keyboard()
    side = 1 if angle < 0 else -1
    plant(side * 1.566, 0.558, 1.419, leafage, angle, case)
    a.shell = rose
    a.volumes(-side * 1.609, 0.411, 1.418, 2, True)
    if n in (7, 12):
        lamp(-side)
    if n in (8, 12, 15, 18, 20):
        conduit(-side)
    if n in (7, 10, 11, 14, 16, 19):
        mat_under_chair(petal if n in (7, 16) else sand)
    a.sweater = shirt
    seat(idle, case, chair, angle)
    if not idle:
        a.worker()
    rotate(i, (0, -0.235, 0), angle)


def lamp(side):
    """Small reading lamp inspired by the pink shade in the left room."""
    x = side * 1.823
    y = 0.946
    pad(sand, x, y, 1.48, 0.39, 0.433, 0.138, 0.17, 0.057)
    sweep(
        milk,
        [
            (x, y, 1.498),
            (x + 0.072 * side, y + 0.071, 2.051),
            (x, y, 2.575),
            (x - 0.375 * side, y - 0.07, 2.711),
            (x - 0.507 * side, y - 0.201, 2.534),
        ],
        0.073,
    )
    x -= 0.507 * side
    y -= 0.2
    ball(berry, x, y, 2.437, 0.298, 0.288, 0.228)
    coin(acrylic, x, y, 2.392, 0.31, 0.088, bevel=0.04)
    ball(creamlight, x, y, 2.334, 0.138, 0.132, 0.104)
    a.light(x, y - 0.135, 2.228, 6, (1, 0.333, 0.117), 0.223, False)


def conduit(side):
    # A single cord picks up the tree's luminous cable.
    x = side * 1.06
    sweep(
        neon,
        [
            (side * 0.544, 0.93, 1.542),
            (x, 1.019, 1.477),
            (x - 0.045 * side, 0.22, 1.451),
            (x, -0.412, 1.431),
            (x, -0.552, 0.889),
            (0.938 * side, -0.69, 0.307),
            (0.936 * side, -0.898, 0.049),
            (1.148 * side, -1.214, 0.024),
            (1.284 * side, -1.828, 0.025),
            (1.456 * side, -2.269, 0.03),
        ],
        0.026,
    )
    glow(x, -0.559, 1.282, 1.26, 0.174)
    glow(x, -1.316, 0.113, 1.21, 0.214)
    coin(brass, 1.456 * side, -2.269, 0.019, 0.093, 0.036)


def mat_under_chair(color):
    # Felt pad on the plinth, like the small rug in the rooms illustration.
    ob = coin(color, 0, -1.195, 0.015, 1.083, 0.043, bevel=0.02)
    ob.scale.x = 1.125
    ob.scale.y = 1.12


def disc(casing, deck, rx=2.908, ry=2.841, h=0.843):
    for m, r, z, thickness, bevel in [
        (casing, 1, -h / 2, h, 0.165),
        (deck, 1.014, -0.075, 0.159, 0.075),
    ]:
        ob = coin(m, 0, -0.115, z, rx * r, thickness, bevel=bevel)
        ob.scale.y = ry / rx


def arc_piece(u, v, r, z, material, radius, y=-0.115):
    tube(
        material,
        [
            (r * sin(u + (v - u) * j / 24), y - r * cos(u + (v - u) * j / 24), z)
            for j in range(25)
        ],
        radius,
    )


def bezel(i, count, x, y, z, shape):
    on = i < count
    if shape == 0:
        jewel(x, y, z, on, 0.172, dusk, copper)
    elif shape == 1:
        rounded(copper, x, y, z, 0.396, 0.393, 0.083, 0.109)
        rounded(
            led if on else chocolate, x, y - 0.053, z, 0.314, 0.315, 0.138, 0.085, 0.057
        )
    elif shape == 2:
        rounded(rosewood, x, y, z, 0.452, 0.572, 0.08, 0.204, 0.03)
        rounded(led if on else terra, x, y - 0.048, z, 0.353, 0.48, 0.109, 0.171, 0.036)
    else:
        ball(led if on else claret, x, y - 0.029, z, 0.191, 0.089, 0.194)
    if on and shape != 0:
        glow(x, y - 0.214, z, 2, 0.164)


def alcove(n):
    # A few wider crops include part of the rounded room from the page.
    if n == 13:
        # Warm ceramic arch, open in the middle.
        path = [(-2.422, 1.488, 0.038), (-2.422, 1.488, 2.794)]
        path.extend(
            [
                (
                    -1.742 + 0.681 * cos(pi - i * pi / 48),
                    1.488,
                    2.794 + 0.681 * sin(pi - i * pi / 48),
                )
                for i in range(25)
            ]
        )
        path.extend(
            [
                (
                    1.742 + 0.681 * cos(pi / 2 - i * pi / 48),
                    1.488,
                    2.794 + 0.681 * sin(pi / 2 - i * pi / 48),
                )
                for i in range(25)
            ]
        )
        path.append((2.422, 1.488, 0.038))
        tube(sand, path, 0.145)
        tube(biscuit_rose, [(x, y + 0.18, z) for x, y, z in path], 0.166)
        for j, x in enumerate([1.51, 1.79, 2.08]):
            sweep(
                red,
                [
                    (2.026, 1.392, 3.487),
                    (x, 1.283, 3.19),
                    (x, 1.294, 3.064 - 0.137 * j),
                ],
                0.022,
            )
            for k in [-1, 1]:
                leaf(
                    (x, 1.266, 3.169 - 0.13 * j),
                    (x + k * 0.198, 1.203, 2.93 - 0.123 * j),
                    0.115,
                    rose,
                    0.38 * k,
                    0.064,
                )
    if n == 14:
        # Soft arched studio with a warm window behind the desk.
        rounded(biscuit_rose, 0, 1.697, 1.793, 5.154, 3.728, 0.53, 0.87, 0.123)
        rounded(mulberry, 0, 1.416, 1.769, 4.764, 3.438, 0.181, 0.7, 0.068)
        for k in (-1, 1):
            x = k * 1.765
            rounded(tea, x, 1.293, 2.211, 0.931, 1.577, 0.129, 0.405, 0.034)
            rounded(a.glass, x, 1.221, 2.211, 0.789, 1.414, 0.055, 0.353, 0.021)
            rounded(sand, x, 1.171, 2.21, 0.066, 1.417, 0.082, 0.029, 0.028)
            rounded(sand, x, 1.161, 2.219, 0.831, 0.066, 0.083, 0.029, 0.028)
            a.light(x, 1.065, 2.382, 12, (1, 0.393, 0.118), 0.44, False)
    if n == 17:
        # The luminous halo stays behind the desk in both states.
        tube(
            petal,
            [
                (2.589 * cos(pi * i / 96), 1.181, 1.058 + 2.55 * sin(pi * i / 96))
                for i in range(97)
            ],
            0.122,
        )
        tube(
            neon,
            [
                (2.589 * cos(pi * i / 96), 1.059, 1.058 + 2.55 * sin(pi * i / 96))
                for i in range(97)
            ],
            0.032,
        )
        for k in (-1, 1):
            coin(petal, 2.589 * k, 1.181, 0.539, 0.122, 1.094)
            tube(neon, [(k * 2.589, 1.059, 1.059), (k * 2.589, 1.059, 0.036)], 0.032)
            glow(k * 1.63, 1.044, 2.531, 18, 0.768)
    if n == 19:
        # A freestanding fluted screen and book shelf.
        rounded(rosewood, 0, 1.67, 1.743, 5.069, 3.579, 0.422, 0.803, 0.187)
        rounded(terra, 0, 1.42, 1.729, 4.792, 3.308, 0.149, 0.691, 0.056)
        for k in range(-11, 12):
            rounded(
                terra,
                k * 0.193,
                1.354,
                1.601,
                0.173,
                3.061 - 0.341 * (k / 11) ** 8,
                0.118,
                0.078,
                0.044,
            )
        pad(milk, -1.446, 1.093, 2.459, 1.629, 0.521, 0.143, 0.152, 0.066)
        a.volumes(-1.946, 1.117, 2.53, 4)
        ball(creamlight, -1.177, 1.101, 2.729, 0.192, 0.191, 0.208)
        a.light(-1.177, 1.02, 2.729, 4, (1, 0.246, 0.051), 0.193, False)
    if n in (16, 20):
        # Organic ceramic sides, with the same broad leaves as the desk pot.
        for side in [-1, 1]:
            x = 2.324 * side
            h = 0.959 if n == 16 else 1.56
            sweep(
                tea,
                [
                    (x, 1.319, 0.024, 1.5),
                    (1.947 * side, 1.093, h * 0.668),
                    (x, 0.948, h, 0.44),
                ],
                0.077,
            )
            for k in range(3):
                q = side * (2.729 if k != 1 else 1.691)
                leaf(
                    ((2.282 - 0.13 * k) * side, 1.053, h - 0.256 * k),
                    (q, 0.956, h * (1.51 - 0.303 * k)),
                    0.222,
                    [petal, red, rose][k],
                    side * 0.26,
                    0.133,
                )


def station(body, lid, width=5.62, depth=4.84, h=0.935, r=0.624, trim=None):
    pad(body, 0, -0.23, -h * 0.5, width, depth, h, r, 0.153)
    if trim:
        pad(trim, 0, -0.23, -0.18, width + 0.03, depth + 0.031, 0.052, r, 0.023)
    pad(lid, 0, -0.23, -0.092, width + 0.062, depth + 0.069, 0.189, r + 0.014, 0.092)
    return -0.23 - depth / 2


def jewel(x, y, z, lit, r=0.157, material=rosewood, rim=brass):
    face(rim, x, y, z, 1.311 * r, 0.053)
    face(chocolate, x, y - 0.023, z, 1.104 * r, 0.04)
    ball(led if lit else material, x, y - 0.042, z, r, 0.063, r)
    if lit:
        glow(x, y - 0.198, z, 1.98, 0.142)


def apron(idle, n):
    count = 4 if idle else 1
    if n == 1:
        y = station(sand, milk)
        for i in range(8):
            jewel((i - 3.5) * 0.572, y, -0.516, i < count)
    elif n == 2:
        # A line of leaves on the same pink conductor as the network tree.
        y = station(biscuit_rose, sand, h=1, r=0.83)
        sweep(rosewood, [(-2.18, y, -0.71), (0, y, -0.73), (2.18, y, -0.71)], 0.027)
        sweep(
            neon,
            [(-2.18, y - 0.025, -0.705), ((count - 4) * 0.544, y - 0.025, -0.722)],
            0.014,
        )
        for i in range(8):
            x = (i - 3.5) * 0.544
            on = i < count
            mat = led if on else terra
            sweep(
                mat,
                [
                    (x - 0.116, y - 0.025, -0.72),
                    (x - 0.062, y - 0.03, -0.578),
                    (x + 0.041, y - 0.035, -0.45),
                ],
                0.026,
            )
            b = ball(mat, x, y - 0.035, -0.478, 0.118, 0.087, 0.212)
            b.rotation_euler.y = 0.761
            sweep(
                peachlight if on else rosewood,
                [
                    (x - 0.091, y - 0.115, -0.576, 0.74),
                    (x, y - 0.116, -0.474),
                    (x + 0.125, y - 0.051, -0.343, 0.074),
                ],
                0.015,
            )
            if on:
                glow(x, y - 0.198, -0.457, 2, 0.208)
    elif n == 3:
        y = station(acrylic, petal, r=0.831, h=0.944, trim=copper)
        rounded(berry, 0, y, -0.528, 4.291, 0.534, 0.077, 0.257, 0.032)
        rounded(claret, 0, y - 0.047, -0.528, 4.193, 0.458, 0.069, 0.219, 0.03)
        for i in range(8):
            x = (i - 3.5) * 0.502
            rounded(
                led if i < count else dusk,
                x,
                y - 0.083,
                -0.519,
                0.382,
                0.276,
                0.095,
                0.136,
                0.046,
            )
            if i < count:
                glow(x, y - 0.247, -0.526, 2, 0.171)
    elif n == 4:
        y = station(espresso, rosewood, h=1.009, r=0.51, trim=brass)
        for i in range(8):
            x = (i - 3.5) * 0.533
            rounded(copper, x, y, -0.564, 0.192, 0.549, 0.083, 0.096, 0.031)
            rounded(
                led if i < count else chocolate,
                x,
                y - 0.04,
                -0.564,
                0.143,
                0.481,
                0.061,
                0.081,
                0.026,
            )
            if i < count:
                glow(x, y - 0.197, -0.548, 2, 0.138)
        for k in (-1, 1):
            for i in range(3):
                rounded(
                    brass,
                    k * (2.146 + i * 0.096),
                    y,
                    -0.561,
                    0.029,
                    0.307,
                    0.036,
                    0.015,
                    0.013,
                )
    elif n == 5:
        # Eight little mechanical keys extending the keyboard language.
        y = station(biscuit_rose, milk, r=0.714, h=0.866)
        rounded(rosewood, 0, y, -0.511, 4.307, 0.541, 0.101, 0.169, 0.047)
        for i in range(8):
            x = (i - 3.5) * 0.514
            rounded(
                led if i < count else milk,
                x,
                y - 0.081,
                -0.504,
                0.461,
                0.413,
                0.185,
                0.108,
                0.084,
            )
            rounded(
                peachlight if i < count else sand,
                x,
                y - 0.177,
                -0.555,
                0.179,
                0.053,
                0.021,
                0.029,
                0.008,
            )
            if i < count:
                glow(x, y - 0.284, -0.551, 0.9, 0.172)
    elif n == 6:
        y = station(terra, biscuit_rose, r=0.596, h=0.804, trim=brass)
        rounded(espresso, 0, y, -0.445, 4.608, 0.273, 0.126, 0.13, 0.053)
        for i in range(8):
            x = (i - 3.5) * 0.536
            rounded(
                led if i < count else dusk,
                x,
                y - 0.069,
                -0.444,
                0.491,
                0.134,
                0.052,
                0.061,
                0.023,
            )
            if i < count:
                glow(x, y - 0.225, -0.446, 2.26, 0.174)

    elif n == 7:
        disc(terra, sand, h=0.926)
        for i in range(8):
            theta = (i - 3.5) * 0.195
            j = begin()
            bezel(i, count, 0, -2.957, -0.52, 0)
            rotate(j, (0, -0.115, 0), theta * 180 / pi)
    elif n == 8:
        y = station(mulberry, petal, h=1.056, r=0.853, trim=copper)
        # A die in the centre with four contacts fanning out on each side.
        a.chip(0, y - 0.02, -0.574, 0.589)
        for i in range(8):
            d = -1 if i < 4 else 1
            rank = 3 - i if i < 4 else i - 4
            x = (0.709 + rank * 0.464) * d
            z = -0.574 + 0.145 * (-1) ** rank
            bezel(i, count, x, y - 0.016, z, 3)
            if rank:
                prev = (0.709 + (rank - 1) * 0.464) * d
                tube(
                    copper,
                    [
                        (prev, y - 0.018, -1.148 - z),
                        ((prev + x) / 2, y - 0.018, -1.148 - z),
                        (x, y - 0.018, z),
                    ],
                    0.016,
                )
    elif n == 9:
        y = station(rosewood, sand, h=0.975, r=0.733)
        rounded(tea, 0, y, -0.562, 4.684, 0.602, 0.117, 0.237, 0.038)
        for i in range(8):
            x = (i - 3.5) * 0.539
            face(chocolate, x, y - 0.038, -0.572, 0.219, 0.119)
            face(led if i < count else espresso, x, y - 0.102, -0.571, 0.18, 0.033)
            for k in range(3):
                rounded(
                    brass,
                    x,
                    y - 0.133,
                    -0.571 + (k - 1) * 0.083,
                    0.36,
                    0.024,
                    0.025,
                    0.012,
                    0.009,
                )
            if i < count:
                glow(x, y - 0.233, -0.577, 1.42, 0.138)
    elif n == 10:
        y = station(espresso, biscuit_rose, h=0.867, r=0.668)
        # A continuous edge of modular ceramic tiles.
        for i in range(8):
            x = (i - 3.5) * 0.579
            on = i < count
            rounded(
                led if on else milk, x, y, -0.467, 0.543, 0.631, 0.393, 0.197, 0.113
            )
            for k in range(3):
                rounded(
                    peachlight if on else tea,
                    x + (k - 1) * 0.084,
                    y - 0.199,
                    -0.455,
                    0.041,
                    0.184,
                    0.023,
                    0.017,
                )
            if on:
                glow(x, y - 0.32, -0.399, 1.4, 0.219)
    elif n == 11:
        # Disc with an illuminated segment along each eighth of the front.
        disc(mulberry, petal, h=0.811)
        for i in range(8):
            t = (i - 3.5) * 0.201
            arc_piece(t - 0.09, t + 0.09, 2.863, -0.447, brass, 0.107)
            arc_piece(
                t - 0.081, t + 0.081, 2.918, -0.445, led if i < count else claret, 0.086
            )
            if i < count:
                glow(3.091 * sin(t), -0.115 - 3.091 * cos(t), -0.423, 1.89, 0.239)
    elif n == 12:
        y = station(biscuit_rose, sand, h=0.897, r=0.751, trim=brass)
        for i in range(8):
            x = (i - 3.5) * 0.564
            j = begin()
            bezel(i, count, x, y, -0.503, 1)
            rotate(j, (x, y, -0.503), 45, "Y")

    elif n == 13:
        y = station(sand, biscuit_rose, r=0.598, h=0.964)
        for i in range(8):
            x = (i - 3.5) * 0.558
            # Tiny recessed arched lightboxes with a ceramic sill.
            rounded(tea, x, y, -0.538, 0.441, 0.589, 0.075, 0.208, 0.034)
            rounded(
                led if i < count else rosewood,
                x,
                y - 0.033,
                -0.548,
                0.34,
                0.479,
                0.067,
                0.17,
                0.032,
            )
            rounded(sand, x, y - 0.052, -0.752, 0.456, 0.115, 0.135, 0.047, 0.047)
            if i < count:
                glow(x, y - 0.23, -0.507, 2.32, 0.173)
    elif n == 14:
        y = station(mulberry, biscuit_rose, h=0.996, trim=copper)
        for i in range(8):
            x = (i - 3.5) * 0.552
            # An eight-segment display made from thin instrument markings.
            for k in range(4):
                rounded(
                    led if i < count else a.ash,
                    x,
                    y - 0.013,
                    -0.736 + k * 0.128,
                    0.368,
                    0.078,
                    0.071,
                    0.041,
                    0.029,
                )
            if i < count:
                glow(x, y - 0.153, -0.581, 0.87, 0.148)
    elif n == 15:
        y = station(tea, sand, h=1.103, r=0.596, trim=brass)
        # Two banks of four sit either side of a small die.
        rounded(rosewood, 0, y, -0.597, 4.712, 0.835, 0.079, 0.246, 0.038)
        rounded(espresso, 0, y - 0.033, -0.597, 4.621, 0.75, 0.081, 0.205, 0.037)
        a.chip(0, y - 0.091, -0.594, 0.442)
        for i in range(8):
            x = (-1.74, -1.094, 1.094, 1.74)[i // 2]
            z = -0.452 - (i % 2) * 0.309
            rounded(
                led if i < count else dusk,
                x,
                y - 0.096,
                z,
                0.56,
                0.231,
                0.111,
                0.083,
                0.046,
            )
            if i < count:
                glow(x, y - 0.223, z, 1.89, 0.14)
    elif n == 16:
        disc(biscuit_rose, milk, h=0.976)
        for i in range(8):
            t = (i - 3.5) * 0.207
            j = begin()
            bezel(i, count, 0, -2.955, -0.558, 2)
            rotate(j, (0, -0.115, 0), t * 180 / pi)
    elif n == 17:
        y = station(orchid, petal, h=0.914, r=0.751, trim=acrylic)
        for i in range(8):
            x = (i - 3.5) * 0.536
            face(mulberry, x, y, -0.52, 0.221, 0.067)
            tube(
                led if i < count else a.ash,
                [
                    (
                        x + 0.154 * cos(j * pi / 24),
                        y - 0.036,
                        -0.52 + 0.154 * sin(j * pi / 24),
                    )
                    for j in range(49)
                ],
                0.049,
            )
            if i < count:
                glow(x, y - 0.181, -0.519, 1.54, 0.141)
    elif n == 18:
        y = station(espresso, terra, h=0.893, r=0.563, trim=brass)
        for i in range(8):
            x = (i - 3.5) * 0.528
            # Rose-gold plungers, active ones rise like keys.
            top = -0.378 if i < count else -0.587
            rounded(brass, x, y, -0.527, 0.392, 0.588, 0.073, 0.19, 0.022)
            rounded(chocolate, x, y - 0.047, -0.527, 0.347, 0.535, 0.093, 0.17, 0.038)
            ball(led if i < count else a.ash, x, y - 0.116, top, 0.156, 0.079, 0.159)
            if i < count:
                glow(x, y - 0.303, top, 1.361, 0.145)
    elif n == 19:
        y = station(terra, sand, r=0.719, h=0.84)
        # Each segment is carved into the edge of the base.
        for k in (-1, 1):
            rounded(brass, 0, y, -0.461 + k * 0.215, 4.481, 0.027, 0.029, 0.014)
        for i in range(8):
            x = (i - 3.5) * 0.546
            rounded(rosewood, x, y, -0.467, 0.476, 0.298, 0.064, 0.102, 0.023)
            rounded(
                led if i < count else espresso,
                x,
                y - 0.034,
                -0.467,
                0.354,
                0.159,
                0.071,
                0.064,
                0.031,
            )
            if i < count:
                glow(x, y - 0.219, -0.454, 1.58, 0.173)
    elif n == 20:
        y = station(sand, milk, r=0.723, h=1.016)
        # Branches grow from a luminous root, with exactly eight buds.
        for j in (-1, 1):
            sweep(
                rosewood,
                [
                    (0, y, -0.85),
                    (j * 0.634, y - 0.015, -0.747),
                    (j * 1.243, y - 0.015, -0.727),
                    (j * 2.11, y, -0.467),
                ],
                0.048,
            )
        for i in range(8):
            x = (i - 3.5) * 0.543
            z = -0.428 - 0.111 * (i % 2)
            bottom = -0.786 + (abs(x) / 2.26) ** 3 * 0.34
            sweep(rosewood, [(x - 0.126, y - 0.007, bottom), (x, y - 0.018, z)], 0.032)
            ball(led if i < count else rosewood, x, y - 0.047, z, 0.158, 0.137, 0.154)
            if i < count:
                glow(x, y - 0.24, z, 2, 0.143)


# Angle, supports, desk design, desktop, plant, CRT model, shell, display,
# upholstery, jumper and camera elevation. No choice depends on presence.
styles = {
    1: (44, sand, 0, milk, 0, 0, sand, 0, petal, red, 14),
    2: (-34, terra, 4, sand, 1, 2, milk, 3, rose, red, 17),
    3: (36, biscuit_rose, 1, petal, 3, 1, milk, 2, rose, mulberry, 20),
    4: (-47, tea, 2, milk, 2, 3, sand, 0, rose, rose, 11),
    5: (49, petal, 3, milk, 4, 0, sand, 1, petal, orchid, 18),
    6: (-40, biscuit_rose, 0, sand, 1, 1, milk, 3, terra, red, 13),
    7: (37, milk, 4, biscuit_rose, 3, 0, sand, 3, rose, red, 16),
    8: (-48, mulberry, 3, biscuit_rose, 1, 2, milk, 2, rose, rose, 18),
    9: (50, terra, 2, milk, 2, 1, sand, 0, terra, red, 13),
    10: (-38, sand, 0, milk, 4, 3, sand, 1, petal, rose, 22),
    11: (-45, biscuit_rose, 1, petal, 0, 0, milk, 0, orchid, red, 12),
    12: (35, sand, 4, milk, 1, 1, biscuit_rose, 2, coral, red, 15),
    13: (39, milk, 1, sand, 2, 0, sand, 3, petal, red, 12),
    14: (-36, sand, 3, sand, 3, 3, milk, 0, rose, rose, 10),
    15: (52, milk, 0, biscuit_rose, 0, 3, milk, 2, rose, mulberry, 15),
    16: (-43, biscuit_rose, 4, petal, 2, 2, sand, 0, terra, red, 19),
    17: (44, orchid, 2, petal, 1, 0, milk, 0, rose, rose, 12),
    18: (-34, terra, 0, sand, 2, 1, milk, 1, coral, red, 23),
    19: (-42, biscuit_rose, 1, milk, 4, 2, sand, 3, petal, mulberry, 12),
    20: (39, sand, 3, milk, 0, 0, sand, 0, rose, red, 14),
}

if __name__ == "__main__":
    for n in map(int, args or range(1, 21)):
        angle, legs, desk, top, plant_style, form, body, mode, chair, shirt, pitch = (
            styles[n]
        )

        def build(idle):
            workstation(
                idle,
                angle,
                legs,
                desk,
                top,
                plant_style,
                form,
                body,
                mode,
                chair,
                shirt,
            )
            apron(idle, n)
            alcove(n)

        for idle in (False, True):
            if os.getenv("STATE") and os.getenv("STATE") != (
                "idle" if idle else "work"
            ):
                continue
            framed = n in (13, 14, 17, 19)
            width = 6.426 if framed else 6.166 + max(0, pitch - 14) * 0.034
            centre = (0, -0.48, 1.337 if framed else 1.176)
            a.capture(
                f"{n:02}-{'idle' if idle else 'work'}",
                lambda: build(idle),
                width,
                centre,
                0,
                pitch,
                1060,
                972,
                nightlight=n in (14, 17, 19),
            )
