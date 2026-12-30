"""Read original submissions in background Blender, without executing embedded scripts."""

import json
import math
import sys
from pathlib import Path

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from photo import judge as camera
from products.spec import DETAIL, PARTS, TESTS

EPS = 0.003001


def near(val, target):
    return abs(val - target) <= EPS


def numbered(scene, label, count):
    return all(
        (o := scene.objects.get(f"{label}{i:02}"))
        and o.type == "MESH"
        and o.data.vertices
        and not o.hide_render
        for i in range(1, count + 1)
    )


def metal(o):
    return camera.strength(o, "Metallic", 0.5) or any(
        n.type == "BSDF_METALLIC" for n in camera.shaders(o)
    )


def trans(o):
    return camera.strength(o, "Transmission Weight", 0.01) or any(
        n.type == "BSDF_GLASS" for n in camera.shaders(o)
    )


def texture(o):
    return any(
        n.type in ("BUMP", "DISPLACEMENT", "NORMAL_MAP") and any(i.is_linked for i in n.inputs)
        for n in camera.shaders(o)
    )


def inspect(task, path, checks, measure):
    bpy.ops.wm.open_mainfile(filepath=str(path), use_scripts=False, load_ui=False)
    s = bpy.context.scene
    bpy.context.view_layer.update()
    checks["blend"] = True
    graph = bpy.context.evaluated_depsgraph_get()
    meshes = {
        o.name: o.evaluated_get(graph) for o in s.objects if o.type == "MESH" and not o.hide_render
    }
    areas = sum(
        o.type == "LIGHT" and o.data.type == "AREA" and o.data.energy > 0 and not o.hide_render
        for o in s.objects
    )
    mats = {slot.material for o in meshes.values() for slot in o.material_slots if slot.material}
    measure.update(
        meshes=len(meshes),
        materials=len(mats),
        areas=areas,
        triangles=sum(len(o.data.loop_triangles) for o in meshes.values()),
    )
    checks["studio"] = areas >= 2 and len(mats) >= 6
    checks["cycles"] = (
        s.render.engine == "CYCLES" and s.cycles.use_denoising and 1 <= s.cycles.samples <= 24
    )
    cams = [s.objects.get(n) for n in ("Hero", "Macro")]
    checks["cameras"] = (
        all(o and o.type == "CAMERA" and o.data.type == "PERSP" for o in cams)
        and s.camera == cams[0]
    )
    # Exclude studio floors and sweeps. Include separate lugs, feet and tire tread.
    limit = {"watch": 0.32, "headphones": 0.45, "perfume": 0.19, "wheel": 0.89}[task]
    lows = [
        min((o.matrix_world @ v.co).z for v in o.data.vertices)
        for o in meshes.values()
        if o.data.vertices and 0 < max(o.dimensions) < limit
    ]
    if lows:
        measure["floor_mm"] = round(min(lows) * 1000, 3)
        checks["ground"] = near(min(lows), 0)
    pts = {n: camera.geometry(meshes[n]) for n in PARTS[task] if n in meshes}
    checks["parts"] = all(pts.get(n) for n in PARTS[task])
    if not checks["parts"]:
        measure["missing"] = [n for n in PARTS[task] if not pts.get(n)]
        return
    mid = {}
    size = {}
    for n, x in pts.items():
        mid[n], size[n] = camera.bounds(x)
    measure["size_mm"] = {k: [round(v * 1000, 3) for v in val] for k, val in size.items()}
    if all(o and o.type == "CAMERA" and o.data.type == "PERSP" for o in cams):
        full = camera.projection(s, cams[0], (v for p in pts.values() for v in p))
        detail = [camera.projection(s, cam, pts[DETAIL[task]]) for cam in cams]
        if full and all(detail):
            gap = min(full[0], 1 - full[1])
            zoom = (detail[1][1] - detail[1][0]) / max(1e-10, detail[0][1] - detail[0][0])
            measure.update(margin=round(gap, 5), zoom=round(zoom, 3))
            checks["framing"] = gap >= 0.029999 and zoom > 1
    if task == "watch":
        checks["case"] = all(near(v, 0.042) for v in size["Case"][:2]) and metal(meshes["Case"])
        checks["crystal"] = all(near(v, 0.036) for v in size["Crystal"][:2]) and trans(
            meshes["Crystal"]
        )
        checks["strap"] = texture(meshes["Strap"])
        checks["indices"] = numbered(s, "Index", 12)
        center = mid["Gear"]
        radii = [math.hypot(v.x - center.x, v.y - center.y) for v in pts["Gear"]]
        peak = max(radii)
        outer = [r for r in radii if r > 0.7 * peak]
        checks["gear"] = (
            metal(meshes["Gear"]) and len(outer) >= 24 and peak - min(outer) > 0.005 * peak
        )
    elif task == "headphones":
        separation = abs(mid["CupL"].x - mid["CupR"].x)
        measure["separation_mm"] = round(separation * 1000, 3)
        checks["interval"] = near(separation, 0.160)
        checks["height"] = all(near(size[n].z, 0.100) for n in ("CupL", "CupR"))
        checks["pads"] = all(texture(meshes[n]) for n in ("PadL", "PadR"))
        checks["band"] = size["Band"].x >= separation - EPS and mid["Band"].z + size[
            "Band"
        ].z / 2 > max(mid[n].z + size[n].z / 2 for n in ("CupL", "CupR"))
        checks["yoke"] = metal(meshes["Yoke"])
    elif task == "perfume":
        bottle = size["Bottle"]
        checks["bottle"] = near(bottle.x, 0.078) and near(bottle.z, 0.1)
        checks["glass"] = trans(meshes["Bottle"])
        checks["liquid"] = trans(meshes["Liquid"]) and all(
            abs(mid["Liquid"][i] - mid["Bottle"][i]) + size["Liquid"][i] / 2 <= bottle[i] / 2 + EPS
            for i in range(3)
        )
        checks["collar"] = metal(meshes["Collar"])
        checks["stack"] = (
            mid["Cap"].z > mid["Bottle"].z + bottle.z / 2 - EPS
            and abs(mid["Tube"].z - mid["Bottle"].z) <= bottle.z / 2 + EPS
        )
    elif task == "wheel":
        checks["rim"] = metal(meshes["Rim"]) and all(near(size["Rim"][k], 0.49) for k in (0, 2))
        checks["tire"] = all(near(size["Tire"][k], 0.68) for k in (0, 2))
        checks["spokes"] = numbered(s, "Spoke", 10)
        checks["bolts"] = numbered(s, "Bolt", 5)
        checks["disc"] = metal(meshes["Disc"])


def judge(folder):
    task = folder.name.split("-")[0]
    if task == "camera":
        camera.judge(folder)
        return
    checks = dict.fromkeys(
        ("blend", "parts", "ground", "studio", "cameras", "framing", "cycles", *TESTS[task]), False
    )
    data = {"checks": checks, "measurements": {}}
    file = folder / "scene" / "scene.blend"
    if file.is_file() and not file.is_symlink():
        inspect(task, file, checks, data["measurements"])
    (folder / "inspection.json").write_text(json.dumps(data, indent=2), encoding="utf-8")


if __name__ == "__main__":
    for d in sys.argv[sys.argv.index("--") + 1 :]:
        judge(Path(d).resolve())
