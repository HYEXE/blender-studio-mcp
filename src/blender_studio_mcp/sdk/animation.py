# SPDX-License-Identifier: GPL-3.0-or-later

import bpy

from ._common import number, obj
from .scene import transform


def keyframe(target, frame, *, location=None, rotation=None, scale=None, interpolation="BEZIER"):
    """Insert transform keys with CONSTANT, LINEAR or BEZIER interpolation. 애니메이션 키프레임 보간
    Example: animation.keyframe('Cube',24,location=(1,0,0),interpolation='LINEAR')"""
    number(frame, -1048574, 1048574)
    values = {"location": location, "rotation_euler": rotation, "scale": scale}
    paths = [k for k, v in values.items() if v is not None]
    if not paths or interpolation not in {"CONSTANT", "LINEAR", "BEZIER"}:
        raise ValueError("Expected transform and valid interpolation")
    o = transform(target, location=location, rotation=rotation, scale=scale)
    for path in paths:
        if not o.keyframe_insert(data_path=path, frame=frame):
            raise RuntimeError(f"Keyframe failed for {path}")
    ad = o.animation_data
    for layer in ad.action.layers:
        for strip in layer.strips:
            bag = strip.channelbag(ad.action_slot)
            if bag:
                for curve in bag.fcurves:
                    if curve.data_path in paths:
                        for point in curve.keyframe_points:
                            if abs(point.co.x - frame) < 1e-4:
                                point.interpolation = interpolation
    return ad.action


def action(target, name):
    """Start a new action on an unanimated object. 액션 생성
    Example: clip = animation.action('Cube','Lift')"""
    o = obj(target)
    if o.animation_data and o.animation_data.action:
        raise ValueError("Active action already exists")
    clip = bpy.data.actions.new(name)
    slot = clip.slots.new("OBJECT", o.name)
    data = o.animation_data_create()
    data.action = clip
    data.action_slot = slot
    return clip
