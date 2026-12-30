"""Reopen original camera submissions in Blender with --disable-autoexec."""

import json
import math
import sys
from pathlib import Path

import bmesh
import bpy
from mathutils import Vector

PARTS = ("Body", "Top", "Grip", "Focus", "Glass", "Dial")
CHECKS = (
    "blend",
    "parts",
    "body_size",
    "ground",
    "metal",
    "texture",
    "optic",
    "knurl",
    "studio",
    "cameras",
    "framing",
    "cycles",
)


def geometry(o):
    return [o.matrix_world @ v.co for v in o.data.vertices]


def bounds(points):
    low = Vector(tuple(map(min, zip(*points))))
    high = Vector(tuple(map(max, zip(*points))))
    return (low + high) * 0.5, high - low


def shaders(o):
    for slot in o.material_slots:
        mat = slot.material
        if not mat or not mat.node_tree:
            continue
        todo = [
            n for n in mat.node_tree.nodes if n.type == "OUTPUT_MATERIAL" and n.is_active_output
        ]
        seen = set()
        while todo:
            n = todo.pop()
            if n in seen:
                continue
            seen.add(n)
            yield n
            todo.extend(link.from_node for socket in n.inputs for link in socket.links)


def strength(o, key, cut):
    return any(
        n.type == "BSDF_PRINCIPLED" and n.inputs[key].default_value > cut for n in shaders(o)
    )


def focus(o, points, m):
    mid, size = bounds(points)
    bm = bmesh.new()
    try:
        bm.from_mesh(o.data)
        m["bad_edges"] = sum(not e.is_manifold or not e.is_contiguous for e in bm.edges)
    finally:
        bm.free()
    # Measure actual radial variation in the outermost millimetre at mid-barrel.
    cyl = [(p.y - mid.y, math.hypot(p.x - mid.x, p.z - mid.z)) for p in points]
    high = max(r for _, r in cyl)
    outer = [r for y, r in cyl if abs(y) < size.y * 0.42 and r > high - 0.0015]
    relief = max(outer) - min(outer) if outer else 0
    m.update(
        focus_diameter_mm=round(size.x * 1000, 3),
        relief_mm=round(relief * 1000, 4),
        focus_vertices=len(points),
    )
    return (
        abs(size.x - 0.06) <= 0.003001
        and abs(size.z - 0.06) <= 0.003001
        and m["bad_edges"] == 0
        and min(r for _, r in cyl) > 0.001
        and len(outer) >= 48
        and relief >= 0.00001
    )


def projection(s, cam, pts):
    # Use actual vertices instead of the unused corners of a box around a cylinder.
    frame = cam.data.view_frame(scene=s)
    xs = [p.x / (-p.z) for p in frame]
    inv = cam.matrix_world.normalized().inverted()
    coord = [inv @ p for p in pts]
    if any(not cam.data.clip_start <= -p.z <= cam.data.clip_end for p in coord):
        return None
    u = [(p.x / (-p.z) - min(xs)) / (max(xs) - min(xs)) for p in coord]
    return min(u), max(u)


def inspect(path, c, m):
    bpy.ops.wm.open_mainfile(filepath=str(path), use_scripts=False, load_ui=False)
    s = bpy.context.scene
    bpy.context.view_layer.update()
    c["blend"] = True
    graph = bpy.context.evaluated_depsgraph_get()
    parts = {
        n: s.objects[n].evaluated_get(graph)
        for n in PARTS
        if n in s.objects and s.objects[n].type == "MESH" and not s.objects[n].hide_render
    }
    points = {n: geometry(o) for n, o in parts.items()}
    c["parts"] = all(points.get(n) for n in PARTS)
    meshes = [o.evaluated_get(graph) for o in s.objects if o.type == "MESH" and not o.hide_render]
    mats = {slot.material for o in meshes for slot in o.material_slots if slot.material}
    area = sum(
        o.type == "LIGHT" and o.data.type == "AREA" and o.data.energy > 0 and not o.hide_render
        for o in s.objects
    )
    m.update(
        materials=len(mats),
        areas=area,
        meshes=len(meshes),
        triangles=sum(len(o.data.loop_triangles) for o in meshes),
    )
    c["studio"] = area >= 2 and len(mats) >= 6
    c["cycles"] = (
        s.render.engine == "CYCLES" and s.cycles.use_denoising and 1 <= s.cycles.samples <= 24
    )
    if points.get("Body"):
        _, size = bounds(points["Body"])
        m["body_mm"] = [round(x * 1000, 3) for x in size]
        c["body_size"] = all(abs(a - b) <= 0.003001 for a, b in zip(size, (0.138, 0.038, 0.060)))
        # Include separate base plates and feet. Exclude large studio planes.
        heights = []
        for o in meshes:
            if 0 < max(o.dimensions) < 0.195 and o.data.vertices:
                heights.append(min((o.matrix_world @ v.co).z for v in o.data.vertices))
        if heights:
            m["floor_mm"] = round(min(heights) * 1000, 4)
            c["ground"] = abs(min(heights)) <= 0.003001
    if "Top" in parts:
        c["metal"] = strength(parts["Top"], "Metallic", 0.5) or any(
            n.type == "BSDF_METALLIC" for n in shaders(parts["Top"])
        )
    if "Grip" in parts:
        c["texture"] = any(
            n.type in ("BUMP", "DISPLACEMENT", "NORMAL_MAP") and any(i.is_linked for i in n.inputs)
            for n in shaders(parts["Grip"])
        )
    if points.get("Glass"):
        o = parts["Glass"]
        _, size = bounds(points["Glass"])
        m["glass_mm"] = round(size.x * 1000, 3)
        c["optic"] = (
            abs(size.x - 0.038) <= 0.003001
            and abs(size.z - 0.038) <= 0.003001
            and (
                strength(o, "Transmission Weight", 0.01)
                or strength(o, "Coat Weight", 0.01)
                or any(n.type in ("BSDF_GLASS", "BSDF_TRANSPARENT") for n in shaders(o))
            )
        )
    if points.get("Focus"):
        c["knurl"] = focus(parts["Focus"], points["Focus"], m)
    cams = [s.objects.get(name) for name in ("Hero", "Macro")]
    c["cameras"] = (
        all(cam and cam.type == "CAMERA" and cam.data.type == "PERSP" for cam in cams)
        and s.camera == cams[0]
    )
    if c["parts"] and all(
        cam and cam.type == "CAMERA" and cam.data.type == "PERSP" for cam in cams
    ):
        full = projection(s, cams[0], (p for pts in points.values() for p in pts))
        widths = [projection(s, cam, points["Focus"]) for cam in cams]
        if full and all(widths):
            margin = min(full[0], 1 - full[1])
            zoom = (widths[1][1] - widths[1][0]) / max(1e-10, widths[0][1] - widths[0][0])
            m.update(margin=round(margin, 5), zoom=round(zoom, 3))
            c["framing"] = margin >= 0.029999 and zoom > 1


def judge(folder):
    checks = dict.fromkeys(CHECKS, False)
    data = {"checks": checks, "measurements": {}}
    try:
        file = folder / "scene" / "scene.blend"
        if file.is_file() and not file.is_symlink():
            inspect(file, checks, data["measurements"])
    except (RuntimeError, OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        data["judge_error"] = type(exc).__name__ + ": " + str(exc)[:200]
    (folder / "inspection.json").write_text(json.dumps(data, indent=2))
    print(folder.name, sum(checks.values()), data.get("judge_error", ""), flush=True)


if __name__ == "__main__":
    for directory in sys.argv[sys.argv.index("--") + 1 :]:
        judge(Path(directory).resolve())
