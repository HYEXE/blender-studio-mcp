# SPDX-License-Identifier: GPL-3.0-or-later

"""Non-destructive active action editing for quaternion FK rigs."""

import os
from contextlib import contextmanager
from math import sqrt

import bpy
from mathutils import Matrix, Vector

from ._common import number, obj, object_mode, vec
from .character import mapping
from .inspection import _frames, _Surface, _time


def _rig(target):
    object_mode()
    rig = obj(target, "ARMATURE")
    ad = rig.animation_data
    if not rig.is_editable or (
        ad
        and (
            ad.use_tweak_mode
            or ad.drivers
            or (ad.use_nla and any(not t.mute for t in ad.nla_tracks))
        )
    ):
        raise ValueError("Use an editable rig with no active NLA layers, tweak mode or drivers")
    return rig


def _active(rig):
    ad = rig.animation_data
    if not ad or not ad.action or len(ad.action.slots) != 1 or len(ad.action.layers) != 1:
        raise ValueError("One active single-slot, single-layer action required")
    return ad.action


def _refresh():
    scene = bpy.context.scene
    scene.frame_set(scene.frame_current, subframe=scene.frame_subframe)


def _set(rig, clip):
    ad = rig.animation_data_create()
    ad.action = clip
    if clip and clip.slots:
        ad.action_slot = clip.slots[0]
    _refresh()


def checkpoint(armature):
    """Save an independent active Action copy with its keys and handles. 액션 키프레임 체크포인트
    Example: result = clips.checkpoint('Avatar')"""
    rig = _rig(armature)
    original = _active(rig)
    backup = original.copy()
    backup.name = original.name + ".Backup"
    backup.use_fake_user = True
    return {
        "pid": os.getpid(),
        "rig": rig.name,
        "uid": rig.session_uid,
        "backup": backup.name,
        "action_uid": backup.session_uid,
    }


def restore(snapshot):
    """Activate a fresh copy of a checkpoint on its original rig. 애니메이션 복구
    Example: result = clips.restore(saved)"""
    rig = _rig(snapshot["rig"])
    backup = bpy.data.actions.get(snapshot["backup"])
    if (
        snapshot["pid"] != os.getpid()
        or rig.session_uid != snapshot["uid"]
        or not backup
        or backup.session_uid != snapshot["action_uid"]
    ):
        raise ValueError("Checkpoint identity mismatch")
    with _edit(rig, backup.name + ".Restored", backup) as restored:
        return {"action": restored.name}


@contextmanager
def _edit(rig, name, template=None):
    original = rig.animation_data.action if rig.animation_data else None
    previous = [(b, b.matrix_basis.copy()) for b in rig.pose.bones]
    clip = template.copy() if template else bpy.data.actions.new(name)
    clip.name = name
    clip.use_fake_user = False
    if not template:
        clip.slots.new("OBJECT", rig.name)
    try:
        _set(rig, clip)
        with _time():
            yield clip
        _refresh()
        if original and not original.users:
            original.use_fake_user = True
    except Exception:
        _set(rig, original)
        for bone, basis in previous:
            bone.matrix_basis = basis
        _refresh()
        if not clip.users:
            bpy.data.actions.remove(clip)
        raise


def _validate_bones(rig, names):
    for name in names:
        b = rig.pose.bones.get(name)
        if not b or b.constraints or b.rotation_mode != "QUATERNION" or any(b.lock_rotation):
            raise ValueError(f"Expected unlocked quaternion FK bone without constraints: {name}")


def _key(bone, path, frame):
    if not bone.keyframe_insert(data_path=path, frame=frame, group=bone.name):
        raise RuntimeError(f"Cannot insert {path} for {bone.name}")


def _rotation(bone, q, previous, frame):
    if bone.name in previous:
        q.make_compatible(previous[bone.name])
    previous[bone.name] = q.copy()
    bone.rotation_quaternion = q
    _key(bone, "rotation_quaternion", frame)


def retarget(source, target, frames, *, bones=None, scale=None, name="Studio Transfer"):
    """Sample FK basis in rest-bone axes and bake a new action on a compatible rig. Optional source-to-target map and translation scale. 리타게팅
    Example: result = clips.retarget('Actor','Avatar',range(25))"""
    src = _rig(source)
    dst = _rig(target)
    if src == dst:
        raise ValueError("Use distinct rigs")
    _active(src)
    frames = _frames(frames, 2000)
    pairs = mapping(src, dst)["bones"] if bones is None else bones
    if not pairs or len(set(pairs.values())) != len(pairs):
        raise ValueError("Expected a one-to-one bone map")
    _validate_bones(src, pairs)
    _validate_bones(dst, pairs.values())

    def height(rig, keys):
        values = [rig.data.bones[k].head_local.z for k in keys]
        return max(values) - min(values)

    if scale is None:
        h = height(src, pairs)
        scale = height(dst, pairs.values()) / h if h > 1e-6 else 1.0
    number(scale, 1e-6)
    transforms = {}
    for a, b in pairs.items():
        s, t = src.data.bones[a], dst.data.bones[b]
        if (
            s.parent
            and s.parent.name in pairs
            and (not t.parent or t.parent.name != pairs[s.parent.name])
        ):
            raise ValueError(f"Incompatible parent for {b}")
        transforms[a] = t.matrix_local.to_quaternion().inverted() @ s.matrix_local.to_quaternion()
    previous = {}
    with _edit(dst, name) as clip:
        for pb in dst.pose.bones:
            if pb.name not in pairs.values():
                pb.matrix_basis = Matrix.Identity(4)
        for frame in frames:
            bpy.context.scene.frame_set(frame)
            for a, b in pairs.items():
                s = src.pose.bones[a]
                t = dst.pose.bones[b]
                axis = transforms[a]
                loc, q, stretch = s.matrix_basis.decompose()
                t.location = (axis @ loc) * scale
                t.scale = stretch
                _rotation(t, axis @ q @ axis.inverted(), previous, frame)
                _key(t, "location", frame)
                _key(t, "scale", frame)
        return {"action": clip.name, "mapped": len(pairs), "frames": len(frames), "scale": scale}


def _joint(a, b, c, goal, pole):
    first = (b - a).length
    second = (c - b).length
    axis = goal - a
    distance = axis.length
    if (
        min(first, second, distance) < 1e-6
        or distance > first + second + 1e-6
        or distance < abs(first - second) - 1e-6
    ):
        raise ValueError("Unreachable IK target without stretching")
    axis.normalize()
    offset = (first**2 - second**2 + distance**2) / (2 * distance)
    radius = sqrt(max(0, first**2 - offset**2))
    direction = (pole if pole is not None else b) - a
    normal = direction - axis * direction.dot(axis)
    if normal.length < 1e-6 and radius > 1e-5:
        raise ValueError("Ambiguous bend plane. Provide an off-axis pole point.")
    return a + axis * offset + normal.normalized() * radius


def _solve(rig, chain, frame, point, pole, previous):
    root, mid, end = [rig.pose.bones[n] for n in chain]
    inv = rig.matrix_world.inverted()
    goal = inv @ point
    guide = inv @ pole if pole is not None else None
    end_matrix = end.matrix.copy()
    bend = _joint(root.head, mid.head, end.head, goal, guide)
    for bone, child, aim in [(root, mid, bend), (mid, end, goal)]:
        rotation = (child.head - bone.head).rotation_difference(aim - bone.head)
        matrix = rotation.to_matrix().to_4x4() @ bone.matrix
        matrix.translation = bone.head
        bone.matrix = matrix
        _rotation(bone, bone.rotation_quaternion.copy(), previous, frame)
        bpy.context.view_layer.update()
    end_matrix.translation = end.head
    end.matrix = end_matrix
    _rotation(end, end.rotation_quaternion.copy(), previous, frame)
    bpy.context.view_layer.update()


def _clear_subframes(clip, bones, first, last):
    # Blender can replace the value at a nearby key without moving its timestamp.
    # Keep the original action intact. The working copy will be baked at each integer.
    paths = {b.path_from_id("rotation_quaternion") for b in bones}
    for strip in clip.layers[0].strips:
        bag = strip.channelbag(clip.slots[0])
        if not bag:
            continue
        for curve in bag.fcurves:
            if curve.data_path not in paths:
                continue
            keys = curve.keyframe_points
            changed = False
            for i in reversed(range(len(keys))):
                t = keys[i].co.x
                if first <= t <= last and not t.is_integer():
                    keys.remove(keys[i], fast=True)
                    changed = True
            if changed:
                curve.update()


def _contact(armature, chain, frames, anchor, pole, prop, tolerance, name):
    rig = _rig(armature)
    original = _active(rig)
    frames = _frames(frames, 1000)
    if len(chain) != 3 or len(frames) < 2 or frames[-1] - frames[0] + 1 != len(frames):
        raise ValueError("Provide three bones and consecutive contact frames")
    _validate_bones(rig, chain)
    a, b, c = [rig.pose.bones[n] for n in chain]
    if b.parent != a or c.parent != b:
        raise ValueError("Chain must follow the bone hierarchy")
    number(tolerance, 1e-6)
    pole = Vector(vec(pole)) if pole is not None else None
    anchor = Vector(vec(anchor)) if anchor is not None else None

    def endpoint():
        return rig.matrix_world @ c.head

    targets = {}
    before = []
    boundary = {}
    rotations = {}
    start, end = original.frame_range
    if frames[0] < start - 1e-5 or frames[-1] > end + 1e-5:
        raise ValueError("Contact interval exceeds the active action")
    with _time() as scene:
        for f in (frames[0] - 1, frames[-1] + 1):
            if start <= f <= end:
                scene.frame_set(f)
                boundary[f] = [bone.rotation_quaternion.copy() for bone in (a, b, c)]
        for f in frames:
            scene.frame_set(f)
            if prop is not None:
                if anchor is None:
                    pos = _Surface(prop, bpy.context.evaluated_depsgraph_get()).tree.find_nearest(
                        endpoint()
                    )[0]
                    anchor = prop.matrix_world.inverted() @ pos
                point = prop.matrix_world @ anchor
            else:
                if anchor is None:
                    anchor = endpoint().copy()
                point = anchor
            rotations[f] = [bone.rotation_quaternion.copy() for bone in (a, b, c)]
            targets[f] = point.copy()
            before.append((endpoint() - point).length)
    previous = {}
    with _edit(rig, name, original) as clip:
        _clear_subframes(clip, (a, b, c), frames[0], frames[-1])
        # Preserve neighboring sampled poses even on sparsely keyed clips.
        for f, values in boundary.items():
            for bone, q in zip((a, b, c), values):
                bone.rotation_quaternion = q
                _key(bone, "rotation_quaternion", f)
                if f < frames[0]:
                    previous[bone.name] = q.copy()
        for f in frames:
            bpy.context.scene.frame_set(f)
            for bone, q in zip((a, b, c), rotations[f]):
                bone.rotation_quaternion = q
            bpy.context.view_layer.update()
            _solve(rig, chain, f, targets[f], pole, previous)
        errors = []
        for f in frames:
            bpy.context.scene.frame_set(f)
            point = prop.matrix_world @ anchor if prop is not None else targets[f]
            errors.append((endpoint() - point).length)
        if max(errors) > tolerance:
            raise RuntimeError(f"IK verification failed: {max(errors)}")
        return {
            "action": clip.name,
            "before_max": max(before),
            "after_max": max(errors),
            "frames": len(frames),
            "anchor": list(anchor),
        }


def foot_lock(
    armature, chain, frames, *, anchor=None, pole=None, tolerance=0.001, name="Studio Foot Lock"
):
    """Lock ankle head in world space over consecutive planted frames. Optional world anchor and knee pole. 발 고정 미끄러짐
    Example: result = clips.foot_lock('Avatar',['thighL','shinL','shoeL'],range(1,6))"""
    return _contact(armature, chain, frames, anchor, pole, None, tolerance, name)


def hand_contact(
    armature, chain, prop, frames, *, grip=None, pole=None, tolerance=0.001, name="Studio Grip"
):
    """Track a rigid object's local grip point or nearest initial surface with the wrist head. World elbow pole. 손 접촉 IK
    Example: result = clips.hand_contact('Avatar',['armL','elbowL','wristL'],'Mug',range(1,12))"""
    return _contact(armature, chain, frames, grip, pole, obj(prop, "MESH"), tolerance, name)


def evaluate(armature, bone, frames, *, anchor=None, prop=None, tolerance=0.005):
    """Measure head path, speed, drift and optional prop contact over an interval. 동작 평가 보행 손 발
    Example: result = clips.evaluate('Avatar','shoeR',range(7,17))"""
    rig = obj(armature, "ARMATURE")
    if bone not in rig.pose.bones:
        raise ValueError(f"Missing bone: {bone}")
    number(tolerance, 1e-6)
    frames = _frames(frames, 2000)
    if prop is not None:
        prop = obj(prop, "MESH")
    anchor = Vector(vec(anchor)) if anchor is not None else None
    with _time() as scene:
        points = []
        distances = []
        for f in frames:
            scene.frame_set(f)
            p = rig.matrix_world @ rig.pose.bones[bone].head
            points.append(p)
            if prop is not None:
                if anchor is None:
                    gap = _Surface(prop, bpy.context.evaluated_depsgraph_get()).tree.find_nearest(
                        p
                    )[3]
                else:
                    gap = (p - prop.matrix_world @ anchor).length
            else:
                gap = (p - (anchor if anchor is not None else points[0])).length
            distances.append(gap)
        elapsed = scene.render.fps / scene.render.fps_base
    return {
        "bone": bone,
        "samples": len(points),
        "max_error": max(distances),
        "max_xy_drift": max((p.xy - points[0].xy).length for p in points),
        "z_range": [min(p.z for p in points), max(p.z for p in points)],
        "peak_speed": max(
            (
                (points[i] - points[i - 1]).length * elapsed / (frames[i] - frames[i - 1])
                for i in range(1, len(points))
            ),
            default=0.0,
        ),
        "outside": [f for f, d in zip(frames, distances) if d > tolerance],
    }
