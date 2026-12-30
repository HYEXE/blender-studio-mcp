"""Reconcile unedited camera trials against CLI telemetry and Blender readback."""

import argparse
import csv
import hashlib
import json
import re
from pathlib import Path
from statistics import mean, median, stdev

from astra import MODEL
from independent_results import elapsed_union, failed
from photo_run import BRIEF, VERSIONS
from PIL import Image, ImageStat

CHECKS = (
    "blend",
    "parts",
    "body_size",
    "ground",
    "metal",
    "texture",
    "optic",
    "knurl",
    "studio",
    "cameras",
    "framing",
    "cycles",
)


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def picture(path):
    if not path.is_file() or path.is_symlink():
        return False
    try:
        with Image.open(path) as im:
            return (
                im.format == "PNG"
                and im.size == (960, 640)
                and ImageStat.Stat(im.convert("L")).stddev[0] > 2
            )
    except (OSError, ValueError):
        return False


def mentions(code):
    """Count direct photo references and simple aliases within a single call."""
    aliases = {"photo", *re.findall(r"\b(\w+)\s*=\s*studio\.photo\b(?!\.)", code)}
    return {name for prefix, name in re.findall(r"\b(\w+)\.(\w+)\s*\(", code) if prefix in aliases}


def collect(root, side, trial):
    return read_trial(root / f"{side}-{trial}", side, trial, VERSIONS[side], sha(BRIEF), CHECKS)


def read_trial(folder, side, trial, version, prompt_hash, check_names):
    arm = json.loads((folder / "arm.json").read_text())
    meta = json.loads((folder / "metrics.json").read_text())
    if not (
        meta["side"] == side
        and arm["round"] == trial
        and arm["version"] == version
        and arm["model"] == meta["model"] == MODEL
        and meta["effort"] == "high"
        and arm["prompt_sha256"] == meta["prompt_sha256"] == prompt_hash
    ):
        raise ValueError("Mismatched arm or prompt")
    quality = json.loads((folder / "inspection.json").read_text())
    if (
        "judge_error" in quality
        or set(quality["checks"]) != set(check_names)
        or not all(type(v) is bool for v in quality["checks"].values())
    ):
        raise ValueError(f"Inspect invalid evaluation {folder.name}")
    events = folder / "events.jsonl"
    threads = []
    usages = []
    starts = {}
    intervals = []
    calls = []
    used = set()
    shell = False
    for line in events.open(encoding="utf-8"):
        entry = json.loads(line)
        event = entry["event"]
        t = event["type"]
        it = event.get("item", {})
        if t == "thread.started":
            threads.append(event["thread_id"])
        if t == "turn.completed":
            usages.append(event["usage"])
        if it.get("type") == "command_execution":
            shell = True
        if it.get("type") != "mcp_tool_call":
            continue
        if it.get("server") != "blender":
            raise ValueError("Unexpected MCP server")
        if t == "item.started":
            starts[it["id"]] = entry["seconds"]
        if t == "item.completed":
            intervals.append((starts.pop(it["id"]), entry["seconds"]))
            calls.append((it["tool"], failed(it)))
            code = it.get("arguments", {}).get("code", "")
            used.update(mentions(code))
    if (
        threads != [meta.get("thread")]
        or not threads[0]
        or len(usages) > 1
        or (usages or [None])[0] != meta["usage"]
    ):
        raise ValueError("Check session identity and counters")
    if calls != [(c["tool"], c["error"]) for c in meta["calls"]]:
        raise ValueError("Call records differ")
    checks = quality["checks"]
    checks["mcp_only"] = (
        bool(calls)
        and not shell
        and not meta.get("shell")
        and meta["exit"] == 0
        and not starts
        and len(usages) == 1
    )
    for angle in ("hero", "macro"):
        checks[angle] = picture(folder / "scene" / (angle + ".png"))
    usage = meta["usage"]
    row = {
        "arm": side,
        "trial": trial,
        "success": all(checks.values()),
        "checks": sum(checks.values()),
        "seconds": round(meta["elapsed_s"], 3),
        "mcp_seconds": round(elapsed_union(intervals), 3),
        "calls": len(calls),
        "errors": sum(error for _, error in calls),
    }
    keys = ("input_tokens", "cached_input_tokens", "output_tokens", "reasoning_output_tokens")
    row.update({k: usage[k] if usage else None for k in keys})
    if usage and not (
        0 <= usage["cached_input_tokens"] <= usage["input_tokens"]
        and 0 <= usage["reasoning_output_tokens"] <= usage["output_tokens"]
    ):
        raise ValueError("Bad token counts")
    row["total"] = usage["input_tokens"] + usage["output_tokens"] if usage else None
    row["uncached_plus_output"] = row["total"] - usage["cached_input_tokens"] if usage else None
    row["failed_checks"] = " ".join(k for k, v in checks.items() if not v)
    row["photo_mentions"] = " ".join(sorted(used))
    files = {
        p.name: sha(p)
        for p in (folder / "scene").iterdir()
        if p.name in ("scene.blend", "hero.png", "macro.png") and not p.is_symlink() and p.is_file()
    }
    return {
        "summary": row,
        "setup": arm,
        "checks": checks,
        "measurements": quality["measurements"],
        "session_hash": hashlib.sha256(threads[0].encode()).hexdigest(),
        "events_hash": sha(events),
        "file_hashes": files,
    }


def summarize(records):
    rows = [r["summary"] for r in records]
    if (
        len(records) != 9
        or len({r["session_hash"] for r in records}) != 9
        or len({r["setup"]["cli"] for r in records}) != 1
        or {(r["arm"], r["trial"]) for r in rows} != {(a, t) for a in VERSIONS for t in (1, 2, 3)}
    ):
        raise ValueError("Need nine distinct matched sessions")
    result = {}
    for arm in VERSIONS:
        group = [r for r in rows if r["arm"] == arm]
        result[arm] = {
            "passes": sum(r["success"] for r in group),
            "usage_count": sum(r["total"] is not None for r in group),
        }
        for key in (
            "seconds",
            "mcp_seconds",
            "calls",
            "errors",
            "total",
            "uncached_plus_output",
            "input_tokens",
            "cached_input_tokens",
            "output_tokens",
            "reasoning_output_tokens",
            "checks",
        ):
            v = [r[key] for r in group if r[key] is not None]
            result[arm][key] = {
                "sum": sum(v) if len(v) == 3 else None,
                "mean": mean(v) if v else None,
                "median": median(v) if v else None,
                "sd": stdev(v) if len(v) > 1 else None,
            }
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("root", type=Path)
    cli.add_argument("out", type=Path)
    args = cli.parse_args()
    records = [collect(args.root, a, t) for t in (1, 2, 3) for a in VERSIONS]
    results = summarize(records)
    args.out.mkdir(parents=True, exist_ok=True)
    for name, data in (("metrics", records), ("summary", results)):
        (args.out / (name + ".json")).write_text(
            json.dumps(data, indent=2, allow_nan=False), encoding="utf-8"
        )
    with (args.out / "trials.csv").open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=records[0]["summary"])
        writer.writeheader()
        writer.writerows(r["summary"] for r in records)
