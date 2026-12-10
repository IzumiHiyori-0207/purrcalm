"""Compare assembled exterior fit in two saved Blender files.

blender -b --python-exit-code 1 --python verify_body.py -- candidate.blend
Add --baseline to use a different previous revision and --report for JSON.
"""

import argparse
import json
from pathlib import Path
import sys

import bmesh
import bpy
import numpy as np
from mathutils.bvhtree import BVHTree


ROOT = Path(__file__).resolve().parent
BASELINE = ROOT.parent / "v4" / "purrcalm_v4_supported_dock.blend"
SHELL_GROUPS = {"housing_left", "housing_right", "cup", "tail_cover", "front_trim"}
MOLDED_PARTS = ("PC+ABS left clamshell", "PC+ABS right clamshell", "DustCup_PCTG_2_2mm")
DOCK_SUPPORT = ("Dock_V4_Cradle_And_Base", "Dock_V4_Low_Steel", "Dock_V4_Cradle_Floor",
                "Dock_V4_Soft_Bearing")


class Geometry:
    def __init__(self, obj, depsgraph):
        evaluated = obj.evaluated_get(depsgraph)
        mesh = evaluated.to_mesh()
        local = np.empty((len(mesh.vertices), 3), dtype=np.float32)
        mesh.vertices.foreach_get("co", local.ravel())
        transform = np.asarray(evaluated.matrix_world)
        world = local @ transform[:3, :3].T + transform[:3, 3]
        self.low = world.min(axis=0)
        self.high = world.max(axis=0)
        mesh.calc_loop_triangles()
        triangles = np.empty((len(mesh.loop_triangles), 3), dtype=np.int32)
        mesh.loop_triangles.foreach_get("vertices", triangles.ravel())
        self.tree = BVHTree.FromPolygons(world.tolist(), triangles.tolist(), all_triangles=True)
        evaluated.to_mesh_clear()

    def crosses(self, other):
        if np.any(self.high < other.low) or np.any(other.high < self.low):
            return False
        return bool(self.tree.overlap(other.tree))


def topology(obj, depsgraph):
    evaluated = obj.evaluated_get(depsgraph)
    mesh = evaluated.to_mesh()
    bm = bmesh.new()
    bm.from_mesh(mesh)
    result = {
        "nonmanifold_edges": sum(not edge.is_manifold for edge in bm.edges),
        "inconsistent_winding_edges": sum(not edge.is_contiguous for edge in bm.edges),
        "volume_cm3": bm.calc_volume(signed=True) * evaluated.matrix_world.to_3x3().determinant() * 1e6,
    }
    bm.free()
    evaluated.to_mesh_clear()
    return result


def snapshot(path):
    print("Inspecting", path, flush=True)
    bpy.ops.wm.open_mainfile(filepath=str(path))
    scene = bpy.data.scenes["00_docked_hero"]
    bpy.context.window.scene = scene
    scene.view_layers[0].update()
    depsgraph = bpy.context.evaluated_depsgraph_get()
    product = {
        o.name: o.parent.get("Assembly group") for o in scene.objects
        if o.type == "MESH" and o.parent and o.parent.get("Assembly group")
    }
    dock = [o.name for o in scene.objects if o.type == "MESH" and o.name.startswith(DOCK_SUPPORT)]
    assert {n.split(".")[0] for n in dock} >= {
        "Dock_V4_Cradle_And_Base", "Dock_V4_Cradle_Floor", "Dock_V4_Low_Steel_Ballast",
        "Dock_V4_Soft_Bearing_Front_Upper", "Dock_V4_Soft_Bearing_Rear_Lower",
        "Dock_V4_Soft_Bearing_Left_Lateral", "Dock_V4_Soft_Bearing_Right_Lateral",
    }, dock
    cache = {}

    def geom(name):
        if name not in cache:
            cache[name] = Geometry(scene.objects[name], depsgraph)
        return cache[name]

    exterior = [n for n, g in product.items() if g in SHELL_GROUPS]
    shell_crossings = set()
    for part in exterior:
        for other in product:
            # All axial interfaces, controls, inserts, ribs and critical internals are included.
            if other == part or (other in exterior and part > other):
                continue
            if geom(part).crosses(geom(other)):
                shell_crossings.add(tuple(sorted((part, other))))
    dock_crossings = [(n, d) for n in product for d in dock if geom(n).crosses(geom(d))]
    host = [geom(n) for n, group in product.items() if not group.startswith("brush_")]
    low = np.min([g.low for g in host], axis=0)
    high = np.max([g.high for g in host], axis=0)

    def contacts(names):
        return sorted((geom(n) for n in names), key=lambda g: g.low[0])

    top = contacts(n for n in product if n.startswith("Dock contact · brass plunger"))
    bottom = contacts(o.name for o in scene.objects if o.name.startswith("Dock_V4_Mating_Contact_Face"))
    assert len(top) == len(bottom) == 2, (len(top), len(bottom))
    residuals = []
    for a, b in zip(top, bottom):
        xy = (a.low[:2] + a.high[:2] - b.low[:2] - b.high[:2]) / 2
        residuals.append({"xy_mm": float(np.linalg.norm(xy) * 1000),
                          "z_mm": float((a.low[2] - b.high[2]) * 1000)})
    topo = {n: topology(scene.objects[n], depsgraph) for n in (*MOLDED_PARTS, "Dock_V4_Cradle_And_Base")}
    return {"path": str(path), "groups": product, "docked_shells_checked": sorted(exterior),
            "shell_crossings": sorted(shell_crossings), "dock_crossings": dock_crossings,
            "host_envelope_WLH_mm": ((high-low)*1000).round(3).tolist(),
            "charge_residuals": residuals, "topology": topo}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("--baseline", type=Path, default=BASELINE)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args(sys.argv[sys.argv.index("--")+1:])
    old = snapshot(args.baseline.resolve())
    new = snapshot(args.candidate.resolve()) if args.candidate.resolve() != args.baseline.resolve() else old
    added = sorted(set(new["shell_crossings"])-set(old["shell_crossings"]))
    removed = sorted(set(old["shell_crossings"])-set(new["shell_crossings"]))
    lost_meshes = sorted(set(old["groups"])-set(new["groups"]))
    bad_topo = [n for n, t in new["topology"].items() if
                t["nonmanifold_edges"] or t["inconsistent_winding_edges"] or t["volume_cm3"] <= 0]
    bad_contact = [r for r in new["charge_residuals"] if r["xy_mm"] >= .001 or abs(r["z_mm"]) >= .015]
    result = {"reference_file": old["path"], "candidate_file": new["path"],
              "assembled_product_meshes": len(new["groups"]),
              "exterior_checked": new["docked_shells_checked"],
              "baseline_shell_pairs": old["shell_crossings"], "new_shell_pairs": added,
              "removed_shell_pairs": removed, "missing_original_meshes": lost_meshes,
              "dock_surface_intersections": new["dock_crossings"],
              "baseline_host_envelope_WLH_mm": old["host_envelope_WLH_mm"],
              "host_envelope_WLH_mm": new["host_envelope_WLH_mm"],
              "shell_solids": new["topology"], "charge_contacts": new["charge_residuals"]}
    if args.report:
        args.report.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    for k, v in result.items():
        print(k, len(v) if k == "baseline_shell_pairs" else v, flush=True)
    if added or lost_meshes or new["dock_crossings"] or bad_topo or bad_contact:
        raise ValueError("Fit/topology review required; see results above.")
    print("PASS no additional crossing object pairs, seated dock fit, charging alignment and shell manifold checks.")


if __name__ == "__main__":
    main()
