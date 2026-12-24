"""Run one new Astra thread against one isolated scene. Consumes Codex quota."""

import argparse
import asyncio
import hashlib
import json
import os
import subprocess
from pathlib import Path

from astra import MODEL, verify
from common import session
from independent import PROMPT, run

ROOT = Path(__file__).with_name("suite")
DOMAINS = ("character", "architecture", "product", "environment")
VERSIONS = {"Lab": "1.0.3", "RC1": "1.0.0rc1", "RC2": "1.0.0rc2"}


def brief(domain):
    if domain == "character":
        return PROMPT.read_bytes()
    if domain not in DOMAINS:
        raise ValueError("Unknown domain")
    return (ROOT / (domain + ".md")).read_bytes() + b"\n" + (ROOT / "common.md").read_bytes()


def launch(root, arm, domain, trial):
    prompt = brief(domain)
    path = root.resolve() / f"{domain}-{arm}-{trial}"
    exe = None
    if arm == "Lab":
        version = asyncio.run(verify("Lab"))
    else:
        exe = os.environ["STUDIO_CANDIDATE" if arm == "RC2" else "STUDIO_PREVIOUS"]

        async def check():
            async with session("Studio", profile="production", executable=exe) as (_, meta):
                return meta["version"]

        version = asyncio.run(check())
    if version != VERSIONS[arm]:
        raise RuntimeError("Wrong installed version")
    info = {
        "version": version,
        "round": trial,
        "domain": domain,
        "model": MODEL,
        "cli": subprocess.check_output(["codex", "--version"], text=True).strip(),
        "prompt_sha256": hashlib.sha256(prompt).hexdigest(),
    }
    print(path.name, info, flush=True)
    try:
        run(
            path,
            arm,
            MODEL,
            "high",
            frozen=True,
            prompt=prompt,
            task="interaction" if domain == "character" else "asset",
            recovery=path / "recovery" if arm == "RC2" else None,
            executable=exe,
        )
    finally:
        if (path / "metrics.json").is_file():
            with (path / "arm.json").open("x") as record:
                json.dump(info, record)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("arm", choices=VERSIONS)
    p.add_argument("domain", choices=DOMAINS)
    p.add_argument("trial", type=int, choices=(1, 2, 3))
    a = p.parse_args()
    launch(a.root, a.arm, a.domain, a.trial)
