# SPDX-License-Identifier: GPL-3.0-or-later

import base64
import tempfile
from pathlib import Path

import bpy
from mathutils import Vector

from ._common import link, number, object_mode, objects, vec


def _aim(o, point):
    o.rotation_euler = (Vector(point) - o.location).to_track_quat("-Z", "Y").to_euler()


def camera(name, location, look_at=(0, 0, 0), *, lens=50, active=True):
    """Place a perspective camera and optionally set it active. 카메라
    Example: cam = rendering.camera('Cam',(3,-4,2),(0,0,0.5))"""
    position = vec(location)
    point = vec(look_at)
    if position == point:
        raise ValueError("Camera and target coincide")
    number(lens, 1, 5000)
    data = bpy.data.cameras.new(name)
    data.lens = lens
    cam = link(name, data, position)
    _aim(cam, point)
    if active:
        bpy.context.scene.camera = cam
    return cam


def area_light(name, location, look_at=(0, 0, 0), *, power=300, size=2):
    """Place a disk area light aimed at a point. 면 조명
    Example: light = rendering.area_light('Key',(-2,-3,4),power=450)"""
    position = vec(location)
    point = vec(look_at)
    number(power, 0)
    number(size, 1e-6)
    data = bpy.data.lights.new(name, "AREA")
    data.energy = power
    data.shape = "DISK"
    data.size = size
    light = link(name, data, position)
    _aim(light, point)
    return light


def preview(targets, *, resolution=512, samples=12, view=(1.1, -1.8, 1.0), floor=True):
    """Return a square Cycles PNG of evaluated meshes with temporary lights and camera. Set result directly. 미리보기 렌더링
    Example: result = rendering.preview(['Top','Leg'],resolution=512)"""
    return _preview(targets, resolution, samples, view, floor)


def _preview(
    targets,
    resolution,
    samples,
    view,
    floor,
    *,
    framing=None,
    perspective=False,
    ground_z=None,
    offsets=None,
):
    object_mode()
    items = objects(targets)
    if any(o.type != "MESH" for o in items):
        raise ValueError("Preview takes mesh objects")
    if type(resolution) != int or type(samples) != int:
        raise ValueError("Resolution and samples must be integers")
    number(resolution, 64, 1024)
    number(samples, 1, 64)
    direction = Vector(vec(view))
    if direction.length < 1e-6:
        raise ValueError("Nonzero viewing direction required")
    direction.normalize()
    graph = bpy.context.evaluated_depsgraph_get()
    scene = bpy.data.scenes.new("Studio Preview")
    copies = []
    resources = []

    def add(data):
        resources.append(data)
        item = bpy.data.objects.new("Studio Preview", data)
        copies.append(item)
        scene.collection.objects.link(item)
        return item

    try:
        bounds = []
        for o in items:
            source = o.evaluated_get(graph)
            mesh = bpy.data.meshes.new_from_object(source, depsgraph=graph)
            copy = add(mesh)
            matrix = source.matrix_world.copy()
            if offsets and o in offsets:
                matrix.translation += offsets[o]
            copy.matrix_world = matrix
            for index, slot in enumerate(source.material_slots):
                if slot.link == "OBJECT":
                    copy.material_slots[index].material = slot.material
            bounds.extend(matrix @ Vector(c) for c in source.bound_box)
        if framing is not None:
            bounds = framing
        low = Vector(tuple(map(min, zip(*bounds))))
        high = Vector(tuple(map(max, zip(*bounds))))
        center = (low + high) * 0.5
        span = (high - low).length
        if span < 1e-5:
            raise ValueError("Empty bounds")
        cam = add(bpy.data.cameras.new("Studio Preview"))
        scene.camera = cam
        cam.location = center + direction * span * 3
        _aim(cam, center)
        cam.data.type = "ORTHO"
        inv = cam.rotation_euler.to_matrix().transposed()
        projected = [inv @ (p - center) for p in bounds]
        cam.data.ortho_scale = 2.5 * max(max(abs(p.x), abs(p.y)) for p in projected)
        if perspective:
            cam.data.type = "PERSP"
            cam.data.sensor_fit = "HORIZONTAL"
            cam.data.lens = 50
            radius = max(max(abs(p.x), abs(p.y)) for p in projected)
            cam.location = center + direction * (
                max(p.z for p in projected) + max(radius * 3.35, span * 0.2)
            )
        cam.data.clip_start = max(0.0001, span * 0.001)
        cam.data.clip_end = max(10, span * 10)
        if floor:
            ground = add(bpy.data.meshes.new("Studio Floor"))
            r = span * 8
            ground.data.from_pydata(
                [(-r, -r, 0), (r, -r, 0), (r, r, 0), (-r, r, 0)], [], [(0, 1, 2, 3)]
            )
            ground.location = (
                center.x,
                center.y,
                low.z - 0.0001 * span if ground_z is None else ground_z - 0.0001 * span,
            )
        lights = [
            ((-1.1, -1.3, 2.0), 240, (1, 0.85, 0.7)),
            ((1.6, -0.5, 0.8), 85, (0.76, 0.86, 1)),
            ((0.2, 1.3, 1.6), 170, (1, 0.93, 0.81)),
        ]
        if not floor:
            lights.append(((0, -0.4, -1.4), 65, (0.94, 0.97, 1)))
        for offset, power, rgb in lights:
            light = add(bpy.data.lights.new("Studio Preview", "AREA"))
            light.location = center + Vector(offset) * span
            _aim(light, center)
            light.data.energy = power * span**2
            light.data.size = 1.5 * span
            light.data.color = rgb
        world = bpy.data.worlds.new("Studio Preview")
        resources.append(world)
        scene.world = world
        world.color = (0.28, 0.3, 0.34)
        scene.view_settings.look = "AgX - Medium High Contrast"
        scene.view_settings.exposure = -0.85
        rd = scene.render
        rd.engine = "CYCLES"
        rd.film_transparent = not floor
        rd.resolution_x = rd.resolution_y = resolution
        rd.resolution_percentage = 100
        rd.image_settings.file_format = "PNG"
        scene.cycles.samples = samples
        scene.cycles.device = "CPU"
        scene.cycles.use_denoising = True
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "preview.png"
            rd.filepath = str(path)
            if "FINISHED" not in bpy.ops.render.render(scene=scene.name, write_still=True):
                raise RuntimeError("Preview render cancelled")
            if path.stat().st_size > 750000:
                raise ValueError("Preview over 750 KB. Reduce resolution.")
            return {
                "objects": [o.name for o in items],
                "resolution": resolution,
                "_studio_png": base64.b64encode(path.read_bytes()).decode("ascii"),
            }
    finally:
        bpy.data.scenes.remove(scene)
        for copy in copies:
            bpy.data.objects.remove(copy, do_unlink=True)
        bpy.data.batch_remove(ids=[data for data in resources if data.users == 0])
