import runpy
import bpy
import bmesh
from pathlib import Path
from mathutils.bvhtree import BVHTree

root=Path(__file__).resolve().parent
defs=runpy.run_path(str(root/'build_purrcalm_internals.py'))['lathe'].__globals__
bpy.context.window.scene=bpy.data.scenes['00_assembled']
scene=bpy.context.scene
defs['setup_materials']()
for item in scene.objects:
    key=item.get('Assembly group')
    if key:
        defs['GROUPS'][key]=item
old_names=set(scene.objects.keys())
exec(compile((root/'_round2_micro.py').read_text(encoding='utf-8'),'_round2_micro.py','exec'),defs)
defs['refine_microdetails']()
bpy.context.view_layer.update()
dg=bpy.context.evaluated_depsgraph_get()
def bounds(obj):
    p=[obj.matrix_world@v.co for v in obj.evaluated_get(dg).data.vertices]
    return [(min(v[i] for v in p),max(v[i] for v in p)) for i in range(3)]
def bvh(obj):
    return BVHTree.FromObject(obj,dg,epsilon=0)
added=[o for o in scene.objects if o.name not in old_names and o.type=='MESH']
for o in scene.objects:
    if o.name.startswith(('BLDC driver · contoured','BMS · routed','BLDC · bearing endbell',
                          'ENIG gold pads','J1 motor phase micro header · molded')):
        bm=bmesh.new()
        bm.from_mesh(o.data)
        print('manifold check',o.name,len(bm.edges),sum(not e.is_manifold for e in bm.edges))
        bm.free()
targets=[o for o in scene.objects if o.type=='MESH' and o.name.startswith(('PC+ABS','Grip position'))]
for a in added:
    a_bounds=bounds(a)
    for b in targets:
        if not all(max(a0,b0)<=min(a1,b1) for (a0,a1),(b0,b1) in zip(a_bounds,bounds(b))):
            continue
        if len(bvh(a).overlap(bvh(b))):
            print('SHELL INTERFERENCE',a.name,b.name)
print('Added detail meshes:',len(added))
