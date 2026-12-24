"""Render each first run with identical lighting and cameras."""

import runpy
import sys
from pathlib import Path

import bpy


def render(folder):
    if not bpy.app.background or bpy.data.filepath or "--factory-startup" not in sys.argv:
        raise RuntimeError("Use a disposable factory startup process")
    for side in ("Lab", "Studio7", "Studio8"):
        bpy.ops.wm.open_mainfile(
            filepath=str(folder / (side + "-0") / "stages/export.blend"), use_scripts=False
        )
        namespace = runpy.run_path(str(Path(__file__).with_name("stage.py")))
        for label, frame in [("Idle", 1), ("Walk", 10), ("Wave", 33)]:
            namespace["frame_view"](label, frame)
            scene = bpy.context.scene
            scene.render.filepath = str(folder / f"{side}-{label}.png")
            bpy.ops.render.render(write_still=True)


if __name__ == "__main__":
    render(Path(sys.argv[sys.argv.index("--") + 1]).resolve())
