# SPDX-License-Identifier: GPL-3.0-or-later

import os
from pathlib import Path
from tempfile import TemporaryDirectory

import bpy

from ._common import objects, selection
from .scene import select


def _path(path):
    path = Path(path)
    if not path.is_absolute() or path.suffix.lower() not in {".glb", ".fbx"}:
        raise ValueError("Use an absolute .glb or .fbx path")
    return path


def save(targets, path, *, animated=False):
    """Export only the requested objects to a new GLB or FBX, applying modifiers. 내보내기
    Example: result = export.save(['Top','Leg'],'/tmp/desk.glb')"""
    return _save(targets, path, animated, {})


def _save(targets, path, animated, options):
    items = objects(targets)
    path = _path(path)
    if path.exists() or path.is_symlink():
        raise FileExistsError(path)
    if not path.parent.is_dir():
        raise NotADirectoryError(path.parent)
    with TemporaryDirectory(dir=path.parent) as folder, selection():
        select(items)
        if {o for o in bpy.context.view_layer.objects if o.select_get()} != set(items):
            raise ValueError("Selection does not match requested export objects")
        staged = Path(folder) / ("asset" + path.suffix.lower())
        if staged.suffix == ".glb":
            status = bpy.ops.export_scene.gltf(
                filepath=str(staged),
                use_selection=True,
                export_format="GLB",
                export_apply=True,
                export_animations=animated,
                **options,
            )
        else:
            status = bpy.ops.export_scene.fbx(
                filepath=str(staged),
                use_selection=True,
                use_mesh_modifiers=True,
                bake_anim=animated,
                add_leaf_bones=False,
                bake_anim_use_all_actions=False,
                bake_anim_use_nla_strips=False,
                **options,
            )
        if "FINISHED" not in status or not staged.is_file() or not staged.stat().st_size:
            raise RuntimeError("Export failed")
        # Publish without overwriting a destination created while Blender was exporting.
        os.link(staged, path)
    return {"path": str(path), "bytes": path.stat().st_size, "objects": [o.name for o in items]}


def load(path):
    """Import a trusted GLB or FBX and return the new objects. 가져오기
    Example: imported = export.load('/tmp/desk.glb')"""
    path = _path(path)
    if not path.is_file():
        raise FileNotFoundError(path)
    with selection():
        before = set(bpy.data.objects)
        op = bpy.ops.import_scene.gltf if path.suffix.lower() == ".glb" else bpy.ops.wm.fbx_import
        status = op(filepath=str(path))
        result = [o for o in bpy.data.objects if o not in before]
        if "FINISHED" not in status or not result:
            raise RuntimeError("Import did not create any objects")
        return result
