"""Summarize measured tool traffic. No inference billing data is collected."""

import json
import sys
from pathlib import Path
from statistics import median

import tiktoken
from holdout import PROMPTS
from PIL import Image, ImageChops
from results import definitions, rows, write_csv
from seven import SIDES


def summarize(folder, out):
    records = rows(folder / "samples.jsonl")
    if len(records) != len(SIDES) ** 2 * len(PROMPTS):
        raise ValueError("Incomplete trial set")
    enc = tiktoken.get_encoding("o200k_base")

    def count(s):
        return len(enc.encode_ordinary(s))

    out.mkdir(exist_ok=True, parents=True)
    detail = []
    totals = []
    for side in SIDES:
        meta = definitions(folder / f"{side}.json", count)
        for task in PROMPTS:
            trials = [r for r in records if r["task"] == task and r["side"] == side]
            if sorted(t["trial"] for t in trials) != list(range(len(SIDES))):
                raise ValueError("Missing or duplicate trials")
            passed = sum(t["pass"] for t in trials)
            req = median(count(t["request"]) for t in trials)
            res = median(count(t["response"]) for t in trials)
            d = {
                "side": side,
                "task": task,
                "first": trials[0]["pass"],
                "passed": passed,
                "median_ms": round(median(t["ms"] for t in trials), 3),
                "request": req,
                "response": res,
                "exchange": req + res,
                "max_pixel_diff": None,
            }
            if task in {"signal", "spin", "place"} and trials[0]["pass"]:
                with (
                    Image.open(folder / f"{task}-Lab.png") as a,
                    Image.open(folder / f"{task}-{side}.png") as b,
                ):
                    if a.size != b.size:
                        raise ValueError("Render size mismatch")
                    diff = ImageChops.difference(a.convert("RGBA"), b.convert("RGBA"))
                    d["max_pixel_diff"] = max(hi for _, hi in diff.getextrema())
            detail.append(d)
        group = [d for d in detail if d["side"] == side]
        common = [d for d in group if d["task"] in ("signal", "spin")]
        complete = all(d["passed"] == len(SIDES) for d in group)
        overhead = meta["schema"] + meta["instructions"]
        exchange = sum(d["exchange"] for d in group)
        totals.append(
            {
                "side": side,
                "tasks": sum(d["first"] for d in group),
                "passed": sum(d["passed"] for d in group),
                "six_ms": round(sum(d["median_ms"] for d in group), 3) if complete else None,
                "common_ms": round(sum(d["median_ms"] for d in common), 3),
                "common_exchange": sum(d["exchange"] for d in common),
                "definitions": overhead,
                "exchange": exchange,
                "session": exchange + overhead if complete else None,
            }
        )
    write_csv(out / "detail.csv", detail)
    write_csv(out / "summary.csv", totals)
    data = {
        "prompts": PROMPTS,
        "summary": totals,
        "detail": detail,
        "samples": records,
        "lookup": rows(folder / "lookup.jsonl"),
    }
    (out / "results.json").write_text(json.dumps(data, ensure_ascii=False, indent=2))
    for row in totals:
        print(row)


if __name__ == "__main__":
    summarize(Path(sys.argv[1]), Path(sys.argv[2]))
