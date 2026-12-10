from pathlib import Path
import importlib.util
import bpy
from mathutils import Vector, Matrix

p=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('qa',p.parent/'v5'/'verify_body.py')
qa=importlib.util.module_from_spec(spec)
spec.loader.exec_module(qa)
scene=bpy.data.scenes['00_docked_hero']
bpy.context.window.scene=scene
scene.view_layers[0].update()
dep=bpy.context.evaluated_depsgraph_get()
shell=scene.objects['Brush_Main_Housing']
shell_geo=qa.Geometry(shell,dep)
rotation=Matrix.Rotation(__import__('math').radians(12),3,'X')
for name in ['Brush_Rounded_Slot_Manifold','Brush_Eject_Paddle_Orange','Brush_L_Paddle_Plunger_Link']:
    obj=scene.objects[name]
    geo=qa.Geometry(obj,dep)
    cross=shell_geo.tree.overlap(geo.tree)
    mesh=obj.evaluated_get(dep).to_mesh()
    mesh.calc_loop_triangles()
    pts=[]
    for _,idx in cross:
        triangle=mesh.loop_triangles[idx]
        for vi in triangle.vertices:
            world=obj.matrix_world@mesh.vertices[vi].co
            pts.append(rotation@(world*1000-Vector((0,118.26,155))))
    print(name,len(cross),[(min(v[i] for v in pts),max(v[i] for v in pts)) for i in range(3)])
