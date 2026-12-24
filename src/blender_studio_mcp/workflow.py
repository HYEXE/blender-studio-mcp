# SPDX-License-Identifier: GPL-3.0-or-later

"""Optional client-side Guided coordinator. No model provider or credentials required."""

from copy import deepcopy

from .routes import Execute
from .server import check


def observations(steps):
    """Select checks from the validated plan, including pre-existing animation targets."""
    requests = {}
    for step in steps:
        name = step.name
        if step.op == "chain":
            requests[name] = {"kind": "rig", "target": name}
        else:
            requests.setdefault(name, {"kind": "object", "target": name})
        if step.op == "place" and not step.floor:
            yield {"kind": "contacts", "targets": [name, *(step.obstacles or [])]}
    yield from requests.values()


async def run_guided(client, proposal, *, revise=None, verify=None):
    """Accept a proposed execute argument dict. Never execute free-form code or replay a write.

    revise(problem, scene) may supply one replacement argument dict before any edit.
    verify(result, evidence) is an optional synchronous domain-specific predicate.
    """
    plan = deepcopy(proposal)
    attempts = []
    for attempt in range(2):
        if not isinstance(plan, dict) or set(plan) != {"steps"}:
            problem = "Return only steps for execute. Convert any code to typed steps."
        else:
            preview = await client.call_tool("execute", {**plan, "preflight": True})
            if not preview.isError:
                expected = check(preview)["result"]
                if expected.get("preflight") is not True:
                    raise RuntimeError("Server did not confirm preflight. Inspect scene.")
                break
            problem = next(
                (item.text for item in preview.content if item.type == "text"), "Preflight failed"
            )
        attempts.append(problem)
        if attempt or revise is None or "read-only" in problem.lower():
            return {"status": "rejected", "errors": attempts}
        scene = check(await client.call_tool("observe", {"kind": "scene"}))
        plan = deepcopy(await revise(problem, scene))
    steps = Execute.model_validate(plan).steps
    # Dispatch once only. A timeout or a failed observation must not trigger a second edit.
    reply = await client.call_tool("execute", plan)
    result = check(reply)["result"]
    evidence = []
    ok = all(result.get(k) == expected[k] for k in ("objects", "actions"))
    for request in observations(steps):
        data = check(await client.call_tool("observe", request))
        evidence.append(data)
        if request["kind"] == "contacts":
            target = request["targets"][0]
            ok &= any(
                item["object"] == target and item["state"] == "grounded" for item in data["ground"]
            )
            ok &= not any(
                target in p["objects"] and p["state"] == "penetrating" for p in data["pairs"]
            )
        else:
            ok &= data["name"] == request["target"]
            if request["kind"] == "rig":
                chain = next(s for s in steps if s.name == request["target"] and s.op == "chain")
                ok &= len(data["bones"]) == len(chain.points) - 1
    if verify is not None:
        ok &= bool(verify(result, evidence))
    return {
        "status": "verified" if ok else "needs_review",
        "result": result,
        "observations": evidence,
        "errors": attempts,
    }
