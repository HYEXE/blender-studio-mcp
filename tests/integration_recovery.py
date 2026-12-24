"""Interrupt only a disposable Blender during a write, then inspect a recovered copy."""

import asyncio
import os
import subprocess
import tempfile
from pathlib import Path

from integration import check, disposable, frontend

from blender_studio_mcp.recovery import recover


async def test(tmp, marker, proc):
    root = tmp / "history"
    async with frontend(True, "production", recovery=root) as client:
        assert check(await client.call_tool("observe", {}))["scene_name"] == marker
        for i in range(4):
            code = f"cube=studio.scene.get('Cube')\ncube.location.x={i}\nresult={{'x':cube.location.x}}"
            assert check(await client.call_tool("execute", {"code": code}))["result"]["x"] == i
        (session,) = root.iterdir()
        assert len(list(session.glob("*.json"))) == 3
        signal = tmp / "unconfirmed"
        code = f"""from pathlib import Path
import time
cube=studio.scene.get('Cube')
cube.location.x=99
Path({str(signal)!r}).touch()
time.sleep(20)
result={{'x':99}}"""
        pending = asyncio.create_task(client.call_tool("execute", {"code": code}))
        async with asyncio.timeout(15):
            while not signal.exists():
                await asyncio.sleep(0.05)
        proc.terminate()
        await asyncio.to_thread(proc.wait, timeout=8)
        reply = await asyncio.wait_for(pending, timeout=10)
        assert reply.isError and "Last checkpoint" in reply.content[0].text, reply
    result = tmp / "restored.blend"
    info = recover(session, result)
    assert info["checkpoint"]["file"] == "restore-00000005.blend"
    print("RECOVERED", info, flush=True)
    return result


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    with tempfile.TemporaryDirectory() as folder:
        tmp = Path(folder)
        children = []
        with disposable(tmp, instances=children) as (_, marker):
            restored = asyncio.run(test(tmp, marker, children[0]))
        subprocess.run(
            [
                os.environ["BLENDER_PATH"],
                "--background",
                "--factory-startup",
                "--disable-autoexec",
                str(restored),
                "--python-exit-code",
                "1",
                "--python-expr",
                f"import bpy;assert bpy.context.scene.name=={marker!r} and bpy.data.objects['Cube'].location.x==3;print('CONFIRMED x=3')",
            ],
            check=True,
            timeout=60,
        )
