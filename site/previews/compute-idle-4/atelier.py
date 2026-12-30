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
    if chosen and name.split("-")[0] not in chosen and name not in chosen:
        return
    for obj in all_parts:
        bpy.data.objects.remove(obj, do_unlink=True)
    all_parts.clear()
    for j, (obj, pwr) in enumerate(lights):
        obj.data.energy = pwr * ([0.29, 0.32, 0.86, 1.4][j] if nightlight else 1)
    env.inputs["Strength"].default_value = 0.34 if nightlight else 0.68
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

    if kind == "game":
        for k in range(10):
            a = pi * k / 5
            x0 = x + w * (k / 11 - 0.405)
            z0 = z + 0.09 + h * 0.178 * cos(a + 0.992)
            face(apricot, x0, y - 0.044, z0, 0.026, 0.024)
        face(rose, x + 0.34 * w, y - 0.019, z + 0.177 * h, 0.122 * h, 0.028)
        for k in range(9):
            q = 0.155 + 0.21 * abs(sin(k * 18.2))
            rec(berry, (k - 4) * 0.102, -0.454 + q * 0.5, 0.104, q, 0.012, 1)
            rec(plum, (k - 4) * 0.102, -0.46 + q * 0.26, 0.105, q * 0.574, 0.012, 2)
        return
    if kind == "draw":
        rec(shell, -0.004, 0.0, 0.898, 0.883, 0.044, 0)
        rec(plum, -0.36, 0, 0.118, 0.74, 0.049, 1)
        for i, m in enumerate([neon, apricot, peach, porcelain]):
            face(m, x - 0.359 * w, y - 0.031, z + (-0.24 + i * 0.16) * h, h * 0.052)
        face(berry, x + w * 0.194, y - 0.041, z + h * 0.171, h * 0.124, 0.039)
        for u, v, q, m in [(-0.054, -0.31, 0.235, plum), (0.187, -0.31, 0.173, nectar)]:
            tube(
                m,
                [
                    (x + w * (u - q), y - 0.046, z + h * v),
                    (x + w * u, y - 0.049, z + h * (v + 0.383)),
                    (x + w * (u + q), y - 0.049, z + h * v),
                ],
                h * 0.04,
            )
        return
    if kind == "sound":
        for j in range(24):
            rec(
                [peach, rose, neon, ivory][(j // 5) % 4],
                (j - 11.5) * 0.036,
                0.014,
                0.023,
                0.171 + 0.53 * abs(cos(0.45 + j * 0.74)) * abs(cos(j * 0.23)),
                0.017,
                2,
            )
        rec(rose, 0, -0.374, 0.82, 0.032, 0.016, 2)
        return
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


def worker(alt=0, reading=False, standing=False):
    tone = [skin, tan, skin][alt]
    shirt = [sweater, wool, plum][alt]
    for k in [-1, 1]:
        if standing:
            sweep(
                trousers,
                [
                    (k * 0.211, -1.102, 1.168),
                    (k * 0.22, -1.103, 0.204),
                    (k * 0.264, -1.123, -0.294, 0.78),
                ],
                0.192,
            )
            ball(ivory, k * 0.265, -1.037, -0.404, 0.177, 0.309, 0.139)
            pad(nectar, k * 0.265, -1.037, -0.492, 0.353, 0.611, 0.092, 0.17, 0.024)
            continue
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
    worker_head(alt, reading)


def worker_head(alt=0, reading=False):
    # Also rendered separately for the interactive workstation's gaze.
    tone = [skin, tan, skin][alt]
    color = [hair, hair, hazel][alt]
    base = begin()
    x, y, z = 0, -1.047, 2.346
    ball(tone, x, y, z, 0.503, 0.488, 0.539)
    ball(tone, 0, y + 0.466, z - 0.024, 0.086, 0.088, 0.068)
    crown = ball(color, x, y - 0.123, z + 0.124, 0.558, 0.53, 0.553)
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
    bun = []
    if alt == 0:
        bun = [
            ball(color, 0, y - 0.573, z + 0.625, 0.334, 0.322, 0.346),
            ball(color, 0, y - 0.61, z + 0.722, 0.301, 0.292, 0.266),
            ball(berry, 0, y - 0.435, z + 0.495, 0.224, 0.177, 0.13),
        ]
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
    return crown, bun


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
            (startx + k * 0.067, y - 4.626, z + 0.115, 1.12),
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


def lounge(occupied):
    initial = begin()
    # A reading chair for the person who has stepped away from the desk.
    pad(rose, 0, -0.557, -0.112, 2.51, 2.316, 0.209, 0.753)
    for k in [-1, 1]:
        for j in (-1, -0.14):
            coin(cocoa, 0.602 * k, j, 0.234, 0.087, 0.515)
        block(blush, 0.665 * k, -0.683, 0.875, 0.34, 1.44, 0.931, 0.164)
    block(peach, 0, -0.68, 0.641, 1.321, 1.533, 0.538, 0.249)
    rounded(blush, 0, -1.249, 1.223, 1.679, 1.694, 0.42, 0.402, 0.185)
    if not occupied:
        rotate(initial, (0, -0.674, 0), 163)
        return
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


# Compare two moments on the same small workstation. The readout is part of the model.
sorbet = mat("Soft raspberry", (0.89, 0.061, 0.147), True, 0.54)
porcelain = mat("Cream", (1, 0.909, 0.796), True, 0.58)
lilac = mat("Blackcurrant", (0.124, 0.044, 0.105), True, 0.52)
backlit = mat("Diffuser", (1, 0.008, 0.18), False, 0.22, 2.2)
copper = mat("Trim", (0.973, 0.464, 0.255), False, 0.24, metal=0.61)
mist = mat("Glass front", (0.095, 0.023, 0.052), False, 0.23)
ash = mat("Unlit lamp", (0.21, 0.052, 0.078), False, 0.32)
dayglow = mat("Light shade", (1, 0.631, 0.287), False, 0.25, 2.4)


def move(idx, x=0, y=0, z=0, scale=1):
    for obj in all_parts[idx:]:
        obj.location = Vector((x, y, z)) + obj.location * scale
        obj.scale *= scale


def panel(n, x, y, z, width, kind="bars", idle_only=False):
    value = 4 if n else 0 if idle_only else 1
    i = begin()
    rounded(dark, 0, 0, 0, 4.68, 0.898, 0.175, 0.25, 0.083)
    if kind == "die":
        chip(-1.765, -0.116, 0, 0.606, True)
        for k in range(8):
            u = -0.858 + 0.797 * (k % 4)
            v = 0.205 - (k // 4) * 0.407
            rounded(
                neon if k < value else off,
                u,
                -0.13,
                v,
                0.662,
                0.295,
                0.115,
                0.063,
                0.029,
            )
            if k < value:
                glow(u, -0.219, v, 0.654, 0.148)
    elif kind == "fader":
        chip(-1.803, -0.118, 0, 0.608, True)
        for k in range(16):
            for j in range(3):
                mat = (neon if j < 2 else apricot) if k < value * 2 else off
                rounded(
                    mat,
                    -1.149 + 0.206 * k,
                    -0.121,
                    -0.21 + 0.206 * j,
                    0.156,
                    0.152,
                    0.117,
                    0.037,
                    0.02,
                )
            if k < value * 2:
                glow(-1.149 + 0.206 * k, -0.23, 0, 0.382, 0.125)
    elif kind == "power":
        chip(-0.592, -0.105, 0, 0.66, value > 0)
        if value:
            face(neon, 0.574, -0.113, 0, 0.335, 0.054)
            for step in range(22):
                h = 0.177 - step * 0.0078
                block(ink, 0.47 + 0.012 * step, -0.15, 0, 0.022, 0.04, 2 * h, 0.004)
        else:
            for k in (-1, 1):
                rounded(
                    shell,
                    0.552 + 0.125 * k,
                    -0.122,
                    0,
                    0.149,
                    0.435,
                    0.08,
                    0.052,
                    0.021,
                )
        for side in [-1, 1]:
            for k in range(5):
                rounded(
                    (rose if value else off),
                    side * (1.32 + k * 0.159),
                    -0.096,
                    0,
                    0.074,
                    0.36 - 0.029 * k,
                    0.04,
                    0.036,
                )
    else:
        chip(-1.842, -0.098, 0, 0.57, True)
        for k in range(8):
            pos = -1.094 + k * 0.423
            lit = k < value
            mat = neon if lit else off
            if kind == "dots":
                face(mist, pos, -0.111, 0, 0.21, 0.067)
                ball(mat, pos, -0.134, 0, 0.163, 0.071, 0.163)
            elif kind == "pills":
                rounded(mat, pos, -0.108, 0, 0.219, 0.562, 0.094, 0.11, 0.039)
            elif kind == "stairs":
                step = 0.237 + 0.059 * k
                rounded(
                    mat,
                    pos,
                    -0.114,
                    -0.312 + step * 0.5,
                    0.316,
                    step,
                    0.081,
                    0.055,
                    0.027,
                )
            elif kind == "chip":
                rounded(mat, pos, -0.113, 0, 0.359, 0.414, 0.097, 0.065, 0.024)
                rounded(
                    rose if lit else ash,
                    pos,
                    -0.164,
                    0,
                    0.165,
                    0.214,
                    0.032,
                    0.036,
                    0.015,
                )
            else:
                rounded(mat, pos, -0.123, 0, 0.307, 0.498, 0.085, 0.074, 0.036)
            if lit:
                glow(pos, -0.226, 0, 0.54, 0.192)
    move(i, x, y, z, width / 4.68)


def floor(
    n, w=5.4, d=4.76, top=shell, body=peach, kind="bars", trim=False, r=0.55, y=-0.23
):
    # Keep the meter legible even at gallery scale while allowing wider desks.
    f = y - d * 0.5
    size = min(5.51, w * 0.871)
    h = size * 0.214 + 0.14
    pad(body, 0, y, -h * 0.5, w, d, h, r, 0.162)
    if trim:
        pad(copper, 0, y, -0.224, w + 0.019, d + 0.019, 0.058, r, 0.019)
    pad(top, 0, y, -0.095, w + 0.057, d + 0.065, 0.201, r, 0.09)
    panel(n, 0, f - 0.012, -h * 0.565, size, kind, kind == "power")


def volumes(x, y, z, count=4, flat=False):
    for i in range(count):
        col = [sorbet, shell, plum, peach, blush][i % 5]
        if flat:
            idx = begin()
            pad(col, x, y, z + 0.066 + i * 0.136, 0.64, 0.474, 0.128, 0.037, 0.02)
            block(
                paper, x, y - 0.039, z + 0.067 + i * 0.136, 0.616, 0.436, 0.067, 0.012
            )
            rotate(idx, (x, y, z), [0, -9, 4, 1][i % 4])
        else:
            h = [0.63, 0.52, 0.574, 0.466][i % 4]
            xx = x + i * 0.132
            block(col, xx, y, z + 0.5 * h, 0.127, 0.331, h, 0.031)
            block(gold, xx, y - 0.165, z + 0.78 * h, 0.11, 0.016, 0.026, 0.007)


def workdesk(
    n,
    model="new",
    who=0,
    seat=0,
    shade=ivory,
    legs=peach,
    content="active",
    size=3.58,
    extras="mug",
    stand=False,
):
    i = begin()
    for k in [-1, 1]:
        x = k * (size / 2 - 0.39)
        if stand:
            pad(legs, x, 0.48, -0.489, 0.301, 1.397, 0.11, 0.051)
            block(legs, x, 0.48, 0.325, 0.237, 0.311, 1.62, 0.034)
            block(copper, x, 0.48, 1.113, 0.165, 0.203, 0.48)
        elif model in ["box", "sound"]:
            block(legs, x, 0.526, 0.648, 0.663, 1.33, 1.296, 0.08)
            for j in range(3):
                rounded(
                    shade,
                    x,
                    -0.141,
                    0.254 + j * 0.411,
                    0.608,
                    0.368,
                    0.068,
                    0.061,
                    0.022,
                )
                rounded(
                    cocoa,
                    x,
                    -0.18,
                    0.266 + j * 0.411,
                    0.213,
                    0.054,
                    0.024,
                    0.026,
                    0.012,
                )
        else:
            block(legs, x, 0.51, 0.645, 0.164, 1.212, 1.31)
    pad(shade, 0, 0.51, 1.34, size, 1.65, 0.156, 0.202, 0.069)
    status = (
        (
            "active"
            if n and content == "pause"
            else "lock"
            if content == "reading"
            else "idle"
        )
        if n
        else ("edit" if content == "reading" else content)
    )
    if model == "dual":
        for k in [-1, 1]:
            j = begin()
            pad(shell, k * 1.032, 0.8, 1.449, 0.84, 0.52, 0.087, 0.109)
            block(copper, k * 1.032, 0.8, 1.71, 0.17, 0.14, 0.414)
            rounded(ink, k * 1.032, 0.818, 2.289, 2.025, 1.31, 0.142, 0.124, 0.054)
            rounded(display, k * 1.032, 0.738, 2.289, 1.919, 1.204, 0.062, 0.086)
            window(
                k * 1.032,
                0.693,
                2.289,
                1.895,
                1.161,
                status if k < 0 else ("idle" if n else "edit"),
            )
            rotate(j, (k * 1.032, 0.8, 1.7), -19 * k)
    elif model == "notebook":
        j = begin()
        pad(shell, 0, 0.329, 0.073, 2.164, 1.12, 0.14, 0.121)
        keys(0, 0, 0.128, 1.59, 0.485)
        rounded(shell, 0, 0.78, 0.821, 2.177, 1.42, 0.125, 0.114, 0.053)
        rounded(display, 0, 0.708, 0.832, 2.048, 1.297, 0.062, 0.075)
        window(0, 0.667, 0.848, 2.02, 1.234, status)
        move(j, z=1.409)
        mouse(1.239, 0.112, 1.42)
    else:
        monitor(status, model in ["box", "classic"])
    if model != "notebook":
        keys(0, -0.008, 1.418)
        mouse(0.97, 0, 1.415)
    if extras == "mug":
        plant(-size * 0.414, 0.501, 1.42, 0.92)
        mug(size * 0.38, 0.536, 1.418)
    if extras == "books":
        volumes(-size * 0.384, 0.48, 1.418, 3, True)
        plant(size * 0.416, 0.865, 1.419, 1.21)
    if extras == "draft":
        mug(-size * 0.405, 0.276, 1.418)
        volumes(size * 0.349, 0.745, 1.42, 3)
    if extras == "speaker":
        for k in [-1, 1]:
            x = k * 1.667
            block(plum, x, 0.601, 1.945, 0.532, 0.463, 1.052, 0.076)
            rounded(ink, x, 0.356, 1.945, 0.502, 1.00, 0.083, 0.094, 0.034)
            for z, r in [(2.207, 0.125), (1.776, 0.212)]:
                face(cherry, x, 0.289, z, r, 0.078)
                face(matte, x, 0.228, z, 0.79 * r, 0.122)
                face(shell, x, 0.179, z, 0.42 * r, 0.048)
    if not stand:
        chair(not n, seat)
    if not n:
        worker(who, standing=stand)
    if stand:
        move(i, z=0.54)


def rotate_desk(n, angle, dy=0, dx=0, **kw):
    j = begin()
    workdesk(n, **kw)
    rotate(j, (0, -0.235, 0), angle)
    move(j, x=dx, y=dy)


def pair(k, fn, scale, height, pitch, aspect=1.091, night="none", w=1060, cy=-0.48):
    for n in (False, True):
        capture(
            str(k) + ("-idle" if n else "-work"),
            lambda: fn(n),
            scale,
            (0, cy, height),
            0,
            pitch,
            w,
            round(w / aspect),
            night == "both" or (night == "idle" and n),
        )


def atelier(n):
    rotate_desk(
        n, 42, model="box", who=0, shade=ivory, legs=clay, extras="books", size=3.74
    )
    floor(n, 5.6, 4.91, peach, clay, "bars", True)


def developer(n):
    rotate_desk(
        n,
        -34,
        model="dual",
        who=2,
        seat=1,
        shade=clay,
        legs=lilac,
        extras="",
        size=4.442,
    )
    floor(n, 6, 5, blush, lilac, "dots", True)


def laptop(n):
    rotate_desk(
        n,
        47,
        model="notebook",
        who=1,
        seat=2,
        shade=pearl,
        legs=clay,
        extras="mug",
        size=3.58,
    )
    floor(n, 4.93, 4.77, shell, sorbet, "power", False, 0.934)


pair(61, atelier, 6.085, 0.974, 12)
pair(62, developer, 6.48, 0.82, 15, 1.154)
pair(64, laptop, 5.511, 0.886, 16, 1.026)


# Rooms with different silhouettes and sources of light.
def skylight(x, y, z, r, evening=False):
    face(copper, x, y, z, r + 0.148, 0.187)
    face(shell, x, y - 0.084, z, r + 0.096, 0.165)
    face(dusk if evening else glass, x, y - 0.179, z, r, 0.067)
    xx = x + r * 0.422
    zz = z + r * 0.44
    if evening:
        face(sun, xx, y - 0.245, zz, r * 0.241, 0.027)
        face(dusk, xx - r * 0.092, y - 0.269, zz + r * 0.058, r * 0.197, 0.037)
        for i in range(32):
            a = 4.53 * i
            u = cos(a) * 0.91 * (i / 32) ** 0.5
            v = sin(a) * 0.91 * (i / 32) ** 0.5
            if u < 0.09 or v < 0.082:
                face(sun, x + u * r, y - 0.246, z + v * r, 0.017 + 0.012 * (i % 2))
    else:
        face(dayglow, xx, y - 0.236, zz, 0.212 * r, 0.035)
        for j in range(10):
            a = j * pi / 5
            rod(
                dayglow,
                (xx + 0.276 * r * cos(a), y - 0.25, zz + 0.276 * r * sin(a)),
                (xx + 0.325 * r * cos(a), y - 0.25, zz + 0.325 * r * sin(a)),
                0.017,
            )
        for xx, zz in [(x - 0.376 * r, z + 0.357 * r), (x - 0.136 * r, z + 0.72 * r)]:
            rounded(ivory, xx, y - 0.241, zz, 0.576 * r, 0.123 * r, 0.046, 0.053)
            face(ivory, xx, y - 0.25, zz + 0.054 * r, r * 0.111, 0.054)
    block(shell, x, y - 0.31, z, 0.063, 0.102, 2 * r)
    block(shell, x, y - 0.31, z, 2 * r, 0.102, 0.063)


def pendant(x, y, z, top, small=1):
    rod(copper, (x, y, top), (x, y, z + 0.142), 0.028)
    coin(gold, x, y, top - 0.035, 0.163, 0.077)
    ball(dayglow, x, y, z - 0.072, 0.142 * small, 0.142 * small, 0.156 * small)
    ball(cherry, x, y, z + 0.091, 0.316 * small, 0.316 * small, 0.17 * small)
    coin(cherry, x, y, z + 0.054, 0.318 * small, 0.144 * small)
    light(x, y, z - 0.28, 12, (1, 0.436, 0.18), 0.388, False)


def halo(n):
    floor(n, 6.14, 5.667, shell, sorbet, "pills", True, y=0.04)
    rounded(wall, 0, 2.497, 2.113, 6.112, 4.504, 0.46, 0.912, 0.123)
    skylight(0.974, 2.203, 2.443, 1.759, n)
    rotate_desk(n, 36, dx=-0.362, dy=-0.13, who=0, seat=2, content="edit")
    plant(2.263, 0.846, 0.012, 1.91)


def artist(n):
    floor(n, 5.83, 5.081, shell, plum, "stairs", False, 0.904)
    rotate_desk(
        n, -48, who=2, seat=2, content="draw", size=3.829, extras="draft", legs=cocoa
    )
    plant(-1.887, 0.878, 0, 2.22)


def relaxing(n):
    floor(n, 8.676, 5.149, peach, clay, "bars", True)
    rotate_desk(n, 41, dx=-1.63, who=0, seat=2, content="edit")
    idx = begin()
    lounge(n)
    move(idx, x=2.494, y=0.621)
    plant(0.956, 0.939, 0.01, 2.38)
    plant(3.377, 1.349, 0.01, 1.844)


def upright(n):
    floor(n, 5.183, 4.47, cocoa, matte, "chip", True, r=0.699)
    rotate_desk(
        n,
        52,
        model="new",
        who=2,
        shade=clay,
        legs=metal,
        size=3.79,
        stand=True,
        extras="mug",
    )


def cubby(n):
    floor(n, 5.91, 5.12, shell, shell, "power", True, 0.592, y=-0.072)
    rounded(blush, 0, 2.109, 1.936, 5.891, 4.071, 0.61, 0.597, 0.199)
    rounded(plum, 0, 1.863, 2.017, 5.543, 3.544, 0.327, 0.483, 0.103)
    pad(cream, 0, 1.588, 3.25, 4.887, 0.529, 0.104, 0.103)
    for i in (-2.18, -1.35, 1.066):
        volumes(i, 1.603, 3.293, 4)
    volumes(-0.442, 1.57, 3.316, 2, True)
    pendant(1.974, 1.167, 2.525, 3.287, 1.131)
    rotate_desk(n, 38, dx=-0.14, dy=-0.18, model="classic", who=1, seat=1, extras="mug")
    plant(2.24, 0.801, 0, 1.82)
    for k in range(2):
        volumes(-2.134, 0.734, 0.02 + 0.54 * k, 4, True)


cream = porcelain
pair(63, halo, 6.95, 1.54, 9, 0.957, night="idle")
pair(65, artist, 6.25, 0.917, 18, 1.078)
pair(66, relaxing, 9.276, 0.902, 13, 1.58, w=1392)
pair(67, upright, 5.769, 1.332, 11, 0.953)
pair(68, cubby, 6.35, 1.457, 10, 0.965)


def equalizer(n):
    rotate_desk(
        n,
        31,
        who=2,
        seat=1,
        model="sound",
        content="sound",
        extras="speaker",
        size=4.327,
        legs=cocoa,
        shade=clay,
    )
    floor(n, 6.016, 5.152, clay, lilac, "fader", True, 0.671)


def tower(x, y, z, angle=0):
    start = begin()
    block(matte, x, y, z + 0.797, 0.717, 0.945, 1.593, 0.126)
    rounded(mist, x, y - 0.453, z + 0.786, 0.672, 1.503, 0.108, 0.114, 0.032)
    for h in [0.437, 1.096]:
        face(rose, x, y - 0.521, z + h, 0.284, 0.086)
        face(dark, x, y - 0.544, z + h, 0.239, 0.081)
        face(plum, x, y - 0.566, z + h, 0.18, 0.059)
        for j in range(5):
            a = j * 2 * pi / 5
            rod(
                blush,
                (x, y - 0.599, z + h),
                (x + 0.158 * cos(a), y - 0.593, z + h + 0.158 * sin(a)),
                0.026,
            )
        face(copper, x, y - 0.627, z + h, 0.055, 0.047)
    face(neon, x + 0.178, y - 0.549, z + 1.447, 0.031, 0.019)
    rotate(start, (x, y, z), angle)


def gaming(n):
    j = begin()
    workdesk(
        n, who=1, seat=1, content="game", extras="", size=4.826, shade=plum, legs=matte
    )
    tower(-1.763, 0.679, 1.421, 4)
    mug(1.657, 0.17, 1.417, 1.12)
    for k in [-1, 1]:
        block(rose, k * 1.976, 0.508, 0.535, 0.055, 0.076, 0.889, 0.021)
    glow(-1.88, -0.255, 2, 7, 0.63)
    light(0.838, -1.191, 4.168, 28, (1, 0.488, 0.673), 0.637, False)
    rotate(j, (0, -0.219, 0), 40)
    floor(n, 6.455, 5.224, lilac, board, "pills", True, 0.874)


def focus(n):
    pad(peach, 0, -0.53, -0.15, 5.781, 7.864, 0.314, 0.585, 0.156)
    plant(-2.412, 0.895, 0.013, 1.337)
    mug(2.318, 0.739, 0.018, 1.739)
    volumes(-2.217, -0.502, 0.016, 3, True)
    mouse(1.924, -0.454, 0.02)
    pad(ivory, 0, 1.144, 0.463, 3.639, 0.858, 0.905, 0.202, 0.141)
    panel(n, 0, 0.696, 0.464, 3.29, "dots")
    rounded(shell, 0, 1.157, 1.972, 3.868, 2.372, 0.274, 0.208, 0.11)
    rounded(display, 0, 1.019, 1.981, 3.617, 2.158, 0.104, 0.128)
    window(0, 0.944, 1.982, 3.559, 2.097, "idle" if n else "active")
    keys(0, -0.169, 0.034, 3.172, 1.115)
    if not n:
        for k in (-1, 1):
            typing(k * 0.71, -0.57, 0.351, k)


def cat(x, y, z, angle=0):
    j = begin()
    for s in [-1, 1]:
        ball(hazel, 0.123 * s, -0.177, 0.081, 0.103, 0.15, 0.08)
    ball(hazel, 0, 0.05, 0.306, 0.276, 0.237, 0.341)
    ball(peach, 0, -0.139, 0.254, 0.146, 0.082, 0.193)
    ball(hazel, 0, -0.064, 0.654, 0.32, 0.248, 0.267)
    for s in [-1, 1]:
        bpy.ops.mesh.primitive_cone_add(
            vertices=28,
            radius1=0.142,
            radius2=0.012,
            depth=0.304,
            location=(0.208 * s, -0.049, 0.921),
        )
        smooth(add(hazel, (0, s * 13, 0)), 0.014)
        ball(hair, 0.125 * s, -0.298, 0.666, 0.029, 0.026, 0.04)
        ball(shell, 0.048 * s, -0.297, 0.602, 0.061, 0.033, 0.049)
    ball(berry, 0, -0.329, 0.632, 0.027, 0.027, 0.028)
    sweep(
        hazel,
        [
            (0.16, 0, 0.142),
            (0.412, 0.029, 0.21),
            (0.483, -0.02, 0.531),
            (0.44, 0, 0.593, 0.69),
        ],
        0.068,
    )
    rotate(j, (0, 0, 0), angle)
    move(j, x, y, z, 1.346)


def plantroom(n):
    floor(n, 6.481, 5.219, shell, clay, "power", True, y=0.048)
    rounded(shell, 0, 2.404, 2.194, 6.431, 4.506, 0.395, 1.059, 0.134)
    for x in [-1.889, 0, 1.889]:
        rounded(clay, x, 2.221, 2.334, 1.762, 3.674, 0.177, 0.871, 0.088)
        rounded(glass, x, 2.105, 2.334, 1.586, 3.531, 0.145, 0.78, 0.067)
        block(pearl, x, 2, 2.809, 1.58, 0.112, 0.079, 0.035)
    rotate_desk(
        n,
        -41,
        dy=0.108,
        dx=0.326,
        model="new",
        who=0,
        seat=2,
        content="edit",
        extras="books",
    )
    plant(-2.477, 1.255, 0.01, 2.89)
    plant(-2.436, -0.028, 0.019, 1.71)
    plant(2.488, 1.477, 0.014, 2.03)
    cat(2.25, -1.237, 0.017, -18)


def server(n):
    j = begin()
    workdesk(
        n,
        who=1,
        seat=2,
        content="active",
        extras="",
        size=4.718,
        shade=ivory,
        legs=clay,
    )
    for k in range(3):
        x = 1.762
        pad(shell, x, 0.622, 1.592 + 0.355 * k, 1.041, 0.912, 0.356, 0.183, 0.101)
        rounded(matte, x, 0.152, 1.589 + 0.355 * k, 0.206, 0.048, 0.029, 0.019)
        face(neon if n else cocoa, x + 0.319, 0.142, 1.571 + 0.357 * k, 0.042)
    plant(-1.886, 0.466, 1.418, 1.236)
    rotate(j, (0, -0.23, 0), -39)
    floor(n, 6.193, 5.192, clay, shell, "die", True)


def arch(n):
    floor(n, 5.615, 5.126, blush, peach, "power", False, r=0.788)
    rounded(berry, 0, 1.972, 2.038, 5.57, 4.219, 0.434, 0.742, 0.174)
    rounded(nectar, 0, 1.777, 2.065, 5.17, 3.807, 0.281, 0.591, 0.106)
    rotate_desk(
        n, 41, dx=-0.284, dy=-0.057, extras="", content="reading", who=0, seat=2
    )
    for z in [1.174, 2.375, 3.052]:
        pad(ivory, 1.651, 1.53, z, 1.664, 0.611, 0.143, 0.079)
    volumes(1.119, 1.409, 1.249, 4)
    volumes(1.872, 1.386, 1.251, 3)
    volumes(1.277, 1.429, 2.451, 3, True)
    plant(2.058, 1.426, 3.131, 0.844)
    plant(1.862, -0.255, 0.018, 2.267)


pair(69, equalizer, 6.517, 0.837, 11, 1.146)
pair(70, gaming, 6.931, 0.974, 18, 1.121, night="both")
pair(71, focus, 6.124, 1.188, 42, 1.196, cy=0.024)
pair(72, plantroom, 7.175, 1.619, 9, 0.977)
pair(73, server, 6.63, 0.988, 14, 1.14)
pair(74, arch, 6.71, 1.463, 9, 0.914)


def readinglight(x, y, h, scale=1):
    j = begin()
    coin(berry, 0, 0, 0.081, 0.354, 0.169, bevel=0.076)
    rod(copper, (0, 0, 0), (0, 0, 2.361), 0.057)
    sweep(
        copper,
        [
            (0, 0, 2.228),
            (0, 0, 2.821),
            (-0.259, -0.031, 3.122),
            (-0.589, -0.132, 3.044),
            (-0.62, -0.144, 2.967),
        ],
        0.055,
    )
    ball(cherry, -0.62, -0.144, 2.84, 0.419, 0.417, 0.266)
    coin(cherry, -0.62, -0.144, 2.737, 0.413, 0.146, bevel=0.03)
    coin(dayglow, -0.62, -0.144, 2.644, 0.373, 0.058)
    light(-0.62, -0.144, 2.513, 14, (1, 0.51, 0.242), 0.348, False)
    move(j, x, y, h, scale)


def circular(n):
    coin(shell, 0, -0.236, -0.234, 2.67, 0.481, bevel=0.174)
    coin(copper, 0, -0.236, -0.429, 2.641, 0.09, bevel=0.038)
    coin(peach, 0, -0.236, -0.82, 2.626, 0.841, bevel=0.132)
    # The front of the circular pedestal follows the circumference.
    for k in range(-5, 6):
        a = k * 9.32
        xx = 2.596 * sin(radians(a))
        yy = -0.236 - 2.596 * cos(radians(a))
        j = begin()
        if k < -3:
            if k == -4:
                rounded(matte, 0, 0, 0, 0.812, 0.719, 0.235, 0.189, 0.08)
                chip(0, -0.146, 0, 0.51, True)
        elif k <= 4:
            rounded(dark, 0, 0, 0, 0.387, 0.656, 0.199, 0.127, 0.067)
            lit = k < (1 if n else -2)
            rounded(
                neon if lit else off, 0, -0.094, 0, 0.264, 0.529, 0.127, 0.108, 0.048
            )
            if lit:
                glow(0, -0.222, 0, 0.98, 0.211)
        rotate(j, (0, 0, 0), a)
        move(j, xx, yy, -0.867)
    rotate_desk(
        n,
        -49,
        dy=-0.083,
        model="notebook",
        who=0,
        seat=1,
        extras="mug",
        size=3.418,
        shade=pearl,
        legs=plum,
    )
    readinglight(1.475, 1.293, 0.011, 1.072)


def memory(n):
    pad(plum, 0, -0.35, -0.783, 5.924, 4.903, 1.561, 0.674, 0.144)
    pad(shell, 0, -0.35, -0.095, 5.964, 4.938, 0.196, 0.67, 0.087)
    rounded(display, 0, -2.797, -0.855, 5.127, 1.157, 0.221, 0.263, 0.066)
    chip(-2.092, -2.932, -0.599, 0.402, True)
    rounded(neon, -2.092, -2.929, -1.132, 0.491, 0.231, 0.083, 0.041)
    for k in range(3):
        rounded(plum, -2.242 + 0.15 * k, -2.981, -1.128, 0.092, 0.143, 0.034, 0.013)
    for j in range(2):
        z = -0.614 - j * 0.513
        cnt = 8 + 8 * j
        for k in range(cnt):
            x = -1.621 + (k + 0.5) * 3.935 / cnt
            lit = k < (cnt // 2 if n else 1)
            rounded(
                (neon if not j else apricot) if lit else off,
                x,
                -2.936,
                z,
                3.51 / cnt,
                0.356,
                0.103,
                0.054,
                0.027,
            )
            if lit:
                glow(x, -3.014, z, 0.251, 0.123)
    rotate_desk(
        n,
        43,
        who=1,
        seat=0,
        model="classic",
        shade=shell,
        legs=plum,
        extras="books",
        size=3.966,
    )


def shared(n, partial=False):
    pad(lilac, 0, -0.221, -0.676, 10.173, 5.121, 1.334, 0.575, 0.184)
    pad(peach, 0, -0.221, -0.114, 10.243, 5.194, 0.227, 0.615, 0.096)
    for k in [-1, 1]:
        panel(n or (partial and k == 1), k * 2.463, -2.766, -0.736, 4.306, "bars")
        rotate_desk(
            n or (partial and k == 1),
            -41 * k,
            dx=k * 2.418,
            who=0 if k == -1 else 2,
            seat=1 if k == 1 else 0,
            model="new" if k == -1 else "classic",
            content="edit" if k == 1 else "active",
            size=3.45,
            extras="mug",
            legs=plum if k == 1 else clay,
        )
    plant(0, 1.633, 0, 2.426)


def timepiece(x, y, z, r, late=False):
    face(copper, x, y, z, r, 0.165)
    face(pearl, x, y - 0.087, z, r * 0.916, 0.096)
    for k in range(12):
        a = pi * k / 6
        face(
            berry,
            x + 0.744 * r * cos(a),
            y - 0.151,
            z + 0.744 * r * sin(a),
            0.046 * r,
            0.051,
        )
    a = pi / 6 if late else 0
    rod(
        matte,
        (x, y - 0.176, z),
        (x + r * 0.615 * sin(a), y - 0.176, z + r * 0.615 * cos(a)),
        0.045,
    )
    rod(matte, (x, y - 0.194, z), (x - 0.326 * r, y - 0.194, z + 0.207 * r), 0.057)
    face(rose, x, y - 0.216, z, 0.079 * r, 0.054)


def timed(n, early=False):
    floor(n and not early, 6.304, 5.118, clay, peach, "dots", True, y=-0.179)
    rounded(peach, 0, 2.129, 1.893, 6.314, 3.964, 0.403, 0.658, 0.148)
    for i in [-1, 1]:
        rounded(shell, i * 2.024, 1.907, 1.891, 1.799, 3.689, 0.086, 0.489, 0.038)
    timepiece(1.936, 1.725, 2.708, 0.845, n and not early)
    pad(sorbet, 1.914, 1.677, 1.467, 1.796, 0.492, 0.113, 0.054)
    volumes(1.204, 1.583, 1.529, 3, True)
    plant(2.46, 1.663, 1.51, 0.978)
    rotate_desk(
        n,
        49,
        dx=-0.696,
        dy=-0.163,
        who=2,
        seat=1,
        model="box",
        extras="",
        content="pause" if early else "active",
        size=3.48,
    )
    cat(2.236, 0.386, 0, -28)


def alcove(n):
    floor(n, 5.766, 4.953, lilac, matte, "power", True, y=-0.161)
    # A bent upper rail forms a continuous task light.
    arch = [(-2.567, 1.417, 0.083), (-2.567, 1.417, 1.95)]
    arch.extend(
        (2.567 * cos(k * pi / 64), 1.417, 1.95 + 2.494 * sin(k * pi / 64))
        for k in range(63, -1, -1)
    )
    arch.append((2.567, 1.417, 0.083))
    tube(ink, arch, 0.211)
    tube(rose, [(a, b - 0.229, c) for a, b, c in arch], 0.046)
    for x in [-2.57, 2.57]:
        coin(copper, x, 1.417, 0.094, 0.317, 0.202, bevel=0.068)
    light(0, -0.428, 4.3, 64, (1, 0.545, 0.266), 0.887, False)
    rotate_desk(
        n,
        -41,
        dy=-0.151,
        who=2,
        seat=2,
        model="classic",
        shade=ivory,
        legs=cocoa,
        extras="draft",
        size=3.577,
    )
    plant(-2.037, 0.851, 0.01, 1.953)


def panorama(n):
    floor(n, 8.437, 5.121, clay, plum, "pills", True, y=-0.307)
    rounded(sorbet, 0, 1.943, 2.187, 8.426, 4.462, 0.448, 0.843, 0.196)
    rounded(clay, 0, 1.692, 2.551, 7.547, 3.066, 0.281, 0.614, 0.095)
    rounded(dusk if n else glass, 0, 1.519, 2.56, 7.311, 2.892, 0.165, 0.518, 0.075)
    if n:
        face(sun, 2.529, 1.382, 3.334, 0.453, 0.063)
        face(dusk, 2.367, 1.346, 3.455, 0.399, 0.04)
        for k in range(30):
            x = -3.32 + 6.65 * (k * 47 % 103) / 103
            z = 2.093 + 1.723 * ((91 * k + 5) % 109) / 109
            if x < 1.98:
                face(sun, x, 1.386, z, 0.018 + 0.01 * (k % 3), 0.014)
    else:
        face(sun, 2.512, 1.387, 3.306, 0.409, 0.08)
        for x, z in [(1.221, 3.116), (-1.286, 3.605), (-3.017, 3.278)]:
            rounded(ivory, x, 1.371, z, 0.789, 0.172, 0.088, 0.081)
            ball(ivory, x, 1.315, z + 0.058, 0.186, 0.064, 0.128)
    for j in range(16):
        x = -3.377 + j * 0.45
        h = 0.41 + 0.573 * ((j * 7) % 5) / 5
        rounded(
            (board if j % 2 else lilac) if n else (peach if j % 2 else blush),
            x,
            1.303,
            1.573 + h / 2,
            0.467,
            h + 0.24,
            0.163,
            0.036,
        )
        for k in range(2):
            for row in range(2):
                if (3 * j + 2 * k + row) % 5:
                    rounded(
                        dayglow if n else ivory,
                        x + (k - 0.5) * 0.209,
                        1.201,
                        1.639 + h - 0.216 * row,
                        0.083,
                        0.114,
                        0.033,
                        0.018,
                    )
    for x in [-1.927, 0, 1.927]:
        block(shell, x, 1.183, 2.568, 0.118, 0.145, 2.847, 0.043)
    pad(ivory, 0, 1.065, 1.382, 7.617, 0.934, 0.207, 0.173, 0.076)
    rotate_desk(
        n,
        39,
        dx=-1.764,
        dy=-0.626,
        who=0,
        seat=2,
        shade=ivory,
        legs=clay,
        content="active",
        extras="mug",
        size=3.55,
    )
    plant(3.111, 0.897, 1.482, 1.631)
    cat(2.162, 0.915, 1.493, -21)
    pad(peach, 2.008, -0.093, 0.524, 2.78, 1.534, 0.942, 0.324, 0.076)
    for k in [-1, 1]:
        rounded(
            cream, 2.003 + k * 0.676, -0.871, 0.536, 1.291, 0.811, 0.128, 0.092, 0.057
        )
        face(ink, 2.003 + k * 0.676, -0.959, 0.633, 0.071, 0.054)
    volumes(2.856, -0.408, 1.002, 3, True)
    if n:
        light(-1.442, -0.268, 3.332, 19, (1, 0.245, 0.327), 0.43, False)


pair(75, circular, 6.379, 0.971, 23, 0.949)
pair(76, memory, 6.324, 0.731, 12, 1.091)
pair(77, shared, 10.794, 0.945, 12, 1.814, w=1450)
pair(78, timed, 6.764, 1.376, 10, 1.048)
pair(79, alcove, 7.036, 1.769, 9, 0.898, night="both")
pair(80, panorama, 8.996, 1.538, 9, 1.24, night="idle", w=1250)
capture(
    "78-wait", lambda: timed(True, True), 6.764, (0, -0.48, 1.376), 0, 10, 1060, 1011
)
capture(
    "77-mixed", lambda: shared(False, True), 10.794, (0, -0.48, 0.945), 0, 12, 1450, 799
)
