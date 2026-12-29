"""Run with Blender in background mode. Render stand-alone transparent illustrations."""

import math
import os
import random
import sys
from math import cos, pi, sin

import bpy
from mathutils import Vector

random.seed(1)
sc = bpy.context.scene
bpy.ops.object.select_all(action="SELECT")
bpy.ops.object.delete(use_global=False)
sc.render.engine = "CYCLES"
sc.cycles.samples = int(os.getenv("SAMPLES", "14"))
sc.cycles.use_denoising = True
sc.cycles.max_bounces = 5
sc.render.film_transparent = True
sc.render.image_settings.file_format = "PNG"
sc.render.image_settings.color_mode = "RGBA"
sc.render.resolution_percentage = int(os.getenv("RES", "100"))
sc.view_settings.view_transform = "AgX"
sc.view_settings.look = "AgX - Medium High Contrast"
sc.view_settings.exposure = -0.55
sc.world.node_tree.nodes.get("Background").inputs[0].default_value = (
    0.42,
    0.32,
    0.36,
    1,
)
sc.world.node_tree.nodes.get("Background").inputs[1].default_value = 0.7
sc.render.threads_mode = "FIXED"
sc.render.threads = 7


def material(name, color, rough=0.45, grain=False, glow=0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    tree = m.node_tree
    bs = tree.nodes.get("Principled BSDF")
    bs.inputs["Base Color"].default_value = (*color, 1)
    bs.inputs["Roughness"].default_value = rough
    if glow:
        bs.inputs["Emission Color"].default_value = (*color, 1)
        bs.inputs["Emission Strength"].default_value = glow
    if grain:
        tex = tree.nodes.new("ShaderNodeTexNoise")
        tex.inputs["Scale"].default_value = 96
        tex.inputs["Detail"].default_value = 2
        coord = tree.nodes.new("ShaderNodeTexCoord")
        bump = tree.nodes.new("ShaderNodeBump")
        bump.inputs["Strength"].default_value = 0.46
        bump.inputs["Distance"].default_value = 0.014
        ramp = tree.nodes.new("ShaderNodeValToRGB")
        for i, e in enumerate(ramp.color_ramp.elements):
            e.position = 0.26 + i * 0.45
            e.color = (*(v * (0.68 + i * 0.48) for v in color), 1)
        for a, b in [
            (coord.outputs["Object"], tex.inputs["Vector"]),
            (tex.outputs["Fac"], ramp.inputs[0]),
            (ramp.outputs[0], bs.inputs["Base Color"]),
            (tex.outputs["Fac"], bump.inputs["Height"]),
            (bump.outputs[0], bs.inputs["Normal"]),
        ]:
            tree.links.new(a, b)
    return m


sand = material("Biscuit", (0.85, 0.59, 0.40), 0.51, True)
milk = material("Vanilla", (0.98, 0.81, 0.64), 0.52, True)
white = material("Salt", (1.0, 0.9, 0.8), 0.24)
blush = material("Blush", (0.87, 0.23, 0.32), 0.48, True)
berry = material("Raspberry", (0.64, 0.018, 0.12), 0.23)
red = material("Poppy", (0.94, 0.056, 0.21), 0.4, True)
hot = material("Neon", (1, 0.002, 0.16), 0.24, False, 2.4)
bulb = material("Bulb", (1, 0.42, 0.15), 0.24, False, 4.0)
dark = material("Glass", (0.035, 0.009, 0.023), 0.23)
ink = material("Blackberry", (0.075, 0.019, 0.032), 0.49, True)
edge = material("Biscuit edge", (0.41, 0.168, 0.097), 0.45, True)
bean = material("Coffee", (0.08, 0.018, 0.005), 0.22)
bean.node_tree.nodes.get("Principled BSDF").inputs[
    "Specular IOR Level"
].default_value = 0.076
wood = material("Peach", (0.94, 0.39, 0.235), 0.52, True)
wave = material("Petal", (0.98, 0.39, 0.48), 0.21)
brass = material("Copper", (0.63, 0.182, 0.07), 0.28)
brass.node_tree.nodes.get("Principled BSDF").inputs["Metallic"].default_value = 0.7
objs = []
rots = lambda a: tuple(math.radians(x) for x in a)


def shape(m, rot):
    o = bpy.context.object
    o.rotation_euler = rots(rot)
    o.data.materials.append(m)
    for p in o.data.polygons:
        p.use_smooth = True
    objs.append(o)
    return o


def bevel(o, b):
    if b:
        mod = o.modifiers.new("Rounded", "BEVEL")
        mod.width = b
        mod.segments = 8
        mod.harden_normals = True
    o.modifiers.new("Normal", "WEIGHTED_NORMAL")
    return o


def box(p, d, b, m, rot=(0, 0, 0)):
    bpy.ops.mesh.primitive_cube_add(size=1, location=p)
    o = bpy.context.object
    for v in o.data.vertices:
        for i in range(3):
            v.co[i] *= d[i]
    return bevel(shape(m, rot), min(b, min(d) * 0.498))


def disk(p, r, h, m, b=0.02, rot=(0, 0, 0)):
    bpy.ops.mesh.primitive_cylinder_add(vertices=80, radius=r, depth=h, location=p)
    return bevel(shape(m, rot), min(b, h * 0.499, r * 0.45))


def orb(p, d, m, rot=(0, 0, 0)):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=40, ring_count=24, location=p)
    o = shape(m, rot)
    o.scale = d
    return o


def ring(p, r, t, m, rot=(0, 0, 0)):
    bpy.ops.mesh.primitive_torus_add(
        major_radius=r, minor_radius=t, major_segments=80, minor_segments=18, location=p
    )
    return shape(m, rot)


def group(start, p, s=1, angle=0):
    # Rotate and scale around each model's own origin
    from mathutils import Matrix

    mat = (
        Matrix.Translation(p)
        @ Matrix.Rotation(angle * pi / 180, 4, "Z")
        @ Matrix.Scale(s, 4)
    )
    bpy.context.view_layer.update()
    for o in objs[start:]:
        o.matrix_world = mat @ o.matrix_world


def coffee(p=(0, 0, 0), s=1, angle=-16):
    i = len(objs)
    disk((0, 0, 0.09), 1.29, 0.18, milk, 0.08)
    ring((0, 0, 0.141), 1.21, 0.05, milk)
    disk((0, 0, 0.20), 0.64, 0.18, berry, 0.09)
    disk((0, 0, 0.645), 0.852, 0.91, berry, 0.369)
    disk((0, 0, 0.947), 0.855, 0.292, berry, 0.049)
    ring((0, 0, 1.086), 0.805, 0.055, wave)
    disk((0, 0, 1.063), 0.817, 0.09, white)
    disk((0, 0, 1.114), 0.764, 0.012, bean)
    ring((0, 0, 1.12), 0.735, 0.014, edge)
    for x, y, r in [
        (0.1, 0.64, 0.034),
        (0.21, 0.67, 0.016),
        (-0.02, 0.66, 0.019),
        (-0.55, -0.39, 0.023),
    ]:
        orb((x, y, 1.12), (r, r, 0.009), wood)
    ring((0.952, 0, 0.711), 0.328, 0.104, berry, (90, 0, 0))
    for k in range(2):
        x = -0.23 + 0.265 * k
        box((x, -0.999, 0.287), (0.23, 0.23, 0.2), 0.03, milk, (0, 0, k * 30))
    group(i, p, s, angle)


def keys(p=(0, 0, 0), s=1, angle=0):
    i = len(objs)
    box((0, 0, 0.105), (3.77, 1.41, 0.21), 0.105, sand)
    box((0, 0, 0.192), (3.6, 1.29, 0.072), 0.036, edge)
    for r in range(4):
        for n in range(12):
            if r == 0 and n in range(4, 9):
                continue
            span = 6 if r == 0 and n == 3 else 1
            box(
                ((n - 5.5 + (span - 1) / 2) * 0.29, (r - 1.5) * 0.307, 0.265),
                (0.29 * span - 0.023, 0.278, 0.182),
                0.057,
                red if span == 6 or (r, n) == (3, 0) else (blush if n == 11 else milk),
            )
    group(i, p, s, angle)


def mouse(p=(0, 0, 0), s=1, angle=0):
    i = len(objs)
    box((0, 0, 0.156), (0.776, 1.29, 0.292), 0.14, berry)
    box((0, -0.222, 0.307), (0.814, 0.976, 0.478), 0.232, red)
    for x in [-1, 1]:
        box((x * 0.199, 0.372, 0.323), (0.386, 0.588, 0.336), 0.143, blush, (-8, 0, 0))
    disk((0, 0.34, 0.479), 0.087, 0.092, milk, 0.032, (0, 90, 0))
    group(i, p, s, angle)


def screen(x, y, z, s):
    for k in range(5):
        h = [0.22, 0.45, 0.71, 0.45, 0.22][k]
        box(
            (x + (k - 2) * 0.211 * s, y - 0.037, z),
            (0.126 * s, 0.12 * s, h * s),
            0.06 * s,
            hot,
        )


def desktop(p=(0, 0, 0), s=1, angle=0):
    i = len(objs)
    box((0, 0, 0.122), (2.8, 1.59, 0.24), 0.11, edge)
    box((0, 0, 0.42), (3.12, 1.85, 0.563), 0.195, sand)
    box((0, 0, 1.902), (3.09, 1.86, 2.49), 0.417, milk)
    box((0, -0.663, 1.96), (2.73, 0.67, 2.024), 0.326, sand)
    box((0, -0.86, 1.96), (2.472, 0.41, 1.786), 0.204, dark)
    screen(0, -1.027, 1.96, 1.44)
    box((0.665, -0.921, 0.441), (1.06, 0.059, 0.090), 0.028, ink)
    disk((-0.973, -0.937, 0.441), 0.13, 0.115, berry, 0.045, (90, 0, 0))
    disk((-0.63, -0.937, 0.441), 0.039, 0.048, bulb, 0.019, (90, 0, 0))
    for k in range(7):
        box((1.544, 0.205 + k * 0.071, 1.47), (0.012, 0.037, 0.6), 0.003, edge)
    group(i, p, s, angle)


def laptop(p=(0, 0, 0), s=1, angle=0):
    i = len(objs)
    box((0, 0, 0.115), (4, 2.5, 0.23), 0.113, blush)
    box((0, -0.74, 0.23), (1.4, 0.71, 0.04), 0.019, wood)
    keys((0, 0.328, 0.158), 0.86)
    j = len(objs)
    box((0, 0, 1.23), (3.98, 0.28, 2.55), 0.139, red)
    box((0, -0.102, 1.23), (3.83, 0.145, 2.39), 0.071, ink)
    for k in range(7):
        x = -1.4 if k in (0, 3, 6) else -1.2
        w = [0.83, 1.51, 0.48, 1.04, 1.75, 0.82, 1.16][k]
        z = 1.97 - 0.239 * k
        box(
            (x + w * 0.5, -0.176, z),
            (w, 0.06, 0.084),
            0.03,
            [hot, blush, sand, milk, hot, blush, sand][k],
        )
    for o in objs[j:]:
        o.rotation_euler.x = -0.19
        o.location.y += 1.05 + 0.19 * o.location.z
        o.location.z += 0.196
    group(i, p, s, angle)


def mini(p=(0, 0, 0), s=1, angle=0):
    i = len(objs)
    box((0, 0, 0.06), (2.54, 1.88, 0.12), 0.06, ink)
    box((0, 0, 0.75), (3, 2.39, 1.31), 0.267, sand)
    for x in [-0.812, -0.38]:
        box((x, -1.193, 0.66), (0.28, 0.043, 0.104), 0.02, ink)
    disk((0.88, -1.206, 0.659), 0.184, 0.093, berry, 0.039, (90, 0, 0))
    disk((0.88, -1.257, 0.659), 0.056, 0.02, hot, 0.01, (90, 0, 0))
    for n in range(13):
        box((1.499, -0.514 + n * 0.104, 0.718), (0.015, 0.058, 0.577), 0.007, edge)
    for n in range(7):
        box((-0.733, -0.36 + n * 0.124, 1.40), (0.64, 0.064, 0.014), 0.006, edge)
    group(i, p, s, angle)


def plant(p=(0, 0, 0), s=1, angle=0):
    i = len(objs)
    disk((0, 0, 0.356), 0.46, 0.693, milk, 0.202)
    disk((0, 0, 0.672), 0.398, 0.079, edge)
    for k in range(9):
        a = pi * 2 * k / 9
        size = random.uniform(0.4, 0.82)
        orb(
            (cos(a) * 0.28, sin(a) * 0.28, 0.72 + size * 0.68),
            (0.096, 0.183, size),
            [blush, red, berry][k % 3],
            (0, 31, a * 180 / pi),
        )
    group(i, p, s, angle)


def desk():
    box((0, 0, -0.18), (8.35, 4.63, 0.362), 0.18, sand)
    box((0, 0, -0.367), (8.08, 4.36, 0.122), 0.06, berry)
    desktop((-0.29, 0.8, 0), 1.22, -5)
    keys((-0.1, -1.317, 0), 0.935, -4)
    mouse((2.23, -1.21, 0), 0.966, -22)
    coffee((-2.981, -0.88, 0), 0.796, 20)
    plant((2.85, 1, 0), 1.13)
    for k in range(3):
        h = 1.77 + 0.55 * sin(k * 6 + 4)
        box(
            (-3.544 + k * 0.436, 1.334, h / 2),
            (0.43, 1.29, h),
            0.088,
            [berry, blush, milk][k],
        )
        box((-3.544 + k * 0.436, 0.684, h * 0.26), (0.302, 0.034, 0.077), 0.016, brass)


def light(p, size, power, color):
    bpy.ops.object.light_add(type="AREA", location=p)
    o = bpy.context.object
    o.data.energy = power
    o.data.color = color
    o.data.shape = "DISK"
    o.data.size = size
    o.rotation_euler = (-o.location).to_track_quat("-Z", "Y").to_euler()


light((-4, -5, 7.5), 5, 1120, (1, 0.855, 0.769))
light((6, -2, 4), 4.5, 646, (1, 0.46, 0.53))
light((0, 4, 6), 3, 1325, (1, 0.635, 0.572))
light((-5, 1, 2), 3, 318, (1, 0.19, 0.313))
bpy.ops.object.camera_add()
cam = bpy.context.object
cam.data.type = "ORTHO"
sc.camera = cam


def shot(title, func, scale, z, azimuth=15, elevation=23, w=840, h=680):
    if (
        len(sys.argv) > 1
        and "--" in sys.argv
        and title not in sys.argv[sys.argv.index("--") + 1 :]
    ):
        return
    for o in objs:
        bpy.data.objects.remove(o, do_unlink=True)
    objs.clear()
    random.seed(42)
    func()
    a, b = rots((azimuth, elevation))
    direction = Vector((sin(a) * cos(b), -cos(a) * cos(b), sin(b)))
    cam.location = direction * 20 + Vector((0, 0, z))
    cam.rotation_euler = (-direction).to_track_quat("-Z", "Y").to_euler()
    cam.data.ortho_scale = scale
    sc.render.resolution_x = w
    sc.render.resolution_y = h
    sc.render.filepath = os.path.abspath(os.environ["RENDERS"] + "/" + title + ".png")
    bpy.ops.render.render(write_still=True)


shot("studio", desk, 9.51, 1.36, 9, 23, 1280, 866)
shot("cup", coffee, 2.93, 0.327, 12, 41, 640, 640)
shot("desktop", desktop, 4.98, 1.46, 22, 16, 760, 700)
shot("notebook", laptop, 5.76, 1.232, -21, 19, 760, 700)
shot("mini", mini, 4.65, 0.72, 27, 26, 760, 700)
shot("keyboard", keys, 4.71, 0.186, -22, 41, 700, 456)
shot("mouse", mouse, 1.86, 0.231, 35, 42, 580, 500)


def room():
    box((0, 0.1, -0.19), (12, 5, 0.38), 0.185, sand)
    box((0, 0.1, -0.365), (11.76, 4.83, 0.18), 0.086, blush)
    for i in [-1, 1]:
        x = i * 2.925
        box((x, 2.37, 2.24), (6.1, 0.67, 4.72), 0.332, wood if i < 0 else blush)
        box((x, 0, 1.25), (5.24, 2.75, 0.223), 0.107, milk)
        for k in [-1, 1]:
            box((x + k * 2.093, 0, 0.612), (0.274, 2.22, 1.236), 0.127, sand)
        box((x, -1.67, 0.648), (1.336, 0.993, 0.338), 0.167, red if i < 0 else blush)
        disk((x, -1.67, 0.277), 0.146, 0.567, brass)
        disk((x, -1.67, 0.079), 0.534, 0.153, berry)
    box((0, 0.525, 2.263), (0.34, 3.59, 4.642), 0.166, milk)
    desktop((3.16, 0.4, 1.367), 0.808, 7)
    keys((3.19, -0.865, 1.367), 0.68)
    mouse((4.86, -0.866, 1.367), 0.59)
    plant((1.185, 0, 1.367), 0.75)
    disk((1.11, 1.993, 3.641), 0.585, 0.194, sand, 0.074, (90, 0, 0))
    disk((1.11, 1.884, 3.641), 0.5, 0.05, milk, 0.015, (90, 0, 0))
    box((1.11, 1.84, 3.807), (0.048, 0.051, 0.317), 0.019, ink)
    box((1.211, 1.84, 3.697), (0.238, 0.053, 0.06), 0.02, ink, (0, -27, 0))
    laptop((-2.8, -0.11, 1.367), 0.806, -6)
    coffee((-4.802, -0.5, 1.367), 0.45, 0)
    plant((-0.86, 0.576, 1.367), 0.746)
    box((-3.06, 1.583, 3.68), (3.82, 0.837, 0.162), 0.073, milk)
    for k in range(6):
        h = 0.68 - 0.089 * (k % 3)
        box(
            (-4.451 + k * 0.266, 1.48, 3.76 + h * 0.5),
            (0.255, 0.536, h),
            0.042,
            [berry, blush, milk][k % 3],
        )
    orb((-1.878, 1.379, 4.06), (0.301, 0.301, 0.301), bulb)


def book():
    box((0, 0, 0.16), (2.72, 3.33, 0.212), 0.096, berry)
    box((0, 0, 0.356), (2.634, 3.204, 0.387), 0.121, milk)
    box((0, 0, 0.601), (2.72, 3.33, 0.167), 0.078, red)
    box((-1.224, 0, 0.373), (0.343, 3.34, 0.696), 0.163, berry)
    box((0.648, -1.55, 0.365), (0.404, 0.964, 0.067), 0.031, blush)
    for n in range(3):
        box(
            (0.031, 0.9 - 0.211 * n, 0.688),
            (1.561 - 0.266 * n, 0.095, 0.055),
            0.022,
            milk,
        )
    for x in [-0.372, 0.609]:
        ring((x, -0.487, 0.765), 0.444, 0.056, ink)
    for x in [-0.874, 1.111]:
        box((x, 0.16, 0.808), (0.07, 1.402, 0.077), 0.033, ink)
    box((0.119, -0.446, 0.777), (0.139, 0.086, 0.067), 0.03, ink)


shot("rooms", room, 13.075, 1.812, 0, 12, 1520, 800)
shot("book", book, 5.46, 0.32, -22, 47, 660, 576)
