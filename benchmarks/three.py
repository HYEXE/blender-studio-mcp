"""Capture real MCP inventories and Ollama calls. Never execute generated code here."""

import argparse
import asyncio
import json
import os
import time
from contextlib import asynccontextmanager
from pathlib import Path

from common import compact, session
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from model import MODEL, PROMPTS, RULES, request

SIDES = ("Blender", "Previous", "Studio", "Guided")
SEEDS = (41, 53, 67)


@asynccontextmanager
async def connect(side):
    if side == "Guided":
        async with session("Studio", profile="guided") as pair:
            yield pair
        return
    if side != "Previous":
        async with session(side) as pair:
            yield pair
        return
    from blender_studio_mcp.server import backend_command

    params = StdioServerParameters(
        command=os.environ["STUDIO_PREVIOUS"],
        env={
            "STUDIO_TRUSTED": "1",
            "BLENDER_MCP_PORT": os.environ.get("BLENDER_MCP_PORT", "9876"),
            "STUDIO_BACKEND": backend_command(),
            "BLENDER_PATH": os.environ.get("BLENDER_PATH", "blender"),
            "PYTHONDONTWRITEBYTECODE": "1",
        },
    )
    start = time.perf_counter()
    async with stdio_client(params) as streams, ClientSession(*streams) as client:
        info = await client.initialize()
        tools = (await client.list_tools()).tools
        if info.serverInfo.version != "0.5.0rc1":
            raise RuntimeError(info.serverInfo.version)
        yield (
            client,
            {
                "name": info.serverInfo.name,
                "version": info.serverInfo.version,
                "instructions": info.instructions,
                "tools": [
                    t.model_dump(mode="json", by_alias=True, exclude_none=True) for t in tools
                ],
                "start_ms": 1000 * (time.perf_counter() - start),
            },
        )


def generate(meta, task, seed, history=()):
    tools = [
        {
            "type": "function",
            "function": {
                "name": t["name"],
                "description": t["description"],
                "parameters": t["inputSchema"],
            },
        }
        for t in meta["tools"]
    ]
    messages = [
        {"role": "system", "content": meta["instructions"] + "\n" + RULES},
        {"role": "user", "content": PROMPTS[task]},
        *history,
    ]
    body = {
        "model": MODEL,
        "stream": False,
        "think": False,
        "tools": tools,
        "options": {"num_ctx": 12288, "num_predict": 900, "temperature": 0.2, "seed": seed},
        "messages": messages,
    }
    start = time.perf_counter()
    reply = request("chat", body)
    return {
        "task": task,
        "seed": seed,
        "wall_s": time.perf_counter() - start,
        **{
            k: reply[k]
            for k in (
                "message",
                "prompt_eval_count",
                "eval_count",
                "prompt_eval_duration",
                "eval_duration",
                "load_duration",
                "done_reason",
            )
        },
    }


async def main(folder, sides):
    folder.mkdir(parents=True, exist_ok=True)
    version = request("version")
    version["model"] = next(m for m in request("tags")["models"] if m["name"] == MODEL)
    (folder / "runtime.json").write_text(compact(version))
    request(
        "chat",
        {
            "model": MODEL,
            "stream": False,
            "think": False,
            "messages": [{"role": "user", "content": "Say OK"}],
            "options": {"num_ctx": 12288, "num_predict": 6},
        },
    )
    for side in sides:
        async with connect(side) as (_, meta):
            print(side, meta["version"], len(meta["tools"]), flush=True)
        (folder / f"{side}.json").write_text(compact(meta))
        path = folder / f"{side}.jsonl"
        seen = (
            {(x["seed"], x["task"]) for x in map(json.loads, path.read_text().splitlines())}
            if path.exists()
            else set()
        )
        with path.open("a") as stream:
            for seed in SEEDS:
                for task in PROMPTS:
                    if (seed, task) in seen:
                        continue
                    row = {"side": side, **generate(meta, task, seed)}
                    print(compact(row), file=stream, flush=True)
                    print(
                        side,
                        task,
                        seed,
                        row["prompt_eval_count"],
                        row["eval_count"],
                        round(row["wall_s"], 1),
                        flush=True,
                    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("sides", nargs="+", choices=SIDES)
    args = parser.parse_args()
    asyncio.run(main(args.folder, args.sides))
