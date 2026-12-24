"""Create the PIP showcase in a new directory from the Studio8 benchmark blend."""

import argparse
import json
import math
import runpy
import sys
from pathlib import Path

import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Euler, Vector

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from blender_studio_mcp.sdk import assembly, clips


def validate(s):
    rig = s.objects["Pilot"]
    o = s.objects["Pip"]
    groups = {}
    for letter in ("L", "R"):
        idx = o.vertex_groups["Foot." + letter].index
        groups[letter] = [v.index for v in o.data.vertices if any(g.group == idx for g in v.groups)]
    minz = 10
    err = drift = 0
    mins = [1, 1]
    maxs = [0, 0]
    for i in range(1, s.frame_end + 1):
        s.frame_set(i)
        body = o.evaluated_get(bpy.context.evaluated_depsgraph_get())
        for p in body.bound_box:
            xy = world_to_camera_view(s, s.camera, body.matrix_world @ Vector(p))
            for j in (0, 1):
                mins[j] = min(mins[j], xy[j])
                maxs[j] = max(maxs[j], xy[j])
        for side in ("L", "R"):
            z = min(body.data.vertices[v].co.z for v in groups[side])
            minz = min(minz, z)
            y = rig.pose.bones["Foot." + side].head.y
            for a, b, target in (
                [(1, 49, 0), (58, 74, -0.44), (90, 163, -1.32)]
                if side == "L"
                else [(1, 58, 0), (74, 90, -0.88), (99, 163, -1.32)]
            ):
                if a <= i <= b:
                    err = max(err, abs(z))
                    drift = max(drift, abs(y - target))
    data = {
        "frames": 163,
        "min_z": minz,
        "contact_error": err,
        "slide": drift,
        "view_min": mins,
        "view_max": maxs,
    }
    print(data)
    assert minz > -0.0001 and err < 0.0001 and drift < 0.0001 and min(mins) > 0 and max(maxs) < 1
    s.frame_set(1)
    return data


def build(out, video):
    if not __debug__ or not bpy.app.background or not bpy.data.filepath:
        raise RuntimeError("Use a new background process on the benchmark export.blend")
    out.mkdir()
    stage = runpy.run_path(str(Path(__file__).with_name("stage.py")))
    s, rig, cam = stage["s"], stage["rig"], stage["cam"]
    act = assembly.sequence(rig, "Showcase", ["Idle", "Walk", "Wave"], transition=8)
    assert tuple(act.frame_range) == (1, 163)
    s.frame_start = 1
    s.frame_end = 163
    s.frame_set(1)
    # Root advance keeps the supporting leg fixed while the opposite one takes a half step.
    bones = rig.pose.bones
    pelvis = bones["Pelvis"]
    rest = pelvis.bone.matrix_local.to_quaternion()
    for i in range(50, 164):
        s.frame_set(i)
        pos = rest @ pelvis.location
        if 50 <= i <= 57 or 91 <= i <= 98:
            entering = i < 58
            v = (i - (49 if entering else 90)) / 9
            blend = v * v * (3 - 2 * v)
            pos.y = -0.22 * blend if entering else -1.10 - 0.22 * blend
            for side, sign in (("L", -1), ("R", 1)):
                y = sign * 0.22 * (blend if entering else 1 - blend)
                z = 0.072 * math.sin(math.pi * v) ** 2 if (side == "L") == entering else 0
                d = 0.64 + pos.z - z
                pitch = math.atan2(y, d)
                bend = math.acos(math.hypot(y, d) / 0.64)
                parent = Euler((0, 0, 0)).to_quaternion()
                for key, a in (("Thigh", pitch - bend), ("Shin", pitch + bend), ("Foot", 0)):
                    b = bones[key + "." + side]
                    q = Euler((a, 0, 0)).to_quaternion()
                    r = b.bone.matrix_local.to_quaternion()
                    local = r.inverted() @ parent.inverted() @ q @ r
                    local.make_compatible(b.rotation_quaternion)
                    b.rotation_quaternion = local
                    clips._key(b, "rotation_quaternion", i)
                    parent = q
        elif i <= 90:
            pos.y -= 0.22
        else:
            pos.y -= 0.44
        pelvis.location = rest.inverted() @ pos
        clips._key(pelvis, "location", i)
    for c in act.layers[0].strips[0].channelbags[0].fcurves:
        for pt in c.keyframe_points:
            pt.interpolation = "LINEAR"
    s.frame_set(1)

    center = Vector((0.05, -0.66, 1.24))
    cam.location = center + Vector((2.2, -6, 1.38))
    cam.rotation_euler = (center - cam.location).to_track_quat("-Z", "Y").to_euler()
    cam.data.ortho_scale = 3.42
    s.render.resolution_x = s.render.resolution_y = 576
    s.cycles.samples = 4
    s.cycles.max_bounces = 4
    for label, n in [("Idle", 1), ("Walk", 58), ("Wave", 99)]:
        s.timeline_markers.new(label, frame=n)
    for a in bpy.context.screen.areas if bpy.context.screen else []:
        if a.type == "VIEW_3D":
            a.spaces.active.overlay.show_overlays = False
            a.spaces.active.region_3d.view_perspective = "CAMERA"
            a.spaces.active.region_3d.view_camera_zoom = 10
            a.spaces.active.shading.color_type = "MATERIAL"
            a.spaces.active.shading.show_cavity = True
    for o in s.objects:
        o.select_set(o == rig)
    bpy.context.view_layer.objects.active = rig
    s.render.filepath = "//Pip-"
    (out / "showcase.json").write_text(json.dumps(validate(s), indent=2))
    assembly.checkpoint(out / "Pip-Showcase.blend")
    if not video:
        return
    s.render.image_settings.media_type = "VIDEO"
    s.render.image_settings.file_format = "FFMPEG"
    s.render.ffmpeg.format = "MPEG4"
    s.render.ffmpeg.codec = "H264"
    s.render.ffmpeg.constant_rate_factor = "HIGH"
    s.render.filepath = str(out / "Pip.mp4")
    bpy.ops.render.render(animation=True)
    clip = bpy.data.movieclips.load(s.render.filepath)
    assert clip.frame_duration == 163
    print("VIDEO", clip.frame_duration, list(clip.size))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("--video", action="store_true")
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1 :])
    build(args.folder.resolve(), args.video)
