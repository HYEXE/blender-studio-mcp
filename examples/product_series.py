# SPDX-License-Identifier: GPL-3.0-or-later
"""Run with trusted SDK execute on a newly saved default scene."""

from pathlib import Path

import bpy
from studio import modeling, photo, product

s = bpy.context.scene
if not bpy.data.filepath or set(s.objects.keys()) != {"Camera", "Cube", "Light"}:
    raise ValueError("Use a newly saved factory scene")
folder = Path(bpy.data.filepath).parent / "dial-study"
folder.mkdir()
s.objects["Cube"].hide_render = True
s.objects["Light"].hide_render = True
floor = modeling.box("Floor", (3, 3, 0.01), (0, 0, -0.005))
product.surface(floor, "paint", color="#36383F")
body = photo.ring("Body", 0.032, 0.018, 0.013, location=(0, 0, 0.0065), teeth=108)
product.surface(body, "brushed", color="#585C62", scratches=0.1)
dial = modeling.cylinder("Dial", 0.0305, 0.002, (0, 0, 0.014), segments=128)
modeling.bevel(dial, 0.00045, 4)
product.surface(dial, "paint", color="#12444A")
rim = photo.ring("Trim", 0.031, 0.029, 0.001, pattern="plain", location=(0, 0, 0.015))
tick = modeling.box("Index01", (0.0015, 0.005, 0.0005), (0, 0.025, 0.0153))
modeling.bevel(tick, 0.00015, 3)
product.surface([rim, tick], "brushed", color="#DFB579")
indices = product.radial(tick, 12, prefix="Index")
pin = modeling.cylinder("Pivot", 0.003, 0.003, (0, 0, 0.016))
modeling.bevel(pin, 0.0004, 3)
product.surface(pin, "brushed", color="#DFB579")
needle = modeling.box("Hand", (0.0015, 0.022, 0.00045), (0, 0.008, 0.01595))
product.surface(needle, "paint", color="#FA7444")
parts = [body, dial, rim, *indices, pin, needle]
check = product.preflight([p.name for p in parts], sockets=["Anisotropic"])
if not check["ok"]:
    raise RuntimeError(check)
product.stage(parts, [dial], view=(0.6, -1, 1.12), close=(0.12, -0.6, 1))
result = product.deliver(folder / "dial.blend")
