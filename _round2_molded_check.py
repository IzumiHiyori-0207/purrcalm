import bpy
import bmesh
import runpy
from pathlib import Path
from mathutils.bvhtree import BVHTree


root = Path(__file__).resolve().parent
data = runpy.run_path(str(root/'build_purrcalm_internals.py'))
scene = bpy.data.scenes["00_assembled"]
bpy.context.window.scene = scene
for kind,name in data["COLLECTION_NAMES"].items():
    col = bpy.data.collections[name]
    data["PART_COLLECTIONS"][kind] = col
    for parent in col.objects:
        key = parent.get("Assembly group")
        if key:
            data["GROUPS"][key] = parent
g = data["group"].__globals__
data["setup_materials"]()
exec((root/'_round2_molded.py').read_text(encoding='utf8'),g)
before = set(scene.objects)
g["refine_molded"]()
bpy.context.view_layer.update()
new = set(scene.objects)-before
dg = bpy.context.evaluated_depsgraph_get()

seen = {}
def tree_for(obj):
    if obj.name in seen:
        return seen[obj.name]
    mode = obj.evaluated_get(dg)
    geo = mode.to_mesh()
    coords = [obj.matrix_world @ v.co for v in geo.vertices]
    if not coords:
        mode.to_mesh_clear()
        return None
    geo.calc_loop_triangles()
    tris = [tuple(t.vertices) for t in geo.loop_triangles]
    bvh = BVHTree.FromPolygons(coords,tris,all_triangles=True)
    bounds = [(min(x[i] for x in coords),max(x[i] for x in coords)) for i in range(3)]
    mode.to_mesh_clear()
    seen[obj.name] = (bvh,bounds)
    return seen[obj.name]

for obj in sorted(new, key=lambda o:o.name):
    if obj in data["VARIANTS"].values() or obj.type != "MESH":
        continue
    source = tree_for(obj)
    if not source:
        continue
    bvh1,bounds1 = source
    for target in sorted(scene.objects,key=lambda o:o.name):
        if target.type != 'MESH' or target in new or not target.parent or not target.parent.get("Assembly group"):
            continue
        tgroup = target.parent.get("Assembly group")
        if tgroup == obj.parent.get("Assembly group"):
            continue
        if tgroup.startswith("boss_"):
            continue
        if obj.parent == data["GROUPS"]["boss_left"] and tgroup == "housing_left":
            continue
        if obj.parent == data["GROUPS"]["boss_right"] and tgroup == "housing_right":
            continue
        other = tree_for(target)
        if not other:
            continue
        bvh2,bounds2 = other
        if any(hi1<lo2 or hi2<lo1 for (lo1,hi1),(lo2,hi2) in zip(bounds1,bounds2)):
            continue
        contacts = bvh1.overlap(bvh2)
        if contacts:
            print(f"HIT {obj.name} / {target.name} = {len(contacts)}")
for k in ("PC+ABS right clamshell","PC+ABS left clamshell"):
    obj = bpy.data.objects[k]
    b = bmesh.new()
    b.from_mesh(obj.data)
    print(k, "non-manifold", sum(not edge.is_manifold for edge in b.edges), "volume mm³",b.calc_volume()*1e9)
    b.free()
