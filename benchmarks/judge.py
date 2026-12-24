"""Shared Blender-side checks. The runner injects task, answer and render_path."""

import bpy
from mathutils import Vector

task = globals()["task"]
answer = globals()["answer"]
render_path = globals()["render_path"]
scene = bpy.context.scene
bpy.context.view_layer.update()
checks = {}
metrics = {}
objects = scene.objects
extra = set(objects.keys()) - {"Light", "Cube", "Camera"}


def close(a, b):
    return (Vector(a) - Vector(b)).length < 1e-4


def geometry(o):
    evaluated = o.evaluated_get(bpy.context.evaluated_depsgraph_get())
    points = [evaluated.matrix_world @ v.co for v in evaluated.data.vertices]
    if not points:
        return Vector((0, 0, 0)), Vector((0, 0, 0)), 0
    lo = Vector(tuple(map(min, zip(*points))))
    hi = Vector(tuple(map(max, zip(*points))))
    return (hi + lo) / 2, hi - lo, len(evaluated.data.loop_triangles)


def render():
    # Same camera, sampler, light, seed and output format. No changes to measured geometry.
    objects["Cube"].hide_render = True
    cam = scene.camera
    cam.location = (5, -3.4, 2.3)
    cam.rotation_euler = (Vector((3, 0, 0.42)) - cam.location).to_track_quat("-Z", "Y").to_euler()
    cam.data.type = "ORTHO"
    cam.data.ortho_scale = 2.6
    objects["Light"].location = (2.5, -2, 4)
    scene.render.resolution_x, scene.render.resolution_y = 320, 240
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = render_path
    scene.render.engine = "CYCLES"
    scene.cycles.samples = 8
    scene.cycles.seed = 19
    scene.cycles.use_denoising = False
    scene.render.film_transparent = True
    bpy.ops.render.render(write_still=True)


if task == "detail":
    checks["name"] = answer.get("name") == "Cube"
    checks["transforms"] = all(
        close(answer.get(k, (9, 9, 9)), v)
        for k, v in [("location", (0, 0, 0)), ("scale", (1, 1, 1)), ("rotation", (0, 0, 0))]
    )
    checks["summary"] = all(k in answer for k in ("data_name", "modifiers", "collections"))
    checks["unchanged"] = (
        not extra and not objects["Cube"].modifiers and close(objects["Cube"].location, (0, 0, 0))
    )
elif task == "symbol":
    checks["resolved"] = (
        answer.get("found") and answer.get("identifier") == "bpy.types.Object.location"
    )
    checks["definition"] = "location" in answer.get("content", "").lower()
elif task == "bevel":
    tile = objects.get("Tile")
    checks["name"] = tile is not None
    checks["only_tile"] = extra == {"Tile"}
    checks["dimensions"] = checks["position"] = checks["unit_scale"] = checks["modifier"] = False
    if tile:
        center, dims, tris = geometry(tile)
        checks["dimensions"] = close(dims, (2, 1, 0.2))
        checks["position"] = close(center, (3, 0, 0.1))
        checks["unit_scale"] = close(tile.scale, (1, 1, 1))
        checks["modifier"] = any(
            m.type == "BEVEL" and abs(m.width - 0.04) < 1e-5 and m.segments == 3
            for m in tile.modifiers
        )
        metrics["triangles"] = tris
    checks["returned"] = "Tile" in str(answer)
elif task == "table":
    top = objects.get("Top")
    legs = [o for o in objects if o.name.startswith("Leg") and o.type == "MESH"]
    checks["count"] = len(legs) == 4 and len(extra) == 5
    checks["top"] = (
        top is not None
        and close(geometry(top)[0], (3, 0, 0.76))
        and close(geometry(top)[1], (1.6, 0.8, 0.08))
    )
    checks["leg_size"] = len(legs) == 4 and all(
        close(geometry(o)[1], (0.08, 0.08, 0.72)) for o in legs
    )
    checks["corners"] = all(
        any(close(geometry(o)[0], (x, y, 0.36)) for o in legs)
        for x in (2.32, 3.68)
        for y in (-0.3, 0.3)
    )
    checks["contact"] = len(legs) == 4 and all(
        abs(geometry(o)[0].z - geometry(o)[1].z / 2) < 1e-4 for o in legs
    )
    checks["returned"] = (
        len(legs) == 4 and "Top" in str(answer) and all(o.name in str(answer) for o in legs)
    )
    metrics["triangles"] = sum(geometry(o)[2] for o in [*legs, top] if o)
elif task == "keys":
    cube = objects["Cube"]
    action = cube.animation_data.action if cube.animation_data else None
    checks["name"] = bool(action and action.name == "Slide")
    checks["returned"] = "Slide" in str(answer)
    checks["linear"] = bool(
        action
        and action.layers
        and all(
            k.interpolation == "LINEAR"
            for c in action.layers[0].strips[0].channelbags[0].fcurves
            for k in c.keyframe_points
        )
    )
    error = []
    for f in range(1, 22):
        scene.frame_set(f)
        error.append((cube.location - Vector(((f - 1) * 0.2, 0, 0))).length)
    checks["trajectory"] = max(error) < 0.0001
    metrics["max_error"] = max(error)
elif task == "placement":
    ball = objects["Ball"]
    position, dims, _ = geometry(ball)
    gap = position.z - dims.z / 2
    separation = position.x - dims.x / 2 - 1
    checks["grounded"] = abs(gap) < 1e-4
    checks["clear"] = 0.0009 < separation < 0.0011
    checks["preserve"] = close(objects["Cube"].location, (0, 0, 1)) and close(dims, (1, 1, 1))
    metrics.update(gap=gap, separation=separation)
elif task == "rig":
    hierarchy = {
        b.name: b.parent.name if b.parent else None for b in objects["Armature"].data.bones
    }
    checks["hierarchy"] = answer.get("bones") == hierarchy and len(hierarchy) == 27
    metrics["bones"] = len(hierarchy)
elif task == "transfer":
    rig = objects["Armature.001"]
    source = objects["Armature"]
    checks["new_clip"] = rig.animation_data.action.name == "Wave"
    checks["source_unchanged"] = source.animation_data.action.name == "wave"
    points = []
    errors = []
    for f in range(43):
        scene.frame_set(f)
        points.append(list(rig.pose.bones["wristR"].head))
        for bone in rig.pose.bones:
            s = source.pose.bones[bone.name]
            q = (
                bone.bone.matrix_local.to_quaternion().inverted()
                @ s.bone.matrix_local.to_quaternion()
            )
            expected = q @ s.rotation_quaternion @ q.inverted()
            errors.append(1 - abs(bone.rotation_quaternion.normalized().dot(expected.normalized())))
    checks["rotation"] = max(errors) < 1e-5
    checks["motion"] = (Vector(points[0]) - Vector(points[8])).length > 0.2
    metrics.update(rotation_error=max(errors), wrist=points)
elif task == "lod":
    lod = objects[answer["mesh"]]
    checks["source"] = len(objects["body-rabbit"].data.loop_triangles) == 24892
    checks["size"] = abs(len(lod.data.loop_triangles) - 12446) <= 2
    checks["skin"] = lod.find_armature() == objects["Armature.001"] and bool(lod.data.uv_layers)
    invalid = sum(
        abs(sum(w.weight for w in v.groups) - 1) > 1e-5
        or len([w for w in v.groups if w.weight > 0]) > 4
        for v in lod.data.vertices
    )
    checks["weights"] = invalid == 0
    metrics.update(triangles=len(lod.data.loop_triangles), invalid_weights=invalid)
elif task == "operator":
    checks["definition"] = bool(
        answer.get("found") and "primitive_cube_add" in answer.get("content", "")
    )
elif task == "raw":
    checks["count"] = answer.get("count") == 3
elif task == "undo":
    checks["location"] = close(objects["Ball"].location, (1.2, 0, 0.8))
    checks["rollback"] = answer.get("status") == "rolled_back"
elif task in ("foot", "hand"):
    foot = task == "foot"
    rig = objects["Armature.001"]
    goal = Vector((0.122, -0.387, 0.068) if foot else (-0.29, -0.11, 0.48))
    bone = rig.pose.bones["shoeR" if foot else "wristL"]
    errors = []
    for f in range(7, 17) if foot else range(43):
        scene.frame_set(f)
        errors.append((rig.matrix_world @ bone.head - goal).length)
    checks["corrected"] = max(errors) < 1e-4
    checks["original"] = (
        bpy.data.actions.get("Input") is not None and rig.animation_data.action.name == "Corrected"
    )
    metrics.update(max_error=max(errors), samples=len(errors))
elif task == "export":
    import os

    filepath = globals()["export_path"]
    metrics["bytes"] = os.path.getsize(filepath)
    old = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=filepath)
    added = set(bpy.data.objects) - old
    rig = next(o for o in added if o.type == "ARMATURE")
    body = next(o for o in added if o.type == "MESH" and o.find_armature() == rig)
    checks["skeleton"] = len(rig.data.bones) == 25
    checks["animation"] = rig.animation_data.action.frame_range[:] == (0, 42)
    checks["geometry"] = len(body.data.loop_triangles) == 24892
    samples = []
    for f in (0, 8, 12, 25, 42):
        scene.frame_set(f)
        samples.append(
            (
                rig.pose.bones["wristR"].head - objects["Armature.001"].pose.bones["wristR"].head
            ).length
        )
    checks["trajectory"] = max(samples) < 1e-4
    metrics["max_error"] = max(samples)
if render_path:
    render()
result = {"checks": checks, "metrics": metrics}
