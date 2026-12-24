# SPDX-License-Identifier: GPL-3.0-or-later

from contextlib import contextmanager
from math import isfinite

import bpy


def number(value, low=None, high=None):
    if type(value) not in (float, int) or not isfinite(value):
        raise ValueError("Expected finite number")
    if (low is not None and value < low) or (high is not None and value > high):
        raise ValueError(f"{value} outside [{low}, {high}]")
    return value


def vec(value, low=None):
    if len(value) != 3:
        raise ValueError("Expected an XYZ triple")
    return tuple(number(v, low) for v in value)


def obj(target, kind=None):
    o = bpy.context.scene.objects.get(target) if isinstance(target, str) else target
    if not isinstance(o, bpy.types.Object) or bpy.context.scene.objects.get(o.name) != o:
        raise ValueError(f"Object not in current scene: {target}")
    if kind and o.type != kind:
        raise ValueError(f"{o.name} must be {kind}")
    return o


def objects(targets):
    if isinstance(targets, (str, bpy.types.Object)):
        targets = [targets]
    result = list(dict.fromkeys(obj(o) for o in targets))
    if not result:
        raise ValueError("Expected at least one object")
    return result


def link(name, data, location):
    position = vec(location)
    o = bpy.data.objects.new(name, data)
    bpy.context.scene.collection.objects.link(o)
    o.location = position
    return o


def object_mode():
    if bpy.context.mode != "OBJECT":
        raise ValueError("Switch to Object Mode first")


@contextmanager
def selection():
    object_mode()
    layer = bpy.context.view_layer
    active = layer.objects.active
    before = [o for o in layer.objects if o.select_get()]
    try:
        yield
    finally:
        for o in layer.objects:
            o.select_set(o in before)
        layer.objects.active = active
