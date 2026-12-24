"""End-to-end checks of the Phase 7 workflow on an isolated Blender instance."""

import asyncio
import base64
import os
import tempfile
from pathlib import Path

from integration import check, disposable, frontend

from blender_studio_mcp.workflow import run_guided

DEMO = [
    {
        "op": "camera",
        "name": "CloseUp",
        "location": [2.5, -6, 2.3],
        "look_at": [0.7, 0, 0.8],
        "lens": 54,
    },
    {
        "op": "area_light",
        "name": "Softbox",
        "location": [-2, -3, 4],
        "look_at": [0, 0, 1],
        "power": 400,
        "diameter": 3,
    },
    {"op": "chain", "name": "Crane", "points": [[0, 0, 0], [0.2, 0, 1], [0, 0, 2]]},
    {"op": "sphere", "name": "Handle", "radius": 0.11, "location": [1, 0, 1]},
    {"op": "material", "name": "Handle", "color": "#EA7340"},
    {"op": "ik", "name": "Crane", "target": "Handle", "bone": "Bone_2", "chain_length": 2},
    {"op": "sphere", "name": "Knuckle", "radius": 0.145, "location": [0.2, 0, 1]},
    {"op": "material", "name": "Knuckle", "color": "#233A50", "metallic": 0.42},
    {"op": "bind", "name": "Knuckle", "armature": "Crane", "bone": "Bone_1"},
    {"op": "sphere", "name": "Hub", "radius": 0.155},
    {"op": "material", "name": "Hub", "color": "#233A50", "metallic": 0.42},
    {"op": "cylinder", "name": "Base", "radius": 0.38, "depth": 0.15, "location": [0, 0, -0.19]},
    {"op": "bevel", "name": "Base", "width": 0.025},
    {"op": "material", "name": "Base", "color": "#117579"},
    {"op": "box", "name": "Upper", "size": [0.17, 0.18, 1.02], "location": [0.1, 0, 0.5]},
    {"op": "transform", "name": "Upper", "rotation": [0, 0.197396, 0]},
    {"op": "wood", "name": "Upper", "axis": "Z"},
    {"op": "bind", "name": "Upper", "armature": "Crane", "bone": "Bone_1"},
    {"op": "box", "name": "Lower", "size": [0.16, 0.17, 1.02], "location": [0.1, 0, 1.5]},
    {"op": "transform", "name": "Lower", "rotation": [0, -0.197396, 0]},
    {"op": "material", "name": "Lower", "color": "#117579"},
    {"op": "bind", "name": "Lower", "armature": "Crane", "bone": "Bone_2"},
    {
        "op": "animate",
        "name": "Handle",
        "clip": "Trace",
        "keys": [
            {"frame": 1, "location": [1, 0, 1]},
            {"frame": 13, "location": [1.65, 0, 0.4]},
            {"frame": 25, "location": [0.75, 0, 1.6]},
        ],
    },
]
PLACE = [
    {"op": "box", "name": "Load", "size": [0.8, 0.8, 0.4], "location": [1.2, 0, 0.4]},
    {"op": "place", "name": "Load", "obstacles": ["Cube"], "max_move": 0.6},
]


async def exercise(directory, marker):
    async with (
        frontend(True, "guided") as g,
        frontend(True) as ref,
        frontend(False, "guided") as ro,
    ):
        assert check(await g.call_tool("observe", {}))["scene_name"] == marker

        async def sdk(code):
            return check(await ref.call_tool("execute", {"action": "sdk", "code": code}))["result"]

        counts = """import bpy
result={k:len(getattr(bpy.data,k)) for k in ('objects','meshes','cameras','lights','armatures','materials','actions')}
result['camera']=bpy.context.scene.camera.name"""
        before = await sdk(counts)
        assert (await ro.call_tool("execute", {"steps": DEMO, "preflight": True})).isError
        assert (await ro.call_tool("observe", {"kind": "rig", "target": "Crane"})).isError
        assert check(await g.call_tool("execute", {"steps": DEMO, "preflight": True}))["result"][
            "preflight"
        ]
        assert before == await sdk(counts)
        bad = await g.call_tool(
            "execute", {"steps": DEMO + PLACE[:1] + [dict(PLACE[1], max_move=0.01)]}
        )
        assert bad.isError and "Placement failed" in bad.content[0].text, bad
        assert before == await sdk(counts)

        async def revise(error, observed):
            assert "exists" in error and observed["scene_name"] == marker, error
            return {"steps": PLACE}

        placed = await run_guided(g, {"steps": [dict(PLACE[0], name="Cube")]}, revise=revise)
        assert placed["status"] == "verified" and len(placed["errors"]) == 1, placed
        report = placed["result"]["placements"]["Load"]
        assert report["before"] == 2 and report["after"] == 0, report
        print("Placement and replan", report, flush=True)
        built = await run_guided(g, {"steps": DEMO})
        assert built["status"] == "verified", built
        assert (await sdk(counts))["camera"] == before["camera"]
        print(
            await sdk("""
import bpy
rig=studio.scene.get('Crane')
assert studio.scene.get('Softbox').data.energy==400
assert studio.scene.get('CloseUp').data.lens==54
for name in ('Upper','Lower'):
    assert studio.character.weights(name)['issues']==0
errors=[]
positions=[]
for f in (1,7,13,19,25):
    bpy.context.scene.frame_set(f)
    dg=bpy.context.evaluated_depsgraph_get()
    end=rig.evaluated_get(dg).pose.bones['Bone_2'].tail
    errors.append((end-studio.scene.get('Handle').location).length)
    mesh=studio.scene.get('Lower').evaluated_get(dg)
    positions.append(mesh.matrix_world@mesh.data.vertices[0].co)
assert max(errors)<0.005,errors
assert (positions[0]-positions[2]).length>0.1,positions
result={'ik_errors':errors,'vertex_travel':(positions[0]-positions[2]).length}
"""),
            flush=True,
        )
        preview = await g.call_tool(
            "observe",
            {
                "kind": "sheet",
                "targets": ["Upper", "Lower", "Handle", "Hub", "Base", "Knuckle"],
                "frames": [1, 13, 25],
                "views": ["front"],
            },
        )
        assert not preview.isError, preview
        out = Path(os.environ.get("STUDIO_TEST_PREVIEW", directory))
        (out / "guided-motion.png").write_bytes(
            base64.b64decode(next(c.data for c in preview.content if c.type == "image"))
        )
        path = out / "Guided-Motion.blend"
        if not path.exists():
            await sdk(f"""import bpy
bpy.context.scene.frame_start=1
bpy.context.scene.frame_end=25
bpy.context.scene.frame_set(1)
for n in ['Cube','Load']:
    o=bpy.data.objects[n]
    o.hide_render=True
    o.hide_set(True)
bpy.context.scene.camera=bpy.data.objects['CloseUp']
bpy.ops.wm.save_as_mainfile(filepath={str(path)!r},copy=True)
result={{}}""")
        print("Guided rig, weights, IK, animation and rollback OK", flush=True)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    with tempfile.TemporaryDirectory() as tmp, disposable(Path(tmp)) as (_, marker):
        asyncio.run(exercise(tmp, marker))
