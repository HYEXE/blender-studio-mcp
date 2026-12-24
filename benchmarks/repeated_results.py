"""Aggregate matched independent sessions with the original scores and real usage."""

import argparse
import csv
import hashlib
import json
from collections import Counter
from pathlib import Path
from statistics import mean, median, stdev

from astra import ARMS, MODEL
from independent import PROMPT
from independent_results import read

METRICS = (
    "seconds",
    "mcp_s",
    "calls",
    "errors",
    "search_calls",
    "execute_calls",
    "input_tokens",
    "cached_input_tokens",
    "uncached_input",
    "output_tokens",
    "reasoning_output_tokens",
    "total",
    "uncached_plus_output",
    "checks",
    "glb_bytes",
)


def summarize(group):
    if len(group) < 2:
        raise ValueError("At least two independent sessions are required per arm")
    counts = {key: sum(r[key] for r in group) for key in ("strict", "scene", "files", "glb")}
    result = {"sessions": len(group), **counts}
    for key in METRICS:
        data = [r[key] for r in group]
        result[key] = {
            "sum": sum(data),
            "mean": mean(data),
            "median": median(data),
            "min": min(data),
            "max": max(data),
            "sd": stdev(data),
        }
    return result


def aggregate(root, output):
    digest = hashlib.sha256(PROMPT.read_bytes()).hexdigest()
    results = []
    threads = set()
    versions = set()
    for trial in (1, 2, 3):
        for side, version in ARMS.items():
            folder = root / f"{side}-{trial}"
            record = read(folder)
            arm = json.loads((folder / "arm.json").read_text())
            versions.add(arm["cli"])
            row = record["summary"]
            if (
                row["side"] != side
                or record["model"] != MODEL
                or record["effort"] != "high"
                or arm["version"] != version
                or arm["round"] != trial
                or record["prompt_sha256"] != digest
                or not record["thread"]
                or record["thread"] in threads
            ):
                raise ValueError(f"Unmatched run: {folder.name}")
            threads.add(record["thread"])
            checks = record["quality"]["checks"]
            if (
                len(checks) != 10
                or sum(checks.values()) != row["checks"]
                or all(checks.values()) != row["strict"]
            ):
                raise ValueError("Invalid QA record")
            calls = Counter(c["tool"] for c in record["calls"])
            file = folder / "scene/workshop.glb"
            row.update(
                trial=trial,
                search_calls=calls["search"],
                uncached_plus_output=row["uncached_input"] + row["output_tokens"],
                scene=all(v for k, v in checks.items() if k not in ("files", "glb")),
                files=checks["files"],
                glb=checks["glb"],
                glb_bytes=file.stat().st_size if file.is_file() else 0,
            )
            record["arm"] = arm
            record["tools"] = calls
            record["artifacts"] = {
                p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                for p in (folder / "scene").iterdir()
                if p.name in ("workshop.blend", "workshop.glb", "preview.png") and p.is_file()
            }
            results.append(record)
    if len(versions) != 1:
        raise ValueError("Codex CLI version changed")
    groups = {
        side: summarize([r["summary"] for r in results if r["summary"]["side"] == side])
        for side in ARMS
    }
    output.mkdir(parents=True, exist_ok=True)
    (output / "measurements.json").write_text(json.dumps(results, indent=2))
    (output / "summary.json").write_text(json.dumps(groups, indent=2))
    with (output / "trials.csv").open("w", encoding="utf-8-sig", newline="") as fp:
        writer = csv.DictWriter(fp, fieldnames=list(results[0]["summary"]))
        writer.writeheader()
        writer.writerows(r["summary"] for r in results)
    with (output / "stats.csv").open("w", encoding="utf-8-sig", newline="") as fp:
        writer = csv.writer(fp)
        writer.writerow(["side", "metric", "sum", "mean", "median", "min", "max", "sd"])
        for side, group in groups.items():
            for metric in METRICS:
                writer.writerow([side, metric, *group[metric].values()])
            print(side, group["strict"], group["total"], group["seconds"])


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("output", type=Path)
    args = p.parse_args()
    aggregate(args.root, args.output)
