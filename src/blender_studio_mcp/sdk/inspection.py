# SPDX-License-Identifier: GPL-3.0-or-later

"""Measurements use evaluated mesh coordinates in world space."""

from contextlib import contextmanager
from itertools import combinations

import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree

from ._common import number, obj, objects


@contextmanager
def _time():
    scene = bpy.context.scene
    current, sub = scene.frame_current, scene.frame_subframe
    try:
        yield scene
    finally:
        if (current, sub) != (scene.frame_current, scene.frame_subframe):
            scene.frame_set(current, subframe=sub)


def _frames(frames, limit=240):
    values = list(frames)
    if not 1 <= len(values) <= limit or any(type(f) != int or abs(f) > 1048574 for f in values):
        raise ValueError(f"Expected 1 to {limit} integer frames")
    if values != sorted(set(values)):
        raise ValueError("Frames must be strictly increasing")
    return values


class _Surface:
    def __init__(self, target, graph):
        source = obj(target, "MESH").evaluated_get(graph)
        self.name = source.name
        mesh = source.data
        matrix = source.matrix_world
        self.vertices = [matrix @ v.co for v in mesh.vertices]
        self.faces = [tuple(t.vertices) for t in mesh.loop_triangles]
        if not self.faces:
            raise ValueError(f"{source.name} has no triangles")
        self.low = Vector(tuple(map(min, zip(*self.vertices))))
        self.high = Vector(tuple(map(max, zip(*self.vertices))))
        self.tree = BVHTree.FromPolygons(self.vertices, self.faces, all_triangles=True)
        counts = {}
        for face in self.faces:
            for a, b in zip(face, (*face[1:], face[0])):
                edge = (min(a, b), max(a, b))
                counts[edge] = counts.get(edge, 0) + 1
        self.closed = all(c == 2 for c in counts.values())

    def inside(self, point, tol):
        if any(x <= a + tol or x >= b - tol for x, a, b in zip(point, self.low, self.high)):
            return False
        nearest = self.tree.find_nearest(point)[3]
        if nearest is None or nearest <= tol:
            return False
        # Odd/even ray crossings also work with reversed winding. Avoid axis-aligned rays.
        direction = Vector((0.317, 0.541, 0.913)).normalized()
        origin = point
        for i in range(128):
            hit = self.tree.ray_cast(origin, direction)[0]
            if hit is None:
                return i % 2 == 1
            origin = hit + direction * max(1e-6, tol * 0.25)
        raise ValueError("Ambiguous solid with too many ray crossings")

    def gap(self, floor):
        return self.low.z - floor


def _pair(a, b, tol):
    low = Vector(tuple(map(max, a.low, b.low)))
    high = Vector(tuple(map(min, a.high, b.high)))
    depth = high - low
    record = {"objects": [a.name, b.name], "bounds_overlap": list(depth)}
    if min(depth) < -tol:
        return {**record, "state": "separate"}
    pairs = a.tree.overlap(b.tree)
    if not a.closed or not b.closed:
        return {**record, "state": "uncertain" if pairs else "open"}
    if min(depth) <= tol:
        return {**record, "state": "touching" if pairs else "separate"}
    # Never infer solid penetration from overlapping bounding boxes alone.
    center = (low + high) * 0.5
    if a.inside(center, tol) and b.inside(center, tol):
        return {**record, "state": "penetrating", "evidence": "shared_interior"}
    for left, right in ((a, b), (b, a)):
        if any(right.inside(v, tol) for v in left.vertices):
            return {**record, "state": "penetrating", "evidence": "vertex_inside"}
    # Crossing edges can enter and leave a solid with both endpoints outside.
    for left, right, side in ((a, b, 0), (b, a, 1)):
        for face in {p[side] for p in pairs}:
            ids = left.faces[face]
            for u, v in zip(ids, (*ids[1:], ids[0])):
                p, q = left.vertices[u], left.vertices[v]
                d = q - p
                if d.length <= 2 * tol:
                    continue
                enter = right.tree.ray_cast(p, d.normalized(), d.length)[0]
                leave = right.tree.ray_cast(q, -d.normalized(), d.length)[0]
                if (
                    enter is not None
                    and leave is not None
                    and right.inside((enter + leave) * 0.5, tol)
                ):
                    return {**record, "state": "penetrating", "evidence": "edge_inside"}
    return {**record, "state": "touching" if pairs else "separate"}


def _ground(surface, floor, tolerance):
    gap = surface.gap(floor)
    state = "grounded" if abs(gap) <= tolerance else "floating" if gap > 0 else "below"
    return {"object": surface.name, "gap": gap, "state": state}


def contacts(targets, *, floor=0.0, tolerance=0.001):
    """Check signed ground gaps and pairwise mesh penetration in world space. 바닥 접촉 관통 충돌
    Example: result = inspection.contacts(['Chair','Desk'],floor=0)"""
    number(floor)
    number(tolerance, 1e-6)
    items = objects(targets)
    if len(items) > 64:
        raise ValueError("Inspect at most 64 meshes at a time")
    graph = bpy.context.evaluated_depsgraph_get()
    surfaces = [_Surface(o, graph) for o in items]
    ground = [_ground(s, floor, tolerance) for s in surfaces]
    pairs = [_pair(a, b, tolerance) for a, b in combinations(surfaces, 2)]
    return {
        "ground": ground,
        "pairs": pairs,
        "floor": floor,
        "tolerance": tolerance,
        "penetrations": sum(p["state"] == "penetrating" for p in pairs),
    }


def _point(marker, graph):
    if isinstance(marker, (list, tuple)):
        rig, bone, end = marker
        if end not in ("head", "tail"):
            raise ValueError("Bone marker must specify head or tail")
        source = obj(rig, "ARMATURE").evaluated_get(graph)
        pose = source.pose.bones.get(bone)
        if pose is None:
            raise ValueError(f"Unknown bone: {bone}")
        return source.matrix_world @ getattr(pose, end)
    return obj(marker).evaluated_get(graph).matrix_world.translation.copy()


def motion(
    frames,
    *,
    foot=None,
    hand=None,
    prop=None,
    joint=None,
    limits=(0, 180),
    floor=0.0,
    tolerance=0.005,
    slide=0.01,
):
    """Track foot marker slip, hand-to-mesh gap and three-marker joint angles. Markers are objects or (rig,bone,head/tail). 프레임 발 미끄러짐 손 접촉 관절
    Example: result = inspection.motion([1,5,9],foot='Sole',hand='Palm',prop='Cup')"""
    from math import degrees

    frames = _frames(frames)
    if foot is None and hand is None and joint is None:
        raise ValueError("Specify a foot, hand/prop or joint")
    if (hand is None) != (prop is None) or (joint is not None and len(joint) != 3):
        raise ValueError("Use hand with prop and three markers for joint")
    number(floor)
    number(tolerance, 1e-6)
    number(slide, 0)
    lower, upper = limits
    number(lower, 0, 180)
    number(upper, lower, 180)
    anchor = None
    rows = []
    with _time() as scene:
        for frame in frames:
            scene.frame_set(frame)
            graph = bpy.context.evaluated_depsgraph_get()
            row = {"frame": frame, "issues": []}
            if foot is not None:
                point = _point(foot, graph)
                gap = point.z - floor
                if abs(gap) <= tolerance:
                    if anchor is None:
                        anchor = point.xy.copy()
                    distance = (point.xy - anchor).length
                else:
                    anchor = None
                    distance = 0.0
                row.update(foot_gap=gap, slip=distance)
                if gap < -tolerance:
                    row["issues"].append("foot_below")
                if distance > slide:
                    row["issues"].append("foot_sliding")
            if hand is not None:
                surface = _Surface(prop, graph)
                point = _point(hand, graph)
                gap = surface.tree.find_nearest(point)[3]
                if gap is None:
                    raise ValueError("Cannot measure hand contact")
                if surface.closed and surface.inside(point, tolerance):
                    gap = -gap
                row["hand_gap"] = gap
                if abs(gap) > tolerance:
                    row["issues"].append("hand_inside" if gap < 0 else "hand_gap")
            if joint is not None:
                a, b, c = (_point(m, graph) for m in joint)
                angle = degrees((a - b).angle(c - b))
                row["angle_deg"] = angle
                if not lower - 1e-4 <= angle <= upper + 1e-4:
                    row["issues"].append("joint_limit")
            rows.append(row)
    return {"samples": rows, "flagged_frames": [r["frame"] for r in rows if r["issues"]]}
