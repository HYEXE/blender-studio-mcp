"""Pass this file's text to execute(action="sdk", code=...). Use a fresh scene."""

from math import radians

from studio import materials, modeling, rendering, scene, validation

parts = []


def panel(name, size, position, radius, finish=None):
    o = modeling.box(name, size, position)
    modeling.bevel(o, radius, 4)
    if finish:
        materials.assign(o, finish)
    parts.append(o)
    return o


def round_part(name, r, h, pos, finish=None):
    o = modeling.cylinder(name, r, h, pos)
    modeling.bevel(o, min(r / 4, h / 4, 0.006), 3)
    if finish:
        materials.assign(o, finish)
    parts.append(o)
    return o


top = panel("Desk.Top", (1.72, 0.79, 0.068), (0, 0, 0.775), 0.025)
oak = materials.wood(top, "#BD8152", name="Honey oak")
rail = panel("Desk.Case", (1.54, 0.675, 0.16), (0, 0, 0.661), 0.024)
dark = materials.wood(rail, "#70422E", name="Walnut")
drawer = panel("Desk.Drawer.L", (0.725, 0.042, 0.119), (-0.37, -0.345, 0.66), 0.012)
green = materials.pbr(drawer, "#17645C", name="Juniper")
parts.append(scene.duplicate(drawer, "Desk.Drawer.R", location=(0.37, -0.345, 0.66)))
for x in (-0.37, 0.37):
    handle = panel("Desk.Pull", (0.192, 0.024, 0.018), (x, -0.394, 0.66), 0.008)
    if x < 0:
        brass = materials.pbr(handle, "#DBAB60", metallic=0.8, roughness=0.25, name="Brushed brass")
    else:
        materials.assign(handle, brass)
    for offset in (-0.073, 0.073):
        panel("Desk.Pull.Pin", (0.012, 0.032, 0.012), (x + offset, -0.378, 0.66), 0.003, brass)
for sx in (-1, 1):
    for sy in (-1, 1):
        leg = round_part("Desk.Leg", 0.036, 0.57, (sx * 0.687, sy * 0.257, 0.309))
        if sx == sy == -1:
            grain = materials.wood(leg, "#895136", axis="Z", name="Walnut end grain")
        else:
            materials.assign(leg, grain)
        scene.transform(leg, rotation=(sy * radians(4), -sx * radians(6), 0))
        round_part("Desk.Foot", 0.036, 0.036, (sx * 0.717, sy * 0.277, 0.018), brass)

# Brass and ceramic globe lamp
round_part("Lamp.Base", 0.122, 0.036, (0.555, 0.13, 0.827), green)
round_part("Lamp.Trim", 0.109, 0.009, (0.555, 0.13, 0.8495), brass)
round_part("Lamp.Stem", 0.014, 0.205, (0.555, 0.13, 0.9565), brass)
round_part("Lamp.Socket", 0.065, 0.042, (0.555, 0.13, 1.06), green)
globe = modeling.sphere("Lamp.Globe", 0.155, (0.555, 0.13, 1.222), segments=64)
parts.append(globe)
ivory = materials.pbr(globe, "#FFF2D7", roughness=0.28, name="Porcelain")
for i, cover in enumerate(("#B9452B", "#183C49", "#E5AF46")):
    x, y, z = -0.49 + i * 0.007, 0.015, 0.809 + i * 0.046
    for j, (dz, thick) in enumerate([(0.003, 0.006), (0.023, 0.034), (0.043, 0.006)]):
        book = panel(
            "Book", (0.30 - 0.01 * (j == 1), 0.383 - 0.01 * (j == 1), thick), (x, y, z + dz), 0.002
        )
        if j == 0:
            cloth = materials.pbr(book, cover, name="Linen")
        else:
            materials.assign(book, ivory if j == 1 else cloth)
        scene.transform(book, rotation=(0, 0, radians(8 - i * 7)))
scene.organize(parts, "Studio Desk", move=True)
report = validation.mesh(parts)
result = rendering.preview(parts, resolution=640, samples=16, view=(1.05, -2.1, 1.08))
result["triangles"] = report["triangles"]
