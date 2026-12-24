# SPDX-License-Identifier: GPL-3.0-or-later

"""Construct disconnected hard surface parts in a common rest space."""

import math
import os
from pathlib import Path
from tempfile import TemporaryDirectory

import bmesh
import bpy
from mathutils import Euler, Matrix, Vector

from . import character, clips, game, materials, scene
from ._common import link, number, obj, object_mode, selection, vec


def _name(value):
    if not isinstance(value, str) or not value.strip() or len(value.encode()) > 63 or "\0" in value:
        raise ValueError("Invalid Blender name")
    return value


def _geometry(at, size, edge, axis):
    dims = vec(size, 1e-6)
    if axis not in ("X", "Y", "Z") or edge > min(dims) / 2:
        raise ValueError("Invalid axis or edge")
    bm = bmesh.new()
    try:
        if edge > 0:
            bmesh.ops.create_cube(bm, size=1)
            bmesh.ops.scale(bm, vec=dims, verts=list(bm.verts))
            bmesh.ops.bevel(
                bm, geom=list(bm.edges), offset=edge, segments=3, affect="EDGES", profile=0.5
            )
        else:
            if edge == 0:
                bmesh.ops.create_uvsphere(bm, u_segments=16, v_segments=10, radius=0.5)
            else:
                bmesh.ops.create_cone(
                    bm, cap_ends=True, segments=24, radius1=0.5, radius2=0.5, depth=1
                )
            bmesh.ops.scale(bm, vec=dims, verts=list(bm.verts))
        turn = (
            Matrix.Rotation(math.pi / 2, 3, "Y" if axis == "X" else "X")
            if axis != "Z"
            else Matrix.Identity(3)
        )
        origin = Vector(vec(at))
        bm.verts.index_update()
        return [tuple(origin + turn @ v.co) for v in bm.verts], [
            tuple(v.index for v in f.verts) for f in bm.faces
        ]
    finally:
        bm.free()


def shell(name, parts, palette):
    """Build a weighted compound mesh from (bone or weight dict, material, center, dimensions, bevel, axis) and a PBR palette. 조립 메시
    Example: body = assembly.shell('Body',[('Root','Red',(0,0,0),(1,1,1),.04,'Z')],{'Red':('#C93221',.4,0,0)})"""
    object_mode()
    if _name(name) in bpy.data.objects or not 1 <= len(parts) <= 512 or not 1 <= len(palette) <= 64:
        raise ValueError("Use a fresh name, 1..512 parts and 1..64 materials")
    vertices, faces, indices, ranges = [], [], [], []
    for group, key, at, size, edge, axis in parts:
        weights = {group: 1.0} if isinstance(group, str) else group
        if (
            not isinstance(weights, dict)
            or not 1 <= len(weights) <= 4
            or abs(sum(number(w, 1e-7, 1) for w in weights.values()) - 1) > 1e-6
        ):
            raise ValueError("Use 1..4 positive weights with a sum of one")
        for bone in weights:
            _name(bone)
        points, polys = _geometry(at, size, number(edge, -1), axis)
        start = len(vertices)
        vertices.extend(points)
        faces.extend(tuple(i + start for i in poly) for poly in polys)
        indices.extend([list(palette).index(key)] * len(polys))
        ranges.append((weights, start, len(vertices)))
    mesh = bpy.data.meshes.new(name)
    o = None
    created = []
    try:
        mesh.from_pydata(vertices, [], faces)
        o = link(name, mesh, (0, 0, 0))
        for key, (color, rough, metal, emit) in palette.items():
            rgba = materials._color(color)
            mat = bpy.data.materials.new(_name(key))
            created.append(mat)
            mat.diffuse_color = rgba
            inputs = materials._shader(mat).inputs
            for socket, value in [
                ("Base Color", rgba),
                ("Roughness", number(rough, 0, 1)),
                ("Metallic", number(metal, 0, 1)),
                ("Emission Color", rgba),
                ("Emission Strength", number(emit, 0, 100)),
            ]:
                inputs[socket].default_value = value
            mesh.materials.append(mat)
        mesh.polygons.foreach_set("material_index", indices)
        mesh.update()
        for weights, a, b in ranges:
            for bone, w in weights.items():
                group = o.vertex_groups.get(bone) or o.vertex_groups.new(name=bone)
                group.add(list(range(a, b)), w, "REPLACE")
        return o
    except Exception:
        if o is not None:
            bpy.data.objects.remove(o, do_unlink=True)
        bpy.data.meshes.remove(mesh)
        for m in created:
            if not m.users:
                bpy.data.materials.remove(m)
        raise


def skeleton(name, mesh, joints):
    """Bind ordered (bone, head, tail, parent) entries to a preweighted mesh in rest space. 계층 리깅
    Example: rig = assembly.skeleton('Actor','Body',[('Root',(0,0,0),(0,0,1),None)])"""
    object_mode()
    body = obj(mesh, "MESH")
    if (
        _name(name) in bpy.data.objects
        or body.modifiers
        or body.parent
        or not body.is_editable
        or body.matrix_world != Matrix.Identity(4)
    ):
        raise ValueError("Use a fresh rig name and an editable unmodified mesh at identity")
    names = set()
    for label, a, b, parent in joints:
        if (
            _name(label) in names
            or (parent is not None and parent not in names)
            or math.dist(vec(a), vec(b)) < 1e-4
        ):
            raise ValueError("Use unique bones, parents first and nonzero lengths")
        names.add(label)
    if not 1 <= len(names) <= 256 or set(body.vertex_groups.keys()) - names:
        raise ValueError("Expected 1..256 bones covering every vertex group")
    with selection():
        data = bpy.data.armatures.new(name)
        rig = link(name, data, (0, 0, 0))
        mod = None
        try:
            scene.select(rig)
            bpy.ops.object.mode_set(mode="EDIT")
            try:
                for label, a, b, parent in joints:
                    bone = data.edit_bones.new(label)
                    bone.head = a
                    bone.tail = b
                    if parent:
                        bone.parent = data.edit_bones[parent]
                        bone.use_connect = (bone.head - bone.parent.tail).length < 1e-6
            finally:
                bpy.ops.object.mode_set(mode="OBJECT")
            mod = body.modifiers.new("Skin", "ARMATURE")
            mod.object = rig
            if len(data.bones) != len(names) or character.weights(body)["issues"]:
                raise ValueError("Weights or bones failed validation")
            body.parent = rig
            return rig
        except Exception:
            if mod is not None:
                body.modifiers.remove(mod)
            bpy.data.objects.remove(rig, do_unlink=True)
            bpy.data.armatures.remove(data)
            raise


def bake(armature, name, poses):
    """Key absolute rest-relative XYZ rotations and root offset per frame in armature space. 동작 키프레임
    Example: clip = assembly.bake('Actor','Turn',[(1,(0,0,0),{'Root':(0,0,.2)})])"""
    rig = clips._rig(armature)
    if _name(name) in bpy.data.actions:
        raise ValueError("Action name already in use")
    bones = list(rig.pose.bones)
    if not bones or any(
        b.constraints
        or b.rotation_mode != "QUATERNION"
        or not b.bone.use_inherit_rotation
        or b.bone.inherit_scale != "FULL"
        or not b.bone.use_local_location
        or any(abs(v - 1) > 1e-6 for v in b.scale)
        or (b.parent and b.location.length > 1e-6)
        for b in bones
    ):
        raise ValueError("Use an unconstrained quaternion rig with standard inheritance")
    basis = {b.name: b.bone.matrix_local.to_quaternion() for b in bones}
    previous = {}
    last = None
    with clips._edit(rig, name) as action:
        for frame, offset, angles in poses:
            if (
                type(frame) != int
                or not -1048574 <= frame <= 1048574
                or (last is not None and frame <= last)
                or set(angles) - set(basis)
            ):
                raise ValueError("Use increasing integer frames and known bones")
            last = frame
            translation = Vector(vec(offset))
            rotations = {
                b.name: Euler(vec(angles.get(b.name, (0, 0, 0)))).to_quaternion() for b in bones
            }
            for b in bones:
                key = b.name
                rest = basis[key]
                local = rotations[key]
                if b.parent:
                    local = rotations[b.parent.name].inverted() @ local
                else:
                    b.location = rest.inverted() @ translation
                    clips._key(b, "location", frame)
                q = rest.inverted() @ local @ rest
                if key in previous and q.dot(previous[key]) < 0:
                    q.negate()
                previous[key] = q.copy()
                b.rotation_quaternion = q
                clips._key(b, "rotation_quaternion", frame)
        if last is None:
            raise ValueError("Empty clip")
        for curve in action.layers[0].strips[0].channelbags[0].fcurves:
            for k in curve.keyframe_points:
                k.interpolation = "LINEAR"
        action.use_fake_user = True
        return action


def checkpoint(path):
    """Save a separate new blend checkpoint without switching the active file. 프로젝트 체크포인트
    Example: result = assembly.checkpoint('/tmp/pose.blend')"""
    dest = Path(path)
    if not dest.is_absolute() or dest.suffix != ".blend" or dest.exists() or dest.is_symlink():
        raise ValueError("Provide a new absolute .blend path")
    with TemporaryDirectory(dir=dest.parent) as folder:
        staged = Path(folder) / "stage.blend"
        if "FINISHED" not in bpy.ops.wm.save_as_mainfile(
            filepath=str(staged), copy=True, relative_remap=False
        ):
            raise RuntimeError("Checkpoint failed")
        os.link(staged, dest)
    return {"file": dest.name, "bytes": dest.stat().st_size}


def deliver(armature, mesh, actions, folder):
    """Export selected skinned mesh and rig to one GLB and Unity FBX per action in a new folder. 클립별 내보내기
    Example: result = assembly.deliver('Actor','Body',['Turn'],'/tmp/clips')"""
    rig = clips._rig(armature)
    body = obj(mesh, "MESH")
    root = Path(folder)
    if (
        body.find_armature() != rig
        or not root.is_absolute()
        or not 1 <= len(actions) <= 64
        or len(set(actions)) != len(actions)
    ):
        raise ValueError("Check rig, output directory and nonempty distinct actions")
    selected = []
    for label in actions:
        action = bpy.data.actions.get(label)
        if (
            not action
            or len(action.slots) != 1
            or any(c in label for c in "/\\:")
            or label in (".", "..")
        ):
            raise ValueError("Check each single-slot action and filename")
        selected.append(action)
    original = clips._active(rig)
    current = bpy.context.scene
    saved = current.frame_start, current.frame_end, current.frame_current, current.frame_subframe
    root.mkdir()
    files = []
    try:
        for action in selected:
            clips._set(rig, action)
            current.frame_start, current.frame_end = map(int, action.frame_range)
            current.frame_set(current.frame_start)
            for ext, preset in [("glb", "three"), ("fbx", "unity")]:
                path = root / (action.name + "." + ext)
                game.export_asset([body, rig], path, preset=preset)
                files.append(path.name)
        return {"files": files}
    finally:
        current.frame_start, current.frame_end = saved[:2]
        clips._set(rig, original)
        current.frame_set(saved[2], subframe=saved[3])


def sequence(armature, name, actions, *, transition=8):
    """Stitch full-pose FK actions with accumulated root travel and eased rotation transitions. 애니메이션 전환
    Example: clip = assembly.sequence('Actor','Show',['Idle','Walk','Wave'])"""
    rig = clips._rig(armature)
    if (
        _name(name) in bpy.data.actions
        or type(transition) != int
        or not 0 <= transition <= 120
        or not 1 <= len(actions) <= 32
    ):
        raise ValueError("Use a fresh name, 1..32 clips and 0..120 transition frames")
    original = clips._active(rig)
    bones = list(rig.pose.bones)
    roots = [b for b in bones if not b.parent]
    if len(roots) != 1 or any(b.rotation_mode != "QUATERNION" or b.constraints for b in bones):
        raise ValueError("Expected a single-root unconstrained quaternion rig")
    root = roots[0]
    required = {(b.path_from_id("rotation_quaternion"), i) for b in bones for i in range(4)}
    required.update((root.path_from_id("location"), i) for i in range(3))
    source = []
    total = transition * (len(actions) - 1)
    for key in actions:
        a = bpy.data.actions.get(key)
        if not a or len(a.slots) != 1 or len(a.layers) != 1 or len(a.layers[0].strips) != 1:
            raise ValueError("Use single-slot FK actions")
        bag = a.layers[0].strips[0].channelbag(a.slots[0])
        if not bag or {(c.data_path, c.array_index) for c in bag.fcurves} != required:
            raise ValueError("Need complete quaternion and root location channels only")
        lo, hi = a.frame_range
        if not lo.is_integer() or not hi.is_integer():
            raise ValueError("Use integer key ranges")
        total += int(hi - lo) + 1
        source.append((a, range(int(lo), int(hi) + 1)))
    if total * len(bones) > 200000:
        raise ValueError("Split the sequence into shorter segments")
    samples = []
    current = bpy.context.scene
    frame, sub = current.frame_current, current.frame_subframe
    rest = root.bone.matrix_local.to_quaternion()
    shift = Vector((0, 0, 0))
    try:
        for a, frames in source:
            clips._set(rig, a)
            for t in frames:
                current.frame_set(t)
                position = rest @ root.location
                if t == frames.start and samples:
                    shift = samples[-1][0] - position
                    shift.z = 0
                pos = position + shift
                qs = [b.rotation_quaternion.copy() for b in bones]
                if t == frames.start and samples:
                    p0, q0 = samples[-1]
                    for j in range(1, transition + 1):
                        u = j / (transition + 1)
                        u = u * u * (3 - 2 * u)
                        samples.append((p0.lerp(pos, u), [x.slerp(y, u) for x, y in zip(q0, qs)]))
                samples.append((pos, qs))
    finally:
        clips._set(rig, original)
        current.frame_set(frame, subframe=sub)
    with clips._edit(rig, name) as out:
        prev = {}
        for i, (pos, qs) in enumerate(samples, 1):
            root.location = rest.inverted() @ pos
            clips._key(root, "location", i)
            for b, q in zip(bones, qs):
                clips._rotation(b, q, prev, i)
        for c in out.layers[0].strips[0].channelbags[0].fcurves:
            for k in c.keyframe_points:
                k.interpolation = "LINEAR"
        out.use_fake_user = True
        return out
