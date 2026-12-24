"""One repair turn per failed task. Review generated arguments before using compare.py."""

import json
import sys
from pathlib import Path

from common import compact
from three import generate


def correction(row, first):
    diagnostics = {
        "failed_checks": [k for k, v in row["checks"].items() if not v],
        "error": row.get("error", "").strip().splitlines()[-1:]
        or row.get("judge_error", "")[-160:],
        "observed": row["state"],
        "docs": row["feedback"]["references"],
    }
    if not first["message"].get("tool_calls"):
        return [
            first["message"],
            {
                "role": "user",
                "content": "Return exactly one call, using this feedback: " + compact(diagnostics),
            },
        ]
    history = [
        first["message"],
        {
            "role": "tool",
            "tool_name": first["message"]["tool_calls"][0]["function"]["name"],
            "content": compact(diagnostics),
        },
        {
            "role": "user",
            "content": "The first attempt failed. The disposable scene is now reset to the same initial state. Use the observed failure and reference results to correct your call. Make exactly one complete replacement tool call. Do not remove any existing objects.",
        },
    ]
    return history


def main(root, side, seeds):
    source = root / "llm"
    meta = json.loads((source / f"{side}.json").read_text())
    # No need to send tools that cannot perform the repair.
    meta["tools"] = [
        t
        for t in meta["tools"]
        if t["name"]
        in (
            {"execute_blender_code", "get_object_detail_summary"}
            if side == "Blender"
            else {"execute", "observe"}
        )
    ]
    original = {
        (r["task"], r["seed"]): r
        for r in map(json.loads, (source / f"{side}.jsonl").read_text().splitlines())
    }
    target = root / "retry"
    target.mkdir(exist_ok=True)
    log = target / f"{side}.jsonl"
    seen = (
        {(r["task"], r["seed"]) for r in map(json.loads, log.read_text().splitlines())}
        if log.exists()
        else set()
    )
    trials = list(
        map(json.loads, (root / f"first-{side}" / "samples.jsonl").read_text().splitlines())
    )
    if len(trials) != len(original):
        raise ValueError("Incomplete replay")
    with log.open("a") as out:
        for trial in trials:
            key = (trial["task"], trial["trial"])
            if trial["pass"] or key in seen or key[1] not in seeds:
                continue
            first = original[key]
            history = correction(trial, first)
            r = {"side": side, **generate(meta, *key, history)}
            print(compact(r), file=out, flush=True)
            print(side, *key, r["prompt_eval_count"], r["eval_count"], flush=True)


if __name__ == "__main__":
    main(Path(sys.argv[1]), sys.argv[2], set(map(int, sys.argv[3:])) or {41, 53, 67})
