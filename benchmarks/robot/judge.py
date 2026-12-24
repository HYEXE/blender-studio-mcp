"""Run only in Blender background with factory startup and script execution disabled."""

import json
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree

LENGTHS = {"Idle": 49, "Walk": 33, "Wave": 65}
PROBES = ["Pelvis", "Chest", "Head"] + [
    base + side
    for side in (".L", ".R")
    for base in ("Upper", "Lower", "Hand", "Thigh", "Shin", "Foot")
]


def joints(rig):
    source = rig.evaluated_get(bpy.context.evaluated_depsgraph_get())
    return {key: source.matrix_world @ source.pose.bones[key].head for key in PROBES}


def group_indices(body, group):
    index = body.vertex_groups[group].index
    return [v.index for v in body.data.vertices if any(g.group == index for g in v.groups)]


def surfaces(body):
    ids = {}
    for name in ["Head", "Chest", "Hand.L", "Hand.R", "Foot.L", "Foot.R"]:
        members = set(group_indices(body, name))
        faces = [tuple(p.vertices) for p in body.data.polygons if p.vertices[0] in members]
        unique = sorted(members)
        positions = {v: i for i, v in enumerate(unique)}
        ids[name] = (unique, [[positions[v] for v in f] for f in faces])
    return ids


def measure(rig, body, label, length, ids, full):
    scene = bpy.context.scene
    clip = bpy.data.actions[label]
    rig.animation_data.action = clip
    rig.animation_data.action_slot = clip.slots[0]
    if list(clip.frame_range) != [1, length]:
        raise ValueError(clip.frame_range[:])
    positions = []
    gap = slide = lift = 0
    crossings = 0
    coords = np.empty(len(body.data.vertices) * 3, dtype=np.float32)
    for frame in range(1, length + 1):
        scene.frame_set(frame)
        point = joints(rig)
        positions.append(point)
        mesh = body.evaluated_get(bpy.context.evaluated_depsgraph_get())
        mesh.data.vertices.foreach_get("co", coords)
        xyz = coords.reshape((-1, 3))
        for left in [True, False]:
            foot = "Foot.L" if left else "Foot.R"
            floor = float(xyz[ids[foot][0], 2].min())
            stance = label != "Walk" or (frame <= 17 if left else frame >= 17)
            lift = max(lift, floor)
            if stance:
                base = 0 if label != "Walk" or left else 16
                gap = max(gap, abs(floor))
                slide = max(slide, (point[foot] - positions[base][foot]).length)
            gap = max(gap, -floor)
        if full:
            trees = {}
            for a, b in [
                ("Hand.L", "Head"),
                ("Hand.R", "Head"),
                ("Hand.L", "Chest"),
                ("Hand.R", "Chest"),
                ("Foot.L", "Foot.R"),
            ]:
                for key in (a, b):
                    if key not in trees:
                        indices, faces = ids[key]
                        trees[key] = BVHTree.FromPolygons(xyz[indices].tolist(), faces)
                crossings += int(bool(trees[a].overlap(trees[b])))
    travel = Vector((0, -0.88 if label == "Walk" else 0, 0))
    seam = max((positions[-1][key] - positions[0][key] - travel).length for key in PROBES)
    head = [p["Head"].z for p in positions]
    peak = max(p["Hand.L"].z - p["Upper.L"].z for p in positions)
    feature = {"Idle": max(head) - min(head) > 0.015, "Wave": peak > 0.2, "Walk": lift > 0.10}[
        label
    ]
    return positions, {
        "frames": length,
        "stance_gap": gap,
        "stance_drift": slide,
        "lift": lift,
        "seam": seam,
        "surface_hits": crossings if full else None,
        "peak_hand": peak,
        "head_range": max(head) - min(head),
        "pass": feature and gap < 0.0001 and slide < 0.0001 and seam < 0.0001 and crossings == 0,
    }


def read_back(file, expected):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.fps = 24
    if file.suffix == ".glb":
        bpy.ops.import_scene.gltf(filepath=str(file))
    else:
        bpy.ops.wm.fbx_import(filepath=str(file))
    rig = next(o for o in scene.objects if o.type == "ARMATURE")
    body = next(o for o in scene.objects if o.type == "MESH" and o.find_armature() == rig)
    first, last = rig.animation_data.action.frame_range
    errors = []
    for i, points in enumerate(expected):
        scene.frame_set(round(first) + i)
        got = joints(rig)
        errors.append(max((points[k] - got[k]).length for k in points))
    result = {
        "frames": round(last - first) + 1,
        "bones": len(rig.data.bones),
        "materials": len(body.data.materials),
        "joint_error": max(errors),
    }
    result["pass"] = (
        result["frames"] == len(expected)
        and result["bones"] == 15
        and result["materials"] == 9
        and max(errors) < 0.001
    )
    return result


def audit(folder):
    full = folder.name.endswith("-0")
    bpy.ops.wm.open_mainfile(filepath=str(folder / "stages/export.blend"), use_scripts=False)
    scene = bpy.context.scene
    rig = scene.objects["Pilot"]
    body = scene.objects["Pip"]
    ids = surfaces(body)
    data = {
        "bones": len(rig.data.bones),
        "materials": len(body.data.materials),
        "vertices": len(body.data.vertices),
        "triangles": len(body.data.loop_triangles),
        "mixed": sum(len(v.groups) > 1 for v in body.data.vertices),
        "bad_weights": sum(
            abs(sum(g.weight for g in v.groups) - 1) > 1e-5 for v in body.data.vertices
        ),
        "actions": {},
        "files": {},
    }
    reference = {}
    for label, length in LENGTHS.items():
        reference[label], data["actions"][label] = measure(rig, body, label, length, ids, full)
    for label in LENGTHS:
        for ext in ("glb", "fbx"):
            name = label + "." + ext
            data["files"][name] = read_back(folder / "clips" / name, reference[label])
    data["pass"] = (
        data["bones"] == 15
        and data["materials"] == 9
        and data["triangles"] < 20000
        and data["mixed"] > 0
        and not data["bad_weights"]
        and all(row["pass"] for section in ("actions", "files") for row in data[section].values())
    )
    (folder / "quality.json").write_text(json.dumps(data, indent=2))
    print("AUDIT", folder.name, data["pass"], flush=True)


if __name__ == "__main__":
    if not bpy.app.background or bpy.data.filepath or "--factory-startup" not in sys.argv:
        raise RuntimeError("Use a disposable factory startup process")
    for path in sys.argv[sys.argv.index("--") + 1 :]:
        audit(Path(path).resolve())
