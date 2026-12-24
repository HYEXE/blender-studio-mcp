# SPDX-License-Identifier: GPL-3.0-or-later

"""Bounded, reversible translations for static mesh placement."""

import heapq
import os

import bpy
from mathutils import Vector

from ._common import number, obj, object_mode, objects, vec
from .inspection import _ground, _pair, _Surface
from .review import _comparison


def _editable(target):
    object_mode()
    o = obj(target, "MESH")
    if (
        o.library
        or not o.is_editable
        or o.parent
        or o.children
        or o.constraints
        or o.animation_data
        or o.data.animation_data
        or (o.data.shape_keys and o.data.shape_keys.animation_data)
        or any(m.type in {"ARMATURE", "CLOTH", "SOFT_BODY", "FLUID"} for m in o.modifiers)
        or o.rigid_body
        or any(o.lock_location)
        or len(o.users_scene) != 1
    ):
        raise ValueError(f"{o.name} requires an independent, unlocked, static mesh")
    return o


def checkpoint(targets):
    """Capture local positions of independent static meshes for this Blender session. 위치 체크포인트
    Example: result = repair.checkpoint(['Chair','Desk'])"""
    entries = []
    for o in objects(targets):
        _editable(o)
        entries.append({"name": o.name, "uid": o.session_uid, "location": list(o.location)})
    return {"pid": os.getpid(), "scene": bpy.context.scene.session_uid, "positions": entries}


def _move(item, position):
    item.location = position
    bpy.context.view_layer.update()
    if (item.location - Vector(position)).length > 1e-5:
        raise RuntimeError("Position change was not retained")


def _positions(snapshot):
    if snapshot["pid"] != os.getpid() or snapshot["scene"] != bpy.context.scene.session_uid:
        raise ValueError("Checkpoint belongs to another scene or session")
    updates = {}
    for entry in snapshot["positions"]:
        o = _editable(entry["name"])
        if o in updates or o.session_uid != entry["uid"]:
            raise ValueError("Checkpoint target changed")
        if "expected" in entry and (o.location - Vector(vec(entry["expected"]))).length > 1e-6:
            raise ValueError("Target moved since repair")
        updates[o] = vec(entry["location"])
    if not updates:
        raise ValueError("Empty checkpoint")
    return updates


def compare(snapshot, *, context=(), floor=0.0):
    """Compare saved positions to current ones with fixed cameras and optional context meshes. 변경 전후 비교
    Example: result = repair.compare(saved,context=['FloorLamp'])"""
    number(floor)
    positions = _positions(snapshot)
    items = list(positions)
    if context:
        items.extend(o for o in objects(context) if o not in positions)
    offsets = {o: Vector(pos) - o.location for o, pos in positions.items()}
    result = _comparison(items, offsets, floor)
    result["deltas"] = {o.name: list(-delta) for o, delta in offsets.items()}
    return result


def restore(snapshot):
    """Restore a position checkpoint. Reject stale identities and intervening edits to repaired objects. 위치 복구
    Example: result = repair.restore(saved)"""
    updates = _positions(snapshot)
    previous = {o: o.location.copy() for o in updates}
    try:
        for o, position in updates.items():
            _move(o, position)
    except Exception:
        for o, position in previous.items():
            _move(o, position)
        raise
    return {"restored": [o.name for o in updates]}


def _measure(target, obstacles, floor, tol):
    graph = bpy.context.evaluated_depsgraph_get()
    mesh = _Surface(target, graph)
    ground = _ground(mesh, floor, tol)
    obstacles = [_Surface(o, graph) for o in obstacles]
    if not mesh.closed or any(not s.closed for s in obstacles):
        raise ValueError("Automatic placement requires closed meshes")
    pairs = [_pair(mesh, s, tol) for s in obstacles]
    blockers = [s for s, pair in zip(obstacles, pairs) if pair["state"] == "penetrating"]
    return (
        {
            "ground": ground,
            "pairs": pairs,
            "issues": len(blockers) + int(ground["state"] != "grounded"),
        },
        mesh,
        blockers,
    )


def place(
    target,
    obstacles=(),
    *,
    floor=0.0,
    tolerance=0.001,
    max_move=1.0,
    max_steps=12,
    apply=False,
    compare=False,
):
    """Ground one static mesh, resolve overlaps against listed obstacles and recheck. Default dry run. Set apply=True to keep, compare=True for images. 자동 수정 배치 충돌 복구
    Example: result = repair.place('Chair',['Desk'],apply=True,compare=True)"""
    o = _editable(target)
    others = objects(obstacles) if obstacles else []
    if o in others or len(others) > 32:
        raise ValueError("List at most 32 distinct obstacles excluding the target")
    number(floor)
    number(tolerance, 1e-6)
    number(max_move, 0)
    if (
        type(apply) != bool
        or type(compare) != bool
        or type(max_steps) != int
        or not 1 <= max_steps <= 64
    ):
        raise ValueError("Use booleans and 1 to 64 steps")
    saved = checkpoint(o)
    origin = o.location.copy()
    before, _, _ = _measure(o, others, floor, tolerance)
    answer = {
        "checkpoint": saved,
        "before": before,
        "after": before,
        "steps": 0,
        "delta": [0.0] * 3,
        "applied": False,
        "status": "unchanged",
    }
    if not before["issues"]:
        return answer
    queue = []
    seen = set()

    def propose(position):
        distance = (origin - position).length
        key = tuple(position)
        if distance <= max_move and key not in seen:
            heapq.heappush(queue, (distance, key))
            seen.add(key)

    grounded = origin.copy()
    if before["ground"]["state"] != "grounded":
        grounded.z -= before["ground"]["gap"]
    propose(grounded)
    keep = False
    try:
        while queue and answer["steps"] < max_steps:
            _, candidate = heapq.heappop(queue)
            _move(o, candidate)
            answer["steps"] += 1
            report, mesh, blockers = _measure(o, others, floor, tolerance)
            if report["issues"] == 0:
                if compare:
                    answer.update(_comparison([o, *others], {o: origin - o.location}, floor))
                # Validate again after rendering or evaluation callbacks.
                verified, _, _ = _measure(o, others, floor, tolerance)
                if verified["issues"] or (origin - o.location).length > max_move + 1e-6:
                    raise RuntimeError("Placement was not stable")
                answer.update(
                    status="applied" if apply else "proposed",
                    applied=apply,
                    after=verified,
                    delta=list(o.location - origin),
                )
                if apply:
                    saved["positions"][0]["expected"] = list(o.location)
                keep = apply
                return answer
            # Try both sides of each blocking mesh on both horizontal axes.
            for other in blockers:
                for axis in (0, 1):
                    shifts = (
                        other.low[axis] - mesh.high[axis] - tolerance,
                        other.high[axis] - mesh.low[axis] + tolerance,
                    )
                    for shift in shifts:
                        moved = Vector(candidate)
                        moved[axis] += shift
                        propose(moved)
        answer.update(
            status="rolled_back", reason="step_limit" if queue else "no_candidate_within_limit"
        )
        return answer
    finally:
        if not keep:
            _move(o, origin)
