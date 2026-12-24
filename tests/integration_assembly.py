"""Fresh Blender background test of the SDK without network or project files."""

import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from blender_studio_mcp.sdk import assembly

if (
    not __debug__
    or not bpy.app.background
    or bpy.data.filepath
    or "--factory-startup" not in sys.argv
):
    raise RuntimeError("Use a disposable Blender background factory startup")


def rejected(function, *args):
    try:
        function(*args)
    except ValueError:
        return
    raise AssertionError("Unexpected success")


palette = {"Sea": ("#437584", 0.3, 0.2, 0)}
part = ["Root", "Sea", (0, 0, 0.5), (0.2, 0.2, 1), 0.045, "Z"]
before = len(bpy.data.objects)
rejected(assembly.shell, "Bad", [[{"Root": 0.3}, *part[1:]]], palette)
assert len(bpy.data.objects) == before
body = assembly.shell("Shell", [part], palette)
joints = [("Root", (0, 0, 0), (0, 0, 1), None)]
rejected(assembly.skeleton, "Bad", body, [("Other", (0, 0, 0), (0, 0, 1), None)])
assert not body.modifiers and not body.parent
rig = assembly.skeleton("Rig", body, joints)
a = assembly.bake(rig, "Walk", [(1, (0, 0, 0), {}), (8, (0, -1, 0), {})])
rejected(assembly.bake, rig, "Wrong", [(1, (0, 0, 0), {}), (1, (0, 0, 0), {})])
assert rig.animation_data.action == a and "Wrong" not in bpy.data.actions
b = assembly.bake(rig, "Turn", [(1, (0, 0, 0), {}), (5, (0, 0, 0), {"Root": (0, 0, 1)})])
clip = assembly.sequence(rig, "Two", ["Walk", "Turn"], transition=4)
assert tuple(clip.frame_range) == (1, 17)
bpy.context.scene.frame_set(17)
assert abs(rig.pose.bones["Root"].head.y + 1) < 1e-5
assert a.use_fake_user and b.use_fake_user
with TemporaryDirectory() as tmp:
    p = Path(tmp) / "first.blend"
    assembly.checkpoint(p)
    rejected(assembly.checkpoint, p)
    assert not bpy.data.filepath and p.stat().st_size > 0
    rejected(assembly.deliver, rig, body, ["Unknown"], Path(tmp) / "clips")
    assert not (Path(tmp) / "clips").exists()
print("Assembly, rollback, clip transition and checkpoint checks OK")
