"""Blender-side geometry, motion and recovery tests for an isolated fixture."""

import bpy
from studio import animation, inspection, modeling, repair, rigging, scene


def rejects(operation):
    try:
        operation()
    except ValueError:
        return
    raise AssertionError("Operation should have failed")


base = modeling.box("Base", (2, 2, 2), (5, 0, 1))
face = modeling.box("Touch", (1, 1, 1), (6.5, 0, 0.5))
contained = modeling.box("Nested", (0.1, 0.1, 0.1), (5.4, 0, 0.2))
assert inspection.contacts([base, face])["penetrations"] == 0
assert inspection.contacts([base, contained])["penetrations"] == 1
a = modeling.sphere("A", 0.5, (8, 0, 0.5))
b = modeling.sphere("B", 0.5, (8.8, 0.8, 0.5))
pair = inspection.contacts([a, b])["pairs"][0]
assert min(pair["bounds_overlap"]) > 0 and pair["state"] == "separate", pair
cross_a = modeling.box("Cross X", (3, 0.1, 0.2), (10, 0, 0.1))
cross_b = modeling.box("Cross Y", (0.1, 3, 0.2), (10, 0, 0.1))
assert inspection.contacts([cross_a, cross_b])["penetrations"] == 1
mesh = bpy.data.meshes.new("Open")
mesh.from_pydata([(0, 0, 0), (0, 1, 0), (0, 0, 1)], [], [(0, 1, 2)])
opened = bpy.data.objects.new("Open", mesh)
bpy.context.scene.collection.objects.link(opened)
rejects(lambda: repair.place(opened, apply=True))
scene.transform(face, location=(6.3, 0, 0.7))
old = face.location.copy()
failed = repair.place(face, [base], apply=True, max_steps=1)
assert failed["status"] == "rolled_back" and failed["steps"] == 1 and face.location == old
assert repair.place(face, [base], apply=True, max_move=0.05)["status"] == "rolled_back"
proposal = repair.place(face, [base])
assert (
    proposal["status"] == "proposed" and proposal["after"]["issues"] == 0 and face.location == old
)
original = repair.checkpoint([face, base])
changed = repair.place(face, [base], apply=True)
assert changed["status"] == "applied" and changed["after"]["issues"] == 0
assert repair.place(face, [base], apply=True)["status"] == "unchanged"
face.location.x += 0.4
rejects(lambda: repair.restore(changed["checkpoint"]))
face.lock_location[0] = True
rejects(lambda: repair.place(face, apply=True))
face.lock_location[0] = False
repair.restore(original)
assert face.location == old
buried = modeling.box("Buried", (1, 1, 1), (12, 0, 0.35))
assert repair.place(buried, apply=True)["before"]["ground"]["state"] == "below"
assert abs(buried.location.z - 0.5) < 1e-6
foot = modeling.sphere("Sole", 0.05)
prop = modeling.box("Cup", (1, 1, 1), (0, 0, 0.5))
palm = modeling.sphere("Palm", 0.025)
for f, x, z, h in [
    (1, 0, 0, 0.5),
    (5, 0.06, 0, 0.65),
    (9, 0.2, 0.1, 0.4),
    (13, 0.3, 0, 0.5),
    (17, 0.3, -0.04, 0.5),
]:
    animation.keyframe(foot, f, location=(x, 0, z), interpolation="LINEAR")
    animation.keyframe(palm, f, location=(h, 0, 0.5), interpolation="LINEAR")
rig = rigging.chain("Elbow", [(0, 0, 0), (0, 0, 1), (1, 0, 1)])
markers = [(rig, "Bone_1", "head"), (rig, "Bone_1", "tail"), (rig, "Bone_2", "tail")]
bpy.context.scene.frame_set(3, subframe=0.25)
report = inspection.motion(
    [1, 5, 9, 13, 17], foot=foot, hand=palm, prop=prop, joint=markers, limits=(75, 110)
)
assert report["flagged_frames"] == [5, 9, 17], report
assert report["samples"][1]["issues"] == ["foot_sliding", "hand_gap"]
assert report["samples"][2]["issues"] == ["hand_inside"]
assert report["samples"][4]["issues"] == ["foot_below"]
assert abs(report["samples"][1]["slip"] - 0.06) < 1e-5
assert inspection.motion([1], joint=markers, limits=(120, 160))["flagged_frames"] == [1]
rejects(lambda: inspection.motion([1, 2], foot="Missing"))
assert bpy.context.scene.frame_current_final == 3.25
rejects(lambda: repair.place(foot, apply=True))
result = {
    "motion": report,
    "failed": failed["status"],
    "proposal": proposal["status"],
    "correction": changed["delta"],
}
