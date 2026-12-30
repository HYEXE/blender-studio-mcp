# SPDX-License-Identifier: GPL-3.0-or-later
"""Send to trusted SDK execute on a saved factory scene. Creates a new optics-study folder."""

import math
from pathlib import Path

import bpy
from studio import materials, modeling, photo

s = bpy.context.scene
if not bpy.data.filepath or set(s.objects.keys()) != {"Camera", "Cube", "Light"}:
    raise ValueError("Start with a saved factory scene")
out = Path(bpy.data.filepath).parent / "optics-study"
out.mkdir()
s.objects["Cube"].hide_render = True
s.objects["Light"].hide_render = True
s.render.resolution_x, s.render.resolution_y = 960, 640
s.render.resolution_percentage = 100
s.view_settings.view_transform = "AgX"
s.view_settings.look = "AgX - Medium High Contrast"
s.world.node_tree.nodes.get("Background").inputs[1].default_value = 0.15
floor = modeling.box("Seamless", (3, 3, 0.01), (0, 0, -0.005))
materials.pbr(floor, "#373E48", roughness=0.6)
parts = []


def band(name, outer, inner, start, end, kind, color, pattern="plain", teeth=144):
    o = photo.ring(
        name,
        outer * 0.001,
        inner * 0.001,
        (end - start) * 0.001,
        location=(0, 0, (start + end) * 0.0005),
        pattern=pattern,
        teeth=teeth,
        rows=6,
    )
    photo.finish(o, kind, color=color, wear=0.16)
    parts.append(o)
    return o


silver = "#A9AFB7"
ink = "#232932"
brass = "#D9974C"
band("Foot", 30, 20, 0, 3, "brushed", silver)
band("Seat", 29, 19, 3, 6, "paint", ink)
band("Index", 29.3, 20, 6, 6.7, "brushed", brass)
band("Barrel", 30, 22, 6.7, 20, "brushed", "#465565", "diamond", 84)
band("Collar", 29, 21, 20, 21, "brushed", silver)
band("Stop", 27, 18, 21, 24, "paint", ink)
band("Trim", 27.6, 20, 24, 27, "brushed", silver, "flute", 132)
band("Crown", 27.5, 19, 27, 29, "paint", ink)
band("Retainer", 19, 17.6, 26.5, 29.05, "brushed", brass)
for i in range(7):
    band("Baffle", 18.6, 17.5 - i * 0.32, 25.9 - i * 0.54, 26.28 - i * 0.54, "rubber", "#191F2A")
parts.append(photo.lens("Front", 0.01765, 0.0027, edge=0.0008, location=(0, 0, 0.0265), axis="Z"))
parts.append(
    photo.lens(
        "Coated cell", 0.0157, 0.0022, edge=0.001, location=(0, 0, 0.016), axis="Z", color="#879DD0"
    )
)
for i in range(64):
    a = i * math.tau / 64
    p = (0.025 * math.cos(a), 0.025 * math.sin(a), 0.02903)
    tick = modeling.box("Tick", (0.0025 if i % 8 == 0 else 0.001, 0.00023, 0.00008), p)
    tick.rotation_euler.z = a
    materials.pbr(tick, brass if i % 8 == 0 else "#EDE9DA")
    parts.append(tick)
hero = photo.rig(parts, view=(0.7, -1, 0.82), lens=80, margin=0.065)
review = photo.audit(parts)
if not review["framed"]:
    raise RuntimeError(review)
photo.rig(["Front", "Retainer"], name="Macro", view=(-0.4, -1, 1.38), lens=90, lights=False)
s.camera = hero
result = {"geometry": review, "delivery": photo.stills(out / "optics.blend")}
