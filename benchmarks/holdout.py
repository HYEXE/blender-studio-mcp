"""Six tasks specified before 0.7 implementation. Codex authored the calls in this session."""

PROMPTS = {
    "signal": "Build a signal from exactly two new objects: a cylinder Post of radius 0.08 and depth 1.4 centered at (3,0,0.7), and a sphere Lamp of radius 0.25 centered at (3,0,1.65). Give Lamp a metallic material with metallic 0.6 and roughness 0.25 and base color #F08020 (sRGB).",
    "spin": "Create a box Fin of full size (1.4,0.2,0.6) centered at (3,0,1). Animate its XYZ Euler rotation around Z from 0 at frame 3 to 1.57079633 radians at frame 23 in an action Turn with LINEAR interpolation.",
    "camera": "Create a perspective camera Scout at (4,-3,2), lens 65 mm, aimed at (0,0,0.5). Keep the original camera active.",
    "chain": "Create a connected armature named Tail at origin with three bones Bone_1, Bone_2, Bone_3 passing through (0,0,0), (0,0,0.6), (0.2,0,1), (0.5,0,1.2) in this order.",
    "reach": "Make a connected two-bone armature Reach at origin from (0,0,0) through (0.2,0,1) to (0,0,2), bones Bone_1 and Bone_2. Create a sphere Goal of radius 0.09 at (1,0,1). Add IK to Bone_2 targeting Goal with chain length 2.",
    "place": "Create a box Parcel of full size (1,1,0.6), initially centered at (1.25,0,0.55). Then ground it on z=0 and resolve penetration with Cube. Keep y=0 and shift it right by the smallest amount necessary, allowing 0.002 clearance. Maximum total move is 0.6.",
}
GUIDED = {
    "signal": [
        {"op": "cylinder", "name": "Post", "radius": 0.08, "depth": 1.4, "location": [3, 0, 0.7]},
        {"op": "sphere", "name": "Lamp", "radius": 0.25, "location": [3, 0, 1.65]},
        {"op": "material", "name": "Lamp", "color": "#F08020", "metallic": 0.6, "roughness": 0.25},
    ],
    "spin": [
        {"op": "box", "name": "Fin", "size": [1.4, 0.2, 0.6], "location": [3, 0, 1]},
        {
            "op": "animate",
            "name": "Fin",
            "clip": "Turn",
            "interpolation": "LINEAR",
            "keys": [
                {"frame": 3, "rotation": [0, 0, 0]},
                {"frame": 23, "rotation": [0, 0, 1.57079633]},
            ],
        },
    ],
    "camera": [
        {
            "op": "camera",
            "name": "Scout",
            "location": [4, -3, 2],
            "look_at": [0, 0, 0.5],
            "lens": 65,
        }
    ],
    "chain": [
        {
            "op": "chain",
            "name": "Tail",
            "points": [[0, 0, 0], [0, 0, 0.6], [0.2, 0, 1], [0.5, 0, 1.2]],
        }
    ],
    "reach": [
        {"op": "chain", "name": "Reach", "points": [[0, 0, 0], [0.2, 0, 1], [0, 0, 2]]},
        {"op": "sphere", "name": "Goal", "radius": 0.09, "location": [1, 0, 1]},
        {"op": "ik", "name": "Reach", "bone": "Bone_2", "target": "Goal", "chain_length": 2},
    ],
    "place": [
        {"op": "box", "name": "Parcel", "size": [1, 1, 0.6], "location": [1.25, 0, 0.55]},
        {"op": "place", "name": "Parcel", "obstacles": ["Cube"], "max_move": 0.6},
    ],
}

SDK = {
    "camera": """cam=studio.rendering.camera('Scout',(4,-3,2),(0,0,.5),lens=65,active=False)
result={'objects':[cam.name],'actions':[]}""",
    "chain": """rig=studio.rigging.chain('Tail',[(0,0,0),(0,0,.6),(.2,0,1),(.5,0,1.2)])
result={'objects':[rig.name],'actions':[]}""",
    "reach": """rig=studio.rigging.chain('Reach',[(0,0,0),(.2,0,1),(0,0,2)])
goal=studio.modeling.sphere('Goal',.09,(1,0,1))
studio.rigging.ik(rig,'Bone_2',goal,2)
result={'objects':[rig.name,goal.name],'actions':[]}""",
    "place": """p=studio.modeling.box('Parcel',(1,1,.6),(1.25,0,.55))
r=studio.repair.place(p,['Cube'],max_move=.6,apply=True)
assert r['after']['issues']==0
result={'objects':[p.name],'actions':[]}""",
}

ARM = """import bpy
arm=bpy.data.armatures.new(name)
rig=bpy.data.objects.new(name,arm)
bpy.context.scene.collection.objects.link(rig)
bpy.context.view_layer.objects.active=rig
rig.select_set(True)
bpy.ops.object.mode_set(mode='EDIT')
try:
    parent=None
    for i,(a,b) in enumerate(zip(points,points[1:]),1):
        bone=arm.edit_bones.new(f'Bone_{i}')
        bone.head=a
        bone.tail=b
        if parent:
            bone.parent=parent
            bone.use_connect=True
        parent=bone
finally:
    bpy.ops.object.mode_set(mode='OBJECT')
"""
BOX = """import bpy
bpy.ops.mesh.primitive_cube_add(size=1,location=pos)
o=bpy.context.view_layer.objects.active
o.name=name
o.scale=dims
bpy.ops.object.transform_apply(location=False,rotation=False,scale=True)
"""
RAW = {
    "signal": """import bpy
bpy.ops.mesh.primitive_cylinder_add(vertices=48,radius=.08,depth=1.4,location=(3,0,.7))
p=bpy.context.view_layer.objects.active
p.name='Post'
bpy.ops.mesh.primitive_uv_sphere_add(segments=32,ring_count=16,radius=.25,location=(3,0,1.65))
o=bpy.context.view_layer.objects.active
o.name='Lamp'
for f in o.data.polygons: f.use_smooth=True
m=bpy.data.materials.new('Amber')
m.use_nodes=True
inputs=m.node_tree.nodes.get('Principled BSDF').inputs
inputs['Base Color'].default_value=tuple(((x/255+.055)/1.055)**2.4 for x in (240,128,32))+(1,)
inputs['Metallic'].default_value=.6
inputs['Roughness'].default_value=.25
o.data.materials.append(m)
result={'objects':[p.name,o.name],'actions':[]}""",
    "spin": """pos=(3,0,1)
name='Fin'
dims=(1.4,.2,.6)
"""
    + BOX
    + """for f,z in [(3,0),(23,1.57079633)]:
    o.rotation_euler.z=z
    o.keyframe_insert(data_path='rotation_euler',frame=f)
a=o.animation_data.action
a.name='Turn'
for c in a.layers[0].strips[0].channelbags[0].fcurves:
    for k in c.keyframe_points: k.interpolation='LINEAR'
result={'objects':[o.name],'actions':[a.name]}""",
    "camera": """import bpy
from mathutils import Vector
c=bpy.data.cameras.new('Scout')
c.lens=65
o=bpy.data.objects.new('Scout',c)
bpy.context.scene.collection.objects.link(o)
o.location=(4,-3,2)
o.rotation_euler=(Vector((0,0,.5))-o.location).to_track_quat('-Z','Y').to_euler()
result={'objects':[o.name],'actions':[]}""",
    "chain": """name='Tail'
points=[(0,0,0),(0,0,.6),(.2,0,1),(.5,0,1.2)]
"""
    + ARM
    + """result={'objects':[rig.name],'actions':[]}""",
    "reach": """name='Reach'
points=[(0,0,0),(.2,0,1),(0,0,2)]
"""
    + ARM
    + """bpy.ops.mesh.primitive_uv_sphere_add(radius=.09,location=(1,0,1))
goal=bpy.context.view_layer.objects.active
goal.name='Goal'
ik=rig.pose.bones['Bone_2'].constraints.new('IK')
ik.target=goal
ik.chain_count=2
result={'objects':[rig.name,goal.name],'actions':[]}""",
    "place": """name='Parcel'
pos=(1.25,0,.55)
dims=(1,1,.6)
"""
    + BOX
    + """cube=bpy.data.objects['Cube']
start=o.location.copy()
o.location.z=o.dimensions.z/2
o.location.x=cube.location.x+(cube.dimensions.x+o.dimensions.x)/2+.001
assert (o.location-start).length<=.6
result={'objects':[o.name],'actions':[]}""",
}


def proposal(side, task):
    if side == "Lab":
        return "execute_blender_code", {"code": RAW[task]}
    if side in ("Full6", "Full7") and task in SDK:
        return "execute", {"action": "sdk", "code": SDK[task]}
    return "execute", {"steps": GUIDED[task]}
