"""Separate transport, SDK initialization, repeated calls, and document cache costs."""

import asyncio
import sys
import tempfile
from contextlib import AsyncExitStack
from pathlib import Path

from cases import plan
from common import compact, session
from paired import disposable, measure
from three import connect


async def run(dest, fixture, identifier):
    dest.mkdir(exist_ok=True, parents=True)
    async with AsyncExitStack() as stack:
        clients = {}
        for side in ["Blender", "Previous", "Studio", "Guided", "Backend"]:
            manager = session("Studio", transport="backend") if side == "Backend" else connect(side)
            client, metadata = await stack.enter_async_context(manager)
            clients[side] = client
            print(side, metadata["start_ms"], flush=True)
        batch = {
            "steps": [
                {"op": "box", "name": "Tile", "size": [2, 1, 0.2], "location": [3, 0, 0.1]},
                {"op": "bevel", "name": "Tile", "width": 0.04, "segments": 3},
            ]
        }
        with (dest / "profiles.jsonl").open("x") as out:
            for i in range(10):
                recipes = [
                    ("Blender", plan("bevel", "Blender")),
                    ("Previous", plan("bevel", "Studio")),
                    ("Studio", plan("bevel", "Studio")),
                    ("Guided", ("execute", batch)),
                    ("Backend", plan("bevel", "Studio")),
                ]
                for side, choice in recipes[i % 5 :] + recipes[: i % 5]:
                    # Use the same caller in a fresh scene, first call and nine warm calls.
                    sample = await measure(
                        "bevel", side, i, choice, clients, dest, fixture, identifier, [], i == 0
                    )
                    if not sample["pass"]:
                        raise ValueError(sample)
                    print(compact(sample), file=out, flush=True)
        print("profiles OK")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp, disposable(Path(tmp)) as inputs:
        asyncio.run(run(Path(sys.argv[1]).resolve(), *inputs))
