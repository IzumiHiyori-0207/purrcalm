"""PurrCalm v4: supported charging cradle and stability calculation.

blender --background --python build_purrcalm_v4.py -- --preview
Use --build-only or --render-only to separate the two stages.
"""

import argparse
import importlib.util
import json
import math
from pathlib import Path
import sys

import bmesh
import bpy
from mathutils import Matrix, Vector


ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "source"
BLEND = ROOT / "purrcalm_v4_supported_dock.blend"
MM = 0.001
TAU = math.tau
SEAT = 22.0
BASE_WIDTH, BASE_LENGTH = 120.0, 150.0
BASE_CENTER_OFFSET = 25.0
spec = importlib.util.spec_from_file_location("purrcalm_geometry", SOURCE / "exterior_geometry.py")
geo = importlib.util.module_from_spec(spec)
spec.loader.exec_module(geo)
FOOT_Y = geo.handle_center(0)
BASE_Y = FOOT_Y + BASE_CENTER_OFFSET
VIEWS = ("00_docked_hero", "01_docked_side", "02_dock_open", "03_dock_section")
DOCK_PARTS = []


def principled(material):
    return next(node for node in material.node_tree.nodes if node.type == 'BSDF_PRINCIPLED')


def material(name, color, roughness, metallic=0):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    shader = principled(mat)
    shader.inputs["Base Color"].default_value = (*color, 1)
    shader.inputs["Roughness"].default_value = roughness
    shader.inputs["Metallic"].default_value = metallic
    mat.diffuse_color = (*color, 1)
    return mat


def register(obj, density=None):
    if density is not None:
        obj["Density assumption (g/cm3)"] = density
        DOCK_PARTS.append(obj)
    return obj


def boolean(obj, tool, operation='DIFFERENCE'):
    modifier = obj.modifiers.new("Manufactured clearance", 'BOOLEAN')
    modifier.solver = 'EXACT'
    modifier.operation = operation
    modifier.object = tool
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.modifier_apply(modifier=modifier.name)
    bpy.data.objects.remove(tool, do_unlink=True)


def deck(name, col, mat, width, length, radius, levels, center_y=BASE_Y):
    surface = geo.Surface()
    rings = [surface.ring((x, center_y + y, z) for x, y in
                         geo.rounded_outline(width-2*inset, length-2*inset, radius-inset))
             for z, inset in levels]
    for first, second in zip(rings, rings[1:]):
        surface.bridge(first, second)
    surface.face(rings[0], smooth=False)
    surface.face(rings[-1], smooth=False)
    return surface.object(name, col, (mat,) if mat else ())


def cylinder(name, col, mat, center, radius, depth, normal=Vector((0, 0, 1))):
    surface = geo.Surface()
    geo.disc(surface, Vector(center), normal, [(-depth/2, radius), (depth/2, radius)], segments=64)
    return surface.object(name, col, (mat,) if mat else ())


def cup_point(z, angle, offset, relief=True):
    point = geo.handle_point(max(0, z), angle, offset)
    point.z = z + SEAT
    if relief and z > 44:
        point.z -= 6.0 * geo.ease(min(1, (z-44)/10.5)) * max(0, math.sin(angle))**4
    return point


def rear_heel(name, col, mat):
    surface = geo.Surface()
    angles = geo.steps(math.radians(200), math.radians(340), 64)
    outer, inner = [], []
    for t in geo.steps(0, 1, 12):
        heights = [9+4*max(0, -math.sin(a))**2 for a in angles]
        outer.append(surface.ring(cup_point(1+(h-1)*t, a, 4.1-0.5*t, False)
                                   for a, h in zip(angles, heights)))
        inner.append(surface.ring(cup_point(1+(h-1)*t, a, 0.65, False)
                                   for a, h in zip(angles, heights)))
    close_panel(surface, outer, inner)
    return surface.object(name, col, (mat,))


def close_panel(surface, outer, inner):
    """Close a swept open-front panel without adding an annular rim."""
    for rows in (outer, inner):
        for a, b in zip(rows, rows[1:]):
            for i in range(len(a)-1):
                surface.face((a[i], a[i+1], b[i+1], b[i]))
    for i in range(len(outer[0])-1):
        surface.face((outer[0][i], inner[0][i], inner[0][i+1], outer[0][i+1]), smooth=False)
        surface.face((outer[-1][i], outer[-1][i+1], inner[-1][i+1], inner[-1][i]))
    for j in range(len(outer)-1):
        surface.face((outer[j][0], outer[j+1][0], inner[j+1][0], inner[j][0]))
        surface.face((outer[j][-1], inner[j][-1], inner[j+1][-1], outer[j+1][-1]))


def fairing_point(t, angle):
    """Independent outer A-surface with a long low nose and a narrow raised crown."""
    s = 1-t
    height = 24+38*max(0, math.sin(angle))**1.35
    z = -4*s**3-12*s*s*t+3*s*t*t*(height-16)+t**3*height
    forward = 100*s**3+3*95*s*s*t+3*58*s*t*t+46.5*t**3
    crown_center = 12*(1-t)+geo.HANDLE_SLOPE*height*t
    depth = forward-(12*(1-t)+geo.HANDLE_SLOPE*62*t)
    width = 20.3+21.7*(1-t)**1.2
    ca = math.cos(angle)
    x = width*math.copysign(abs(ca)**0.86, ca)
    y = FOOT_Y+crown_center+depth*math.sin(angle)*(0.92+0.08*math.sin(angle)**2)
    return Vector((x, y, SEAT+z))


def cup(name, col, mat):
    surface = geo.Surface()
    angles = geo.steps(math.radians(-5), math.radians(185), 96)
    heights = [24+38*max(0, math.sin(a))**1.35 for a in angles]
    outer, inner = [], []
    for t in geo.steps(0, 1, 40):
        outer_row, inner_row = [], []
        for a, height in zip(angles, heights):
            z = 1.2+(height-1.2)*t
            clearance = 0.65+1.25*geo.ease(max(0, (t-0.94)/0.06))
            outer_row.append(fairing_point(t, a))
            inner_row.append(cup_point(z, a, clearance, False))
        outer.append(surface.ring(outer_row))
        inner.append(surface.ring(inner_row))
    close_panel(surface, outer, inner)
    return surface.object(name, col, (mat,))


def sculpted_base(col, mat):
    surface = geo.Surface()
    rows = []
    for z, inset in [(3.8, 0.6), (4.3, 0.15), (5.4, 0), (14, 0), (19.7, 0.6), (22.6, 2.2)]:
        outline = geo.rounded_outline(BASE_WIDTH-2*inset, BASE_LENGTH-2*inset, 22-inset)
        rows.append(surface.ring((x, BASE_Y+y, z-(2.5*y/75 if z > 14 else 0)) for x, y in outline))
    for scale in (0.91, 0.78, 0.62, 0.45, 0.28, 0.12, 0.04):
        cy = BASE_Y+(1-scale)*(FOOT_Y+6-BASE_Y)
        outline = geo.rounded_outline(BASE_WIDTH*scale, BASE_LENGTH*scale, 22*scale)
        rows.append(surface.ring((x, cy+y, 23.3+3.7*(1-scale)**1.1-2.5*y/75)
                                 for x, y in outline))
    for a, b in zip(rows, rows[1:]):
        surface.bridge(a, b)
    surface.face(rows[0], smooth=False)
    surface.face(rows[-1])
    return surface.object("Dock_V4_Cradle_And_Base", col, (mat,))


def lining_pad(name, col, mat, z0, z1, angle, span=32):
    surface = geo.Surface()
    angles = geo.steps(angle-math.radians(span), angle+math.radians(span), 24)
    rings = []
    for z in geo.steps(z0, z1, 12):
        tz = (z-z0)/(z1-z0)
        front, rear = [], []
        for index, a in enumerate(angles):
            t = index/(len(angles)-1)
            offset = 0.68 - 0.48 * (math.sin(math.pi*t)*math.sin(math.pi*tz))**0.6
            front.append(cup_point(z, a, offset, False))
            rear.append(cup_point(z, a, 0.95, False))
        rings.append(surface.ring(front+rear[::-1]))
    for a, b in zip(rings, rings[1:]):
        surface.bridge(a, b)
    surface.face(rings[0], smooth=False)
    surface.face(rings[-1], smooth=False)
    obj = surface.object(name, col, (mat,))
    obj["Nominal handle clearance (mm)"] = 0.20
    return register(obj, 1.1)


def geometry_mass(obj):
    """Return volume and volume centroid of the evaluated closed mesh."""
    evaluated = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
    mesh = evaluated.to_mesh()
    mesh.calc_loop_triangles()
    volume = 0.0
    first_moment = Vector((0, 0, 0))
    for tri in mesh.loop_triangles:
        a, b, c = (obj.matrix_world @ mesh.vertices[i].co for i in tri.vertices)
        tetra = a.dot(b.cross(c))/6
        volume += tetra
        first_moment += tetra * (a+b+c)/4
    evaluated.to_mesh_clear()
    if abs(volume) > 1e-12:
        return abs(volume)/MM**3, first_moment/volume/MM
    points = [obj.matrix_world @ Vector(co)/MM for co in obj.bound_box]
    return 0.0, sum(points, Vector())/len(points)


def product_budget(scene):
    raw = {
        "housing_left": 45, "housing_right": 45, "boss_left": 4, "boss_right": 4,
        "screws": 3, "front_trim": 8, "cup": 31, "tail_cover": 15, "controls": 6,
        "motor": 63, "impeller": 7, "mount_front": 2, "mount_rear": 2, "motor_carrier": 10,
        "acoustic": 5, "bulkhead": 8, "hepa": 15, "screen": 8, "cyclone": 10, "lid": 12,
        "cell_grip": 72.5, "cell_barrel": 72.5, "cell_carrier": 17, "pcb": 12,
        "bms": 5, "charge": 5, "wiring": 10, "brush_adapter": 9, "brush_shell": 22,
        "brush_paddle": 7, "brush_springs": 2, "brush_back": 8, "brush_plate": 7,
        "brush_pins": 15, "brush_duct": 7,
    }
    brush_total = sum(v for k, v in raw.items() if k.startswith("brush_"))
    host_other = sum(v for k, v in raw.items() if not k.startswith(("brush_", "cell_grip", "cell_barrel")))
    rows = []
    for parent in scene.objects:
        key = parent.get("Assembly group")
        if not key:
            continue
        mass = raw[key]
        if key.startswith("brush_"):
            mass *= 70/brush_total
        elif key not in {"cell_grip", "cell_barrel"}:
            mass *= (430-145)/host_other
        meshes = [o for o in parent.children if o.type == 'MESH']
        geometry = [geometry_mass(o) for o in meshes]
        volume = sum(v for v, c in geometry)
        center = sum((v*c for v, c in geometry), Vector())/volume
        rows.append({"assembly": key, "mass_g": mass, "center_mm": list(center)})
    total = sum(row["mass_g"] for row in rows)
    center = sum((row["mass_g"]*Vector(row["center_mm"]) for row in rows), Vector())/total
    assert abs(total-500) < 0.01, total
    return {"mass_g": total, "center_mm": list(center), "groups": rows,
            "method": "Design mass allocation: host 430 g, brush 70 g, cells 72.5 g each. "
                      "Assembly positions use volume-weighted mesh centroids. Unmeasured assumptions."}


def build_dock(col):
    shell = bpy.data.materials["CMF_Oatmeal_PC_ABS"]
    rubber = bpy.data.materials["CMF_WarmGrey_TPE"]
    dark = bpy.data.materials["CMF_Dark_Acoustic"]
    steel = material("Dock | low carbon steel ballast", (0.17, 0.18, 0.19), 0.34, 0.86)
    pcb_mat = material("Dock | charge interface PCB", (0.015, 0.062, 0.046), 0.48)
    brass = bpy.data.materials["CMF_Brass_Contacts"]
    body = sculpted_base(col, shell)
    # Fuse the freeform nose, its skirt and the full base in a common volume.
    # Remeshing the exterior first avoids coincident Boolean sheets at the deck transition.
    fairing = cup("Dock aerodynamic nose", col, shell)
    heel = rear_heel("Dock low rear heel", col, shell)
    bpy.ops.object.select_all(action='DESELECT')
    for obj in (body, fairing, heel):
        obj.select_set(True)
    bpy.context.view_layer.objects.active = body
    bpy.ops.object.join()
    body.data.remesh_voxel_size = 0.45*MM
    body.data.remesh_voxel_adaptivity = 0.0
    bpy.ops.object.voxel_remesh()
    soften = body.modifiers.new("Continuous skirt to deck blend", 'SMOOTH')
    soften.factor = 0.62
    soften.iterations = 32
    geo.apply_modifier(body, soften)
    body.data.polygons.foreach_set("use_smooth", [True]*len(body.data.polygons))
    tool = deck("Dock hollow tooling", col, None, 115.2, 145.2, 19.6,
                [(2.8, 0), (16.8, 0), (18.2, 1.6)])
    boolean(body, tool)
    opening = geo.Surface()
    angles = geo.steps(0, TAU, 128)[:-1]
    # Dense stations follow the bottom cap's 1.5 mm fillet; a coarse chord pinches it.
    stations = [(-2, 0.90), (0, 0.90), (0.08, 0.90), (0.27, 0.90), (0.55, 0.90),
                (0.90, 0.90), (1.25, 0.90), (1.50, 0.90), (2.0, 0.90),
                (3, 0.90), (5, 0.90), (7, 0.65), (12, 0.65), (46, 0.65)]
    rows = [opening.ring(cup_point(z, a, offset, False) for a in angles) for z, offset in stations]
    for a, b in zip(rows, rows[1:]):
        opening.bridge(a, b)
    opening.face(rows[0], smooth=False)
    opening.face(rows[-1], smooth=False)
    boolean(body, opening.object("Dock seat mouth opening", col, ()))
    body["Front support height (mm above handle seat)"] = 62.0
    body["Rear opening (deg above heel)"] = 170.0
    body["Grip axis tilt (deg)"] = 20.0
    body["Entry flare clearance (mm radial)"] = 1.9
    register(body, 1.12)
    register(deck("Dock_V4_Lower_Service_Panel", col, shell, 115.6, 145.6, 19.8,
                  [(1.5, 0.6), (1.8, 0), (3.6, 0)]), 1.12)
    # A continuous perimeter gives a defined support polygon, with a 3 mm outer inset.
    sole = geo.Surface()
    profiles = [(114, 144, 19), (114, 144, 19), (106, 136, 15), (106, 136, 15)]
    heights = [0, 1.8, 1.8, 0]
    rings = [sole.ring((x, BASE_Y+y, z) for x, y in geo.rounded_outline(w, d, r))
             for (w, d, r), z in zip(profiles, heights)]
    for a, b in zip(rings, rings[1:]+rings[:1]):
        sole.bridge(a, b)
    register(sole.object("Dock_V4_Silicone_AntiSlip_Perimeter", col, (rubber,)), 1.1)

    plate = deck("Dock_V4_Low_Steel_Ballast", col, steel, 104, 134, 13,
                 [(5.4, 0.35), (5.6, 0), (8.7, 0), (8.9, 0.35)])
    for x in (-43, 43):
        for y in (-53, 53):
            boolean(plate, cylinder("Ballast assembly clearance", col, None,
                                    (x, BASE_Y+y, 7.2), 2.3, 5))
    register(plate, 7.85)
    plate["Purpose"] = "Low ballast; included in stability model, g/cm3 density is an assumption."

    # A shallow floor under the socket supports vertical load through three elastic stops.
    floor = deck("Dock_V4_Cradle_Floor", col, shell, 34, 39, 13,
                 [(18.2, 0), (20.5, 0)], center_y=FOOT_Y+0.6)
    for x in (-4.8, 4.8):
        boolean(floor, cylinder("Pogo passage", col, None, (x, FOOT_Y-3, 19.2), 1.55, 4))
    register(floor, 1.12)
    for index, (x, dy) in enumerate(((-8, 4), (8, 4), (0, -9)), 1):
        pad = geo.rounded_part(f"Dock_V4_Seating_Stop_{index}", col, rubber,
                               (7, 6, 1.5), (x, FOOT_Y+dy, SEAT-0.75), 0.5)
        register(pad, 1.1)
    for label, lo, hi, angle, span in [
        ("Front_Upper", 44, 52, math.pi/2, 28),
        ("Left_Lateral", 18, 24, math.radians(170), 7),
        ("Right_Lateral", 18, 24, math.radians(10), 7),
        ("Rear_Lower", 5, 10, 3*math.pi/2, 28),
    ]:
        lining_pad("Dock_V4_Soft_Bearing_"+label, col, rubber, lo, hi, angle, span)

    register(geo.rounded_part("Dock_V4_Charge_Interface_PCB", col, pcb_mat,
                             (18, 16, 1), (0, FOOT_Y-3, 16.3), 0.5), 1.85)
    for x in (-4.8, 4.8):
        register(cylinder("Dock_V4_Pogo_Barrel", col, brass, (x, FOOT_Y-3, 18.8), 1.12, 4.5), 8.4)
        register(cylinder("Dock_V4_Pogo_Contact", col, brass, (x, FOOT_Y-3, 21.66), 0.70, 1.42), 8.4)
        register(cylinder("Dock_V4_Mating_Contact_Face", col, brass,
                          (x, FOOT_Y-3, SEAT+0.52), 0.78, 0.30), 8.4)
    for x in (-9, 9):
        magnet = cylinder("Dock_V4_Alignment_Magnet", col, steel, (x, FOOT_Y+1, 18.1), 3.35, 2.0)
        register(magnet, 7.5)
        magnet["Holding force"] = "Target to be measured; excluded from stability calculation."
    # Low rear connector limits the lever arm of a cable pull.
    tool = geo.rounded_part("Dock rear USB-C tooling", col, dark,
                            (9.6, 8, 3.6), (0, BASE_Y-73.5, 11), 1.0)
    geo.apply_modifier(tool, tool.modifiers[0])
    boolean(body, tool)
    port = geo.rounded_part("Dock_V4_Recessed_USB_C", col, dark,
                            (8.8, 2.3, 2.9), (0, BASE_Y-72.8, 11), 0.8)
    register(port, 1.5)
    return body


def weighted_center(rows):
    mass = sum(row["mass_g"] for row in rows)
    center = sum((row["mass_g"]*Vector(row["center_mm"]) for row in rows), Vector())/mass
    return {"mass_g": mass, "center_mm": list(center)}


def stability(product):
    bpy.context.view_layer.update()
    rows = []
    for obj in DOCK_PARTS:
        volume, center = geometry_mass(obj)
        mass = volume * obj["Density assumption (g/cm3)"] / 1000
        rows.append({"part": obj.name, "mass_g": mass, "center_mm": list(center)})
    dock = weighted_center(rows)
    dock["parts"] = rows
    device = {"mass_g": product["mass_g"], "center_mm": list(Vector(product["center_mm"])+Vector((0, 0, SEAT)))}
    combined = weighted_center([device, dock])
    grip_offset = product["center_mm"][1]-FOOT_Y
    hand_center = Vector((0, geo.handle_center(88), 88))
    hand_lever = abs(product["center_mm"][1]-hand_center.y)
    body_ellipse_reach = 20.0
    gravity_moment = product["mass_g"]/1000*9.81*abs(grip_offset)/1000
    support_span = 48-7.5
    required_reaction = gravity_moment/(support_span/1000)
    # Tipping occurs about an edge of the actual silicone contact hull.
    hull = [(x, BASE_Y+y) for x, y in geo.rounded_outline(114, 144, 19)]
    def margins_at(center):
        p = Vector(center[:2])
        result = []
        for a, b in zip(hull, hull[1:]+hull[:1]):
            a, b = Vector(a), Vector(b)
            delta = b-a
            result.append(abs(delta.x*(p.y-a.y)-delta.y*(p.x-a.x))/delta.length)
        return result
    def tipping_data(system, force_height):
        # The polygon is convex and CCW. Keep signed tests independent of the distance report.
        point = Vector(system["center_mm"][:2])
        signed = []
        for first, second in zip(hull, hull[1:]+hull[:1]):
            a, b = Vector(first), Vector(second)
            d = b-a
            signed.append((d.x*(point.y-a.y)-d.y*(point.x-a.x))/d.length)
        assert min(signed) > 0, signed
        margin = min(margins_at(system["center_mm"]))
        return {"minimum_edge_margin_mm": margin,
                "minimum_rigid_body_tilt_deg": math.degrees(math.atan(margin/system["center_mm"][2])),
                "minimum_horizontal_top_force_to_tip_N": system["mass_g"]/1000*9.81*(margin/1000)/(force_height/1000)}
    nominal = tipping_data(combined, 168+SEAT)
    # A 50 g dust load is a deliberately conservative design scenario.
    dust = {"mass_g": 50, "center_mm": [0, 62, 136+SEAT]}
    loaded = weighted_center([device, dock, dust])
    loaded_result = tipping_data(loaded, 168+SEAT)
    worst = {}
    for product_mass in (400, 650):
        for forward in (35, 85):
            for height in (90, 155):
                for lateral in (-8, 8):
                    for dock_scale in (0.85, 1.15):
                        scenario = weighted_center([
                            {"mass_g": product_mass, "center_mm": [lateral, FOOT_Y+forward, SEAT+height]},
                            {"mass_g": dock["mass_g"]*dock_scale, "center_mm": dock["center_mm"]},
                            dust])
                        data = tipping_data(scenario, 168+SEAT)
                        case = {"product_mass_g": product_mass, "product_forward_offset_mm": forward,
                                "product_height_mm": height, "dock_mass_multiplier": dock_scale}
                        for metric, value in data.items():
                            if metric not in worst or value < worst[metric]["value"]:
                                worst[metric] = {"value": value, "case": case}
    result = {"product_budget": product, "dock_estimate": dock, "combined_nominal": combined,
              "nominal_stability": nominal, "with_50g_dust": {**loaded_result, **loaded},
              "sensitivity_worst": worst, "support_polygon_xy_mm": hull,
              "old_unsupported_foot": {"assumed_fore_aft_half_support_mm": body_ellipse_reach,
                                       "product_CG_forward_of_foot_mm": grip_offset,
                                       "unrestrained_foot_tips_in_this_model": grip_offset > body_ellipse_reach},
              "cradle_force_couple": {"gravity_moment_Nm": gravity_moment,
                                      "vertical_support_spacing_mm": support_span,
                                      "required_horizontal_reaction_N": required_reaction,
                                      "upper_front_reaction_N": required_reaction,
                                      "lower_rear_reaction_N": required_reaction},
              "cradle_geometry": {"type": "Swept streamlined front half-support, open rear, low heel",
                                  "rear_opening_deg": 170, "front_support_height_mm": 62,
                                  "footprint_width_mm": 120, "footprint_length_mm": 150},
              "hand_holding_budget": {"grip_reference_z_mm": 88, "fore_aft_lever_mm": hand_lever,
                                      "gravity_moment_about_grip_reference_Nm": product["mass_g"]/1000*9.81*hand_lever/1000},
              "assumptions": ["All masses and densities are design estimates, not measurements.",
                              "Rigid locked seating, flat rigid floor, empty water-free cup plus specified dust.",
                              "Magnetic pull is uncredited in both whole-base and grip moment calculation.",
                              "Tipping force excludes sliding, impact, cradle flex, cable snag, tolerance and friction.",
                              "Product mass sweep 400-650 g, CG 35-85 mm forward, 90-155 mm high, lateral +/-8 mm.",
                              "Dock calculated mass sweep +/-15%; dust load 50 g. Prototype tests required."],
              "ergonomics_reference": "https://www.ccohs.ca/oshanswers/ergonomics/handtools/tooldesign.html"}
    (ROOT / "stability_budget.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print("STABILITY", json.dumps({k: result[k] for k in (
        "combined_nominal", "nominal_stability", "sensitivity_worst", "cradle_force_couple")}), flush=True)
    print("DOCK MASS ESTIMATE g", dock["mass_g"], flush=True)
    return result


def studio_scene(name, source, show_product, direction, scale, collection):
    scene = bpy.data.scenes.new(name)
    scene.collection.children.link(collection)
    if show_product:
        for col in source.collection.children:
            if col.name.startswith(("PurrCalm_Exterior", "PurrCalm_Internals")):
                scene.collection.children.link(col)
    scene.world = source.world.copy()
    scene.render.engine = 'CYCLES'
    scene.cycles.samples = 80
    scene.cycles.use_denoising = True
    scene.cycles.denoiser = 'OPENIMAGEDENOISE'
    scene.cycles.adaptive_threshold = 0.012
    scene.cycles.adaptive_min_samples = 32
    scene.cycles.max_bounces = 10
    scene.cycles.transmission_bounces = 8
    scene.render.resolution_x, scene.render.resolution_y = 1800, 1400
    scene.view_settings.view_transform = 'AgX'
    scene.view_settings.look = 'AgX - Medium High Contrast'
    scene.view_settings.exposure = -0.60
    scene.render.image_settings.file_format = 'PNG'
    scene.render.image_settings.color_mode = 'RGB'
    scene.unit_settings.system = 'METRIC'
    scene.unit_settings.length_unit = 'MILLIMETERS'
    setup = bpy.data.collections.new(name+" | studio")
    scene.collection.children.link(setup)
    camera_data = bpy.data.cameras.new(name+" | camera")
    camera_data.type = 'ORTHO'
    camera_data.ortho_scale = scale
    camera_data.clip_start, camera_data.clip_end = 0.001, 10
    camera = bpy.data.objects.new(name+" | camera", camera_data)
    setup.objects.link(camera)
    target = Vector((0, -0.005 if show_product else BASE_Y*MM, 0.100 if show_product else 0.034))
    camera.location = target+Vector(direction).normalized()*0.65
    camera.rotation_euler = (target-camera.location).to_track_quat('-Z', 'Y').to_euler()
    scene.camera = camera
    for label, location, energy, size in [
        ("Key", (0.25, 0.22, 0.43), 19, (0.32, 0.30)),
        ("Fill", (-0.36, 0.16, 0.26), 8, (0.37, 0.30)),
        ("Rim", (-0.16, -0.30, 0.37), 15, (0.32, 0.22)),
    ]:
        data = bpy.data.lights.new(name+" | "+label, 'AREA')
        data.shape = 'RECTANGLE'
        data.size, data.size_y = size
        data.energy = energy
        light = bpy.data.objects.new(data.name, data)
        setup.objects.link(light)
        light.location = location
        light.rotation_euler = (target-light.location).to_track_quat('-Z', 'Y').to_euler()
    floor = geo.cyclorama(setup, bpy.data.materials["Studio_Backdrop"])
    if abs(Vector(direction).z) < 1e-5:
        floor.location.z = -0.030
    scene.view_layers[0].update()
    floor.hide_set(True, view_layer=scene.view_layers[0])
    scene.render.filepath = f"//renders/{name}.png"
    scene["Dock stability assumptions"] = "See stability_budget.json, estimates awaiting physical measurement."
    return scene


def section_dock(source, col):
    target = bpy.data.collections.new("PurrCalm_Dock_V4_Section")
    scene = studio_scene("03_dock_section", source, False, (1, 0.4, 0.35), 0.205, target)
    bpy.context.window.scene = scene
    section_mat = material("Dock | section edge mineral", (0.30, 0.21, 0.14), 0.55)
    for original in col.objects:
        if original.type != 'MESH':
            continue
        obj = original.copy()
        obj.data = original.data.copy()
        obj.name = original.name+" | section"
        target.objects.link(obj)
        if original.name.startswith(("Dock_V4_Cradle_And_Base", "Dock_V4_Lower_Service", "Dock_V4_Cradle_Floor")):
            tool = geo.rounded_part("Section half space", target, section_mat,
                                    (200, 500, 250), (-100, BASE_Y, 100), 0)
            boolean(obj, tool, 'INTERSECT')
    return scene


def check_dock_geometry():
    for obj in DOCK_PARTS:
        if obj.name not in bpy.data.objects or obj.type != 'MESH':
            continue
        bm = bmesh.new()
        bm.from_mesh(obj.data)
        bmesh.ops.remove_doubles(bm, verts=list(bm.verts), dist=1e-7)
        bmesh.ops.dissolve_degenerate(bm, edges=list(bm.edges), dist=1e-8)
        bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
        bm.to_mesh(obj.data)
        count = sum(not edge.is_manifold for edge in bm.edges)
        volume = bm.calc_volume()
        bm.free()
        assert count == 0 and volume > 0, (obj.name, count, volume)
    print("PASS closed dock solid meshes", len(DOCK_PARTS), flush=True)


def add_magnetic_keepers(assembled):
    """Recess two steel targets in the handle end plate for the dock alignment magnets."""
    col = next(c for c in assembled.collection.children if c.name == "PurrCalm_Internals_Electronics")
    charge = next(o for o in assembled.objects if o.get("Assembly group") == "charge")
    shells = [o for o in assembled.objects if o.name in {"PC+ABS left clamshell", "PC+ABS right clamshell"}]
    target_mat = material("Dock | handle magnetic keeper steel", (0.24, 0.25, 0.26), 0.34, 0.88)
    for shell in shells:
        shell.data = shell.data.copy()
    for x in (-9, 9):
        shell = next(o for o in shells if ("left" in o.name) == (x < 0))
        boolean(shell, cylinder("Magnetic keeper recess tool", col, None,
                                 (x, FOOT_Y+1, SEAT+0.35), 3.5, 1.6))
        obj = cylinder("Handle_V4_Recessed_Magnetic_Keeper", col, target_mat,
                       (x, FOOT_Y+1, SEAT+0.60), 3.35, 0.70)
        pose = obj.matrix_world.copy()
        obj.parent = charge
        obj.matrix_world = pose
        obj["Purpose"] = "Recessed ferromagnetic target; alignment pull uncredited in stability."


def recess_grip_locators(assembled):
    # At oblique docked angles the two legacy front locators show through the finger scoop.
    # Their shared meshes also update the retained technical scenes.
    for obj in assembled.objects:
        if obj.name.startswith("Grip positioning boss Z"):
            for vertex in obj.data.vertices:
                vertex.co.y -= 3.0*MM
            obj.data.update()
            obj["V4 correction"] = "Front locator moved 3 mm inward to clear the index-finger surface."


def build():
    bpy.ops.wm.open_mainfile(filepath=str(SOURCE / "purrcalm_v3.blend"))
    assembled = bpy.data.scenes["00_assembled"]
    bpy.context.window.scene = assembled
    recess_grip_locators(assembled)
    assembled.view_layers[0].update()
    budget = product_budget(assembled)
    bpy.data.collections["PurrCalm_Dock"].hide_render = True
    bpy.data.collections["PurrCalm_Dock"].hide_viewport = True
    # Only the assembled pose changes. Other technical scenes keep their component datums.
    for parent in assembled.objects:
        if parent.type == 'EMPTY' and parent.get("Assembly group"):
            parent.location.z += SEAT*MM
    col = bpy.data.collections.new("PurrCalm_Dock_V4")
    assembled.collection.children.link(col)
    build_dock(col)
    add_magnetic_keepers(assembled)
    assembled.view_layers[0].update()
    check_dock_geometry()
    result = stability(budget)
    hero = studio_scene("00_docked_hero", assembled, True, (1, 0.65, 0.32), 0.325, col)
    side = studio_scene("01_docked_side", assembled, True, (1, 0, 0), 0.310, col)
    empty = studio_scene("02_dock_open", assembled, False, (0.9, -0.95, 0.80), 0.205, col)
    section_dock(assembled, col)
    from bpy_extras.object_utils import world_to_camera_view
    bpy.context.window.scene = side
    side.view_layers[0].update()
    locations = {
        "device_cg": Vector(budget["center_mm"])+Vector((0, 0, SEAT)),
        "combined_cg": Vector(result["combined_nominal"]["center_mm"]),
        "projection": Vector((0, result["combined_nominal"]["center_mm"][1], 0)),
        "front": Vector((0, BASE_Y+72, 0)), "rear": Vector((0, BASE_Y-72, 0)),
        "foot": Vector((0, FOOT_Y, SEAT)),
    }
    result["side_view_projection"] = {key: list(world_to_camera_view(side, side.camera, p*MM))
                                      for key, p in locations.items()}
    (ROOT / "stability_budget.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    text = bpy.data.texts.new("V4 | charging dock stability budget")
    text.write(json.dumps(result, ensure_ascii=False, indent=2))
    bpy.context.window.scene = hero
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type == 'VIEW_3D':
                area.spaces.active.region_3d.view_perspective = 'CAMERA'
    bpy.context.preferences.filepaths.save_version = 0
    bpy.ops.wm.save_as_mainfile(filepath=str(BLEND))


def render(preview, selected):
    output = ROOT / ("preview" if preview else "renders")
    output.mkdir(exist_ok=True)
    for name in selected or VIEWS:
        scene = bpy.data.scenes[name]
        bpy.context.window.scene = scene
        preferences = bpy.context.preferences.addons["cycles"].preferences
        try:
            preferences.compute_device_type = 'OPTIX'
            preferences.refresh_devices()
            selected_gpu = [d for d in preferences.devices if d.type == 'OPTIX']
            for device in preferences.devices:
                device.use = device in selected_gpu
            scene.cycles.device = 'GPU' if selected_gpu else 'CPU'
        except (TypeError, RuntimeError):
            scene.cycles.device = 'CPU'
        if preview:
            scene.cycles.samples = 16
            scene.cycles.adaptive_min_samples = 8
            scene.render.resolution_percentage = 45
        scene.render.filepath = str(output / f"{name}.png")
        bpy.ops.render.render(write_still=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--preview", action="store_true")
    parser.add_argument("--build-only", action="store_true")
    parser.add_argument("--render-only", action="store_true")
    parser.add_argument("--views", nargs="+", choices=VIEWS)
    args = parser.parse_args(sys.argv[sys.argv.index("--")+1:] if "--" in sys.argv else [])
    if args.render_only:
        bpy.ops.wm.open_mainfile(filepath=str(BLEND))
    else:
        build()
    if not args.build_only:
        render(args.preview, args.views)


if __name__ == "__main__":
    main()
