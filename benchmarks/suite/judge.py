"""Read-only score of submitted files. Only run inside a disposable factory Blender."""

import json
import math
import re
import sys
from itertools import pairwise
from pathlib import Path

import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector

EPS = 1e-5
T = 0.02 + EPS
PROBES = {
    "architecture": ["Door_L", "Door_R"],
    "product": ["BarStart", "BarTip"],
    "environment": ["Boat"],
}
MESHES = {
    "architecture": ["Slab", "Roof", "Door_L", "Door_R", *[f"Column_{i}" for i in range(1, 5)]],
    "product": ["Base", "LampBar"],
    "environment": ["River", "Bank_L", "Bank_R", "Bridge", "Boat"],
}
CHECKS = {
    "architecture": ["slab", "roof", "columns", "dimensions", "slide"],
    "product": ["base", "hinge", "bar", "anchor", "lift"],
    "environment": ["water", "banks", "bridge", "hull", "travel"],
}
EXTRA = {"product": ["Hinge", "BarStart", "BarTip"]}


def near(a, b):
    return abs(a - b) <= T


def bounds(o):
    pts = [o.matrix_world @ Vector(p) for p in o.bound_box]
    lo = Vector(tuple(map(min, zip(*pts))))
    hi = Vector(tuple(map(max, zip(*pts))))
    return lo, hi, hi - lo


def increasing(seq):
    return all(b >= a - T for a, b in pairwise(seq))


def architecture(s, checks, rows, metrics):
    o = s.objects
    low, high, dims = bounds(o["Slab"])
    checks["slab"] = near(low.z, 0) and all(near(v, w) for v, w in zip(dims, (8, 5, 0.3)))
    a, b, _ = bounds(o["Roof"])
    checks["roof"] = (
        3.5 - T <= b.z <= 4.5 + T
        and a.x <= low.x + T
        and a.y <= low.y + T
        and b.x >= high.x - T
        and b.y >= high.y - T
    )
    corners = set()
    for i in range(1, 5):
        p, q, _ = bounds(o[f"Column_{i}"])
        center = (p + q - low - high) / 2
        if near(p.z, high.z) and near(q.z, a.z) and abs(center.x) > 2 and abs(center.y) > 1.25:
            corners.add((center.x > 0, center.y > 0))
    checks["columns"] = len(corners) == 4
    left = [r[0][0] for r in rows]
    right = [r[1][0] for r in rows]
    checks["dimensions"] = near(right[0] - left[0], 1.2) and all(
        near(bounds(o[k])[2].x, 1.2)
        and near(bounds(o[k])[2].z, 2.4)
        and near(bounds(o[k])[0].z, 0.3)
        for k in PROBES["architecture"]
    )
    gaps = [b - a - 1.2 for a, b in zip(left, right)]
    checks["slide"] = (
        left[0] - left[-1] >= 1.2 - T
        and right[-1] - right[0] >= 1.2 - T
        and increasing(gaps)
        and min(gaps) >= -T
        and all(near(r[0][2], 1.5) and near(r[1][2], 1.5) for r in rows)
    )
    metrics.update(corners=len(corners), open_width=gaps[-1], min_clearance=min(gaps))


def product(s, checks, rows, metrics):
    low, _, dims = bounds(s.objects["Base"])
    checks["base"] = near(low.z, 0) and all(near(v, w) for v, w in zip(dims, (1.2, 0.8, 0.12)))
    pos = Vector((-0.43, 0, 0.24))
    checks["hinge"] = max((r[2] - pos).length for r in rows) <= T
    width = sorted(s.objects["LampBar"].dimensions)
    length_error = max(abs((r[0] - r[1]).length - 1) for r in rows)
    center_error = max(((r[0] + r[1]) * 0.5 - r[3]).length for r in rows)
    checks["bar"] = (
        near(width[2], 1)
        and 0.15 - T <= width[1] <= 0.26 + T
        and 0.04 - T <= width[0] <= 0.12 + T
        and max(length_error, center_error) <= T
    )
    anchor = max((r[0] - r[2]).length for r in rows)
    checks["anchor"] = anchor <= T
    heights = [r[1].z for r in rows]
    checks["lift"] = (
        heights[-1] >= 1.14 - T
        and increasing(heights)
        and (rows[0][1] - rows[0][0] - Vector((1, 0, 0))).length <= T
    )
    metrics.update(
        anchor_error=anchor,
        length_error=length_error,
        center_error=center_error,
        tip_height=heights[-1],
    )


def environment(s, checks, rows, metrics):
    o = s.objects
    a, b, d = bounds(o["River"])
    checks["water"] = near(d.x, 3) and d.y >= 8 - T and near(b.z, 0) and near((a.x + b.x) * 0.5, 0)
    trees = [x.matrix_world.translation.x for x in o if re.fullmatch(r"Tree_\d+", x.name)]
    counts = [sum(x < -1.5 + T for x in trees), sum(x > 1.5 - T for x in trees)]
    checks["banks"] = (
        min(counts) >= 6
        and o["Bank_L"].matrix_world.translation.x < 0 < o["Bank_R"].matrix_world.translation.x
    )
    a, b, d = bounds(o["Bridge"])
    checks["bridge"] = (
        a.x <= -1.7 + T
        and b.x >= 1.7 - T
        and a.y <= T
        and b.y >= -T
        and 0.75 - T <= a.z <= 1.35 + T
    )
    checks["hull"] = all(
        0.15 - T <= r[1].z <= 0.45 + T
        and 0.4 - T <= r[1].x <= 0.9 + T
        and r[2].z <= T
        and r[3].z >= -T
        for r in rows
    )
    y = [r[0].y for r in rows]
    clearance = (
        min(a.z - r[3].z for r in rows if a.y - T <= r[0].y <= b.y + T)
        if any(a.y - T <= k <= b.y + T for k in y)
        else -1
    )
    checks["travel"] = (
        near(y[0], -2.7)
        and near(y[-1], 2.7)
        and increasing(y)
        and max(abs(r[0].x) for r in rows) <= T
        and y[23] <= T
        and y[24] >= -T
        and clearance > 0
    )
    metrics.update(trees=counts, clearance=clearance, distance=y[-1] - y[0])


def readback(path, keys, rows):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    s = bpy.context.scene
    s.render.fps = 24
    bpy.ops.import_scene.gltf(filepath=str(path))
    clips = bpy.data.actions
    info = {"meshes": sum(o.type == "MESH" for o in s.objects), "animations": len(clips)}
    if not info["meshes"] or not clips or not rows or any(k not in s.objects for k in keys):
        return info
    first = min(c.frame_range[0] for c in clips)
    errors = []
    for i, row in enumerate(rows):
        s.frame_set(round(first) + i)
        errors.extend(
            (s.objects[n].matrix_world.translation - row[j]).length for j, n in enumerate(keys)
        )
    if all(math.isfinite(x) for x in errors):
        info["max_error"] = max(errors)
    return info


def assess(source, domain):
    file = source / "scene.blend"
    png = source / "preview.png"
    glb = source / "scene.glb"
    keys = PROBES[domain]
    checks = dict.fromkeys(
        ["files", "markers", "timeline", "camera", "glb", *CHECKS[domain]], False
    )
    metrics = {"checks": checks}
    rows = []
    image = False
    if png.is_file() and png.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n":
        im = bpy.data.images.load(str(png))
        metrics["preview"] = list(im.size)
        image = im.size[0] >= 960 and im.size[1] >= 540
    if file.is_file():
        bpy.ops.wm.open_mainfile(filepath=str(file), use_scripts=False)
        s = bpy.context.scene
        r = s.render
        o = s.objects
        s.frame_set(1)
        materials = {
            slot.material
            for x in o
            if x.type == "MESH"
            for slot in x.material_slots
            if slot.material
        }
        missing = [k for k in MESHES[domain] if not o.get(k) or o[k].type != "MESH"] + [
            k for k in EXTRA.get(domain, []) if k not in o
        ]
        metrics.update(
            objects=len(o),
            meshes=sum(x.type == "MESH" for x in o),
            materials=len(materials),
            missing=missing,
        )
        checks["markers"] = not missing
        checks["timeline"] = bool(
            s.camera
            and len(materials) >= 4
            and s.frame_start == 1
            and s.frame_end == 48
            and near(r.fps / r.fps_base, 24)
            and abs(
                r.resolution_x * r.pixel_aspect_x / (r.resolution_y * r.pixel_aspect_y) - 16 / 9
            )
            < 0.002
        )
        if all(n in o for n in keys):
            visible = 0
            for frame in range(1, 49):
                s.frame_set(frame)
                points = [o[k].matrix_world.translation.copy() for k in keys]
                if s.camera:
                    coords = [world_to_camera_view(s, s.camera, p) for p in points]
                    visible += int(all(0 <= v.x <= 1 and 0 <= v.y <= 1 and v.z > 0 for v in coords))
                if not missing and domain == "product":
                    points.extend(
                        [
                            o["Hinge"].matrix_world.translation.copy(),
                            o["LampBar"].matrix_world.translation.copy(),
                        ]
                    )
                if not missing and domain == "environment":
                    a, b, d = bounds(o["Boat"])
                    points.extend([d, a, b])
                rows.append(points)
            checks["camera"] = visible == 48
            metrics["visible"] = visible
            metrics["per_frame"] = [
                {"frame": i + 1, "positions": [list(x) for x in row[: len(keys)]]}
                for i, row in enumerate(rows)
            ]
            s.frame_set(1)
            if not missing:
                {"architecture": architecture, "product": product, "environment": environment}[
                    domain
                ](s, checks, rows, metrics)
    if glb.is_file():
        try:
            info = readback(glb, keys, rows)
            metrics["game"] = info
            checks["glb"] = info.get("max_error", float("inf")) <= 0.03 + EPS
            checks["files"] = bool(file.is_file() and image and info["meshes"])
        except (RuntimeError, ValueError, KeyError, TypeError) as exc:
            metrics["import_error"] = type(exc).__name__
    metrics.update(points=sum(checks.values()), **{"pass": all(checks.values())})
    return metrics


if __name__ == "__main__":
    if (
        not bpy.app.background
        or bpy.data.filepath
        or not {"--factory-startup", "--disable-autoexec"}.issubset(sys.argv)
    ):
        raise RuntimeError("Use a disposable factory process")
    for arg in sys.argv[sys.argv.index("--") + 1 :]:
        root = Path(arg).resolve()
        result = assess(root / "scene", root.name.split("-")[0])
        (root / "quality.json").write_text(json.dumps(result, indent=2))
        print("QA", root.name, result["checks"], flush=True)
