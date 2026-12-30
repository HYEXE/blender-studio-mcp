"""Launch one isolated product benchmark. Each call consumes real Codex quota."""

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

BASE = Path(__file__).with_name("products")
TASKS = ("watch", "headphones", "camera", "perfume", "wheel")


def brief(task):
    if task not in TASKS:
        raise ValueError("Unknown product")
    if task == "camera":
        return (BASE.parent / "photo/brief.md").read_bytes()
    return (BASE / (task + ".md")).read_bytes() + b"\n" + (BASE / "common.md").read_bytes()


VERSIONS = {"Lab": "1.0.3", "RC5": "1.0.0rc5", "V1": "1.0.0"}


async def identify(arm, exe):
    if arm == "Lab":
        return await verify("Lab")
    async with session("Studio", profile="production", executable=exe) as (_, meta):
        return meta["version"]


def launch(root, arm, task, trial):
    path = root.resolve() / f"{task}-{arm}-{trial}"
    exe = (
        None
        if arm == "Lab"
        else os.environ["STUDIO_PREVIOUS" if arm == "RC5" else "STUDIO_CANDIDATE"]
    )
    version = asyncio.run(identify(arm, exe))
    if version != VERSIONS[arm]:
        raise RuntimeError(f"Wrong version {version} for {arm}")
    prompt = brief(task)
    info = {
        "version": version,
        "round": trial,
        "task": task,
        "model": MODEL,
        "cli": subprocess.check_output(["codex", "--version"], text=True).strip(),
        "prompt_sha256": hashlib.sha256(prompt).hexdigest(),
    }
    if path.exists():
        raise FileExistsError(path)
    print(path.name, info, flush=True)
    try:
        run(
            path,
            arm,
            MODEL,
            "high",
            frozen=True,
            prompt=prompt,
            task="asset",
            executable=exe,
            trace=BASE / "trace.py",
        )
    finally:
        if path.is_dir():
            with (path / "arm.json").open("x") as record:
                json.dump(info, record)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("arm", choices=VERSIONS)
    p.add_argument("task", choices=TASKS)
    p.add_argument("trial", type=int, choices=(1, 2, 3))
    a = p.parse_args()
    launch(a.root, a.arm, a.task, a.trial)
