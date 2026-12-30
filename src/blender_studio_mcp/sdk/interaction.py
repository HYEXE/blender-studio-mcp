# SPDX-License-Identifier: GPL-3.0-or-later

"""World-space prop contacts and articulated motion for independent characters."""

import base64
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

import bpy
from mathutils import Vector

from . import clips
from ._common import number, obj, object_mode, vec
from .inspection import _time


def _span(first, shared_start, shared_end, last):
    values = (first, shared_start, shared_end, last)
    if (
        any(type(f) != int for f in values)
        or not 0 <= first < shared_start <= shared_end < last <= 1048574
        or last - first >= 1200
    ):
        raise ValueError("Use 0 <= first < shared_start <= shared_end < last, up to 1200 samples")
    return range(first, last + 1)


def _delta(o):
    return (
        (o.delta_location.length > 1e-7)
        or (o.delta_scale - Vector((1, 1, 1))).length > 1e-7
        or any(abs(x) > 1e-7 for x in o.delta_rotation_euler)
        or abs(o.delta_rotation_quaternion.w - 1) > 1e-7
    )


@contextmanager
def _edit(items, rotate=False):
    object_mode()
    if len(set(items)) != len(items):
        raise ValueError("Use distinct targets")
    for o in items:
        if (
            not o.is_editable
            or o.animation_data
            or o.constraints
            or o.rigid_body
            or any(o.lock_location)
            or _delta(o)
            or (o.parent and o.parent_type != "OBJECT")
            or (rotate and (o.parent or any(o.lock_rotation) or o.lock_rotation_w))
        ):
            raise ValueError(
                f"{o.name} needs a fresh, unlocked target without constraints or delta transforms"
            )
    snapshots = [(o, o.rotation_mode, o.matrix_basis.copy()) for o in items]
    try:
        yield
        for o in items:
            ad = o.animation_data
            for curve in ad.action.layers[0].strips[0].channelbag(ad.action_slot).fcurves:
                for key in curve.keyframe_points:
                    key.interpolation = "LINEAR"
        bpy.context.view_layer.update()
    except Exception:
        for o, mode, basis in snapshots:
            action = o.animation_data.action if o.animation_data else None
            o.animation_data_clear()
            if action and not action.users:
                bpy.data.actions.remove(action)
            o.rotation_mode = mode
            o.matrix_basis = basis
        bpy.context.view_layer.update()
        raise


def _key(o, path, f):
    if not o.keyframe_insert(data_path=path, frame=f):
        raise RuntimeError(f"Cannot insert {path} on {o.name}")


def _ease(t):
    t = min(1.0, max(0.0, t))
    return t * t * (3 - 2 * t)


def _targets(giver, receiver, socket_a, socket_b):
    items = [obj(x) for x in (giver, receiver, socket_a, socket_b)]
    if len(set(items)) != 4:
        raise ValueError("Expected four distinct objects")
    return items


def handoff(giver, receiver, socket_a, socket_b, first, shared_start, shared_end, last, *, ease=12):
    """Bake fresh hand roots to two sockets on an already animated prop. Start giver at socket A, finish receiver at B. Free hands ease to their initial local poses. 공구 인계
    Example: result = interaction.handoff('Palm1','Palm2','Handle1','Handle2',1,30,36,70)"""
    frames = _span(first, shared_start, shared_end, last)
    if type(ease) != int or ease < 1:
        raise ValueError("Use positive easing frames")
    a, b, sa, sb = _targets(giver, receiver, socket_a, socket_b)
    if any(t in h.children_recursive for h in (a, b) for t in (a, b, sa, sb)):
        raise ValueError("Hand roots must not drive each other or the prop")
    rest = [o.location.copy() for o in (a, b)]
    samples = []
    with _time() as scene:
        for f in frames:
            scene.frame_set(f)
            row = []
            for i, (hand, socket) in enumerate(((a, sa), (b, sb))):
                target = socket.matrix_world.translation.copy()
                if hand.parent:
                    target = (
                        hand.parent.matrix_world @ hand.matrix_parent_inverse
                    ).inverted() @ target
                factor = (
                    _ease(1 + (shared_end - f) / min(ease, last - shared_end))
                    if i == 0
                    else _ease(1 + (f - shared_start) / min(ease, shared_start - first))
                )
                row.append(rest[i].lerp(target, factor))
            samples.append(row)
        with _edit([a, b]):
            for f, row in zip(frames, samples):
                for hand, position in zip((a, b), row):
                    hand.location = position
                    _key(hand, "location", f)
            report = audit(a, b, sa, sb, first, shared_start, shared_end, last)
            if report["misses"]:
                raise RuntimeError("Unstable contacts. Recheck transforms and dependencies")
        return report


def audit(
    giver,
    receiver,
    socket_a,
    socket_b,
    first,
    shared_start,
    shared_end,
    last,
    *,
    feet=(),
    floor=0.0,
    tolerance=0.005,
):
    """Sample both hand distances, release, floor gaps and planted foot drift from world-space markers. 손 발 검증
    Example: result = interaction.audit('Palm1','Palm2','Handle1','Handle2',1,30,36,70,feet=['Sole'])"""
    frames = _span(first, shared_start, shared_end, last)
    a, b, sa, sb = _targets(giver, receiver, socket_a, socket_b)
    number(tolerance, 1e-7)
    number(floor)
    soles = [obj(x) for x in feet]
    anchors = {}
    gaps = [0.0, 0.0]
    missed = []
    release = []
    below = slip = travel = 0.0
    with _time() as scene:
        for f in frames:
            scene.frame_set(f)
            pa, pb, qa, qb = [x.matrix_world.translation.copy() for x in (a, b, sa, sb)]
            d1, d2 = (pa - qa).length, (pb - qb).length
            if f == first:
                release.append(d2)
                origin = qa + qb
            if f == last:
                release.append(d1)
                travel = ((qa + qb) - origin).length / 2
            active = [d1 if f <= shared_end else 0.0, d2 if f >= shared_start else 0.0]
            gaps = [max(x, y) for x, y in zip(gaps, active)]
            if max(active) > tolerance:
                missed.append(f)
            for sole in soles:
                point = sole.matrix_world.translation
                below = max(below, floor - point.z)
                if abs(point.z - floor) <= tolerance:
                    prior = anchors.setdefault(sole, point.xy.copy())
                    slip = max(slip, (point.xy - prior).length)
                else:
                    anchors.pop(sole, None)
    return {
        "max_gap": gaps,
        "misses": len(missed),
        "first_misses": missed[:8],
        "free_distances": release,
        "travel": travel,
        "below": below,
        "slide": slip,
    }


def reach(upper, lower, shoulder, hand, pole, first, last):
    """Animate two fresh unparented Z-aligned centered meshes at fixed lengths to span shoulder and hand objects. Pole is an XYZ point. 관절 팔꿈치
    Example: result = interaction.reach('Upper','Lower','Shoulder','Hand',(0,1,0),1,80)"""
    if (
        type(first) != int
        or type(last) != int
        or not 0 <= first <= last <= 1048574
        or last - first >= 1200
    ):
        raise ValueError("Use 1..1200 consecutive frames")
    rods = [obj(x, "MESH") for x in (upper, lower)]
    base, goal = obj(shoulder), obj(hand)
    if any(o == x or x in o.children_recursive for o in rods for x in (base, goal)):
        raise ValueError("Use independent endpoints")
    guide = Vector(vec(pole))
    lengths = []
    for o in rods:
        low, high = min(p[2] for p in o.bound_box), max(p[2] for p in o.bound_box)
        if abs(low + high) > 1e-5 or o.scale.z <= 0:
            raise ValueError("Center each rod at its midpoint with positive Z scale")
        lengths.append((high - low) * o.scale.z)
    prev = {}
    with _time() as scene, _edit(rods, rotate=True):
        for f in range(first, last + 1):
            scene.frame_set(f)
            p = base.matrix_world.translation.copy()
            q = goal.matrix_world.translation.copy()
            mid = p + Vector((0, 0, lengths[0]))
            try:
                bend = clips._joint(p, mid, mid + Vector((0, 0, lengths[1])), q, guide)
            except ValueError as exc:
                raise ValueError(f"Frame {f}: {exc}") from exc
            for rod, u, v in zip(rods, (p, bend), (bend, q)):
                rod.rotation_mode = "QUATERNION"
                rod.location = (u + v) / 2
                rot = (v - u).to_track_quat("Z", "Y")
                if rod in prev:
                    rot.make_compatible(prev[rod])
                prev[rod] = rot.copy()
                rod.rotation_quaternion = rot
                for path in ("location", "rotation_quaternion"):
                    _key(rod, path, f)
    return {"lengths": lengths, "frames": last - first + 1}


def _preview_cache():
    # Each SDK call reloads this module. Keep a single bounded cache per open file.
    namespace = bpy.app.driver_namespace
    key = "_studio_preview_v1"
    cache = namespace.get(key)
    if cache is None:
        cache = {}
        namespace[key] = cache

        def invalidate(*_args):
            cache.clear()

        bpy.app.handlers.depsgraph_update_post.append(invalidate)
    return cache


def _preview_key(scene, frame, width, samples, region):
    r = scene.render
    v = scene.view_settings
    cam = scene.camera
    return (
        scene.session_uid,
        bpy.context.view_layer.name,
        cam.session_uid,
        frame,
        width,
        samples,
        region,
        r.resolution_x,
        r.resolution_y,
        r.pixel_aspect_x,
        r.pixel_aspect_y,
        r.engine,
        r.film_transparent,
        scene.cycles.seed,
        scene.cycles.use_denoising,
        v.view_transform,
        v.look,
        v.exposure,
        v.gamma,
        r.use_border,
        r.use_crop_to_border,
        r.border_min_x,
        r.border_min_y,
        r.border_max_x,
        r.border_max_y,
    )


def _preview_bytes(path):
    if path.stat().st_size <= 750000:
        return path.read_bytes()
    # Scale the saved image, not the scene. No second Cycles render.
    image = bpy.data.images.load(str(path), check_existing=False)
    try:
        w, h = image.size
        factor = min(0.95, (340000 / (w * h * 4)) ** 0.5)
        image.scale(max(1, int(w * factor)), max(1, int(h * factor)))
        small = path.with_name("small.png")
        image.filepath_raw = str(small)
        image.file_format = "PNG"
        image.save()
        if small.stat().st_size > 750000:
            raise ValueError("Preview too large. Reduce width")
        return small.read_bytes()
    finally:
        bpy.data.images.remove(image)


def preview(frame, *, width=480, samples=4, region=None, reuse=True):
    """Return one cached preview. Optional normalized lower-left xywh region crops the render. Set reuse=False to refresh. 카메라 미리보기
    Example: result = interaction.preview(24)"""
    from .photo import _region

    if (
        type(frame) != int
        or type(width) != int
        or type(samples) != int
        or type(reuse) != bool
        or not 128 <= width <= 960
        or not 1 <= samples <= 32
    ):
        raise ValueError("Use integer frame, width 128..960 and samples 1..32")
    if region is not None:
        region = _region(region)
    scene = bpy.context.scene
    if not scene.camera:
        raise ValueError("Set the scene camera")
    bpy.context.view_layer.update()
    cache = _preview_cache()
    key = _preview_key(scene, frame, width, samples, region)
    if reuse and key in cache:
        return {"frame": frame, "cached": True, "_studio_png": cache[key]}
    r = scene.render
    saved = [
        (r, x, getattr(r, x))
        for x in (
            "filepath",
            "resolution_percentage",
            "use_file_extension",
            "use_border",
            "use_crop_to_border",
            "border_min_x",
            "border_max_x",
            "border_min_y",
            "border_max_y",
        )
    ]
    saved.extend(
        [
            (scene.cycles, "samples", scene.cycles.samples),
            (r.image_settings, "media_type", r.image_settings.media_type),
            (r.image_settings, "file_format", r.image_settings.file_format),
        ]
    )
    with _time(), TemporaryDirectory() as tmp:
        path = Path(tmp) / "shot.png"
        try:
            if scene.frame_current != frame or scene.frame_subframe:
                scene.frame_set(frame)
            r.image_settings.media_type = "IMAGE"
            r.image_settings.file_format = "PNG"
            r.resolution_percentage = max(1, round(100 * width / r.resolution_x))
            if region:
                x, y, w, h = region
                r.use_border = True
                r.use_crop_to_border = True
                r.border_min_x = r.border_min_y = 0
                r.border_max_x = x + w
                r.border_max_y = y + h
                r.border_min_x = x
                r.border_min_y = y
            r.use_file_extension = True
            r.filepath = str(path)
            scene.cycles.samples = samples
            if "FINISHED" not in bpy.ops.render.render(write_still=True):
                raise ValueError("Preview render cancelled")
            encoded = base64.b64encode(_preview_bytes(path)).decode("ascii")
        finally:
            r.border_min_x = r.border_min_y = 0
            for owner, attr, value in reversed(saved):
                setattr(owner, attr, value)
    bpy.context.view_layer.update()
    cache.clear()
    cache[_preview_key(scene, frame, width, samples, region)] = encoded
    return {"frame": frame, "cached": False, "_studio_png": encoded}


def export_scene(path):
    """Sample the active scene timeline into one GLB clip including animated empties and child meshes. 전체 장면 단일 클립
    Example: result = interaction.export_scene('/tmp/scene.glb')"""
    import os

    dest = Path(path)
    if (
        not dest.is_absolute()
        or dest.suffix.lower() != ".glb"
        or dest.exists()
        or dest.is_symlink()
    ):
        raise ValueError("Choose a new absolute .glb filename")
    object_mode()
    with _time() as scene, TemporaryDirectory(dir=dest.parent) as tmp:
        if not any(o.type == "MESH" for o in scene.objects) or scene.frame_end <= scene.frame_start:
            raise ValueError("Expected mesh objects and a multi-frame timeline")
        staged = Path(tmp) / "take.glb"
        result = bpy.ops.export_scene.gltf(
            filepath=str(staged),
            use_active_scene=True,
            export_format="GLB",
            export_apply=True,
            export_animations=True,
            export_frame_range=True,
            export_force_sampling=True,
            export_animation_mode="SCENE",
            export_anim_scene_split_object=False,
            export_bake_animation=True,
            export_frame_step=1,
        )
        if "FINISHED" not in result or not staged.is_file() or not staged.stat().st_size:
            raise RuntimeError("Scene export failed")
        os.link(staged, dest)
        return {
            "file": dest.name,
            "bytes": dest.stat().st_size,
            "range": [scene.frame_start, scene.frame_end],
        }
