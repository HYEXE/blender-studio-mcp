"""Independent stdio clients for the two measured packages."""

import json
import os
import sys
import time
from contextlib import asynccontextmanager
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from blender_studio_mcp.server import backend_command

ROOT = Path(__file__).resolve().parents[1]
NAMES = ("Blender", "Studio")


def compact(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


@asynccontextmanager
async def session(side, *, profile="full", transport=None, executable=None):
    env = {
        "BLENDER_MCP_HOST": "127.0.0.1",
        "STUDIO_TRANSPORT": transport or os.environ.get("STUDIO_TRANSPORT", "direct"),
        "BLENDER_MCP_PORT": os.environ.get("BLENDER_MCP_PORT", "9876"),
        "BLENDER_PATH": os.environ.get("BLENDER_PATH", "blender"),
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    if side == "Studio":
        env["STUDIO_PROFILE"] = profile
        command = sys.executable
        args = ["-B", "-m", "blender_studio_mcp.server"]
        env.update(
            STUDIO_TRUSTED="1", STUDIO_BACKEND=backend_command(), PYTHONPATH=str(ROOT / "src")
        )
        if executable:
            command, args = executable, []
            del env["PYTHONPATH"]
    else:
        command = backend_command()
        args = []
    then = time.perf_counter()
    params = StdioServerParameters(command=command, args=args, env=env)
    async with stdio_client(params) as streams, ClientSession(*streams) as client:
        info = await client.initialize()
        tools = (await client.list_tools()).tools
        init = (time.perf_counter() - then) * 1000
        yield (
            client,
            {
                "name": info.serverInfo.name,
                "version": info.serverInfo.version,
                "instructions": info.instructions or "",
                "tools": [
                    t.model_dump(mode="json", by_alias=True, exclude_none=True) for t in tools
                ],
                "start_ms": init,
            },
        )
