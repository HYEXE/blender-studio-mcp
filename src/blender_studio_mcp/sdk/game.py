# SPDX-License-Identifier: GPL-3.0-or-later

"""Game-ready derivatives. Never replace the source mesh or an existing file."""

import os
from pathlib import Path
from tempfile import TemporaryDirectory

import bpy

from . import character, scene, validation
from ._common import number, obj, object_mode, objects, selection
from .export import _save
from .inspection import _time


def lod(target, ratios=(0.5, 0.25)):
    """Make lower triangle count copies in bind space. Preserve UV and armature, normalize deform groups. 게임 경량화 LOD
    Example: result = game.lod('Body',ratios=[0.5,0.25])"""
    object_mode()
    source = obj(target, "MESH")
    if source.data.shape_keys or any(m.type != "ARMATURE" for m in source.modifiers):
        raise ValueError("Use a mesh without shape keys or non-armature modifiers")
    ratios = list(ratios)
    if not ratios or len(ratios) > 6 or ratios != sorted(set(ratios), reverse=True):
        raise ValueError("Provide 1 to 6 unique descending ratios")
    for ratio in ratios:
        number(ratio, 0.01, 0.99)
    created = []
    base = validation.mesh(source, evaluated=False)["triangles"]
    last = base
    levels = []
    try:
        with selection():
            for i, ratio in enumerate(ratios, 1):
                copy = scene.duplicate(source, f"{source.name}.LOD{i}")
                created.append(copy)
                scene.select(copy)
                mod = copy.modifiers.new("Studio LOD", "DECIMATE")
                mod.ratio = ratio
                mod.use_collapse_triangulate = True
                copy.modifiers.move(len(copy.modifiers) - 1, 0)
                if "FINISHED" not in bpy.ops.object.modifier_apply(modifier=mod.name):
                    raise RuntimeError("Could not decimate mesh")
                if copy.find_armature():
                    repaired = character.weights(copy, fix=True)
                    if "repaired" in repaired:
                        cleaned = obj(repaired["repaired"])
                        name = copy.name
                        character._discard(copy)
                        copy = cleaned
                        created[-1] = copy
                        copy.name = name
                triangles = validation.mesh(copy, evaluated=False)["triangles"]
                if not 0 < triangles < last or len(copy.data.uv_layers) != len(
                    source.data.uv_layers
                ):
                    raise ValueError("LOD would not reduce geometry or preserve UV layers")
                last = triangles
                levels.append(
                    {"mesh": copy.name, "triangles": triangles, "ratio": triangles / base}
                )
        return {"source_triangles": base, "levels": levels}
    except Exception:
        for duplicate in created:
            character._discard(duplicate)
        raise


def bake_color(target, path, *, size=512, margin=4):
    """Bake diffuse base color to a fresh PNG from an existing UV layout via Cycles. 텍스처 베이킹
    Example: result = game.bake_color('Body','/tmp/Body.png',size=512)"""
    source = obj(target, "MESH")
    path = Path(path)
    if not path.is_absolute() or path.suffix.lower() != ".png" or not path.parent.is_dir():
        raise ValueError("Use an absolute PNG path in an existing folder")
    if path.exists() or path.is_symlink():
        raise FileExistsError(path)
    if type(size) != int or type(margin) != int or not 64 <= size <= 4096 or not 0 <= margin <= 64:
        raise ValueError("Invalid bake size or margin")
    if (
        not source.data.uv_layers.active
        or not source.material_slots
        or any(not s.material or not s.material.node_tree for s in source.material_slots)
    ):
        raise ValueError("A UV layout and node materials are required")
    context = bpy.context.scene
    engine = context.render.engine
    samples = context.cycles.samples
    materials = []
    with selection(), TemporaryDirectory(dir=path.parent) as folder:
        image = bpy.data.images.new("Studio Bake", width=size, height=size, alpha=False)
        copy = None
        try:
            copy = scene.duplicate(source, source.name + ".Bake")
            copy.hide_render = False
            for slot in copy.material_slots:
                mat = slot.material.copy()
                materials.append(mat)
                slot.material = mat
                tree = mat.node_tree
                node = tree.nodes.new("ShaderNodeTexImage")
                node.image = image
                tree.nodes.active = node
            context.render.engine = "CYCLES"
            context.cycles.samples = 1
            scene.select(copy)
            if "FINISHED" not in bpy.ops.object.bake(
                type="DIFFUSE",
                pass_filter={"COLOR"},
                margin=margin,
                use_clear=True,
                use_selected_to_active=False,
                target="IMAGE_TEXTURES",
                save_mode="INTERNAL",
            ):
                raise RuntimeError("Cycles bake was cancelled")
            staged = Path(folder) / "color.png"
            image.filepath_raw = str(staged)
            image.file_format = "PNG"
            image.save()
            os.link(staged, path)
            return {"path": str(path), "size": size, "bytes": path.stat().st_size}
        finally:
            context.cycles.samples = samples
            context.render.engine = engine
            if copy is not None:
                character._discard(copy)
            for mat in materials:
                bpy.data.materials.remove(mat, do_unlink=True)
            bpy.data.images.remove(image, do_unlink=True)


def export_asset(targets, path, *, preset="three", animated=True):
    """Local selected-only Three.js GLB, Unity or Unreal FBX with current action. 로컬 게임 엔진 프리셋 내보내기
    Example: result = game.export_asset(['Body','Avatar'],'/tmp/avatar.glb',preset='three')"""
    items = objects(targets)
    path = Path(path)
    if preset not in ("three", "unity", "unreal") or type(animated) != bool:
        raise ValueError("Expected three, unity or unreal and boolean animated")
    ext = ".glb" if preset == "three" else ".fbx"
    if path.suffix.lower() != ext:
        raise ValueError(f"Expected {ext} for {preset}")
    for o in items:
        if o.type == "MESH" and o.find_armature() and o.find_armature() not in items:
            raise ValueError("Include the armature of each skinned mesh")
    if preset == "three":
        options = {
            "export_animation_mode": "ACTIVE_ACTIONS",
            "export_frame_range": True,
            "export_force_sampling": True,
            "export_yup": True,
            "export_skins": True,
        }
    else:
        options = {
            "axis_forward": "-Z" if preset == "unity" else "-Y",
            "axis_up": "Y" if preset == "unity" else "Z",
            "apply_unit_scale": True,
            "apply_scale_options": "FBX_SCALE_UNITS" if preset == "unity" else "FBX_SCALE_NONE",
            "bake_anim_step": 1.0,
            "bake_anim_simplify_factor": 0.0,
            "path_mode": "COPY",
            "embed_textures": True,
        }
    with _time():
        result = _save(items, path, animated, options)
    return {**result, "preset": preset}
