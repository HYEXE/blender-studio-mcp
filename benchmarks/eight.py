"""Run the Codex-authored robot plans only on a newly spawned Blender fixture."""

import argparse
import asyncio
import json
import os
import shutil
import tempfile
import time
from contextlib import AsyncExitStack
from pathlib import Path

from common import compact, session
from paired import control, disposable, prepare
from robot.plans import stages

from blender_studio_mcp.production import produce
from blender_studio_mcp.server import check

SIDES = ("Lab", "Studio7", "Studio8")
LABELS = ("Idle", "Walk", "Wave")


def valid(stage, data):
    if stage == "model":
        return data["parts"] == 85 and data["vertices"] > 2000 and data["materials"] == 9
    if stage == "rig":
        return data["bones"] == 15
    if stage == "motion":
        return sorted(data["actions"]) == list(LABELS)
    return data["files"] == sorted(f"{c}.{ext}" for c in LABELS for ext in ("glb", "fbx"))


async def run(folder, fixture, marker, rounds):
    folder.mkdir(parents=True, exist_ok=False)
    async with AsyncExitStack() as stack:
        clients = {}
        for side in SIDES:
            client, meta = await stack.enter_async_context(
                session(
                    "Blender" if side == "Lab" else "Studio",
                    profile="production" if side == "Studio8" else "full",
                    executable=os.environ["STUDIO_PREVIOUS"] if side == "Studio7" else None,
                )
            )
            if side != "Lab" and meta["version"] != f"0.{side[-1]}.0rc1":
                raise RuntimeError(meta["version"])
            (folder / f"{side}.json").write_text(compact(meta))
            clients[side] = client
            if side == "Lab":
                identity = await control(
                    client,
                    "import bpy\nresult={'scene_name':bpy.context.scene.name,'version':bpy.app.version_string}",
                )
            else:
                identity = check(await client.call_tool("observe", {}))
            if identity["scene_name"] != marker:
                raise RuntimeError("Wrong scene")
            print(side, meta["version"], len(meta["tools"]), flush=True)
        ref = clients["Lab"]
        for trial in range(rounds):
            start = trial % 3
            order = SIDES[start:] + SIDES[:start]
            for side in order if trial < 3 else reversed(order):
                await prepare(ref, fixture, marker, "robot", [])
                await control(
                    ref,
                    "import bpy\nbpy.data.objects.remove(bpy.data.objects['Cube'],do_unlink=True)\nresult={}",
                )
                dest = folder / f"{side}-{trial}"
                dest.mkdir()
                await build(clients[side], side, dest)
        # Real recovery in the disposable test scene, excluded from the timing set.
        dest = folder / "Studio8-0"
        plan = stages("Studio8", dest)
        recovery = folder / "recovery"
        recovery.mkdir()

        for label in ("model", "rig"):
            for ext in ("blend", "json"):
                shutil.copyfile(dest / "stages" / f"{label}.{ext}", recovery / f"{label}.{ext}")
        safe = str(recovery / "rig.blend")
        await control(
            ref,
            f"import bpy\nassert bpy.context.scene.name=={marker!r}\nbpy.ops.wm.open_mainfile(filepath={safe!r},use_scripts=False)\nresult={{}}",
        )

        async def sdk(code):
            return check(await clients["Studio8"].call_tool("execute", {"code": code}))["result"]

        plan.pop("export")
        resumed = await produce(sdk, plan, recovery, resume="rig", verify=valid)
        if not valid("motion", resumed["motion"]):
            raise RuntimeError(resumed)
        print("RECOVERY", resumed, flush=True)


async def build(client, side, dest):
    calls = []
    plan = stages(side, dest)

    async def execute(code):
        label = next((k for k, v in plan.items() if v == code), "save")
        if label == "save" and side != "Studio8":
            path = str(dest / "stages" / (list(plan)[len(calls) // 2] + ".blend"))
            code = f"""import bpy
from pathlib import Path
p=Path({path!r})
assert not p.exists()
bpy.ops.wm.save_as_mainfile(filepath=str(p),copy=True,relative_remap=False)
result={{'file':p.name,'bytes':p.stat().st_size}}"""
        name = "execute_blender_code" if side == "Lab" else "execute"
        args = {"code": code}
        if side == "Studio7":
            args["action"] = "sdk"
        then = time.perf_counter()
        r = await client.call_tool(name, args)
        ms = (time.perf_counter() - then) * 1000
        calls.append(
            {
                "stage": label,
                "ms": ms,
                "request": compact({"name": name, "arguments": args}),
                "response": "\n".join(c.text for c in r.content if c.type == "text"),
            }
        )
        value = check(r, nested=side == "Lab")
        return value if side == "Lab" else value["result"]

    t = time.perf_counter()
    try:
        records = await produce(execute, plan, dest / "stages", verify=valid)
        result = {"records": records, "pipeline_ms": (time.perf_counter() - t) * 1000, "ok": True}
    except (RuntimeError, OSError, TypeError, ValueError, KeyError) as exc:
        result = {"error": str(exc)[-1200:], "ok": False}
    (dest / "run.json").write_text(json.dumps({**result, "calls": calls}))
    print(dest.name, round(sum(c["ms"] for c in calls), 1), len(calls), result, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("--rounds", type=int, choices=[1, 3, 6], default=3)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp, disposable(Path(tmp)) as inputs:
        asyncio.run(run(args.folder.resolve(), *inputs, args.rounds))
