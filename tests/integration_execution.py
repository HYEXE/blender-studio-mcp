"""Blender-side checks for the Studio 0.6 batch and both live transports."""

import asyncio
import os
import tempfile
from pathlib import Path

from integration import check, disposable, frontend

OPS = [
    {"op": "box", "name": "Panel", "size": [3, 2, 1], "location": [0, 0, 2]},
    {"op": "bevel", "name": "Panel", "width": 0.05, "segments": 4},
    {"op": "material", "name": "Panel", "color": "#A47025", "roughness": 0.6},
    {"op": "sphere", "name": "Pearl", "radius": 0.4, "location": [2, 0, 0]},
    {"op": "cylinder", "name": "Rod", "radius": 0.08, "depth": 1.1, "location": [2, 1, 0.5]},
    {
        "op": "animate",
        "name": "Cube",
        "clip": "Lift",
        "keys": [{"frame": 3, "location": [0, 0, 0]}, {"frame": 11, "location": [0, -2, 5]}],
    },
]


async def test(fixture, identifier):
    async with frontend(False) as reader, frontend(True) as studio:
        assert check(await studio.call_tool("observe", {}))["scene_name"] == identifier
        assert (await reader.call_tool("execute", {"steps": OPS})).isError

        async def sdk(code, cli=False):
            args = {"action": "sdk", "code": code}
            if cli:
                args["blend_file"] = str(fixture)
            return check(await studio.call_tool("execute", args))["result"]

        invalid = await studio.call_tool(
            "execute", {"steps": [OPS[0], {"op": "bevel", "name": "Panel"}]}
        )
        assert invalid.isError and "width" in invalid.content[0].text
        invalid = await studio.call_tool("execute", {"steps": [OPS[0], {**OPS[0], "name": "Cube"}]})
        assert invalid.isError and "exists" in invalid.content[0].text
        assert (await studio.call_tool("observe", {"kind": "object", "target": "Panel"})).isError
        # A scoped failure after a mesh and an action were created must restore both.
        await sdk(
            """
import bpy
from studio import _batch
from studio import animation
cube=bpy.data.objects['Cube']
old=cube.matrix_basis.copy()
numbers=[len(bpy.data.actions),len(bpy.data.meshes),len(bpy.data.materials)]
def fail(*args,**kwargs):
    raise RuntimeError('test failure')
animation.keyframe=fail
try:
    _batch.run("""
            + repr(OPS)
            + """)
except RuntimeError as exc:
    assert str(exc)=='test failure'
else:
    raise AssertionError('Missing failure')
assert numbers==[len(bpy.data.actions),len(bpy.data.meshes),len(bpy.data.materials)]
assert cube.animation_data is None and cube.matrix_basis==old
assert all(n not in bpy.data.objects for n in ['Panel','Pearl','Rod'])
studio.transient=1
result={'ok':True}
"""
        )
        info = check(await studio.call_tool("execute", {"steps": OPS}))
        assert info["result"] == {"objects": ["Panel", "Pearl", "Rod"], "actions": ["Lift"]}, info
        data = await sdk("""
import bpy
assert not hasattr(studio,"transient")
bpy.context.scene.frame_set(7)
cube=bpy.data.objects['Cube']
assert (cube.location.x,cube.location.y,cube.location.z)==(0,-1,2.5)
assert bpy.data.objects['Panel'].modifiers[0].segments==4
assert bpy.data.objects['Panel'].active_material
result={'name':cube.animation_data.action.name}
""")
        assert data == {"name": "Lift"}
        assert (await studio.call_tool("execute", {"steps": [OPS[-1]]})).isError
        assert (
            await studio.call_tool(
                "execute", {"action": "sdk", "code": 'raise RuntimeError("expected")'}
            )
        ).isError
        cleanup = check(
            await studio.call_tool(
                "execute",
                {
                    "code": "import sys\nresult={'clean':not any(k=='studio' or k.startswith('studio.') for k in sys.modules)}"
                },
            )
        )
        assert cleanup["result"]["clean"]
        cli = await sdk("result={'target':studio.scene.get('Cube').name}", cli=True)
        assert cli == {"target": "Cube"}
        print(
            os.environ.get("STUDIO_TRANSPORT", "direct"),
            "batch, rollback, isolation, CLI OK",
            flush=True,
        )

    async with frontend(True, "guided") as guided:
        args = {
            "steps": [
                {"op": "sphere", "name": "Drop", "radius": 0.15, "location": [0.2, 0.3, 2]},
                {"op": "material", "name": "Drop", "color": "#2CA14C"},
                {
                    "op": "animate",
                    "clip": "Fall",
                    "name": "Drop",
                    "keys": [
                        {"frame": 2, "location": [0, 0, 2]},
                        {"frame": 22, "location": [0, 0, 0.15]},
                    ],
                },
            ]
        }
        banned = await guided.call_tool("execute", {"code": "result={}"})
        assert banned.isError
        bad = await guided.call_tool(
            "execute", {"steps": [{"op": "box", "name": "Bad", "size": [0, 1, 1]}]}
        )
        assert bad.isError
        reply = check(await guided.call_tool("execute", args))["result"]
        assert reply == {"objects": ["Drop"], "actions": ["Fall"]}
        detail = check(await guided.call_tool("observe", {"kind": "object", "target": "Drop"}))
        assert detail["name"] == "Drop" and len(detail["materials"]) == 1
        print("Guided creation, animation, rejection and observation OK", flush=True)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    with tempfile.TemporaryDirectory() as tmp, disposable(Path(tmp)) as inputs:
        asyncio.run(test(*inputs))
