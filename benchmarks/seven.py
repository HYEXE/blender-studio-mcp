"""Replay Codex-authored calls, no model service. First pass plus balanced repeats."""

import argparse
import asyncio
import os
import tempfile
import time
from contextlib import AsyncExitStack
from pathlib import Path

from common import compact, session
from holdout import PROMPTS, proposal
from paired import control, disposable, prepare

from blender_studio_mcp.server import check

SIDES = ("Lab", "Full6", "Full7", "Guided6", "Guided7")
JUDGE = Path(__file__).with_name("inspect_seven.py").read_text()


async def benchmark(folder, fixture, marker):
    folder.mkdir(parents=True, exist_ok=True)
    async with AsyncExitStack() as stack:
        clients = {}
        for side in SIDES:
            client, meta = await stack.enter_async_context(
                session(
                    "Blender" if side == "Lab" else "Studio",
                    profile="guided" if side.startswith("Guided") else "full",
                    executable=os.environ["STUDIO_PREVIOUS"] if side.endswith("6") else None,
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
                identity = check(await client.call_tool("observe", {"kind": "scene"}))
            if identity["scene_name"] != marker:
                raise RuntimeError("Wrong scene")
            print(side, meta["version"], len(meta["tools"]), flush=True)
        with (folder / "samples.jsonl").open("x") as log:
            for trial in range(len(SIDES)):
                for index, task in enumerate(PROMPTS):
                    start = (index + trial) % len(SIDES)
                    for side in SIDES[start:] + SIDES[:start]:
                        ref = clients["Lab"]
                        await prepare(ref, fixture, marker, task, [])
                        tool, args = proposal(side, task)
                        row = {
                            "trial": trial,
                            "task": task,
                            "side": side,
                            "request": compact({"name": tool, "arguments": args}),
                        }
                        then = time.perf_counter()
                        reply = await clients[side].call_tool(tool, args)
                        row["ms"] = (time.perf_counter() - then) * 1000
                        row["response"] = "\n".join(
                            c.text for c in reply.content if c.type == "text"
                        )
                        try:
                            check(reply, nested=side == "Lab")
                        except (TypeError, RuntimeError) as exc:
                            row["error"] = str(exc)[-300:]
                        preview = (
                            str(folder / f"{task}-{side}.png")
                            if trial == 0 and task in {"signal", "spin", "place"}
                            else None
                        )
                        try:
                            row.update(
                                await control(ref, f"task={task!r}\npreview={preview!r}\n" + JUDGE)
                            )
                        except (RuntimeError, TypeError) as exc:
                            row["judge_error"] = str(exc)[-320:]
                        row["pass"] = (
                            "error" not in row
                            and bool(row.get("checks"))
                            and all(row["checks"].values())
                        )
                        print(compact(row), file=log, flush=True)
                        if not trial or not row["pass"]:
                            print(
                                trial,
                                task,
                                side,
                                row["pass"],
                                row.get("error", ""),
                                row.get("judge_error", ""),
                                flush=True,
                            )
        with (folder / "lookup.jsonl").open("x") as log:
            for side in ("Full6", "Full7"):
                for i in range(4):
                    start = time.perf_counter()
                    answer = check(
                        await clients[side].call_tool(
                            "search", {"scope": "symbol", "query": "bpy.types.Object.location"}
                        )
                    )
                    print(
                        compact(
                            {
                                "side": side,
                                "trial": i,
                                "ms": (time.perf_counter() - start) * 1000,
                                "data": answer,
                            }
                        ),
                        file=log,
                        flush=True,
                    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as directory, disposable(Path(directory)) as inputs:
        asyncio.run(benchmark(args.folder.resolve(), *inputs))
