# SPDX-License-Identifier: GPL-3.0-or-later

import bpy

from ._common import obj, object_mode, objects, vec


def get(name):
    """Find an object in the current scene. 오브젝트 조회
    Example: cube = scene.get('Cube')"""
    return obj(name)


def select(targets):
    """Select only these objects and activate the first. 선택
    Example: scene.select(['Cube', 'Camera'])"""
    object_mode()
    items = objects(targets)
    layer = bpy.context.view_layer
    layer.update()
    if any(layer.objects.get(o.name) != o or not o.visible_get() or o.hide_select for o in items):
        raise ValueError("Targets must be visible and selectable")
    for o in layer.objects:
        o.select_set(o in items)
    layer.objects.active = items[0]
    return items


def transform(target, *, location=None, rotation=None, scale=None):
    """Set local XYZ transform in radians. 위치 회전 크기
    Example: scene.transform('Cube', location=(1,0,0))"""
    o = obj(target)
    values = {
        k: vec(v)
        for k, v in [("location", location), ("rotation_euler", rotation), ("scale", scale)]
        if v is not None
    }
    if rotation is not None and o.rotation_mode in ("QUATERNION", "AXIS_ANGLE"):
        raise ValueError("Euler rotation mode required")
    for k, v in values.items():
        setattr(o, k, v)
    return o


def duplicate(target, name, *, location=None, linked=False):
    """Copy an object, optionally sharing its mesh. 복제
    Example: copy = scene.duplicate('Cube','Twin',location=(3,0,0))"""
    source = obj(target)
    position = vec(location) if location is not None else source.location.copy()
    copy = source.copy()
    if source.data and not linked:
        copy.data = source.data.copy()
    copy.name = name
    copy.location = position
    for collection in source.users_collection:
        if (
            collection == bpy.context.scene.collection
            or collection in bpy.context.scene.collection.children_recursive
        ):
            collection.objects.link(copy)
    return copy


def organize(targets, collection, *, move=False):
    """Link into a collection, optionally unlinking other local memberships. 컬렉션 정리
    Example: scene.organize('Cube','Furniture',move=True)"""
    items = objects(targets)
    root = bpy.context.scene.collection
    local = [root, *root.children_recursive]
    dest = next((c for c in local if c.name == collection), None)
    if move and any(len(o.users_scene) > 1 for o in items):
        raise ValueError("Cannot move objects shared between scenes")
    if dest is None:
        dest = bpy.data.collections.new(collection)
        root.children.link(dest)
    for o in items:
        if o.name not in dest.objects:
            dest.objects.link(o)
        if move:
            for other in tuple(o.users_collection):
                if other != dest and other in local:
                    other.objects.unlink(o)
    return dest
