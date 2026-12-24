"""Independent checks in Blender. The runner passes task and preview only."""

import math
from itertools import pairwise

import bpy
from mathutils import Vector

task, preview = globals()["task"], globals()["preview"]
scene = bpy.context.scene
bpy.context.view_layer.update()
objects = scene.objects
names = {
    "signal": {"Post", "Lamp"},
    "spin": {"Fin"},
    "camera": {"Scout"},
    "chain": {"Tail"},
    "reach": {"Reach", "Goal"},
    "place": {"Parcel"},
}[task]


def near(a, b):
    return (Vector(a) - Vector(b)).length < 0.0001


def mesh(name, center, size):
    o = objects[name]
    return o.type == "MESH" and near(o.location, center) and near(o.dimensions, size)


checks = {
    "objects": set(objects.keys()) == names | {"Camera", "Cube", "Light"},
    "original": scene.camera == objects.get("Camera")
    and mesh("Cube", (0, 0, 0), (2, 2, 2))
    and not objects["Cube"].animation_data,
}
metrics = {}
if names.issubset(objects.keys()):
    if task == "signal":
        checks["post"] = mesh("Post", (3, 0, 0.7), (0.16, 0.16, 1.4))
        checks["lamp"] = mesh("Lamp", (3, 0, 1.65), (0.5, 0.5, 0.5))
        checks["cylindrical"] = all(
            abs(math.hypot(v.co.x, v.co.y) - 0.08) < 0.0001 for v in objects["Post"].data.vertices
        )
        checks["spherical"] = all(
            abs(v.co.length - 0.25) < 0.0001 for v in objects["Lamp"].data.vertices
        )
        sockets = next(
            n
            for n in objects["Lamp"].active_material.node_tree.nodes
            if n.type == "BSDF_PRINCIPLED"
        ).inputs
        checks["color"] = near(
            sockets["Base Color"].default_value[:3], (0.87136712, 0.2158605, 0.01444384)
        )
        checks["surface"] = all(
            abs(sockets[k].default_value - v) < 0.0001
            for k, v in [("Metallic", 0.6), ("Roughness", 0.25)]
        )
    elif task == "spin":
        o = objects["Fin"]
        checks["geometry"] = mesh("Fin", (3, 0, 1), (1.4, 0.2, 0.6))
        a = o.animation_data.action
        checks["clip"] = a.name == "Turn" and near(a.frame_range, (3, 23))
        curve = next(
            c
            for c in a.layers[0].strips[0].channelbags[0].fcurves
            if c.data_path == "rotation_euler" and c.array_index == 2
        )
        checks["linear"] = (
            len(curve.keyframe_points) == 2 and curve.keyframe_points[0].interpolation == "LINEAR"
        )
        errors = []
        for f in range(3, 24):
            scene.frame_set(f)
            errors.append(
                (
                    o.rotation_euler.to_matrix() @ Vector((1, 0, 0))
                    - Vector(
                        (math.cos((f - 3) * math.pi / 40), math.sin((f - 3) * math.pi / 40), 0)
                    )
                ).length
            )
        metrics["max_rotation_vector_error"] = max(errors)
        checks["motion"] = max(errors) < 1e-5 and o.rotation_mode == "XYZ"
        scene.frame_set(13)
    elif task == "camera":
        o = objects["Scout"]
        checks["camera"] = (
            o.type == "CAMERA" and o.data.type == "PERSP" and abs(o.data.lens - 65) < 1e-4
        )
        checks["position"] = near(o.location, (4, -3, 2))
        checks["direction"] = near(
            o.matrix_world.to_quaternion() @ Vector((0, 0, -1)),
            (Vector((0, 0, 0.5)) - o.location).normalized(),
        )
    elif task in ("chain", "reach"):
        rig = objects["Tail" if task == "chain" else "Reach"]
        points = (
            [(0, 0, 0), (0, 0, 0.6), (0.2, 0, 1), (0.5, 0, 1.2)]
            if task == "chain"
            else [(0, 0, 0), (0.2, 0, 1), (0, 0, 2)]
        )
        bones = rig.data.bones
        checks["rig"] = (
            rig.type == "ARMATURE"
            and len(bones) == len(points) - 1
            and near(rig.location, (0, 0, 0))
        )
        for i, (a, b) in enumerate(pairwise(points), 1):
            bone = bones[f"Bone_{i}"]
            checks[bone.name] = (
                near(bone.head_local, a)
                and near(bone.tail_local, b)
                and (
                    not bone.parent
                    if i == 1
                    else bone.use_connect and bone.parent == bones[f"Bone_{i - 1}"]
                )
            )
        if task == "reach":
            goal = objects["Goal"]
            checks["goal"] = mesh("Goal", (1, 0, 1), (0.18, 0.18, 0.18))
            checks["constraint"] = any(
                c.type == "IK" and c.target == goal and c.chain_count == 2
                for c in rig.pose.bones["Bone_2"].constraints
            )
            end = rig.evaluated_get(bpy.context.evaluated_depsgraph_get()).pose.bones["Bone_2"].tail
            metrics["ik_distance"] = (rig.matrix_world @ end - goal.location).length
            checks["ik"] = metrics["ik_distance"] < 0.001
    elif task == "place":
        o = objects["Parcel"]
        metrics["gap"] = o.location.x - 1.5
        checks["size"] = near(o.dimensions, (1, 1, 0.6))
        checks["ground"] = abs(o.location.z - 0.3) < 1e-5
        checks["clearance"] = 0 <= metrics["gap"] <= 0.002 and abs(o.location.y) < 1e-5
        checks["limit"] = (o.location - Vector((1.25, 0, 0.55))).length <= 0.6
    if preview:
        if task != "place":
            objects["Cube"].hide_render = True
        center = Vector((0.5, 0, 0.2) if task == "place" else (3, 0, 0.95))
        cam = scene.camera
        cam.location = center + Vector((2.2, -4, 1.7))
        cam.rotation_euler = (center - cam.location).to_track_quat("-Z", "Y").to_euler()
        cam.data.type = "ORTHO"
        cam.data.ortho_scale = 4.0 if task == "place" else 2.9
        objects["Light"].location = center + Vector((1, -2, 3))
        scene.cycles.seed = 19
        scene.cycles.use_denoising = False
        scene.render.resolution_percentage = 100
        scene.render.filepath = preview
        bpy.ops.render.render(write_still=True)
result = {"checks": checks, "metrics": metrics}
