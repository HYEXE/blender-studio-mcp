"""Replay only operator-reviewed single-call proposals on a disposable fixture.

Read the entire input before passing its SHA256. The digest only binds that
review to a file. It does not evaluate code safety. Never run untrusted input.
"""

import argparse
import asyncio
import hashlib
import json
import tempfile
from pathlib import Path

from model import PROMPTS
from paired import disposable, run


def jobs(data):
    seen = set()
    for line in data.splitlines():
        item = json.loads(line)
        side, task, seed = (item[k] for k in ("side", "task", "seed"))
        key = (side, task, seed)
        if (
            task not in PROMPTS
            or side not in ("Blender", "Studio")
            or type(seed) != int
            or key in seen
        ):
            raise ValueError("Invalid or duplicate trial")
        seen.add(key)
        proposals = item["message"].get("tool_calls", [])
        choice = None
        if len(proposals) == 1:
            call = proposals[0]["function"]
            permitted = {
                "Blender": {
                    "execute_blender_code",
                    "get_object_detail_summary",
                    "get_objects_summary",
                },
                "Studio": {"execute", "observe"},
            }
            if (
                call["name"] in permitted[side]
                and isinstance(call["arguments"], dict)
                and "blend_file" not in call["arguments"]
            ):
                choice = (call["name"], call["arguments"])
        yield task, side, seed, choice, False


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("input", type=Path)
    parser.add_argument("--reviewed-sha256", required=True)
    args = parser.parse_args()
    data = args.input.read_bytes()
    if hashlib.sha256(data).hexdigest() != args.reviewed_sha256:
        raise ValueError("Input does not match reviewed file")
    trials = list(jobs(data))
    if not trials:
        raise ValueError("No trials")
    with tempfile.TemporaryDirectory() as directory, disposable(Path(directory)) as inputs:
        asyncio.run(run(args.output.resolve(), *inputs, jobs=trials))


if __name__ == "__main__":
    main()
