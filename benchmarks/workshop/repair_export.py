"""Re-export from originals after scoring. Never modify the measured scene or GLB."""

import json
import sys
from pathlib import Path

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from blender_studio_mcp.sdk import interaction

NAMES = (
    "Wrench",
    "Socket_A",
    "Socket_B",
    "Grip_A",
    "Grip_B",
    "Sole_A_L",
    "Sole_A_R",
    "Sole_B_L",
    "Sole_B_R",
)


def sample():
    scene = bpy.context.scene
    row = []
    for frame in range(1, 97):
        scene.frame_set(frame)
        row.append({n: scene.objects[n].matrix_world.translation.copy() for n in NAMES})
    return row


def error(reference):
    points = sample()
    return {
        name: max((a[name] - b[name]).length for a, b in zip(reference, points)) for name in NAMES
    }


def check(folder):
    scene = folder / "scene"
    dest = folder / "post"
    dest.mkdir()
    bpy.ops.wm.open_mainfile(filepath=str(scene / "workshop.blend"), use_scripts=False)
    reference = sample()
    single = dest / "single.glb"
    info = {"export": interaction.export_scene(single)}
    for path in (scene / "workshop.glb", single):
        bpy.ops.wm.read_factory_settings(use_empty=True)
        bpy.context.scene.render.fps = 24
        bpy.ops.import_scene.gltf(filepath=str(path))
        clips = len(bpy.data.actions)
        tracks = [
            t
            for item in bpy.context.scene.objects
            if item.animation_data
            for t in item.animation_data.nla_tracks
        ]
        muted = sum(t.mute for t in tracks)
        before = error(reference)
        for track in tracks:
            track.mute = False
        after = error(reference)
        for item in bpy.context.scene.objects:
            ad = item.animation_data
            if ad and len(ad.nla_tracks) == 1 and len(ad.nla_tracks[0].strips) == 1:
                track = ad.nla_tracks[0]
                strip = track.strips[0]
                track.mute = True
                ad.action = strip.action
                ad.action_slot = strip.action_slot
        active = error(reference)
        info[path.name] = {
            "actions": clips,
            "tracks": len(tracks),
            "muted": muted,
            "default_error": before,
            "enabled_error": after,
            "active_action_error": active,
        }
    info["verified"] = (
        info["single.glb"]["actions"] == 1
        and max(info["single.glb"]["default_error"].values()) <= 0.0001
    )
    (dest / "readback.json").write_text(json.dumps(info, indent=2))
    print(
        "VERIFY",
        folder.name,
        info["verified"],
        info["workshop.glb"]["muted"],
        max(info["workshop.glb"]["enabled_error"].values()),
        max(info["single.glb"]["default_error"].values()),
        flush=True,
    )


if __name__ == "__main__":
    if (
        not bpy.app.background
        or bpy.data.filepath
        or not {"--disable-autoexec", "--factory-startup"}.issubset(sys.argv)
    ):
        raise RuntimeError("Use an empty factory process")
    for folder in sys.argv[sys.argv.index("--") + 1 :]:
        check(Path(folder).resolve())
