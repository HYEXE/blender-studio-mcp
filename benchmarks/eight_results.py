"""Summarize the actual MCP text and wall timings without calling any model."""

import json
import sys
from pathlib import Path
from statistics import median

import tiktoken
from eight import LABELS, SIDES
from PIL import Image, ImageChops
from results import definitions, write_csv


def read(path):
    return json.loads(path.read_text())


def summarize(folder, output):
    output.mkdir(exist_ok=True, parents=True)
    encoding = tiktoken.get_encoding("o200k_base")

    def count(text):
        return len(encoding.encode_ordinary(text))

    records = []
    summary = []
    detail = []
    for side in SIDES:
        inventory = definitions(folder / f"{side}.json", count)
        header = inventory["instructions"] + inventory["schema"]
        subset = []
        for dest in sorted(folder.glob(side + "-[0-5]")):
            run = read(dest / "run.json")
            quality = read(dest / "quality.json") if (dest / "quality.json").exists() else {}
            calls = run["calls"]
            row = {
                "side": side,
                "trial": int(dest.name[-1]),
                "pass": run["ok"] and quality.get("pass", False),
                "calls": len(calls),
                "total_ms": run.get("pipeline_ms"),
                "mcp_ms": sum(c["ms"] for c in calls),
                "request": sum(count(c["request"]) for c in calls),
                "response": sum(count(c["response"]) for c in calls),
            }
            row["exchange"] = row["request"] + row["response"]
            row["session"] = header + row["exchange"]
            for stage in ("model", "rig", "motion", "export", "save"):
                row[stage + "_ms"] = sum(c["ms"] for c in calls if c["stage"] == stage)
            subset.append(row)
            records.append(row)
            detail.append(
                {
                    "stats": row,
                    "quality": quality,
                    "calls": [
                        {
                            "stage": c["stage"],
                            "ms": c["ms"],
                            "request_tokens": count(c["request"]),
                            "response_tokens": count(c["response"]),
                        }
                        for c in calls
                    ],
                }
            )
        complete = [r for r in subset if r["pass"]]
        if not complete:
            raise ValueError(f"No completed runs for {side}")

        def mid(key, rows=complete):
            return round(median(r[key] for r in rows), 3)

        totals = {
            "side": side,
            "passed": len(complete),
            "trials": len(subset),
            "definitions": header,
            **{key: mid(key) for key in list(subset[0])[3:]},
            "min_ms": round(min(r["total_ms"] for r in complete), 3),
            "max_ms": round(max(r["total_ms"] for r in complete), 3),
        }
        for label in LABELS:
            with (
                Image.open(folder / f"Lab-{label}.png") as a,
                Image.open(folder / f"{side}-{label}.png") as b,
            ):
                if a.size != b.size:
                    raise ValueError("Render size mismatch")
                diff = ImageChops.difference(a.convert("RGBA"), b.convert("RGBA"))
                totals[label + "_diff"] = max(hi for _, hi in diff.getextrema())
        summary.append(totals)
        print(totals)
    write_csv(output / "summary.csv", summary)
    write_csv(output / "runs.csv", records)
    (output / "results.json").write_text(json.dumps({"summary": summary, "runs": detail}, indent=2))


if __name__ == "__main__":
    summarize(Path(sys.argv[1]), Path(sys.argv[2]))
