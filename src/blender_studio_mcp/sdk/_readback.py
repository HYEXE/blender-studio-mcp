# SPDX-License-Identifier: GPL-3.0-or-later

"""Standalone Blender worker. No code or filenames come from the imported asset."""

import json
import math
import sys
from pathlib import Path

import bpy
from mathutils import Vector


def verify(folder):
    cfg = json.loads((folder / "checks.json").read_text(encoding="utf-8"))
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.fps = cfg["fps"]
    scene.render.fps_base = cfg["base"]
    bpy.ops.import_scene.gltf(filepath=str(folder / "take.glb"))
    if len(bpy.data.actions) != 1 or not any(o.type == "MESH" for o in scene.objects):
        raise ValueError("Expected meshes and exactly one scene clip")
    lo, hi = bpy.data.actions[0].frame_range
    if abs(hi - lo + 1 - len(cfg["positions"])) > 0.05:
        raise ValueError(f"Clip range {lo}..{hi} differs from source")
    errors = {name: 0.0 for name in cfg["names"]}
    for i, sample in enumerate(cfg["positions"]):
        scene.frame_set(round(lo) + i)
        for key, expected in zip(cfg["names"], sample, strict=True):
            actual = scene.objects[key].matrix_world.translation
            distance = (Vector(expected) - actual).length
            if not math.isfinite(distance):
                raise ValueError("Invalid transform")
            errors[key] = max(errors[key], distance)
    return {
        "frames": len(cfg["positions"]),
        "actions": 1,
        "errors": errors,
        "max_error": max(errors.values()),
    }


if __name__ == "__main__":
    if (
        not bpy.app.background
        or bpy.data.filepath
        or not {"--factory-startup", "--disable-autoexec"}.issubset(sys.argv)
    ):
        raise RuntimeError("Requires a fresh, empty Blender process")
    root = Path(sys.argv[sys.argv.index("--") + 1])
    try:
        result = verify(root)
    except (RuntimeError, OSError, KeyError, ValueError, TypeError) as exc:
        result = {"error": str(exc)[:300]}
    (root / "result.json").write_text(json.dumps(result), encoding="utf-8")
