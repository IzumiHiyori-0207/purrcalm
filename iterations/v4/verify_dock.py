"""Check the saved v4 docking fit, contact height and support-budget consistency.

Run in Blender with the delivered .blend already opened.
"""

import json
from pathlib import Path

import bmesh
import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree


ROOT = Path(__file__).resolve().parent
scene = bpy.data.scenes["00_docked_hero"]
bpy.context.window.scene = scene
scene.view_layers[0].update()
depsgraph = bpy.context.evaluated_depsgraph_get()
cache = {}


def geometry(obj):
    if obj.name in cache:
        return cache[obj.name]
    evaluated = obj.evaluated_get(depsgraph)
    mesh = evaluated.to_mesh()
    mesh.calc_loop_triangles()
    points = [obj.matrix_world @ vertex.co for vertex in mesh.vertices]
    tree = BVHTree.FromPolygons(points, [tuple(t.vertices) for t in mesh.loop_triangles], all_triangles=True)
    bounds = [(min(p[i] for p in points), max(p[i] for p in points)) for i in range(3)]
    evaluated.to_mesh_clear()
    cache[obj.name] = (tree, bounds)
    return tree, bounds


def intersect(first, second):
    a, first_bounds = geometry(first)
    b, second_bounds = geometry(second)
    if any(a1 < b0 or b1 < a0 for (a0, a1), (b0, b1) in zip(first_bounds, second_bounds)):
        return False
    return bool(a.overlap(b))


product = [obj for obj in scene.objects if obj.type == 'MESH'
           and obj.parent and obj.parent.get("Assembly group")]
hard_dock = [obj for obj in scene.objects if obj.type == 'MESH' and obj.name.startswith(
    ("Dock_V4_Cradle_And_Base", "Dock_V4_Low_Steel", "Dock_V4_Cradle_Floor"))]
soft_bearings = [obj for obj in scene.objects if obj.type == 'MESH'
                 and obj.name.startswith("Dock_V4_Soft_Bearing")]
collisions = [(a.name, b.name) for a in product for b in hard_dock+soft_bearings if intersect(a, b)]
assert not collisions, collisions
print("PASS handle, electronics and body / dock solids and pads have no surface intersections.")

product_contacts = sorted([obj for obj in product if obj.name.startswith("Dock contact · brass plunger")],
                          key=lambda obj: geometry(obj)[1][0][0])
dock_contacts = sorted([obj for obj in scene.objects if obj.name.startswith("Dock_V4_Mating_Contact_Face")],
                       key=lambda obj: geometry(obj)[1][0][0])
assert len(product_contacts) == len(dock_contacts) == 2
for device, dock in zip(product_contacts, dock_contacts):
    device_bounds, dock_bounds = geometry(device)[1], geometry(dock)[1]
    device_xy = Vector(tuple(sum(pair)/2 for pair in device_bounds[:2]))
    dock_xy = Vector(tuple(sum(pair)/2 for pair in dock_bounds[:2]))
    assert (device_xy-dock_xy).length < 1e-6
    height_error = (device_bounds[2][0]-dock_bounds[2][1])*1000
    assert abs(height_error) < 0.015, height_error
    print("PASS charging contact alignment, height residual mm", round(height_error, 5))

for name in ("Dock_V4_Cradle_And_Base", "PC+ABS left clamshell", "PC+ABS right clamshell"):
    obj = bpy.data.objects[name]
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    assert all(edge.is_manifold for edge in bm.edges), name
    assert bm.calc_volume() > 0, name
    bm.free()
    print("PASS closed positive-volume solid", name)

data = json.loads((ROOT/"stability_budget.json").read_text(encoding="utf-8"))
assert data["nominal_stability"]["minimum_edge_margin_mm"] > 50
assert data["sensitivity_worst"]["minimum_edge_margin_mm"]["value"] > 30
assert data["sensitivity_worst"]["minimum_rigid_body_tilt_deg"]["value"] > 15
assert data["old_unsupported_foot"]["unrestrained_foot_tips_in_this_model"]
print("PASS static support-budget margins for the stated assumed mass and center ranges.")
print("Physical mass, force, wear and slip tests remain unperformed.")
