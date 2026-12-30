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
        names = check(await client.call_tool("search", {"query": "photo"}))["hits"]
        assert len([entry for entry in names if entry["name"].startswith("photo.")]) == 7
        code = Path(__file__).with_name("photo_cases.py").read_text(encoding="utf-8")
        result = check(await client.call_tool("execute", {"code": code}))["result"]
        assert result["report"]["framed"] and result["exposure"] > -4
        print("Photo integration OK", result)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Run without -O")
    with tempfile.TemporaryDirectory() as folder, disposable(Path(folder)) as (_, marker):
        asyncio.run(exercise(marker))
