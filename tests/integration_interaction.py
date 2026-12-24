"""Test transfer, mixed parenting, endpoint reach, rollback and camera state in Blender."""

import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from blender_studio_mcp.sdk import interaction, modeling

if (
    not __debug__
    or not bpy.app.background
    or bpy.data.filepath
    or "--factory-startup" not in sys.argv
):
    raise RuntimeError("Use a disposable factory process")


def marker(name, xyz, parent=None):
    o = bpy.data.objects.new(name, None)
    bpy.context.scene.collection.objects.link(o)
    o.parent = parent
    o.location = xyz
    return o


s = bpy.context.scene
s.render.engine = "CYCLES"
s.render.resolution_x = 320
s.render.resolution_y = 180
s.frame_set(4)
base = marker("Parent", (0.2, 0, 0))
base.rotation_euler.z = 0.2
tool = marker("Tool", (-0.3, 0, 0.7))
sockets = [marker("Socket" + str(i), (x, 0, 0), tool) for i, x in enumerate((-0.1, 0.1))]
hands = [marker("G", (-0.65, 0, 0.6), base), marker("R", (0.7, 0, 0.65))]
for f, x in [(1, -0.3), (11, 0.3)]:
    tool.location.x = x
    tool.keyframe_insert(data_path="location", frame=f)
tool.rotation_euler.z = 0.1
sole = marker("Sole", (0, 0, 0))
params = (*hands, *sockets, 1, 5, 7, 11)
report = interaction.handoff(*params, ease=3)
assert not report["misses"] and min(report["free_distances"]) > 0.1 and s.frame_current == 4, report
assert interaction.audit(*params, feet=[sole])["slide"] == 0
try:
    interaction.handoff(*params)
except ValueError:
    pass
else:
    raise AssertionError("Cannot overwrite an existing animation")
shoulder = marker("Joint", (-0.8, 0, 1.1))
arms = [modeling.box(name, (0.05, 0.05, 0.7)) for name in ("Upper", "Lower")]
end = marker("Far", (-0.6, 0, 1.1))
end.keyframe_insert(data_path="location", frame=1)
end.location.x = 4
end.keyframe_insert(data_path="location", frame=11)
before = len(bpy.data.actions)
try:
    interaction.reach(*arms, shoulder, end, (0, 1, 0), 1, 11)
except ValueError as exc:
    assert "Unreachable" in str(exc)
else:
    raise AssertionError("Impossible chain")
assert len(bpy.data.actions) == before and all(not o.animation_data for o in arms)
interaction.reach(*arms, shoulder, hands[0], (0, 1, 0), 1, 11)
for f in range(1, 12):
    s.frame_set(f)
    start = arms[0].matrix_world @ Vector((0, 0, -0.35))
    point = arms[1].matrix_world @ Vector((0, 0, 0.35))
    assert (start - shoulder.matrix_world.translation).length < 0.0001
    assert (point - hands[0].matrix_world.translation).length < 0.0001
previous = (
    s.frame_current,
    s.render.filepath,
    s.render.image_settings.file_format,
    s.cycles.samples,
)
assert interaction.preview(1, width=256, samples=2)["_studio_png"].startswith("iVBOR")
assert previous == (
    s.frame_current,
    s.render.filepath,
    s.render.image_settings.file_format,
    s.cycles.samples,
)
print("Interaction checks passed", report)


with TemporaryDirectory() as directory:
    filepath = Path(directory) / "interaction.glb"
    s.frame_end = 11
    result = interaction.export_scene(filepath)
    assert result["bytes"] == filepath.stat().st_size and result["range"] == [1, 11]
    try:
        interaction.export_scene(filepath)
    except ValueError:
        pass
    else:
        raise AssertionError("Cannot overwrite an existing GLB")
    assert s.frame_current == previous[0]
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.scene.render.fps = 24
    bpy.ops.import_scene.gltf(filepath=str(filepath))
    assert len(bpy.data.actions) == 1
    assert list(bpy.data.actions[0].frame_range) == [1.0, 11.0]
    print("GLB readback OK")
