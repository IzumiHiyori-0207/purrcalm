"""Refine the PurrCalm v1 Blender scene in place and save a workspace edition.

Usage: blender --background --python build_purrcalm_v2.py [-- --preview | --build-only]
Use --render-only with a previously built scene to regenerate the four final views.
"""

import argparse
import math
from pathlib import Path
import sys

import bmesh
import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Matrix, Vector


MM = 0.001
Z_BARREL = 136.0
HANDLE_TILT = math.radians(20)
HANDLE_SLOPE = math.tan(HANDLE_TILT)
ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "source" / "purrcalm_exterior_v1.blend"
BLEND = ROOT / "purrcalm_exterior.blend"
TAU = math.tau


class Surface:
    """Accumulate connected geometry in millimetres, including shared patch edges."""

    def __init__(self):
        self.points = []
        self.faces = []
        self.styles = []
        self.indices = {}

    def ring(self, points):
        indices = []
        for point in points:
            key = tuple(round(value, 7) for value in point)
            if key not in self.indices:
                self.indices[key] = len(self.points)
                self.points.append(tuple(point))
            indices.append(self.indices[key])
        return indices

    def face(self, indices, material=0, smooth=True):
        self.faces.append(tuple(indices))
        self.styles.append((material, smooth))

    def bridge(self, first, second, material=0, smooth=True):
        for i in range(len(first)):
            j = (i + 1) % len(first)
            self.face((first[i], first[j], second[j], second[i]), material, smooth)

    def object(self, name, collection, materials, transform=None):
        mesh = bpy.data.meshes.new(name)
        points = (Vector(p) * MM for p in self.points)
        if transform is not None:
            points = (transform @ p for p in points)
        mesh.from_pydata(list(points), [], self.faces)
        mesh.update()
        bm = bmesh.new()
        bm.from_mesh(mesh)
        bm.faces.ensure_lookup_table()
        for face, (index, smooth) in zip(bm.faces, self.styles):
            face.material_index = index
            face.smooth = smooth
        bmesh.ops.delete(bm, geom=[v for v in bm.verts if not v.link_edges], context='VERTS')
        bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
        bm.to_mesh(mesh)
        bm.free()
        obj = bpy.data.objects.new(name, mesh)
        collection.objects.link(obj)
        for mat in materials:
            mesh.materials.append(mat)
        return obj


def remove_objects(*names):
    for name in names:
        bpy.data.objects.remove(bpy.data.objects[name], do_unlink=True)


def steps(start, end, count):
    return [start + (end - start) * i / count for i in range(count + 1)]


def ease(t):
    return t * t * (3 - 2 * t)


def barrel_point(y, angle, radius):
    return (radius * math.cos(angle), y, Z_BARREL + radius * math.sin(angle))


def lathe(name, profile, collection, materials, *, closed=False, segments=128, bands=()):
    surface = Surface()
    angles = [TAU * i / segments for i in range(segments)]
    rings = [surface.ring(barrel_point(y, a, r) for a in angles) for y, r in profile]
    for i, (first, second) in enumerate(zip(rings, rings[1:])):
        surface.bridge(first, second, int(i in bands))
    if closed:
        surface.bridge(rings[-1], rings[0])
    else:
        surface.face(rings[0], smooth=False)
        surface.face(rings[-1], smooth=False)
    return surface.object(name, collection, materials)


def shader(mat):
    return next(node for node in mat.node_tree.nodes if node.type == 'BSDF_PRINCIPLED')


def edit_material(mat, **values):
    bsdf = shader(mat)
    for socket, value in values.items():
        bsdf.inputs[socket].default_value = value
    if "Base Color" in values:
        mat.diffuse_color = values["Base Color"]
    return mat


def surface_texture(mat, scale, strength, distance_mm):
    factory = mat.node_tree.nodes
    coords = factory.new("ShaderNodeTexCoord")
    noise = factory.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = scale
    noise.inputs["Detail"].default_value = 2
    bump = factory.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = strength
    bump.inputs["Distance"].default_value = distance_mm * MM
    links = mat.node_tree.links
    links.new(coords.outputs["Object"], noise.inputs["Vector"])
    links.new(noise.outputs["Fac"], bump.inputs["Height"])
    links.new(bump.outputs["Normal"], shader(mat).inputs["Normal"])


def materials():
    names = {
        "shell": "CMF_Oatmeal_PC_ABS", "grip": "CMF_WarmGrey_TPE",
        "cup": "CMF_SmokedAmber_PCTG", "orange": "CMF_Caramel_Orange_ABS",
        "metal": "CMF_Champagne_Aluminum", "dark": "CMF_Dark_Acoustic",
        "steel": "CMF_Stainless_Steel", "filter": "CMF_Filter_Charcoal",
        "led": "CMF_LED_WarmWhite", "brass": "CMF_Brass_Contacts",
    }
    mats = {key: bpy.data.materials[name] for key, name in names.items()}
    edit_material(mats["shell"], **{"Base Color": (0.64, 0.56, 0.47, 1),
                                   "Roughness": 0.41, "Coat Weight": 0.06})
    edit_material(mats["grip"], **{"Base Color": (0.24, 0.223, 0.203, 1),
                                   "Roughness": 0.63})
    edit_material(mats["orange"], **{"Base Color": (0.43, 0.082, 0.019, 1),
                                     "Roughness": 0.43, "Coat Weight": 0.06})
    edit_material(mats["metal"], **{"Roughness": 0.29, "Metallic": 0.80})
    edit_material(mats["dark"], **{"Base Color": (0.044, 0.039, 0.034, 1)})
    edit_material(mats["filter"], **{"Base Color": (0.074, 0.068, 0.059, 1)})
    edit_material(mats["led"], **{"Emission Strength": 1.7})
    edit_material(mats["cup"], **{"Base Color": (0.85, 0.72, 0.57, 1),
                                  "Transmission Weight": 1.0, "Roughness": 0.085,
                                  "Coat Weight": 0.05, "Specular IOR Level": 0.39})
    mats["frost"] = mats["cup"].copy()
    mats["frost"].name = "CMF_PCTG_MicroFrost_Grip_Band"
    edit_material(mats["frost"], **{"Roughness": 0.259, "Coat Weight": 0.0})
    mats["plate"] = mats["grip"].copy()
    mats["plate"].name = "CMF_EjectPlate_WarmGrey"
    edit_material(mats["plate"], **{"Base Color": (0.31, 0.282, 0.252, 1),
                                    "Roughness": 0.42})
    mats["mesh"] = mats["steel"].copy()
    mats["mesh"].name = "CMF_FilterMesh_Stainless"
    edit_material(mats["mesh"], **{"Base Color": (0.34, 0.32, 0.29, 1),
                                   "Roughness": 0.36})
    surface_texture(mats["shell"], 1900, 0.15, 0.013)
    surface_texture(mats["grip"], 1150, 0.16, 0.021)
    surface_texture(mats["frost"], 2100, 0.18, 0.010)
    return mats


def handle_center(z):
    return -14.0 - (Z_BARREL - z) * HANDLE_SLOPE


def handle_point(z, a, offset=0.0):
    ca, sa = math.cos(a), math.sin(a)
    taper = 1.2 * (max(18.0 - z, 0) / 18.0) ** 2
    foot_round = 1.35 * (1 - math.sqrt(max(0, 1 - (max(1.5 - z, 0) / 1.5) ** 2)))
    scoop = 2.0 * math.exp(-((z - 91.0) / 11.5) ** 2) * max(sa, 0) ** 2.5
    x = ca * (15.5 - 0.12 - taper * 0.65 - foot_round + offset)
    # Horizontal loft rings are oblique to the grip axis. Correct their width
    # to keep the normal section of the TPE at the specified 36 by 31 mm.
    depth = (18 - 0.12 - taper - foot_round + offset) / math.cos(HANDLE_TILT)
    y = handle_center(z) + sa * depth - scoop
    return Vector((x, y, z))


def housing_radius(y):
    return 30.65 + 1.35 * ease((y + 72.7) / 83.5)


def tube_lower_surface(x, y):
    r = housing_radius(y)
    return Vector((x, y, Z_BARREL - math.sqrt(r * r - x * x)))


def main_housing(collection, mats):
    """Replace the v1 intersecting lofts with one connected barrel and grip surface."""
    surface = Surface()
    radius_profile = [(-73.65, 30.12), (-73.47, 30.48), (-73.12, 30.62)]
    ys = [y for y, _ in radius_profile] + steps(-72.7, -58, 12)
    first_y = len(ys) - 1
    ys += steps(-58, 6.8, 32)[1:]
    last_y = len(ys) - 1
    ys += steps(6.8, 10.8, 5)[1:] + [11.12, 11.36, 11.51]
    radii = dict(radius_profile + [(11.12, 32), (11.36, 31.94), (11.51, 31.71)])
    angles = [math.radians(-150) + TAU * i / 96 for i in range(96)]
    rings = [surface.ring(barrel_point(y, a, radii.get(y, housing_radius(y))) for a in angles)
             for y in ys]
    patch_cols = 32
    for i in range(len(rings) - 1):
        for j in range(96):
            if first_y <= i < last_y and j < patch_cols:
                continue
            k = (j + 1) % 96
            surface.face((rings[i][j], rings[i][k], rings[i + 1][k], rings[i + 1][j]))
    surface.face(rings[0], smooth=False)
    surface.face(rings[-1], smooth=False)

    patch = ([(first_y, j) for j in range(patch_cols)]
             + [(i, patch_cols) for i in range(first_y, last_y)]
             + [(last_y, j) for j in range(patch_cols, 0, -1)]
             + [(i, 0) for i in range(last_y, first_y, -1)])
    previous = [rings[i][j] for i, j in patch]
    rim = [Vector(surface.points[index]) for index in previous]
    yc = handle_center(106)
    phis = [math.atan2((p.y - yc) / 27.5, p.x / 24.5) for p in rim]
    upper = [tube_lower_surface(24.5 * math.cos(a), yc + 27.5 * math.sin(a)) for a in phis]
    for t in steps(0, 1, 12)[1:]:
        xy = [a.lerp(b, t) for a, b in zip(rim, upper)]
        band = surface.ring(tube_lower_surface(p.x, p.y) for p in xy)
        surface.bridge(previous, band)
        previous = band

    # Cubic tangent to the barrel at the upper end and to the tilted loft at the lower end.
    neck_z = 97.4
    neck = [handle_point(neck_z, a) for a in phis]
    into_handle = [p + (handle_point(neck_z + 0.01, a) - p) * 780
                   for p, a in zip(neck, phis)]
    into_barrel = []
    for p, a in zip(upper, phis):
        dx, dy = math.cos(a), math.sin(a)
        tangent = (tube_lower_surface(p.x + 0.01 * dx, p.y + 0.01 * dy) - p).normalized()
        into_barrel.append(p - 7.8 * tangent)
    for t in steps(0, 1, 20)[1:]:
        s = 1 - t
        ring = surface.ring(s**3 * a + 3*s*s*t * b + 3*s*t*t * c + t**3 * d
                            for a, b, c, d in zip(upper, into_barrel, into_handle, neck))
        surface.bridge(previous, ring)
        previous = ring

    # Both visible materials follow the exact same loft, including the finger scoop.
    # Each dark recessed strip is 0.4 mm wide in Z around the circumference.
    top = [93.3 - 2.0 * math.sin(a) for a in phis]
    bottom = [9.1 - 0.7 * math.sin(a) for a in phis]
    add = [
        ([(neck_z*(1-t) + (z+0.2)*t) for z in top], 0.0, 0)
        for t in steps(0, 1, 6)[1:]
    ]
    add.extend((([z + dz for z in top], offset, material) for dz, offset, material in
                [(0.12, -0.16, 0), (-0.12, -0.16, 2), (-0.20, 0.12, 1)]))
    add.extend((([(a-0.20)*(1-t) + (b+0.20)*t for a, b in zip(top, bottom)], 0.12, 1)
                for t in steps(0, 1, 66)[1:]))
    add.extend((([z + dz for z in bottom], offset, material) for dz, offset, material in
                [(0.12, -0.16, 1), (-0.12, -0.16, 2), (-0.20, 0, 0)]))
    add.extend((([((z-0.2)*(1-t) + 1.5*t) for z in bottom], 0, 0)
                for t in steps(0, 1, 9)[1:]))
    add.extend(([z] * len(phis), 0, 0) for z in (1.25, 0.9, 0.55, 0.27, 0.08, 0))
    for zs, offset, material in add:
        ring = surface.ring(handle_point(z, a, offset) for z, a in zip(zs, phis))
        surface.bridge(previous, ring, material)
        previous = ring
    surface.face(previous, smooth=False)
    obj = surface.object("Housing_Barrel_And_Handle", collection,
                         (mats["shell"], mats["grip"], mats["dark"]))
    obj["Handle angle (deg)"] = 110.0
    obj["TPE seam width (mm)"] = 0.4
    return obj


def exhaust(collection, mats):
    """Create 120 individually bevelled recesses as part of the curved band mesh."""
    surface = Surface()
    pitch = TAU / 40
    resolution = 6
    sections = resolution * 40

    def radius(y):
        return 30.33 + 0.26 * (y + 87) / 13.4

    def point(y, a, depth=0):
        return barrel_point(y, a % TAU, radius(y) - depth)

    def side_loop(y, phase, depth):
        return surface.ring(point(y, phase + TAU * i / sections, depth)
                            for i in range(sections))

    # Each strip has matching circumferential edge samples. Transition strips stagger row two.
    start = side_loop(-86.55, 0, 0.24)
    previous = start
    for cy, phase in [(-83.65, 0), (-80.25, pitch / 2), (-76.85, 0)]:
        y0, y1 = cy - 1.43, cy + 1.43
        surface.bridge(previous, side_loop(y0, phase, 0))
        for i in range(40):
            a0, a1 = phase + i * pitch, phase + (i + 1) * pitch
            ac = (a0 + a1) / 2
            rectangle = ([(y0, a) for a in steps(a0, a1, resolution)[:-1]]
                         + [(y, a1) for y in steps(y0, y1, resolution)[:-1]]
                         + [(y1, a) for a in steps(a1, a0, resolution)[:-1]]
                         + [(y, a0) for y in steps(y1, y0, resolution)[:-1]])
            outer = surface.ring(point(y, a) for y, a in rectangle)
            phis = [math.atan2(y - cy, (a - ac) * radius(cy)) for y, a in rectangle]
            for hole_r, depth, material in [(1.02, 0, 0), (0.90, 0.06, 0),
                                            (0.79, 0.22, 0), (0.77, 0.45, 1),
                                            (0.68, 1.60, 1)]:
                inner = surface.ring(point(cy + hole_r * math.sin(phi),
                                           ac + hole_r * math.cos(phi) / radius(cy),
                                           depth) for phi in phis)
                surface.bridge(outer, inner, material, smooth=depth < 0.10)
                outer = inner
            surface.face(outer, 1, smooth=False)
        previous = side_loop(y1, phase, 0)
    end = side_loop(-73.92, 0, 0.19)
    inner_end = side_loop(-73.92, 0, 2.25)
    inner_start = side_loop(-86.55, 0, 2.25)
    for a, b in [(previous, end), (end, inner_end), (inner_end, inner_start), (inner_start, start)]:
        surface.bridge(a, b)
    obj = surface.object("Barrel_Exhaust_360_Recessed", collection, (mats["shell"], mats["dark"]))
    obj["Vent count"] = 120
    obj["Vent recess depth (mm)"] = 1.60
    lathe("Barrel_Rear_Acoustic_Cap", [
        (-97.81, 14.85), (-97.87, 17.2), (-97.79, 19.8), (-97.52, 22.1),
        (-96.8, 24.6), (-95.7, 26.6), (-94.3, 28.1), (-92.5, 29.23),
        (-90.5, 29.92), (-88.5, 30.21), (-87.0, 30.23), (-86.78, 30.02),
    ], collection, (mats["shell"],))
    lathe("Barrel_Rear_End_Inlay", [(-98, 14.45), (-97.96, 14.82), (-97.8, 15.04)],
          collection, (mats["plate"],))
    lathe("Barrel_Exhaust_Shadow_Seals", [(-87.1, 28.7), (-73.15, 28.7)],
          collection, (mats["dark"],))


def dust_cup(collection, mats):
    lathe("Barrel_Champagne_Ring", [
        (11.78, 31.42), (11.87, 31.72), (12.11, 31.96), (13.96, 31.96),
        (14.23, 31.74), (14.31, 31.41), (14.31, 29.2), (11.78, 29.2),
    ], collection, (mats["metal"],), closed=True)
    outer = [(14.50, 30.56), (14.69, 30.85), (15.08, 31.0), (19.7, 31.0),
             (20.4, 31.0), (26.8, 31.0), (27.5, 31.0), (65.0, 31.0),
             (74.0, 30.93), (77.3, 30.77), (79.6, 30.35), (81.5, 29.62),
             (83.0, 28.58), (84.3, 27.23), (85.3, 25.53), (86.1, 23.5)]
    inner = []
    for i, (y, r) in enumerate(outer):
        a, b = outer[max(0, i - 1)], outer[min(i + 1, len(outer) - 1)]
        slope = (b[1] - a[1]) / (b[0] - a[0])
        # Offset the shoulder along its meridian normal; straight sections remain radial.
        slope = slope if i >= 3 else 0.0
        ny, nr = Vector((-slope, 1.0)).normalized()
        inner.append((y - 2.2 * ny, r - 2.2 * nr))
    obj = lathe("DustCup_PCTG_2_2mm", outer + inner[::-1], collection,
                (mats["cup"], mats["frost"]), closed=True, bands=(4,))
    obj["Nominal wall thickness (mm)"] = 2.2
    lathe("DustCup_Front_QuickLock_Collar", [
        (83.45, 24.22), (83.7, 25.63), (84.05, 26.0), (84.5, 26.01),
        (85.1, 25.48), (86.2, 24.15), (87.45, 21.87), (88.3, 19.15),
        (89.1, 17.4), (89.68, 16.54), (90, 16.28), (90, 13.8), (83.45, 13.8),
    ], collection, (mats["shell"],), closed=True)
    # Retain the v1 visible filter architecture, refining its profile and screen.
    lathe("DustCup_Inner_Cyclone", [
        (18.2, 20.0), (19.1, 21.2), (21.8, 21.35), (42.9, 20.82),
        (45.2, 20.70), (48.0, 19.6), (53.5, 16.35), (58.9, 13.45),
        (61.0, 12.87), (61.7, 12.43), (61.7, 10.55), (18.2, 10.55),
    ], collection, (mats["filter"],), closed=True)
    lathe("DustCup_Filter_Mesh_Collars", [
        (21.5, 21.41), (21.65, 21.64), (22.45, 21.62), (22.61, 21.38),
        (42.04, 20.97), (42.16, 21.17), (43.05, 21.15), (43.26, 20.88),
        (43.26, 20.40), (21.5, 20.84),
    ], collection, (mats["mesh"],), closed=True)
    # The crossed, narrow bars follow the tapered cylinder and catch grazing light.
    screen = Surface()
    for i in range(96):
        phi = TAU * i / 96
        for handedness in (-1, 1):
            rows = []
            for u in steps(0, 1, 26):
                y = 22.53 + 19.57 * u
                angle = phi + handedness * 0.53 * u
                r = 21.55 - 0.47 * u
                rows.append(screen.ring(barrel_point(y, angle + d, r)
                                        for d in (-0.006, 0.006)))
            for a, b in zip(rows, rows[1:]):
                screen.face((a[0], a[1], b[1], b[0]))
    screen.object("DustCup_Woven_Steel_Filter", collection, (mats["mesh"],))
    rounded_part("DustCup_Release_Button", collection, mats["orange"], (9.8, 13.4, 1.9),
                 (0, 16.2, 166.91), 0.79)


def apply_modifier(obj, modifier):
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.modifier_apply(modifier=modifier.name)


def bevel(obj, width, segments=4):
    mod = obj.modifiers.new("Edge radius", 'BEVEL')
    mod.width = width * MM
    mod.segments = segments
    return mod


def weighted_normals(obj):
    mod = obj.modifiers.new("Surface normals", 'WEIGHTED_NORMAL')
    mod.keep_sharp = True
    return mod


def rounded_part(name, collection, material, dims, center, radius, transform=None):
    surf = Surface()
    w, d, h = (v / 2 for v in dims)
    cx, cy, cz = center
    a = surf.ring((cx + x, cy + y, cz - h) for x, y in
                  [(w, d), (-w, d), (-w, -d), (w, -d)])
    b = surf.ring((cx + x, cy + y, cz + h) for x, y in
                  [(w, d), (-w, d), (-w, -d), (w, -d)])
    surf.bridge(a, b)
    surf.face(a)
    surf.face(b)
    obj = surf.object(name, collection, (material,), transform)
    bevel(obj, radius)
    weighted_normals(obj)
    return obj


def rounded_outline(width, height, radius, z_center=0.0):
    corners = ((1, 1, 0), (-1, 1, 90), (-1, -1, 180), (1, -1, 270))
    return [(sx * (width / 2 - radius) + radius * math.cos(math.radians(theta)),
             z_center + sz * (height / 2 - radius) + radius * math.sin(math.radians(theta)))
            for sx, sz, start in corners for theta in steps(start, start + 90, 9)]


def prism(surface, profiles, outlines, *, side_material=0, cap_material=0):
    rings = [surface.ring((x, y, z) for x, z in outline)
             for y, outline in zip(profiles, outlines)]
    for first, second in zip(rings, rings[1:]):
        surface.bridge(first, second, side_material)
    surface.face(rings[0], cap_material, smooth=False)
    surface.face(rings[-1], cap_material, smooth=False)


def panel(name, collection, material, width, height, radius, depths, z_center, transform):
    surface = Surface()
    prism(surface, [y for y, _ in depths],
          [rounded_outline(width - 2*d, height - 2*d, radius - d, z_center)
           for y, d in depths])
    return surface.object(name, collection, (material,), transform)


def subtract(obj, cutter, name, material_transfer=False):
    modifier = obj.modifiers.new(name, 'BOOLEAN')
    modifier.operation = 'DIFFERENCE'
    modifier.solver = 'EXACT'
    modifier.object = cutter
    if material_transfer:
        modifier.material_mode = 'TRANSFER'
    apply_modifier(obj, modifier)
    bpy.data.objects.remove(cutter, do_unlink=True)


def circle(xc, zc, radius, segments=24):
    return [(xc + radius*math.cos(TAU*i/segments), zc + radius*math.sin(TAU*i/segments))
            for i in range(segments)]


def front_slot(obj, collection, mats, transform):
    cutter = Surface()
    angles = [TAU * i / 120 for i in range(120)]
    # Shallow crescent with rounded tips, widening through its centre.
    def crescent(scale):
        return [(26.6 * scale * math.cos(a),
                 14.35 + scale * (4.6 * math.cos(a)**2
                                   + (3.02 - 0.95 * math.cos(a)**2) * math.sin(a)))
                for a in angles]

    depths = [(2.15, 0.91), (8.4, 0.91), (9.46, 0.92), (9.78, 0.95),
              (10.07, 0.975), (10.23, 1), (12.0, 1)]
    rings = [cutter.ring((x, y, z) for x, z in crescent(scale)) for y, scale in depths]
    cutter.face(rings[0], 1, smooth=False)
    for i, (a, b) in enumerate(zip(rings, rings[1:])):
        cutter.bridge(a, b, 1 if i < 2 else 0)
    cutter.face(rings[-1], smooth=False)
    cut = cutter.object("Brush_Inlet_Cutter", collection, (mats["shell"], mats["dark"]), transform)
    subtract(obj, cut, "Crescent intake recess", material_transfer=True)
    obj["Intake depth (mm)"] = 8.08


def orient_z(normal):
    return normal.to_track_quat('Z', 'X').to_matrix().to_4x4()


def add_wire(bm, centers, radius, transform):
    """Sweep one continuous solid steel wire through a 45-degree bend."""
    loops = []
    for j, point in enumerate(centers):
        a, b = centers[max(0, j-1)], centers[min(len(centers)-1, j+1)]
        along = (b - a).normalized()
        cross = Vector((0, -along.z, along.y))
        loops.append([bm.verts.new(transform @ (point + radius *
                                                Vector((math.cos(t), cross.y * math.sin(t),
                                                        cross.z * math.sin(t)))))
                      for t in steps(0, TAU, 12)[:-1]])
    bm.faces.new(loops[0])
    for a, b in zip(loops, loops[1:]):
        for i in range(len(a)):
            k = (i + 1) % len(a)
            bm.faces.new((a[i], a[k], b[k], b[i]))
    bm.faces.new(loops[-1])


def bmesh_object(bm, name, collection, material):
    bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    mesh.polygons.foreach_set("use_smooth", [True] * len(mesh.polygons))
    mesh.materials.append(material)
    obj = bpy.data.objects.new(name, mesh)
    collection.objects.link(obj)
    return obj


def brush(collection, mats):
    transform = (Matrix.Translation(Vector((0, 118.26, 133.0)) * MM)
                 @ Matrix.Rotation(math.radians(-12.0), 4, 'X'))
    lathe("Brush_QuickChange_Gasket", [(89.75, 15.84), (90.51, 15.84)],
          collection, (mats["dark"],))
    neck = Surface()
    neck_profile = [(90.42, 15.48, 0), (90.65, 15.8, 0), (91.05, 16, 0.05),
                    (94.9, 16.4, 0.8), (98.4, 17, 2.9), (102.2, 17.9, 5.2),
                    (106.1, 19.4, 7.2), (109.5, 20.3, 8.2), (112.8, 20.6, 8.3)]
    rings = [neck.ring((r*math.cos(a), y, Z_BARREL - drop + (r - drop*0.30)*math.sin(a))
                       for a in steps(0, TAU, 96)[:-1]) for y, r, drop in neck_profile]
    for first, second in zip(rings, rings[1:]):
        neck.bridge(first, second)
    neck.face(rings[0], smooth=False)
    neck.face(rings[-1], smooth=False)
    neck.object("Brush_Neck_Adapter", collection, (mats["shell"],))
    body = panel("Brush_Main_Housing", collection, mats["shell"], 78, 55, 10.2,
                 [(-10.23, 4.2), (-10.13, 3.29), (-9.79, 2.37), (-9.15, 1.48),
                  (-8.20, 0.73), (-6.85, 0.22), (-5.15, 0), (5.65, 0), (7.12, 0.22),
                  (8.45, 0.75), (9.41, 1.52), (10.0, 2.47), (10.23, 3.58)],
                 0, transform)
    front_slot(body, collection, mats, transform)

    # Counterbore for the rear eject paddle with 0.4 mm peripheral clearance.
    paddle_w, paddle_h, paddle_r, paddle_z = 46.4, 13.8, 4.0, 16.3
    rear_cut = panel("Brush_Paddle_Cutter", collection, mats["dark"],
                     paddle_w + 0.8, paddle_h + 0.8, paddle_r + 0.4,
                     [(-12, 0), (-10.19, 0), (-9.9, 0.09), (-8.36, 0.12)], paddle_z, transform)
    subtract(body, rear_cut, "Rear paddle pocket", material_transfer=True)
    body["Head tilt (deg)"] = -12.0
    panel("Brush_Eject_Paddle_Orange", collection, mats["orange"], paddle_w, paddle_h, paddle_r,
          [(-11.22, 0.72), (-11.12, 0.39), (-10.90, 0.14), (-10.54, 0),
           (-8.55, 0), (-8.45, 0.17)], paddle_z, transform)
    for i in range(4):
        x = (i - 1.5) * 4.3
        rounded_part(f"Brush_Paddle_Tactile_Rib_{i+1}", collection, mats["orange"],
                     (0.92, 0.73, 6.0), (x, -11.30, paddle_z + 0.1), 0.35, transform)

    plate = panel("Brush_Floating_Eject_Plate", collection, mats["plate"], 65.2, 31.2, 5.1,
                  [(10.41, 0.55), (10.66, 0), (11.53, 0), (11.87, 0.13),
                   (12.12, 0.43), (12.21, 0.71)], -6.9, transform)
    panel("Brush_Eject_Plate_Shadow_Seam", collection, mats["dark"], 65.4, 31.4, 5.2,
          [(9.75, 0.55), (10.22, 0), (10.42, 0.24), (10.65, 0.50)], -6.9, transform)
    pins, beads = bmesh.new(), bmesh.new()
    holes = Surface()
    for z in steps(-17.8, 5.1, 4):
        for x in steps(-26.5, 26.5, 10):
            levels = [(10.1, 0.75), (11.85, 0.75), (12.18, 0.91), (12.49, 0.95)]
            prism(holes, [y for y, r in levels], [circle(x, z, r) for y, r in levels])
            radius = 2.15
            bend = [Vector((x, 17.30 + radius * math.sin(t),
                              z - radius * (1 - math.cos(t)))) * MM
                    for t in steps(0, math.pi/4, 8)]
            tip = bend[-1] + Vector((0, 2.25, -2.25)) * MM
            add_wire(pins, [Vector((x, 10.35, z)) * MM, *bend, tip], 0.36 * MM, transform)
            bmesh.ops.create_uvsphere(beads, u_segments=14, v_segments=8, radius=0.68 * MM,
                                     matrix=transform @ Matrix.Translation(tip))
    cut = holes.object("Brush_Eject_Hole_Cutter", collection, (mats["plate"],), transform)
    subtract(plate, cut, "55 bristle clearances")
    plate["Bristle clearance count"] = 55
    bmesh_object(pins, "Brush_Steel_Pins_135deg", collection, mats["steel"])
    bmesh_object(beads, "Brush_Resin_Safety_Tips", collection, mats["orange"])


def disc(surface, center, normal, profile, *, closed=False, segments=48):
    axis = orient_z(normal).to_3x3()
    rows = [surface.ring(center + axis @ Vector((r*math.cos(a), r*math.sin(a), d))
                         for a in steps(0, TAU, segments)[:-1]) for d, r in profile]
    for a, b in zip(rows, rows[1:]):
        surface.bridge(a, b)
    if closed:
        surface.bridge(rows[-1], rows[0])
    else:
        surface.face(rows[0], smooth=False)
        surface.face(rows[-1], smooth=False)


def handle_controls(body, collection, mats):
    normal = Vector((0, -math.cos(HANDLE_TILT), math.sin(HANDLE_TILT)))
    power_center = handle_point(88, -math.pi / 2, 0.12)
    led_centers = [handle_point(z, -math.pi / 2, 0.12) for z in (78.8, 74.6, 70.4)]
    cutters = Surface()
    disc(cutters, power_center, normal, [(-1.23, 6.26), (2.2, 6.26)])
    for center in led_centers:
        disc(cutters, center, normal, [(-0.82, 0.97), (1.3, 0.97)], segments=24)
    underside = Vector((0, 0, -1))
    charge_centers = [Vector((x, handle_center(0) - 3, 0)) for x in (-4.8, 4.8)]
    for center in charge_centers:
        disc(cutters, center, underside, [(-0.85, 1.56), (0.8, 1.56)], segments=32)
    tool = cutters.object("Handle_Control_Cutter", collection, (mats["dark"],))
    subtract(body, tool, "Control and charging light wells", material_transfer=True)
    # The accent is an annulus and the tactile cap sits within it.
    outer = Surface()
    disc(outer, power_center, normal, [(-1.16, 6.09), (0.34, 6.09), (0.68, 5.81),
                                      (0.70, 5.22), (0.48, 4.99), (-1.16, 4.99)],
         closed=True, segments=72)
    outer.object("Control_Power_Caramel_Bezel", collection, (mats["orange"],))
    cap = Surface()
    disc(cap, power_center, normal, [(-1.10, 4.79), (0.32, 4.79), (0.57, 4.69),
                                    (0.64, 4.41), (0.48, 3.75), (0.39, 2.66),
                                    (0.37, 1.4)], segments=72)
    cap.object("Control_Concave_Power_Button", collection, (mats["shell"],))
    for i, center in enumerate(led_centers, 1):
        lens = Surface()
        disc(lens, center, normal, [(-0.80, 0.70), (0.06, 0.70), (0.17, 0.61), (0.18, 0.52)],
             segments=32)
        lens.object(f"Control_WarmWhite_LED_{i}", collection, (mats["led"],))
    for side, center in zip(("L", "R"), charge_centers):
        contact = Surface()
        disc(contact, center, underside, [(-0.78, 1.28), (-0.19, 1.28), (-0.125, 1.18)])
        contact.object(f"Handle_Recessed_Charge_Contact_{side}", collection, (mats["brass"],))


def dock(collection, mats):
    center = Vector((110, -64, 0))
    transform = Matrix.Translation(center * MM) @ Matrix.Rotation(math.pi / 2, 4, 'X')
    # Local Y becomes Z for the dock; round the side wall and the upper and lower shoulders.
    base = panel("Dock_Base_Body", collection, mats["shell"], 110, 110, 18.4, [
        (0, 4.6), (0.18, 3.1), (0.60, 1.9), (1.23, 1.0), (2.85, 0.25),
        (5.2, 0), (16.15, 0), (18.15, 0.39), (20.1, 1.33), (21.44, 2.86), (22, 4.61),
    ], 0, transform)
    mount = Matrix.Translation(Vector((0, 5.3, 0)) * MM) @ transform
    pocket = panel("Dock_Cradle_Cutter", collection, mats["dark"], 42, 48, 18,
                   [(17.75, 0.85), (21.22, 0.67), (22.03, 0.12), (24, 0)], 0, mount)
    subtract(base, pocket, "Magnetic cradle pocket", material_transfer=True)
    panel("Dock_Silicone_Cradle_Liner", collection, mats["grip"], 39.8, 45.8, 16.9,
          [(17.80, 0.35), (19.06, 0), (19.38, 0.26)], 0, mount)
    for sign, side in [(-1, "L"), (1, "R")]:
        contact = Surface()
        disc(contact, center + Vector((sign * 4.8, 2.3, 19.3)), Vector((0, 0, 1)),
             [(-0.10, 1.2), (0.72, 1.2), (1.00, 0.89), (1.05, 0.72)])
        contact.object(f"Dock_Pogo_Contact_{side}", collection, (mats["brass"],))


VIEWS = (
    ("01_hero_34", (0.81, 0.58, 0.34), 58, (0.82, 0.82), True),
    ("02_side_profile", (1, 0, 0), None, (0.83, 0.83), False),
    ("03_rear_34_detail", (-0.86, -0.52, 0.34), 64, (0.83, 0.84), False),
    ("04_front_brush", (0.64, 0.83, 0.26), 39, (0.83, 0.86), False),
)


def evaluated_points(collections):
    depsgraph = bpy.context.evaluated_depsgraph_get()
    return [obj.matrix_world @ vertex.co for collection in collections
            for original in collection.objects for obj in [original.evaluated_get(depsgraph)]
            if obj.type == 'MESH' for vertex in obj.data.vertices]


def bound(points):
    return [(min(p[i] for p in points), max(p[i] for p in points)) for i in range(3)]


def frame_camera(scene, camera, direction, focal_length, fill, points):
    target = Vector(tuple((a+b) / 2 for a, b in bound(points)))
    direction = Vector(direction).normalized()
    camera.rotation_euler = (-direction).to_track_quat('-Z', 'Y').to_euler()
    camera.data.clip_start = 0.005
    camera.data.clip_end = 30
    camera.data.shift_x = camera.data.shift_y = 0
    if focal_length is None:
        camera.data.type = 'ORTHO'
        camera.data.ortho_scale = 0.333
        distance = 0.65
    else:
        camera.data.type = 'PERSP'
        camera.data.lens = focal_length
        distance = 0.55
    camera.location = target + distance * direction
    bpy.context.view_layer.update()

    # Fit on projected geometry so the result also works for the elevated pin tips and dock.
    for _ in range(5):
        projected = [world_to_camera_view(scene, camera, p) for p in points]
        (xmin, xmax), (ymin, ymax), _ = bound(projected)
        scale = max((xmax - xmin) / fill[0], (ymax - ymin) / fill[1])
        if focal_length is None:
            camera.data.ortho_scale *= scale
        else:
            distance *= scale
            camera.location = target + distance * direction
        bpy.context.view_layer.update()
    projected = [world_to_camera_view(scene, camera, p) for p in points]
    (xmin, xmax), (ymin, ymax), _ = bound(projected)
    aspect = scene.render.resolution_x / scene.render.resolution_y
    camera.data.shift_x = (xmin + xmax) / 2 - 0.5
    camera.data.shift_y = ((ymin + ymax) / 2 - 0.5) / aspect
    bpy.context.view_layer.update()
    (xmin, xmax), (ymin, ymax), _ = bound([world_to_camera_view(scene, camera, p) for p in points])
    assert min(xmin, ymin, 1-xmax, 1-ymax) > 0.045, (camera.name, xmin, xmax, ymin, ymax)
    print(f"{camera.name} frame margins: {xmin:.3f}, {1-xmax:.3f}, {ymin:.3f}, {1-ymax:.3f}")


def cyclorama(studio, material):
    surface = Surface()
    angles = [TAU * i / 160 for i in range(160)]
    profile = [(665, -0.1)] + [(665 + 385 * math.sin(a), 384.9 - 385 * math.cos(a))
                               for a in steps(0, math.pi/2, 32)[1:]]
    profile.append((1050, 3000))
    rings = [surface.ring((r * math.cos(a), r * math.sin(a), z) for a in angles)
             for r, z in profile]
    origin = surface.ring([(0, 0, -0.1)])[0]
    for a, b in zip(rings[0], rings[0][1:] + rings[0][:1]):
        surface.face((origin, a, b))
    for first, second in zip(rings, rings[1:]):
        surface.bridge(first, second)
    return surface.object("Studio_Seamless_Cyclorama", studio, (material,))


def configure_studio(scene, studio, handheld, brush_head, charging_dock):
    scene.render.engine = 'CYCLES'
    scene.cycles.device = 'CPU'
    scene.cycles.samples = 64
    scene.cycles.adaptive_threshold = 0.018
    scene.cycles.use_denoising = True
    scene.cycles.denoiser = 'OPENIMAGEDENOISE'
    scene.cycles.max_bounces = 10
    scene.cycles.transmission_bounces = 8
    scene.render.resolution_x, scene.render.resolution_y = 1280, 960
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = 'PNG'
    scene.render.image_settings.color_mode = 'RGB'
    scene.view_settings.view_transform = 'AgX'
    scene.view_settings.look = 'AgX - Medium High Contrast'
    scene.view_settings.exposure = -0.38
    scene.unit_settings.system = 'METRIC'
    scene.unit_settings.length_unit = 'MILLIMETERS'
    scene.unit_settings.scale_length = 1
    floor_mat = bpy.data.objects["Studio_Floor"].data.materials[0]
    edit_material(floor_mat, **{"Base Color": (0.26, 0.225, 0.188, 1), "Roughness": 0.89})
    remove_objects("Studio_Floor")
    floor = cyclorama(studio, floor_mat)
    bg = next(n for n in scene.world.node_tree.nodes if n.type == 'BACKGROUND')
    bg.inputs["Color"].default_value = (0.76, 0.79, 0.83, 1)
    bg.inputs["Strength"].default_value = 0.34
    setups = [
        ("Key_Softbox", (0.24, 0.32, 0.45), (0.01, 0.021, 0.095), 21, (0.34, 0.32),
         (1, 0.97, 0.92)),
        ("Fill_Softbox", (-0.42, 0.11, 0.39), (0.0, 0.065, 0.115), 10, (0.37, 0.24),
         (0.92, 0.96, 1)),
        ("Rim_Light", (-0.24, -0.33, 0.37), (0.0, -0.005, 0.10), 15, (0.38, 0.24),
         (1, 0.96, 0.89)),
    ]
    for name, location, target, energy, size, color in setups:
        light = bpy.data.objects[name]
        light.location = location
        light.rotation_euler = (Vector(target) - light.location).to_track_quat('-Z', 'Y').to_euler()
        light.data.energy = energy
        light.data.size, light.data.size_y = size
        light.data.color = color
    bpy.context.view_layer.update()
    machine = evaluated_points([handheld, brush_head])
    base = evaluated_points([charging_dock])
    for name, direction, focal, fill, show_dock in VIEWS:
        frame_camera(scene, bpy.data.objects[f"Cam_{name}"], direction, focal, fill,
                     machine + base if show_dock else machine)
    scene.camera = bpy.data.objects["Cam_01_hero_34"]
    charging_dock.hide_render = False
    scene.render.filepath = "//renders/01_hero_34.png"
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type == 'VIEW_3D':
                view = area.spaces.active
                view.region_3d.view_perspective = 'CAMERA'
                view.shading.color_type = 'MATERIAL'
                view.overlay.show_overlays = False
    floor.hide_set(True)


def check_dimensions(handheld, brush_head, charging_dock):
    for label, cols, expected, tolerance in [
        ("Main unit", [handheld], (64, 188, 168), 0.12),
        ("With brush", [handheld, brush_head], (78, 238, 168), 1.25),
        ("Dock", [charging_dock], (110, 110, 22), 0.12),
    ]:
        measured = [(b-a) / MM for a, b in bound(evaluated_points(cols))]
        print(label, "W × L × H, mm", [round(n, 3) for n in measured])
        assert all(abs(a-b) <= tolerance for a, b in zip(measured, expected)), (label, measured)


def build():
    bpy.ops.wm.open_mainfile(filepath=str(SOURCE))
    handheld = bpy.data.collections["PurrCalm_Handheld"]
    brush_head = bpy.data.collections["PurrCalm_BrushHead"]
    charging_dock = bpy.data.collections["PurrCalm_Dock"]
    studio = bpy.data.collections["Studio_Setup"]
    mats = materials()
    # Open the original scene and retain the named collection structure, lights,
    # cameras, world, material identities, and the original dust-cup bulkhead.
    remove_objects(*(o.name for o in handheld.objects if o.name != "DustCup_Inner_Bulkhead"),
                   *(o.name for o in brush_head.objects), *(o.name for o in charging_dock.objects))
    body = main_housing(handheld, mats)
    exhaust(handheld, mats)
    dust_cup(handheld, mats)
    handle_controls(body, handheld, mats)
    brush(brush_head, mats)
    dock(charging_dock, mats)
    scene = bpy.context.scene
    configure_studio(scene, studio, handheld, brush_head, charging_dock)
    check_dimensions(handheld, brush_head, charging_dock)
    bpy.data.orphans_purge(do_recursive=True)
    bpy.context.preferences.filepaths.save_version = 0
    bpy.ops.wm.save_as_mainfile(filepath=str(BLEND))


def render(preview):
    scene = bpy.context.scene
    output = ROOT / ("preview" if preview else "renders")
    output.mkdir(exist_ok=True)
    charging_dock = bpy.data.collections["PurrCalm_Dock"]
    backdrop = bpy.data.objects["Studio_Seamless_Cyclorama"]
    if preview:
        scene.render.resolution_percentage = 53
        scene.cycles.samples = 14
    for name, _, _, _, show_dock in VIEWS:
        scene.camera = bpy.data.objects[f"Cam_{name}"]
        charging_dock.hide_render = not show_dock
        # A level orthographic side camera otherwise sees underneath the stage.
        backdrop.location.z = -0.035 if scene.camera.data.type == 'ORTHO' else 0
        scene.render.filepath = str(output / f"{name}.png")
        bpy.ops.render.render(write_still=True)


def main():
    args = argparse.ArgumentParser(description=__doc__)
    mode = args.add_mutually_exclusive_group()
    mode.add_argument("--preview", action="store_true")
    mode.add_argument("--build-only", action="store_true")
    mode.add_argument("--render-only", action="store_true")
    options = args.parse_args(sys.argv[sys.argv.index("--")+1:] if "--" in sys.argv else [])
    if options.render_only:
        bpy.ops.wm.open_mainfile(filepath=str(BLEND))
    else:
        build()
    if not options.build_only:
        render(options.preview)


if __name__ == "__main__":
    main()
