"""Real MCP preview cache hits, invalidation and cropped-frame restoration."""

import asyncio
import base64
import os
import struct
import sys
import tempfile
from pathlib import Path

from integration import check, disposable

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "benchmarks"))
from common import session


async def run(marker):
    async with session(
        "Studio", profile="production", executable=os.environ["STUDIO_CANDIDATE"]
    ) as (c, meta):
        assert meta["version"] == "1.0.1"
        assert check(await c.call_tool("observe", {}))["scene_name"] == marker

        async def preview(hit, pre="", suffix=""):
            code = (
                "import bpy\ns=bpy.context.scene\n"
                + pre
                + f"\nresult=studio.interaction.preview(1,width=288,samples=2{suffix})"
            )
            reply = await c.call_tool("execute", {"code": code})
            data = check(reply)
            assert data["result"]["cached"] == hit, data
            if hit:
                assert len(reply.content) == 1 and "duplicate" in str(data), data
            if len(reply.content) == 2:
                return struct.unpack(">II", base64.b64decode(reply.content[1].data)[16:24])
            return None

        original = await preview(False)
        await preview(True)
        await preview(False, "s.objects['Cube'].location.x=.5")
        await preview(False, "s.camera.location.x+=.4")
        await preview(
            False,
            "s.objects['Cube'].active_material.node_tree.nodes['Principled BSDF'].inputs[0].default_value=(.2,.5,.5,1)",
        )
        await preview(True)
        cropped = await preview(False, suffix=",region=(.25,.25,.5,.5)")
        assert all(abs(a - 2 * b) < 3 for a, b in zip(original, cropped, strict=True))
        await preview(True, suffix=",region=(.25,.25,.5,.5)")
        await preview(False, suffix=",reuse=False")
        info = check(
            await c.call_tool(
                "execute",
                {
                    "code": "import bpy\nr=bpy.context.scene.render\nresult={'crop':r.use_crop_to_border,'border':r.use_border}"
                },
            )
        )
        assert not any(info["result"].values())
        print("Cache checks OK", original, cropped)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Run without -O")
    with tempfile.TemporaryDirectory() as tmp, disposable(Path(tmp)) as (_, marker):
        asyncio.run(run(marker))
