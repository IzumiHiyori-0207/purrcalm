"""Consolidate and refine the latest Antigravity PurrCalm work.

Blender 4.5, run with --background --python this_file.py.
Optional arguments after -- are --preview, --build-only, --render-only, --views.
The source folder holds the precise Antigravity inputs used for this revision.
"""

import argparse
import hashlib
import importlib.util
import json
import math
from pathlib import Path
import sys

import bmesh
import bpy
from mathutils import Vector


sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "source"
BLEND = ROOT / "purrcalm_v3.blend"
VIEWS = ("00_assembled", "01_cutaway_side", "02_exploded_iso", "03_pcb_motor_closeup")
MM = 0.001

spec = importlib.util.spec_from_file_location("antigravity_internals", SOURCE / "build_purrcalm_internals.py")
base = importlib.util.module_from_spec(spec)
spec.loader.exec_module(base)
base.BLEND = BLEND
base.OUTPUT = ROOT / "renders"
original_check = base.physical_check
original_views = base.configure_views


def check_closed(obj):
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    # Exact booleans at the clamshell seam can leave sub-micron sliver triangles.
    if any(face.calc_area() < 1e-15 for face in bm.faces):
        bmesh.ops.dissolve_degenerate(bm, dist=1e-8, edges=list(bm.edges))
        bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
        bm.to_mesh(obj.data)
    bad_edges = sum(not edge.is_manifold for edge in bm.edges)
    bad_faces = sum(face.calc_area() < 1e-15 for face in bm.faces)
    volume = bm.calc_volume(signed=True) / MM**3
    bm.free()
    assert bad_edges == 0 and bad_faces == 0 and volume > 0, (obj.name, bad_edges, bad_faces, volume)
    print(f"GEOMETRY {obj.name}: closed, {volume:.2f} mm3", flush=True)


def refine(assembled):
    """Integrate the last unsaved modeling passes before creating scene variants."""
    for filename in ("_round2_micro.py", "_round2_molded.py"):
        path = SOURCE / filename
        exec(compile(path.read_text(encoding="utf-8"), str(path), "exec"), base.__dict__)
    base.refine_microdetails()
    base.refine_molded()
    relieve_carrier_ribs(assembled)
    base.GROUPS["screws"].name = "Hidden M2 assembly screws and brass inserts"
    # A measured warm orange keeps the control pieces readable under the studio scrims.
    accent = base.M["orange"]
    shader = next(n for n in accent.node_tree.nodes if n.type == 'BSDF_PRINCIPLED')
    shader.inputs["Base Color"].default_value = (0.37, 0.083, 0.025, 1)
    shader.inputs["Roughness"].default_value = 0.44
    accent.diffuse_color = shader.inputs["Base Color"].default_value

    # Microdetails are part of the same assemblies in the assembled and presentation scenes.
    bpy.context.view_layer.update()
    original_check(assembled)
    for name in ("PC+ABS left clamshell", "PC+ABS right clamshell",
                 "BLDC driver · contoured 1.16 mm FR-4", "BMS · routed 2S protection FR-4",
                 "BLDC · bearing endbell"):
        check_closed(bpy.data.objects[name])
    added = [o for o in assembled.objects if o.name.startswith(
        ("Drafted barrel stiffener", "Drafted grip saddle stiffener", "Heat-set insert"))]
    print("REFINEMENTS rib and insert meshes", len(added), flush=True)
    provenance = bpy.data.texts.new("PurrCalm v3 | revision and design decisions")
    provenance.write(
        "Based on Antigravity full internals and the later 2026-12-03 11:52 script edits.\n"
        "Replayed the latest generator with the PCB, motor, molded ribs and brass insert passes.\n"
        "Preserved the two-cell layout: one 21700 in the grip and one below the barrel motor.\n"
        "The diameter 62 mm dust cup retains its original exterior envelope.\n"
        "Capacity, acoustic performance, mass and electrical operation need physical validation.\n\n"
    )
    for file in sorted(SOURCE.iterdir()):
        if file.is_file():
            provenance.write(f"{file.name}  sha256 {hashlib.sha256(file.read_bytes()).hexdigest()}\n")


def relieve_carrier_ribs(scene):
    """Notch the new molded ribs around the existing battery carrier rails."""
    axis = Vector((0, math.sin(base.ext.HANDLE_TILT), math.cos(base.ext.HANDLE_TILT)))
    front = Vector((0, axis.z, -axis.y))
    origin = Vector((0, base.ext.handle_center(0), 0))

    def grip_frame(p):
        return origin + Vector((p[0], 0, 0)) + p[1]*front + p[2]*axis

    ribs = [obj for obj in scene.objects if obj.name.startswith("Drafted grip saddle stiffener")]
    for side, parent_key in ((-1, "boss_left"), (1, "boss_right")):
        tool = base.box("Battery guide rib clearance tool", (side*11.45, 1.55, 48.75),
                        (1.65, 4.0, 52.6), None, None, 0.36, grip_frame)
        for rib in ribs:
            if rib.parent != base.GROUPS[parent_key]:
                continue
            base.difference(rib, tool, "Battery rail clearance, 0.25 mm")
            rib["Battery carrier clearance (mm)"] = 0.25
            check_closed(rib)
        base.remove(tool)
    print("FIT grip rib rail relief, nominal 0.25 mm per side", flush=True)


def presentation_views(assembled):
    poses = json.loads((SOURCE / "_round2_explode_pose.json").read_text(encoding="utf-8"))
    base.EXPLODE_MM.update(poses)
    scenes = original_views(assembled)
    # The original closeup layout has now been replaced by the latest supported bench pose.
    # Save the assembled hero alongside the three technical inspection views.
    bpy.context.window.scene = assembled
    dock = bpy.data.collections["PurrCalm_Dock"]
    dock.hide_render = False
    dock.hide_viewport = False
    assembled.render.resolution_x = 2000
    assembled.render.resolution_y = 1500
    points = [o.matrix_world @ Vector(p) for o in assembled.objects
              if o.type in {'MESH', 'CURVE', 'FONT'} and o.parent
              and o.parent.get("Assembly group") for p in o.bound_box]
    points += [o.matrix_world @ Vector(p) for o in dock.objects if o.type == 'MESH' for p in o.bound_box]
    base.scale_camera(assembled, assembled.camera, Vector((1, 0.53, 0.38)), points, (0.82, 0.82))
    # Give the assembled product a physical seamless floor and contact shadows.
    studio = next(c for c in assembled.collection.children if c.name.startswith("P5 studio and camera"))
    old = next(o for o in studio.objects if o.type == 'MESH')
    bpy.data.objects.remove(old, do_unlink=True)
    floor = base.ext.cyclorama(studio, bpy.data.materials["Studio_Backdrop"])
    floor.hide_set(True)
    macro = bpy.data.scenes["03_pcb_motor_closeup"]
    for light in macro.objects:
        if light.type == 'LIGHT':
            light.data.energy *= 0.32
    macro.view_settings.exposure = -0.55
    assembled.render.filepath = "//renders/00_assembled.png"
    for scene in [assembled, *scenes]:
        scene["Revision"] = "v3 — latest Antigravity source + pending microdetail and molding work"
        scene.render.filepath = f"//renders/{scene.name}.png"
        scene.cycles.samples = 96
        scene.cycles.adaptive_min_samples = 48
        scene.cycles.adaptive_threshold = 0.012
    bpy.context.window.scene = assembled
    return scenes


def scene_bounds(scene):
    """Measure all component silhouettes in camera coordinates, including mesh modifiers."""
    from bpy_extras.object_utils import world_to_camera_view

    bpy.context.window.scene = scene
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    points = []
    for obj in scene.objects:
        if obj.type != 'MESH' or obj.hide_render:
            continue
        if not obj.parent or not obj.parent.get("Assembly group"):
            continue
        evaluated = obj.evaluated_get(dg)
        points.extend(world_to_camera_view(scene, scene.camera, obj.matrix_world @ vertex.co)
                      for vertex in evaluated.data.vertices)
    (x0, x1), (y0, y1), _ = base.ext.bound(points)
    margins = (x0, 1-x1, y0, 1-y1)
    assert min(margins) > 0.035, (scene.name, margins)
    print(f"CAMERA {scene.name} margins", [round(v, 3) for v in margins], flush=True)


def build():
    base.physical_check = refine
    base.configure_views = presentation_views
    base.build()
    for name in VIEWS:
        scene_bounds(bpy.data.scenes[name])
    bpy.context.window.scene = bpy.data.scenes["00_assembled"]
    bpy.ops.wm.save_as_mainfile(filepath=str(BLEND))


def render(preview, selected):
    output = ROOT / ("preview" if preview else "renders")
    output.mkdir(exist_ok=True)
    for name in selected:
        scene = bpy.data.scenes[name]
        bpy.context.window.scene = scene
        base.choose_device(scene)
        if preview:
            scene.render.resolution_percentage = 43
            scene.cycles.samples = 20
            scene.cycles.adaptive_min_samples = 8
            scene.cycles.adaptive_threshold = 0.035
        scene.render.filepath = str(output / f"{name}.png")
        print("RENDER", name, scene.cycles.device, flush=True)
        bpy.ops.render.render(write_still=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build-only", action="store_true")
    parser.add_argument("--render-only", action="store_true")
    parser.add_argument("--preview", action="store_true")
    parser.add_argument("--views", nargs="+", choices=VIEWS)
    args = parser.parse_args(sys.argv[sys.argv.index("--")+1:] if "--" in sys.argv else [])
    if args.render_only:
        bpy.ops.wm.open_mainfile(filepath=str(BLEND))
    else:
        build()
    if not args.build_only:
        render(args.preview, args.views or VIEWS)


if __name__ == "__main__":
    main()
