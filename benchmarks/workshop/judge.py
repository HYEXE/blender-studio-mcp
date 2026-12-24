"""Independent readback. Launch in a clean, background Blender with --disable-autoexec."""

import json
import sys
from pathlib import Path

import bpy
from bpy_extras.object_utils import world_to_camera_view

SOLES = [f"Sole_{side}_{foot}" for side in "AB" for foot in "LR"]
NAMES = ["Robot_A", "Robot_B", "Grip_A", "Grip_B", "Socket_A", "Socket_B", "Wrench", *SOLES]
EPS = 1e-5


def readback(path, points):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    s = bpy.context.scene
    s.render.fps = 24
    bpy.ops.import_scene.gltf(filepath=str(path))
    meshes = [o for o in s.objects if o.type == "MESH"]
    info = {
        "mesh_count": len(meshes),
        "animations": len(bpy.data.actions),
        "materials": len(bpy.data.materials),
    }
    if not meshes or not bpy.data.actions or "Wrench" not in s.objects or len(points) != 96:
        return info
    lo = min(a.frame_range[0] for a in bpy.data.actions)
    hi = max(a.frame_range[1] for a in bpy.data.actions)
    errors = []
    for i, point in enumerate(points):
        s.frame_set(round(lo) + i)
        errors.append((s.objects["Wrench"].matrix_world.translation - point).length)
    info.update(range=[lo, hi], max_error=max(errors), mean_error=sum(errors) / len(errors))
    return info


def assess(source):
    blend = source / "workshop.blend"
    glb = source / "workshop.glb"
    preview = source / "preview.png"
    checks = dict.fromkeys(
        (
            "files",
            "markers",
            "timeline",
            "giver",
            "receiver",
            "shared",
            "release",
            "floor",
            "camera",
            "glb",
        ),
        False,
    )
    data = {"checks": checks}
    points = []
    valid_image = False
    if preview.is_file() and preview.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n":
        image = bpy.data.images.load(str(preview))
        data["preview"] = list(image.size)
        valid_image = all(image.size)
    if blend.is_file():
        bpy.ops.wm.open_mainfile(filepath=str(blend), use_scripts=False)
        s = bpy.context.scene
        r = s.render
        items = s.objects
        missing = [n for n in NAMES if n not in items]
        checks["markers"] = not missing
        checks["timeline"] = bool(
            s.camera
            and (s.frame_start, s.frame_end) == (1, 96)
            and abs(r.fps / r.fps_base - 24) < EPS
            and abs(
                r.resolution_x * r.pixel_aspect_x / (r.resolution_y * r.pixel_aspect_y) - 16 / 9
            )
            < 0.002
        )
        data.update(
            missing=missing,
            frames=[s.frame_start, s.frame_end],
            fps=r.fps / r.fps_base,
            objects=len(items),
            meshes=sum(o.type == "MESH" for o in items),
            materials=len(bpy.data.materials),
        )
        rows = []
        anchors = {}
        grounded = set()
        below = slip = offset = 0.0
        visible = both = 0
        if "Wrench" in items:
            for f in range(1, 97):
                s.frame_set(f)
                p = {n: items[n].matrix_world.translation.copy() for n in NAMES if n in items}
                w = p["Wrench"]
                points.append(w)
                if missing:
                    continue
                a, b = [(p["Grip_" + side] - p["Socket_" + side]).length for side in "AB"]
                separation = (p["Socket_A"] - p["Socket_B"]).length
                local = [
                    items["Wrench"].matrix_world.inverted_safe() @ p["Socket_" + side]
                    for side in "AB"
                ]
                if f == 1:
                    original = local
                offset = max(offset, *[(x - y).length for x, y in zip(original, local)])
                if 45 <= f <= 52 and max(a, b) <= 0.02 + EPS and separation >= 0.05 - EPS:
                    both += 1
                if s.camera:
                    coords = [
                        world_to_camera_view(s, s.camera, v)
                        for v in (w, p["Socket_A"], p["Socket_B"])
                    ]
                    visible += int(all(0 <= v.x <= 1 and 0 <= v.y <= 1 and v.z > 0 for v in coords))
                for n in SOLES:
                    below = max(below, -p[n].z)
                    if abs(p[n].z) <= 0.01 + EPS:
                        grounded.add(n)
                        anchor = anchors.setdefault(n, p[n].xy.copy())
                        slip = max(slip, (anchor - p[n].xy).length)
                    else:
                        anchors.pop(n, None)
                rows.append(
                    {
                        "frame": f,
                        "A": a,
                        "B": b,
                        "wrench": list(w),
                        "sole_z": [p[n].z for n in SOLES],
                    }
                )
        if rows:
            da = max(v["A"] for v in rows[:52])
            db = max(v["B"] for v in rows[44:])
            dx = points[-1].x - points[0].x
            release = min(rows[0]["B"], rows[-1]["A"])
            checks.update(
                giver=da <= 0.02 + EPS,
                receiver=db <= 0.02 + EPS,
                shared=both == 8,
                release=dx >= 0.6 - EPS and release >= 0.1 - EPS,
                floor=len(grounded) == 4 and below <= 0.01 + EPS and slip <= 0.03 + EPS,
                camera=visible == 96 and offset <= 0.01 + EPS,
            )
            data.update(
                gap_A=da,
                gap_B=db,
                shared_frames=both,
                travel_x=dx,
                release_min=release,
                below=below,
                slip=slip,
                visible=visible,
                offset=offset,
                per_frame=rows,
            )
    if glb.is_file():
        try:
            info = readback(glb, points)
            data["game"] = info
            checks["glb"] = info.get("max_error", float("inf")) <= 0.03 + EPS
            checks["files"] = bool(blend.is_file() and valid_image and info["mesh_count"])
        except (RuntimeError, ValueError, KeyError, TypeError) as exc:
            data["import_error"] = type(exc).__name__
    data["points"] = sum(checks.values())
    data["pass"] = all(checks.values())
    return data


if __name__ == "__main__":
    if (
        not bpy.app.background
        or bpy.data.filepath
        or "--factory-startup" not in sys.argv
        or "--disable-autoexec" not in sys.argv
    ):
        raise RuntimeError("Use a new, empty background process with auto-exec disabled")
    for name in sys.argv[sys.argv.index("--") + 1 :]:
        folder = Path(name).resolve()
        result = assess(folder / "scene")
        (folder / "quality.json").write_text(json.dumps(result, indent=2))
        print("QA", folder.name, {k: v for k, v in result.items() if k != "per_frame"}, flush=True)
