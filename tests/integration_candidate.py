"""Use the installed candidate in a disposable Blender. Set STUDIO_CANDIDATE."""

import asyncio
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from integration import check, disposable

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "benchmarks"))
from common import session


async def exercise(folder, marker):
    command = os.environ["STUDIO_CANDIDATE"]
    doctor = Path(command).with_name("blender-studio-doctor" + Path(command).suffix)
    env = dict(
        os.environ, STUDIO_PROFILE="production", STUDIO_TASK="interaction", STUDIO_TRUSTED="0"
    )
    env.pop("PYTHONPATH", None)
    await asyncio.to_thread(
        subprocess.run, [str(doctor), "--live"], cwd=folder, env=env, check=True, timeout=45
    )
    async with session("Studio", profile="production", executable=command) as (client, meta):
        assert meta["version"] == "1.0.0rc2"
        assert check(await client.call_tool("observe", {}))["scene_name"] == marker
        hits = check(
            await client.call_tool("search", {"query": "interaction.handoff, delivery.bundle"})
        )
        assert len(hits["hits"]) == 2
        dest = folder / "staged.blend"
        code = f"""import bpy
s=bpy.context.scene
s.frame_end=15
s.cycles.samples=2
o=s.objects['Cube']
o.keyframe_insert(data_path='location',frame=1)
o.location.x=1
o.keyframe_insert(data_path='location',frame=15)
result=studio.delivery.bundle({str(dest)!r},['Cube'],frame=8)"""
        result = check(await client.call_tool("execute", {"code": code}))["result"]
        assert result["check"]["frames"] == 15 and result["check"]["max_error"] < 1e-4
        assert all((folder / f).stat().st_size == size for f, size in result["files"].items())
        print("COMPLETE", result)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    with tempfile.TemporaryDirectory() as temp, disposable(Path(temp)) as (_, marker):
        asyncio.run(exercise(Path(temp), marker))
