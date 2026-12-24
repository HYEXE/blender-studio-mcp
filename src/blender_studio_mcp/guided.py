# SPDX-License-Identifier: GPL-3.0-or-later

"""A small, opt-in action vocabulary with no free-form Python entry point."""

from .routes import Execute, schema_for

GUIDE = (
    "Use observe with kind=object and target for object details. "
    "For edits call execute once with steps. Each step is one JSON object. Names are returned automatically. "
    "Only use fields for that op. Positions are centers. Give full XYZ dimensions in size. "
    'Example: {"steps":[{"op":"box","name":"Shelf","location":[0,1,2],"size":[1,2,0.5]},'
    '{"op":"bevel","name":"Shelf","width":0.02,"segments":2}]}. '
    'For movement use {"steps":[{"op":"animate","name":"Shelf","clip":"Lift","interpolation":"LINEAR",'
    '"keys":[{"frame":2,"location":[0,1,2]},{"frame":30,"location":[0,1,4]}]}]}. '
    "camera(location,look_at,lens) keeps current camera active. area_light(location,look_at,power,diameter). "
    "chain(points) creates Bone_1 onward from XYZ points. ik(name=rig,bone,target,chain_length) uses a new mesh as goal. "
    "bind(name=mesh,armature,bone) assigns rigid weights. Create rig and mesh first. "
    "place(name,obstacles,floor,max_move) grounds a new mesh and resolves overlap. "
    "transform(location,rotation,scale) and wood(color,axis,roughness) apply to new meshes. "
    "Do not submit code or a result field. Never delete or overwrite."
)

DESCRIPTION = "Run SDK steps in order. Create one box per part. Bevel and material refer to a new mesh by name. Use animate for keyframes."


def schema():
    steps = schema_for(Execute)["properties"]["steps"]
    steps["items"]["properties"]["keys"]["items"].update(
        properties={
            "frame": {"type": "integer"},
            "location": {"type": "array", "items": {"type": "number"}},
            "rotation": {"type": "array", "items": {"type": "number"}},
            "scale": {"type": "array", "items": {"type": "number"}},
        },
        additionalProperties=False,
    )
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["steps"],
        "properties": {
            "steps": steps,
            "preflight": {"type": "boolean", "description": "True only to check without writing."},
        },
    }
