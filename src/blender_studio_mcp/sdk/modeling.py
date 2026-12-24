# SPDX-License-Identifier: GPL-3.0-or-later

import math

import bmesh
import bpy

from ._common import link, number, obj, object_mode, selection, vec
from .scene import select


def _primitive(name, location, create):
    object_mode()
    position = vec(location)
    bm = bmesh.new()
    try:
        bm.loops.layers.uv.verify()
        create(bm)
        mesh = bpy.data.meshes.new(name)
        bm.to_mesh(mesh)
        mesh.update()
    finally:
        bm.free()
    return link(name, mesh, position)


def box(name, size=(1, 1, 1), location=(0, 0, 0)):
    """Create a box with dimensions baked into mesh coordinates. 상자 큐브
    Example: top = modeling.box('Top',(1.6,0.8,0.06),(0,0,0.75))"""
    dims = vec(size, 1e-6)

    def create(bm):
        bmesh.ops.create_cube(bm, size=1, calc_uvs=True)
        bmesh.ops.scale(bm, vec=dims, verts=list(bm.verts))

    return _primitive(name, location, create)


def cylinder(name, radius=0.5, depth=1, location=(0, 0, 0), segments=48):
    """Create a capped cylinder along local Z. 원기둥
    Example: leg = modeling.cylinder('Leg',0.04,0.72,(0,0,0.36))"""
    number(radius, 1e-6)
    number(depth, 1e-6)
    number(segments, 3, 512)
    return _primitive(
        name,
        location,
        lambda bm: bmesh.ops.create_cone(
            bm,
            cap_ends=True,
            radius1=radius,
            radius2=radius,
            depth=depth,
            segments=segments,
            calc_uvs=True,
        ),
    )


def sphere(name, radius=0.5, location=(0, 0, 0), segments=32):
    """Create a smooth UV sphere. 구체
    Example: ball = modeling.sphere('Ball',0.2)"""
    number(radius, 1e-6)
    number(segments, 8, 512)
    o = _primitive(
        name,
        location,
        lambda bm: bmesh.ops.create_uvsphere(
            bm, u_segments=segments, v_segments=segments // 2, radius=radius, calc_uvs=True
        ),
    )
    for poly in o.data.polygons:
        poly.use_smooth = True
    return o


def _modifier(target, name, kind):
    object_mode()
    o = obj(target, "MESH")
    mod = o.modifiers.get(name)
    if mod and mod.type != kind:
        raise ValueError(f"Modifier name conflict: {name}")
    return mod or o.modifiers.new(name, kind)


def bevel(target, width=0.02, segments=3, *, name="Studio Bevel"):
    """Add or update an angle-limited bevel. 베벨 모서리
    Example: modeling.bevel('Cube',width=0.04,segments=4)"""
    number(width, 1e-6)
    if type(segments) is not int:
        raise ValueError("Expected integer segments")
    number(segments, 1, 64)
    mod = _modifier(target, name, "BEVEL")
    mod.width = width
    mod.segments = segments
    mod.limit_method = "ANGLE"
    mod.angle_limit = math.radians(30)
    mod.harden_normals = True
    return mod


def boolean(target, cutter, operation="DIFFERENCE", *, name="Studio Boolean"):
    """Add an exact boolean modifier. Cutter stays visible. 불리언 차집합 합집합
    Example: modeling.boolean('Cube','Cutter','DIFFERENCE')"""
    operand = obj(cutter, "MESH")
    if obj(target) == operand or operation not in ("DIFFERENCE", "UNION", "INTERSECT"):
        raise ValueError("Use distinct meshes and a valid boolean operation")
    mod = _modifier(target, name, "BOOLEAN")
    mod.object = operand
    mod.solver = "EXACT"
    mod.operation = operation
    return mod


def apply(target, modifier):
    """Apply a named modifier on a single-user mesh. 모디파이어 적용
    Example: modeling.apply('Cube','Studio Bevel')"""
    o = obj(target, "MESH")
    if o.data.users != 1 or modifier not in o.modifiers:
        raise ValueError("Expected a single-user mesh and an existing modifier")
    with selection():
        select(o)
        if "FINISHED" not in bpy.ops.object.modifier_apply(modifier=modifier):
            raise RuntimeError("Blender did not apply modifier")
    return o
