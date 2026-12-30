# SPDX-License-Identifier: GPL-3.0-or-later

"""Scale-aware machining, procedural surfaces and studio photography."""

import math
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

import bpy
from mathutils import Vector

from . import assembly, delivery, materials, rendering, validation
from ._common import link, number, obj, object_mode, objects, vec


def _integer(n, lo, hi):
    if type(n) is not int or not lo <= n <= hi:
        raise ValueError(f"Expected integer in [{lo}, {hi}]")
    return n


def ring(
    name,
    radius,
    bore,
    height,
    *,
    location=(0, 0, 0),
    axis="Z",
    pattern="diamond",
    teeth=96,
    rows=8,
    relief=None,
):
    """Closed hollow machined mesh. Outer radius includes relief. Axis X/Y/Z. Patterns diamond, flute or plain. 널링 초점 링 다이얼
    Example: focus = photo.ring('Focus',.03,.024,.012,axis='Y',location=(0,-.04,.04))"""
    object_mode()
    position = vec(location)
    _integer(teeth, 8, 256)
    _integer(rows, 1, 40)
    number(radius, 1e-5)
    number(bore, 1e-6)
    number(height, 1e-6)
    if (
        axis not in ("X", "Y", "Z")
        or pattern not in ("diamond", "flute", "plain")
        or bore >= radius
    ):
        raise ValueError("Check ring axis, pattern and bore")
    pitch = math.tau * radius / teeth
    if relief is None:
        relief = min(pitch * 0.22, height * 0.08, (radius - bore) * 0.33)
    if not 0 < number(relief) < radius - bore:
        raise ValueError("Relief must fit inside the wall")
    depth = 0 if pattern == "plain" else relief
    bevel = min((radius - bore - depth) * 0.22, height * 0.055, pitch * 0.085)
    n = teeth * (6 if pattern != "plain" else 1)
    nz = 6 * rows if pattern == "diamond" else 1
    # Generate the periodic grid in bulk. Avoid Python loops per vertex and per face.
    import numpy as np

    i = np.arange(n)
    h = height / 2
    z = np.r_[-h, np.linspace(-h + bevel, h - bevel, nz + 1), h, h, h - bevel, -h + bevel, -h]
    radii = np.full((len(z), n), radius, dtype=np.float64)
    radii[[0, nz + 2]] = radius - depth - bevel
    radii[[-4, -1]] = bore + bevel
    radii[-3:-1] = bore
    if pattern == "diamond":
        j = np.arange(nz + 1)[:, None]
        radii[1 : nz + 2] -= depth * np.maximum(abs((i + j) % 6 - 3), abs((i - j) % 6 - 3)) / 3
    elif pattern == "flute":
        radii[1 : nz + 2] -= depth * (i % 6 < 2)
    angles = i * (math.tau / n)
    coords = np.stack(
        (radii * np.cos(angles), radii * np.sin(angles), np.broadcast_to(z[:, None], radii.shape)),
        axis=-1,
    )
    if axis == "Y":
        coords = coords[..., [0, 2, 1]]
        coords[..., 2] *= -1
    elif axis == "X":
        coords = coords[..., [2, 1, 0]]
        coords[..., 2] *= -1
    indices = np.arange(radii.size, dtype=np.int32).reshape(radii.shape)
    nxt = np.roll(indices, -1, axis=1)
    faces = np.stack(
        (indices, nxt, np.roll(nxt, -1, axis=0), np.roll(indices, -1, axis=0)), axis=-1
    )
    mesh = bpy.data.meshes.new(name)
    mesh.vertices.add(radii.size)
    mesh.vertices.foreach_set("co", coords.astype(np.float32).ravel())
    mesh.loops.add(faces.size)
    mesh.loops.foreach_set("vertex_index", faces.ravel())
    mesh.polygons.add(radii.size)
    mesh.polygons.foreach_set("loop_start", np.arange(0, faces.size, 4, dtype=np.int32))
    mesh.update(calc_edges=True)
    return link(name, mesh, position)


_FINISHES = {
    "brushed": ("#B6BBC3", 0.27, 1.0),
    "leather": ("#292627", 0.54, 0.0),
    "rubber": ("#282A2E", 0.59, 0.0),
    "glass": ("#C0D8F3", 0.035, 0.0),
    "paint": ("#255052", 0.31, 0.22),
    "ceramic": ("#F4EEE6", 0.22, 0.0),
}


def finish(target, kind, *, color=None, grain=1.0, wear=0.12, axis="X"):
    """Assign a procedural material and return it. brushed/leather/rubber/glass/paint/ceramic. Optional sRGB #RRGGBB, grain size multiplier and wear 0..1. 가죽 금속 유리 코팅 마모
    Example: mat = photo.finish('Top','brushed',wear=.15)"""
    o = obj(target, "MESH")
    if kind not in _FINISHES or axis not in ("X", "Y", "Z"):
        raise ValueError("Unknown finish or grain axis")
    number(grain, 0.1, 10)
    number(wear, 0, 1)
    base, rough, metal = _FINISHES[kind]
    mat = materials.pbr(
        o, base if color is None else color, roughness=rough, metallic=metal, name="Studio " + kind
    )
    tree = mat.node_tree
    shader = materials._shader(mat)

    def node(kind, x, y):
        n = tree.nodes.new("ShaderNode" + kind)
        n.location = (x, y)
        return n

    wire = tree.links.new
    if kind == "glass":
        for key, value in {
            "Transmission Weight": 1,
            "IOR": 1.51,
            "Coat Weight": 0.6,
            "Coat Roughness": 0.047,
            "Thin Film Thickness": 315,
            "Thin Film IOR": 1.38,
        }.items():
            shader.inputs[key].default_value = value
    if kind == "brushed":
        shader.inputs["Anisotropic"].default_value = 0.56
    if kind in ("paint", "ceramic"):
        shader.inputs["Coat Weight"].default_value = 0.45
    coords = node("TexCoord", -1320, 0)
    scale = node("VectorMath", -1100, 100)
    scale.operation = "MULTIPLY"
    span = max(max(o.dimensions), 1e-5)
    size = (
        {"leather": 0.009, "rubber": 0.003, "brushed": 0.002, "glass": 0.004}.get(kind, 0.006)
        * grain
        * span
    )
    scale.inputs[1].default_value = tuple(
        abs(s) * (0.045 if kind == "brushed" and a == axis else 1) / size
        for s, a in zip(o.scale, "XYZ")
    )
    wire(coords.outputs["Object"], scale.inputs[0])
    texture = node("TexVoronoi" if kind == "leather" else "TexNoise", -850, 50)
    texture.inputs["Scale"].default_value = 1
    if kind == "leather":
        texture.feature = "DISTANCE_TO_EDGE"
    if kind in ("leather", "rubber") and wear:
        # Break up regular grain without introducing external texture dependencies.
        warp = node("TexNoise", -1480, -440)
        warp.inputs["Scale"].default_value = 9
        warp.inputs["Detail"].default_value = 3
        wire(coords.outputs["Generated"], warp.inputs["Vector"])
        offset = node("VectorMath", -1240, -440)
        offset.operation = "SCALE"
        offset.inputs["Scale"].default_value = min(wear * 6, 2)
        wire(warp.outputs["Color"], offset.inputs[0])
        bend = node("VectorMath", -1040, -300)
        bend.operation = "ADD"
        wire(scale.outputs[0], bend.inputs[0])
        wire(offset.outputs[0], bend.inputs[1])
        wire(bend.outputs[0], texture.inputs["Vector"])
    else:
        wire(scale.outputs[0], texture.inputs["Vector"])
    fac = texture.outputs["Distance" if kind == "leather" else "Fac"]
    if kind != "glass":
        bump = node("Bump", -350, -190)
        bump.inputs["Distance"].default_value = size * (0.2 if kind == "leather" else 0.032)
        bump.inputs["Strength"].default_value = 0.66 if kind == "leather" else 0.23
        wire(fac, bump.inputs["Height"])
        wire(bump.outputs[0], shader.inputs["Normal"])
    if wear:
        stain = node("TexNoise", -830, 450)
        wire(coords.outputs["Generated"], stain.inputs["Vector"])
        stain.inputs["Scale"].default_value = 12
        mix = node("Math", -590, 440)
        mix.operation = "MULTIPLY"
        wire(stain.outputs["Fac"], mix.inputs[0])
        wire(fac, mix.inputs[1])
        ramp = node("ValToRGB", -380, 420)
        delta = wear * (0.19 if kind == "glass" else 0.55)
        for stop, val in zip(
            ramp.color_ramp.elements, (rough + delta, max(0.025, rough - delta * 0.45))
        ):
            stop.color = (min(1, val),) * 3 + (1,)
        ramp.color_ramp.elements[1].position = 0.5
        wire(mix.outputs[0], ramp.inputs[0])
        wire(ramp.outputs[0], shader.inputs["Roughness"])
    return mat


def _bounds(targets):
    bpy.context.view_layer.update()
    graph = bpy.context.evaluated_depsgraph_get()
    meshes = objects(targets)
    if any(o.type != "MESH" or o.hide_render for o in meshes):
        raise ValueError("Pass visible product meshes only, excluding backdrop")
    points = []
    for item in meshes:
        o = item.evaluated_get(graph)
        if not o.data.vertices:
            raise ValueError(f"Empty mesh {item.name}")
        points.extend(o.matrix_world @ Vector(v) for v in o.bound_box)
    lo, hi = (Vector(tuple(fn(p[i] for p in points) for i in range(3))) for fn in (min, max))
    span = max(hi - lo)
    if span < 1e-5:
        raise ValueError("Need nonzero bounds")
    return points, (lo + hi) / 2, span


def rig(
    targets, *, name="Hero", view=(0.48, -1, 0.37), lens=68, margin=0.06, lights=True, aperture=0
):
    """Add a fitted perspective camera and optional three area lights. Set output aspect first. Exclude floor. View points from subject to eye. Set aperture in f-stops, 0 disables DOF. 제품 촬영 조명
    Example: cam = photo.rig(['Body','Top'],view=(-.5,-1,.35))"""
    direction = Vector(vec(view))
    number(lens, 10, 350)
    number(margin, 0, 0.44)
    number(aperture, 0, 128)
    if direction.length < 1e-5 or type(lights) is not bool:
        raise ValueError("Choose a viewpoint and boolean lights")
    points, center, span = _bounds(targets)
    direction.normalize()
    cam = rendering.camera(name, center + direction * span, center, lens=lens)
    data = cam.data
    sc = bpy.context.scene
    frame = data.view_frame(scene=sc)
    slopes = [max(abs(p[i] / p.z) for p in frame) * (1 - 2 * margin) for i in (0, 1)]
    inv = cam.rotation_euler.to_matrix().transposed()
    local = [inv @ (p - center) for p in points]
    distance = max(p.z + abs(p[i]) / slopes[i] for p in local for i in (0, 1)) + span * 0.001
    cam.location = center + direction * distance
    data.clip_start = max(1e-6, span * 0.001)
    data.clip_end = max(distance + span * 5, 1)
    data.dof.use_dof = bool(aperture)
    if aperture:
        data.dof.focus_distance = distance
        data.dof.aperture_fstop = aperture
    if lights:
        # Preserve apparent source size and illuminance as product scale changes.
        right = inv.transposed() @ Vector((1, 0, 0))
        up = inv.transposed() @ Vector((0, 1, 0))
        for label, x, y, z, w, h, power, color in [
            ("Key", -1.1, 1.45, 1.15, 1.5, 1.85, 89, (1, 0.91, 0.81)),
            ("Fill", 1.45, 0.45, 0.75, 0.38, 1.85, 38, (0.83, 0.91, 1)),
            ("Rim", 0.4, 1.3, -1.2, 1.8, 0.32, 124, (0.78, 0.88, 1)),
        ]:
            pos = center + span * (right * x + up * y + direction * z)
            lamp = rendering.area_light(
                name + " " + label, pos, center, power=power * span**2, size=w * span
            )
            lamp.data.shape = "RECTANGLE"
            lamp.data.size_y = h * span
            lamp.data.color = color
    bpy.context.view_layer.update()
    return cam


def audit(targets, *, margin=0.03):
    """Check active camera bounds and mesh defects. Compact warnings, no scene edits. 시각 검증
    Example: result = photo.audit(['Body','Top'])"""
    from bpy_extras.object_utils import world_to_camera_view

    items = objects(targets)
    number(margin, 0, 0.45)
    scene = bpy.context.scene
    cam = scene.camera
    if not cam or cam.data.type not in ("PERSP", "ORTHO"):
        raise ValueError("Need active perspective or orthographic camera")
    points, _, _ = _bounds(items)
    projected = [world_to_camera_view(scene, cam, p) for p in points]
    edge = min(min(p.x, p.y, 1 - p.x, 1 - p.y) for p in projected)
    mesh = validation.mesh(items)
    faults = {
        k: sum(m[k] for m in mesh["meshes"])
        for k in (
            "non_manifold_edges",
            "loose_vertices",
            "degenerate_faces",
            "inconsistent_winding",
        )
    }
    return {
        "framed": edge >= margin - 1e-6
        and all(cam.data.clip_start <= p.z <= cam.data.clip_end for p in projected),
        "margin": round(edge, 5),
        "triangles": mesh["triangles"],
        **faults,
    }


def _region(roi):
    x, y, w, h = roi
    for v in (x, y, w, h):
        number(v, 0, 1)
    if min(w, h) <= 0 or x + w > 1.000001 or y + h > 1.000001:
        raise ValueError("Normalized xywh rectangle must lie inside the image")
    return x, y, w, h


def _read(path, roi=(0.2, 0.2, 0.6, 0.6)):
    image = bpy.data.images.load(str(path), check_existing=False)
    try:
        import numpy as np

        buf = np.empty(len(image.pixels), dtype=np.float32)
        image.pixels.foreach_get(buf)
        rgba = buf.reshape(-1, 4)[:: max(1, len(buf) // (4 * 32000))]
        visible = rgba[rgba[:, 3] > 0.1]
        luminance = visible[:, 0] * 0.2126 + visible[:, 1] * 0.7152 + visible[:, 2] * 0.0722
        if len(luminance) < 8 or np.ptp(luminance) < 0.00001:
            raise ValueError("Blank or transparent frame")
        k = int(len(luminance) * 0.95)
        x, y, width, height = _region(roi)
        iw, ih = image.size
        region = buf.reshape(ih, iw, 4)[
            int(y * ih) : math.ceil((y + height) * ih), int(x * iw) : math.ceil((x + width) * iw)
        ]
        stride = max(1, math.ceil(math.sqrt(region.size / 65536)))
        sampled = region[::stride, ::stride, :].reshape(-1, 4)
        colors = sampled[sampled[:, 3] > 0.1, :3]
        local = colors @ np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)
        if len(local) >= 8:
            low, med, high = np.percentile(local, [10, 50, 90])
            patch = {
                "dark": round(float(np.mean(local < 0.008)), 5),
                "bright": round(float(np.mean(local > 0.96)), 5),
                "contrast": round(float(high - low), 5),
                "median": round(float(med), 5),
            }
        else:
            patch = None
        return {
            "region": patch,
            "p95": round(float(np.partition(luminance, k)[k]), 6),
            "clipped": round(float(np.mean(luminance > 0.98)), 5),
            "size": list(image.size),
        }
    finally:
        bpy.data.images.remove(image)


@contextmanager
def _settings(s, cam, width, height, samples):
    r = s.render
    settings = [
        (s, "camera", cam),
        (r, "engine", "CYCLES"),
        (r, "resolution_x", width),
        (r, "resolution_y", height),
        (r, "resolution_percentage", 100),
        (r, "filepath", ""),
        (r, "use_file_extension", True),
        (r.image_settings, "media_type", "IMAGE"),
        (r.image_settings, "file_format", "PNG"),
        (s.cycles, "samples", samples),
        (s.cycles, "use_denoising", True),
        (s.view_settings, "exposure", s.view_settings.exposure),
    ]
    old = [(owner, key, getattr(owner, key)) for owner, key, _ in settings]

    try:
        for owner, key, value in settings:
            setattr(owner, key, value)
        yield
    finally:
        for owner, key, value in reversed(old):
            setattr(owner, key, value)


def capture(
    path, *, camera=None, width=960, height=640, samples=24, auto=True, roi=(0.2, 0.2, 0.6, 0.6)
):
    """Render new absolute PNG via Cycles. Optional low-resolution exposure probe. Restore render state and return measured image stats. 자동 노출 실사 렌더
    Example: result = photo.capture('/tmp/hero.png',camera='Hero')"""
    dest = Path(path)
    if (
        not dest.is_absolute()
        or dest.suffix.lower() != ".png"
        or dest.exists()
        or dest.is_symlink()
        or not dest.parent.is_dir()
    ):
        raise ValueError("Provide a new absolute .png path in an existing folder")
    roi = _region(roi)
    if type(auto) is not bool:
        raise ValueError("Use boolean auto")
    _integer(width, 64, 8192)
    _integer(height, 64, 8192)
    _integer(samples, 1, 1024)
    s = bpy.context.scene
    cam = obj(camera if camera is not None else s.camera, "CAMERA")
    r = s.render
    if r.use_multiview or r.use_border:
        raise ValueError("Choose a single full-frame render")

    def render(file):
        r.filepath = str(file)
        if "FINISHED" not in bpy.ops.render.render(write_still=True):
            raise RuntimeError("Render cancelled")
        return _read(file, roi)

    with TemporaryDirectory(dir=dest.parent) as folder:
        temp = Path(folder) / "render.png"
        with _settings(s, cam, width, height, samples):
            probe = None
            if auto:
                r.resolution_percentage = max(1, min(100, 30000 // max(width, height)))
                s.cycles.samples = min(samples, 4)
                probe = render(Path(folder) / "probe.png")
                delta = math.log2(0.64 / max(probe["p95"], 1e-5))
                if probe["clipped"] > 0.02:
                    delta = min(delta, -0.75)
                s.view_settings.exposure += max(-2, min(2, delta)) if abs(delta) > 0.35 else 0
                r.resolution_percentage = 100
                s.cycles.samples = samples
            final = render(temp)
            if final["size"] != [width, height]:
                raise ValueError("Unexpected render dimensions")
            result = {
                "file": dest.name,
                "exposure": s.view_settings.exposure,
                "probe": probe,
                "final": final,
            }
        delivery._publish([(temp, dest)])
        return result


def lens(
    name, radius, sag, *, edge=0.001, location=(0, 0, 0), axis="-Y", segments=128, color="#CDDCF7"
):
    """Closed plano-convex optical element with anti-reflective thin film. Location is the rear plane center. Axis ±X/Y/Z toward apex. 렌즈 곡면 코팅
    Example: glass = photo.lens('Glass',.019,.003,location=(0,-.052,.04))"""
    object_mode()
    center = vec(location)
    number(radius, 1e-5)
    number(sag, 1e-6, radius)
    number(edge, 1e-6)
    _integer(segments, 12, 512)
    materials._color(color)
    if axis not in ("X", "Y", "Z", "-X", "-Y", "-Z", "+X", "+Y", "+Z"):
        raise ValueError("Choose a signed optical axis")
    normal = Vector(tuple(float(axis[-1] == k) for k in "XYZ"))
    if axis.startswith("-"):
        normal.negate()
    rot = Vector((0, 0, 1)).rotation_difference(normal)
    count = max(6, segments // 5)
    curvature = (radius**2 + sag**2) / (2 * sag)
    arc = 2 * math.atan(sag / radius)
    coords = []
    faces = []
    profile = [(radius, 0)]
    for j in range(count, 0, -1):
        angle = j * arc / count
        profile.append(
            (curvature * math.sin(angle), edge + sag - 2 * curvature * math.sin(angle / 2) ** 2)
        )
    for r, z in profile:
        for i in range(segments):
            t = math.tau * i / segments
            coords.append(rot @ Vector((r * math.cos(t), r * math.sin(t), z)))
    apex = len(coords)
    coords.append(normal * (edge + sag))
    faces.append(tuple(reversed(range(segments))))
    for i in range(apex):
        j = i + 1 if (i + 1) % segments else i + 1 - segments
        faces.append((i, j, j + segments, i + segments) if i + segments < apex else (i, j, apex))
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(coords, [], faces)
    mesh.update()
    for poly in mesh.polygons:
        poly.use_smooth = poly.index > segments
    o = link(name, mesh, center)
    finish(o, "glass", color=color, wear=0)
    return o


def stills(path, *, hero="Hero", macro="Macro", width=960, height=640, samples=24, auto=True):
    """Render two existing cameras and save a new absolute .blend with Hero active plus hero.png and macro.png beside it. Output names must be unused. 제품 사진 일괄 저장
    Example: result = photo.stills('/tmp/scene.blend')"""
    dest = Path(path)
    if not dest.is_absolute() or dest.suffix != ".blend" or not dest.parent.is_dir():
        raise ValueError("Choose an absolute .blend path")
    outputs = [dest, dest.with_name("hero.png"), dest.with_name("macro.png")]
    if any(p.exists() or p.is_symlink() for p in outputs):
        raise FileExistsError("Provide unused output names")
    first, second = obj(hero, "CAMERA"), obj(macro, "CAMERA")
    if first == second:
        raise ValueError("Choose two distinct cameras")
    s = bpy.context.scene
    r = s.render
    with TemporaryDirectory(dir=dest.parent) as tmp:
        staged = [Path(tmp) / file.name for file in outputs]
        shots = [
            capture(file, camera=cam, width=width, height=height, samples=samples, auto=auto)
            for file, cam in zip(staged[1:], (first, second), strict=True)
        ]
        with _settings(s, first, width, height, samples):
            s.view_settings.exposure = shots[0]["exposure"]
            r.filepath = "//hero.png"
            assembly.checkpoint(staged[0])
        delivery._publish(zip(staged, outputs, strict=True))
    return {"files": {p.name: p.stat().st_size for p in outputs}, "shots": shots}
