"""Generate tool choices via local Ollama. Never execute the generated code here."""

import asyncio
import json
import sys
import time
import urllib.request
from pathlib import Path

from common import NAMES, compact, session

PROMPTS = {
    "detail": "Get Cube's object detail summary including transforms, data, collections and modifiers. Do not modify anything.",
    "bevel": "Create a new object called Tile at (3, 0, 0.1) with mesh dimensions (2, 1, 0.2), scale (1,1,1) and a non-applied bevel modifier of width 0.04 with 3 segments. Return its name.",
    "table": "Create a new table. Make a box named Top of size (1.6,0.8,0.08) centered at (3,0,0.76). Add four box legs of size (0.08,0.08,0.72) at x=3±0.68, y=±0.3, z=0.36. Name each with prefix Leg. Return the new object names.",
    "keys": "Animate Cube's location in its own action named Slide from (0,0,0) at frame 1 to (4,0,0) at frame 21 using linear interpolation. Return the action name.",
}
RULES = """This is a disposable, local Blender 5.3.1 test. Scene already inspected: Object Mode, default Cube (2x2x2) selected at origin, Camera and Light, no animation. Use exactly one live MCP tool call to complete the request. Do not ask questions or output prose. You can use Blender Python if needed. Assign a dict to result when executing code. Do not access files, network, external processes, or remove objects."""
URL = "http://127.0.0.1:11434/api/"
MODEL = "qwen3.5:9b"


def request(path, body=None):
    data = compact(body).encode() if body else None
    req = urllib.request.Request(
        URL + path, data=data, headers={"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(req, timeout=360) as reply:
        return json.load(reply)


async def main(folder):
    folder.mkdir(parents=True, exist_ok=True)
    schema = {}
    for side in NAMES:
        async with session(side) as (_, meta):
            schema[side] = meta
            (folder / f"{side}.json").write_text(compact(meta))
    version = request("version")
    version["model"] = next(m for m in request("tags")["models"] if m["name"] == MODEL)
    (folder / "runtime.json").write_text(compact(version))
    # Warm the model without either tool set.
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
    with (folder / "generations.jsonl").open("x") as log:
        for trial, seed in enumerate([41, 53, 67]):
            for i, (task, prompt) in enumerate(PROMPTS.items()):
                for side in NAMES if (trial + i) % 2 == 0 else NAMES[::-1]:
                    meta = schema[side]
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
                    body = {
                        "model": MODEL,
                        "stream": False,
                        "think": False,
                        "tools": tools,
                        "options": {
                            "num_ctx": 12288,
                            "num_predict": 900,
                            "temperature": 0.2,
                            "seed": seed,
                        },
                        "messages": [
                            {"role": "system", "content": meta["instructions"] + "\n" + RULES},
                            {"role": "user", "content": prompt},
                        ],
                    }
                    then = time.perf_counter()
                    reply = request("chat", body)
                    row = {
                        "task": task,
                        "seed": seed,
                        "side": side,
                        "wall_s": time.perf_counter() - then,
                    }
                    for key in (
                        "prompt_eval_count",
                        "eval_count",
                        "total_duration",
                        "load_duration",
                        "prompt_eval_duration",
                        "eval_duration",
                        "done_reason",
                        "message",
                    ):
                        row[key] = reply.get(key)
                    print(compact(row), file=log, flush=True)
                    print(
                        seed,
                        task,
                        side,
                        row["prompt_eval_count"],
                        row["eval_count"],
                        round(row["wall_s"], 2),
                        flush=True,
                    )


if __name__ == "__main__":
    asyncio.run(main(Path(sys.argv[1])))
