# SPDX-License-Identifier: GPL-3.0-or-later
"""Reusable manufacturing details and a two-view photographic workflow."""

import logging
import math
from pathlib import Path
from tempfile import TemporaryDirectory

import bpy
from mathutils import Matrix, Vector

from . import assembly, delivery, materials, photo
from ._common import number, obj, object_mode, objects, vec


def preflight(names=(), *, sockets=(), collection=None):
    """Check mesh names, Principled socket names and collection membership without edits. API 사전 검사
    Example: result = product.preflight(['Shell'], sockets=['Metallic','Anisotropic'])"""
    if isinstance(names, str) or isinstance(sockets, str):
        raise TypeError("Supply lists of exact names")
    scene = bpy.context.scene
    existing = {o.name: o for o in scene.objects}
    names = list(names)
    sockets = list(sockets)
    if any(not isinstance(k, str) or not k for k in names + sockets):
        raise ValueError("Use nonempty names")
    if collection is not None:
        group = (
            scene.collection
            if scene.collection.name == collection
            else next(
                (c for c in scene.collection.children_recursive if c.name == collection), None
            )
        )
        if group is None:
            raise ValueError("Unknown scene collection")
    available = []
    if sockets:
        probe = bpy.data.materials.new("Studio socket probe")
        try:
            available = [i.name for i in materials._shader(probe).inputs]
        finally:
            bpy.data.materials.remove(probe)
    missing = [k for k in names if k not in existing]
    invalid = [k for k in names if k in existing and existing[k].type != "MESH"]
    unknown = [k for k in sockets if k not in available]
    return {
        "ok": not (missing or invalid or unknown),
        "missing": missing,
        "not_mesh": invalid,
        "unknown_sockets": unknown,
        "available": available if unknown else [],
        "already_linked": [k for k in names if k in group.objects] if collection else [],
    }


def radial(source, count, *, axis="Z", center=(0, 0, 0), prefix=None):
    """Repeat a static mesh around a world axis. Count includes original, kept unchanged. For Index01 use prefix='Index' for Index02 onward. Linked mesh copies. 회전 배열
    Example: parts = product.radial('Tooth01',24,prefix='Tooth')"""
    object_mode()
    o = obj(source, "MESH")
    photo._integer(count, 2, 1024)
    pivot = Vector(vec(center))
    if axis not in ("X", "Y", "Z") or o.constraints or o.animation_data or o.parent:
        raise ValueError("Use X/Y/Z and an unparented static mesh")
    prefix = o.name + "_" if prefix is None else prefix
    names = [f"{prefix}{i:02d}" for i in range(2, count + 1)]
    if not prefix or any(len(n.encode()) > 63 or n in bpy.data.objects for n in names):
        raise ValueError("Choose a new short prefix")
    bpy.context.view_layer.update()
    base = o.matrix_world.copy()
    initial = Matrix.Translation(pivot)
    offset = Matrix.Translation(-pivot) @ base
    created = []
    try:
        for i, name in enumerate(names, 1):
            part = o.copy()
            created.append(part)
            part.name = name
            part.matrix_world = initial @ Matrix.Rotation(math.tau * i / count, 4, axis) @ offset
            bpy.context.collection.objects.link(part)
    except (ValueError, TypeError, RuntimeError):
        for p in created:
            bpy.data.objects.remove(p, do_unlink=True)
        raise
    return [o, *created]


def surface(targets, kind, *, color=None, grain=1, wear=0.12, scratches=0.0, axis="X"):
    """Share one procedural finish across similar meshes. brushed, paint, glass, rubber, ceramic or leather. Scratches 0..1 add fine directional scuffs. 재질 마모
    Example: mat = product.surface(['Case','Lug'],'brushed',scratches=.15)"""
    items = objects(targets)
    number(scratches, 0, 1)
    for item in items:
        obj(item, "MESH")
    first = items[0]
    mat = photo.finish(first, kind, color=color, grain=grain, wear=wear, axis=axis)
    if scratches:
        tree = mat.node_tree
        shader = materials._shader(mat)

        def node(name, x, y):
            n = tree.nodes.new("ShaderNode" + name)
            n.location = x, y
            return n

        wire = tree.links.new
        coord = node("TexCoord", -1460, -720)
        stretch = node("VectorMath", -1210, -720)
        stretch.operation = "MULTIPLY"
        stretch.inputs[1].default_value = tuple(17 if dim == axis else 640 for dim in "XYZ")
        noise = node("TexNoise", -960, -720)
        noise.inputs["Scale"].default_value = 1
        noise.inputs["Detail"].default_value = 1
        ramp = node("ValToRGB", -680, -720)
        low, high = ramp.color_ramp.elements
        low.position = 0.68
        high.position = 0.75
        bump = node("Bump", -370, -690)
        bump.invert = True
        bump.inputs["Strength"].default_value = scratches
        bump.inputs["Distance"].default_value = max(first.dimensions) * 0.00015
        wire(coord.outputs["Generated"], stretch.inputs[0])
        wire(stretch.outputs[0], noise.inputs["Vector"])
        wire(noise.outputs["Fac"], ramp.inputs[0])
        wire(ramp.outputs[0], bump.inputs["Height"])
        if shader.inputs["Normal"].is_linked:
            wire(shader.inputs["Normal"].links[0].from_socket, bump.inputs["Normal"])
        wire(bump.outputs[0], shader.inputs["Normal"])
    for other in items[1:]:
        if not other.material_slots or other.material_slots[0].material != mat:
            materials.assign(other, mat)
    return mat


def stage(
    targets,
    detail,
    *,
    view=(0.48, -1, 0.42),
    close=None,
    margin=0.065,
    lights=True,
    width=960,
    height=640,
):
    """Fit Hero and Macro cameras and optional softboxes. Pass product meshes without floor, then detail meshes. Hero remains active. 촬영 자동 구도
    Example: result = product.stage(['Case','Dial'],['Dial'],view=(.4,-.5,1))"""
    parts, focus = objects(targets), objects(detail)
    if not set(focus) <= set(parts) or any(n in bpy.data.objects for n in ("Hero", "Macro")):
        raise ValueError("Include detail in targets and reserve Hero and Macro names")
    photo._bounds(parts)
    photo._bounds(focus)
    close = view if close is None else close
    if min(Vector(vec(v)).length for v in (view, close)) < 1e-5:
        raise ValueError("Direction must be nonzero")
    number(margin, 0.03, 0.4)
    if type(lights) is not bool:
        raise ValueError("Use a boolean lights setting")
    s = bpy.context.scene
    r = s.render
    r.resolution_x, r.resolution_y = (
        photo._integer(width, 64, 8192),
        photo._integer(height, 64, 8192),
    )
    r.resolution_percentage = 100
    hero = photo.rig(parts, view=view, margin=margin, lights=lights)
    photo.rig(focus, name="Macro", view=close, lens=92, margin=0.035, lights=False)
    s.camera = hero
    return {"hero": hero.name, "macro": "Macro", "subjects": len(parts)}


def _grade(metrics):
    # Local clipping and contrast are proxies, not an OCR or material classifier.
    patch = metrics.get("region")
    loss = 5 * metrics["clipped"] + max(0, 0.18 - metrics["p95"])
    warnings = []
    if metrics["clipped"] > 0.035:
        warnings.append("clipping")
    if metrics["p95"] < 0.095:
        warnings.append("underexposure")
    if patch:
        loss += (
            2 * patch["bright"] + max(0, patch["dark"] - 0.18) + max(0, 0.11 - patch["contrast"])
        )
        if patch["bright"] > 0.04:
            warnings.append("glare")
        if patch["dark"] > 0.35 and patch["median"] < 0.045:
            warnings.append("blocked_shadows")
        if patch["contrast"] < 0.085:
            warnings.append("low_contrast")
    ev = 0
    if "clipping" in warnings or "glare" in warnings:
        ev = -1
    elif "underexposure" in warnings:
        ev = 1.25
    elif "blocked_shadows" in warnings:
        ev = 0.8
    elif "low_contrast" in warnings:
        ev = 0.6 if patch["median"] < 0.25 else -0.6
    return {"loss": round(loss, 6), "warnings": warnings, "adjust_ev": ev}


def review(path, *, roi=(0.2, 0.2, 0.6, 0.6)):
    """Measure saved PNG/JPEG clipping, local shadow and contrast risk. Normalized xywh from lower left. No edits. 눈부심 대비 노출 검사
    Example: result = product.review('/tmp/hero.png',roi=(.3,.4,.35,.25))"""
    source = Path(path)
    if (
        not source.is_absolute()
        or not source.is_file()
        or source.suffix.lower() not in (".png", ".jpg", ".jpeg")
    ):
        raise ValueError("Use an absolute PNG/JPEG path")
    metrics = photo._read(source, photo._region(roi))
    return {"metrics": metrics, **_grade(metrics)}


def _correct(scene, camera, folder, file, shot, width, height, samples, roi):
    """Compare color-managed exports of one linear buffer. Never rerender the scene."""
    initial = best = _grade(shot["final"])
    if not best["adjust_ev"]:
        return file
    buffer = bpy.data.images.get("Render Result")
    if buffer is None:
        raise RuntimeError("No Render Result available for correction")
    original = shot["final"]
    start = shot["exposure"]
    attempts = []
    selected = file
    with photo._settings(scene, camera, width, height, samples):
        for index in range(3):
            delta = best["adjust_ev"]
            if not delta:
                break
            ev = max(start - 3, min(start + 3, shot["exposure"] + delta))
            if abs(ev - shot["exposure"]) < 1e-5:
                break
            scene.view_settings.exposure = ev
            path = folder / f"exposure-{index}-{file.name}"
            buffer.save_render(str(path), scene=scene)
            try:
                candidate = photo._read(path, roi)
            except ValueError as error:
                attempts.append({"exposure": ev, "reason": str(error), "accepted": False})
                break
            if candidate["size"] != original["size"]:
                raise ValueError("Render Result size changed")
            score = _grade(candidate)
            accept = score["loss"] + 1e-5 < best["loss"]
            attempts.append({"exposure": ev, "loss": score["loss"], "accepted": accept})
            if not accept:
                break
            shot["exposure"] = scene.view_settings.exposure
            shot["final"] = candidate
            selected = path
            best = score
    shot["original"] = original
    shot["retry"] = {
        "accepted": selected != file,
        "before": initial,
        "after": best,
        "exports": attempts,
    }
    return selected


def deliver(
    path,
    *,
    hero="Hero",
    macro="Macro",
    width=960,
    height=640,
    samples=24,
    correct=True,
    roi=(0.2, 0.2, 0.6, 0.6),
):
    """Render hero.png and macro.png plus a new absolute .blend. Reuse Cycles data, no preview pass. Check glare, shadows and contrast in normalized xywh ROI. Leave correct=True for automatic exposure from the existing Render Result. No extra ray tracing. 일괄 출력
    Example: result = product.deliver('/tmp/product.blend')"""
    dest = Path(path)
    if (
        type(correct) is not bool
        or not dest.is_absolute()
        or dest.suffix != ".blend"
        or not dest.parent.is_dir()
    ):
        raise ValueError("Choose an absolute .blend path and bool correct")
    outputs = [dest, dest.with_name("hero.png"), dest.with_name("macro.png")]
    if any(p.exists() or p.is_symlink() for p in outputs):
        raise FileExistsError("Choose unused output names")
    cams = [obj(c, "CAMERA") for c in (hero, macro)]
    if cams[0] == cams[1]:
        raise ValueError("Two different cameras required")
    s = bpy.context.scene
    r = s.render
    keep = r.use_persistent_data
    with TemporaryDirectory(dir=dest.parent) as tmp:
        folder = Path(tmp)
        chosen = [folder / dest.name]
        reports = []
        try:
            r.use_persistent_data = True
            for cam, out in zip(cams, outputs[1:], strict=True):
                file = folder / out.name

                def take(p, camera=cam):
                    return photo.capture(
                        p,
                        camera=camera,
                        width=width,
                        height=height,
                        samples=samples,
                        auto=False,
                        roi=roi,
                    )

                shot = take(file)
                if correct:
                    file = _correct(s, cam, folder, file, shot, width, height, samples, roi)
                shot["quality"] = _grade(shot["final"])
                shot["correction_enabled"] = correct
                shot["file"] = out.name
                reports.append(shot)
                chosen.append(file)
        finally:
            r.use_persistent_data = keep
        with photo._settings(s, cams[0], width, height, samples):
            s.view_settings.exposure = reports[0]["exposure"]
            r.filepath = "//hero.png"
            assembly.checkpoint(chosen[0])
        delivery._publish(zip(chosen, outputs, strict=True))
    logging.getLogger("blender_studio_mcp.delivery").info(
        "delivery", extra={"studio_delivery": {"correct": correct, "shots": reports}}
    )
    return {"files": {o.name: o.stat().st_size for o in outputs}, "shots": reports}
