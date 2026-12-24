"""This file is executed as a trusted SDK call inside a disposable Blender."""

import bpy
from studio import animation, export, materials, modeling, rendering, rigging, scene, validation

cube = scene.get("Cube")
scene.select(cube)
camera = rendering.camera("TestCam", (2, -3, 2))
key = rendering.area_light("Key", (1, 1, 2), power=360)
assert bpy.context.scene.camera == camera and key.data.energy == 360
o = modeling.box("TestBox", (2, 2, 2))
shared = scene.duplicate(o, "Shared", linked=True)
assert shared.data == o.data
assert len({tuple(v.uv) for v in o.data.uv_layers.active.data}) > 3
mat = materials.texture(shared, globals()["texture_path"])
assert mat.node_tree and shared.data != o.data and not o.data.materials
cutter = modeling.cylinder("Cut", radius=0.35, depth=3)
modeling.boolean(o, cutter)
assert validation.mesh(o)["triangles"] > 12
modeling.apply(o, "Studio Boolean")
assert not o.modifiers and len(o.data.vertices) > 8
modeling.bevel(o, 0.01)
modeling.bevel(o, 0.03, 4)
assert len(o.modifiers) == 1 and o.modifiers[0].segments == 4
assert bpy.context.view_layer.objects.active == cube
try:
    modeling.boolean(o, o)
except ValueError:
    pass
else:
    raise AssertionError("Boolean allowed self")
try:
    modeling.box("Bad", (-1, 1, 1))
except ValueError:
    pass
else:
    raise AssertionError("Invalid size allowed")
assert "Bad" not in bpy.data.objects
bad = bpy.data.meshes.new("Open mesh")
bad.from_pydata([(0, 0, 0), (1, 0, 0), (0, 1, 0), (2, 0, 0)], [], [(0, 1, 2)])
bad_obj = bpy.data.objects.new("Open mesh", bad)
bpy.context.scene.collection.objects.link(bad_obj)
issue = validation.mesh(bad_obj)["meshes"][0]
assert issue["loose_vertices"] == 1 and issue["boundary_edges"] == 3
handle = modeling.sphere("Handle", 0.1, location=(1, 0, 1))
rig = rigging.chain("TestRig", [(0, 0, 0), (0.1, 0, 1), (0, 0, 2)])
pole = modeling.sphere("Pole", 0.05, location=(2, 0, -1))
ik = rigging.ik(rig, "Bone_2", handle, pole=pole)
assert ik.target == handle and ik.chain_count == 2
bpy.context.view_layer.update()
tip = rig.evaluated_get(bpy.context.evaluated_depsgraph_get()).pose.bones["Bone_2"].tail
assert (tip - handle.location).length < 0.02, list(tip)
clip = animation.action(shared, "Move")
for frame, x in [(1, 0), (21, 4)]:
    inserted = animation.keyframe(shared, frame, location=(x, 0, 0), interpolation="LINEAR")
    assert inserted == clip
bpy.context.scene.frame_set(6)
assert abs(shared.location.x - 1) < 1e-5, shared.location.x
assert bpy.context.view_layer.objects.active == cube and bpy.context.mode == "OBJECT"
try:
    export.save(shared, globals()["texture_path"])
except ValueError:
    pass
else:
    raise AssertionError("Wrong extension accepted")
result = {
    "mid_x": shared.location.x,
    "tip": list(tip),
    "triangles": validation.mesh(o)["triangles"],
}

skin = modeling.box("Skin")
skeleton = rigging.chain("SkinRig", [(0, 0, 0), (0, 0, 1)])
try:
    rigging.bind(skin, skeleton, {"Bone_1": [0.25] * 8})
except ValueError:
    pass
else:
    raise AssertionError("Invalid weights accepted")
assert not skin.vertex_groups and not skin.modifiers
rigging.bind(skin, skeleton, {"Bone_1": [1.0] * 8})
skeleton.pose.bones["Bone_1"].location = (0, 1, 0)
graph = bpy.context.evaluated_depsgraph_get()
evaluated = skin.evaluated_get(graph)
shift = evaluated.data.vertices[0].co - skin.data.vertices[0].co
assert abs(shift.z - 1) < 1e-5, list(shift)
result["weight_shift"] = list(shift)
