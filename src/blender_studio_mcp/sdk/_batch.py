# SPDX-License-Identifier: GPL-3.0-or-later

"""Plan before writing. Keep the public SDK and structured edits on the same primitives."""

import bpy

from . import animation, materials, modeling, rendering, repair, rigging, scene
from ._common import obj, object_mode

_MESH = {"box": modeling.box, "sphere": modeling.sphere, "cylinder": modeling.cylinder}
_CREATE = {
    **_MESH,
    "camera": rendering.camera,
    "area_light": rendering.area_light,
    "chain": rigging.chain,
}


def _can_animate(step):
    name = step["name"]
    target = bpy.context.scene.objects.get(name)
    if not target or not target.is_editable or target.animation_data:
        raise ValueError("Animate a local scene object without prior animation data")
    for key in step["keys"]:
        for field in ("location", "rotation", "scale"):
            if field in key and any(getattr(target, "lock_" + field)):
                raise ValueError(f"{field} is locked on {name}")
        if "rotation" in key and target.rotation_mode in ("QUATERNION", "AXIS_ANGLE"):
            raise ValueError("Euler rotation mode required")


def _preflight(steps):
    new = {}
    used = set()
    clips = set()
    goals = set()
    fixed = set()
    for step in steps:
        name, op = step["name"], step["op"]
        if op in _CREATE:
            if name in new or name in bpy.data.objects:
                raise ValueError(f"Name {name!r} already exists. Use a fresh name.")
            new[name] = step
        elif op == "animate":
            clip = step["clip"]
            if clip in clips or clip in bpy.data.actions:
                raise ValueError(f"Action {clip!r} exists. Choose another clip name.")
            clips.add(clip)
            if name not in new:
                _can_animate(step)
        elif op != "ik" and new.get(name, {}).get("op") not in _MESH:
            raise ValueError(f"{op} requires a newly created mesh earlier in steps.")
        if op in ("ik", "bind"):
            rig = name if op == "ik" else step["armature"]
            index = int(step["bone"].split("_")[1])
            if (
                not step.get("chain_length", 2 if op == "ik" else 1)
                <= index
                < len(new.get(rig, {}).get("points", []))
            ):
                raise ValueError("Create chain first and check bone index and chain_length")
            if op == "ik":
                target = step["target"]
                if new.get(target, {}).get("op") not in _MESH or (target, "bind") in used:
                    raise ValueError("IK needs an unbound goal mesh created earlier")
                goals.add(target)
            elif name in goals:
                raise ValueError("Cannot bind an IK goal")
        if op == "place":
            if (name, "animate") in used or (name, "bind") in used:
                raise ValueError("Place only static, unbound meshes")
            for obstacle in step.get("obstacles", []):
                if obstacle not in new:
                    obj(obstacle, "MESH")
                elif new[obstacle]["op"] not in _MESH:
                    raise ValueError("Obstacles must be meshes")
                fixed.add(obstacle)
        if name in fixed and op not in {"material", "wood"}:
            raise ValueError("Do not edit geometry after placement checks")
        if op == "place":
            fixed.add(name)
        if op == "transform" and (name, "animate") in used:
            raise ValueError("Transform before animation")
        key = (name, "material" if op == "wood" else op)
        if key in used:
            raise ValueError(f"Duplicate {op} for {name}. Merge keys or use a distinct name.")
        used.add(key)
    return new


def run(steps, preflight=False):
    object_mode()
    planned = _preflight(steps)
    if preflight:
        return {
            "preflight": True,
            "objects": list(planned),
            "actions": [s["clip"] for s in steps if s["op"] == "animate"],
        }
    new = {}
    actions = []
    mats = []
    poses = {}
    placements = {}
    try:
        for step in steps:
            args = step.copy()
            name, op = args.pop("name"), args.pop("op")
            if op in _CREATE:
                if op == "camera":
                    args["active"] = False
                if op == "area_light":
                    args["size"] = args.pop("diameter", 2)
                new[name] = _CREATE[op](name, **args)
                if new[name].name != name:
                    raise RuntimeError("Unexpected Blender name change")
            elif op == "bevel":
                modeling.bevel(new[name], **args)
            elif op in ("material", "wood"):
                create = materials.pbr if op == "material" else materials.wood
                mats.append(create(new[name], **args))
            elif op == "transform":
                scene.transform(new[name], **args)
            elif op == "ik":
                rigging.ik(new[name], **args)
            elif op == "bind":
                o = new[name]
                rigging.bind(o, new[args["armature"]], {args["bone"]: [1.0] * len(o.data.vertices)})
            elif op == "place":
                bpy.context.view_layer.update()
                report = repair.place(new[name], **args, apply=True)
                if report["after"]["issues"]:
                    raise ValueError(f"Placement failed for {name}: {report['reason']}")
                placements[name] = {
                    "before": report["before"]["issues"],
                    "after": 0,
                    "delta": report["delta"],
                    "steps": report["steps"],
                }
            elif op == "animate":
                o = bpy.context.scene.objects[name]
                if name not in planned:
                    poses[o] = o.matrix_basis.copy()
                action = animation.action(o, args["clip"])
                actions.append(action)
                for key in args["keys"]:
                    animation.keyframe(o, **key, interpolation=args.get("interpolation", "LINEAR"))
            else:
                raise ValueError("Unsupported operation")
        current = bpy.context.scene
        if actions:
            current.frame_set(current.frame_current, subframe=current.frame_subframe)
        bpy.context.view_layer.update()
        response = {"objects": [o.name for o in new.values()], "actions": [a.name for a in actions]}
        if placements:
            for step in steps:
                if step["op"] == "place":
                    args = {k: v for k, v in step.items() if k not in ("op", "name")}
                    verified = repair.place(new[step["name"]], **args)
                    if verified["before"]["issues"]:
                        raise RuntimeError("Placement changed during evaluation")
            response["placements"] = placements
        return response
    except Exception:
        for o, pose in poses.items():
            o.animation_data_clear()
            o.matrix_basis = pose
        for o in reversed(new.values()):
            data = o.data
            group = {
                "MESH": bpy.data.meshes,
                "LIGHT": bpy.data.lights,
                "CAMERA": bpy.data.cameras,
                "ARMATURE": bpy.data.armatures,
            }[o.type]
            bpy.data.objects.remove(o, do_unlink=True)
            if data.users == 0:
                group.remove(data)
        for a in actions:
            if not a.users:
                bpy.data.actions.remove(a)
        for mat in mats:
            if not mat.users:
                bpy.data.materials.remove(mat)
        bpy.context.view_layer.update()
        raise
