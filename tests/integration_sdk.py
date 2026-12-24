"""Exercise the SDK using a real Blender child and the three-tool stdio interface."""

import asyncio
import base64
import os
import sys
import tempfile
from pathlib import Path

from integration import ROOT, check, disposable, frontend, gui_checks, size


async def run(fixture, identifier, gui):
    async with frontend(False) as readonly, frontend(True) as studio:
        info = check(await studio.call_tool("observe", {}))
        assert info["scene_name"] == identifier
        tools = (await studio.list_tools()).tools
        assert [t.name for t in tools] == ["search", "execute", "observe"]
        print("Studio tool bytes", size(tools), flush=True)
        query = {"scope": "sdk", "query": "나뭇결"}
        assert (
            check(await readonly.call_tool("search", query))["hits"][0]["name"] == "materials.wood"
        )
        assert (await readonly.call_tool("execute", {"action": "sdk", "code": "result={}"})).isError

        async def execute(code, cli=False):
            args = {"action": "sdk", "code": code}
            if cli:
                args["blend_file"] = str(fixture)
            response = await studio.call_tool("execute", args)
            data = check(response)["result"]
            images = [
                base64.b64decode(b.data, validate=True)
                for b in response.content
                if b.type == "image"
            ]
            return data, images

        root = fixture.parent
        dest = Path(os.environ.get("STUDIO_TEST_PREVIEW", str(root)))
        before = """
import bpy
def counts():
    return [len(getattr(bpy.data,k)) for k in ('scenes','objects','meshes','lights','cameras','worlds')]
initial=counts()
cam=bpy.context.scene.camera
active=bpy.context.view_layer.objects.active
"""
        after = """
assert counts()==[v+d for v,d in zip(initial,[0,len(parts),len(parts),0,0,0])], (initial,counts())
assert bpy.context.scene.camera==cam and bpy.context.view_layer.objects.active==active
assert all(o.users_collection[0].name=='Studio Desk' for o in parts)
assert not any(m['non_manifold_edges'] or m['degenerate_faces'] or m['inconsistent_winding'] for m in report['meshes'])
"""
        example = (ROOT / "examples/desk.py").read_text()
        data, images = await execute(before + example + after)
        assert data["resolution"] == 640 and len(data["objects"]) == 32 and data["triangles"] > 1000
        assert len(images) == 1 and images[0].startswith(b"\x89PNG")
        with (dest / "desk.png").open("xb") as out:
            out.write(images[0])
        print("Desk OK", data["triangles"], len(images[0]), flush=True)
        top = check(await studio.call_tool("observe", {"kind": "object", "target": "Desk.Top"}))
        assert top["materials"] == ["Honey oak"] and top["modifiers"][0]["type"] == "BEVEL"
        assert all(abs(a - b) < 0.0001 for a, b in zip(top["dimensions"], (1.72, 0.79, 0.068)))
        if gui:
            await execute("""
import bpy
studio.scene.get("Cube").hide_set(True)
studio.scene.select(list(studio.scene.get("Desk.Top").users_collection[0].objects))
area=next(a for a in bpy.context.screen.areas if a.type=="VIEW_3D")
space=area.spaces.active
space.overlay.show_overlays=False
space.shading.color_type="MATERIAL"
from mathutils import Vector
space.region_3d.view_distance=3.7
space.region_3d.view_rotation=Vector((-1.05,2.1,-1.08)).to_track_quat("-Z","Y")
space.region_3d.view_location=(0,0,0.68)
""")
            await asyncio.sleep(0.7)
            shot = await studio.call_tool("observe", {"kind": "area"})
            assert not shot.isError
            with (dest / "sdk-area.png").open("xb") as out:
                out.write(base64.b64decode(next(b.data for b in shot.content if b.type == "image")))
            await execute("""
import bpy
studio.scene.get("Cube").hide_set(False)
next(a for a in bpy.context.screen.areas if a.type=="VIEW_3D").spaces.active.overlay.show_overlays=True
""")
            return
        test = (ROOT / "tests/blender_cases.py").read_text()
        prefix = f"texture_path={str(ROOT / 'docs/thumbnail.png')!r}\n"
        print("SDK checks", (await execute(prefix + test))[0], flush=True)
        cli, cli_images = await execute(
            "from studio import modeling,rendering\nresult=rendering.preview(modeling.box('CLI'),resolution=128,samples=2)",
            cli=True,
        )
        assert cli["resolution"] == 128 and len(cli_images) == 1
        assert (await studio.call_tool("observe", {"kind": "object", "target": "CLI"})).isError
        print("CLI preview OK", flush=True)
        for ext in ("glb", "fbx"):
            path = root / f"desk.{ext}"
            export_run = f"""
import bpy
from studio import export,scene
items=list(scene.get("Desk.Top").users_collection[0].objects)
selected=[o for o in bpy.context.view_layer.objects if o.select_get()]
active=bpy.context.view_layer.objects.active
result=export.save(items,{str(path)!r})
assert [o for o in bpy.context.view_layer.objects if o.select_get()]==selected and bpy.context.view_layer.objects.active==active
try:
    export.save(items,{str(path)!r})
except FileExistsError:
    pass
else:
    raise AssertionError("Overwrite allowed")
"""
            meta, _ = await execute(export_run)
            assert path.stat().st_size == meta["bytes"] and len(meta["objects"]) == 32
            load_run = f"""
import bpy
from studio import export, validation
selected=[o for o in bpy.context.view_layer.objects if o.select_get()]
items=export.load({str(path)!r})
assert [o for o in bpy.context.view_layer.objects if o.select_get()]==selected
meshes=[o for o in items if o.type=="MESH"]
bpy.context.view_layer.update()
top=next(o for o in meshes if o.name.startswith("Desk.Top"))
result={{"count":len(meshes),"dims":list(top.dimensions),"tris":validation.mesh(meshes)['triangles']}}
"""
            loaded, _ = await execute(load_run, cli=True)
            print(ext, meta["bytes"], loaded, flush=True)
            assert loaded["count"] == 32 and loaded["tris"] == data["triangles"]
            assert all(abs(a - b) < 0.001 for a, b in zip(loaded["dims"], top["dimensions"]))
        assert (
            await studio.call_tool(
                "execute", {"action": "sdk", "code": "raise ValueError('expected')"}
            )
        ).isError
        check_clean = check(
            await studio.call_tool(
                "execute",
                {
                    "code": "import sys\nresult={'clean':not any(k=='studio' or k.startswith('studio.') for k in sys.modules)}"
                },
            )
        )
        assert check_clean["result"]["clean"]
        print("Module cleanup OK", flush=True)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Run without -O")
    gui = "--gui" in sys.argv
    with tempfile.TemporaryDirectory() as directory, disposable(Path(directory), gui) as inputs:
        asyncio.run(run(*inputs, gui))
        if gui:
            asyncio.run(gui_checks(*inputs))
