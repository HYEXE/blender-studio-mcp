"""Three-way checks, offline replay, and paired timing with an independent referee."""

import argparse
import asyncio
import hashlib
import json
import os
import tempfile
import time
from contextlib import AsyncExitStack
from itertools import permutations
from pathlib import Path

from cases import CASES, CHARACTER, plan
from common import compact
from model import PROMPTS
from paired import control, disposable, measure
from three import SIDES, connect

from blender_studio_mcp.server import check

ORDERS = tuple(permutations(SIDES[:3]))


def reviewed(path, digest):
    data = path.read_bytes()
    if not digest or hashlib.sha256(data).hexdigest() != digest:
        raise ValueError("Read every proposed call and supply the digest of the reviewed file")
    jobs = []
    keys = set()
    for line in data.splitlines():
        row = json.loads(line)
        side, task, seed = (row[k] for k in ("side", "task", "seed"))
        if (
            side not in SIDES
            or task not in PROMPTS
            or type(seed) != int
            or (side, task, seed) in keys
        ):
            raise ValueError("Invalid trial")
        keys.add((side, task, seed))
        tools = row["message"].get("tool_calls", [])
        plan_call = None
        if len(tools) == 1:
            fn = tools[0]["function"]
            allowed = (
                {"execute_blender_code", "get_object_detail_summary", "get_objects_summary"}
                if side == "Blender"
                else {"observe", "execute", "search"}
            )
            if (
                fn["name"] in allowed
                and isinstance(fn["arguments"], dict)
                and "blend_file" not in fn["arguments"]
            ):
                plan_call = (fn["name"], fn["arguments"])
        jobs.append((task, side, seed, plan_call, False))
    if not jobs:
        raise ValueError("No jobs")
    return jobs


def fixed(assets, repeats):
    return [
        (task, side, r, plan(task, "Blender" if side == "Blender" else "Studio"), r == 0)
        for r in range(repeats)
        for i, task in enumerate(CASES)
        if task not in CHARACTER or len(assets) == 2
        for side in ORDERS[(r + i) % 6]
    ]


async def feedback(client, side, task):
    # Deterministic retrieval policy. Give each side its own real documentation,
    # never a reference solution or data from another contender.
    if task == "detail":
        return {"references": [], "ms": 0}
    terms = {
        "bevel": (
            ["bpy.ops.mesh.primitive_cube_add", "bpy.types.BevelModifier.width"],
            ["modeling.box", "modeling.bevel"],
        ),
        "table": (["bpy.ops.mesh.primitive_cube_add"], ["modeling.box"]),
        "keys": (
            ["bpy.types.bpy_struct.keyframe_insert", "bpy.types.FCurve.update"],
            ["animation.action", "animation.keyframe"],
        ),
    }
    start = time.perf_counter()
    references = []
    for term in terms[task][int(side != "Blender")]:
        if side == "Blender":
            name, args = "get_python_api_docs", {"identifier": term}
        else:
            name, args = "search", {"scope": "sdk", "query": term, "limit": 1}
        r = await client.call_tool(name, args)
        references.append({"tool": name, "query": term, "data": compact(check(r))[:720]})
    return {"references": references, "ms": 1000 * (time.perf_counter() - start)}


async def compare(folder, fixture, marker, jobs, repeats, final=False):
    assets = [
        str(Path(os.environ[k]).resolve(strict=True))
        for k in ("STUDIO_CAT_GLB", "STUDIO_RABBIT_GLB")
        if os.environ.get(k)
    ]
    folder.mkdir(parents=True, exist_ok=True)
    runs = jobs if jobs is not None else fixed(assets, repeats)
    async with AsyncExitStack() as stack:
        clients = {}
        for side in SIDES:
            if side != "Blender" and not any(job[1] == side for job in runs):
                continue
            client, info = await stack.enter_async_context(connect(side))
            clients[side] = client
            (folder / f"{side}.json").write_text(compact(info))
            if side == "Guided":
                marker_data = check(await client.call_tool("observe", {"kind": "scene"}))
                if marker_data["scene_name"] != marker:
                    raise RuntimeError("Not the isolated test scene")
                continue
            name = "execute_blender_code" if side == "Blender" else "execute"
            identity = await client.call_tool(
                name,
                {
                    "code": "import bpy\nresult={'scene':bpy.context.scene.name,'blender':bpy.app.version_string}"
                },
            )
            if identity.isError or identity.structuredContent["result"]["scene"] != marker:
                raise RuntimeError("Not the isolated test scene")
            print(
                side, info["version"], identity.structuredContent["result"]["blender"], flush=True
            )
        with (folder / "samples.jsonl").open("x") as log:
            for task, side, trial, choice, render in runs:
                sample = await measure(
                    task, side, trial, choice, clients, folder, fixture, marker, assets, render
                )
                if jobs is not None:
                    # Observe actual state even after a Python failure (partial edits are possible).
                    ref = clients["Blender"]
                    state = await control(
                        ref,
                        "import bpy\nresult={'objects':sorted(bpy.context.scene.objects.keys()),'frame':bpy.context.scene.frame_current}",
                    )
                    sample["state"] = state
                    obs = (
                        ("get_objects_summary", {})
                        if side == "Blender"
                        else ("observe", {"kind": "scene"})
                    )
                    then = time.perf_counter()
                    scene = await clients[side].call_tool(*obs)
                    sample["observe_ms"] = 1000 * (time.perf_counter() - then)
                    sample["scene"] = check(scene, nested=side == "Blender")
                    if task in {"table", "bevel"} and sample["pass"]:
                        # Render only completed edits with the same camera as the scripted trial.
                        from paired import JUDGE

                        png = folder / f"{side}-{task}-{trial}.png"
                        await control(
                            ref, f"task={task!r}\nanswer={{}}\nrender_path={str(png)!r}\n" + JUDGE
                        )
                        sample["rendered"] = png.name
                    if not {"Light", "Camera", "Cube"}.issubset(state["objects"]):
                        sample["pass"] = False
                        sample["checks"]["preserved_fixture"] = False
                    if not sample["pass"] and not final:
                        sample["feedback"] = await feedback(clients[side], side, task)
                print(compact(sample), file=log, flush=True)
                print(
                    task,
                    side,
                    trial,
                    sample["pass"],
                    round(sample.get("ms", 0), 2),
                    sample.get("error", "")[-110:],
                    flush=True,
                )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--review", type=Path)
    parser.add_argument("--reviewed-sha256")
    parser.add_argument("--repeats", type=int, default=6)
    parser.add_argument(
        "--final", action="store_true", help="Do not look up more references after a retry"
    )
    args = parser.parse_args()
    jobs = reviewed(args.review, args.reviewed_sha256) if args.review else None
    with tempfile.TemporaryDirectory() as directory, disposable(Path(directory)) as inputs:
        asyncio.run(compare(args.folder.resolve(), *inputs, jobs, args.repeats, args.final))


if __name__ == "__main__":
    main()
