"""Check the revised inlet against the previous mechanism and its moving plate."""
import importlib.util
import json
from pathlib import Path

import bpy
from mathutils import Vector, Matrix

ROOT = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('qa', ROOT.parent/'v5'/'verify_body.py')
qa = importlib.util.module_from_spec(spec)
spec.loader.exec_module(qa)


def inspect(path):
    bpy.ops.wm.open_mainfile(filepath=str(path))
    scene = bpy.data.scenes['00_docked_hero']
    bpy.context.window.scene = scene
    scene.view_layers[0].update()
    graph = bpy.context.evaluated_depsgraph_get()
    objects = [o for o in scene.objects if o.type == 'MESH' and o.parent
               and str(o.parent.get('Assembly group', '')).startswith('brush_')]
    geometry = {o.name: qa.Geometry(o, graph) for o in objects}
    target = [o for o in objects if o.name.startswith(('Brush_Main_Housing', 'Brush_Continuous', 'Brush_Rounded'))]
    collisions = set()
    for part in target:
        for other in objects:
            if part == other:
                continue
            if other.name == 'Brush_Inlet_Perimeter_Seal':
                continue  # Deliberate 0.01 mm elastomer interference at both sealing faces.
            if geometry[part.name].crosses(geometry[other.name]):
                names = [o.name.replace('Brush_Continuous_Crescent_Manifold','Brush_Rounded_Slot_Manifold')
                         for o in (part, other)]
                collisions.add(tuple(sorted(names)))
    solids = {o.name: qa.topology(o, graph) for o in target}
    return collisions, solids


old, _ = inspect(ROOT.parent/'v6'/'purrcalm_v6.blend')
new, solids = inspect(ROOT/'purrcalm_v7.blend')
added = sorted(new-old)
print('BASELINE', sorted(old), flush=True)
print('ADDED', added, flush=True)
print('SOLIDS', solids, flush=True)
result = {'baseline_intersections': sorted(old), 'added_intersections': added, 'solids': solids}
(ROOT/'inlet_fit.json').write_text(json.dumps(result, indent=2), encoding='utf-8')
assert not added, added
assert all(s['nonmanifold_edges']==0 and s['inconsistent_winding_edges']==0 and s['volume_cm3']>0
           for s in solids.values()), solids

scene = bpy.context.scene
plate = next(o for o in scene.objects if o.get('Assembly group') == 'brush_plate')
start = plate.location.copy()
direction = Matrix.Rotation(__import__('math').radians(-12), 3, 'X') @ Vector((0,1,0))
for step in range(10):
    plate.location = start+direction*(.0085*step/9)
    scene.view_layers[0].update()
    graph = bpy.context.evaluated_depsgraph_get()
    fixed = [qa.Geometry(scene.objects[name],graph) for name in ('Brush_Main_Housing','Brush_Rounded_Slot_Manifold')]
    for obj in plate.children:
        if obj.type=='MESH':
            moving = qa.Geometry(obj,graph)
            assert not any(moving.crosses(g) for g in fixed), (step,obj.name)
plate.location = start
scene.view_layers[0].update()
spec = importlib.util.spec_from_file_location('inlet',ROOT/'build_purrcalm_v7.py')
inlet = importlib.util.module_from_spec(spec)
spec.loader.exec_module(inlet)
graph = bpy.context.evaluated_depsgraph_get()
trees = [qa.Geometry(scene.objects[n],graph).tree for n in
         ('Brush_Main_Housing','Brush_Rounded_Slot_Manifold','Brush_Neck_Adapter')]
neck = [(0,89.4,136),(0,91.1,135.9),(0,94.9,135.2),(0,98.4,133.1),
        (0,101.1,131.25),(0,103.48,130)]
for offset in (-2,0,2):
    path = [Vector(p)+Vector((0,0,offset)) for p in neck]
    path += [inlet.point(0,y,z+offset) for y,z,a,b,s in inlet.interpolate_frames()]
    path.append(inlet.point(0,11.2,15.3+offset))
    world = [(p+Vector((0,0,22)))*.001 for p in path]
    for first,last in zip(world,world[1:]):
        delta=last-first
        for tree in trees:
            hit,normal,index,distance=tree.ray_cast(first,delta.normalized(),delta.length-.000001)
            assert hit is None, ('blocked inlet',offset,tuple(first*1000),tuple(hit*1000))
seal=scene.objects['Brush_Inlet_Perimeter_Seal']
seal_solid=qa.topology(seal,graph)
assert seal_solid['nonmanifold_edges']==0 and seal_solid['volume_cm3']>0
print('PASS three continuous bore paths from adapter to mouth and closed perimeter gasket.')
print('PASS enclosure and collector closed, no new static crossings, 8.5 mm eject stroke clearance.')
