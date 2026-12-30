# SPDX-License-Identifier: GPL-3.0-or-later
"""Register an isolated read-only server with the selected client."""

import argparse
import json
import os
import shutil
import subprocess
import sys
import tomllib
from importlib.metadata import version
from pathlib import Path

from .discovery import backend_command, blender_command

NAME = "blender-studio"


def configuration(local=False):
    env = {"STUDIO_TRUSTED": "0"}
    for key, binary in (("STUDIO_BACKEND", backend_command()), ("BLENDER_PATH", blender_command())):
        path = shutil.which(binary)
        if not path:
            raise ValueError(
                f"Cannot find {binary}. Install Blender and Blender Lab MCP or set {key}."
            )
        env[key] = os.path.abspath(path)
    if port := os.environ.get("BLENDER_MCP_PORT"):
        if not 1024 <= int(port) <= 65535:
            raise ValueError("Invalid BLENDER_MCP_PORT")
        env["BLENDER_MCP_PORT"] = port
    if local:
        return {
            "command": sys.executable,
            "args": ["-I", "-m", "blender_studio_mcp.server"],
            "env": env,
        }
    uvx = shutil.which("uvx")
    if not uvx:
        raise ValueError("Install uv and put uvx on PATH.")
    return {
        "command": os.path.abspath(uvx),
        "args": [f"blender-studio-mcp-server@{version('blender-studio-mcp-server')}"],
        "env": env,
    }


def register(client, config):
    cli = shutil.which(client)
    if not cli:
        raise ValueError(f"Install the {client} CLI or choose --client json.")
    args = [cli, "mcp", "add"]
    if client == "codex":
        root = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
        path = root / "config.toml"
        if path.exists() and NAME in tomllib.loads(path.read_text(encoding="utf-8")).get(
            "mcp_servers", {}
        ):
            raise ValueError(f"{NAME} already exists in Codex. Keep it or remove it manually.")
    else:
        args.extend(["--scope", "user"])
    args.append(NAME)
    for key, value in config["env"].items():
        args.extend(["--env", f"{key}={value}"])
    subprocess.run([*args, "--", config["command"], *config["args"]], check=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--client", choices=["codex", "claude", "json"], required=True)
    parser.add_argument(
        "--dry-run", action="store_true", help="Print configuration without writing"
    )
    parser.add_argument(
        "--local", action="store_true", help="Keep using this Python installation instead of uvx"
    )
    options = parser.parse_args(argv)
    try:
        config = configuration(options.local)
        if options.client == "json" or options.dry_run:
            print(json.dumps({"mcpServers": {NAME: config}}, indent=2))
            return
        register(options.client, config)
    except subprocess.CalledProcessError:
        parser.exit(1, "Client registration failed. Check the client message above.\n")
    except (OSError, ValueError) as exc:
        parser.exit(1, f"{exc}\n")
    print(
        "Start the Blender Lab bridge, restart your client and ask for a read-only scene summary."
    )
