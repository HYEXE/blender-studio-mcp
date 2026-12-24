"""Aggregate three-way runs without exporting raw model messages or asset paths."""

import csv
import json
import sys
from pathlib import Path
from statistics import median, quantiles

import tiktoken
from common import compact
from PIL import Image, ImageChops
from three import SIDES


def rows(path):
    return [json.loads(s) for s in path.read_text().splitlines()] if path.is_file() else []


def write_csv(path, records):
    if not records:
        return
    with path.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=list(records[0]))
        writer.writeheader()
        writer.writerows(records)


def definitions(path, token):
    meta = json.loads(path.read_text())
    tools = meta["tools"]
    selected = [{k: t[k] for k in ("name", "description", "inputSchema")} for t in tools]
    return {
        "tools": len(tools),
        "bytes": len(compact(tools).encode()),
        "instructions": token(meta["instructions"]),
        "schema": token(compact(selected)),
        "complete": token(compact(tools)),
    }


def fixed(source, output, token):
    records = rows(source / "samples.jsonl")
    if not records:
        return {}
    order = list(dict.fromkeys(r["task"] for r in records))
    summary = []
    complete = []
    for task in order:
        for side in SIDES[:3]:
            data = [r for r in records if r["task"] == task and r["side"] == side]
            times = [r["ms"] for r in data]
            q = quantiles(times, n=4, method="inclusive")
            req = [token(r["request"]) for r in data]
            res = [token(r["response"]) for r in data]
            summary.append(
                {
                    "task": task,
                    "side": side,
                    "n": len(times),
                    "ok": sum(r["pass"] for r in data),
                    "median_ms": round(median(times), 3),
                    "min_ms": round(min(times), 3),
                    "max_ms": round(max(times), 3),
                    "iqr_ms": round(q[2] - q[0], 3),
                    "first_ms": round(times[0], 3),
                    "warm_ms": round(median(times[1:]), 3),
                    "request": median(req),
                    "response": median(res),
                    "exchange": median(req) + median(res),
                }
            )
            for r in data:
                complete.append(
                    {k: r[k] for k in ("task", "side", "trial", "ms", "pass", "checks", "metrics")}
                )
    write_csv(output / "fixed.csv", summary)
    (output / "fixed-samples.json").write_text(json.dumps(complete, indent=2))
    common = [
        task for task in order if all(r["ok"] == r["n"] for r in summary if r["task"] == task)
    ]
    totals = {}
    for side in SIDES[:3]:
        group = [r for r in summary if r["side"] == side]
        totals[side] = {
            k: round(sum(r[k] for r in group if r["task"] in common), 3)
            for k in ("median_ms", "request", "response", "exchange")
        }
        totals[side].update(n=sum(r["n"] for r in group), ok=sum(r["ok"] for r in group))
    pixels = {}
    for task in ("bevel", "table"):
        with Image.open(source / f"{task}-Blender-0.png") as a:
            pixels[task] = {}
            for side in SIDES[1:3]:
                with Image.open(source / f"{task}-{side}-0.png") as b:
                    pixels[task][side] = max(
                        pair[1]
                        for pair in ImageChops.difference(
                            a.convert("RGBA"), b.convert("RGBA")
                        ).getextrema()
                    )
    return {"summary": summary, "common": common, "totals": totals, "pixels": pixels}


def trials(root, output):
    generated = []
    for side in SIDES:
        for stage, folder, prefix in [(1, "llm", "first"), (2, "retry", "second")]:
            calls = rows(root / folder / f"{side}.jsonl")
            attempts = rows(root / f"{prefix}-{side}" / "samples.jsonl")
            if not calls or not attempts:
                continue
            measured = {(r["task"], r["trial"]): r for r in attempts}
            for call in calls:
                task, seed = call["task"], call["seed"]
                result = measured[(task, seed)]
                proposals = call["message"].get("tool_calls", [])
                fn = proposals[0]["function"] if len(proposals) == 1 else {}
                args = fn.get("arguments", {})
                if not isinstance(args, dict):
                    args = {}
                mode = (
                    "steps" if args.get("steps") else args.get("action", fn.get("name", "invalid"))
                )
                generated.append(
                    {
                        "side": side,
                        "stage": stage,
                        "task": task,
                        "seed": seed,
                        "pass": result["pass"],
                        "route": mode,
                        "uses_sdk": mode == "steps"
                        or (
                            mode == "sdk"
                            and any(
                                s in args.get("code", "")
                                for s in ("from studio", "import studio", "studio.")
                            )
                        ),
                        "error_field": "result"
                        if "result" in args
                        else "allow_edits"
                        if args.get("allow_edits")
                        else "",
                        "checks": compact(result.get("checks", {})),
                        "input": call["prompt_eval_count"],
                        "output": call["eval_count"],
                        "tokens": call["prompt_eval_count"] + call["eval_count"],
                        "wall_s": round(call["wall_s"], 3),
                        "prefill_s": round(call["prompt_eval_duration"] / 1e9, 3),
                        "decode_s": round(call["eval_duration"] / 1e9, 3),
                        "call_ms": round(result.get("ms", 0), 3),
                        "inspect_ms": round(result["observe_ms"], 3),
                        "lookup_ms": round(result.get("feedback", {}).get("ms", 0), 3),
                        "failed_checks": " ".join(k for k, v in result["checks"].items() if not v),
                        "rejected_or_raised": "error" in result or "judge_error" in result,
                    }
                )
    write_csv(output / "model.csv", generated)
    return generated


def main(root, output):
    output.mkdir(parents=True, exist_ok=True)

    def count(t):
        return len(encoding.encode_ordinary(t))

    meta = {
        side: definitions(root / "llm" / f"{side}.json", count)
        for side in SIDES
        if (root / "llm" / f"{side}.json").exists()
    }
    report = {
        "metadata": meta,
        "fixed": fixed(root / "fixed", output, count),
        "model": trials(root, output),
    }
    (output / "results.json").write_text(json.dumps(report, ensure_ascii=False, indent=2))
    print(meta)
    print(report["fixed"].get("totals"))
    for side in SIDES:
        for i in [1, 2]:
            group = [r for r in report["model"] if r["side"] == side and r["stage"] == i]
            print(
                side, i, len(group), sum(r["pass"] for r in group), sum(r["tokens"] for r in group)
            )


if __name__ == "__main__":
    encoding = tiktoken.get_encoding("o200k_base")
    main(Path(sys.argv[1]), Path(sys.argv[2]))
