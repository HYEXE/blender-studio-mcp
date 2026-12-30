"""Test the installed MCP across a real client disconnect, cancellation and file reopen."""

import asyncio
import json
import os
import subprocess
import tempfile
import time
from contextlib import asynccontextmanager
from pathlib import Path

from integration import check, disposable
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from blender_studio_mcp.jobs import TERMINAL, _lease
from blender_studio_mcp.server import backend_command


@asynccontextmanager
async def connected(root):
    env = {
        "STUDIO_JOB_DIR": str(root),
        "STUDIO_PROFILE": "production",
        "STUDIO_TASK": "asset",
        "STUDIO_TRUSTED": "1",
        "STUDIO_BACKEND": backend_command(),
        "BLENDER_PATH": os.environ["BLENDER_PATH"],
        "BLENDER_MCP_PORT": os.environ["BLENDER_MCP_PORT"],
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    params = StdioServerParameters(command=os.environ["STUDIO_CANDIDATE"], env=env)
    async with stdio_client(params) as streams, ClientSession(*streams) as c:
        await c.initialize()
        tools = (await c.list_tools()).tools
        assert [x.name for x in tools] == ["search", "execute", "observe"]
        assert "delivery" in tools[1].inputSchema["properties"]
        yield c


async def wait(client, key, *, target=TERMINAL):
    async with asyncio.timeout(180):
        while True:
            data = check(await client.call_tool("observe", {"job_id": key}))
            if data["state"] in target:
                return data
            if data["state"] in TERMINAL:
                raise AssertionError(data)
            await asyncio.sleep(0.12)


async def exercise(tmp, marker, hold):
    root = tmp / "jobs"
    root.mkdir()

    def request(key, samples=3):
        folder = tmp / key
        folder.mkdir()
        return {
            "job_id": key,
            "delivery": {
                "path": str(folder / "scene.blend"),
                "width": 360,
                "height": 240,
                "samples": samples,
            },
        }

    req = request("first")
    setup = """
import bpy
s=bpy.context.scene
s.render.threads_mode="FIXED"
s.render.threads=2
s.objects['Light'].hide_render=True
cube=s.objects['Cube']
studio.modeling.bevel(cube,.1)
studio.product.surface(cube,'paint',color='#448888')
detail=studio.modeling.sphere('Dial',.4,(0,-1,0))
studio.product.surface(detail,'brushed')
result=studio.product.stage([cube,detail],detail,width=360,height=240)
"""
    start = time.monotonic()
    with _lease(root / "render.lock") as busy:
        assert busy
        async with connected(root) as client:
            assert check(await client.call_tool("observe", {}))["scene_name"] == marker
            check(await client.call_tool("execute", {"code": setup}))
            check(await client.call_tool("execute", req))
            await wait(client, "first", target={"queued"})
            shot = root / "job-first/input.blend"
            snapshot_time = shot.stat().st_mtime_ns
            assert check(await client.call_tool("execute", req))["state"] == "queued"
            assert shot.stat().st_mtime_ns == snapshot_time
            check(await client.call_tool("execute", request("stop")))
            await wait(client, "stop", target={"queued"})
            check(await client.call_tool("execute", {"cancel_job": "stop"}))
            assert (await wait(client, "stop"))["state"] == "cancelled"
            assert not list((tmp / "stop").iterdir())
            print("Queued, deduplicated, cancelled second job", flush=True)
        # With no MCP client connected, the supervisor still owns this job.
        then = time.monotonic()
        await asyncio.sleep(hold)
        offline = time.monotonic() - then
        async with connected(root) as client:
            assert (
                check(await client.call_tool("observe", {"job_id": "first"}))["state"] == "queued"
            )
            assert check(await client.call_tool("execute", req))["state"] == "queued"
            check(
                await client.call_tool(
                    "execute", {"code": "studio.scene.get('Cube').location.x=9\nresult={}"}
                )
            )
    async with connected(root) as client:
        data = await wait(client, "first")
        assert data["state"] == "completed", data
        assert data == check(await client.call_tool("execute", req))
        assert data == check(await client.call_tool("execute", {"cancel_job": "first"}))
        assert (
            await client.call_tool("execute", {**req, "delivery": dict(req["delivery"], samples=4)})
        ).isError
        assert shot.stat().st_mtime_ns == snapshot_time
        assert all(
            (tmp / "first" / name).stat().st_size == size
            for name, size in data["result"]["files"].items()
        )
        assert set(data["result"]["files"]) == {"scene.blend", "hero.png", "macro.png"}
        # Close the stdio server while the first Cycles view is in flight.
        check(
            await client.call_tool(
                "execute", {"code": "studio.scene.get('Cube').location.x=0\nresult={}"}
            )
        )
        resumed = request("resume", 32)
        resumed["delivery"].update(width=720, height=480)
        check(await client.call_tool("execute", resumed))
        async with asyncio.timeout(150):
            while not (root / "job-resume/progress.json").exists():
                await asyncio.sleep(0.05)
        current = check(await client.call_tool("observe", {"job_id": "resume"}))
        assert current["state"] == "rendering" and current["progress"]["camera"] in (
            "Hero",
            "Macro",
        )
        print("Disconnect during", current["progress"], flush=True)
    async with connected(root) as client:
        follow = check(await client.call_tool("observe", {"job_id": "resume", "wait_seconds": 2}))
        assert follow["state"] in ("rendering", "publishing", "completed")
        resumed_result = await wait(client, "resume")
        assert resumed_result["state"] == "completed"
        assert check(await client.call_tool("execute", resumed)) == resumed_result
        assert len(list((tmp / "resume").iterdir())) == 3
        live = request("live", 1024)
        live["delivery"].update(width=1800, height=1200)
        check(await client.call_tool("execute", live))
        await wait(client, "live", target={"rendering"})
        async with asyncio.timeout(90):
            while not (root / "job-live/progress.json").exists():
                await asyncio.sleep(0.05)
        check(await client.call_tool("execute", {"cancel_job": "live"}))
        assert (await wait(client, "live"))["state"] == "cancelled"
        assert not list((tmp / "live").iterdir())
        assert check(await client.call_tool("observe", {}))["scene_name"] == marker
        print(
            "JOB_TEST",
            json.dumps(
                {
                    "offline_s": round(offline, 3),
                    "wall_s": round(time.monotonic() - start, 3),
                    "queued_cancel": True,
                    "live_cancel": True,
                    "duplicate_snapshot": False,
                    "reconnected": True,
                    "disconnect_while_rendering": current["progress"]["camera"],
                    "resumed_files": resumed_result["result"]["files"],
                    "result": data["result"],
                }
            ),
            flush=True,
        )


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Run without -O")
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp).resolve()
        with disposable(work) as (_, marker):
            asyncio.run(exercise(work, marker, float(os.environ.get("STUDIO_TEST_HOLD", "1"))))
        subprocess.run(
            [
                os.environ["BLENDER_PATH"],
                "--background",
                "--factory-startup",
                "--disable-autoexec",
                str(work / "first/scene.blend"),
                "--python-exit-code",
                "1",
                "--python-expr",
                "import bpy; assert bpy.context.scene.camera.name=='Hero' and bpy.context.scene.objects['Cube'].location.x==0; print('Independent job snapshot revalidated')",
            ],
            check=True,
            timeout=180,
        )
