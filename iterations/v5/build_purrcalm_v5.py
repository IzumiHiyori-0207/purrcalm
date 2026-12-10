"""Sculpt the assembled PurrCalm shell while retaining internal component datums.

Blender -b --python-exit-code 1 -P build_purrcalm_v5.py
"""

from pathlib import Path
import json
import math

import bmesh
import bpy
import numpy as np


ROOT = Path(__file__).resolve().parent
SOURCE = ROOT.parent / "v4" / "purrcalm_v4_supported_dock.blend"
OUTPUT = ROOT / "purrcalm_v5.blend"


def smooth(value):
    t = np.clip(value, 0.0, 1.0)
    return t*t*t*(10.0 + t*(-15.0 + 6.0*t))


def shell_shape(points):
    """A smooth symmetric volume map, expressed in original assembly millimeters."""
    x, y, z = points.T
    u = np.clip((y + 73.65) / 85.16, 0.0, 1.0)
    longitudinal = np.sin(math.pi*u)**2
    longitudinal *= smooth((y+73.65)/8.0)*smooth((11.51-y)/8.0)
    radius = np.maximum(np.hypot(x, z-136.0), 0.001)
    nx, nz = x/radius, (z-136.0)/radius
    barrel = smooth((z-92.0)/30.0)
    shoulder = np.exp(-((nz-(0.53-0.30*u))/0.28)**2)
    dx = longitudinal*barrel*nx*(-5.6 + 3.0*shoulder)
    dz = longitudinal*barrel*(3.5*smooth((nz+0.15)/1.15)
                              + 1.7*np.minimum(nz, 0.0))
    # A broad saddle below the shoulder gives the grip root a flowing side profile.
    neck = np.exp(-((z-103.0)/11.5)**2)*smooth((z-65.0)/20.0)
    neck *= np.exp(-((y+29.0)/27.0)**4)
    dx += 1.25*neck*np.tanh(x/13.0)
    # Functional features embedded in the wall receive the same displacement.
    return points + np.column_stack((dx, np.zeros_like(x), dz))


def cup_shape(points):
    x, y, z = points.T
    t = np.clip((y-25.0)/53.0, 0.0, 1.0)
    waist = (t**3*(1-t)**2) / ((3/5)**3*(2/5)**2)
    radius = np.maximum(np.hypot(x, z-136.0), 0.001)
    nx, nz = x/radius, (z-136.0)/radius
    # Oval sections create different side and top highlights through the clear cup.
    dx = -3.35*waist*nx
    dz = -2.35*waist*nz + 0.35*waist
    return points + np.column_stack((dx, np.zeros_like(x), dz))


def refine_long_edges(mesh):
    bm = bmesh.new()
    bm.from_mesh(mesh)
    long_edges = [edge for edge in bm.edges if edge.calc_length() > 0.004]
    bmesh.ops.subdivide_edges(bm, edges=long_edges, cuts=25, use_grid_fill=True)
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()


def warp(mesh, field, subdivide=False):
    if subdivide:
        refine_long_edges(mesh)
    xyz = np.empty((len(mesh.vertices), 3), dtype=np.float64)
    mesh.vertices.foreach_get("co", xyz.ravel())
    xyz *= 1000
    # Transport the original split normals through the deformation Jacobian.
    # This retains the crisp mold seams and smooth A-surfaces after sculpting.
    normals = np.array([n.vector[:] for n in mesh.corner_normals], dtype=np.float64)
    indices = np.empty(len(mesh.loops), dtype=np.int32)
    mesh.loops.foreach_get("vertex_index", indices)
    derivatives = []
    for axis in range(3):
        step = np.zeros(3)
        step[axis] = .005
        derivatives.append((field(xyz+step)-field(xyz-step))/.01)
    jacobian = np.stack(derivatives, axis=2)
    inverse_transpose = np.linalg.inv(jacobian).transpose(0, 2, 1)
    transformed = np.einsum('nij,nj->ni', inverse_transpose[indices], normals)
    transformed /= np.maximum(np.linalg.norm(transformed, axis=1)[:, None], 1e-12)
    result = field(xyz)
    mesh.vertices.foreach_set("co", (result*.001).ravel())
    mesh.update()
    mesh.normals_split_custom_set(transformed.tolist())
    return float(np.max(np.linalg.norm(result-xyz, axis=1)))


def main():
    bpy.ops.wm.open_mainfile(filepath=str(SOURCE))
    changes, processed = [], set()
    shell_groups = {"housing_left", "housing_right", "boss_left", "boss_right", "screws"}
    for obj in bpy.data.objects:
        if obj.type != "MESH" or not obj.parent:
            continue
        group = obj.parent.get("Assembly group")
        if group in shell_groups:
            field, dense = shell_shape, False
        elif obj.name.startswith("DustCup_PCTG_2_2mm"):
            field, dense = cup_shape, True
        else:
            continue
        if obj.data.as_pointer() in processed:
            continue
        processed.add(obj.data.as_pointer())
        distance = warp(obj.data, field, dense)
        if distance > .0001:
            obj["V5 surface development"] = "Continuous swept shoulder and oval waist, original assembly coordinates"
            changes.append({"object": obj.name, "maximum_vertex_movement_mm": round(distance, 3)})
    scene = bpy.data.scenes["00_docked_hero"]
    bpy.context.window.scene = scene
    scene.view_layers[0].update()
    scene["V5 design"] = "Arched roof, swept shoulders, continuous grip saddle, oval cup waist"
    scene["Validation limitation"] = "Concept model. Wall gauge, tooling, airflow and ergonomics require production engineering and prototype testing."
    # The earlier numerical mass budget predates this shell revision.
    for text in bpy.data.texts:
        if text.name.startswith("V4 |"):
            text.name = "Historical V4 | charging dock stability budget"
    embedded = bpy.data.texts.new("V5 | reproducible surface script")
    embedded.write(Path(__file__).read_text(encoding="utf-8"))
    (ROOT / "surface_changes.json").write_text(json.dumps(changes, ensure_ascii=False, indent=2), encoding="utf-8")
    bpy.context.preferences.filepaths.save_version = 0
    bpy.ops.wm.save_as_mainfile(filepath=str(OUTPUT))
    print("SCULPTED", len(changes), "unique component meshes", flush=True)


if __name__ == "__main__":
    main()
