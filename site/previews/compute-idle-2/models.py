"""Original renders for the second idle-mode gallery. Blender 5.3 with Cycles."""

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
        vertices=80, radius=r, depth=h, location=(x, y, z)
    )
    return smooth(add(m, axis), min(r * 0.48, h * 0.49, bevel))


def ball(m, x, y, z, w, d, h, angle=0):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=64, ring_count=40, location=(x, y, z))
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


def area(x, y, z, size, energy, color):
    bpy.ops.object.light_add(type="AREA", location=(x, y, z))
    a = bpy.context.object
    a.data.shape = "DISK"
    a.data.size = size
    a.data.energy = energy
    a.data.color = color
    a.rotation_euler = (-a.location).to_track_quat("-Z", "Y").to_euler()


area(-4, -5, 7, 5, 1130, (1, 0.9, 0.83))
area(5, -2, 3, 4, 540, (1, 0.589, 0.619))
area(1, 4, 6, 4, 1180, (1, 0.64, 0.57))
area(-4, 1, 1, 3, 280, (1, 0.142, 0.23))
bpy.ops.object.camera_add()
camera = bpy.context.object
camera.data.type = "ORTHO"
scene.camera = camera


def capture(name, model, scale, z, angle, pitch, w, h):
    if chosen and name not in chosen:
        return
    for obj in all_parts:
        bpy.data.objects.remove(obj, do_unlink=True)
    all_parts.clear()
    model()
    a, b = math.radians(angle), math.radians(pitch)
    vec = Vector((math.sin(a) * math.cos(b), -math.cos(a) * math.cos(b), math.sin(b)))
    camera.location = vec * 20 + Vector((0, 0, z))
    camera.rotation_euler = (-vec).to_track_quat("-Z", "Y").to_euler()
    camera.data.ortho_scale = scale
    scene.render.resolution_x = w
    scene.render.resolution_y = h
    scene.render.filepath = str(out / (name + ".png"))
    bpy.ops.render.render(write_still=True)


def die(count):
    for side in [-1, 1]:
        for n in range(15):
            x = 0.257 * (n - 7)
            block(metal, x, side * 1.32, 0.057, 0.134, 0.47, 0.114, 0.049)
        for n in range(9):
            y = 0.256 * (n - 4)
            block(metal, side * 2.124, y, 0.057, 0.48, 0.133, 0.114, 0.052)
    block(cocoa, 0, 0, 0.18, 4.25, 2.62, 0.33, 0.145)
    block(clay, 0, 0, 0.362, 4.184, 2.585, 0.34, 0.139)
    block(ivory, 0, 0, 0.496, 4.025, 2.445, 0.25, 0.121)
    block(matte, 0, 0, 0.605, 3.692, 2.064, 0.183, 0.09)
    for i in range(8):
        x, y = (i % 4 - 1.5) * 0.877, (0.5 - i // 4) * 0.902
        on = i < count
        block(berry if on else cocoa, x, y, 0.714, 0.823, 0.84, 0.211, 0.103)
        block(rose if on else clay, x, y, 0.785, 0.804, 0.815, 0.235, 0.116)
        if on:
            block(pink, x, y, 0.874, 0.756, 0.767, 0.145, 0.071)
    coin(metal, -1.904, -1.102, 0.625, 0.05, 0.016)


def mouse():
    # Use a continuous surface with a flatter sole and a raised palm rest.
    for mat0, shift in [(berry, 0), (ivory, 0.135)]:
        vertices = []
        faces = []
        N = 72
        steps = 33
        for j in range(steps):
            theta = math.pi * (j / (steps - 1) - 0.5)
            for i in range(N):
                t = i * 2 * math.pi / N

                def power(k, r):
                    return math.copysign(abs(k) ** r, k)

                rr = power(math.cos(theta), 0.56)
                v = rr * power(math.sin(t), 0.73)
                x = 1.185 * rr * power(math.cos(t), 0.73) * (1 - 0.077 * v)
                a = power(math.sin(theta), 0.84)
                z = (
                    0.251
                    + shift
                    + (
                        a * 0.232
                        if a < 0
                        else a * (0.87 - v * 0.168)
                        if mat0 == ivory
                        else 0.32 * a
                    )
                )
                vertices.append((x, v * 1.969, z))
        for j in range(steps - 1):
            for i in range(N):
                a = j * N + i
                b = j * N + (i + 1) % N
                faces.append((a, b, b + N, a + N))
        mesh = bpy.data.meshes.new("Ergonomic shell")
        mesh.from_pydata(vertices, [], faces)
        mesh.materials.append(mat0)
        for face in mesh.polygons:
            face.use_smooth = True
        ob = bpy.data.objects.new("Mouse", mesh)
        bpy.context.collection.objects.link(ob)
        all_parts.append(ob)

    def shell(y):
        return 0.386 + (0.87 - y * 0.168) * (1 - abs(y) ** (2 / 0.56)) ** 0.42

    track = [(0, i / 100 * 1.969, shell(i / 100)) for i in range(0, 101)]
    tube(cocoa, track, 0.014)
    for k in [-1, 1]:
        tube(
            cocoa,
            [
                (
                    k * i / 100 * 1.185,
                    0,
                    0.386 + 0.87 * (1 - abs(i / 100) ** (2 / 0.56)) ** 0.42,
                )
                for i in range(101)
            ],
            0.014,
        )
    ball(ink, 0, 0.855, 1.161, 0.183, 0.434, 0.082)
    coin(pink, 0, 0.882, 1.123, 0.337, 0.211, (0, 90, 0), 0.07)
    for a in range(-7, 8):
        theta = 0.15 * a
        block(
            berry,
            0,
            0.882 + math.sin(theta) * 0.34,
            1.123 + math.cos(theta) * 0.34,
            0.135,
            0.016,
            0.013,
            0.006,
            (-math.degrees(theta), 0, 0),
        )


def lock(closed):
    # Padlock with an upright shackle and inset keyhole.
    cx = 0 if closed else -1.47
    h = 2.79 if closed else 3.13
    arc = [
        (
            cx + 0.735 * math.cos(i * math.pi / 68),
            0,
            h + 0.735 * math.sin(i * math.pi / 68),
        )
        for i in range(69)
    ]
    tube(
        metal,
        [(cx + 0.735, 0, 1.55), *arc, (cx - 0.735, 0, 1.81 if closed else 2.48)],
        0.231,
    )
    for x in [-0.735, 0.735]:
        coin(cocoa, x, 0, 1.922, 0.284, 0.112)
    block(clay, 0, 0, 1.0, 2.84, 1.195, 1.974, 0.336)
    block(ivory, 0, -0.184, 1, 2.82, 0.939, 1.953, 0.338)
    coin(berry, 0, -0.655, 1.146, 0.287, 0.139, (90, 0, 0))
    block(berry, 0, -0.661, 0.839, 0.202, 0.136, 0.653, 0.065)
    coin(rose, 0, -0.738, 1.151, 0.16, 0.05, (90, 0, 0))


def ram(count):
    block(clay, 0, 0, 0.04, 5.608, 1.856, 0.273, 0.134)
    block(ivory, 0, 0.05, 0.184, 5.516, 1.661, 0.211, 0.1)
    for k in range(37):
        if k == 19:
            continue
        block(metal, (k - 18) * 0.136, -0.896, 0.04, 0.104, 0.619, 0.111, 0.034)
    for k in range(16):
        x = (k % 8 - 3.5) * 0.647
        y = 0.393 - (k // 8) * 0.707
        block(cocoa, x, y, 0.301, 0.587, 0.622, 0.129, 0.062)
        block(rose if k < count else matte, x, y, 0.375, 0.571, 0.602, 0.186, 0.092)
        block(
            blush if k < count else ink,
            x - 0.098,
            y - 0.166,
            0.47,
            0.246,
            0.033,
            0.012,
            0.006,
        )


for n in (0, 1, 4):
    capture("processor-" + str(n), lambda: die(n), 5.52, 0.38, -16, 37, 720, 460)
capture("pointer", mouse, 5.02, 0.52, -32, 39, 800, 750)
capture("locked", lambda: lock(True), 4.64, 1.812, 14, 13, 648, 720)
capture("unlocked", lambda: lock(False), 5.95, 2, 12, 15, 648, 720)
for n in (1, 8):
    capture("memory-" + str(n), lambda: ram(n), 6.27, 0, -12, 49, 928, 480)


def smalllock(x, y, z, f):
    points = [(x + 0.233 * f, y, z)]
    points.extend(
        (
            x + 0.233 * f * math.cos(i * math.pi / 40),
            y,
            z + (0.223 + 0.233 * math.sin(i * math.pi / 40)) * f,
        )
        for i in range(41)
    )
    points.append((x - 0.233 * f, y, z))
    tube(apricot, points, 0.057 * f)
    block(rose, x, y, z - 0.147 * f, 0.77 * f, 0.11 * f, 0.48 * f, 0.047 * f)
    coin(ink, x, y - 0.059 * f, z - 0.122 * f, 0.075 * f, 0.033, (90, 0, 0))


def editor(x, y, z, scale=1):
    for j, (w, c) in enumerate(
        [(1.773, pink), (1.059, ivory), (2.078, blush), (1.338, ivory), (1.81, ivory)]
    ):
        block(
            c,
            x + (-1.13 + w / 2) * scale,
            y,
            z + (0.517 - 0.267 * j) * scale,
            w * scale,
            0.068,
            0.126 * scale,
            0.034,
        )


def screen(away, wide=False):
    cx = 0
    block(clay, cx, 0.4, 0.109, 2.669, 1.4, 0.216, 0.101)
    block(clay, cx, 0.48, 0.773, 0.893, 0.538, 1.384, 0.182)
    block(ivory, cx, 0.25, 2.17, 4.69, 0.61, 3.05, 0.304)
    block(berry if away else matte, cx, 0.074, 2.253, 4.392, 0.35, 2.622, 0.174)
    block(ink if away else night, cx, 0.012, 2.248, 4.334, 0.287, 2.549, 0.142)
    if away:
        smalllock(cx, -0.146, 2.205, 1.362)
    else:
        editor(cx, -0.145, 2.23, 1.186)
    coin(rose, cx, -0.05, 0.799, 0.033, 0.03, (90, 0, 0))
    if wide:
        block(cocoa, 0, 0, -0.196, 6.459, 4.38, 0.32, 0.159)
        block(ivory, 0, 0, -0.088, 6.68, 4.47, 0.18, 0.089)
        keypad(-0.35, -1.328, 0.003)
        ball(pink, 1.76, -1.287, 0.171, 0.283, 0.449, 0.207, -5)


def keypad(x=0, y=0, z=0):
    block(clay, x, y, z + 0.063, 3.3, 1.247, 0.126, 0.058)
    for k in range(4):
        for i in range(11):
            if k == 0 and 3 < i < 8:
                continue
            span = 5 if k == 0 and i == 3 else 1
            block(
                berry if span > 1 else (nectar if i == 0 or i == 10 else ivory),
                x + (i - 5 + (span - 1) * 0.5) * 0.283,
                y + (k - 1.5) * 0.278,
                z + 0.157,
                span * 0.283 - 0.026,
                0.252,
                0.128,
                0.054,
            )


def compact(away):
    block(blush, 0, 0, 0.153, 4.397, 2.709, 0.267, 0.131)
    block(ink, 0, 0, 0.043, 3.714, 2.204, 0.083, 0.04)
    block(berry, 0, -0.796, 0.284, 1.486, 0.772, 0.022, 0.01)
    block(clay, 0, -0.796, 0.298, 1.427, 0.71, 0.018, 0.008)
    keypad(0, 0.377, 0.271)
    block(pink, 0, 1.25, 1.693, 4.34, 0.248, 2.891, 0.124)
    block(ink if away else night, 0, 1.169, 1.719, 4.188, 0.18, 2.651, 0.09)
    if away:
        smalllock(0, 1.04, 1.666, 1.21)
    else:
        editor(0, 1.031, 1.67, 1.221)


def book():
    block(pink, 0, 0, 0.11, 4.92, 3.324, 0.218, 0.107)
    block(berry, 0, 0, 0.207, 0.401, 3.46, 0.392, 0.187)
    for side in [-1, 1]:
        x = side * 1.175
        for j in range(4):
            block(
                paper if j == 3 else ivory,
                x,
                0,
                0.262 + j * 0.078,
                2.277,
                3.109,
                0.108,
                0.053,
                (0, -3.7 * side, 0),
            )
        for j in range(10):
            if j == 5 and side == 1:
                continue
            size = 1.365 if j in (0, 4, 9) else 1.778
            block(
                pink if not j else clay,
                x + (size - 1.778) * 0.5,
                1.189 - j * 0.25,
                0.575 + side * (size - 1.778) * 0.032,
                size,
                0.131 if not j else 0.088,
                0.041,
                0.018,
                (0, -3.7 * side, 0),
            )
    block(berry, -1.57, -1.56, 0.432, 0.36, 0.953, 0.05, 0.02, (0, 3.7, 0))
    for c in [-0.359, 0.866]:
        bpy.ops.mesh.primitive_torus_add(
            major_radius=0.562,
            minor_radius=0.048,
            location=(c, -0.646, 0.724),
            major_segments=80,
            minor_segments=18,
        )
        add(matte)
    tube(matte, [(-0.96, -0.582, 0.72), (-0.96, 0.974, 0.964)], 0.041)
    tube(matte, [(1.473, -0.582, 0.72), (1.473, 0.974, 0.964)], 0.041)
    tube(matte, [(0.204, -0.62, 0.724), (0.31, -0.62, 0.724)], 0.044)


def timer():
    coin(berry, 0, 0.06, 0.23, 1.667, 0.638, bevel=0.195)
    coin(ivory, 0, 0.06, 0.463, 1.58, 0.371, bevel=0.185)
    coin(paper, 0, 0.06, 0.646, 1.404, 0.03)
    for i in range(60):
        t = 2 * math.pi * i / 60
        r = 1.25 if i % 5 == 0 else 1.3
        block(
            ink if i % 5 == 0 else cocoa,
            math.sin(t) * r,
            0.06 + math.cos(t) * r,
            0.672,
            0.051 if i % 5 == 0 else 0.022,
            0.19 if i % 5 == 0 else 0.095,
            0.028,
            0.012,
            (0, 0, -i * 6),
        )
    block(matte, 0, 0.477, 0.707, 0.079, 0.919, 0.062, 0.03)
    block(pink, 0.324, 0.615, 0.766, 0.077, 1.353, 0.089, 0.036, (0, 0, -30))
    coin(berry, 0, 0.06, 0.82, 0.147, 0.124)
    coin(metal, 0, 1.826, 0.244, 0.216, 0.354, (90, 0, 0))
    coin(pink, 0, 2.006, 0.244, 0.411, 0.205, (90, 0, 0), 0.094)


for flag in (False, True):
    suffix = "idle" if flag else "busy"
    capture("laptop-" + suffix, lambda: compact(flag), 6.32, 1.342, -19, 20, 808, 625)
    capture("desk-" + suffix, lambda: screen(flag, True), 8.92, 1.111, 23, 35, 640, 492)
    capture("screen-" + suffix, lambda: screen(flag), 5.85, 1.798, 20, 9, 644, 514)
capture("reading", book, 6.497, 0.374, -17, 52, 765, 587)
capture("delay", timer, 4.578, 0.36, -17, 54, 620, 630)
