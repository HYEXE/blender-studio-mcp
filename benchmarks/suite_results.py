"""Cross-domain aggregation of the original, unassisted submissions."""

import argparse
import csv
import hashlib
import json
from collections import Counter
from pathlib import Path
from statistics import mean, median, stdev

from astra import MODEL
from independent_results import read
from multidomain import DOMAINS, VERSIONS, brief

FIELDS = (
    "seconds",
    "mcp_s",
    "total",
    "uncached_plus_output",
    "input_tokens",
    "cached_input_tokens",
    "uncached_input",
    "output_tokens",
    "reasoning_output_tokens",
    "calls",
    "search_calls",
    "errors",
    "checks",
)


def stats(rows):
    passed = [r for r in rows if r["strict"]]
    result = {
        "n": len(rows),
        "passes": len(passed),
        "complete": sum(r["files"] for r in rows),
        "readback": sum(r["glb"] for r in rows),
    }
    for key in FIELDS:
        values = [r[key] for r in rows]
        result[key] = {
            "sum": sum(values),
            "mean": mean(values),
            "median": median(values),
            "sd": stdev(values) if len(rows) > 1 else None,
            "min": min(values),
            "max": max(values),
        }
    result["success_only"] = {
        k: mean(r[k] for r in passed) if passed else None for k in ("seconds", "total", "glb_bytes")
    }
    return result


def collect(folder, arm, domain, trial):
    record = read(folder)
    version = json.loads((folder / "arm.json").read_text())
    row = record["summary"]
    expected = hashlib.sha256(brief(domain)).hexdigest()
    if not (
        record["model"] == version["model"] == MODEL
        and record["effort"] == "high"
        and row["side"] == arm
        and version["version"] == VERSIONS[arm]
        and version["domain"] == domain
        and version["round"] == trial
        and record["prompt_sha256"] == version["prompt_sha256"] == expected
    ):
        raise ValueError(f"Unmatched workload: {folder.name}")
    checks = record["quality"]["checks"]
    if (
        len(checks) != 10
        or sum(checks.values()) != row["checks"]
        or all(checks.values()) != row["strict"]
    ):
        raise ValueError("Malformed quality evidence")
    events = folder / "events.jsonl"
    starts = []
    mentions = Counter()
    counts = Counter()
    images = 0
    with events.open() as stream:
        for line in stream:
            e = json.loads(line)["event"]
            if e["type"] == "thread.started":
                starts.append(e["thread_id"])
            item = e.get("item", {})
            if item.get("type") == "mcp_tool_call" and e["type"] == "item.completed":
                counts[item["tool"]] += 1
                code = item.get("arguments", {}).get("code", "")
                for pattern in (".bundle(", ".preview(", ".visibility(", ".audit("):
                    if pattern in code:
                        mentions[pattern] += 1
                images += sum(
                    c.get("type") == "image" for c in (item.get("result") or {}).get("content", [])
                )
    if starts != [record["thread"]] or not record["thread"]:
        raise ValueError("Thread identifier differs from logged events")
    stem = "workshop" if domain == "character" else "scene"
    files = [folder / "scene" / key for key in (stem + ".blend", stem + ".glb", "preview.png")]
    record["artifacts"] = {
        f.name: hashlib.sha256(f.read_bytes()).hexdigest()
        for f in files
        if f.is_file() and not f.is_symlink()
    }
    record.update(
        version=version,
        tool_counts=counts,
        request_mentions=mentions,
        log_sha256=hashlib.sha256(events.read_bytes()).hexdigest(),
    )
    row.update(
        domain=domain,
        trial=trial,
        files=checks["files"],
        glb=checks["glb"],
        search_calls=counts["search"],
        images=images,
        uncached_plus_output=row["uncached_input"] + row["output_tokens"],
        glb_bytes=files[1].stat().st_size if files[1].exists() else None,
        failed_checks=" ".join(k for k, passed in checks.items() if not passed),
    )
    return record


def grouped(records):
    threads = [r["thread"] for r in records]
    if (
        len(set(threads)) != 36
        or len(threads) != 36
        or len({r["version"]["cli"] for r in records}) != 1
    ):
        raise ValueError("Require 36 independent logged threads with one CLI version")
    rows = [r["summary"] for r in records]
    expected = {(a, d, t) for a in VERSIONS for d in DOMAINS for t in (1, 2, 3)}
    if {(r["side"], r["domain"], r["trial"]) for r in rows} != expected:
        raise ValueError("Missing or duplicate trial")
    return {
        d: {
            a: stats([r for r in rows if r["side"] == a and d in ("all", r["domain"])])
            for a in VERSIONS
        }
        for d in ("all", *DOMAINS)
    }


def aggregate(root, output):
    records = [
        collect(root / f"{d}-{a}-{t}", a, d, t)
        for d in DOMAINS
        for t in (1, 2, 3)
        for a in VERSIONS
    ]
    result = grouped(records)
    output.mkdir(exist_ok=True, parents=True)
    (output / "summary.json").write_text(json.dumps(result, indent=2))
    (output / "measurements.json").write_text(json.dumps(records, indent=2))
    (output / "usage.json").write_text(
        json.dumps(
            [
                {k: r[k] for k in ("thread", "version", "effort", "usage", "log_sha256")}
                | {"side": r["summary"]["side"]}
                for r in records
            ],
            indent=2,
        )
    )
    with (output / "trials.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(records[0]["summary"]))
        writer.writeheader()
        writer.writerows(r["summary"] for r in records)
    with (output / "stats.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(
            ["domain", "arm", "metric", "sum", "mean", "median", "sample_sd", "min", "max"]
        )
        for d, group in result.items():
            for a, arm in group.items():
                for key in FIELDS:
                    writer.writerow([d, a, key, *arm[key].values()])
                print(d, a, arm["passes"], arm["total"]["sum"], round(arm["seconds"]["mean"], 1))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("output", type=Path)
    opt = p.parse_args()
    aggregate(opt.root, opt.output)
