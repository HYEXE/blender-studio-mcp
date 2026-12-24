"""All submitted code goes through MCP, including geometry and trajectory definitions."""

from pathlib import Path

from .design import BONES

ROOT = Path(__file__).parent

POSES = (ROOT / "poses.py").read_text()
SETUP = """import bpy
s=bpy.context.scene
s.render.fps=24
s.frame_start=1
s.frame_end=49
"""
GEOM = """import math,bmesh
from mathutils import Vector, Matrix
points=[]; polys=[]; ids=[]; groups=[]
for binding,mat,center,size,edge,axis in PARTS:
    bm=bmesh.new()
    if edge>0: bmesh.ops.create_cube(bm,size=1)
    elif edge<0: bmesh.ops.create_cone(bm,cap_ends=True,segments=24,radius1=.5,radius2=.5,depth=1)
    else: bmesh.ops.create_uvsphere(bm,u_segments=16,v_segments=10,radius=.5)
    bmesh.ops.scale(bm,vec=size,verts=list(bm.verts))
    if edge>0: bmesh.ops.bevel(bm,geom=list(bm.edges),offset=edge,segments=3,affect='EDGES',profile=.5)
    m=Matrix.Identity(3) if axis=='Z' else Matrix.Rotation(math.pi/2,3,'Y' if axis=='X' else 'X')
    bm.verts.index_update()
    start=len(points)
    points.extend(tuple(Vector(center)+m@v.co) for v in bm.verts)
    polys.extend(tuple(start+v.index for v in f.verts) for f in bm.faces)
    ids.extend([list(PALETTE).index(mat)]*len(bm.faces))
    groups.append((binding,start,len(points)))
    bm.free()
me=bpy.data.meshes.new('Pip')
me.from_pydata(points,[],polys)
body=bpy.data.objects.new('Pip',me)
bpy.context.scene.collection.objects.link(body)
"""
RAW_MATS = """for key,(hexcode,rough,metal,emit) in PALETTE.items():
    mat=bpy.data.materials.new(key)
    def linear(c):
        x=c/255
        return x/12.92 if x<=.04045 else ((x+.055)/1.055)**2.4
    rgba=tuple(linear(c) for c in bytes.fromhex(hexcode[1:]))+(1,)
    mat.diffuse_color=rgba
    inp=next(n for n in mat.node_tree.nodes if n.type=='BSDF_PRINCIPLED').inputs
    for k,v in [('Base Color',rgba),('Roughness',rough),('Metallic',metal),('Emission Color',rgba),('Emission Strength',emit)]: inp[k].default_value=v
    me.materials.append(mat)
"""
OLD_MATS = """for i,(key,(color,rough,metal,emit)) in enumerate(PALETTE.items()):
    if i: first=me.materials[0]
    mat=studio.materials.pbr(body,color,roughness=rough,metallic=metal,name=key)
    inp=next(n for n in mat.node_tree.nodes if n.type=='BSDF_PRINCIPLED').inputs
    inp['Emission Color'].default_value=mat.diffuse_color
    inp['Emission Strength'].default_value=emit
    if i:
        me.materials[0]=first
        me.materials.append(mat)
"""
WEIGHTS = """me.polygons.foreach_set('material_index',ids)
me.update()
for binding,a,b in groups:
    for bone,w in ({binding:1} if isinstance(binding,str) else binding).items():
        g=body.vertex_groups.get(bone) or body.vertex_groups.new(name=bone)
        g.add(list(range(a,b)),w,'REPLACE')
"""
RIG = """arm=bpy.data.armatures.new('Pilot')
rig=bpy.data.objects.new('Pilot',arm)
s.collection.objects.link(rig)
bpy.context.view_layer.objects.active=rig
rig.select_set(True)
bpy.ops.object.mode_set(mode='EDIT')
try:
    for key,head,tail,parent in bones:
        b=arm.edit_bones.new(key)
        b.head=head
        b.tail=tail
        if parent:
            b.parent=arm.edit_bones[parent]
            b.use_connect=(b.head-b.parent.tail).length<1e-6
finally:
    bpy.ops.object.mode_set(mode='OBJECT')
body.modifiers.new('Skin','ARMATURE').object=rig
body.parent=rig
"""
BAKE = """from mathutils import Euler,Vector
ad=rig.animation_data_create()
for label in labels:
    act=bpy.data.actions.new(label)
    act.use_fake_user=True
    ad.action=act
    ad.action_slot=act.slots.new('OBJECT',rig.name)
    last={}
    for frame,offset,angles in poses(label):
        q={b.name:Euler(angles.get(b.name,(0,0,0))).to_quaternion() for b in rig.pose.bones}
        for bone in rig.pose.bones:
            key=bone.name
            rest=bone.bone.matrix_local.to_quaternion()
            delta=q[key]
            if bone.parent: delta=q[bone.parent.name].inverted()@delta
            else:
                bone.location=rest.inverted()@Vector(offset)
                bone.keyframe_insert(data_path='location',frame=frame,group=key)
            local=rest.inverted()@delta@rest
            if key in last and local.dot(last[key])<0: local.negate()
            last[key]=local.copy()
            bone.rotation_quaternion=local
            bone.keyframe_insert(data_path='rotation_quaternion',frame=frame,group=key)
    for c in act.layers[0].strips[0].channelbags[0].fcurves:
        for k in c.keyframe_points: k.interpolation='LINEAR'
"""
RAW_EXPORT = """bpy.ops.object.select_all(action='DESELECT')
for o in [rig,body]: o.select_set(True)
bpy.context.view_layer.objects.active=rig
for label in labels:
    activate(label)
    bpy.ops.export_scene.gltf(filepath=str(root/(label+'.glb')),use_selection=True,export_format='GLB',export_apply=True,export_animations=True,export_animation_mode='ACTIVE_ACTIONS',export_frame_range=True,export_force_sampling=True,export_yup=True,export_skins=True)
    bpy.ops.export_scene.fbx(filepath=str(root/(label+'.fbx')),use_selection=True,use_mesh_modifiers=True,add_leaf_bones=False,bake_anim=True,bake_anim_use_all_actions=False,bake_anim_use_nla_strips=False,bake_anim_simplify_factor=0,apply_scale_options='FBX_SCALE_UNITS',axis_forward='-Z',axis_up='Y',path_mode='COPY',embed_textures=True)
"""
OLD_EXPORT = """for label in labels:
    activate(label)
    for ext,preset in [('glb','three'),('fbx','unity')]:
        studio.game.export_asset([body,rig],root/(label+'.'+ext),preset=preset)
"""
ACTIVATE = """def activate(label):
    a=bpy.data.actions[label]
    rig.animation_data.action=a
    rig.animation_data.action_slot=a.slots[0]
    s.frame_start,s.frame_end=map(int,a.frame_range)
    s.frame_set(1)
"""
PREFIX = """import bpy
s=bpy.context.scene
body=s.objects['Pip']
"""
RIG_PREFIX = (
    PREFIX
    + """rig=s.objects['Pilot']
labels=['Idle','Walk','Wave']
"""
)


def stages(side, folder):
    new = side == "Studio8"
    lab = side == "Lab"
    model = SETUP + (ROOT / "design.py").read_text()
    model += (
        "body=studio.assembly.shell('Pip',PARTS,PALETTE)\n"
        if new
        else GEOM + (RAW_MATS if lab else OLD_MATS) + WEIGHTS
    )
    model += "result={'parts':len(PARTS),'vertices':len(body.data.vertices),'materials':len(body.data.materials)}"
    rig = PREFIX + f"bones={BONES!r}\n"
    rig += "rig=studio.assembly.skeleton('Pilot',body,bones)\n" if new else RIG
    if lab:
        rig += (
            "assert all(abs(sum(g.weight for g in v.groups)-1)<1e-6 for v in body.data.vertices)\n"
        )
    else:
        rig += "assert studio.character.weights(body)['issues']==0\n"
    rig += "result={'bones':len(rig.data.bones)}"
    motion = (
        RIG_PREFIX
        + POSES
        + "\n"
        + ("for label in labels: studio.assembly.bake(rig,label,poses(label))\n" if new else BAKE)
    )
    motion += ACTIVATE + "activate('Idle')\nresult={'actions':list(bpy.data.actions.keys())}"
    export = RIG_PREFIX + f"from pathlib import Path\nroot=Path({str(folder / 'clips')!r})\n"
    if new:
        export += "studio.assembly.deliver(rig,body,labels,root)\n"
    else:
        export += (
            "root.mkdir()\n" + ACTIVATE + (RAW_EXPORT if lab else OLD_EXPORT) + "activate('Idle')\n"
        )
    export += "result={'files':sorted(p.name for p in root.iterdir() if p.stat().st_size>0)}"
    return {"model": model, "rig": rig, "motion": motion, "export": export}
