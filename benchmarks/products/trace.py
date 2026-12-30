"""Optional measurement hooks for an isolated Blender worker. Set a two-thread render budget."""

import json
import logging
import time
from pathlib import Path

import bpy


def install():
    # A consistent thread budget avoids CPU oversubscription when several jobs render.
    bpy.context.scene.render.threads_mode = "FIXED"
    bpy.context.scene.render.threads = 2
    dest = Path(bpy.data.filepath).parent.parent / "timing.jsonl"

    class DeliveryLog(logging.Handler):
        def emit(self, record):
            if hasattr(record, "studio_delivery"):
                with dest.with_name("deliveries.jsonl").open("a", encoding="utf-8") as f:
                    print(json.dumps(record.studio_delivery), file=f)

    log = logging.getLogger("blender_studio_mcp.delivery")
    log.addHandler(DeliveryLog())
    log.setLevel(logging.INFO)
    log.propagate = False

    def register(kind):
        @bpy.app.handlers.persistent
        def mark(scene, *args):
            r = scene.render if kind.startswith("render") else bpy.context.scene.render
            event = [
                kind,
                time.monotonic(),
                r.resolution_x,
                r.resolution_y,
                r.resolution_percentage,
            ]
            with dest.open("a", encoding="utf-8") as f:
                print(json.dumps(event), file=f)

        getattr(bpy.app.handlers, kind).append(mark)

    for k in (
        "render_init",
        "render_complete",
        "render_cancel",
        "save_pre",
        "save_post",
        "save_post_fail",
    ):
        register(k)
    dest.write_text(json.dumps(["ready", time.monotonic()]) + "\n", encoding="utf-8")


install()
