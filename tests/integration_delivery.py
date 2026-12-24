"""Fresh Blender-only integration for the verified three-file exporter."""

import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from blender_studio_mcp.sdk import delivery, materials, modeling

if (
    not __debug__
    or not bpy.app.background
    or bpy.data.filepath
    or "--factory-startup" not in sys.argv
):
    raise RuntimeError("Requires an isolated factory Blender")
scene = bpy.context.scene
scene.render.engine = "CYCLES"
scene.cycles.samples = 2
scene.render.resolution_x = 320
scene.render.resolution_y = 180
scene.frame_end = 12
objects = [
    modeling.box(name, (0.3, 0.3, 0.3), (x, 0, 1.3))
    for name, x in (("Piece", -1), ("Twin", 1), ("Diff", 2))
]
for i, o in enumerate(objects):
    materials.pbr(o, "#A07722" if i != 2 else "#FA1102")
o = objects[0]
o.keyframe_insert(data_path="location", frame=1)
o.location.x = 0.5
o.keyframe_insert(data_path="location", frame=12)
scene.frame_set(4)
before = [(x.data, x.active_material) for x in objects]
assert delivery.visibility(objects, [1, 5, 12])["samples"] == 9
print(delivery.duplicates(objects), flush=True)
with TemporaryDirectory() as tmp:
    path = Path(tmp) / "anim.blend"
    result = delivery.bundle(path, ["Piece", "Twin"], frame=5)
    print(result, flush=True)
    assert len(result["files"]) == 3 and result["check"]["max_error"] < 0.001
    assert result["optimization"] == {"shared_materials": 1, "shared_meshes": 1}, result
    assert scene.frame_current == 4 and before == [(x.data, x.active_material) for x in objects]
    try:
        delivery.bundle(path, ["Piece"])
    except FileExistsError:
        pass
    else:
        raise AssertionError("Overwrite")
print("DELIVERY_OK")
