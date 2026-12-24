# SPDX-License-Identifier: GPL-3.0-or-later

"""Live transport for Blender Lab MCP 1.0.3's local add-on. Never replay writes."""

import asyncio
import json

from .routes import require_trust

MAX_REPLY = 16 * 1024 * 1024


async def execute_local(code, port, *, trusted, timeout=300):
    require_trust(trusted)
    if not 1024 <= port <= 65535:
        raise ValueError("Invalid BLENDER_MCP_PORT")
    request = (
        json.dumps(
            {"type": "execute", "code": code, "strict_json": False},
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode()
        + b"\x00"
    )
    async with asyncio.timeout(timeout):
        try:
            reader, writer = await asyncio.open_connection("127.0.0.1", port, limit=MAX_REPLY)
        except OSError as e:
            raise ConnectionError(
                f"Blender bridge unavailable on loopback port {port}. Check the MCP add-on."
            ) from e
        try:
            writer.write(request)
            await writer.drain()
            raw = await reader.readuntil(b"\x00")
        except (asyncio.IncompleteReadError, asyncio.LimitOverrunError, OSError) as e:
            raise ConnectionError(
                "Incomplete Blender reply. Inspect the scene before retrying."
            ) from e
        finally:
            writer.close()
            await writer.wait_closed()
    value = json.loads(raw[:-1])
    if not isinstance(value, dict) or value.get("status") not in ("ok", "error"):
        raise ValueError("Unexpected bridge reply. Inspect the scene before retrying.")
    return value
