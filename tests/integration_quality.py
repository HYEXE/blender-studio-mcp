"""Test the quality loop over stdio against an isolated real Blender bridge."""

import asyncio
import base64
import io
import json
import os
import sys
import tempfile
from pathlib import Path

from integration import ROOT, check, disposable, frontend, size
from PIL import Image


async def run(fixture, identifier, gui):
    dest = Path(os.environ.get("STUDIO_TEST_PREVIEW", str(fixture.parent)))
    async with frontend(False) as ro, frontend(True) as client:
        assert check(await client.call_tool("observe", {}))["scene_name"] == identifier
        definitions = (await client.list_tools()).tools
        assert [d.name for d in definitions] == ["search", "execute", "observe"]
        print("Tool bytes", size(definitions), flush=True)
        for kind in ("sheet", "contacts"):
            assert (await ro.call_tool("observe", {"kind": kind, "targets": ["Cube"]})).isError
        for query in ("review.sheet", "inspection.motion", "repair.place"):
            res = check(await ro.call_tool("search", {"scope": "sdk", "query": query}))
            assert res["hits"][0]["name"] == query

        async def call(code=None, *, name=None, cli=False, **kwargs):
            if code is None:
                reply = await client.call_tool("observe", kwargs)
                data = check(reply)
            else:
                args = {"action": "sdk", "code": code}
                if cli:
                    args["blend_file"] = str(fixture)
                reply = await client.call_tool("execute", args)
                data = check(reply)["result"]
            if name:
                assert "_studio_tiles" not in data
                images = [c for c in reply.content if c.type == "image"]
                assert len(images) == 1
                raw = base64.b64decode(images[0].data, validate=True)
                assert len(raw) <= 750000
                with Image.open(io.BytesIO(raw)) as image:
                    image.load()
                    assert list(image.size) == data["image_size"]
                    assert image.format == "PNG"
                with (dest / name).open("xb") as stream:
                    stream.write(raw)
                print(name, len(raw), data["labels"], flush=True)
            return data

        fixed = await call((ROOT / "examples/placement.py").read_text(), name="comparison.png")
        assert fixed["status"] == "applied" and fixed["steps"] >= 2
        assert fixed["before"]["issues"] == 2 and fixed["after"]["issues"] == 0
        targets = ["Clay", "Jade"]
        after = await call(kind="contacts", targets=targets)
        assert after["penetrations"] == 0 and after["ground"][0]["state"] == "grounded"
        restored = await call(f"result=studio.repair.restore({fixed['checkpoint']!r})")
        assert restored["restored"] == ["Clay"]
        before = await call(kind="contacts", targets=targets)
        assert before["penetrations"] == 1 and abs(before["ground"][0]["gap"] - 0.35) < 1e-5
        print("Before/after/recovery OK", fixed["delta"], flush=True)
        info = {"fix": fixed, "restored": before, "verified": after}
        if gui:
            await call("""
import bpy
from mathutils import Vector
studio.scene.get("Cube").hide_set(True)
result=studio.repair.place("Clay",["Jade"],apply=True)
area=next(a for a in bpy.context.screen.areas if a.type=="VIEW_3D")
space=area.spaces.active
space.overlay.show_overlays=False
space.shading.color_type="MATERIAL"
space.region_3d.view_distance=3.7
space.region_3d.view_rotation=Vector((-1.05,2.1,-1.08)).to_track_quat("-Z","Y")
space.region_3d.view_location=(0,0,0.64)
""")
            await asyncio.sleep(0.7)
            reply = await client.call_tool("observe", {"kind": "area"})
            assert not reply.isError
            (dest / "viewport.png").write_bytes(
                base64.b64decode(next(c.data for c in reply.content if c.type == "image"))
            )
            await call(
                kind="sheet", targets=targets, views=["front", "perspective"], name="gui-sheet.png"
            )
        else:
            info["positions"] = await call(
                """
from studio import scene,repair
save=repair.checkpoint(['Clay','Jade'])
scene.get("Jade").location.x-=0.22
scene.get("Clay").location.z-=0.35
result=repair.compare(save)
assert scene.get("Jade").location.x< -0.57
repair.restore(save)
""",
                name="positions.png",
            )
            assert abs(info["positions"]["deltas"]["Clay"][2] + 0.35) < 1e-5
            info["cases"] = await call((ROOT / "tests/quality_cases.py").read_text())
            print("Motion, geometric cases and rollback OK", flush=True)
            info["cli"] = await call(
                "result=studio.review.sheet('Cube',views=['front','top'],size=128,samples=2)",
                name="cli.png",
                cli=True,
            )
            # Animate a ball relative to a fixed platform in an otherwise unchanged fixture.
            await call("""
from studio import animation,modeling,materials
platform=modeling.box("Platform",(2.3,0.9,0.12),(0,0,0.06))
modeling.bevel(platform,0.05,4)
materials.pbr(platform,"#11776D")
ball=modeling.sphere("Ball",0.24,(0,0,0.36))
materials.pbr(ball,"#DE6338")
for f,x,z in [(1,-0.8,0.36),(5,-0.4,0.95),(9,0,1.16),(13,0.4,0.95),(17,0.8,0.36)]:
    animation.keyframe(ball,f,location=(x,0,z))
import bpy
bpy.context.scene.frame_set(3,subframe=0.25)
""")
            info["frames"] = await call(
                kind="sheet",
                targets=["Ball", "Platform"],
                frames=[1, 4, 7, 11, 14, 17],
                views=["front"],
                name="motion.png",
            )
            assert await call(
                "import bpy\nresult={'frame':bpy.context.scene.frame_current_final}"
            ) == {"frame": 3.25}
            model = await call((ROOT / "examples/desk.py").read_text())
            info["views"] = await call(
                kind="sheet", targets=model["objects"], name="desk-sheet.png"
            )
            assert len(info["views"]["labels"]) == 6
            assert await call(
                "import bpy\nresult={'frame':bpy.context.scene.frame_current_final,'scenes':len(bpy.data.scenes)}"
            ) == {"frame": 3.25, "scenes": 1}
        (dest / "quality.json").write_text(json.dumps(info, indent=2))
        print("Quality OK", flush=True)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Run without -O")
    gui = "--gui" in sys.argv
    with tempfile.TemporaryDirectory() as directory, disposable(Path(directory), gui) as inputs:
        asyncio.run(run(*inputs, gui))
