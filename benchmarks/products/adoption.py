"""Extract evidence for automatic exposure. Never execute logged Python."""

import ast
import json


def choices(code):
    try:
        tree = ast.parse(code)
    except (SyntaxError, ValueError):
        return []
    product = {"studio.product", "product"}
    deliver = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and isinstance(node.value, (ast.Attribute, ast.Name)):
            source = ast.unparse(node.value)
            for dest in node.targets:
                if not isinstance(dest, ast.Name):
                    continue
                if source in product:
                    product.add(dest.id)
                elif source in {p + ".deliver" for p in product}:
                    deliver.add(dest.id)
        if isinstance(node, ast.ImportFrom) and node.module in ("studio", "studio.product"):
            for a in node.names:
                if a.name == "product":
                    product.add(a.asname or a.name)
                elif a.name == "deliver":
                    deliver.add(a.asname or a.name)
    calls = []
    for item in ast.walk(tree):
        if not isinstance(item, ast.Call) or not isinstance(item.func, (ast.Attribute, ast.Name)):
            continue
        if ast.unparse(item.func) not in deliver | {p + ".deliver" for p in product}:
            continue
        args = {kw.arg: kw.value for kw in item.keywords}
        val = args.get("correct")
        setting = "dynamic"
        if isinstance(val, ast.Constant) and isinstance(val.value, bool):
            setting = "on" if val.value else "off"
        elif val is None and None not in args:
            setting = "default"
        calls.append({"line": item.lineno, "setting": setting})
    return [c["setting"] for c in sorted(calls, key=lambda x: x["line"])]


def analyze(folder):
    attempts = []
    for line in (folder / "events.jsonl").open(encoding="utf-8"):
        entry = json.loads(line)["event"]
        item = entry.get("item", {})
        if entry["type"] != "item.completed" or item.get("type") != "mcp_tool_call":
            continue
        code = item.get("arguments", {}).get("code", "")
        decisions = choices(code)
        if not decisions:
            continue
        data = str(item.get("result") or {})
        attempts.append(
            {
                "options": decisions,
                "mcp_status": item["status"],
                "files_returned": all(f in data for f in ("scene.blend", "hero.png", "macro.png")),
            }
        )
    path = folder / "deliveries.jsonl"
    logged = [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []
    result = {
        "requests": attempts,
        "runtime_deliveries": len(logged),
        "enabled": None,
        "verified_by": "unknown",
    }
    if logged:
        receipt = logged[-1]
        if type(receipt["correct"]) != bool or len(receipt["shots"]) != 2:
            raise ValueError("Malformed delivery receipt")
        result.update(
            enabled=receipt["correct"],
            verified_by="runtime",
            views=[
                {
                    "name": s["file"],
                    "exposure": s["exposure"],
                    "warnings": s.get("quality", {}).get("warnings"),
                    "candidates": len(s.get("retry", {}).get("exports", [])),
                    "accepted": s.get("retry", {}).get("accepted", False),
                }
                for s in receipt["shots"]
            ],
        )
    elif attempts:
        option = attempts[-1]["options"][-1]
        if option != "dynamic" and all(
            (folder / "scene" / name).is_file() for name in ("scene.blend", "hero.png", "macro.png")
        ):
            result.update(enabled=option != "off", verified_by="last_request_and_files")
    return result
