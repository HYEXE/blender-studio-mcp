"""Render one of the delivered scenes, leaving the saved project untouched."""

import sys
from pathlib import Path

import bpy


def render(folder):
    if (
        not bpy.app.background
        or bpy.data.filepath
        or not {"--factory-startup", "--disable-autoexec"}.issubset(sys.argv)
    ):
        raise RuntimeError("Use an empty background Blender with auto-exec disabled")
    path = folder / "scene" / "workshop.blend"
    bpy.ops.wm.open_mainfile(filepath=str(path), use_scripts=False)
    s = bpy.context.scene
    if not s.camera:
        raise ValueError("No camera")
    dest = folder / "movie"
    dest.mkdir()
    s.render.engine = "CYCLES"
    s.cycles.device = "CPU"
    s.render.use_persistent_data = True
    s.cycles.samples = 4
    s.cycles.max_bounces = 4
    s.cycles.use_denoising = True
    s.render.resolution_x = 768
    s.render.resolution_y = 432
    s.render.resolution_percentage = 100
    s.render.use_file_extension = True
    s.render.image_settings.media_type = "IMAGE"
    s.render.image_settings.file_format = "PNG"
    for f in [1, 22, 49, 76, 96]:
        s.frame_set(f)
        s.render.filepath = str(dest / f"f{f}.png")
        bpy.ops.render.render(write_still=True)
    s.render.image_settings.media_type = "VIDEO"
    s.render.image_settings.file_format = "FFMPEG"
    s.render.ffmpeg.format = "MPEG4"
    s.render.ffmpeg.codec = "H264"
    s.render.ffmpeg.constant_rate_factor = "HIGH"
    s.render.filepath = str(dest / "workshop.mp4")
    bpy.ops.render.render(animation=True)
    clip = bpy.data.movieclips.load(s.render.filepath)
    if clip.frame_duration != 96 or list(clip.size) != [768, 432]:
        raise RuntimeError("Unexpected clip length or dimensions")
    print("VIDEO", clip.frame_duration, list(clip.size), flush=True)


if __name__ == "__main__":
    render(Path(sys.argv[sys.argv.index("--") + 1]).resolve())
