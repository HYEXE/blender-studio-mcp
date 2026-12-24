"""Paired, single-call workloads. No client uses the other client's helpers."""

RAW_BOX = """import bpy
def box(name,size,pos):
    bpy.ops.mesh.primitive_cube_add(size=1,location=pos)
    o=bpy.context.view_layer.objects.active
    o.name=name
    o.scale=size
    bpy.ops.object.transform_apply(location=False,rotation=False,scale=True)
    return o
"""
SDK_BOX = "from studio.modeling import box,bevel\n"
TABLE = """parts=[box('Top',(1.6,0.8,0.08),(3,0,0.76))]
for i,x in enumerate((2.32,3.68)):
    for j,y in enumerate((-0.3,0.3)):
        parts.append(box(f'Leg{i}{j}',(0.08,0.08,0.72),(x,y,0.36)))
result={'names':[o.name for o in parts]}"""
TILE = "tile=box('Tile',(2,1,0.2),(3,0,0.1))\n"
RAW_KEYS = """import bpy
cube=bpy.data.objects['Cube']
for f,x in [(1,0),(21,4)]:
    cube.location=(x,0,0)
    cube.keyframe_insert(data_path='location',frame=f)
action=cube.animation_data.action
action.name='Slide'
for curve in action.layers[0].strips[0].channelbags[0].fcurves:
    for k in curve.keyframe_points:
        k.interpolation='LINEAR'
result={'name':action.name}"""
SDK_KEYS = """from studio import animation
clip=animation.action('Cube','Slide')
for f,x in [(1,0),(21,4)]:
    animation.keyframe('Cube',f,location=(x,0,0),interpolation='LINEAR')
result={'name':clip.name}"""
RAW_PLACE = """import bpy
from mathutils import Vector
box=bpy.data.objects['Cube']
ball=bpy.data.objects['Ball']
def bounds(o):
    return [o.matrix_world@Vector(p) for p in o.bound_box]
ball.location.z-=min(v.z for v in bounds(ball))
ball.location.x+=max(v.x for v in bounds(box))-min(v.x for v in bounds(ball))+0.001
bpy.context.view_layer.update()
result={'location':list(ball.location)}"""
SDK_PLACE = """from studio import repair,scene
repair.place("Ball",["Cube"],apply=True)
result={'location':list(scene.get('Ball').location)}"""
RAW_RIG = """import bpy
rig=bpy.data.objects['Armature']
result={'bones':{b.name:b.parent.name if b.parent else None for b in rig.data.bones}}"""
SDK_RIG = """from studio import character
result={'bones':{b['name']:b['parent'] for b in character.analyze('Armature')['bones']}}"""
RAW_TRANSFER = """import bpy
src=bpy.data.objects['Armature']
dst=bpy.data.objects['Armature.001']
dst.animation_data.action=bpy.data.actions.new("Wave")
names=dst.pose.bones.keys()
def height(rig):
    z=[rig.data.bones[n].head_local.z for n in names]
    return max(z)-min(z)
scale=height(dst)/height(src)
for f in range(43):
    bpy.context.scene.frame_set(f)
    for n in names:
        a,b=src.pose.bones[n],dst.pose.bones[n]
        axis=b.bone.matrix_local.to_quaternion().inverted()@a.bone.matrix_local.to_quaternion()
        loc,q,s=a.matrix_basis.decompose()
        b.location=(axis@loc)*scale
        b.rotation_quaternion=axis@q@axis.inverted()
        b.scale=s
        for k in ('location','rotation_quaternion','scale'):
            b.keyframe_insert(data_path=k,frame=f)
result={'action':dst.animation_data.action.name}"""
SDK_TRANSFER = """from studio import clips
clip=clips.retarget('Armature','Armature.001',range(43),name='Wave')
result={'action':clip['action']}"""
RAW_LOD = """import bpy
original=bpy.data.objects['body-rabbit']
o=original.copy()
o.data=original.data.copy()
bpy.context.scene.collection.objects.link(o)
bpy.context.view_layer.objects.active=o
m=o.modifiers.new('LOD','DECIMATE')
m.ratio=0.5
m.use_collapse_triangulate=True
o.modifiers.move(len(o.modifiers)-1,0)
bpy.ops.object.modifier_apply(modifier=m.name)
for v in o.data.vertices:
    weights=sorted([(w.weight,w.group) for w in v.groups],reverse=True)
    total=sum(w for w,_ in weights[:4])
    if len(weights)>4 or abs(total-1)>1e-5:
        for i,(w,g) in enumerate(weights):
            if i<4:
                o.vertex_groups[g].add([v.index],w/total,'REPLACE')
            else:
                o.vertex_groups[g].remove([v.index])
result={'mesh':o.name}"""
SDK_LOD = """from studio import game
result={'mesh':game.lod('body-rabbit',[0.5])['levels'][0]['mesh']}"""
CASES = {
    "detail": (
        ("get_object_detail_summary", {"name": "Cube"}),
        ("observe", {"kind": "object", "target": "Cube"}),
    ),
    "symbol": (
        ("get_python_api_docs", {"identifier": "bpy.types.Object.location"}),
        ("search", {"scope": "symbol", "query": "bpy.types.Object.location"}),
    ),
    "bevel": (
        RAW_BOX
        + TILE
        + """m=tile.modifiers.new('Bevel','BEVEL')
m.width=0.04
m.segments=3
m.limit_method='ANGLE'
m.harden_normals=True
result={'name':tile.name}""",
        SDK_BOX + TILE + "bevel(tile,0.04,3)\nresult={'name':tile.name}",
    ),
    "table": (RAW_BOX + TABLE, SDK_BOX + TABLE),
    "keys": (RAW_KEYS, SDK_KEYS),
    "placement": (RAW_PLACE, SDK_PLACE),
    "rig": (RAW_RIG, SDK_RIG),
    "transfer": (RAW_TRANSFER, SDK_TRANSFER),
    "lod": (RAW_LOD, SDK_LOD),
}
CHARACTER = {"rig", "transfer", "lod"}


def plan(case, side):
    code = CASES[case][int(side == "Studio")]
    if isinstance(code, tuple):
        return code
    if side == "Studio":
        return "execute", {"action": "sdk", "code": code}
    return "execute_blender_code", {"code": code}


SETUP_PLACEMENT = """import bpy
cube=bpy.data.objects['Cube']
cube.location.z=1
bpy.ops.mesh.primitive_uv_sphere_add(segments=32,ring_count=16,radius=0.5,location=(1.2,0,0.8))
bpy.context.view_layer.objects.active.name='Ball'
bpy.context.view_layer.update()
result={'ready':True}"""
SETUP_RIG = """import bpy
for path in paths:
    bpy.ops.import_scene.gltf(filepath=path)
for name,track in [('Armature','wave'),('Armature.001','idle')]:
    ad=bpy.data.objects[name].animation_data
    ad.action=ad.nla_tracks[track].strips[0].action
bpy.context.scene.frame_set(0)
result={'ready':True}"""

# Fixture-specific raw FK solution. Uses the same joint-head objective, no SDK import.
RAW_IK = """import bpy
from mathutils import Vector
from math import sqrt
rig=bpy.data.objects['Armature.001']
ad=rig.animation_data
ad.action=ad.action.copy()
ad.action.name="Corrected"
a,b,c=[rig.pose.bones[n] for n in names]
poses={}
for f in frames:
    bpy.context.scene.frame_set(f)
    poses[f]=[o.rotation_quaternion.copy() for o in (a,b,c)]
paths={o.path_from_id('rotation_quaternion') for o in (a,b,c)}
for curve in ad.action.layers[0].strips[0].channelbags[0].fcurves:
    if curve.data_path in paths:
        keys=curve.keyframe_points
        for i in reversed(range(len(keys))):
            t=keys[i].co.x
            if frames[0]<=t<=frames[-1] and not t.is_integer():
                keys.remove(keys[i],fast=True)
        curve.update()
for f in frames:
    bpy.context.scene.frame_set(f)
    for bone,rotation in zip((a,b,c),poses[f]):
        bone.rotation_quaternion=rotation
    bpy.context.view_layer.update()
    goal=rig.matrix_world.inverted() @ Vector(target)
    v=goal-a.head
    distance=v.length
    v.normalize()
    x=(a.head-b.head).length
    y=(b.head-c.head).length
    d=(distance**2+x*x-y*y)/(2*distance)
    offset=rig.matrix_world.inverted()@Vector(pole)-a.head
    side=(offset-v*offset.dot(v)).normalized()
    joint=a.head+d*v+sqrt(max(0,x*x-d*d))*side
    end=c.matrix.copy()
    for bone,child,aim in [(a,b,joint),(b,c,goal)]:
        q=(child.head-bone.head).rotation_difference(aim-bone.head)
        m=q.to_matrix().to_4x4()@bone.matrix
        m.translation=bone.head
        bone.matrix=m
        bone.keyframe_insert(data_path="rotation_quaternion",frame=f)
        bpy.context.view_layer.update()
    end.translation=c.head
    c.matrix=end
    c.keyframe_insert(data_path="rotation_quaternion",frame=f)
result={'action':ad.action.name}"""
FOOT = """names=['thighR','shinR','shoeR']
target=(0.122,-0.387,0.068)
pole=(0.2,-1.4,0.15)
frames=range(7,17)
"""
HAND = """names=['armL','elbowL','wristL']
target=(-0.29,-0.11,0.48)
pole=(-0.6,0,0.2)
frames=range(43)
"""
SETUP_CONTACT = """import bpy
rig=bpy.data.objects['Armature.001']
ad=rig.animation_data
ad.action=ad.nla_tracks['walk' if foot else 'wave'].strips[0].action.copy()
ad.action.name='Input'
if foot:
    for f in range(25):
        rig.location.y=-0.03*f
        rig.keyframe_insert(data_path='location',frame=f)
else:
    bpy.ops.mesh.primitive_cylinder_add(radius=0.012,depth=0.29,location=(-0.29,-0.122,0.48))
    bpy.context.view_layer.objects.active.name='Wand'
bpy.context.scene.frame_set(0)
result={'ready':True}"""
RAW_EXPORT = """import bpy
objects=bpy.data.objects
rig=objects['Armature.001']
body=objects['body-rabbit']
for o in bpy.context.view_layer.objects:
    o.select_set(o in (rig,body))
bpy.context.view_layer.objects.active=rig
bpy.ops.export_scene.gltf(filepath=path,use_selection=True,export_format='GLB',export_apply=True,export_animations=True,export_animation_mode='ACTIVE_ACTIONS',export_frame_range=True,export_force_sampling=True,export_yup=True,export_skins=True)
result={'ok':True}"""
SDK_EXPORT = """from studio import game
game.export_asset(['Armature.001','body-rabbit'],path,preset='three')
result={'ok':True}"""
PING = "import bpy\nresult={'count':len(bpy.context.scene.objects)}"
RAW_UNDO = """import bpy
o=bpy.data.objects['Ball']
saved=o.location.copy()
try:
    o.location.z=o.dimensions.z/2
    bpy.context.view_layer.update()
    elapsed=(o.location-saved).length
    if elapsed>0.05:
        raise ValueError("Limit exceeded")
except ValueError:
    o.location=saved
    result={'status':'rolled_back'}"""
SDK_UNDO = """from studio import repair
r=repair.place('Ball',['Cube'],apply=True,max_move=0.05)
result={'status':r['status']}"""
CASES.update(
    {
        "raw": (("execute_blender_code", {"code": PING}), ("execute", {"code": PING})),
        "operator": (
            ("get_python_api_docs", {"identifier": "bpy.ops.mesh.primitive_cube_add"}),
            ("search", {"scope": "symbol", "query": "bpy.ops.mesh.primitive_cube_add"}),
        ),
        "undo": (RAW_UNDO, SDK_UNDO),
        "foot": (
            FOOT + RAW_IK,
            """from studio import clips
r=clips.foot_lock('Armature.001',['thighR','shinR','shoeR'],range(7,17),anchor=(0.122,-0.387,0.068),pole=(0.2,-1.4,0.15),name='Corrected')
result={'action':r['action']}""",
        ),
        "hand": (
            HAND + RAW_IK,
            """from studio import clips
r=clips.hand_contact('Armature.001',['armL','elbowL','wristL'],'Wand',range(43),grip=(0,0.012,0),pole=(-0.6,0,0.2),name='Corrected')
result={'action':r['action']}""",
        ),
        "export": (RAW_EXPORT, SDK_EXPORT),
    }
)
CHARACTER.update({"hand", "foot", "export"})
