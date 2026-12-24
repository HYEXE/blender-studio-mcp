"""Run curated workloads on a private bridge. Never connect to a user's live scene."""

import asyncio
import os
import sys
import tempfile
import time
from contextlib import AsyncExitStack
from pathlib import Path

from cases import CASES, CHARACTER, SETUP_CONTACT, SETUP_PLACEMENT, SETUP_RIG, plan
from common import NAMES, ROOT, compact, session

from blender_studio_mcp.server import check

sys.path.insert(0, str(ROOT / "tests"))
from integration import disposable

JUDGE = Path(__file__).with_name("judge.py").read_text()


async def control(client, code):
    return check(await client.call_tool("execute_blender_code", {"code": code}), nested=True)


async def prepare(client, fixture, marker, task, assets):
    guard = f"""import bpy
if bpy.context.scene.name!={marker!r} or bpy.data.filepath!={str(fixture)!r}:
    raise RuntimeError('Not our test scene')
bpy.ops.wm.open_mainfile(filepath={str(fixture)!r},use_scripts=False)
result={{'fresh':bpy.context.scene.name,'objects':sorted(bpy.data.objects.keys())}}
"""
    state = await control(client, guard)
    if state != {"fresh": marker, "objects": ["Camera", "Cube", "Light"]}:
        raise RuntimeError(state)
    if task in ("placement", "undo"):
        await control(client, SETUP_PLACEMENT)
    if task in CHARACTER:
        await control(client, f"paths={assets!r}\n" + SETUP_RIG)
        if task in ("foot", "hand"):
            await control(client, f"foot={task == 'foot'}\n" + SETUP_CONTACT)
        if task == "export":
            await control(
                client,
                "import bpy\nad=bpy.data.objects['Armature.001'].animation_data\nad.action=ad.nla_tracks['wave'].strips[0].action\nbpy.context.scene.frame_start=0\nbpy.context.scene.frame_end=42\nresult={}",
            )


async def measure(task, side, trial, choice, clients, folder, fixture, marker, assets, render):
    ref = clients["Blender"]
    await prepare(ref, fixture, marker, task, assets)
    row = {"side": side, "task": task, "trial": trial, "pass": False, "checks": {}, "metrics": {}}
    if not choice:
        return {**row, "error": "No valid single tool call"}
    tool, arguments = choice
    row["request"] = compact({"name": tool, "arguments": arguments})
    export_path = str(fixture.parent / "model.glb")
    if task == "export":
        arguments = {**arguments, "code": f"path={export_path!r}\n" + arguments["code"]}
    then = time.perf_counter()
    reply = await clients[side].call_tool(tool, arguments)
    row["ms"] = (time.perf_counter() - then) * 1000
    row["response"] = "\n".join(c.text for c in reply.content if c.type == "text")
    answer = {}
    try:
        data = check(reply)
        if data.get("status") == "error":
            raise RuntimeError(data.get("message", "Blender error"))
        answer = data.get("result", data)
    except (ValueError, TypeError, RuntimeError) as e:
        row["error"] = str(e)[-450:]
    path = (
        str(folder / f"{task}-{side}-{trial}.png")
        if render and task in ("bevel", "table")
        else None
    )
    # Answers are JSON data and never interpolated as executable expressions.
    prefix = f"import json\ntask={task!r}\nanswer=json.loads({compact(answer)!r})\nrender_path={path!r}\n"
    if task == "export":
        prefix += f"export_path={export_path!r}\n"
    try:
        evaluation = await control(ref, prefix + JUDGE)
        row.update(evaluation)
        row["pass"] = "error" not in row and bool(row["checks"]) and all(row["checks"].values())
    except (RuntimeError, TypeError, ValueError) as e:
        row["judge_error"] = str(e)[-400:]
    if task == "export":
        Path(export_path).unlink(missing_ok=True)
    return row


async def run(folder, fixture, marker, repeats=6, jobs=None):
    folder.mkdir(exist_ok=True, parents=True)
    assets = [
        str(Path(os.environ[k]).resolve(strict=True))
        for k in ("STUDIO_CAT_GLB", "STUDIO_RABBIT_GLB")
        if os.environ.get(k)
    ]
    if jobs is None:
        jobs = [
            (task, side, trial, plan(task, side), trial == 0)
            for trial in range(repeats)
            for i, task in enumerate(CASES)
            if task not in CHARACTER or len(assets) == 2
            for side in (NAMES if (trial + i) % 2 == 0 else NAMES[::-1])
        ]
    async with AsyncExitStack() as stack:
        clients = {}
        for side in NAMES:
            client, meta = await stack.enter_async_context(session(side))
            clients[side] = client
            (folder / f"{side}.json").write_text(compact(meta))
        for side, client in clients.items():
            r = (
                await control(
                    client,
                    "import bpy\nresult={'scene':bpy.context.scene.name,'blender':bpy.app.version_string}",
                )
                if side == "Blender"
                else check(
                    await client.call_tool(
                        "execute",
                        {
                            "code": "import bpy\nresult={'scene':bpy.context.scene.name,'blender':bpy.app.version_string}"
                        },
                    ),
                    nested=True,
                )
            )
            if r["scene"] != marker:
                raise RuntimeError("Fixture mismatch")
            print(side, r["blender"], flush=True)
        with (folder / "samples.jsonl").open("x") as stream:
            for task, side, trial, choice, render in jobs:
                row = await measure(
                    task, side, trial, choice, clients, folder, fixture, marker, assets, render
                )
                print(compact(row), file=stream, flush=True)
                print(
                    task,
                    side,
                    trial,
                    row["pass"],
                    round(row.get("ms", 0), 2),
                    row.get("error", "")[-130:],
                    row.get("judge_error", "")[-130:],
                    flush=True,
                )


def main():
    with tempfile.TemporaryDirectory() as directory, disposable(Path(directory)) as inputs:
        asyncio.run(
            run(
                Path(sys.argv[1]).resolve(),
                *inputs,
                repeats=int(sys.argv[2]) if len(sys.argv) > 2 else 6,
            )
        )


if __name__ == "__main__":
    main()
