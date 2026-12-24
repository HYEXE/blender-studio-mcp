"""Root travel and absolute rest-relative XYZ rotations. Forward is negative Y."""

from math import acos, atan2, cos, hypot, pi, sin


def poses(label):
    length = {"Idle": 48, "Walk": 32, "Wave": 64}[label]
    for n in range(length + 1):
        t = n / length
        phase = t * 2 * pi
        walk = label == "Walk"
        wave = label == "Wave"
        lift = (
            sin(pi * min(1, t * 4) / 2) ** 2 * sin(pi * min(1, (1 - t) * 4) / 2) ** 2 if wave else 0
        )
        drop = 0.064 + 0.022 * cos(2 * phase) if walk else 0.049 + 0.012 * cos(phase)
        angles = {
            "Chest": (
                0.03 + 0.022 * sin(phase),
                0,
                0.086 * cos(phase) if walk else 0.038 * sin(phase),
            ),
            "Head": (0.04 * sin(phase), -0.105 * lift, 0.1 * sin(phase) - 0.14 * lift),
        }
        for sign, side in [(1, ".L"), (-1, ".R")]:
            u = (t + (0 if sign == 1 else 0.5)) % 1
            # Foot phase is flat in world space through stance. Swing has zero endpoint velocity.
            v = max(0, 2 * u - 1)
            y = -0.22 + 0.88 * u - 0.88 * (v * v * (3 - 2 * v)) if walk else 0
            z = 0.115 * sin(pi * v) ** 2 if walk else 0
            d = 0.64 - drop - z
            pitch = atan2(y, d)
            bend = acos(hypot(y, d) / 0.64)
            angles["Thigh" + side] = (pitch - bend, 0, 0)
            angles["Shin" + side] = (pitch + bend, 0, 0)
            angles["Foot" + side] = (0, 0, 0)
            swing = sign * 0.43 * cos(phase) if walk else 0.058 * sin(phase)
            reach = lift if sign == 1 else 0
            angles["Upper" + side] = (swing - 0.04, -sign * 0.127 - 1.73 * reach, 0)
            angles["Lower" + side] = (
                swing - 0.2,
                -sign * 0.147 - reach * (2.62 + 0.31 * sin(phase * 3)),
                0,
            )
            angles["Hand" + side] = (
                swing - 0.22,
                -sign * 0.147 - reach * (2.68 + 0.43 * sin(phase * 3)),
                1.32 * reach,
            )
        yield n + 1, (0, -0.88 * t if walk else 0, -drop), angles
