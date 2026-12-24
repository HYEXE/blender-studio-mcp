# SPDX-License-Identifier: GPL-3.0-or-later

import re
from pathlib import Path

import bpy

from ._common import number, obj


def _color(value):
    if not isinstance(value, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", value):
        raise ValueError("Color must be #RRGGBB")

    def linear(c):
        v = c / 255
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4

    return tuple(linear(v) for v in bytes.fromhex(value[1:])) + (1.0,)


def assign(target, material, *, slot=0):
    """Assign a material to one mesh slot. Copy shared mesh data before editing. 재질 할당
    Example: materials.assign('Cube','Oak')"""
    o = obj(target, "MESH")
    mat = bpy.data.materials.get(material) if isinstance(material, str) else material
    if not isinstance(mat, bpy.types.Material):
        raise TypeError("Material not found")
    if type(slot) is not int or not 0 <= slot <= len(o.material_slots):
        raise ValueError("Invalid material slot")
    if o.data.users > 1:
        o.data = o.data.copy()
    if slot == len(o.material_slots):
        o.data.materials.append(mat)
    else:
        o.material_slots[slot].material = mat
    return mat


def _shader(mat):
    return next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")


def pbr(target, color="#D9D9D9", *, roughness=0.45, metallic=0.0, name="Studio PBR"):
    """Create a Principled BSDF with sRGB hex color. 금속 재질 셰이더
    Example: mat = materials.pbr('Cube','#316963',roughness=0.35)"""
    obj(target, "MESH")
    rgba = _color(color)
    number(roughness, 0, 1)
    number(metallic, 0, 1)
    mat = bpy.data.materials.new(name)
    mat.diffuse_color = rgba
    shader = _shader(mat)
    for socket, value in [("Base Color", rgba), ("Roughness", roughness), ("Metallic", metallic)]:
        shader.inputs[socket].default_value = value
    return assign(target, mat)


def wood(target, color="#AD7246", *, roughness=0.48, axis="X", name="Studio Wood"):
    """Procedural noise wood grain along local X, Y or Z. 원목 나뭇결 재질
    Example: oak = materials.wood('Top',color='#B87B47',axis='X')"""
    if axis not in ("X", "Y", "Z"):
        raise ValueError("Invalid grain axis")
    mat = pbr(target, color, roughness=roughness, name=name)
    tree = mat.node_tree
    coords = tree.nodes.new("ShaderNodeTexCoord")
    coords.location = (-1080, 240)
    stretch = tree.nodes.new("ShaderNodeVectorMath")
    stretch.operation = "MULTIPLY"
    stretch.location = (-850, 240)
    stretch.inputs[1].default_value = tuple(1.4 if a == axis else 23 for a in "XYZ")
    noise = tree.nodes.new("ShaderNodeTexNoise")
    noise.location = (-620, 240)
    noise.inputs["Scale"].default_value = 2.2
    noise.inputs["Detail"].default_value = 3.2
    noise.inputs["Distortion"].default_value = 0.6
    ramp = tree.nodes.new("ShaderNodeValToRGB")
    ramp.location = (-360, 240)
    for stop, pos, factor in zip(ramp.color_ramp.elements, (0.24, 0.74), (0.47, 1.4)):
        stop.position = pos
        stop.color = tuple(c * factor for c in _color(color)[:3]) + (1.0,)
    tree.links.new(coords.outputs["Generated"], stretch.inputs[0])
    tree.links.new(stretch.outputs[0], noise.inputs["Vector"])
    tree.links.new(noise.outputs["Fac"], ramp.inputs["Fac"])
    tree.links.new(ramp.outputs["Color"], _shader(mat).inputs["Base Color"])
    return mat


def texture(target, path, *, roughness=0.5, name="Studio Texture"):
    """Use a local image as UV base color. 이미지 텍스처
    Example: mat = materials.texture('Cube','/tmp/wood.png')"""
    o = obj(target, "MESH")
    path = Path(path)
    if not path.is_absolute() or not path.is_file() or not o.data.uv_layers:
        raise ValueError("Expected an absolute image path and mesh UVs")
    number(roughness, 0, 1)
    image = bpy.data.images.load(str(path), check_existing=True)
    mat = pbr(o, roughness=roughness, name=name)
    tex = mat.node_tree.nodes.new("ShaderNodeTexImage")
    tex.location = (-520, 250)
    tex.image = image
    mat.node_tree.links.new(tex.outputs["Color"], _shader(mat).inputs["Base Color"])
    return mat
