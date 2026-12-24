"""Measure completed Codex turns. Never infer missing usage from text size."""

import argparse
import csv
import json
from pathlib import Path

SIDES = ("Lab", "Studio8", "Studio9")


def failed(item):
    result = item.get("result") or {}
    upstream = result.get("structured_content") or result.get("structuredContent") or {}
    return bool(
        item.get("status") != "completed"
        or item.get("error")
        or result.get("isError")
        or result.get("is_error")
        or upstream.get("status") == "error"
    )


def elapsed_union(intervals):
    total = 0.0
    end = 0.0
    for a, b in sorted(intervals):
        if b < a:
            raise ValueError("Negative duration")
        total += max(0, b - max(a, end))
        end = max(end, b)
    return total


def read(folder):
    meta = json.loads((folder / "metrics.json").read_text())
    events = [json.loads(l) for l in (folder / "events.jsonl").read_text().splitlines()]
    counts = [e["event"]["usage"] for e in events if e["event"]["type"] == "turn.completed"]
    if len(counts) != 1 or counts[0] != meta["usage"] or meta["exit"] != 0:
        raise ValueError("Need one successfully completed turn with actual usage")
    usage = counts[0]
    if (
        not 0 <= usage["cached_input_tokens"] <= usage["input_tokens"]
        or not 0 <= usage["reasoning_output_tokens"] <= usage["output_tokens"]
    ):
        raise ValueError("Inconsistent usage")
    starts = {}
    calls = []
    for event in events:
        e = event["event"]
        item = e.get("item", {})
        if item.get("type") != "mcp_tool_call":
            continue
        if item["server"] != "blender":
            raise ValueError("Another MCP was used")
        if e["type"] == "item.started":
            starts[item["id"]] = event["seconds"]
        elif e["type"] == "item.completed":
            calls.append(
                {
                    "tool": item["tool"],
                    "start": starts.pop(item["id"]),
                    "end": event["seconds"],
                    "failed": failed(item),
                }
            )
    if starts or meta.get("shell") or not calls:
        raise ValueError("Incomplete or non-MCP production")
    quality = json.loads((folder / "quality.json").read_text())
    rows = quality.pop("per_frame", [])
    row = {
        "side": meta["side"],
        "seconds": round(meta["elapsed_s"], 3),
        "mcp_s": round(elapsed_union((c["start"], c["end"]) for c in calls), 3),
        "calls": len(calls),
        "errors": sum(c["failed"] for c in calls),
        "execute_calls": sum(
            c["tool"] in ("execute", "execute_blender_code", "execute_blender_code_for_cli")
            for c in calls
        ),
        **usage,
        "uncached_input": usage["input_tokens"] - usage["cached_input_tokens"],
        "total": usage["input_tokens"] + usage["output_tokens"],
        "checks": quality["points"],
        "strict": quality["pass"],
    }
    return {
        "summary": row,
        "usage": usage,
        "calls": calls,
        "quality": quality,
        "samples": rows,
        "model": meta["model"],
        "effort": meta["effort"],
        "prompt_sha256": meta["prompt_sha256"],
        "thread": meta["thread"],
    }


def summarize(paths, output):
    results = [read(p) for p in paths]
    if len({(r["model"], r["effort"], r["prompt_sha256"]) for r in results}) != 1 or len(
        {r["thread"] for r in results}
    ) != len(results):
        raise ValueError("Expected distinct threads with identical model, effort and prompt")
    if sorted(r["summary"]["side"] for r in results) != sorted(SIDES):
        raise ValueError("Compare one session per arm")
    output.mkdir(exist_ok=True, parents=True)
    (output / "measurements.json").write_text(json.dumps(results, indent=2))
    with (output / "summary.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(results[0]["summary"]))
        writer.writeheader()
        for r in results:
            print(r["summary"])
            writer.writerow(r["summary"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.add_argument("sessions", type=Path, nargs=3)
    opt = parser.parse_args()
    summarize(opt.sessions, opt.output)
