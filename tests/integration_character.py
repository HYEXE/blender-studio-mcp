"""Optional character integration. Uses private test assets supplied via environment."""

import asyncio
import base64
import json
import os
import sys
import tempfile
from pathlib import Path
from shutil import copyfile

from integration import ROOT, check, disposable, frontend, size
from PIL import Image


async def exercise(fixture, identifier, gui):
    dest = Path(os.environ.get("STUDIO_TEST_PREVIEW", str(fixture.parent))).resolve()
    cat_path = Path(os.environ["STUDIO_CAT_GLB"]).resolve(strict=True)
    rabbit_path = Path(os.environ["STUDIO_RABBIT_GLB"]).resolve(strict=True)
    blank = fixture.with_name("blank.blend")
    copyfile(fixture, blank)
    async with frontend(True) as client, frontend(False) as ro:
        assert check(await client.call_tool("observe", {}))["scene_name"] == identifier
        definitions = (await client.list_tools()).tools
        assert [d.name for d in definitions] == ["search", "execute", "observe"]
        print("Tool bytes", size(definitions), flush=True)
        for name in ["character.weights", "clips.foot_lock", "game.export_asset"]:
            hit = check(await ro.call_tool("search", {"scope": "sdk", "query": name}))
            assert hit["hits"][0]["name"] == name
        assert (await ro.call_tool("execute", {"action": "sdk", "code": "result={}"})).isError

        async def run(code, cli=False):
            args = {"action": "sdk", "code": code}
            if cli:
                args["blend_file"] = str(blank)
            return check(await client.call_tool("execute", args))["result"]

        setup = f"cat_path={str(cat_path)!r}\nrabbit_path={str(rabbit_path)!r}\n"
        setup += (ROOT / "examples/character_motion.py").read_text()
        info = await run(setup + "\n" + (ROOT / "tests/character_cases.py").read_text())
        print("Character checks OK", info["lock"], info["grip"], flush=True)
        if gui:
            await run("""
import bpy
from mathutils import Vector
studio.scene.get('Cube').hide_set(True)
studio.scene.get('Armature').location.x=-0.68
studio.scene.get('Armature.001').location.x=0.68
studio.scene.get('Wand').location.x+=0.68
area=next(a for a in bpy.context.screen.areas if a.type=='VIEW_3D')
space=area.spaces.active
space.overlay.show_overlays=False
space.shading.color_type='TEXTURE'
space.region_3d.view_distance=3.0
space.region_3d.view_location=(0,0,0.79)
space.region_3d.view_rotation=Vector((0,1,-0.12)).to_track_quat('-Z','Y')
bpy.context.scene.frame_set(8)
""")
            await asyncio.sleep(1)
            reply = await client.call_tool("observe", {"kind": "area"})
            assert not reply.isError
            (dest / "viewport.png").write_bytes(
                base64.b64decode(next(c.data for c in reply.content if c.type == "image"))
            )
        else:
            for action, frames, filename in [
                ("Studio Foot Lock", [0, 5, 9, 13, 17, 22], "walk.png"),
                ("Rabbit.Sit", [0, 4, 8, 12, 16, 19], "sit.png"),
            ]:
                await run(
                    f"import bpy\nrig=studio.scene.get('Armature.001')\nrig.animation_data.action=bpy.data.actions[{action!r}]"
                )
                reply = await client.call_tool(
                    "observe",
                    {
                        "kind": "sheet",
                        "targets": ["body-rabbit"],
                        "frames": frames,
                        "views": ["perspective"],
                    },
                )
                assert not reply.isError, reply.content[0].text
                (dest / filename).write_bytes(
                    base64.b64decode(next(c.data for c in reply.content if c.type == "image"))
                )
            await run("""
import bpy
rig=studio.scene.get('Armature.001')
rig.animation_data.action=bpy.data.actions['Rabbit.Grip']
rig.location=(0,0,0)
bpy.context.scene.frame_set(8)
""")
            bake = dest / "rabbit-color.png"
            await run(f"result=studio.game.bake_color('body-rabbit',{str(bake)!r},size=512)")
            with Image.open(bake) as image:
                assert image.size == (512, 512) and image.convert("L").getextrema()[1] > 128
            print("Bake OK", flush=True)
            info["roundtrip"] = {}
            for preset, ext in [("three", "glb"), ("unity", "fbx"), ("unreal", "fbx")]:
                path = dest / f"Rabbit-{preset}.{ext}"
                saved = await run(
                    f"result=studio.game.export_asset(['body-rabbit','Armature.001'],{str(path)!r},preset={preset!r})"
                )
                assert path.stat().st_size == saved["bytes"]
                recovered = await run(
                    f"""
import bpy
from mathutils import Vector
items=studio.export.load({str(path)!r})
rig=next(o for o in items if o.type=="ARMATURE")
body=next(o for o in items if o.type=="MESH" and o.find_armature()==rig)
assert any(n.type=="TEX_IMAGE" and n.image and n.image.size[0]>0 for n in body.data.materials[0].node_tree.nodes)
start,end=rig.animation_data.action.frame_range
assert round(end-start)==42
maximum=0
samples=[]
for frame,pose in {info["reference"]!r}.items():
    bpy.context.scene.frame_set(round(start)+int(frame))
    for name,expected in zip(['wristL','wristR'],pose):
        actual=rig.matrix_world@rig.pose.bones[name].head
        maximum=max(maximum,(actual-Vector(expected)).length)
    visible=body.evaluated_get(bpy.context.evaluated_depsgraph_get())
    samples.append([visible.matrix_world@v.co for v in visible.data.vertices])
delta=max((a-b).length for a,b in zip(samples[0],samples[1]))
result={{'range':[start,end],'bones':len(rig.data.bones),'max_wrist_error':maximum,'vertex_motion':delta}}
""",
                    cli=True,
                )
                print(preset, recovered, flush=True)
                assert recovered["max_wrist_error"] < 0.001 and recovered["vertex_motion"] > 0.1
                info["roundtrip"][preset] = recovered
            sheet = await client.call_tool(
                "observe",
                {
                    "kind": "sheet",
                    "targets": ["body-rabbit", "Wand"],
                    "views": ["front"],
                    "frames": [0, 8, 13, 20, 29, 42],
                },
            )
            assert not sheet.isError, sheet.content[0].text
            (dest / "wave.png").write_bytes(
                base64.b64decode(next(c.data for c in sheet.content if c.type == "image"))
            )
        (dest / "character.json").write_text(json.dumps(info, indent=2))
        print("Integration OK", flush=True)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Run without -O")
    gui = "--gui" in sys.argv
    with tempfile.TemporaryDirectory() as tmp, disposable(Path(tmp), gui) as args:
        asyncio.run(exercise(*args, gui))
