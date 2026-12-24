"""Measure identical text boundaries with o200k_base. No model API call here."""

import csv
import json
import sys
from pathlib import Path
from statistics import median, quantiles

import tiktoken
from PIL import Image, ImageChops, ImageStat


def compact(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def analyze(folder):
    enc = tiktoken.get_encoding("o200k_base")

    def count(value):
        return len(enc.encode_ordinary(value))

    names = ("Blender", "Studio")
    meta = {}
    for side in names:
        item = json.loads((folder / f"{side}.json").read_text())
        tools = item["tools"]
        definitions = compact(
            [
                {
                    "name": t["name"],
                    "description": t["description"],
                    "inputSchema": t["inputSchema"],
                }
                for t in tools
            ]
        )
        meta[side] = {
            "tool_count": len(tools),
            "definition_tokens": count(definitions),
            "instruction_tokens": count(item["instructions"]),
            "definition_bytes": len(compact(tools).encode()),
            "full_list_tokens": count(compact(tools)),
        }
    samples = []
    grouped = {}
    for line in (folder / "samples.jsonl").read_text().splitlines():
        row = json.loads(line)
        sample = {k: row[k] for k in ("task", "side", "trial", "pass", "ms", "checks", "metrics")}
        sample.update(request_tokens=count(row["request"]), result_tokens=count(row["response"]))
        sample["exchange_tokens"] = sample["request_tokens"] + sample["result_tokens"]
        grouped.setdefault(sample["task"], {}).setdefault(sample["side"], []).append(sample)
        samples.append(sample)
    summary = []
    for case, results in grouped.items():
        for side in names:
            rows = results[side]
            times = [r["ms"] for r in rows]
            stats = {
                k: median(r[k] for r in rows)
                for k in ("request_tokens", "result_tokens", "exchange_tokens")
            }
            summary.append(
                {
                    "task": case,
                    "side": side,
                    "passed": sum(bool(r["pass"]) for r in rows),
                    "attempts": len(rows),
                    "median_ms": round(median(times), 3),
                    "min_ms": round(min(times), 3),
                    "max_ms": round(max(times), 3),
                    "iqr_ms": None
                    if len(times) < 2
                    else round(
                        quantiles(times, n=4, method="inclusive")[2]
                        - quantiles(times, n=4, method="inclusive")[0],
                        3,
                    ),
                    **stats,
                }
            )
    with (folder / "summary.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(summary[0]))
        w.writeheader()
        w.writerows(summary)
    images = {}
    for case in ("table", "bevel"):
        paths = [folder / f"{case}-{s}-0.png" for s in names]
        if all(p.exists() for p in paths):
            with Image.open(paths[0]) as a, Image.open(paths[1]) as b:
                diff = ImageChops.difference(a.convert("RGBA"), b.convert("RGBA"))
                stat = ImageStat.Stat(diff)
                images[case] = {
                    "size": list(a.size),
                    "max_channel_difference": max(v[1] for v in stat.extrema),
                    "mean_abs_channel_difference": sum(stat.mean) / 4,
                }
    if "transfer" in grouped:
        wrists = grouped["transfer"]
        worst = max(
            abs(x - y)
            for a, b in zip(wrists["Blender"], wrists["Studio"], strict=True)
            for left, right in zip(a["metrics"]["wrist"], b["metrics"]["wrist"], strict=True)
            for x, y in zip(left, right, strict=True)
        )
    else:
        worst = None
    report = {
        "metadata": meta,
        "images": images,
        "max_wrist_axis_difference": worst,
        "summary": summary,
        "samples": samples,
    }
    (folder / "report.json").write_text(json.dumps(report, indent=2))
    return report


if __name__ == "__main__":
    print(analyze(Path(sys.argv[1]))["metadata"])
