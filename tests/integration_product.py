"""Exercise the installed Studio build on a fresh loopback Blender."""

import asyncio
import os
import sys
import tempfile
from pathlib import Path

from integration import check, disposable

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "benchmarks"))
from common import session


async def exercise(marker):
    async with session(
        "Studio", profile="production", executable=os.environ["STUDIO_CANDIDATE"]
    ) as (client, meta):
        assert meta["version"] == "1.0.0"
        assert check(await client.call_tool("observe", {}))["scene_name"] == marker
        names = check(await client.call_tool("search", {"query": "product"}))["hits"]
        assert len([entry for entry in names if entry["name"].startswith("product.")]) == 6
        code = Path(__file__).with_name("product_cases.py").read_text(encoding="utf-8")
        result = check(await client.call_tool("execute", {"code": code}))["result"]
        assert result["shots"][0]["exposure"] > -9
        original = await client.call_tool(
            "execute",
            {
                "code": "import bpy\nresult={'nested':{'proof':studio.interaction.preview(1,width=288,samples=2)}}"
            },
        )
        body = check(original)["result"]
        assert len([b for b in original.content if b.type == "image"]) == 1
        assert "iVBORw0" not in str(body) and "[image 1 " in str(body)
        print("Nested preview verified", flush=True)
        print("Product integration OK", result)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Run without -O")
    with tempfile.TemporaryDirectory() as folder, disposable(Path(folder)) as (_, marker):
        asyncio.run(exercise(marker))
