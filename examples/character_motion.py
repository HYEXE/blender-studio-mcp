"""Blender SDK example. Supply cat_path and rabbit_path as absolute GLB paths in a clean scene."""

from studio import character, clips, export, materials, modeling


def load_actor(path):
    items = export.load(path)
    arm = next(o for o in items if o.type == "ARMATURE")
    body = next(o for o in items if o.type == "MESH" and o.find_armature() == arm)
    return arm, body


def activate(rig, track):
    data = rig.animation_data
    action = data.nla_tracks[track].strips[0].action
    data.action = action
    data.action_slot = action.slots[0]


actor, cat = load_actor(globals()["cat_path"])
avatar, rabbit = load_actor(globals()["rabbit_path"])
activate(actor, "wave")
transfer = clips.retarget(actor, avatar, range(43), name="Rabbit.Wave")
saved = clips.checkpoint(avatar)
handle = modeling.cylinder("Wand", 0.012, 0.29, (-0.31, -0.162, 0.46), 32)
materials.pbr(handle, "#F3B44B", metallic=0.45)
grip = clips.hand_contact(
    avatar,
    ["armL", "elbowL", "wristL"],
    handle,
    range(43),
    grip=(0, 0.012, 0),
    pole=(-0.6, 0, 0.2),
    name="Rabbit.Grip",
)
result = {
    "source": actor.name,
    "target": avatar.name,
    "transfer": transfer,
    "checkpoint": saved,
    "grip": grip,
    "weights": character.weights(rabbit),
    "meshes": [cat.name, rabbit.name],
}
