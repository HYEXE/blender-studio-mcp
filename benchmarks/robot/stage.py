"""Common render stage. Run on a fresh copy of the robot scene."""

import bpy
from mathutils import Vector

s = bpy.context.scene
rig = s.objects["Pilot"]
cam = s.objects["Camera"]
s.camera = cam
s.objects["Light"].hide_render = True
cam.data.type = "ORTHO"
cam.data.ortho_scale = 3.27


def frame_view(clip, frame, angle=0.35):
    action = bpy.data.actions[clip]
    rig.animation_data.action = action
    rig.animation_data.action_slot = action.slots[0]
    s.frame_start, s.frame_end = map(int, action.frame_range)
    s.frame_set(frame)
    center = Vector(
        (0.11 if clip == "Wave" else 0, -0.88 * (frame - 1) / 32 if clip == "Walk" else 0, 1.264)
    )
    cam.location = center + Vector((angle * 6, -6, 1.41))
    cam.rotation_euler = (center - cam.location).to_track_quat("-Z", "Y").to_euler()


def area(label, location, power, size, color):
    light = bpy.data.lights.new(label, "AREA")
    light.energy = power
    light.shape = "DISK"
    light.size = size
    light.color = color
    lamp = bpy.data.objects.new(label, light)
    s.collection.objects.link(lamp)
    lamp.location = location
    lamp.rotation_euler = (Vector((0, 0, 1.22)) - lamp.location).to_track_quat("-Z", "Y").to_euler()


area("Key", (-3, -4, 6), 520, 4, (1, 0.85, 0.71))
area("Fill", (4, -2.6, 3.2), 350, 3, (0.59, 0.8, 1))
area("Edge", (1, 2.4, 4.4), 660, 2.6, (0.78, 0.92, 1))
s.world.node_tree.nodes.get("Background").inputs["Color"].default_value = (0.38, 0.52, 0.66, 1)
s.world.node_tree.nodes.get("Background").inputs["Strength"].default_value = 0.38
mesh = bpy.data.meshes.new("Backdrop")
mesh.from_pydata(
    [(-100, -100, -0.003), (100, -100, -0.003), (100, 100, -0.003), (-100, 100, -0.003)],
    [],
    [(0, 1, 2, 3)],
)
ground = bpy.data.objects.new("Backdrop", mesh)
s.collection.objects.link(ground)
mat = bpy.data.materials.new("Blue slate")
shader = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
shader.inputs["Base Color"].default_value = (0.108, 0.175, 0.224, 1)
shader.inputs["Roughness"].default_value = 0.84
mat.diffuse_color = (0.108, 0.175, 0.224, 1)
mesh.materials.append(mat)
s.render.engine = "CYCLES"
s.cycles.device = "CPU"
s.cycles.samples = 12
s.cycles.seed = 37
s.cycles.use_denoising = True
s.render.resolution_x = s.render.resolution_y = 512
s.render.resolution_percentage = 100
s.render.image_settings.file_format = "PNG"
s.view_settings.view_transform = "AgX"
s.view_settings.look = "AgX - Medium High Contrast"
frame_view("Idle", 1)
