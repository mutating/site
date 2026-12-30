"""Cycles assets for the two-desk demo. Z is up, +Y points into the monitor.
Each moving layer uses the same orthographic camera as the room. No world-space
translation is baked into a walk frame, so playback can follow the planted feet.
"""

import json
from math import sin, cos, radians, pi, sqrt
import os
from pathlib import Path
import sys
from mathutils import Vector, Matrix

sys.path.insert(0, str(Path(__file__).resolve().parent))
import studios as s  # noqa: E402
from studios import a, g, ball, coin, pad, rod, sweep, rotate, move, begin  # noqa: E402

pitch = 18.5
sin_p, cos_p = sin(radians(pitch)), cos(radians(pitch))
table_x = 2.78
yaw = 44
seat_x = table_x - 0.915 * sin(radians(yaw))
V = Vector


def rot(deg, axis="Z"):
    return Matrix.Rotation(radians(deg), 3, axis)


def place(side, v):
    pivot = V((0, -0.235, 0))
    return V((side * table_x, 0, 0)) + pivot + rot(-side * yaw) @ (V(v) - pivot)


def xy(v):
    return [round(v[0] * 100, 2), round((v[1] * sin_p + v[2] * cos_p) * 100, 2)]


def station(side):
    s.n = 23 if side < 0 else 31
    _, _, desk, keyboard, seat, leaves, cushion, _ = s.scenes[s.n]
    s.angle = g.angle = -side * yaw
    s.pitch = g.pitch = pitch
    g.screen_turn = 0.382 if side < 0 else 0
    return desk, keyboard, seat, leaves, cushion


def laptop_books():
    # Three staggered hardbacks beside the laptop. Face the spines towards the viewer.
    z = s.top
    for cover, width, depth, height, angle, offset in [
        (s.mulberry, 0.775, 0.556, 0.192, 3, 0),
        (a.peach, 0.687, 0.507, 0.125, 17, -0.043),
        (s.red, 0.578, 0.439, 0.156, -12, 0.012),
    ]:
        book = begin()
        for level in (0.014, height - 0.014):
            pad(cover, 0, 0, level, width, depth, 0.028, 0.035, 0.012)
        pad(
            a.paper,
            -0.014,
            0,
            height / 2,
            width - 0.065,
            depth - 0.034,
            height - 0.05,
            0.022,
            0.011,
        )
        spine = width / 2 - 0.03
        a.block(cover, spine, 0, height / 2, 0.072, depth, height, 0.03)
        if cover == s.mulberry:
            for end in (-1, 1):
                a.block(
                    s.copper,
                    spine + 0.036,
                    end * depth * 0.32,
                    height / 2,
                    0.012,
                    0.031,
                    height - 0.035,
                )
        rotate(book, (0, 0, 0), angle)
        move(book, -1.73 + offset, 0.35, z)
        z += height


def scenery(blank=True):
    # Move the original small rim light clear of the two keyboards.
    a.lights[3][0].location = (-1.6, 2.98, 3.85)
    a.lights[3][0].data.energy = 47
    a.lights[0][0].data.size = 6.7
    a.lights[1][0].data.size = 7
    a.lights[0][0].data.energy = 565
    a.lights[1][0].data.energy = 620
    a.lights[2][0].data.size = 6
    # Single thin, bevelled slab with two inset light strips in the front edge.
    pad(s.biscuit_rose, 0, -0.058, -0.181, 11.34, 5.59, 0.362, 0.728, 0.106)
    pad(s.sand, 0, -0.058, -0.091, 11.355, 5.606, 0.189, 0.729, 0.091)
    for side in (-1, 1):
        x = side * table_x
        g.rounded(s.rosewood, x, -2.857, -0.219, 3.695, 0.217, 0.058, 0.108, 0.027)
        g.rounded(s.espresso, x, -2.891, -0.219, 3.622, 0.157, 0.039, 0.079, 0.017)
        for i in range(8):
            g.rounded(
                s.dusk,
                x + 0.437 * (i - 3.5),
                -2.917,
                -0.219,
                0.388,
                0.101,
                0.031,
                0.049,
                0.013,
            )
        desk, keyboard, _, leaves, _ = station(side)
        start = begin()
        s.table(desk)
        s.terminal(None if blank else side > 0, s.n)
        s.keypad(keyboard)
        if side < 0:
            # Variant 02, including its ceramic pot and the five curved leaves.
            pot = begin()
            g.plant(0, 0, 0, 1, s.angle, g.milk)
            move(pot, -1.942, 0.767, s.top, 0.946)
            a.shell = s.rose
            a.volumes(1.728, 0.365, s.top, 2, True)
        else:
            s.greenery(leaves, side)
            laptop_books()
        rotate(start, (0, -0.235, 0), s.angle)
        move(start, x, 0, 0)


def head(deg, tilt, hair_only):
    start = begin()
    crown, bun = a.worker_head()
    move(start, 0, 1.125, -2.002)
    rotate(start, (0, 0, 0), tilt, "X")
    rotate(start, (0, 0, 0), deg)
    # Preserve the shadows and occlusion of the full model in both passes.
    for part in a.all_parts[start:]:
        if hair_only:
            part.is_holdout = part not in bun
        else:
            part.visible_camera = part not in bun
    return xy((bun[0] if hair_only else crown).location)


def capture(label, fn, w, h, center=0, ceiling=413, res=1):
    # One model unit projects to 100 logical canvas pixels at any tile size.
    a.capture(
        label,
        fn,
        max(w, h) / 100,
        (center, 0, (ceiling - h * 0.5) / 100 / cos_p),
        0,
        pitch,
        round(w * res),
        round(h * res),
    )


def render_heads():
    # Full turns during the walk, and a narrower gaze cone from the chair.
    angles = [(deg, 0) for deg in range(0, 121, 2)]
    for tilt in (-16, -8, 8, 16):
        for deg in range(14, 75, 4):
            angles.append((deg, tilt))
    points = {}
    for i, (deg, tilt) in enumerate(angles):
        if not selected(i):
            continue
        # Separate pivots keep the bun aligned as it travels around the skull.
        for layer in range(2):
            index = 2 * i + layer

            def build():
                points[index] = {"pivot": head(deg, tilt, layer == 1)}

            capture(f"head-{index:03}", build, 252, 198, 0, 159)
    (a.out / "head.json").write_text(json.dumps(points))


def selected(i):
    frames = os.getenv("FRAMES", "")
    return not frames or str(i) in frames.split(",")


def output(action):
    if action == "head":
        render_heads()
    elif action == "room":
        capture("room", scenery, 1160, 556, res=1.5)
    else:
        render_body(action)


# Pelvis, soles, sleeves and wrists are posed in 3D. Each hip/knee/ankle
# chain is solved against a pinned foot instead of translating a running loop.
Z = V((0, 0, 1))
shirt = g.red
thigh, shin = 0.724, 0.756
ankle_height = 0.201
hip_offset = 0.211
soft_knee = 5
aisle_x = 2.036
aisle_y = -0.245


def leg_span_squared(flexion):
    return thigh**2 + shin**2 + 2 * thigh * shin * cos(radians(flexion))


hip_z = ankle_height + sqrt(leg_span_squared(soft_knee) - (0.216 - hip_offset) ** 2)


def ease(v):
    v = max(0, min(1, v))
    return v * v * (3 - 2 * v)


def ramp(start, end, t):
    return ease((t - start) / (end - start))


def joint(start, end, bend, upper, lower):
    d = end - start
    size = d.length
    axis = d.normalized()
    reach = (upper * upper - lower * lower + size * size) / (2 * size)
    return (
        start
        + axis * reach
        + (bend - axis * axis.dot(bend)).normalized()
        * sqrt(max(0, upper * upper - reach * reach))
    )


def limb(mat, p, m, q, radius, width=0.88):
    # Rounded sleeves with a small roll of fabric at the bend.
    sweep(
        mat,
        [
            (*p, 0.974),
            (*p.lerp(m, 0.607), 1),
            (*m, 0.96),
            (*m.lerp(q, 0.443), 0.924),
            (*q, width),
        ],
        radius,
    )
    ball(mat, *m, radius * 0.96, radius * 0.96, radius * 0.96)


def shoe(foot, deg, roll):
    # Rotate the shoe and ankle about the same ground contact.
    pivot = V((0, 0.36 if roll > 0 else -0.194, 0))
    return foot + rot(deg) @ (
        pivot + rot(-roll, "X") @ (Z * ankle_height - pivot)
    ), pivot


def legs(hip, turn, feet):
    for k, (foot, deg, heel) in zip([-1, 1], feet):
        ankle, pivot = shoe(foot, deg, heel)
        upper = hip + turn @ V((k * hip_offset, 0, 0))
        knee = joint(upper, ankle, turn @ V((k * 0.108, 1, 0.02)), thigh, shin)
        limb(a.trousers, upper, knee, ankle, 0.177, 0.756)
        lower = (knee - ankle).normalized()
        rod(a.trousers, ankle, ankle + lower * 0.153, 0.144)
        start = begin()
        ball(a.ivory, 0, 0.087, 0.127, 0.174, 0.305, 0.129)
        pad(a.nectar, 0, 0.08, 0.045, 0.347, 0.601, 0.088, 0.163, 0.031)
        rotate(start, pivot, -heel, "X")
        rotate(start, (0, 0, 0), deg)
        move(start, *foot)


def body(hip, deg, lean, sway, feet, hands, pelvis_yaw=None):
    turn = rot(deg) @ rot(sway, "Y") @ rot(-lean, "X")
    shoulders = rot(deg)
    legs(hip, shoulders if pelvis_yaw is None else rot(pelvis_yaw), feet)
    start = begin()
    ball(a.trousers, 0, 0, 0.018, 0.432, 0.329, 0.224)
    ball(shirt, 0, 0, 0.362, 0.481, 0.342, 0.504)
    pad(shirt, 0, -0.008, 0.326, 0.884, 0.625, 0.661, 0.269, 0.233)
    pad(shirt, 0, -0.003, 0.068, 0.891, 0.639, 0.173, 0.249, 0.077)
    coin(a.skin, 0, 0.004, 0.822, 0.184, 0.34)
    coin(shirt, 0, 0.009, 0.733, 0.249, 0.129, bevel=0.051)
    for k in (-1, 1):
        ball(shirt, k * 0.368, 0.027, 0.561, 0.195, 0.21, 0.212)
    rotate(start, (0, 0, 0), -lean, "X")
    rotate(start, (0, 0, 0), sway, "Y")
    rotate(start, (0, 0, 0), deg)
    move(start, *hip)
    for k, (wrist, touch, hand_deg) in zip([-1, 1], hands):
        shoulder = hip + turn @ V((k * 0.376, 0.031, 0.561))
        down = shoulders @ V((k * 0.546, -0.492, -0.926))
        elbow = joint(shoulder, wrist, down, 0.532, 0.525)
        limb(shirt, shoulder, elbow, wrist, 0.172, 0.707)
        axis = (wrist - elbow).normalized()
        rod(shirt, wrist - axis * 0.102, wrist + axis * 0.023, 0.134)
        start = begin()
        # Little mitten palm, separate fingertips and thumb.
        ball(a.skin, 0, 0.085, 0, 0.121, 0.154, 0.089)
        for j in (-1, 0, 1):
            ball(
                a.skin,
                j * 0.073,
                0.211 - abs(j) * 0.024,
                -0.027 - 0.012 * (j == 0),
                0.053,
                0.111,
                0.051,
            )
        ball(a.skin, -k * 0.114, 0.102, -0.031, 0.062, 0.078, 0.048, k * 25)
        rotate(start, (0, 0, 0), -84 * (1 - touch) - 6 * touch, "X")
        rotate(start, (0, 0, 0), hand_deg)
        move(start, *wrist)
    return hip + turn @ V((0, 0.012, 0.924))


def key(side, hand, i):
    # Use the actual rows/columns, including the 13 degree splay of desk 23.
    if side < 0:
        column, row = (
            [(1, 1), (2, 2), (3, 0)][i % 3]
            if hand < 0
            else [(2, 1), (1, 1), (0, 1)][i % 3]
        )
        theta = hand * 13
        keytop = V((hand * 0.438, -0.016, 1.601)) + rot(theta) @ V(
            ((column - 1.5) * 0.17325, (row - 1) * 0.18067, 0)
        )
        key_w = 0.164
    else:
        column, row = (
            [(1, 1), (2, 2), (0, 0)][i % 3]
            if hand < 0
            else [(4, 1), (3, 1), (5, 0)][i % 3]
        )
        theta = 0
        keytop = V(((column - 2.5) * 0.233667, 0.023 + (row - 1) * 0.196, 1.644))
        key_w = 0.216
    return keytop, theta, key_w


def tap(side, hand, frame):
    # Alternate hands every four frames. Travel between keys on a raised arc.
    phase = (frame - (2 if hand < 0 else 6)) / 8
    u = phase % 1
    i = int(phase // 1)
    p, theta, w = key(side, hand, i)
    q = key(side, hand, i + 1)[0]
    weight = sin(u * pi) ** 2
    tip = p.lerp(q, ease(u)) + Z * (0.087 * weight - 0.02)
    wrist = place(side, tip + V((0, -0.257, 0.107)))
    contact = None
    if min(u, 1 - u) < 0.192:
        contact = [
            *xy(place(side, p if u < 0.5 else q)),
            theta - side * yaw,
            round(w * 100),
            round(1 - weight, 3),
        ]
    return wrist, contact


def seat(side, rise):
    _, _, style, _, cushion = station(side)
    start = begin()
    s.chair(False, style, cushion, s.sand)
    roll = 0.628 * ramp(0.03, 0.78, rise)
    rotate(start, (0, -1.15, 0), side * yaw * 0.685 * ramp(0.19, 1, rise))
    move(start, 0, -roll, 0)
    rotate(start, (0, -0.235, 0), -side * yaw)
    move(start, side * table_x, 0, 0)
    return xy(place(side, (0, -1.15 - roll, 0)))


def stand(side, r):
    # Pull feet under the seat, incline the torso, extend the legs, then pivot.
    push = ramp(0.03, 0.451, r)
    rise = ramp(0.176, 0.87, r)
    pivot = ramp(0.471, 1, r)
    deg = -side * yaw * (1 - pivot)
    turn = rot(deg)
    seated = place(side, (0, -1.137, 1.08))
    seated += rot(-side * yaw) @ V((0, -0.143, 0)) * push
    hip = seated.lerp(V((side * aisle_x, aisle_y, hip_z)), rise)
    hip.z -= 0.052 * sin(pi * push)
    lean = 5 * (1 - rise) + 19 * sin(pi * r) ** 2
    return hip, turn, deg, lean


def actor(side, r, typing):
    hip, turn, deg, lean = stand(side, r)
    hip.z += 0.015 * sin(typing * pi / 12)
    lean += 1.23 * sin(typing * pi / 6)
    hands = []
    feet = []
    contact = None
    for k in (-1, 1):
        hand, hit = tap(side, k, typing)
        contact = contact or hit
        shift = ramp(0.017, 0.604, r)
        hand += V((0, 0, 0.212 * sin(pi * min(r / 0.43, 1))))
        hand = hand.lerp(hip + turn @ V((0.598 * k, 0.135, 0.348)), shift)
        relax = ramp(0.453, 0.944, r)
        hand = hand.lerp(hip + turn @ V((k * 0.621, 0.082, -0.351)), relax)
        hands.append((hand, 1 - ramp(0.166, 0.794, r), deg))
        step = ramp(0.32 if side == k else 0.548, 0.838 if side == k else 0.998, r)
        foot = place(side, (k * 0.247, -0.474 - 0.234 * ramp(0.01, 0.328, r), 0))
        foot = foot.lerp(V((side * aisle_x + k * 0.216, aisle_y, 0)), step)
        foot.z = 0.097 * sin(pi * step) + 0.046 * sin(pi * ramp(0.01, 0.328, r))
        feet.append((foot, deg, 0))
    neck = body(hip, deg, lean, 0, feet, hands)
    return neck, feet, contact if r == 0 else None


def seated_frame(i):
    # Repeat the stand in reverse to sit. Only the central gait is reflected.
    side = -1 if i < 46 else 1
    j = i % 46
    r = min(1, max(0, (j - 24) / 20))
    chair = seat(side, r)
    if j == 45:
        return {"chair": chair}
    neck, feet, hit = actor(side, r, j if j < 24 else 0)
    return {
        "chair": chair,
        "neck": xy(neck),
        "feet": [xy(v[0]) for v in feet],
        "key": hit,
    }


# Five footfalls, including the pivot out of the chair and the closing step.
# A little more time is spent on the long steps in the middle of the aisle.
walk_intervals = 54


def progress(i):
    t = i / walk_intervals
    return 5 * t + 0.078 * sin(2 * pi * t)


def travel(p):
    # Accelerate from rest, coast, then brake before reaching the chair.
    end = min(p, 5 - p)
    start = 1.24
    speed = 2 * aisle_x / (5 - start)
    d = end**2 / (2 * start) if end < start else end - start / 2
    return (1 if p < 2.5 else -1) * (speed * d - aisle_x)


def footfall(p, k):
    # The heel lands before the other foot leaves the floor. Between swings
    # its sole stays at the same world-space anchor, even as the hip passes it.
    lead = 1 if k == 1 else 2
    last = 5 if k == 1 else 4
    beat = min(last, lead + 2 * max(0, int((p - lead + 1.5) // 2)))
    phase = p - (beat - 1)
    contacts = [
        (-aisle_x + 0.216, aisle_y, 0),
        (-aisle_x - 0.216, aisle_y, -57 * ramp(0.21, 1.1, p)),
        (-1.09, -0.553, -93),
        (0, -0.237, -86),
        (1.065, -0.578, -94),
        (aisle_x - 0.216, aisle_y, -54 * (1 - ramp(4.11, 4.95, p))),
        (aisle_x + 0.216, aisle_y, 0),
    ]
    a_x, a_y, a_yaw = contacts[beat - 1]
    b_x, b_y, b_yaw = contacts[beat + 1]
    u = max(0, min(1, (phase - 0.12) / 0.88))
    weight = ease(u + 0.136 * sin(pi * u)) if beat == 5 else ease(u)
    arc = sin(pi * u) ** 2
    # The outside foot sweeps round the planted one during the final turn.
    foot = V(
        (
            a_x + (b_x - a_x) * weight,
            a_y + (b_y - a_y) * weight - k * (0.468 if beat == 5 else 0.065) * arc,
            0.087 * arc,
        )
    )
    angle = a_yaw + (b_yaw - a_yaw) * weight
    # Toe-off, a low passing foot, then heel strike and controlled lowering.
    toe_off = (0, -0.29, -0.2, -0.2, -0.24)[beat - 1]
    heel = (
        (9 if beat == 1 else 27)
        * ramp(toe_off, 0.235, phase)
        * (1 - ramp(0.25, 0.74, phase))
    )
    # Land flatter on the two short steps of the closing turn.
    strike = (8, 9, 9, 2, 0)[beat - 1]
    toe = strike * ramp(0.63, 0.91, phase) * (1 - ramp(0.96, 1.2, phase))
    return foot, angle, heel - toe


def walking_height(hip, pelvis, feet, flexion, strength):
    # Each ankle limits how high its hip can rise. Follow the supporting
    # leg through heel strike and toe-off without stretching either limb.
    reach = leg_span_squared(flexion)
    turn = rot(pelvis)
    heights = []
    for k, foot in zip((-1, 1), feet):
        ankle, _ = shoe(*foot)
        delta = ankle - (hip + turn @ V((k * hip_offset, 0, 0)))
        heights.append(ankle.z + sqrt(reach - delta.x**2 - delta.y**2))
    # Round off the change of support so the knee does not snap straight.
    shared = max(0, 1 - abs(heights[0] - heights[1]) / 0.04)
    return min(heights) - 0.01 * shared**2 * strength


def gait(i):
    p = progress(i)
    yaw = -90 * ramp(0.04, 1.17, p) * (1 - ramp(3.68, 4.98, p))
    strength = ramp(0, 0.86, p) * (1 - ramp(4.04, 5, p))
    support = -sin(pi * p) * strength
    hip = V((travel(p), aisle_y - 0.177 * sin(pi * p / 5) ** 2, 0))
    hip += rot(yaw) @ V((0.063 * support, 0, 0))
    pelvis = yaw - 5.5 * cos(pi * p) * strength
    feet = [footfall(p, k) for k in (-1, 1)]
    # Flex briefly to take the weight, then extend over the planted foot.
    load = sin(pi * min(1, (p % 1) / 0.4)) ** 2
    hip.z = walking_height(hip, pelvis, feet, soft_knee + 9 * load * strength, strength)
    # The shoulders oppose the pelvis, the wrists trail the shoulders.
    shoulders = yaw + 5 * cos(pi * (p - 0.065)) * strength
    lean = (3.4 + 1.7 * cos(pi * p / 5)) * strength
    hands = []
    for k in (-1, 1):
        swing = k * cos(pi * (p - 0.12)) * strength
        wrist = hip + rot(shoulders) @ V(
            (
                k * (0.621 - 0.044 * strength),
                0.082 + 0.34 * swing + 0.031 * strength,
                -0.351 + 0.091 * swing**2 + 0.017 * swing,
            )
        )
        hands.append((wrist, 0.14 * swing, shoulders))
    return hip, shoulders, lean, 1.9 * support, feet, hands, pelvis


def walk_frame(pose):
    hip, _, _, _, feet, _, _ = pose
    neck = body(*pose)
    return {
        "x": round(hip.x * 100, 2),
        "neck": xy(neck),
        "feet": [[*xy(V((v.x, v.y, 0))), round(v.z * 100, 2)] for v, _, _ in feet],
    }


def render_body(action):
    assert action in ("pose", "walk")
    poses = action == "pose"
    result = {}
    for i in range(92 if poses else walk_intervals + 1):
        if not selected(i):
            continue

        pose = None if poses else gait(i)

        def build():
            result[i] = seated_frame(i) if poses else walk_frame(pose)

        if poses:
            capture(f"pose-{i:03}", build, 338, 368, -seat_x if i < 46 else seat_x, 271)
        else:
            # Follow the pelvis with the camera, not the stepping legs.
            capture(f"walk-{i:03}", build, 294, 352, pose[0].x, 291)
    (a.out / (action + ".json")).write_text(json.dumps(result, indent=1))


if __name__ == "__main__":
    for action in sorted(g.args, key=lambda x: x == "room"):
        output(action)
