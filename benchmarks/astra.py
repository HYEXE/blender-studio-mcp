"""One isolated, pinned arm for the 1.0 repeated comparison. Uses actual Codex quota."""

import argparse
import asyncio
import hashlib
import json
import os
import shutil
import subprocess
from pathlib import Path

from common import session
from independent import PROMPT, run

from blender_studio_mcp.server import backend_command

MODEL = "gpt-6.3-astra"
ARMS = {"Lab": "1.0.3", "Studio9": "0.9.0rc1", "Studio10": "1.0.0rc1"}


async def verify(side):
    command = (
        backend_command()
        if side == "Lab"
        else os.environ["STUDIO_PREVIOUS" if side == "Studio9" else "STUDIO_CANDIDATE"]
    )
    if not shutil.which(command):
        raise RuntimeError("Install the arm in a separate environment")
    if side == "Lab":
        binary = Path(shutil.which(command)).resolve()
        python = binary.with_name("python")
        version = (
            await asyncio.to_thread(
                subprocess.check_output,
                [
                    str(python),
                    "-I",
                    "-c",
                    "from importlib.metadata import version;print(version('blender-mcp'))",
                ],
                text=True,
            )
        ).strip()
    else:
        async with session("Studio", profile="production", executable=command) as (_, info):
            version = info["version"]
    if version != ARMS[side]:
        raise RuntimeError(f"Expected {ARMS[side]}, got {version}")
    return version


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("side", choices=ARMS)
    p.add_argument("trial", type=int, choices=(1, 2, 3))
    opt = p.parse_args()
    folder = opt.root.resolve() / f"{opt.side}-{opt.trial}"
    version = asyncio.run(verify(opt.side))
    print(opt.side, version, MODEL, hashlib.sha256(PROMPT.read_bytes()).hexdigest(), flush=True)
    run(folder, opt.side, MODEL, "high", frozen=True)
    (folder / "arm.json").write_text(
        json.dumps(
            {
                "version": version,
                "round": opt.trial,
                "cli": subprocess.check_output(["codex", "--version"], text=True).strip(),
            }
        )
    )


if __name__ == "__main__":
    main()
