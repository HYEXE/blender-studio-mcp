"""Counterbalanced one-call Codex experiment. Running the experiment consumes real quota."""

import argparse
import asyncio
import base64
import hashlib
import io
import json
import subprocess
import sys
import time
from pathlib import Path

from mcp import types
from mcp.server.lowlevel import Server
from mcp.server.stdio import stdio_server
from PIL import Image

from blender_studio_mcp.previews import thumbnail

MODES = ("text", "native", "preview")
SOURCES = ("thumbnail", "desk")
PROMPT = "Call the fixture tool fetch_frame exactly once with empty arguments. Do not use any other tools, local files or shell. Do not describe or transcribe the response. Once the tool returns, reply with exactly OK."
DISPLAY_PROMPT = """Use the one available fixture fetch_frame tool exactly once, with empty arguments. In the same functions.exec call, make the returned block visible to yourself: if the first content block is an image, use image(block); for a text block, use text(block.text) unchanged. Do not decode text, abbreviate it yourself or use any other tools, shell or files. After this single tool call, respond with exactly one of CUBE, DESK, OTHER or TEXT. Select TEXT if you see encoded text instead of an image, otherwise classify the image."""
MODEL = "gpt-6.3-astra"


def digest(b):
    return hashlib.sha256(b).hexdigest()


def source(label):
    if label not in SOURCES:
        raise ValueError("Unexpected fixture")
    raw = (Path(__file__).resolve().parents[1] / "docs" / (label + ".png")).read_bytes()
    # Keep original compressed pixels. No workstation identifiers in either arm.
    out = bytearray(raw[:8])
    pos = 8
    while pos < len(raw):
        n = int.from_bytes(raw[pos : pos + 4], "big") + 12
        if raw[pos + 4 : pos + 8] not in (b"tEXt", b"zTXt", b"iTXt", b"eXIf", b"tIME"):
            out.extend(raw[pos : pos + n])
        pos += n
    return bytes(out)


def block(label, mode):
    raw = source(label)
    encoded = base64.b64encode(raw).decode()
    if mode == "preview":
        return thumbnail(raw)
    if mode == "text":
        return types.TextContent(type="text", text=encoded)
    if mode == "native":
        return types.ImageContent(type="image", data=encoded, mimeType="image/png")
    raise ValueError("Unknown mode")


async def serve(label, mode):
    server = Server("fixture", version="1.0.0")

    @server.list_tools()
    async def tools():
        return [
            types.Tool(
                name="fetch_frame",
                description="Return the fixed reference frame once.",
                inputSchema={"type": "object", "properties": {}, "additionalProperties": False},
                annotations=types.ToolAnnotations(readOnlyHint=True),
            )
        ]

    @server.call_tool()
    async def call(name, arguments):
        if name != "fetch_frame" or arguments:
            raise ValueError("Use fetch_frame with empty input")
        return [block(label, mode)]

    async with stdio_server() as streams:
        await server.run(*streams, server.create_initialization_options())


def schedule():
    for n in range(3):
        for label in SOURCES if n % 2 == 0 else SOURCES[::-1]:
            for mode in MODES[n:] + MODES[:n]:
                yield label, mode, n + 1


def measure(root, label, mode, n, *, display=False):
    prompt = DISPLAY_PROMPT if display else PROMPT
    folder = root / f"{label}-{mode}-{n}"
    folder.mkdir(parents=True, exist_ok=False)
    workspace = folder / "scratch"
    workspace.mkdir()
    argv = [
        "codex",
        "exec",
        "--json",
        "--ephemeral",
        "--ignore-user-config",
        "--no-subagents",
        "--skip-git-repo-check",
        "--approve-for-me",
        "--cd",
        str(workspace),
        "--model",
        MODEL,
        "-c",
        'model_reasoning_effort="high"',
    ]
    spec = {
        "command": sys.executable,
        "args": ["-B", str(Path(__file__).resolve()), "--serve", label, mode],
        "required": True,
        "startup_timeout_sec": 90,
    }
    for key, value in spec.items():
        argv.extend(["-c", f"mcp_servers.fixture.{key}={json.dumps(value)}"])
    then = time.monotonic()
    with (folder / "events.jsonl").open("xb") as stream, (folder / "stderr.log").open("xb") as err:
        result = subprocess.run(
            [*argv, "-"],
            cwd=workspace,
            input=prompt.encode(),
            stdout=stream,
            stderr=err,
            check=False,
        )
    meta = {
        "exit": result.returncode,
        "seconds": time.monotonic() - then,
        "model": MODEL,
        "effort": "high",
        "prompt": digest(prompt.encode()),
        "cli": subprocess.check_output(["codex", "--version"], text=True).strip(),
        "source": digest(source(label)),
    }
    (folder / "meta.json").write_text(json.dumps(meta))
    print(folder.name, result.returncode, flush=True)


def read(root, label, mode, n, *, display=False):
    prompt = DISPLAY_PROMPT if display else PROMPT
    folder = root / f"{label}-{mode}-{n}"
    meta = json.loads((folder / "meta.json").read_text())
    events = [
        json.loads(line)
        for line in (folder / "events.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    threads = [e["thread_id"] for e in events if e["type"] == "thread.started"]
    usage = [e["usage"] for e in events if e["type"] == "turn.completed"]
    items = [e["item"] for e in events if e["type"] == "item.completed"]
    calls = [i for i in items if i["type"] == "mcp_tool_call"]
    valid = (
        not meta["exit"]
        and len(threads) == len(calls) == len(usage) == 1
        and not any(i["type"] == "command_execution" for i in items)
    )
    message = [
        i.get("text", "").strip()
        for i in items
        if i["type"] == "agent_message" and i.get("phase") == "final_answer"
    ]
    expected = block(label, mode)
    raw = base64.b64decode(expected.text if mode == "text" else expected.data)
    if valid:
        call = calls[0]
        payload = (call.get("result") or {}).get("content", [])
        valid = (
            call["server"] == "fixture"
            and call["tool"] == "fetch_frame"
            and not call.get("arguments")
            and call.get("status") == "completed"
            and not call.get("error")
            and len(payload) == 1
            and payload[0]["type"] == expected.type
        )
    if (
        not valid
        or meta["source"] != digest(source(label))
        or meta["prompt"] != digest(prompt.encode())
        or meta["model"] != MODEL
        or meta["effort"] != "high"
    ):
        raise ValueError(f"Inspect telemetry {folder.name}")
    actual = payload[0].get("text" if mode == "text" else "data", "")
    expected_data = expected.text if mode == "text" else expected.data
    with Image.open(io.BytesIO(raw)) as image:
        size = list(image.size)
    u = usage[0]
    return {
        **meta,
        "label": label,
        "mode": mode,
        "trial": n,
        "size": size,
        "bytes": len(raw),
        "encoded_len": len(expected_data),
        "event_len": len(actual),
        "event_matches": actual == expected_data,
        "frame": digest(raw),
        "thread": digest(threads[0].encode()),
        "display": display,
        "answer": message[0]
        if len(message) == 1 and message[0] in ("OK", "CUBE", "DESK", "OTHER", "TEXT")
        else "unexpected",
        "ok": message
        == [
            ("TEXT" if mode == "text" else "CUBE" if label == "thumbnail" else "DESK")
            if display
            else "OK"
        ],
        **u,
        "uncached": u["input_tokens"] - u["cached_input_tokens"],
        "total": u["input_tokens"] + u["output_tokens"],
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument("--serve", nargs=2)
    group.add_argument("--run", type=Path)
    group.add_argument("--report", type=Path)
    p.add_argument("--display", action="store_true")
    a = p.parse_args()
    if a.serve:
        asyncio.run(serve(*a.serve))
    elif a.run:
        for case in schedule():
            measure(a.run.resolve(), *case, display=a.display)
    else:
        rows = [read(a.report, *case, display=a.display) for case in schedule()]
        if len({r["thread"] for r in rows}) != 18 or len({r["cli"] for r in rows}) != 1:
            raise ValueError("Need 18 independent sessions and one CLI")
        print(json.dumps(rows, indent=2))
