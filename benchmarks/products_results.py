"""Reconcile product measurements. Run offline. Never submit or replay code."""

import argparse
import csv
import hashlib
import json
import re
from collections import Counter
from itertools import pairwise
from pathlib import Path
from statistics import mean, median, stdev

from photo_results import CHECKS, read_trial, sha
from products.adoption import analyze
from products.spec import TESTS
from products_run import TASKS, VERSIONS, brief

COMMON = ("blend", "parts", "ground", "studio", "cameras", "framing", "cycles")
PHASES = ("non_mcp_s", "inspect_s", "execute_other_s", "preview_s", "full_render_s", "save_s")
FIELDS = (
    "seconds",
    "mcp_seconds",
    *PHASES,
    "after_timeout_s",
    "calls",
    "errors",
    "renders",
    "full_renders",
    "saves",
    "total",
    "input_tokens",
    "cached_input_tokens",
    "output_tokens",
    "reasoning_output_tokens",
    "uncached_plus_output",
    "checks",
)


def durations(folder):
    """Partition the union of CLI tool spans at every callback boundary."""
    meta = json.loads((folder / "metrics.json").read_text())
    start = meta["start_monotonic"]
    timings = (folder / "timing.jsonl").read_text().splitlines()
    if json.loads(timings[0])[0] != "ready":
        raise ValueError("Missing timing probe")
    spans = []
    calls = {}
    timeouts = []
    pending = {}
    names = set()
    with (folder / "events.jsonl").open(encoding="utf-8") as lines:
        for line in lines:
            e = json.loads(line)
            it = e["event"].get("item", {})
            if it.get("type") != "mcp_tool_call":
                continue
            key = it["id"]
            if e["event"]["type"] == "item.started":
                calls[key] = e["seconds"]
            if e["event"]["type"] == "item.completed":
                mode = "execute_other_s" if it["tool"].startswith("execute") else "inspect_s"
                spans.append((calls.pop(key), e["seconds"], mode))
                if it.get("status") == "failed" and "timed out awaiting tools/call" in str(
                    it.get("error")
                ):
                    timeouts.append(e["seconds"])
                code = it.get("arguments", {}).get("code", "")
                aliases = {"product", *re.findall(r"\b(\w+)\s*=\s*studio\.product\b(?!\.)", code)}
                names.update(n for k, n in re.findall(r"\b(\w+)\.(\w+)\s*\(", code) if k in aliases)
    if calls:
        raise ValueError("Incomplete tool interval")
    n = Counter()
    for line in timings[1:]:
        kind, now, w, h, pct = json.loads(line)
        stage = "save" if kind.startswith("save") else "render"
        if kind in {"save_pre", "render_init"}:
            if stage in pending:
                raise ValueError("Overlapping callbacks")
            pending[stage] = (now - start, (w * pct // 100, h * pct // 100))
        else:
            begin, size = pending.pop(stage)
            n[stage + "s"] += 1
            label = "save_s"
            if stage == "render":
                full = size == (960, 640)
                label = "full_render_s" if full else "preview_s"
                n["full_renders"] += full
            if now - start < begin:
                raise ValueError("Reversed stage")
            spans.append((begin, now - start, label))
    if pending:
        raise ValueError("Incomplete Blender callbacks")
    result = split(spans, meta["elapsed_s"], timeouts=timeouts)
    result.update({k: n[k] for k in ("renders", "full_renders", "saves")})
    result["product_mentions"] = " ".join(sorted(names))
    return result


def split(spans, elapsed, *, timeouts=None):
    # Priority gives nested Blender events exclusive time. Avoid counting overlapped tools twice.
    cuts = sorted({0, elapsed, *[max(0, min(elapsed, t)) for a, b, _ in spans for t in (a, b)]})
    totals = Counter()
    outside = 0
    for lo, hi in pairwise(cuts):
        active = {k for a, b, k in spans if a < hi and b > lo}
        if not active.intersection(("execute_other_s", "inspect_s")):
            if not active:
                totals["non_mcp_s"] += hi - lo
                continue
            # Only a recorded in-flight callback spanning an actual MCP timeout
            # can outlive a tool. Charge its uncovered portion to Blender once.
            if not timeouts or not any(
                a <= end <= lo and b >= hi and k in PHASES[3:]
                for end in timeouts
                for a, b, k in spans
            ):
                raise ValueError("Blender timer outside CLI tool spans")
            outside += hi - lo
        totals[max(active, key=PHASES.index)] += hi - lo
    result = {k: round(totals[k], 4) for k in PHASES}
    if timeouts is not None:
        result["after_timeout_s"] = round(outside, 4)
    return result


def collect(folder, task, side, trial):
    checks = CHECKS if task == "camera" else COMMON + TESTS[task]
    rec = read_trial(
        folder, side, trial, VERSIONS[side], hashlib.sha256(brief(task)).hexdigest(), checks
    )
    if rec["setup"]["task"] != task:
        raise ValueError("Task mismatch")
    rec["timing_hash"] = sha(folder / "timing.jsonl")
    row = rec["summary"]
    row.update(task=task, **durations(folder))
    evidence = analyze(folder)
    rec["auto_correction"] = evidence
    row.update(auto_enabled=evidence["enabled"], auto_evidence=evidence["verified_by"])
    if abs(sum(row[x] for x in PHASES) - row["seconds"]) > 0.002:
        raise ValueError("Wall duration mismatch")
    if abs(sum(row[x] for x in PHASES[1:]) - row["after_timeout_s"] - row["mcp_seconds"]) > 0.002:
        raise ValueError("Tool duration mismatch")
    return rec


def summary(records):
    expected = {(task, a, i) for task in TASKS for a in VERSIONS for i in (1, 2, 3)}
    rows = [r["summary"] for r in records]
    if (
        len(rows) != 45
        or len({r["session_hash"] for r in records}) != 45
        or len({r["setup"]["cli"] for r in records}) != 1
        or {(r["task"], r["arm"], r["trial"]) for r in rows} != expected
    ):
        raise ValueError("Expected 45 unique matched CLI sessions")
    result = {}
    for key in ("all", *TASKS):
        result[key] = {}
        for arm in VERSIONS:
            group = [r for r in rows if r["arm"] == arm and key in ("all", r["task"])]
            data = {
                "n": len(group),
                "passed": sum(r["success"] for r in group),
                "usage_n": sum(r["total"] is not None for r in group),
            }
            for field in FIELDS:
                v = [r[field] for r in group if r[field] is not None]
                data[field] = {
                    "sum": sum(v) if len(v) == len(group) else None,
                    "mean": mean(v) if v else None,
                    "median": median(v) if v else None,
                    "sd": stdev(v) if len(v) > 1 else None,
                }
            result[key][arm] = data
    return result


def write(root, out):
    records = [
        collect(root / f"{task}-{side}-{trial}", task, side, trial)
        for task in TASKS
        for side in VERSIONS
        for trial in (1, 2, 3)
    ]
    stats = summary(records)
    out.mkdir(exist_ok=True, parents=True)
    for file, data in (("metrics", records), ("summary", stats)):
        (out / (file + ".json")).write_text(
            json.dumps(data, indent=2, allow_nan=False), encoding="utf-8"
        )
    with (out / "trials.csv").open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=records[0]["summary"])
        writer.writeheader()
        writer.writerows(r["summary"] for r in records)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("root", type=Path)
    cli.add_argument("out", type=Path)
    args = cli.parse_args()
    write(args.root, args.out)
