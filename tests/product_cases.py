"""Run with a disposable default scene and a trusted SDK."""

import tempfile
from pathlib import Path

import bpy
from studio import modeling, photo, product

s = bpy.context.scene
s.objects["Cube"].hide_render = True
s.objects["Light"].hide_render = True
n = len(bpy.data.materials)
probe = product.preflight(
    ["Cube", "Absent"],
    sockets=["Anisotropic", "Missing"],
    collection=s.objects["Cube"].users_collection[0].name,
)
assert (
    probe["missing"] == ["Absent"]
    and probe["unknown_sockets"] == ["Missing"]
    and probe["already_linked"] == ["Cube"]
)
assert len(bpy.data.materials) == n
tooth = modeling.box("Tooth01", (0.003, 0.007, 0.006), (0, 0.031, 0.005))
product.surface(tooth, "brushed", scratches=0.35)
parts = product.radial(tooth, 24, prefix="Tooth")
assert len({o.data for o in parts}) == 1 and parts[-1].name == "Tooth24"
try:
    product.radial(tooth, 24, prefix="Tooth")
except ValueError:
    pass
else:
    raise AssertionError("Conflicting pattern")
ring = photo.ring("Rim", 0.03, 0.022, 0.01, location=(0, 0, 0.005))
product.surface(ring, "paint", color="#12385B", scratches=0.25)
parts.append(ring)
modeling.box("Ground", (3, 3, 0.01), (0, 0, -0.005))
product.stage(parts, ring, width=240, height=160, view=(0.4, -1, 1))
assert abs(parts[6].matrix_world.translation.x + 0.031) < 0.00001
assert photo.audit(parts)["framed"]
s.view_settings.exposure = -9
saved = (s.camera, s.render.filepath, s.render.use_persistent_data, s.view_settings.exposure)
with tempfile.TemporaryDirectory() as tmp:
    file = Path(tmp) / "sample.blend"
    result = product.deliver(file, width=240, height=160, samples=3)
    for shot in result["shots"]:
        assert shot["correction_enabled"] is True
        assert "warnings" in shot["quality"]
        assert shot["quality"]["loss"] == product.review(file.parent / shot["file"])["loss"]
    assert result["shots"][0]["exposure"] > -9 and all(
        (file.parent / name).stat().st_size == size for name, size in result["files"].items()
    )
    try:
        product.deliver(file)
    except FileExistsError:
        pass
    else:
        raise AssertionError("Overwrite")
assert (
    s.camera,
    s.render.filepath,
    s.render.use_persistent_data,
    s.view_settings.exposure,
) == saved
print("Product OK", result)
