# SPDX-License-Identifier: GPL-3.0-or-later

"""Camera review and verified delivery for local animated scenes."""

import json
import os
import subprocess
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector

from . import assembly, interaction
from ._common import number, objects
from .inspection import _frames, _time


def visibility(targets, frames, *, margin=0.025):
    """Check projected bounds, framing and lines of sight to mesh centers or empty markers. 가림 카메라 구도
    Example: result = delivery.visibility(['Head','Prop'],[1,12,24])"""
    items = objects(targets)
    frames = _frames(list(frames))
    number(margin, 0, 0.45)
    if len(items) * len(frames) > 4096:
        raise ValueError("Split review into smaller batches")
    issues = []
    with _time() as scene:
        for f in frames:
            scene.frame_set(f)
            camera = scene.camera
            if not camera or camera.data.type not in {"PERSP", "ORTHO"}:
                raise ValueError("Use an active perspective or orthographic camera")
            graph = bpy.context.evaluated_depsgraph_get()
            for o in items:
                evaluated = o.evaluated_get(graph)
                points = (
                    [evaluated.matrix_world @ Vector(v) for v in evaluated.bound_box]
                    if o.type == "MESH"
                    else [evaluated.matrix_world.translation]
                )
                projected = [world_to_camera_view(scene, camera, v) for v in points]
                clipped = any(
                    p.z < camera.data.clip_start
                    or p.z > camera.data.clip_end
                    or not margin <= p.x <= 1 - margin
                    or not margin <= p.y <= 1 - margin
                    for p in projected
                )
                center = sum(points, Vector()) / len(points)
                eye = camera.matrix_world.translation
                if camera.data.type == "ORTHO":
                    axis = camera.matrix_world.to_quaternion() @ Vector((0, 0, -1))
                    eye = center - axis * (center - eye).dot(axis)
                delta = center - eye
                hit = None
                if delta.length > 1e-5:
                    hit = scene.ray_cast(
                        graph, eye, delta.normalized(), distance=delta.length - 1e-5
                    )[4]
                blocker = (
                    hit.name
                    if hit and hit != o and not hit.hide_render and hit not in o.children_recursive
                    else None
                )
                if clipped or blocker or o.hide_render:
                    issues.append(
                        {
                            "frame": f,
                            "name": o.name,
                            "clipped": clipped,
                            "blocker": blocker,
                            "hidden": o.hide_render,
                        }
                    )
    return {"samples": len(items) * len(frames), "flagged": len(issues), "issues": issues[:32]}


def _material_key(m):
    if not m or m.library or m.animation_data or m.keys() or not m.node_tree:
        return None
    tree = m.node_tree
    if tree.animation_data or len(tree.nodes) != 2 or len(tree.links) != 1:
        return None
    link = tree.links[0]
    node = link.from_node
    if (
        node.type != "BSDF_PRINCIPLED"
        or node.mute
        or link.to_node.type != "OUTPUT_MATERIAL"
        or link.to_socket.name != "Surface"
        or link.to_node.mute
    ):
        return None

    def value(x):
        return x if isinstance(x, (str, int, float)) else tuple(x)

    return (
        node.distribution,
        node.subsurface_method,
        tuple(m.diffuse_color),
        m.use_backface_culling,
        m.surface_render_method,
        tuple(
            (i.identifier, value(i.default_value))
            for i in node.inputs
            if hasattr(i, "default_value")
        ),
    )


def _mesh_key(mesh):
    uv_names = set(mesh.uv_layers.keys())
    if (
        mesh.library
        or mesh.animation_data
        or mesh.shape_keys
        or mesh.has_custom_normals
        or mesh.keys()
        or not mesh.polygons
        or len(mesh.vertices) > 16384
        or len(mesh.materials) != 1
        or any(
            a.name
            not in {
                "position",
                ".edge_verts",
                ".corner_vert",
                ".corner_edge",
                "sharp_face",
                "sharp_edge",
                "material_index",
                ".select_vert",
                ".select_edge",
                ".select_poly",
                ".uv_select_face",
                ".uv_select_edge",
                ".uv_select_vert",
                *uv_names,
            }
            for a in mesh.attributes
        )
    ):
        return None
    return (
        tuple(
            (u.name, u.active_render, tuple(tuple(p.vector) for p in u.uv)) for u in mesh.uv_layers
        ),
        tuple(tuple(v.co) for v in mesh.vertices),
        tuple((tuple(p.vertices), p.use_smooth) for p in mesh.polygons),
        tuple((tuple(e.vertices), e.use_edge_sharp) for e in mesh.edges),
    )


@contextmanager
def _sharing(items, enabled, *, dry=False):
    changes = []
    mats = {}
    meshes = {}
    report = {"shared_materials": 0, "shared_meshes": 0}
    try:
        for o in items if enabled else ():
            if (
                o.type != "MESH"
                or not o.is_editable
                or o.library
                or o.modifiers
                or o.vertex_groups
                or o.particle_systems
                or o.data.users != 1
                or len(o.material_slots) != 1
                or o.material_slots[0].link != "DATA"
            ):
                continue
            data = o.data
            if data.library or data.animation_data or data.shape_keys:
                continue
            mat = data.materials[0]
            k = _material_key(mat)
            if k is None:
                continue
            shared = mats.setdefault(k, mat)
            if not dry:
                changes.append((o, data, mat))
            if mat != shared:
                if not dry:
                    data.materials[0] = shared
                report["shared_materials"] += 1
            geom = _mesh_key(data)
            if geom is not None:
                template = meshes.setdefault((geom, shared), data)
                if template != data:
                    if not dry:
                        o.data = template
                    report["shared_meshes"] += 1
        if changes:
            bpy.context.view_layer.update()
        yield report
    finally:
        for o, data, mat in reversed(changes):
            if o.data != data:
                o.data = data
            if data.materials[0] != mat:
                data.materials[0] = mat
        if changes:
            bpy.context.view_layer.update()


def duplicates(targets):
    """Count reusable materials and identical unmodified plain meshes. Dry run. 최적화 중복 재질
    Example: result = delivery.duplicates(['Bolt1','Bolt2'])"""
    items = objects(targets)
    with _sharing(items, True, dry=True) as report:
        return dict(report)


def _check(scene, folder, markers, tolerance):
    items = objects(markers)
    number(tolerance, 0, 1)
    frames = range(scene.frame_start, scene.frame_end + 1)
    if not 2 <= len(frames) <= 2400 or len(items) > 128:
        raise ValueError("Use 2..2400 frames and 1..128 markers")
    cfg = {
        "fps": scene.render.fps,
        "base": scene.render.fps_base,
        "names": [o.name for o in items],
        "positions": [],
    }
    for f in frames:
        scene.frame_set(f)
        cfg["positions"].append([list(o.matrix_world.translation) for o in items])
    (folder / "checks.json").write_text(json.dumps(cfg, allow_nan=False), encoding="utf-8")
    worker = Path(__file__).with_name("_readback.py")
    try:
        status = subprocess.run(
            [
                bpy.app.binary_path,
                "--background",
                "--factory-startup",
                "--disable-autoexec",
                "--python-exit-code",
                "1",
                "--python",
                str(worker),
                "--",
                str(folder),
            ],
            cwd=folder,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=120,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("GLB readback timed out") from exc
    if status.returncode or not (folder / "result.json").is_file():
        raise RuntimeError(f"Blender readback process failed ({status.returncode})")
    result = json.loads((folder / "result.json").read_text(encoding="utf-8"))
    if "error" in result:
        raise ValueError(result["error"])
    if result["max_error"] > tolerance:
        raise ValueError(f"GLB marker drift {result['max_error']:.6g} exceeds {tolerance}")
    return result


def _publish(pairs):
    created = []
    try:
        for src, dest in pairs:
            os.link(src, dest)
            created.append((src, dest))
    except OSError:
        for src, dest in reversed(created):
            if not dest.is_symlink() and dest.exists() and src.samefile(dest):
                dest.unlink()
        raise


def bundle(
    path, markers, *, frame=None, preview_name="preview.png", optimize=True, tolerance=0.001
):
    """Create new sibling .blend, camera PNG and single-clip .glb. Verify marker object origins every frame in fresh Blender. Absolute .blend path. 저장 검증 내보내기
    Example: result = delivery.bundle('/tmp/demo.blend',['Actor','Prop'],frame=20)"""
    dest = Path(path)
    if (
        not dest.is_absolute()
        or dest.suffix != ".blend"
        or not isinstance(preview_name, str)
        or Path(preview_name).name != preview_name
        or not preview_name.endswith(".png")
        or type(optimize) != bool
    ):
        raise ValueError("Use an absolute .blend path, a PNG basename and bool optimize")
    outputs = [dest, dest.with_suffix(".glb"), dest.with_name(preview_name)]
    if any(p.exists() or p.is_symlink() for p in outputs):
        raise FileExistsError("Use three new filenames")
    with _time() as scene, TemporaryDirectory(dir=dest.parent) as tmp:
        frame = scene.frame_current if frame is None else frame
        if (
            not scene.camera
            or type(frame) != int
            or not scene.frame_start <= frame <= scene.frame_end
        ):
            raise ValueError("Set a camera and use a frame inside the scene range")
        folder = Path(tmp)
        blend, glb, png = folder / "copy.blend", folder / "take.glb", folder / "shot.png"
        scene.frame_set(frame)
        with _sharing(list(scene.objects), optimize) as reuse:
            interaction.export_scene(glb)
        verified = _check(scene, folder, markers, tolerance)
        scene.frame_set(frame)
        r = scene.render
        saved = (
            r.filepath,
            r.image_settings.media_type,
            r.image_settings.file_format,
            r.use_file_extension,
        )
        try:
            r.image_settings.media_type = "IMAGE"
            r.image_settings.file_format = "PNG"
            r.filepath = str(png)
            r.use_file_extension = True
            if "FINISHED" not in bpy.ops.render.render(write_still=True) or not png.is_file():
                raise RuntimeError("PNG render failed")
        finally:
            (
                r.filepath,
                r.image_settings.media_type,
                r.image_settings.file_format,
                r.use_file_extension,
            ) = saved
        assembly.checkpoint(blend)
        _publish(zip((blend, glb, png), outputs, strict=True))
        return {
            "files": {p.name: p.stat().st_size for p in outputs},
            "check": verified,
            "optimization": reuse,
        }
