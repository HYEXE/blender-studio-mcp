# SPDX-License-Identifier: GPL-3.0-or-later

import itertools

import bpy
from mathutils import Vector

from ._common import link, number, obj, object_mode, selection, vec
from .scene import select


def chain(name, points):
    """Create a connected armature along local XYZ points. Bones are Bone_1 onward. 리깅 본 체인
    Example: rig = rigging.chain('Arm',[(0,0,0),(0,0,1),(1,0,1)])"""
    coords = [vec(v) for v in points]
    if len(coords) < 2 or any(
        (Vector(a) - Vector(b)).length < 1e-4 for a, b in itertools.pairwise(coords)
    ):
        raise ValueError("Use at least two distinct successive points")
    with selection():
        rig = link(name, bpy.data.armatures.new(name), (0, 0, 0))
        try:
            select(rig)
            bpy.ops.object.mode_set(mode="EDIT")
            try:
                parent = None
                for i, (a, b) in enumerate(itertools.pairwise(coords), 1):
                    bone = rig.data.edit_bones.new(f"Bone_{i}")
                    bone.head = a
                    bone.tail = b
                    if parent:
                        bone.parent = parent
                        bone.use_connect = True
                    parent = bone
            finally:
                bpy.ops.object.mode_set(mode="OBJECT")
            if len(rig.data.bones) != len(coords) - 1:
                raise ValueError("Blender did not retain all bones")
        except Exception:
            if rig.mode == "OBJECT":
                data = rig.data
                bpy.data.objects.remove(rig, do_unlink=True)
                if not data.users:
                    bpy.data.armatures.remove(data)
            raise
    return rig


def ik(armature, bone, target, chain_length=2, *, pole=None, pole_angle=0):
    """Attach an IK constraint to a pose bone with object target and optional pole (angle in radians). 역운동학
    Example: rigging.ik('Arm','Bone_2','Handle')"""
    rig = obj(armature, "ARMATURE")
    end = rig.pose.bones.get(bone)
    goal = obj(target)
    guide = obj(pole) if pole is not None else None
    number(pole_angle, -3.14159265, 3.14159265)
    if (
        guide in (rig, goal)
        or not end
        or goal == rig
        or type(chain_length) != int
        or not 1 <= chain_length <= len(end.parent_recursive) + 1
    ):
        raise ValueError("Invalid IK bone, target or chain length")
    constraint = end.constraints.get("Studio IK")
    if constraint and constraint.type != "IK":
        raise ValueError("Constraint name conflict")
    if not constraint:
        constraint = end.constraints.new("IK")
        constraint.name = "Studio IK"
    constraint.target = goal
    constraint.pole_target = guide
    constraint.pole_angle = pole_angle
    constraint.chain_count = chain_length
    return constraint


def bind(target, armature, weights):
    """Bind a fresh mesh using one normalized weight list per deform bone. 웨이트 스키닝
    Example: rigging.bind('Cube','Arm',{'Bone_1':[1.0]*8})"""
    object_mode()
    o = obj(target, "MESH")
    rig = obj(armature, "ARMATURE")
    if o.data.users != 1 or any(mod.type == "ARMATURE" for mod in o.modifiers):
        raise ValueError("Bind requires a single-user mesh without an armature modifier")
    if any(group.name in rig.data.bones for group in o.vertex_groups):
        raise ValueError("Bone weights already exist")
    count = len(o.data.vertices)
    if not count or not isinstance(weights, dict) or not weights:
        raise ValueError("Provide a nonempty mapping of bone names to weights")
    totals = [0.0] * count
    for name, values in weights.items():
        bone = rig.data.bones.get(name)
        if not bone or not bone.use_deform or len(values) != count:
            raise ValueError("Expected one weight per vertex for each deform bone")
        for index, w in enumerate(values):
            totals[index] += number(w, 0, 1)
    if any(abs(total - 1) > 1e-5 for total in totals):
        raise ValueError("Weights per vertex must sum to one")
    for name, values in weights.items():
        group = o.vertex_groups.new(name=name)
        for index, w in enumerate(values):
            if w:
                group.add([index], w, "REPLACE")
    modifier = o.modifiers.new("Studio Skin", "ARMATURE")
    modifier.object = rig
    return modifier
