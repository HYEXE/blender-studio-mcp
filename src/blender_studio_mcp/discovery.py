# SPDX-License-Identifier: GPL-3.0-or-later
"""Find local tools without installing or changing either application."""

import os
import shutil
import sys
from pathlib import Path


def backend_command() -> str:
    if configured := os.environ.get("STUDIO_BACKEND"):
        return configured
    name = "blender-mcp.exe" if os.name == "nt" else "blender-mcp"
    return shutil.which(name) or str(Path.home() / ".local/bin" / name)


def candidates():
    home = Path.home()
    if sys.platform == "darwin":
        for root in (
            Path("/Applications"),
            home / "Applications",
            home / "Library/Application Support/Steam/steamapps/common/Blender",
        ):
            yield root / "Blender.app/Contents/MacOS/Blender"
    elif sys.platform == "win32":
        root = Path(os.environ.get("ProgramFiles", r"C:\Program Files"))
        yield from sorted((root / "Blender Foundation").glob("Blender */blender.exe"), reverse=True)
        steam = Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"))
        yield steam / "Steam/steamapps/common/Blender/blender.exe"
    else:
        yield Path("/snap/bin/blender")
        yield home / ".local/share/Steam/steamapps/common/Blender/blender"


def blender_command() -> str:
    if configured := os.environ.get("BLENDER_PATH") or shutil.which("blender"):
        return configured
    return next((str(p) for p in candidates() if p.is_file() and os.access(p, os.X_OK)), "blender")
