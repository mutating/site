"""Original office miniatures for Compute. Build the human and the workstation as one physical scene."""

import math
import os
import sys
from pathlib import Path

import bpy
from mathutils import Vector

out = Path(os.environ["RENDERS"])
out.mkdir(exist_ok=True, parents=True)
chosen = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
scene = bpy.context.scene
bpy.ops.object.select_all(action="SELECT")
bpy.ops.object.delete(use_global=False)
scene.render.engine = "CYCLES"
scene.render.resolution_percentage = int(os.getenv("SCALE", 100))
scene.render.film_transparent = True
scene.render.image_settings.file_format = "PNG"
scene.render.image_settings.color_mode = "RGBA"
scene.render.threads_mode = "FIXED"
scene.render.threads = 7
scene.cycles.samples = int(os.getenv("SAMPLES", 20))
scene.cycles.max_bounces = 6
scene.cycles.use_denoising = True
scene.view_settings.view_transform = "AgX"
scene.view_settings.look = "AgX - Medium High Contrast"
scene.view_settings.exposure = -0.58
env = scene.world.node_tree.nodes.get("Background")
env.inputs["Color"].default_value = (0.46, 0.34, 0.32, 1)
env.inputs["Strength"].default_value = 0.68


def mat(name, rgb, grain=False, rough=0.36, light=0, metal=0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nodes = m.node_tree.nodes
    link = m.node_tree.links.new
    shader = nodes.get("Principled BSDF")
    shader.inputs["Base Color"].default_value = (*rgb, 1)
    shader.inputs["Roughness"].default_value = rough
    shader.inputs["Metallic"].default_value = metal
    if light:
        shader.inputs["Emission Color"].default_value = (*rgb, 1)
        shader.inputs["Emission Strength"].default_value = light
    if grain:
        co = nodes.new("ShaderNodeTexCoord")
        noise = nodes.new("ShaderNodeTexNoise")
        noise.inputs["Scale"].default_value = 84
        noise.inputs["Detail"].default_value = 2
        ramp = nodes.new("ShaderNodeValToRGB")
        for index, stop in enumerate(ramp.color_ramp.elements):
            stop.color = tuple(x * (0.58 + 0.62 * index) for x in rgb) + (1,)
            stop.position = 0.26 + 0.48 * index
        bump = nodes.new("ShaderNodeBump")
        bump.inputs["Strength"].default_value = 0.53
        bump.inputs["Distance"].default_value = 0.016
        link(co.outputs["Object"], noise.inputs["Vector"])
        link(noise.outputs["Fac"], ramp.inputs["Fac"])
        link(ramp.outputs["Color"], shader.inputs["Base Color"])
        link(noise.outputs["Fac"], bump.inputs["Height"])
        link(bump.outputs["Normal"], shader.inputs["Normal"])
    return m


ivory = mat("Ivory", (1, 0.843, 0.658), True, 0.51)
clay = mat("Sand", (0.858, 0.552, 0.387), True, 0.5)
cocoa = mat("Gasket", (0.335, 0.131, 0.108), True, 0.55)
night = mat("Screen", (0.04, 0.008, 0.03), False, 0.255)
matte = mat("Ink", (0.062, 0.015, 0.03), True, 0.57)
nectar = mat("Coral", (1, 0.249, 0.213), True, 0.35)
blush = mat("Pink", (0.975, 0.371, 0.442), True, 0.43)
pink = mat("Raspberry", (0.64, 0.006, 0.12), True, 0.34)
berry = mat("Candy", (0.782, 0.002, 0.129), False, 0.185)
rose = mat("Neon", (1, 0.004, 0.163), False, 0.235, 1.6)
apricot = mat("Light", (1, 0.488, 0.303), False, 0.23, 1.6)
ink = mat("Etch", (0.178, 0.044, 0.056), False, 0.27)
metal = mat("Rose gold", (0.837, 0.37, 0.213), False, 0.235, metal=0.75)
paper = mat("Paper", (1, 0.876, 0.747), False, 0.56)
all_parts = []


def add(m, rot=(0, 0, 0)):
    a = bpy.context.object
    a.rotation_euler = tuple(math.radians(t) for t in rot)
    a.data.materials.append(m)
    all_parts.append(a)
    for p in a.data.polygons:
        p.use_smooth = True
    return a


def smooth(a, r):
    b = a.modifiers.new("Round edges", "BEVEL")
    b.width = r
    b.segments = 8
    b.harden_normals = True
    a.modifiers.new("Face normals", "WEIGHTED_NORMAL")
    return a


def block(m, x, y, z, w, d, h, r=0.07, rot=(0, 0, 0)):
    bpy.ops.mesh.primitive_cube_add(size=1, location=(x, y, z))
    a = add(m, rot)
    for p in a.data.vertices:
        p.co = Vector((p.co.x * w, p.co.y * d, p.co.z * h))
    return smooth(a, min(r, 0.497 * min(w, d, h)))


def coin(m, x, y, z, r, h, axis=(0, 0, 0), bevel=0.03):
    bpy.ops.mesh.primitive_cylinder_add(
        vertices=48, radius=r, depth=h, location=(x, y, z)
    )
    return smooth(add(m, axis), min(r * 0.48, h * 0.49, bevel))


def ball(m, x, y, z, w, d, h, angle=0):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=44, ring_count=26, location=(x, y, z))
    a = add(m, (0, 0, angle))
    a.scale = (w, d, h)
    return a


def tube(m, xyz, r):
    curve = bpy.data.curves.new("Bend", "CURVE")
    curve.dimensions = "3D"
    curve.bevel_depth = r
    curve.bevel_resolution = 6
    curve.use_fill_caps = True
    sp = curve.splines.new("POLY")
    sp.points.add(len(xyz) - 1)
    for pt, v in zip(sp.points, xyz):
        pt.co = (*v, 1)
    obj = bpy.data.objects.new("Tube", curve)
    bpy.context.collection.objects.link(obj)
    curve.materials.append(m)
    all_parts.append(obj)
    return obj


# Scene controls
from math import cos, pi, radians, sin

from mathutils import Matrix

skin = mat("Apricot porcelain", (0.91, 0.404, 0.208), True, 0.51)
tan = mat("Ochre", (0.502, 0.174, 0.082), True, 0.55)
hair = mat("Espresso", (0.074, 0.016, 0.025), True, 0.5)
hazel = mat("Cinnamon", (0.32, 0.069, 0.026), True, 0.51)
sweater = mat("Cotton", (0.82, 0.012, 0.158), True, 0.65)
wool = mat("Cardigan", (1, 0.57, 0.302), True, 0.74)
trousers = mat("Denim", (0.093, 0.033, 0.066), True, 0.62)
pearl = mat("Porcelain", (1, 0.895, 0.74), True, 0.42)
peach = mat("Leather", (1, 0.4, 0.288), True, 0.47)
dark = mat("Graphite", (0.028, 0.012, 0.027), False, 0.39)
cherry = mat("Glazed berry", (0.96, 0.021, 0.146), False, 0.21)
display = mat("Panel", (0.023, 0.003, 0.024), False, 0.32)
neon = mat("Light emitting diodes", (1, 0.001, 0.145), False, 0.26, 3.8)
sun = mat("Lamp", (1, 0.74, 0.41), False, 0.35, 2.9)
off = mat("Unlit diode", (0.17, 0.026, 0.065), False, 0.32)
cable = mat("Pink lens", (0.94, 0.1, 0.268), False, 0.24)
plum = mat("Vinyl", (0.235, 0.043, 0.1), True, 0.57)
shell = mat("Case", (0.964, 0.682, 0.523), True, 0.62)
glass = mat("Window", (1, 0.553, 0.33), False, 0.62, 1.1)
dusk = mat("Dusk", (0.124, 0.029, 0.16), False, 0.55, 0.48)
mint = mat("Blush leaf", (0.707, 0.086, 0.174), True, 0.67)
track = mat("Inset", (0.34, 0.067, 0.083), False, 0.57)
wall = mat("Plaster", (0.964, 0.418, 0.315), True, 0.78)
board = mat("PCB", (0.132, 0.018, 0.048), True, 0.48)
screenMat = mat("Milk", (0.94, 0.784, 0.624), False, 0.5, 0.64)
gold = mat("Contacts", (0.98, 0.583, 0.216), False, 0.34, metal=0.55)
bronze = mat("Copper", (0.45, 0.16, 0.051), False, 0.42, metal=0.62)
ring = mat("Graphite glass", (0.04, 0.009, 0.018), False, 0.28)
lights = []


def light(x, y, z, energy, tint, size=4, area=True):
    bpy.ops.object.light_add(type="AREA" if area else "POINT", location=(x, y, z))
    obj = bpy.context.object
    if area:
        obj.data.shape = "DISK"
        obj.data.size = size
        obj.rotation_euler = (
            (Vector((0, 0, 1.5)) - obj.location).to_track_quat("-Z", "Y").to_euler()
        )
    else:
        obj.data.shadow_soft_size = size
        all_parts.append(obj)
    obj.data.color = tint
    obj.data.energy = energy
    return obj


def glow(x, y, z, power=8, r=0.25):
    return light(x, y, z, power, (1, 0.004, 0.149), r, False)


bpy.ops.object.camera_add()
cam = bpy.context.object
cam.data.type = "ORTHO"
scene.camera = cam
for item in [
    (-2, -5, 6, 410, (1, 0.8, 0.77), 4.5),
    (4.5, -2, 6, 515, (1, 0.871, 0.795), 5.5),
    (1.1, 4, 5, 650, (1, 0.50, 0.39), 3.8),
    (-3, 1, 1.6, 135, (1, 0.105, 0.31), 3.1),
]:
    lights.append((light(*item), item[3]))


def capture(name, model, scale, target, angle, pitch, w=1080, h=860, nightlight=False):
    if chosen and name not in chosen:
        return
    for obj in all_parts:
        bpy.data.objects.remove(obj, do_unlink=True)
    all_parts.clear()
    for j, (obj, pwr) in enumerate(lights):
        obj.data.energy = pwr * ([0.29, 0.32, 0.86, 1.4][j] if nightlight else 1)
    env.inputs["Strength"].default_value = 0.32 if nightlight else 0.72
    model()
    a, b = radians(angle), radians(pitch)
    vec = Vector((sin(a) * cos(b), -cos(a) * cos(b), sin(b)))
    cam.location = vec * 22 + Vector(target)
    cam.rotation_euler = (-vec).to_track_quat("-Z", "Y").to_euler()
    cam.data.ortho_scale = scale
    scene.render.resolution_x = w
    scene.render.resolution_y = h
    scene.render.filepath = str(out / (name + ".png"))
    bpy.ops.render.render(write_still=True)


def begin():
    return len(all_parts)


def rotate(index, p, degrees, axis="Z"):
    m = Matrix.Rotation(radians(degrees), 4, axis)
    p = Vector(p)
    for a in all_parts[index:]:
        a.location = p + m @ (a.location - p)
        a.rotation_euler = (m.to_3x3() @ a.rotation_euler.to_matrix()).to_euler()


def rod(m, p, q, r):
    v = Vector(q) - Vector(p)
    a = coin(m, *((Vector(p) + Vector(q)) / 2), r, v.length, bevel=0.018)
    a.rotation_euler = v.to_track_quat("Z", "Y").to_euler()
    return a


def rounded(m, x, y, z, w, h, depth, r, trim=0.02, floor=False):
    r = min(r, w * 0.498, h * 0.498)
    xy = []
    for j, (i, k) in enumerate([(1, 1), (-1, 1), (-1, -1), (1, -1)]):
        for f in range(10):
            a = j * pi / 2 + pi * f / 18
            xy.append((i * (w / 2 - r) + r * cos(a), k * (h / 2 - r) + r * sin(a)))
    pts = [
        (u, v, d) if floor else (u, -d, v)
        for d in (-depth / 2, depth / 2)
        for u, v in xy
    ]
    n = len(xy)
    faces = [tuple(reversed(range(n))), tuple(range(n, 2 * n))] + [
        (i, (i + 1) % n, (i + 1) % n + n, i + n) for i in range(n)
    ]
    data = bpy.data.meshes.new("Profile")
    data.from_pydata(pts, [], faces)
    data.update()
    o = bpy.data.objects.new("Soft case", data)
    bpy.context.collection.objects.link(o)
    o.location = (x, y, z)
    all_parts.append(o)
    data.materials.append(m)
    for p in data.polygons:
        p.use_smooth = True
    return smooth(o, min(depth * 0.48, trim))


def pad(m, x, y, z, w, d, h, r=0.1, bevel=0.04):
    return rounded(m, x, y, z, w, d, h, r, bevel, True)


def face(m, x, y, z, r, h=0.013):
    return coin(m, x, y, z, r, h, (90, 0, 0), 0.007)


def sweep(m, pts, r):
    path = bpy.data.curves.new("Curve", "CURVE")
    path.dimensions = "3D"
    path.bevel_depth = r
    path.bevel_resolution = 5
    path.use_fill_caps = True
    line = path.splines.new("BEZIER")
    line.bezier_points.add(len(pts) - 1)
    for p, v in zip(line.bezier_points, pts):
        p.co = v[:3]
        p.handle_left_type = p.handle_right_type = "AUTO"
        p.radius = v[3] if len(v) == 4 else 1
    a = bpy.data.objects.new("Curve", path)
    bpy.context.collection.objects.link(a)
    all_parts.append(a)
    path.materials.append(m)
    return a


def mug(x, y, z, s=0.9):
    coin(cherry, x, y, z + 0.15 * s, 0.158 * s, 0.30 * s, bevel=0.035)
    coin(ivory, x, y, z + 0.29 * s, 0.145 * s, 0.024 * s)
    coin(hair, x, y, z + 0.298 * s, 0.131 * s, 0.018 * s)
    tube(
        cherry,
        [
            (
                x + 0.14 * s + 0.106 * s * cos(t * pi / 24),
                y,
                z + 0.158 * s + 0.091 * s * sin(t * pi / 24),
            )
            for t in range(-13, 14)
        ],
        0.031 * s,
    )


def plant(x, y, z, s=1):
    coin(shell, x, y, z + 0.165 * s, 0.215 * s, 0.33 * s, bevel=0.055)
    coin(cocoa, x, y, z + 0.318 * s, 0.17 * s, 0.024)
    for j in range(9):
        a = j * 2.4
        d = 0.74 - j * 0.054
        r = 0.31 - j * 0.023
        sweep(
            [pink, nectar, mint, blush][j % 4],
            [
                (x, y, z + 0.32 * s, 0.25),
                (
                    x + 0.42 * r * s * cos(a),
                    y + 0.42 * r * s * sin(a),
                    z + s * (0.47 + 0.14 * (1 - d)),
                    0.84,
                ),
                (
                    x + r * s * cos(a),
                    y + r * s * sin(a),
                    z + s * (0.97 - 0.41 * d),
                    0.09,
                ),
            ],
            0.084 * s,
        )


def keys(x, y, z, w=1.38, d=0.48):
    pad(clay, x, y, z + 0.04, w, d, 0.08, 0.065, 0.023)
    for row in range(4):
        count = 12 if row else 6
        for col in range(count):
            dx = [1, 1, 1, 7, 1, 1][col] if row == 0 else 1
            c = col + 6 if row == 0 and col > 3 else col
            pad(
                cherry if (c == 11 and row == 2) or (c == 0 and row == 3) else ivory,
                x + ((c + 0.5 * dx) / 12 - 0.5) * (w - 0.08),
                y + (row - 1.5) * (d - 0.06) / 4,
                z + 0.089,
                ((w - 0.08) / 12) * dx - 0.012,
                (d - 0.06) / 4 - 0.014,
                0.063,
                0.023,
                0.017,
            )


def mouse(x, y, z):
    ball(ivory, x, y, z + 0.023, 0.12, 0.182, 0.078)
    ball(pink, x, y + 0.067, z + 0.096, 0.022, 0.041, 0.025)


def chip(x, y, z, s, hot=True):
    # A microprocessor with a die and eight pins, repeated in the gallery's controls.
    a = neon if hot else ivory
    b = display if hot else off
    for k in [-1, 1]:
        for i in [-1, 1]:
            block(
                a,
                x + i * 0.164 * s,
                y,
                z + k * 0.44 * s,
                s * 0.079,
                0.035,
                s * 0.184,
                0.017,
            )
            block(
                a,
                x + k * 0.44 * s,
                y,
                z + i * 0.164 * s,
                s * 0.184,
                0.035,
                s * 0.079,
                0.017,
            )
    rounded(a, x, y - 0.008, z, 0.78 * s, 0.78 * s, 0.049, 0.174 * s, 0.014)
    rounded(b, x, y - 0.031, z, 0.609 * s, 0.609 * s, 0.032, 0.117 * s, 0.011)
    rounded(a, x, y - 0.05, z, 0.38 * s, 0.38 * s, 0.03, 0.074 * s, 0.01)


def window(x, y, z, w=2.15, h=1.28, kind="active"):
    def rec(m, dx, dz, rw, rh, r=0.027, k=0):
        rounded(
            m, x + w * dx, y - 0.01 * k, z + h * dz, w * rw, h * rh, 0.015, h * r, 0.005
        )

    if kind in ("idle", "off"):
        chip(x, y - 0.011, z, h * 0.65, kind == "idle")
        for i in (-1, 1):
            for k in range(-2, 3):
                x0 = 0.40 if k == 0 else 0.47 if k % 2 else 0.385
                a = 12 - k * 2
                path = [
                    (x + w * i * xx, y, z + h * zz)
                    for xx, zz in (
                        (0.248, k * 0.082),
                        (0.29, k * 0.082),
                        (0.334, k * 0.154),
                        (x0, k * 0.154),
                    )
                ]
                tube(rose if kind == "idle" else plum, path, 0.009)
                face(neon if kind == "idle" else plum, *path[-1], h * 0.027)
        if kind == "idle":
            glow(x, y - 0.14, z, 5)
        return
    if kind == "lock":
        tube(
            rose,
            [
                (
                    x + h * 0.148 * cos(pi * j / 30),
                    y,
                    z + h * (0.027 + 0.25 * sin(pi * j / 30)),
                )
                for j in range(31)
            ],
            0.043 * h,
        )
        rec(rose, 0, -0.098, 0.278, 0.33, 0.068, 1)
        face(night, x, y - 0.032, z - 0.09 * h, 0.05 * h)
        return
    if kind == "edit":
        rec(screenMat, 0.01, -0.02, 0.83, 0.813, 0.05, 1)
        rec(ink, 0.01, 0.284, 0.834, 0.207, 0.046, 2)
        for i in range(3):
            face(
                [rose, apricot, ivory][i],
                x + w * (-0.335 + i * 0.059),
                y - 0.032,
                z + 0.284 * h,
                0.029 * h,
            )
        for row in range(3):
            rec(
                pink if not row else cocoa,
                -0.028,
                0.064 - 0.138 * row,
                0.57 - row * 0.056,
                0.049,
                0.022,
                2,
            )
        return
    rec(ink, -0.005, 0.355, 0.89, 0.137, 0.036, 1)
    for i in range(3):
        face(
            [rose, apricot, ivory][i],
            x + w * (-0.39 + i * 0.053),
            y - 0.026,
            z + 0.355 * h,
            0.027 * h,
        )
    for row, ls in enumerate(
        [
            [0.22, 0.3],
            [0.1, 0.19, 0.18],
            [0.28, 0.15, 0.083],
            [0.13, 0.25],
            [0.18, 0.07, 0.3],
            [0.14, 0.25],
        ]
    ):
        a = -0.375 + [0, 0.05, 0.095, 0.095, 0.055, 0][row]
        for j, d in enumerate(ls):
            rec(
                [apricot, screenMat, rose, peach, ivory][(row + j * 2) % 5],
                a + d * 0.5,
                0.17 - row * 0.102,
                d,
                0.044,
                0.017,
                2,
            )
            a += d + 0.046


def monitor(status="active", classic=False):
    ix = begin()
    x = -0.10
    y = 0.834
    z = 2.4
    if classic:
        z = 2.31
        rounded(shell, x, y, z, 2, 1.55, 0.858, 0.28, 0.174)
        rounded(ivory, x, y - 0.31, z, 1.96, 1.51, 0.322, 0.254, 0.12)
        rounded(dark, x, y - 0.449, z + 0.04, 1.75, 1.134, 0.13, 0.204, 0.054)
        rounded(clay, x, y, 1.56, 1.72, 0.29, 0.78, 0.124, 0.061)
        for j in range(6):
            block(cocoa, 0.91, 0.67 + 0.054 * j, 2.18, 0.01, 0.03, 0.31, 0.004)
        b = y - 0.524
        window(x, b, z + 0.04, 1.63, 1.04, status)
        face(cherry, 0.61, y - 0.48, z - 0.61, 0.064, 0.04)
    else:
        pad(shell, x, y - 0.03, 1.467, 0.981, 0.54, 0.094, 0.15)
        block(clay, x, y, 1.689, 0.23, 0.19, 0.44)
        rounded(shell, x, y, z, 2.47, 1.62, 0.234, 0.177, 0.098)
        rounded(ivory, x, y - 0.08, z, 2.43, 1.574, 0.11, 0.161, 0.05)
        rounded(display, x, y - 0.143, z + 0.039, 2.267, 1.316, 0.08, 0.098)
        face(neon, x + 0.98, y - 0.146, z - 0.692, 0.023)
        window(x, y - 0.194, z + 0.039, 2.265, 1.316, status)
    rotate(ix, (x, y, z), 8)


def chair(taken, alt=0):
    idx = begin()
    y = -1.15 if taken else -1.52
    mat = [peach, plum, blush][alt]
    for j in range(5):
        a = 1.26 * j
        x = 0.51 * cos(a)
        dy = 0.51 * sin(a)
        ball(hair, x, y + dy, 0.09, 0.104, 0.104, 0.088)
        rod(cocoa, (0, y, 0.286), (x, y + dy, 0.16), 0.055)
    coin(metal, 0, y, 0.52, 0.096, 0.64)
    pad(mat, 0, y, 0.843, 1.094, 1.04, 0.239, 0.29, 0.113)
    rod(cocoa, (0, y - 0.314, 0.8), (0, y - 0.514, 1.39), 0.08)
    rounded(mat, 0, y - 0.48, 1.379, 1.086, 1.016, 0.214, 0.258, 0.096)
    rounded(
        blush if alt < 1 else shell,
        0,
        y - 0.374,
        1.448,
        1.001,
        0.86,
        0.121,
        0.24,
        0.059,
    )
    if not taken:
        rotate(idx, (0, y, 0.86), -27)


def worker(alt=0, reading=False):
    tone = [skin, tan, skin][alt]
    shirt = [sweater, wool, plum][alt]
    color = [hair, hair, hazel][alt]
    for k in [-1, 1]:
        # Seated legs, upper body, sweater and cuffed sleeves.
        sweep(
            trousers,
            [
                (k * 0.21, -1.27, 1.055),
                (k * 0.23, -0.76, 1.085),
                (k * 0.25, -0.436, 0.97),
                (k * 0.27, -0.44, 0.236, 0.74),
            ],
            0.191,
        )
        ball(ivory, k * 0.27, -0.334, 0.136, 0.175, 0.31, 0.129)
        pad(nectar, k * 0.27, -0.334, 0.047, 0.35, 0.613, 0.088, 0.171, 0.034)
    ball(shirt, 0, -1.137, 1.402, 0.485, 0.341, 0.527)
    pad(shirt, 0, -1.148, 1.37, 0.871, 0.61, 0.64, 0.269, 0.236)
    coin(tone, 0, -1.13, 1.894, 0.18, 0.31)
    coin(shirt, 0, -1.13, 1.807, 0.244, 0.131, bevel=0.045)
    for k in [-1, 1]:
        ball(shirt, 0.37 * k, -1.112, 1.64, 0.202, 0.205, 0.207)
        if reading:
            sweep(
                shirt,
                [
                    (0.375 * k, -1.11, 1.661),
                    (0.489 * k, -0.91, 1.518),
                    (0.593 * k, -0.584, 1.447),
                    (0.584 * k, -0.254, 1.573, 0.78),
                ],
                0.16,
            )
            ball(tone, k * 0.564, -0.132, 1.596, 0.106, 0.178, 0.126)
            ball(tone, k * 0.486, -0.178, 1.719, 0.062, 0.102, 0.068)
            continue
        sweep(
            shirt,
            [
                (0.375 * k, -1.11, 1.661, 1.04),
                (0.531 * k, -0.91, 1.419, 1.13),
                (0.514 * k, -0.705, 1.343, 1),
                (0.381 * k, -0.228, 1.548, 0.71),
            ],
            0.183,
        )
        rod(shirt, (k * 0.41, -0.326, 1.521), (k * 0.368, -0.197, 1.568), 0.137)
        ball(tone, k * 0.343, -0.067, 1.613, 0.124, 0.193, 0.094, 14 * k)
        ball(tone, k * 0.241, -0.043, 1.599, 0.055, 0.094, 0.053)
    # Rounded head with a distinct profile, glasses, ears and tied hair.
    base = begin()
    x, y, z = 0, -1.047, 2.346
    ball(tone, x, y, z, 0.503, 0.488, 0.539)
    ball(tone, 0, y + 0.466, z - 0.024, 0.086, 0.088, 0.068)
    ball(color, x, y - 0.123, z + 0.124, 0.558, 0.53, 0.553)
    ball(color, x, y - 0.048, z + 0.365, 0.531, 0.505, 0.334)
    for k in [-1, 1]:
        ball(tone, 0.484 * k, y + 0.012, z - 0.025, 0.096, 0.088, 0.135)
        ball(blush, 0.522 * k, y + 0.049, z - 0.025, 0.06, 0.035, 0.064)
        ball(color, 0.442 * k, y + 0.102, z + 0.185, 0.094, 0.138, 0.158)
        ball(hair, 0.195 * k, y + 0.453, z + 0.017, 0.035, 0.018, 0.06)
        if alt != 1:
            tube(
                metal,
                [
                    (
                        0.205 * k + 0.168 * cos(a * pi / 24),
                        y + 0.50 - k * 0.061 * cos(a * pi / 24),
                        z + 0.052 + 0.162 * sin(a * pi / 24),
                    )
                    for a in range(49)
                ],
                0.019,
            )
            rod(
                metal,
                (0.359 * k, y + 0.441, z + 0.079),
                (0.53 * k, y + 0.011, z + 0.067),
                0.016,
            )
    if alt != 1:
        rod(metal, (-0.06, y + 0.546, z + 0.08), (0.06, y + 0.546, z + 0.08), 0.016)
    if alt == 0:
        ball(berry, 0, y - 0.435, z + 0.495, 0.224, 0.177, 0.13)
        ball(color, 0, y - 0.573, z + 0.625, 0.334, 0.322, 0.346)
        ball(color, 0, y - 0.61, z + 0.722, 0.301, 0.292, 0.266)
        for k in [-1, 1]:
            ball(gold, k * 0.549, y + 0.02, z - 0.106, 0.041, 0.043, 0.049)
    elif alt == 1:
        for j in range(11):
            a = j * pi * 2 / 11
            ball(
                color,
                0.413 * cos(a),
                y - 0.09 + 0.408 * sin(a),
                z + 0.38 + 0.075 * sin(a),
                0.225,
                0.224,
                0.211,
            )
    else:
        for k in [-1, 1]:
            ball(color, k * 0.316, y - 0.2, z + 0.48, 0.301, 0.296, 0.244)
            coin(pearl, k * 0.54, y - 0.012, z - 0.004, 0.223, 0.143, (0, 90, 0))
            coin(cherry, k * 0.62, y - 0.012, z - 0.004, 0.148, 0.063, (0, 90, 0))
        tube(
            pearl,
            [
                (0.603 * cos(a * pi / 36), y - 0.09, z + 0.774 * sin(a * pi / 36))
                for a in range(37)
            ],
            0.057,
        )

    if reading:
        sweep(
            hair,
            [
                (-0.069, y + 0.439, z - 0.192),
                (0, y + 0.443, z - 0.208),
                (0.069, y + 0.439, z - 0.192),
            ],
            0.01,
        )
        rotate(base, (0, -1.125, 1.928), -17, "X")


def office(taken, style=0, mode=None, room=False):
    typ = mode or ("active" if taken else "idle")
    if not room:
        pad(
            [shell, plum, blush][style],
            0,
            -0.356,
            -0.121,
            4.02,
            4.272,
            0.245,
            0.97,
            0.092,
        )
    for k in [-1, 1]:
        block(
            [clay, nectar, peach][style],
            k * 1.37,
            0.55,
            0.642,
            0.169,
            1.242,
            1.296,
            0.071,
        )
    pad([ivory, shell, ivory][style], 0, 0.506, 1.342, 3.35, 1.651, 0.154, 0.21, 0.066)
    chair(taken, style)
    monitor(typ, style == 1)
    keys(0, -0.006, 1.42)
    mouse(0.972, 0.011, 1.417)
    plant(-1.347, 0.588, 1.422, 0.84)
    mug(1.294, 0.473, 1.422, 0.897)
    if taken:
        worker(style)


for seated in [True, False]:
    capture(
        "desk-" + ("work" if seated else "away"),
        lambda: office(seated),
        6.24,
        (0, -0.288, 1.445),
        45,
        18,
        1170,
        925,
    )


def terrace(taken, nightlight):
    pad(shell, 0, -0.22, -0.172, 4.83, 4.65, 0.346, 0.59, 0.096)
    rounded(wall, 0, 1.902, 1.962, 4.84, 4.248, 0.25, 0.531, 0.082)
    rounded(clay, 0, 1.668, 2.213, 4.09, 3.06, 0.256, 0.544, 0.056)
    rounded(
        dusk if nightlight else glass, 0, 1.517, 2.232, 3.817, 2.834, 0.136, 0.46, 0.052
    )
    for x in [-1.117, 1.117]:
        block(shell, x, 1.388, 2.198, 0.074, 0.075, 2.86)
    block(ivory, 0, 1.366, 2.31, 3.89, 0.078, 0.081)
    if nightlight:
        face(sun, 1.489, 1.372, 2.942, 0.302, 0.044)
        face(dusk, 1.349, 1.335, 3.034, 0.263, 0.031)
        for j in range(22):
            a = (j * 91 % 161) / 50 - 1.66
            h = 2.5 + ((j * 59 + 3) % 91) / 100
            if a > 1.18:
                continue
            face(sun, a, 1.412, h, 0.012 + 0.007 * (j % 3))
    else:
        face(sun, 1.504, 1.369, 2.981, 0.262, 0.057)
        for i in range(10):
            a = pi * i / 5
            rod(
                sun,
                (1.504 + 0.31 * cos(a), 1.365, 2.981 + 0.31 * sin(a)),
                (1.504 + 0.37 * cos(a), 1.364, 2.981 + 0.37 * sin(a)),
                0.015,
            )
        for x, z in [(-1.35, 2.804), (0.08, 3.368)]:
            rounded(ivory, x, 1.343, z, 0.79, 0.172, 0.124, 0.085, 0.044)
            ball(ivory, x - 0.049, 1.332, z + 0.034, 0.182, 0.096, 0.137)
    pad(shell, 0, 1.266, 0.911, 4.163, 0.372, 0.116)
    office(taken, 2, "edit" if taken else "idle", True)
    if nightlight:
        glow(-0.35, 0.52, 2.48, 15, 0.56)


def framedesk(taken):
    # Studio corner with an integrated drawer unit and desk lamp.
    pad(clay, 0, -0.29, -0.14, 4.32, 4.35, 0.269, 0.58, 0.096)
    for x in [-1.58, 1.58]:
        block(blush, x, 0.55, 0.651, 0.685, 1.345, 1.281, 0.085)
        for k in range(3):
            rounded(
                shell, x, -0.152, 0.26 + k * 0.409, 0.64, 0.378, 0.084, 0.063, 0.023
            )
            face(ink, x, -0.206, 0.28 + k * 0.409, 0.053, 0.046)
    pad(ivory, 0, 0.55, 1.339, 4.006, 1.618, 0.155, 0.189, 0.067)
    mug(-1.374, 0.02, 1.418)
    startLamp = begin()
    coin(berry, 1.441, 0.692, 1.468, 0.251, 0.103, bevel=0.047)
    sweep(
        berry,
        [
            (1.445, 0.699, 1.485),
            (1.594, 0.759, 2.266),
            (1.543, 0.566, 2.431),
            (1.472, 0.33, 2.354),
        ],
        0.039,
    )
    start = begin()
    ball(cherry, 1.441, 0.25, 2.278, 0.245, 0.245, 0.198)
    coin(cherry, 1.441, 0.25, 2.209, 0.251, 0.132, bevel=0.041)
    coin(sun, 1.441, 0.25, 2.133, 0.213, 0.033)
    rotate(start, (1.441, 0.25, 2.266), -22, "X")
    for obj in all_parts[startLamp:]:
        obj.location.x += 0.17
        obj.location.y += 0.432
    plant(-1.519, 0.832, 1.423, 1.3)
    monitor("active" if taken else "idle")
    keys(0, 0, 1.421)
    mouse(-0.928, 0.011, 1.42)
    chair(taken, 1)
    if taken:
        worker(2)


for seated in [True, False]:
    for code, build, scale, target, angle, pitch, w, h in [
        (
            "retro",
            lambda: office(seated, 1, "edit" if seated else "idle"),
            6.36,
            (0, -0.341, 1.371),
            -39,
            22,
            1090,
            848,
        ),
        (
            "loft",
            lambda: terrace(seated, not seated),
            7.146,
            (0, -0.16, 1.948),
            -27,
            14,
            1180,
            947,
        ),
        (
            "lamp",
            lambda: framedesk(seated),
            6.42,
            (0, -0.324, 1.433),
            51,
            18,
            1104,
            844,
        ),
        ("wide", lambda: office(seated, 2), 5.78, (0, -0.4, 1.31), -28, 34, 1010, 942),
        ("near", lambda: office(seated), 4.62, (0, -0.28, 2.02), 31, 15, 1100, 754),
    ]:
        capture(
            code + ("-work" if seated else "-away"),
            build,
            scale,
            target,
            angle,
            pitch,
            w,
            h,
            code == "loft" and not seated,
        )


def typing(x, y, z, k, wide=False):
    start = begin()
    # Right and left hands with fingers resting on the key bed.
    startx = x + 0.038 * k
    ball(skin, x, y, z, 0.293, 0.346, 0.128)
    for j in range(4):
        dx = (j - 1.5) * 0.14 * k
        ex = x + dx * 1.19
        ey = y + [0.464, 0.52, 0.468, 0.37][j]
        sweep(
            skin,
            [
                (x + dx * 0.86, y + 0.06, z, 0.99),
                (x + dx, y + 0.264, z + 0.012, 0.938),
                (ex, ey, z - 0.082, 0.832),
            ],
            0.085,
        )
        ball(skin, ex, ey, z - 0.082, 0.071, 0.077, 0.066)
    sweep(
        skin,
        [
            (x - k * 0.115, y - 0.08, z, 1.46),
            (x - k * 0.26, y + 0.035, z - 0.03),
            (x - k * 0.366, y + 0.135, z - 0.102, 0.84),
        ],
        0.1,
    )
    ball(skin, x - k * 0.366, y + 0.135, z - 0.102, 0.085, 0.089, 0.083)
    rod(skin, (x, y - 0.08, z), (startx, y - 0.61, z + 0.09), 0.162)
    sweep(
        sweater,
        [
            (startx, y - 0.425, z + 0.074, 0.83),
            (startx, y - 0.88, z + 0.1),
            (startx + k * 0.067, y - 5.844, z + 0.115, 1.12),
        ],
        0.279,
    )
    rod(pink, (startx, y - 0.316, z + 0.071), (startx, y - 0.534, z + 0.088), 0.229)
    for j in range(2):
        rod(
            blush,
            (startx, y - 0.351 - 0.086 * j, z + 0.075),
            (startx, y - 0.375 - 0.086 * j, z + 0.078),
            0.235,
        )
    rotate(start, (x, y, z), k * (12 if wide else 9))


def notebook(taken=True, locked=False, resumed=False):
    pad(shell, 0, -0.237, 0.105, 3.1, 1.87, 0.21, 0.144, 0.071)
    for k in [-1, 1]:
        rod(cocoa, (k * 1.32, 0.579, 0.219), (k * 0.931, 0.579, 0.219), 0.088)
    keys(0, -0.008, 0.192, 2.796, 0.966)
    pad(clay, 0, -0.818, 0.211, 1.167, 0.518, 0.024, 0.077, 0.01)
    pad(shell, 0, -0.818, 0.226, 1.126, 0.475, 0.014, 0.064, 0.007)
    i = begin()
    rounded(ivory, 0, 0.634, 1.179, 3.051, 2.033, 0.145, 0.142, 0.064)
    rounded(display, 0, 0.565, 1.196, 2.862, 1.798, 0.046, 0.079, 0.021)
    window(
        0,
        0.53,
        1.196,
        2.82,
        1.726,
        ("active" if taken or resumed else ("lock" if locked else "idle")),
    )
    rotate(i, (0, 0.61, 0.207), -21, "X")
    if taken:
        for k in [-1, 1]:
            typing(k * 0.62, -0.341, 0.489, k)


def flatlay(taken, returned=False):
    pad(shell, 0, 0, -0.087, 6.397, 6.53, 0.182, 0.48)
    notebook(taken and not returned, resumed=returned)
    start = begin()
    mousing(returned, small=True)
    for obj in all_parts[start:]:
        obj.location = Vector((2.053, -0.615, 0)) + obj.location * 0.443
        obj.scale *= 0.443
    mug(2.067, 0.619, 0.006, 1.96)
    plant(-2.02, 0.697, 0.009, 1.704)
    idx = begin()
    pad(cherry, -2.036, -0.57, 0.082, 0.736, 1.144, 0.151, 0.09)
    pad(pearl, -2.036, -0.57, 0.163, 0.696, 1.073, 0.035, 0.044)
    for k in range(4):
        rod(
            plum,
            (-2.258, -0.22 - k * 0.116, 0.193),
            (-1.88, -0.22 - k * 0.116, 0.193),
            0.016,
        )
    rod(cherry, (-1.831, -0.257, 0.226), (-1.831, -1.063, 0.226), 0.04)
    rotate(idx, (-2.036, -0.57, 0), 8)


def mousing(taken, small=False):
    if not small:
        pad(shell, 0, 0, -0.118, 5.5, 5, 0.236, 0.53)
    pad(
        blush,
        0.073,
        -0.215,
        0.047,
        2.23 if small else 3.38,
        2.97 if small else 3.8,
        0.09,
        0.49,
        0.044,
    )
    x = 0.0
    y = 0.233
    start = begin()
    pad(ink, x, y, 0.173, 1.14, 1.93, 0.171, 0.534, 0.073)
    ball(plum, x, y, 0.245, 0.616, 1.004, 0.324)
    tube(
        rose,
        [
            (x, y + 0.019 * j, 0.245 + 0.325 * cos(math.asin(j * 0.019 / 1.004)))
            for j in range(3, 53)
        ],
        0.013,
    )
    ball(rose, x, y + 0.612, 0.519, 0.072, 0.159, 0.094)
    if taken:
        y -= 0.177
        ball(skin, x + 0.038, y - 0.118, 0.614, 0.498, 0.561, 0.199)
        for j in range(4):
            dx = [-0.184, 0.06, 0.299, 0.469][j]
            ey = y + [0.597, 0.627, 0.41, 0.214][j]
            sweep(
                skin,
                [
                    (0.04 + dx * 0.54, y - 0.279, 0.459, 1.48),
                    (dx, y + 0.091, 0.660 - 0.083 * (j // 2), 1),
                    (dx, ey, 0.54 - 0.092 * (j // 2), 0.84),
                ],
                0.134 - 0.011 * j,
            )
            ball(
                skin,
                dx,
                ey,
                0.54 - 0.092 * (j // 2),
                0.109 - 0.008 * j,
                0.131 - 0.01 * j,
                0.108 - 0.008 * j,
            )
        sweep(
            skin,
            [
                (-0.258, y - 0.36, 0.411, 1.24),
                (-0.55, y - 0.184, 0.322),
                (-0.604, y + 0.127, 0.304, 0.89),
            ],
            0.122,
        )
        ball(skin, -0.604, y + 0.127, 0.304, 0.112, 0.143, 0.109)
        rod(skin, (0.037, y - 0.347, 0.416), (0.29, y - 1.326, 0.443), 0.259)
        rod(
            sweater,
            (0.195, y - 0.91, 0.45),
            (0.681 if small else 0.807, -6.99 if small else -3.389, 0.45),
            0.461,
        )
        rod(pink, (0.178, y - 0.842, 0.446), (0.268, y - 1.198, 0.446), 0.397)
        for j in range(2):
            rod(
                rose,
                (0.186 + 0.031 * j, y - 0.897 - 0.125 * j, 0.446),
                (0.195 + 0.031 * j, y - 0.93 - 0.125 * j, 0.446),
                0.401,
            )
    rotate(start, (0, 0.233, 0), -3 if small else 6)


def lockscene(taken):
    pad(blush, 0, 0.33, 1.242, 5.573, 4.125, 0.379, 0.444)
    monitor("edit" if taken else "lock")
    keys(0, -0.052, 1.421, 1.65, 0.547)
    mouse(1.218, -0.061, 1.422)
    mug(-1.594, 0.023, 1.426, 1.54)
    plant(1.73, 0.61, 1.422, 1.42)
    if taken:
        for k in [-1, 1]:
            j = begin()
            typing(k * 0.572, -0.437, 0.259, k, True)
            for obj in all_parts[j:]:
                obj.location = Vector((0, 0, 1.42)) + obj.location * 0.552
                obj.scale *= 0.552


for seated in [True, False]:
    for code, build, scale, target, angle, pitch, w, h in [
        ("pov", lambda: flatlay(seated), 5.402, (0, 0.229, 0.46), 0, 56, 1110, 811),
        ("mouse", lambda: mousing(seated), 2.644, (0, 0.165, 0.251), 0, 66, 716, 776),
        (
            "lock",
            lambda: lockscene(seated),
            4.562,
            (-0.018, 0.402, 2.076),
            1,
            23,
            1120,
            735,
        ),
        (
            "laptop",
            lambda: notebook(seated),
            4.495,
            (0, 0.111, 1.028),
            0,
            32,
            1090,
            816,
        ),
    ]:
        capture(
            code + ("-work" if seated else "-away"),
            build,
            scale,
            target,
            angle,
            pitch,
            w,
            h,
        )


def deck(taken):
    start = begin()
    office(taken, 0, "active" if taken else "idle", True)
    rotate(start, (0, -0.385, 0), 42)
    pad(peach, 0, -0.35, -0.55, 5.376, 4.86, 1.104, 0.55, 0.158)
    pad(shell, 0, -0.35, -0.097, 5.48, 4.966, 0.196, 0.616, 0.096)
    rounded(dark, 0, -2.798, -0.613, 4.597, 0.797, 0.171, 0.227, 0.075)
    chip(-1.815, -2.892, -0.612, 0.55, True)
    for k in range(8):
        x = -1.106 + 0.427 * k
        on = k < (1 if taken else 4)
        rounded(
            neon if on else off, x, -2.904, -0.614, 0.316, 0.456, 0.113, 0.064, 0.038
        )
        if on:
            glow(x, -3, -0.603, 0.77, 0.157)


def lounge():
    initial = begin()
    # A reading chair for the person who has stepped away from the desk.
    pad(rose, 0, -0.557, -0.112, 2.51, 2.316, 0.209, 0.753)
    for k in [-1, 1]:
        for j in (-1, -0.14):
            coin(cocoa, 0.602 * k, j, 0.234, 0.087, 0.515)
        block(blush, 0.665 * k, -0.683, 0.875, 0.34, 1.44, 0.931, 0.164)
    block(peach, 0, -0.68, 0.641, 1.321, 1.533, 0.538, 0.249)
    rounded(blush, 0, -1.249, 1.223, 1.679, 1.694, 0.42, 0.402, 0.185)
    # Rearrange the pose so both hands hold a book.
    start = begin()
    worker(0, True)
    for obj in all_parts[start:]:
        obj.location.y += 0.411
    for k in [-1, 1]:
        p = begin()
        pad(sweater, k * 0.274, 0.297, 1.46, 0.579, 0.653, 0.1, 0.052)
        pad(paper, k * 0.279, 0.292, 1.51, 0.552, 0.623, 0.076, 0.04)
        rotate(p, (0, 0.297, 1.458), -10 * k, "Y")
    light(0, 0.113, 2.98, 7, (1, 0.717, 0.474), 0.7, False)
    rotate(initial, (0, -0.674, 0), 163)


def floor_scene(taken):
    # Desk and reading corner on a shared plinth.
    pad(ivory, 0, 0, -0.154, 7.815, 4.587, 0.319, 0.754, 0.102)
    ix = begin()
    office(taken, 0, None, True)
    rotate(ix, (0, -0.26, 0), 39)
    for obj in all_parts[ix:]:
        obj.location.x -= 1.4
        obj.location.y += 0.41
    ix = begin()
    if not taken:
        lounge()
    else:
        pad(rose, 0, -0.557, -0.112, 2.51, 2.316, 0.209, 0.753)
        for k in [-1, 1]:
            for j in (-1, -0.14):
                coin(cocoa, 0.602 * k, j, 0.234, 0.087, 0.515)
            block(blush, 0.665 * k, -0.683, 0.875, 0.34, 1.44, 0.931, 0.164)
        block(peach, 0, -0.68, 0.641, 1.321, 1.533, 0.538, 0.249)
        rounded(blush, 0, -1.249, 1.223, 1.679, 1.694, 0.42, 0.402, 0.185)
        rotate(ix, (0, -0.674, 0), 163)
    for obj in all_parts[ix:]:
        obj.location.x += 2.4
        obj.location.y += 0.603
    plant(1.132, 1.338, 0, 2)


for seated in [True, False]:
    capture(
        "deck-" + ("work" if seated else "away"),
        lambda: deck(seated),
        6.132,
        (0, -0.51, 1.012),
        0,
        12,
        1130,
        1024,
    )
    capture(
        "break-" + ("work" if seated else "away"),
        lambda: floor_scene(seated),
        8.735,
        (0, -0.02, 1.326),
        0,
        19,
        1350,
        748,
    )

capture(
    "pov-return", lambda: flatlay(True, True), 5.402, (0, 0.229, 0.46), 0, 56, 1110, 811
)
capture(
    "near-break",
    lambda: office(False, 0, "active"),
    4.62,
    (0, -0.28, 2.02),
    31,
    15,
    1100,
    754,
)


# Isolated input objects for the close-up panels.
def plum_keys(taken):
    pad(peach, 0, 0.006, -0.12, 7, 5, 0.228, 0.421)
    pad(hair, 0, 0.093, 0.124, 3.681, 1.71, 0.263, 0.196, 0.09)
    pad(ink, 0, 0.093, 0.24, 3.627, 1.657, 0.07, 0.164, 0.025)
    for row in range(4):
        for col in range(10 if row else 6):
            if row == 0 and col > 2:
                col += 4
            w = 5 if row == 0 and col == 2 else 1
            border = (col in (0, 9) and row != 0) or row == 0
            pad(
                rose
                if w == 5 or (col == 9 and row == 1)
                else peach
                if border
                else pearl,
                (col + w / 2 - 5) * 0.344,
                (row - 1.5) * 0.367 + 0.093,
                0.317,
                0.341 * w - 0.028,
                0.334,
                0.167,
                0.064,
                0.04,
            )
    if taken:
        for k in [-1, 1]:
            typing(k * 0.754, -0.18, 0.547, k, True)
    for k in range(3):
        coin(
            rose if k == 0 and taken else plum,
            1.21 + 0.121 * k,
            0.879,
            0.281,
            0.022,
            0.021,
        )


def press():
    pad(plum, 0, 0.052, -0.099, 6, 6, 0.2, 0.27)
    for j in [-2, -1, 0, 1, 2]:
        for k in [-1, 0, 1]:
            hero = j == 0 and k == 0
            pad(
                rose if hero else ivory,
                j * 0.926,
                k * 0.952 + 0.31,
                0.192 if hero else 0.228,
                0.874,
                0.89,
                0.348 if hero else 0.462,
                0.146,
                0.102,
            )
    ball(skin, 0.43, -1.063, 0.554, 0.64, 0.517, 0.228)
    rod(skin, (0.5, -1.156, 0.5), (0.634, -2.285, 0.547), 0.43)
    rod(sweater, (0.58, -1.35, 0.51), (0.951, -3.396, 0.414), 0.524)
    for j in range(4):
        q = j * 0.297 - 0.016
        y = 0.318 if j == 0 else -0.338 - 0.168 * j
        sweep(
            skin,
            [(q, -0.934, 0.542, 1.23), (q, -0.583, 0.67), (q, y, 0.544, 0.9)],
            0.168,
        )
        ball(skin, q, y, 0.554, 0.151, 0.183, 0.149)
    sweep(
        skin,
        [
            (0.14, -1.162, 0.604, 1.19),
            (-0.168, -1, 0.558),
            (-0.408, -0.795, 0.548, 0.9),
        ],
        0.172,
    )
    ball(skin, -0.416, -0.79, 0.551, 0.147, 0.152, 0.138)
    glow(-0.221, 0.41, 0.59, 1.4, 0.174)


for seated in [True, False]:
    capture(
        "plum-" + ("work" if seated else "away"),
        lambda: plum_keys(seated),
        4.37,
        (0, 0.047, 0.115),
        0,
        66,
        1080,
        692,
    )
capture("key-work", press, 2.721, (0, 0.004, 0.299), -7, 69, 819, 824)
