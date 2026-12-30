"""Launch one isolated camera benchmark. Each call consumes real Codex quota."""

import argparse
import asyncio
import hashlib
import json
import os
import subprocess
from pathlib import Path

from astra import MODEL, verify
from common import session
from independent import run

BRIEF = Path(__file__).with_name("photo") / "brief.md"
VERSIONS = {"Lab": "1.0.3", "RC2": "1.0.0rc2", "RC3": "1.0.0rc3"}


async def identify(arm, exe):
    if arm == "Lab":
        return await verify("Lab")
    async with session("Studio", profile="production", executable=exe) as (_, meta):
        return meta["version"]


def launch(root, arm, trial):
    path = root.resolve() / f"{arm}-{trial}"
    exe = (
        None
        if arm == "Lab"
        else os.environ["STUDIO_PREVIOUS" if arm == "RC2" else "STUDIO_CANDIDATE"]
    )
    version = asyncio.run(identify(arm, exe))
    if version != VERSIONS[arm]:
        raise RuntimeError(f"Wrong version {version} for {arm}")
    prompt = BRIEF.read_bytes()
    info = {
        "version": version,
        "round": trial,
        "model": MODEL,
        "cli": subprocess.check_output(["codex", "--version"], text=True).strip(),
        "prompt_sha256": hashlib.sha256(prompt).hexdigest(),
    }
    if path.exists():
        raise FileExistsError(path)
    print(path.name, info, flush=True)
    try:
        run(path, arm, MODEL, "high", frozen=True, prompt=prompt, task="asset", executable=exe)
    finally:
        if path.is_dir():
            with (path / "arm.json").open("x") as record:
                json.dump(info, record)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("arm", choices=VERSIONS)
    p.add_argument("trial", type=int, choices=(1, 2, 3))
    a = p.parse_args()
    launch(a.root, a.arm, a.trial)
