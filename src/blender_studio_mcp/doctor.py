# SPDX-License-Identifier: GPL-3.0-or-later

"""Read-only dependency and optional scene connection checks."""

import argparse
import asyncio
import json
import os
import shutil
from importlib.metadata import version
from pathlib import Path

from .catalog import catalog
from .discovery import blender_command
from .production import TASKS
from .server import backend, backend_command, check


async def diagnose(live=False):
    profile = os.environ.get("STUDIO_PROFILE", "full")
    task = os.environ.get("STUDIO_TASK", "asset")
    route = os.environ.get("STUDIO_TRANSPORT", "direct")
    binary = blender_command()
    tests = {
        "backend_installed": bool(shutil.which(backend_command())),
        "blender_binary": bool(shutil.which(binary)),
        "configuration": profile in ("full", "guided", "production")
        and (profile != "production" or task in TASKS)
        and route in ("backend", "direct"),
        "readback_worker": (Path(__file__).parent / "sdk/_readback.py").is_file(),
    }
    directory = os.environ.get("STUDIO_RECOVERY_DIR")
    keep = os.environ.get("STUDIO_RECOVERY_KEEP", "3")
    budget = os.environ.get("STUDIO_MAX_EXECUTIONS", "0")
    tests["execution_limit"] = budget.isdecimal() and len(budget) < 10
    tests["recovery_config"] = not directory or (
        Path(directory).is_absolute()
        and not Path(directory).is_symlink()
        and (not Path(directory).exists() or Path(directory).is_dir())
        and keep.isdecimal()
        and len(keep) <= 2
        and 2 <= int(keep) <= 20
    )
    report = {
        "recovery_enabled": bool(directory and os.environ.get("STUDIO_TRUSTED") == "1"),
        "version": version("blender-studio-mcp-server"),
        "sdk_functions": len(catalog()),
        "profile": profile,
        "trusted": os.environ.get("STUDIO_TRUSTED") == "1",
        "transport": route,
        "tests": tests,
    }
    if live:
        async with asyncio.timeout(30), backend() as client:
            tests["read_scene"] = bool(
                check(await client.call_tool("get_objects_summary", {}), nested=True).get(
                    "scene_name"
                )
            )
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--live", action="store_true", help="Read scene metadata via the official local server"
    )
    try:
        report = asyncio.run(diagnose(parser.parse_args(argv).live))
    except (OSError, RuntimeError, ValueError, ExceptionGroup) as exc:
        parser.exit(
            1,
            f"{type(exc).__name__}: Check STUDIO_BACKEND, BLENDER_PATH and the Blender MCP add-on port.\n",
        )
    print(json.dumps(report, indent=2))
    if not all(report["tests"].values()):
        parser.exit(
            1,
            "Check the executable paths and profile. A missing Blender binary limits CLI features.\n",
        )


if __name__ == "__main__":
    main()
