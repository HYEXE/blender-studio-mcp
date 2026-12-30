"""One fresh Codex process, one MCP server and one disposable Blender per observation."""

import argparse
import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path

from common import ROOT, compact
from independent_results import failed
from paired import disposable

from blender_studio_mcp.server import backend_command

PROMPT = Path(__file__).with_name("workshop") / "prompt.md"


def command(
    side, workspace, model, effort, *, frozen=False, task=None, recovery=None, executable=None
):
    lab = side == "Lab"
    new = side in ("Studio9", "Studio10")
    port = os.environ["BLENDER_MCP_PORT"]
    env = {
        "BLENDER_MCP_HOST": "127.0.0.1",
        "BLENDER_MCP_PORT": port,
        "BLENDER_PATH": os.environ["BLENDER_PATH"],
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    cmd = backend_command()
    args = []
    if not lab:
        env.update(
            STUDIO_BACKEND=cmd,
            STUDIO_PROFILE="production",
            STUDIO_TRUSTED="1",
            STUDIO_TASK=task or ("interaction" if new else "asset"),
        )
        if recovery is not None:
            env["STUDIO_RECOVERY_DIR"] = str(recovery)
        if executable:
            cmd = str(executable)
        elif frozen:
            cmd = os.environ["STUDIO_CANDIDATE" if side == "Studio10" else "STUDIO_PREVIOUS"]
        elif new:
            env["PYTHONPATH"] = str(ROOT / "src")
            cmd = sys.executable
            args = ["-B", "-m", "blender_studio_mcp.server"]
        else:
            cmd = os.environ["STUDIO_PREVIOUS"]
    config = {
        "command": cmd,
        "args": args,
        "required": True,
        "startup_timeout_sec": 180,
        "tool_timeout_sec": 240,
    }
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
        model,
        "-c",
        f'model_reasoning_effort="{effort}"',
    ]
    for k, v in config.items():
        argv += ["-c", f"mcp_servers.blender.{k}={json.dumps(v)}"]
    for k, v in env.items():
        argv += ["-c", f"mcp_servers.blender.env.{k}={json.dumps(v)}"]
    return [*argv, "-"]


def run(
    folder,
    side,
    model,
    effort,
    *,
    frozen=False,
    prompt=None,
    task=None,
    recovery=None,
    executable=None,
    trace=None,
):
    folder.mkdir(parents=True, exist_ok=False)
    workspace = folder / "scene"
    workspace.mkdir()
    prompt = PROMPT.read_bytes() if prompt is None else prompt
    stats = {
        "side": side,
        "model": model,
        "effort": effort,
        "prompt_sha256": hashlib.sha256(prompt).hexdigest(),
        "calls": [],
        "usage": None,
    }
    with (
        disposable(workspace, trace=trace),
        (folder / "events.jsonl").open("x") as log,
        (folder / "stderr.log").open("x") as err,
    ):
        start = time.monotonic()
        if trace is not None:
            stats["start_monotonic"] = start
        with subprocess.Popen(
            command(
                side,
                workspace,
                model,
                effort,
                frozen=frozen,
                task=task,
                recovery=recovery,
                executable=executable,
            ),
            cwd=workspace,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=err,
        ) as proc:
            proc.stdin.write(prompt)
            proc.stdin.close()
            started = {}
            for raw in proc.stdout:
                elapsed = time.monotonic() - start
                event = json.loads(raw)
                print(compact({"seconds": elapsed, "event": event}), file=log, flush=True)
                kind = event["type"]
                item = event.get("item", {})
                if kind == "thread.started":
                    stats["thread"] = event.get("thread_id")
                if kind == "turn.completed":
                    stats["usage"] = event["usage"]
                if kind == "item.started":
                    started[item["id"]] = elapsed
                if kind == "item.completed":
                    name = item["type"]
                    if name == "mcp_tool_call":
                        stats["calls"].append(
                            {
                                "tool": item["tool"],
                                "server": item["server"],
                                "status": item.get("status"),
                                "error": failed(item),
                                "ms": round((elapsed - started[item["id"]]) * 1000, 2)
                                if item["id"] in started
                                else None,
                            }
                        )
                    elif name == "command_execution":
                        stats["shell"] = True
                print(
                    round(elapsed, 2),
                    kind,
                    item.get("type", ""),
                    item.get("tool", ""),
                    item.get("status", ""),
                    flush=True,
                )
            stats["exit"] = proc.wait()
        stats["elapsed_s"] = time.monotonic() - start
        stats["files"] = {
            p.name: p.stat().st_size
            for p in workspace.iterdir()
            if p.name
            in (
                "workshop.blend",
                "workshop.glb",
                "scene.blend",
                "scene.glb",
                "preview.png",
                "hero.png",
                "macro.png",
            )
        }
        (folder / "metrics.json").write_text(json.dumps(stats, indent=2))
        print(stats["usage"], stats["files"], flush=True)
        if stats["exit"] or not stats["usage"]:
            raise RuntimeError("Incomplete Codex session. Inspect event log.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("side", choices=["Lab", "Studio8", "Studio9"])
    parser.add_argument("--model", required=True)
    parser.add_argument("--effort", default="high")
    opt = parser.parse_args()
    run(opt.folder.resolve(), opt.side, opt.model, opt.effort)
