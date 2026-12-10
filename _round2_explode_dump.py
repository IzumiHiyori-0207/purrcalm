import bpy, json, numpy as np
from pathlib import Path
from mathutils import Vector

here = Path(__file__).parent
scene = bpy.data.scenes['02_exploded_iso']
bpy.context.window.scene = scene
scene.view_layers[0].update()
dg = bpy.context.evaluated_depsgraph_get()
axes = scene.camera.rotation_euler.to_quaternion()
right, up, norm = [axes @ Vector(v) for v in [(1,0,0),(0,1,0),(0,0,1)]]
proj = np.array([right,up,norm])
coords = {}
faces = {}
poses = {}

for obj in scene.objects:
    if obj.type not in {'MESH', 'FONT', 'CURVE'} or obj.parent is None or obj.hide_render:
        continue
    key = obj.parent.get('Assembly group')
    if not key:
        continue
    poses[key] = tuple(round(v*1000, 3) for v in obj.parent.location)
    ev = obj.evaluated_get(dg)
    mesh = ev.to_mesh()
    mesh.calc_loop_triangles()
    if not mesh.vertices:
        ev.to_mesh_clear()
        continue
    ps = np.empty(len(mesh.vertices)*3, np.float32)
    mesh.vertices.foreach_get('co', ps)
    xfm = np.array(ev.matrix_world)
    ps = (ps.reshape(-1,3) @ xfm[:3,:3].T + xfm[:3,3]) @ proj.T * 1000
    tris = np.empty(len(mesh.loop_triangles)*3, np.int32)
    mesh.loop_triangles.foreach_get('vertices',tris)
    shift = sum(len(a) for a in coords.get(key, []))
    coords.setdefault(key, []).append(ps)
    faces.setdefault(key, []).append(tris.reshape(-1,3)+shift)
    ev.to_mesh_clear()

arrays={}
for key in coords:
    arrays[key+'__points']=np.concatenate(coords[key])
    arrays[key+'__faces']=np.concatenate(faces[key])
np.savez_compressed(here / '_round2_explode_data.npz', **arrays)
(here/'_round2_explode_data.json').write_text(json.dumps({
    'projection':proj.tolist(), 'poses':poses,
    'ortho_mm':scene.camera.data.ortho_scale*1000,
    'camera_mm':list(proj @ np.array(scene.camera.location)*1000)
}))
