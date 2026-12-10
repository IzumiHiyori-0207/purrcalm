import bpy
import json
import runpy
from pathlib import Path
from mathutils import Vector

here=Path(__file__).parent
scene=bpy.data.scenes['02_exploded_iso']
bpy.context.window.scene=scene
poses=json.loads((here/'_round2_explode_pose.json').read_text())
for obj in scene.objects:
    if obj.type=='EMPTY' and obj.get('Assembly group') in poses:
        obj.location=Vector(poses[obj['Assembly group']])*0.001
scene.view_layers[0].update()
points=[obj.matrix_world@Vector(p) for obj in scene.objects
        if obj.type in {'MESH','CURVE','FONT'} and obj.parent
        and obj.parent.get('Assembly group') for p in obj.bound_box]
api=runpy.run_path(str(here/'build_purrcalm_internals.py'))
scene.render.resolution_x=3000
scene.render.resolution_y=1820
api['scale_camera'](scene,scene.camera,Vector((1,-0.35,0.48)),points,(.90,.87))
scene.render.resolution_percentage=45
scene.cycles.samples=22
api['choose_device'](scene)
scene.render.filepath=str(here/'_round2_explode_preview.png')
bpy.ops.render.render(write_still=True)
