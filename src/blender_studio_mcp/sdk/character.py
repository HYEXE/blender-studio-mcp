# SPDX-License-Identifier: GPL-3.0-or-later

"""Rig mapping and weight checks for meshes deformed by an armature."""

import re

import bpy
from mathutils import Vector

from ._common import obj, object_mode

_ALIASES = {"hips": "pelvis", "spine": "coat"}
for _side, _short in (("left", "l"), ("right", "r")):
    for _name, _canonical in {
        "upperarm": "arm",
        "arm": "arm",
        "forearm": "elbow",
        "lowerarm": "elbow",
        "hand": "wrist",
        "upleg": "thigh",
        "upperleg": "thigh",
        "leg": "shin",
        "lowerleg": "shin",
        "calf": "shin",
        "foot": "shoe",
    }.items():
        _ALIASES[_side + _name] = _canonical + _short
        _ALIASES[_name + _short] = _canonical + _short


def _role(name):
    key = re.sub("[^a-z0-9]", "", name.split(":")[-1].casefold()).removeprefix("mixamorig")
    return _ALIASES.get(key, key)


def _roles(rig):
    names = {}
    for bone in rig.data.bones:
        names.setdefault(_role(bone.name), []).append(bone.name)
    return {k: v[0] for k, v in names.items() if len(v) == 1}


def _axis(rig, roles):
    bones = rig.data.bones

    def point(role):
        return bones[roles[role]].head_local

    if not all(k in roles for k in ("pelvis", "head", "thighl", "thighr")):
        return None
    up = (point("head") - point("pelvis")).normalized()
    side = point("thighr") - point("thighl")
    front = up.cross(side).normalized()
    # Some game rigs label sides from the viewer's perspective.
    for face in ("mouth", "eyes", "nose"):
        if face in roles:
            if front.dot(point(face) - point("head")) < 0:
                front.negate()
            break
    if front.length < 0.99:
        return None
    return front, up


def analyze(armature):
    """Inspect rest hierarchy, dimensions, facing axes and actions. 캐릭터 리그 분석 체형 방향
    Example: result = character.analyze('Armature')"""
    rig = obj(armature, "ARMATURE")
    roles = _roles(rig)
    axes = _axis(rig, roles)
    points = [rig.matrix_world @ p for b in rig.data.bones for p in (b.head_local, b.tail_local)]
    if not points:
        raise ValueError("Empty armature")
    ad = rig.animation_data
    return {
        "name": rig.name,
        "roles": roles,
        "bones": [
            {
                "name": b.name,
                "parent": b.parent.name if b.parent else None,
                "head": list(b.head_local),
                "tail": list(b.tail_local),
                "deform": b.use_deform,
            }
            for b in rig.data.bones
        ],
        "rest_size": list(
            Vector(tuple(map(max, zip(*points)))) - Vector(tuple(map(min, zip(*points))))
        ),
        "forward_local": list(axes[0]) if axes else None,
        "up_local": list(axes[1]) if axes else None,
        "meshes": [
            o.name
            for o in bpy.context.scene.objects
            if o.type == "MESH" and o.find_armature() == rig
        ],
        "action": ad.action.name if ad and ad.action else None,
        "tracks": [t.name for t in ad.nla_tracks] if ad else [],
    }


def mapping(source, target):
    """Suggest unique source-to-target bone names using exact names and common humanoid aliases. 본 매핑
    Example: result = character.mapping('Actor','Avatar')"""
    src = obj(source, "ARMATURE")
    dst = obj(target, "ARMATURE")
    roles = _roles(dst)
    pairs = {b.name: b.name for b in src.data.bones if b.name in dst.data.bones}
    for role, name in _roles(src).items():
        if name not in pairs and role in roles and roles[role] not in pairs.values():
            pairs[name] = roles[role]
    return {
        "bones": pairs,
        "unmapped": [b.name for b in src.data.bones if b.name not in pairs],
        "unused": [b.name for b in dst.data.bones if b.name not in pairs.values()],
    }


def _weights(mesh, rig, limit):
    if type(limit) != int or not 1 <= limit <= 32:
        raise ValueError("Use 1 to 32 influences")
    groups = {
        g.index: g
        for g in mesh.vertex_groups
        if g.name in rig.data.bones and rig.data.bones[g.name].use_deform
    }
    invalid = []
    missing = []
    overflow = []
    for v in mesh.data.vertices:
        values = sorted(
            ((w.group, w.weight) for w in v.groups if w.group in groups and w.weight > 0),
            key=lambda pair: -pair[1],
        )
        if not values:
            missing.append(v.index)
        else:
            total = sum(w for _, w in values)
            if len(values) > limit:
                overflow.append(v.index)
            if abs(total - 1) > 1e-5 or len(values) > limit:
                invalid.append((v.index, values))
    return groups, invalid, missing, overflow


def weights(target, *, limit=4, fix=False):
    """Audit or repair a duplicate by normalizing top weights and assigning empty vertices to nearest deform bone. 웨이트 검사 보정
    Example: result = character.weights('Body',limit=4,fix=True)"""
    mesh = obj(target, "MESH")
    rig = mesh.find_armature()
    if not rig or type(fix) != bool:
        raise ValueError("Expected a skinned mesh and a boolean fix")
    groups, invalid, missing, overflow = _weights(mesh, rig, limit)
    report = {
        "mesh": mesh.name,
        "vertices": len(mesh.data.vertices),
        "unweighted": len(missing),
        "overflow": len(overflow),
        "issues": len(invalid) + len(missing),
    }
    if not fix or not report["issues"]:
        return report
    from mathutils.geometry import intersect_point_line

    from .scene import duplicate

    object_mode()
    if any(g.lock_weight for g in groups.values()):
        raise ValueError("Locked bone group")
    bones = [b for b in rig.data.bones if b.use_deform and b.length > 1e-7]
    if not bones:
        raise ValueError("No deform bones")
    matrix = rig.matrix_world.inverted() @ mesh.matrix_world
    result = duplicate(mesh, mesh.name + ".Weights")
    try:
        for index, values in invalid:
            total = sum(w for _, w in values[:limit])
            for i, (group, w) in enumerate(values):
                g = result.vertex_groups[group]
                if i >= limit:
                    g.remove([index])
                else:
                    g.add([index], w / total, "REPLACE")
        for index in missing:
            point = matrix @ mesh.data.vertices[index].co

            def distance(bone, point=point):
                a, b = bone.head_local, bone.tail_local
                _, t = intersect_point_line(point, a, b)
                return (point - a.lerp(b, max(0, min(1, t)))).length_squared

            name = min(bones, key=distance).name
            g = result.vertex_groups.get(name) or result.vertex_groups.new(name=name)
            g.add([index], 1, "REPLACE")
        _, bad, empty, _ = _weights(result, rig, limit)
        if bad or empty:
            raise RuntimeError("Weight verification failed")
        return {**report, "repaired": result.name, "remaining": 0}
    except Exception:
        _discard(result)
        raise


def _discard(o):
    mesh = o.data
    bpy.data.objects.remove(o, do_unlink=True)
    if mesh.users == 0:
        bpy.data.meshes.remove(mesh)
