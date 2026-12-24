# SPDX-License-Identifier: GPL-3.0-or-later

"""Render named angles and sampled frames with consistent camera framing."""

import bpy
from mathutils import Vector

from ._common import number, object_mode, objects
from .inspection import _frames, _time
from .rendering import _preview

_VIEWS = {
    "front": (0, -1, 0),
    "back": (0, 1, 0),
    "left": (-1, 0, 0),
    "right": (1, 0, 0),
    "top": (0, 0, 1),
    "perspective": (1.05, -2.1, 1.08),
}


def _bounds(items, offsets=None):
    graph = bpy.context.evaluated_depsgraph_get()
    bounds = []
    for item in items:
        source = item.evaluated_get(graph)
        if source.type != "MESH" or not source.data.polygons:
            raise ValueError("Sheets require nonempty meshes")
        matrix = source.matrix_world.copy()
        if offsets and item in offsets:
            matrix.translation += offsets[item]
        bounds.extend(matrix @ Vector(c) for c in source.bound_box)
    return bounds


def _tile(items, view, framing, size, samples, ground=None, offsets=None):
    angles = _VIEWS[view]
    return _preview(
        items,
        size,
        samples,
        angles,
        ground is not None,
        framing=framing,
        perspective=view == "perspective",
        ground_z=ground,
        offsets=offsets,
    )["_studio_png"]


def _sheet(labels, tiles, columns, mode):
    if sum(map(len, tiles)) > 3500000:
        raise ValueError("Reduce tile size or number of views")
    return {"mode": mode, "labels": labels, "columns": columns, "_studio_tiles": tiles}


def sheet(targets, *, views=None, frames=None, size=256, samples=12):
    """Compare front, back, left, right, top and perspective views or sampled frames. 다각도 프레임 모아보기
    Example: result = review.sheet(['Desk.Top','Lamp.Globe'],views=['front','perspective'])"""
    object_mode()
    items = objects(targets)
    if views is None:
        views = ["perspective"] if frames is not None else list(_VIEWS)
    if (
        not views
        or len(views) > 6
        or len(set(views)) != len(views)
        or any(v not in _VIEWS for v in views)
    ):
        raise ValueError("Choose unique named views: " + ", ".join(_VIEWS))
    if type(size) != int or type(samples) != int:
        raise ValueError("Integer size and samples required")
    number(size, 96, 384)
    number(samples, 1, 32)
    sequence = _frames(frames, 12) if frames is not None else [None]
    if len(sequence) * len(views) > 12:
        raise ValueError("At most 12 tiles")
    tiles = []
    labels = []
    with _time() as scene:
        bounds = []
        for f in sequence:
            if f is not None:
                scene.frame_set(f)
            bounds.extend(_bounds(items))
        for f in sequence:
            if f is not None:
                scene.frame_set(f)
            for v in views:
                tiles.append(_tile(items, v, bounds, size, samples))
                labels.append(v.upper() if f is None else f"F {f:04d}  /  {v.upper()}")
    columns = len(views) if len(sequence) > 1 and 1 < len(views) <= 3 else min(3, len(tiles))
    return _sheet(labels, tiles, columns, "frames" if frames is not None else "views")


def _comparison(items, offsets, floor):
    # Shift the temporary render copies only. No replay of changes in the source scene.
    bounds = _bounds(items, offsets) + _bounds(items)
    bounds.append(Vector((min(p.x for p in bounds), min(p.y for p in bounds), floor)))
    tiles = [
        _tile(items, "perspective", bounds, 320, 14, floor, shift) for shift in (offsets, None)
    ]
    return _sheet(["BEFORE", "AFTER"], tiles, 2, "comparison")
