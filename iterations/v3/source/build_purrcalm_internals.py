"""PurrCalm production-intent portfolio model. Coordinates are in mm.

Blender 4.5:
  blender --background --python build_purrcalm_internals.py
  blender --background --python build_purrcalm_internals.py -- --render-only
"""

import argparse
import importlib.util
import math
from pathlib import Path
import random
import sys

import bmesh
import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Matrix, Vector

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "purrcalm_exterior.blend"
BLEND = ROOT / "purrcalm_full_internals.blend"
OUTPUT = ROOT / "renders_internals"
MM = 0.001
TAU = math.tau
Z = 136
WALL = 2.2

sys.dont_write_bytecode = True
spec = importlib.util.spec_from_file_location("purrcalm_exterior", ROOT / "build_purrcalm_v2.py")
ext = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ext)

COLLECTION_NAMES = {
    "shell": "PurrCalm_Exterior_Housing",
    "motor": "PurrCalm_Internals_MotorAirflow",
    "filter": "PurrCalm_Internals_Filter",
    "electronics": "PurrCalm_Internals_Electronics",
    "mechanism": "PurrCalm_Internals_Mechanism",
    "structure": "PurrCalm_Internals_HousingStructure",
}
M = {}
GROUPS = {}
PART_COLLECTIONS = {}
VARIANTS = {}


def collection(root, name):
    col = bpy.data.collections.new(name)
    root.children.link(col)
    return col


def group(key, label, kind):
    col = PART_COLLECTIONS[kind]
    parent = bpy.data.objects.new(label, None)
    col.objects.link(parent)
    parent.empty_display_size = 0.001
    parent["Assembly group"] = key
    GROUPS[key] = parent
    return parent


def attach(obj, parent):
    if parent is None:
        return obj
    pose = obj.matrix_world.copy()
    col = parent.users_collection[0]
    if col not in obj.users_collection:
        col.objects.link(obj)
    for source in list(obj.users_collection):
        if source != col:
            source.objects.unlink(obj)
    obj.parent = parent
    obj.matrix_world = pose
    return obj


def cutaway_variant(obj, variant):
    VARIANTS[obj.name] = variant


def material(name, hex_srgb, metallic=0, roughness=0.4, **principled_inputs):
    def to_linear(s):
        return s / 12.92 if s <= 0.04045 else ((s + 0.055) / 1.055) ** 2.4

    value = hex_srgb.lstrip("#")
    rgba = tuple(to_linear(int(value[i:i+2], 16) / 255) for i in (0, 2, 4)) + (1.0,)
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    mat.diffuse_color = rgba
    shader = next(n for n in mat.node_tree.nodes if n.type == 'BSDF_PRINCIPLED')
    for key, value in {"Base Color": rgba, "Metallic": metallic, "Roughness": roughness,
                       **principled_inputs}.items():
        shader.inputs[key].default_value = value
    return mat


def setup_materials():
    names = {
        "shell": "CMF_Oatmeal_PC_ABS", "grip": "CMF_WarmGrey_TPE",
        "cup": "CMF_SmokedAmber_PCTG", "orange": "CMF_Caramel_Orange_ABS",
        "metal": "CMF_Champagne_Aluminum", "dark": "CMF_Dark_Acoustic",
        "steel": "CMF_Stainless_Steel", "led": "CMF_LED_WarmWhite",
        "brass": "CMF_Brass_Contacts", "plate": "CMF_EjectPlate_WarmGrey",
        "frost": "CMF_PCTG_MicroFrost_Grip_Band",
    }
    M.update({key: bpy.data.materials[name] for key, name in names.items()})
    M.update(abs=material("ABS | structural warm grey", "777572", roughness=0.48),
             silicone=material("Silicone | Shore A 40, slate", "5E8292", roughness=0.58),
             nickel=material("Nickel | satin stamped strip", "D8DCE0", 0.83, 0.28),
             copper=material("Copper | winding and contacts", "BD7150", 0.77, 0.30),
             gold=material("Gold | ENIG and contact plating", "DDB977", 0.77, 0.23),
             black=material("Carbon black | filled polymer", "282D32", roughness=0.47),
             section=material("Section edge | warm mineral", "C39F83", roughness=0.49))
    refine_surface_materials()


def refine_surface_materials():
    shell, cup = M["shell"], M["cup"]
    nt = shell.node_tree
    shader = next(n for n in nt.nodes if n.type == 'BSDF_PRINCIPLED')
    for node in tuple(nt.nodes):
        if node.type in {'TEX_COORD','TEX_NOISE','BUMP'}:
            nt.nodes.remove(node)
    coords = nt.nodes.new('ShaderNodeTexCoord')
    grain = nt.nodes.new('ShaderNodeTexNoise')
    grain.label = "VDI 24 · fine isotropic molded grain"
    grain.inputs['Scale'].default_value = 6750
    grain.inputs['Detail'].default_value = 3.1
    grain.inputs['Roughness'].default_value = 0.67
    nt.links.new(coords.outputs['Object'],grain.inputs['Vector'])
    bump = nt.nodes.new('ShaderNodeBump')
    bump.inputs['Strength'].default_value = 0.23
    bump.inputs['Distance'].default_value = 0.018*MM
    nt.links.new(grain.outputs['Fac'],bump.inputs['Height'])
    nt.links.new(bump.outputs['Normal'],shader.inputs['Normal'])
    rough = nt.nodes.new('ShaderNodeMapRange')
    rough.inputs['To Min'].default_value = 0.36
    rough.inputs['To Max'].default_value = 0.46
    nt.links.new(grain.outputs['Fac'],rough.inputs['Value'])
    nt.links.new(rough.outputs['Result'],shader.inputs['Roughness'])

    nt = cup.node_tree
    shader = next(n for n in nt.nodes if n.type == 'BSDF_PRINCIPLED')
    shader.inputs['Coat Weight'].default_value = 0.018
    shader.inputs['IOR'].default_value = 1.53
    coords = nt.nodes.new('ShaderNodeTexCoord')
    xyz = nt.nodes.new('ShaderNodeSeparateXYZ')
    nt.links.new(coords.outputs['Object'],xyz.inputs[0])

    def ramp(label, signal, left, right, minimum=0.0, maximum=1.0):
        node = nt.nodes.new('ShaderNodeMapRange')
        node.label = label
        node.interpolation_type = 'SMOOTHSTEP'
        node.inputs['From Min'].default_value = left
        node.inputs['From Max'].default_value = right
        node.inputs['To Min'].default_value = minimum
        node.inputs['To Max'].default_value = maximum
        nt.links.new(signal,node.inputs['Value'])
        return node.outputs['Result']

    def multiply(a,b):
        node = nt.nodes.new('ShaderNodeMath')
        node.operation = 'MULTIPLY'
        nt.links.new(a,node.inputs[0])
        nt.links.new(b,node.inputs[1])
        return node.outputs[0]

    start = ramp("Frost band leading edge",xyz.outputs['Y'],0.0204,0.0208)
    end = ramp("Frost band trailing edge",xyz.outputs['Y'],0.0264,0.0268,1,0)
    center = nt.nodes.new('ShaderNodeCombineXYZ')
    center.inputs['Z'].default_value = Z*MM
    nt.links.new(xyz.outputs['Y'],center.inputs['Y'])
    radial = nt.nodes.new('ShaderNodeVectorMath')
    radial.operation = 'DISTANCE'
    nt.links.new(center.outputs[0], radial.inputs[0])
    nt.links.new(coords.outputs['Object'],radial.inputs[1])
    outer = ramp("Frost on the exterior face only",radial.outputs['Value'],0.0299,0.03065)
    band = multiply(multiply(start,end),outer)
    grain = nt.nodes.new('ShaderNodeTexNoise')
    grain.label = "PCTG · micro-etched grip"
    grain.inputs['Scale'].default_value = 9000
    grain.inputs['Detail'].default_value = 2.5
    nt.links.new(coords.outputs['Object'],grain.inputs['Vector'])
    density = ramp("Frost scatter variation",grain.outputs['Fac'],0.18,0.82,0.202,0.251)
    mix = nt.nodes.new('ShaderNodeMix')
    mix.data_type = 'FLOAT'
    mix.inputs[2].default_value = 0.084
    nt.links.new(band,mix.inputs[0])
    nt.links.new(density,mix.inputs[3])
    nt.links.new(mix.outputs[0],shader.inputs['Roughness'])
    bump = nt.nodes.new('ShaderNodeBump')
    bump.inputs['Distance'].default_value = 0.016*MM
    nt.links.new(band,bump.inputs['Strength'])
    nt.links.new(grain.outputs['Fac'],bump.inputs['Height'])
    nt.links.new(bump.outputs['Normal'],shader.inputs['Normal'])
    dust = bpy.data.objects["DustCup_PCTG_2_2mm"]
    dust.data.materials[1] = cup
    dust["Outer microfrost band (mm along Y)"] = "20.4–26.8, graded edges"


def mesh(name, verts_mm, faces, mat, parent, smooth=False):
    data = bpy.data.meshes.new(name)
    data.from_pydata([Vector(p) * MM for p in verts_mm], [], faces)
    data.update()
    bm = bmesh.new()
    bm.from_mesh(data)
    bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
    for face in bm.faces:
        face.smooth = smooth
    bm.to_mesh(data)
    bm.free()
    if mat:
        data.materials.append(mat)
    obj = bpy.data.objects.new(name, data)
    col = parent.users_collection[0] if parent else bpy.context.scene.collection
    col.objects.link(obj)
    obj.parent = parent
    return obj


def edge_finish(obj, width):
    if width:
        bevel = obj.modifiers.new("Tool edge radii", 'BEVEL')
        bevel.width = width * MM
        bevel.segments = 3
        bevel.limit_method = 'ANGLE'
        bevel.harden_normals = True
        normals = obj.modifiers.new("Face-weighted normals", 'WEIGHTED_NORMAL')
        normals.keep_sharp = True
    return obj


def box(name, center, dims, mat, parent, bevel=0, transform=None):
    points = [Vector(center) + Vector((x*dims[0]/2, y*dims[1]/2, z*dims[2]/2))
              for x, y, z in [(-1,-1,-1),(1,-1,-1),(1,1,-1),(-1,1,-1),
                              (-1,-1,1),(1,-1,1),(1,1,1),(-1,1,1)]]
    if transform is not None:
        points = [(transform(p) if callable(transform) else transform @ p) for p in points]
    faces = [(3,2,1,0),(4,5,6,7),(0,1,5,4),(1,2,6,5),(2,3,7,6),(3,0,4,7)]
    return edge_finish(mesh(name, points, faces, mat, parent), bevel)


def lathe(name, origin, axis, profile, mat, parent, closed=False, segments=96, arc=None):
    sweep = arc is not None
    angles = ext.steps(*arc, segments) if sweep else ext.steps(0, TAU, segments)[:-1]
    surface = ext.Surface()
    basis = Vector(axis).to_track_quat('Z', 'X')
    origin = Vector(origin)
    rings = [surface.ring(origin + basis @ Vector((r*math.cos(a), r*math.sin(a), d))
                          for a in angles) for d, r in profile]
    if sweep:
        for first, second in zip(rings, rings[1:] + ([rings[0]] if closed else [])):
            for i in range(len(angles)-1):
                surface.face((first[i], first[i+1], second[i+1], second[i]))
        if closed:
            surface.face([ring[0] for ring in rings], smooth=False)
            surface.face([ring[-1] for ring in reversed(rings)], smooth=False)
    else:
        for first, second in zip(rings, rings[1:]):
            surface.bridge(first, second)
        if closed:
            surface.bridge(rings[-1], rings[0])
        else:
            surface.face(rings[0], smooth=False)
            surface.face(rings[-1], smooth=False)
    col = parent.users_collection[0] if parent else bpy.context.scene.collection
    return attach(surface.object(name, col, (mat,) if mat else ()), parent)


def cyl(name, center, axis, radius, depth, mat, parent, bevel=0, segments=64):
    obj = lathe(name, center, axis, [(-depth/2, radius), (depth/2, radius)], mat, parent,
                segments=segments)
    return edge_finish(obj, bevel)


def tube(name, points_mm, radius_mm, mat, parent, sides=10):
    points = [Vector(p) for p in points_mm]
    surface = ext.Surface()
    rows = []
    normal = None
    for i, point in enumerate(points):
        tangent = (points[min(i+1, len(points)-1)] - points[max(i-1, 0)]).normalized()
        if normal is None or abs(tangent.dot(normal)) > 0.999:
            normal = tangent.cross(Vector((0, 0, 1) if abs(tangent.z) < 0.8 else (1, 0, 0)))
        normal = (normal - tangent * tangent.dot(normal)).normalized()
        binormal = tangent.cross(normal)
        rows.append(surface.ring(point + radius_mm * (math.cos(a)*normal + math.sin(a)*binormal)
                                 for a in ext.steps(0, TAU, sides)[:-1]))
    for a, b in zip(rows, rows[1:]):
        surface.bridge(a, b)
    surface.face(rows[0], smooth=False)
    surface.face(rows[-1], smooth=False)
    return attach(surface.object(name, parent.users_collection[0], (mat,)), parent)


def boolean(obj, cutter, operation, name, transfer=False):
    modifier = obj.modifiers.new(name, 'BOOLEAN')
    modifier.operation = operation
    modifier.solver = 'EXACT'
    modifier.object = cutter
    if transfer:
        modifier.material_mode = 'TRANSFER'
    ext.apply_modifier(obj, modifier)
    return obj


def difference(obj, cutter, name="Pocket"):
    return boolean(obj, cutter, 'DIFFERENCE', name)


def intersect(obj, cutter, name="Section", transfer=False):
    return boolean(obj, cutter, 'INTERSECT', name, transfer)


def remove(*objects):
    for obj in objects:
        bpy.data.objects.remove(obj, do_unlink=True)


def duplicate(obj, name, parent=None):
    copy = obj.copy()
    copy.data = obj.data.copy()
    copy.name = name
    obj.users_collection[0].objects.link(copy)
    return attach(copy, parent)


def housing_core():
    """Tool surface following the v2 barrel, neck and elliptical handle loft."""
    surface = ext.Surface()
    ys = [-76., -73.] + ext.steps(-58, 6.8, 33) + [10.8, 12.1, 13.3]
    i0, i1 = 2, len(ys)-4
    angles = [math.radians(-150) + TAU * i / 96 for i in range(96)]
    radii = [ext.housing_radius(min(10.8, max(-72.7,y))) - WALL for y in ys]
    rings = [surface.ring(ext.barrel_point(y, a, r) for a in angles)
             for y, r in zip(ys, radii)]
    for i in range(len(rings)-1):
        for j in range(96):
            if i0 <= i < i1 and j < 32:
                continue
            k = (j+1) % 96
            surface.face((rings[i][j], rings[i][k], rings[i+1][k], rings[i+1][j]))
    surface.face(rings[0], smooth=False)
    surface.face(rings[-1], smooth=False)
    patch = ([(i0,j) for j in range(32)] + [(i,32) for i in range(i0,i1)]
             + [(i1,j) for j in range(32,0,-1)] + [(i,0) for i in range(i1,i0,-1)])
    previous = [rings[i][j] for i,j in patch]
    rim = [Vector(surface.points[i]) for i in previous]
    yc = ext.handle_center(106)

    def lower_surface(p):
        r = ext.housing_radius(p.y) - WALL
        return Vector((p.x, p.y, Z - math.sqrt(r*r-p.x*p.x)))

    def handle(z, a):
        return ext.handle_point(z, a, -WALL)

    phis = [math.atan2((p.y-yc)/25.3, p.x/22.3) for p in rim]
    upper = [lower_surface(Vector((22.3*math.cos(a), yc+25.3*math.sin(a), 0))) for a in phis]
    for t in ext.steps(0, 1, 10)[1:]:
        band = surface.ring(lower_surface(a.lerp(b, t)) for a,b in zip(rim,upper))
        surface.bridge(previous, band)
        previous = band
    neck_z = 97.4
    neck = [handle(neck_z, a) for a in phis]
    near_handle = [p+(handle(neck_z+0.01,a)-p)*780 for p,a in zip(neck,phis)]
    near_barrel = []
    for p,a in zip(upper,phis):
        tangent = (lower_surface(p + Vector((0.01*math.cos(a), 0.01*math.sin(a), 0)))-p).normalized()
        near_barrel.append(p - 7.8*tangent)
    for t in ext.steps(0, 1, 20)[1:]:
        s = 1-t
        band = surface.ring(s**3*a+3*s*s*t*b+3*s*t*t*c+t**3*d
                            for a,b,c,d in zip(upper,near_barrel,near_handle,neck))
        surface.bridge(previous, band)
        previous = band
    for z in ext.steps(neck_z, WALL, 86)[1:]:
        band = surface.ring(handle(z,a) for a in phis)
        surface.bridge(previous, band)
        previous = band
    surface.face(previous, smooth=False)
    return surface.object("Housing core tool", bpy.context.scene.collection, ())


def negative_section(obj, suffix=" | sectional face", split_x=0.03):
    variant = duplicate(obj, obj.name + suffix)
    cage = box("Section tooling", (-100+split_x, 0, 100), (200, 620, 400), M["section"], None)
    intersect(variant, cage, "Longitudinal half section", transfer=True)
    remove(cage)
    if len(variant.data.polygons):
        cutaway_variant(obj, variant)
    else:
        remove(variant)


def port_cutters():
    y0 = ext.handle_center(0)
    normal = Vector((0, -math.cos(ext.HANDLE_TILT), math.sin(ext.HANDLE_TILT)))
    cutters = [box("USB-C port cutter", (0, y0+6.4, 1.30), (9.5, 3.5, 4.2), None, None, 0.95)]
    for z, r in [(88,4.74), (78.8,0.80), (74.6,0.80), (70.4,0.80)]:
        c = ext.handle_point(z, -math.pi/2, 0.12) - 2.45 * normal
        cutters.append(cyl("Control through bore", c, normal, r, 4.0, None, None))
    for x in (-4.8,4.8):
        cutters.append(cyl("Recessed charging contact bore", (x,y0-3,1.3), (0,0,1),
                           1.16, 3.5, None, None, segments=32))
    return cutters


def build_housing():
    left = group("housing_left", "01 | PC+ABS left clamshell", "shell")
    right = group("housing_right", "02 | PC+ABS right clamshell", "shell")
    front = group("front_trim", "03 | Front bayonet and champagne trim", "shell")
    cup = group("cup", "04 | PCTG dust cup · smoked amber", "shell")
    rear = group("tail_cover", "05 | 360 degree exhaust and tail cap", "shell")
    controls = group("controls", "06 | Power switch and indicator lenses", "shell")
    base = bpy.data.objects["Housing_Barrel_And_Handle"]
    core = housing_core()
    difference(base, core, "2.2 mm connected barrel and grip cavity")
    remove(core)
    cutters = port_cutters()
    for cutter in cutters:
        difference(base, cutter, "Through " + cutter.name)
    remove(*cutters)
    for parent, side in ((left,-1),(right,1)):
        new = duplicate(base, parent.name[5:], parent)
        blade = box("Mold parting plane", (side*100.06,0,100), (200,600,400), M["section"], None)
        intersect(new, blade, "Split left/right at center plane", transfer=True)
        remove(blade)
        new["Nominal wall thickness (mm)"] = WALL
    remove(base)
    for name, parent in [
        ("Barrel_Champagne_Ring",front), ("DustCup_Release_Button",front),
        ("DustCup_PCTG_2_2mm",cup), ("Barrel_Rear_End_Inlay",rear),
        ("Barrel_Rear_Acoustic_Cap",rear),
    ]:
        obj = attach(bpy.data.objects[name], parent)
        if name != "DustCup_Release_Button":
            negative_section(obj)
    for obj in list(bpy.data.collections["PurrCalm_Handheld"].objects):
        if obj.name.startswith(("Control_", "Handle_Recessed_Charge_Contact_")):
            attach(obj,controls)
    remove(*(bpy.data.objects[name] for name in (
        "Barrel_Exhaust_360_Recessed", "Barrel_Exhaust_Shadow_Seals",
        "DustCup_Inner_Bulkhead", "DustCup_Inner_Cyclone",
        "DustCup_Filter_Mesh_Collars", "DustCup_Woven_Steel_Filter")))
    vent = build_vent(rear)
    negative_section(vent)
    build_fasteners()


def build_vent(parent):
    """120 individually bevelled through-holes, with 20 degree outlet inclination."""
    surface = ext.Surface()
    pt = lambda y,a,d=0: ext.barrel_point(y,a,30.33 + 0.26*(y+87)/13.4-d)
    pitch = TAU / 40
    n = 6

    def full(y, phase, depth):
        return surface.ring(pt(y, phase+TAU*i/(40*n), depth) for i in range(40*n))

    for depth in (0, 2.20):
        previous = full(-86.55,0,depth)
        for cy, phase in [(-83.65,0),(-80.25,pitch/2),(-76.85,0)]:
            y0,y1 = cy-1.43,cy+1.43
            surface.bridge(previous, full(y0,phase,depth))
            for i in range(40):
                a0,a1 = phase+i*pitch,phase+(i+1)*pitch
                ac = (a0+a1)/2
                perimeter = ([(y0,a) for a in ext.steps(a0,a1,n)[:-1]]
                             + [(y,a1) for y in ext.steps(y0,y1,n)[:-1]]
                             + [(y1,a) for a in ext.steps(a1,a0,n)[:-1]]
                             + [(y,a0) for y in ext.steps(y1,y0,n)[:-1]])
                phis = [math.atan2(y-cy,(a-ac)*30.4) for y,a in perimeter]
                outer = surface.ring(pt(y,a,depth) for y,a in perimeter)

                def hole(r,d):
                    return surface.ring(pt(cy+0.33*d+r*math.sin(p), ac+r*math.cos(p)/30.4,d)
                                        for p in phis)

                if depth == 0:
                    for r,d in [(1.04,0),(0.9,0.07),(0.77,0.28),(0.70,2.05),(0.79,2.2)]:
                        inner = hole(r,d)
                        surface.bridge(outer,inner,int(d>=0.28))
                        outer = inner
                else:
                    surface.bridge(outer,hole(0.79,depth))
            previous = full(y1,phase,depth)
        surface.bridge(previous,full(-73.92,0,depth))
    for y in (-86.55,-73.92):
        surface.bridge(full(y,0,0),full(y,0,2.20))
    obj = attach(surface.object("Tail vent ring | 120 inclined open bores",
                                parent.users_collection[0], (M["shell"],M["dark"])),parent)
    obj["Through-hole count"] = 120
    obj["Wall thickness (mm)"] = WALL
    return obj


def build_fasteners():
    """Counterpart pilots, blind tapped sleeves, and 1.2 mm molded gussets."""
    positions = [(-71.15,163.0,8.1), (-71.15,109.35,7.8), (8.3,161.6,9.5),
                 (7.8,111.1,9.8)]
    for side, label in ((-1,"left"), (1,"right")):
        parent = group("boss_" + label, f"Clamshell {label} | ribs and screw bosses", "structure")
        shell_mat = M["shell"]
        for i,(y,z,reach) in enumerate(positions,1):
            stem = [(0,2.15),(0.30,2.35),(reach,2.45),(reach,1.30),(0,1.16)]
            lathe(f"Blind screw boss {label} {i}", (side*0.15,y,z),(side,0,0),stem,
                  shell_mat,parent,True,48)
            for j,dy in enumerate((-1,1),1):
                radial = math.copysign(1,z-Z)
                outer = ext.housing_radius(max(-72.7,y)) - 0.95
                z_wall = Z + radial*math.sqrt(outer**2-reach**2)
                pts = [(side*5,y+dy*1.6-0.6,z),(side*reach,y+dy*1.6-0.6,z),
                       (side*reach,y+dy*1.6-0.6,z_wall),(side*5,y+dy*1.6+0.6,z),
                       (side*reach,y+dy*1.6+0.6,z),(side*reach,y+dy*1.6+0.6,z_wall)]
                rib = mesh(f"Boss gusset {label} {i}.{j}",pts,
                           [(2,1,0),(3,4,5),(0,1,4,3),(1,2,5,4),(2,0,3,5)],shell_mat,parent)
                rib["Root thickness (mm)"] = 1.2
    for z in (86,96):
        y = ext.handle_center(z) + 12.7
        parent = GROUPS["boss_left"]
        lathe(f"Grip positioning boss Z{z}", (-6,y,z), (-1,0,0),
              [(0,2.25),(0.35,2.6),(4,2.8),(4,1.05),(0,1.05)], M["shell"],parent,True,40)
    fasteners = group("screws","Hidden M2.2 assembly screws","structure")
    for i,(y,z,_) in enumerate(positions,1):
        screw = lathe(f"Hidden screw {i} | flange and shank",(1.2,y,z),(-1,0,0),
                      [(0,2.2),(0.18,2.35),(0.68,2.35),(0.92,1.12),(6.4,1.1),
                       (7.1,0.58)],M["nickel"],fasteners,segments=48)
        for j in range(2):
            slot = box("Cross-slot tooling",(1.26,y,z),
                       (0.85,2.55 if j else 0.40,0.40 if j else 2.55),None,None)
            difference(screw,slot,"Recessed Phillips socket")
            remove(slot)


def build_filter_bulkhead():
    """Seal the dust cup's dirty annulus at the clean-side cartridge outlet."""
    carrier = group("bulkhead","Front clean-air bulkhead and dust cup seal","filter")
    axis, origin = (0,1,0),(0,0,Z)
    plate = lathe("Clean outlet bulkhead | stepped ABS annulus",origin,axis,[
        (13.1,15.75),(13.1,27.9),(13.45,28.11),(14.7,28.28),(15.16,28.46),
        (16.20,28.46),(16.36,27.88),(17.48,27.88),(17.62,28.46),(18.60,28.46),
        (18.84,28.19),(18.84,24.25),(18.39,24.14),(17.0,24.14),(16.94,13.96),
        (16.58,14.08),(16.34,14.25),
    ], M["abs"], carrier, closed=True)
    rim = lathe("Dust cup radial seal | captive elastomer",origin,axis,[
        (16.36,27.90),(16.36,28.27),(16.55,28.62),(16.77,28.77),
        (17.12,28.77),(17.34,28.63),(17.48,28.37),(17.48,27.90),
    ], M["silicone"], carrier, closed=True)
    plate["Section sleeves"] = "Bulkhead web"
    rim["Section sleeves"] = "Bulkhead seal"


VIEW_NAMES = ("01_cutaway_side", "02_exploded_iso", "03_pcb_motor_closeup")
EXPLODE_MM = {
    "housing_left": (-79,-14,31), "housing_right": (91,39,-26),
    "boss_left": (-79,-14,31), "boss_right": (91,39,-26), "screws": (116,48,2),
    "front_trim": (0,13,0), "bulkhead": (0,22,0), "controls": (94,41,-26),
    "tail_cover": (0,-140,0), "acoustic": (0,-107,0),
    "mount_rear": (0,-82,0), "motor": (0,-55,0), "motor_carrier": (-6,-35,-42),
    "mount_front": (0,-30,0), "impeller": (0,-10,0),
    "hepa": (0,29,0), "screen": (0,79,0), "cyclone": (0,106,0),
    "cup": (-44,61,53), "lid": (0,124,0),
    "cell_grip": (12,-34,-38), "cell_barrel": (-4,-37,-62),
    "pcb": (30,-95,-30), "bms": (3,-84,-64), "charge": (5,-35,-58),
    "wiring": (4,-19,-28), "cell_carrier": (-30,7,-30),
    "brush_adapter": (0,139,0), "brush_duct": (0,151,52),
    "brush_shell": (0,163,14), "brush_paddle": (0,142,52),
    "brush_springs": (0,183,-4.5), "brush_back": (0,202,-8.5),
    "brush_plate": (0,221,-12.5), "brush_pins": (0,233,-15),
}


def notes(scene):
    scene["Design source"] = "PurrCalm v2 exterior and detailed design, sections 2, 3, 5 and 7"
    scene["Datum"] = "Front +Y. Barrel center X0 / Z136 mm. Grip axis tilted 20° from Z."
    scene["Packaging decision"] = ("Two full-size Ø21 × 70 mm cells. One follows the grip, "
                                  "the second is in the lower rear barrel. BLDC axis +10.3 mm.")
    scene["Electrical model"] = "Mechanical component envelopes and wire routing for P5 presentation."
    scene["Dust cup envelope"] = ("V2 outer envelope Ø62 × 72 mm. A 57.6 mm ID cylinder of "
                                  "that length encloses at most ~188 mL before filter displacement.")


def copy_groups(scene, mode):
    source_map = {}
    target_col = {}
    for kind, name in COLLECTION_NAMES.items():
        target_col[kind] = collection(scene.collection, name)
    for key, parent in GROUPS.items():
        kind = next(k for k,c in PART_COLLECTIONS.items() if parent in c.objects.values())
        if mode == "cutaway" and key in {"housing_right","boss_right"}:
            continue
        if mode == "closeup" and key not in {
            "motor","impeller","pcb","cell_grip","cell_barrel","bms","mount_front","mount_rear"
        }:
            continue
        col = target_col[kind]
        target = parent.copy()
        target.name = f"{parent.name} | {mode}"
        col.objects.link(target)
        source_map[key] = target
        for obj in parent.children:
            if obj in VARIANTS.values():
                continue
            source = VARIANTS.get(obj.name,obj) if mode == "cutaway" else obj
            if mode == "cutaway" and source.get("Hide in cutaway", False):
                continue
            clone = source.copy()
            clone.name = f"{obj.name} | {mode}"
            col.objects.link(clone)
            clone.parent = target
            clone.matrix_basis = source.matrix_basis.copy()
        if mode == "exploded":
            target.location = Vector(EXPLODE_MM.get(key,(0,0,0)))*MM
    if mode == "closeup":
        place_closeup(scene,source_map)
    return source_map


def group_center(parent):
    pts = [p.matrix_local @ Vector(co) for p in parent.children if p.type in {'MESH','CURVE','FONT'}
           for co in p.bound_box]
    return Vector([(min(p[i] for p in pts)+max(p[i] for p in pts))/2 for i in range(3)])


def align_frames(src_axis, src_up, dst_axis, dst_up):
    def basis(axis, up):
        a = Vector(axis).normalized()
        u = (Vector(up)-a*a.dot(Vector(up))).normalized()
        return Matrix((a,u,a.cross(u))).transposed()
    return (basis(dst_axis,dst_up) @ basis(src_axis,src_up).transposed()).to_4x4()


def lowest_mesh_point(parents):
    dg = bpy.context.evaluated_depsgraph_get()
    return min((obj.matrix_world @ vertex.co).z
               for parent in parents for original in parent.children if original.type == 'MESH'
               for obj in [original.evaluated_get(dg)] for vertex in obj.data.vertices)


def place_closeup(scene, groups):
    """Lay out the original assemblies on a bench in readable, physically supported poses."""
    scene.view_layers[0].update()
    motor_axis = Vector((0.73,-0.68,0)).normalized()
    up = Vector((0,0,1))
    motor_yaw = math.atan2(motor_axis.y,motor_axis.x)-math.pi/2
    motor_rotation = (Matrix.Rotation(motor_yaw,4,'Z')
                      @ Matrix.Rotation(math.radians(-30),4,'Y'))
    drive_center = Vector((-49,23,0))
    drive_pose = (Matrix.Translation(drive_center*MM) @ motor_rotation
                  @ Matrix.Translation(Vector((0,48,-146.3))*MM))
    drive_keys = ("motor","mount_front","mount_rear")
    for key in drive_keys:
        groups[key].matrix_world = drive_pose
    scene.view_layers[0].update()
    drive_height = -lowest_mesh_point([groups[k] for k in drive_keys])
    drive_pose.translation.z += drive_height
    for key in drive_keys:
        groups[key].matrix_world = drive_pose
    rotor_offset = 8.0
    groups["impeller"].matrix_world = Matrix.Translation(motor_axis*rotor_offset*MM) @ drive_pose

    tilt = ext.HANDLE_TILT
    grip_axis = Vector((0,math.sin(tilt),math.cos(tilt)))
    grip_front = Vector((0,grip_axis.z,-grip_axis.y))
    grip_origin = Vector((0,ext.handle_center(0),0))
    grip_cell = grip_origin + 2*grip_front + ((45+2*grip_axis.y)/grip_axis.z)*grip_axis
    cell_dir = Vector((math.cos(math.radians(11)),math.sin(math.radians(11)),0))
    cross = up.cross(cell_dir)
    cell_bank = Vector((48,9,12.8))
    for key, src, src_axis, side in [
        ("cell_grip",grip_cell,grip_axis,-1),
        ("cell_barrel",Vector((0,-33,118.45)),(0,-1,0),1),
    ]:
        center = cell_bank + side*12.6*cross
        rotation = align_frames(src_axis,(1,-0.1,0.12),cell_dir,(0,-0.24,1))
        groups[key].matrix_world = (Matrix.Translation(center*MM) @ rotation
                                    @ Matrix.Translation(-src*MM))

    for key, position in [("pcb",(-44,-31,0)),("bms",(-22,-34,0))]:
        board = groups[key]
        pose = (Matrix.Translation(Vector(position)*MM)
                @ align_frames(grip_axis,-grip_front,(0.23,0.974,0),up)
                @ Matrix.Translation(-group_center(board)))
        board.matrix_world = pose
        scene.view_layers[0].update()
        pose.translation.z += 0.035*MM-lowest_mesh_point([board])
        board.matrix_world = pose

    fixture_col = collection(scene.collection,"Macro | tabletop cradles")
    supports = bpy.data.objects.new("Workbench supports",None)
    fixture_col.objects.link(supports)
    rubber = material("Bench cradle | warm graphite TPU","575551",roughness=0.73)
    for index, station in enumerate((-23,23),1):
        anchor = cell_bank + station*cell_dir
        ground = Vector((anchor.x,anchor.y,0))

        def rail_pose(v):
            return ground + cell_dir*v.x + cross*v.y + up*v.z

        rail = box(f"Cell nest {index} | twin cylindrical saddles",(0,0,2.9),
                   (8.8,54.2,5.8),rubber,supports,0.72,rail_pose)
        for side in (-1,1):
            cutter = cyl("Cell saddle former",anchor+side*12.6*cross,
                         cell_dir,10.505,12.6,None,None,segments=72)
            difference(rail,cutter,"Roll-proof Ø21 cell seat")
            remove(cutter)
        edge_finish(rail,0.15)
    # The open impeller is deliberately withdrawn from the endbell, but still rests
    # on the bench through a small support at its peripheral shroud.
    anchor = drive_center + (48 - 20.0 + rotor_offset) * motor_axis
    lateral = up.cross(motor_axis)

    def support_pose(p):
        return anchor + motor_axis*p.x + lateral*p.y + up*p.z

    stand = box("Impeller | soft assembly rest",(0,0,1.55),
                (2.3,12.5,3.1),rubber,supports,0.46,support_pose)
    cutter = cyl("Impeller support former",anchor+drive_height/MM*up,
                 motor_axis,14.30,5.0,None,None,segments=64)
    difference(stand,cutter,"Radiused shroud seat")
    remove(cutter)
    scene.view_layers[0].update()
    for key in ("motor","mount_front","mount_rear","impeller","pcb","bms","cell_grip","cell_barrel"):
        print(f"BENCH {key} low point (mm) {lowest_mesh_point([groups[key]])/MM:.3f}")


def airflow_guides(scene):
    """Taper the paths in position and opacity so they sit behind the hardware detail."""
    main = collection(scene.collection,"P5 airflow | translucent streamlines")
    root = bpy.data.objects.new("Air paths | intake, clean duct and diffuse exhaust",None)
    main.objects.link(root)
    cool = material("Air ribbon | clean side","7EBDD2")
    warm = material("Air ribbon | intake","D79A70")
    for mat in (cool,warm):
        nt = mat.node_tree
        nt.nodes.clear()
        out = nt.nodes.new('ShaderNodeOutputMaterial')
        transparent = nt.nodes.new('ShaderNodeBsdfTransparent')
        glow = nt.nodes.new('ShaderNodeEmission')
        glow.inputs['Color'].default_value = mat.diffuse_color
        glow.inputs['Strength'].default_value = 1.18
        mix = nt.nodes.new('ShaderNodeMixShader')
        attr = nt.nodes.new('ShaderNodeAttribute')
        attr.attribute_name = "RibbonOpacity"
        nt.links.new(attr.outputs['Fac'],mix.inputs[0])
        nt.links.new(transparent.outputs[0],mix.inputs[1])
        nt.links.new(glow.outputs[0],mix.inputs[2])
        nt.links.new(mix.outputs[0],out.inputs['Surface'])

    def ribbon(name, anchors, width, mat):
        a,b,c,d = map(Vector,anchors)
        verts, opacity, faces = [], [], []
        observer = Vector((1,-0.23,0.15))
        columns = (-1,-0.68,0,0.68,1)
        for i in range(41):
            t = i/40
            s = 1-t
            center = a*s**3+3*b*t*s**2+3*c*t*t*s+d*t**3
            along = (b-a)*s*s + 2*(c-b)*s*t + (d-c)*t*t
            lateral = along.cross(observer).normalized()
            span = width*(0.10+0.90*math.sin(math.pi*t)**0.68)*(1.10-0.38*t)
            fade = min(1.0,t*7,(1-t)*8)
            for u in columns:
                verts.append(center+span*u*lateral)
                opacity.append(max(0,fade)*(1-abs(u)**1.6)*0.55)
            if i:
                j = len(verts)-10
                faces.extend((j+k,j+k+1,j+k+6,j+k+5) for k in range(4))
        obj = mesh(name,verts,faces,mat,root,smooth=True)
        attr = obj.data.attributes.new("RibbonOpacity",'FLOAT','POINT')
        attr.data.foreach_set('value',opacity)
        obj.visible_shadow = False
        obj.visible_diffuse = False
        obj.visible_glossy = False

    ribbon("Intake | brushing zone to tangential inlet",
           [(17,101,148),(17,95,147),(17,89,144),(17,78,142)],0.69,warm)
    ribbon("Clean air | sealed outlet into impeller",
           [(17,16,145),(16,8,144),(15,1,148),(14,-17,148)],0.78,cool)
    ribbon("Clean air | companion streamline",
           [(15,14,143),(15,6,142),(15,-1,146),(14,-14,146.7)],0.35,cool)
    ribbon("Exhaust | upper turn inside acoustic annulus",
           [(10,-79,152),(11,-82,152),(14,-85,155),(18,-86,157)],0.52,cool)


def panel_studio(scene, config, mode="assembled"):
    direction, fill, size = config
    col = collection(scene.collection, "P5 studio and camera")
    scene.render.engine = 'CYCLES'
    scene.cycles.device = 'CPU'
    scene.cycles.samples = 128
    scene.cycles.adaptive_min_samples = 96
    scene.cycles.adaptive_threshold = 0.010
    scene.cycles.use_denoising = True
    scene.cycles.denoiser = 'OPENIMAGEDENOISE'
    scene.cycles.max_bounces = 10
    scene.cycles.transmission_bounces = 8
    scene.render.resolution_x, scene.render.resolution_y = size
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = 'PNG'
    scene.render.image_settings.color_mode = 'RGB'
    scene.render.image_settings.color_depth = '16'
    scene.render.image_settings.compression = 28
    scene.view_settings.view_transform = 'AgX'
    scene.view_settings.look = 'AgX - Medium High Contrast'
    scene.view_settings.exposure = -0.40 if mode == "closeup" else -0.49
    scene.unit_settings.system = 'METRIC'
    scene.unit_settings.length_unit = 'MILLIMETERS'
    world = bpy.data.worlds.new(scene.name + " | studio")
    scene.world = world
    world.use_nodes = True
    bg = next(n for n in world.node_tree.nodes if n.type == 'BACKGROUND')
    bg.inputs['Color'].default_value = (0.78,0.84,0.93,1)
    bg.inputs['Strength'].default_value = 0.20 if mode == "closeup" else 0.27
    camera_data = bpy.data.cameras.new(scene.name + " | camera")
    camera = bpy.data.objects.new("Portfolio camera",camera_data)
    col.objects.link(camera)
    scene.camera = camera
    scene.view_layers[0].update()
    points = [obj.matrix_world @ Vector(p) for obj in scene.objects
              if obj.type in {'MESH','CURVE','FONT'} and not obj.hide_render
              and obj.visible_get(view_layer=scene.view_layers[0])
              for p in obj.bound_box]
    if mode == "closeup":
        ext.frame_camera(scene,camera,direction,70,fill,points)
        target = Vector((0,0,0.012))
        camera_data.dof.use_dof = True
        camera_data.dof.focus_distance = (camera.location-Vector((-0.014,-0.007,0.009))).dot(
            camera.rotation_euler.to_matrix() @ Vector((0,0,1)))
        camera_data.dof.aperture_fstop = 16.0
        camera_data.dof.aperture_blades = 9
        tabletop(col)
        lights = [
            ("Key | feathered scrim",(-0.10,-0.097,0.151),6.5,(0.20,0.17),(1,0.96,0.90)),
            ("Fill | board component detail",(0.103,-0.08,0.084),1.65,(0.15,0.19),(0.91,0.96,1)),
            ("Rim | copper and steel",(0.028,0.105,0.104),5.4,(0.185,0.041),(1,0.93,0.83)),
            ("Flagged end-cap strip",(0.094,-0.052,0.071),0.62,(0.04,0.095),(1,0.93,0.85)),
        ]
    else:
        scale_camera(scene,camera,Vector(direction),points,fill)
        target = camera.location - Vector(direction).normalized()*0.68
        backdrop(col,camera,target)
        lights = [
            ("Key | warm rectangular scrim",(0.20,-0.18,0.30),13.6,(0.29,0.28),(1,0.96,0.90)),
            ("Fill | wires and boards",(0.34,0.11,0.065),4.1,(0.21,0.28),(0.91,0.95,1)),
            ("Rim | PCTG and perforated steel",(-0.24,0.147,0.26),16.8,(0.12,0.29),(1,0.95,0.86)),
            ("Front soft strip",(0.09,0.30,0.20),5.1,(0.095,0.28),(0.97,0.99,1)),
        ]
    for label,offset,power,size_xy,tint in lights:
        data = bpy.data.lights.new(label,'AREA')
        data.shape = 'RECTANGLE'
        data.energy = power
        data.size, data.size_y = size_xy
        data.color = tint
        light = bpy.data.objects.new(label,data)
        col.objects.link(light)
        light.location = target+Vector(offset)
        light.rotation_euler = (target-light.location).to_track_quat('-Z','Y').to_euler()
        light.hide_set(True, view_layer=scene.view_layers[0])
    scene.render.filepath = "//renders_internals/" + scene.name[:len(VIEW_NAMES[0])] + ".png"


def scale_camera(scene, camera, direction, points, fill):
    direction.normalize()
    orientation = (-direction).to_track_quat('-Z','Y')
    camera.rotation_euler = orientation.to_euler()
    right = orientation @ Vector((1,0,0))
    up = orientation @ Vector((0,1,0))
    bounds = ext.bound([Vector((p.dot(right),p.dot(up),p.dot(direction))) for p in points])
    (x0,x1),(y0,y1),(z0,z1) = bounds
    camera.location = right*(x0+x1)/2 + up*(y0+y1)/2 + direction*((z0+z1)/2+0.68)
    camera.data.type = 'ORTHO'
    aspect = scene.render.resolution_x / scene.render.resolution_y
    camera.data.ortho_scale = max((x1-x0)/fill[0], (y1-y0)*aspect/fill[1])
    camera.data.clip_start = 0.001
    camera.data.clip_end = 10


def backdrop(col, camera, target):
    data = bpy.data.meshes.new("Seamless orthographic studio gradient")
    half = camera.data.ortho_scale*0.53
    data.from_pydata([(-half,-half,0),(half,-half,0),(half,half,0),(-half,half,0)],[],[(0,1,2,3)])
    obj = bpy.data.objects.new("Warm-gray studio gradient",data)
    col.objects.link(obj)
    obj.location = target + camera.rotation_euler.to_matrix() @ Vector((0,0,-0.43))
    obj.rotation_euler = camera.rotation_euler
    mat = bpy.data.materials.new("Studio | warm gray feathered paper")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    em = nt.nodes.new("ShaderNodeEmission")
    coordinates = nt.nodes.new('ShaderNodeTexCoord')
    distance = nt.nodes.new('ShaderNodeVectorMath')
    distance.operation = 'DISTANCE'
    distance.inputs[1].default_value = (0.41,0.63,0)
    nt.links.new(coordinates.outputs['Generated'],distance.inputs[0])
    ramp = nt.nodes.new('ShaderNodeValToRGB')
    ramp.color_ramp.interpolation = 'EASE'
    ramp.color_ramp.elements[0].position = 0.06
    ramp.color_ramp.elements[0].color = (1.38,1.26,1.12,1)
    ramp.color_ramp.elements[1].position = 0.83
    ramp.color_ramp.elements[1].color = (0.69,0.64,0.59,1)
    nt.links.new(distance.outputs['Value'],ramp.inputs['Fac'])
    nt.links.new(ramp.outputs['Color'],em.inputs['Color'])
    nt.links.new(em.outputs['Emission'],out.inputs['Surface'])
    data.materials.append(mat)
    obj.visible_diffuse = False
    obj.visible_glossy = False
    obj.visible_transmission = False
    obj.visible_shadow = False
    obj.hide_set(True, view_layer=next(s.view_layers[0] for s in bpy.data.scenes
                                      if obj.name in s.objects))


def tabletop(col):
    mat = material("Studio | warm mineral worktop","88837E",roughness=0.72,
                   **{"Specular IOR Level": 0.27})
    ext.surface_texture(mat,6500,0.17,0.022)
    nt = mat.node_tree
    shader = next(n for n in nt.nodes if n.type == 'BSDF_PRINCIPLED')
    noise = nt.nodes.new('ShaderNodeTexNoise')
    coord = nt.nodes.new('ShaderNodeTexCoord')
    noise.inputs['Scale'].default_value = 1420
    noise.inputs['Detail'].default_value = 3.3
    nt.links.new(coord.outputs['Object'],noise.inputs['Vector'])
    ramp = nt.nodes.new('ShaderNodeValToRGB')
    base = mat.diffuse_color
    ramp.color_ramp.elements[0].color = tuple(x*0.96 for x in base[:3])+(1,)
    ramp.color_ramp.elements[1].color = tuple(x*1.035 for x in base[:3])+(1,)
    nt.links.new(noise.outputs['Fac'],ramp.inputs['Fac'])
    nt.links.new(ramp.outputs['Color'],shader.inputs['Base Color'])
    data = bpy.data.meshes.new("Warm mineral tabletop")
    size = 0.75
    data.from_pydata([(-size,-size,0),(size,-size,0),(size,size,0),(-size,size,0)],[],[(0,1,2,3)])
    obj = bpy.data.objects.new("Matte tabletop | real contact shadows",data)
    col.objects.link(obj)
    obj.location.z = -0.00002
    data.materials.append(mat)


def configure_views(assembled):
    settings = [
        ("cutaway",(1,-0.23,0.15),(0.90,0.88),(2400,1620)),
        ("exploded",(1,-0.35,0.48),(0.9,0.87),(3000,1820)),
        ("closeup",(0.15,-0.91,1.20),(0.89,0.84),(2600,1680)),
    ]
    scenes = []
    for filename,(mode,*config) in zip(VIEW_NAMES,settings):
        scene = bpy.data.scenes.new(filename)
        bpy.context.window.scene = scene
        notes(scene)
        scene["Presentation pose"] = {
            "cutaway": "Assembled positions and longitudinal section through enclosure and ducts",
            "exploded": "Translated components, arranged by assembly axis",
            "closeup": "Bench presentation with seated isolators, supported cells and open impeller",
        }[mode]
        copy_groups(scene,mode)
        if mode == "cutaway":
            airflow_guides(scene)
        panel_studio(scene,config,mode)
        scene.render.filepath = f"//renders_internals/{filename}.png"
        scenes.append(scene)
    bpy.context.window.scene = assembled
    for variant in VARIANTS.values():
        remove(variant)
    panel_studio(assembled,((1,0.33,0.30),(0.86,0.83),(2000,1500)))
    assembled.render.filepath = "//renders_internals/assembled.png"
    bpy.context.window.scene = scenes[0]
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type == 'VIEW_3D':
                view = area.spaces.active
                view.region_3d.view_perspective = 'CAMERA'
                view.shading.color_type = 'MATERIAL'
                view.overlay.show_overlays = False
    return scenes


def physical_check(assembled):
    """Replay critical clearances, report shell mesh validity and part envelopes."""
    layer = assembled.view_layers[0]
    layer.update()
    for name in ("PC+ABS left clamshell","PC+ABS right clamshell",
                 "Tail vent ring | 120 inclined open bores"):
        obj = bpy.data.objects[name]
        bm = bmesh.new()
        bm.from_mesh(obj.data)
        non_manifold = sum(not edge.is_manifold for edge in bm.edges)
        volume = bm.calc_volume()
        bm.free()
        print(f"FIT {name} | faces {len(obj.data.polygons)} | non-manifold {non_manifold} | mm³ {volume/MM**3:.1f}")
        assert non_manifold == 0 and volume > 0, name
    r0 = ext.housing_radius(-68) - WALL
    print("FIT lower cell / bare barrel radial clearance", round(r0 - (136-118.45+10.5),2), "mm")
    print("FIT lower cell / motor case radial clearance", round(146.3-118.45-14.5-10.5,2), "mm")
    print("FIT 2 x 21700 center distance / grip width conflict", 42-36, "mm before wall")
    handheld_keys = {"housing_left","housing_right","front_trim","cup","tail_cover","controls","lid"}
    brush_keys = {k for k in GROUPS if k.startswith("brush_")}
    def envelope(keys):
        coords = [obj.matrix_world @ Vector(p) for k in sorted(keys)
                  for obj in GROUPS[k].children if obj.type == 'MESH' and obj not in VARIANTS.values()
                  for p in obj.bound_box]
        return [(hi-lo)/MM for lo,hi in ext.bound(coords)]
    handheld = envelope(handheld_keys)
    with_brush = envelope(handheld_keys | brush_keys)
    assert all(abs(a-b)<0.20 for a,b in zip(handheld,(64,188,168))), handheld
    assert all(abs(a-b)<1.25 for a,b in zip(with_brush,(78,238,168))), with_brush
    print("FIT assembled envelopes W × L × H (mm)", [round(v,2) for v in handheld],
          [round(v,2) for v in with_brush])


def build():
    bpy.ops.wm.open_mainfile(filepath=str(SOURCE))
    scene = bpy.context.scene
    scene.name = "00_assembled"
    notes(scene)
    setup_materials()
    for kind,name in COLLECTION_NAMES.items():
        PART_COLLECTIONS[kind] = collection(scene.collection,name)
    for name in ("Studio_Setup","PurrCalm_Dock"):
        col = bpy.data.collections[name]
        col.hide_render = True
        col.hide_viewport = True
    print("BUILD clamshell and production details",flush=True)
    build_housing()
    print("BUILD motor and filter",flush=True)
    build_airflow()
    build_filter_bulkhead()
    collar = attach(bpy.data.objects["DustCup_Front_QuickLock_Collar"], GROUPS["lid"])
    difference(collar, bpy.data.objects["DustCup_PCTG_2_2mm"], "Contour front collar to PCTG seat")
    negative_section(collar)
    print("BUILD electronics",flush=True)
    build_electronics()
    print("BUILD brush",flush=True)
    build_brush_mechanism()
    for obj in tuple(scene.objects):
        sleeve = obj.get("Section sleeves")
        if sleeve:
            negative_section(obj,split_x=-2.2 if sleeve.startswith("Screen") else 1.0)
    bpy.context.view_layer.update()
    physical_check(scene)
    configure_views(scene)
    bpy.context.preferences.filepaths.save_version = 0
    bpy.ops.wm.save_as_mainfile(filepath=str(BLEND))


def choose_device(scene):
    prefs = bpy.context.preferences.addons['cycles'].preferences
    for backend in ('OPTIX','CUDA'):
        try:
            prefs.compute_device_type = backend
            prefs.refresh_devices()
            devices = [d for d in prefs.devices if d.type == backend]
            if devices:
                for device in prefs.devices:
                    device.use = device in devices
                scene.cycles.device = 'GPU'
                return
        except (TypeError,RuntimeError,ValueError):
            pass
    scene.cycles.device = 'CPU'


def render(preview=False, selected=None):
    folder = OUTPUT / "_preview" if preview else OUTPUT
    folder.mkdir(parents=True,exist_ok=True)
    for name in selected or VIEW_NAMES:
        scene = bpy.data.scenes[name]
        bpy.context.window.scene = scene
        choose_device(scene)
        if preview:
            scene.render.resolution_percentage = 43
            scene.cycles.samples = 20
            scene.cycles.adaptive_threshold = 0.03
        scene.render.filepath = str(folder / f"{name}.png")
        print("RENDER", name, scene.cycles.device, flush=True)
        bpy.ops.render.render(write_still=True)


def airflow_round_loft(name, rows, mat, parent, *, count=96, start=0.0, sweep=TAU):
    """Closed thin-wall loft on a displaced Y-oriented centerline."""
    full = math.isclose(sweep, TAU)
    ring_count = count if full else count + 1
    angles = [start + sweep * i / count for i in range(ring_count)]
    contours = ([(y, z, outer) for y, z, outer, inner in rows]
                + [(y, z, inner) for y, z, outer, inner in reversed(rows)])
    verts = [(r * math.cos(a), y, z + r * math.sin(a))
             for y, z, r in contours for a in angles]
    faces = []
    for j in range(len(contours)):
        first, second = j * ring_count, ((j + 1) % len(contours)) * ring_count
        for i in range(count):
            k = (i + 1) % ring_count
            faces.append((first + i, second + i, second + k, first + k))
    if not full:
        faces.extend((tuple(j * ring_count for j in reversed(range(len(contours)))),
                      tuple(j * ring_count + count for j in range(len(contours)))))
    return mesh(name, verts, faces, mat, parent, smooth=True)


def airflow_mark(name, words, at, size, mat, parent):
    font = bpy.data.curves.new(name, 'FONT')
    font.body = words
    font.size = size * MM
    font.space_line = 1.12
    font.resolution_u = 5
    font.materials.append(mat)
    obj = bpy.data.objects.new(name, font)
    parent.users_collection[0].objects.link(obj)
    attach(obj, parent)
    obj.location = Vector(at) * MM
    obj.rotation_euler = Matrix(((0, 0, 1), (1, 0, 0), (0, 1, 0))).to_euler()
    return obj


def airflow_foam_material():
    foam = material("Acoustic PU | open-cell charcoal", "252522", roughness=0.87)
    nodes = foam.node_tree.nodes
    links = foam.node_tree.links
    coord = nodes.new('ShaderNodeTexCoord')
    pores = nodes.new('ShaderNodeTexVoronoi')
    pores.feature = 'DISTANCE_TO_EDGE'
    pores.inputs['Scale'].default_value = 1670.0
    links.new(coord.outputs['Object'], pores.inputs['Vector'])
    cells = nodes.new('ShaderNodeValToRGB')
    cells.color_ramp.elements[0].position = 0.022
    cells.color_ramp.elements[0].color = (0.057, 0.053, 0.046, 1.0)
    cells.color_ramp.elements[1].position = 0.24
    cells.color_ramp.elements[1].color = (0.006, 0.006, 0.005, 1.0)
    links.new(pores.outputs['Distance'], cells.inputs['Fac'])
    bump = nodes.new('ShaderNodeBump')
    bump.inputs['Strength'].default_value = 0.60
    bump.inputs['Distance'].default_value = 0.00020
    links.new(cells.outputs['Color'], bump.inputs['Height'])
    core = next(node for node in nodes if node.type == 'BSDF_PRINCIPLED')
    links.new(cells.outputs['Color'], core.inputs['Base Color'])
    links.new(bump.outputs['Normal'], core.inputs['Normal'])
    return foam


def airflow_motor():
    front_axis = (0, 1, 0)
    origin = (0, 0, 146.3)
    motor = group("motor", "01 · BLDC motor / Ø29 × 42", "motor")
    rotor = group("impeller", "02 · Centrifugal impeller / eleven curved blades", "motor")
    carrier = group("motor_carrier", "05 · Floating ABS cage and intake transition", "motor")
    alu = material("BLDC | bead-blasted steel can", "9BA9AE", metallic=0.81, roughness=0.31)
    fan = material("Impeller | glass-filled PPS", "4C555A", metallic=0.15, roughness=0.31)
    rotor_hub = material("Impeller | hard anodized hub", "A9B1B0", metallic=0.79, roughness=0.27)
    gasket = M["silicone"]
    mark = material("BLDC | laser index", "303D40", roughness=0.64)

    case = lathe("BLDC · stepped steel can", origin, front_axis, [
        (-69, 13.42), (-68.72, 14.10), (-68.20, 14.47), (-65.55, 14.47),
        (-65.38, 14.34), (-64.89, 14.34), (-64.69, 14.50), (-33.12, 14.50),
        (-32.97, 14.34), (-32.47, 14.34), (-32.34, 14.49), (-27.59, 14.49),
        (-27.10, 14.01), (-27, 13.55), (-27, 12.75), (-69, 12.75),
    ], alu, motor, closed=True)
    case["Nominal diameter mm"] = 29.0
    case["Nominal axial length mm"] = 42.0
    case["Drive"] = "Three-phase brushless DC"

    lathe("BLDC · glass filled rear endbell", origin, front_axis,
          [(-69, 12.73), (-68.60, 12.98), (-67.18, 12.98), (-67.18, 3.05),
           (-69, 3.05)], M["abs"], motor, closed=True)
    lathe("BLDC · bearing endbell", origin, front_axis,
          [(-29.90, 12.95), (-27.75, 12.95), (-27.10, 12.24), (-27.10, 3.18),
           (-29.90, 3.18)], M["metal"], motor, closed=True)
    for suffix, y in (("rear", -68.5), ("front", -27.6)):
        lathe("BLDC · shielded bearing " + suffix, (0, y, 146.3), front_axis,
              [(-0.46, 1.54), (-0.46, 3.17), (-0.25, 3.33), (0.26, 3.33),
               (0.46, 3.16), (0.46, 1.54)], M["steel"], motor, closed=True)
    cyl("BLDC · ground stainless rotor shaft", (0, -43.98, 146.3), front_axis,
        1.49, 50.08, M["steel"], motor, bevel=0.10)

    for i in range(6):
        a = TAU * i / 6.0
        x, z = 10.56 * math.cos(a), 146.3 + 10.56 * math.sin(a)
        cyl(f"BLDC · recessed can crimp {i+1:02}", (x, -27.09, z), front_axis,
            0.82, 0.20, M["black"], motor, bevel=0.04, segments=24)
        cyl(f"BLDC · rivet {i+1:02}", (x, -27.15, z), front_axis,
            0.54, 0.27, M["steel"], motor, bevel=0.08, segments=24)
    box("BLDC · phenolic three-pole terminal card", (0, -69.18, 136.45), (11.4, 0.36, 3.1),
        M["abs"], motor, bevel=0.27)
    for i, (x, z) in enumerate(((4.2, 135.7), (0, 135.2), (-4.2, 135.7))):
        box(f"BLDC · phase {'UVW'[i]} copper land", (x, -69.40, z + 0.35),
            (1.52, 0.12, 1.74), M["copper"], motor, bevel=0.12)
        cyl(f"BLDC · phase {'UVW'[i]} solder bead", (x, -69.68, z), front_axis,
            0.46, 0.62, M["nickel"], motor, bevel=0.17, segments=28)
    airflow_mark("BLDC · laser identification", "BLDC  /  29-42\n03 PHASE", (14.52, -58.7, 146.7),
                 1.65, mark, motor)
    airflow_mark("BLDC · laser keyline", "________________", (14.52, -58.7, 145.9),
                 1.20, mark, motor)

    lathe("Impeller · balanced backplate", origin, front_axis, [
        (-26.88, 2.7), (-26.88, 11.8), (-26.73, 13.70), (-26.44, 14.24),
        (-26.12, 14.32), (-25.67, 14.0), (-25.47, 8.40), (-25.14, 4.16),
        (-25.14, 2.62),
    ], fan, rotor, closed=True)
    lathe("Impeller · keyed metal hub and lock", origin, front_axis,
          [(-26.62, 1.52), (-26.62, 3.12), (-25.55, 3.45), (-24.56, 3.04),
           (-23.70, 2.58), (-23.45, 2.20), (-23.45, 1.52)],
          rotor_hub, rotor, closed=True)
    lathe("Impeller · peripheral shroud", origin, front_axis,
          [(-20.43, 12.70), (-20.43, 14.19), (-20.17, 14.30),
           (-19.70, 14.22), (-19.56, 13.90), (-19.56, 12.70)],
          fan, rotor, closed=True)
    for b in range(11):
        phase = b * TAU / 11.0
        verts = []
        for i in range(17):
            u = i / 16
            r = 4.35 + 9.72 * u
            a = phase + 0.60 * u**1.27
            thick = (0.56 - 0.21 * u) / (2 * r)
            for y, twist, side in [(-25.40 + 0.14 * (1 - u), 0.0, -1),
                                   (-25.40 + 0.14 * (1 - u), 0.0, 1),
                                   (-22.83 + 2.62 * u, 0.12 * (1 - u), 1),
                                   (-22.83 + 2.62 * u, 0.12 * (1 - u), -1)]:
                v = a + twist + thick * side
                verts.append((r * math.cos(v), y, 146.3 + r * math.sin(v)))
        faces = [(3, 2, 1, 0), (64, 65, 66, 67)]
        for j in range(16):
            for k in range(4):
                q = (k + 1) % 4
                faces.append((4*j+k, 4*j+q, 4*j+4+q, 4*j+4+k))
        mesh(f"Impeller · swept vane {b+1:02}", verts, faces, fan, rotor, smooth=True)

    for key, label, y in (("mount_rear", "03 · Shore A 40 / rear isolator", -64.85),
                          ("mount_front", "04 · Shore A 40 / front isolator", -31.75)):
        mount = group(key, label, "motor")
        isolator = lathe(label, (0, y, 146.3), front_axis,
                         [(-2.18, 14.47), (-2.18, 15.42), (-1.75, 16.20),
                          (-1.26, 16.34), (-0.80, 16.32), (-0.38, 15.93),
                          (0.25, 15.93), (0.71, 16.32), (1.21, 16.34),
                          (1.67, 16.18), (2.18, 15.46), (2.18, 14.47)],
                         gasket, mount, closed=True)
        isolator["Silicone hardness Shore A"] = 40
        for slot, phase in enumerate((0.10, 1.17, 2.20, 3.22, 4.24, 5.30)):
            airflow_round_loft(f"ABS cage · suspension shoe {key.removeprefix('mount_')} {slot+1:02}",
                               [(y - 2.29, 146.3, 17.00, 16.35),
                                (y - 1.92, 146.3, 17.10, 16.35),
                                (y + 1.93, 146.3, 17.10, 16.35),
                                (y + 2.29, 146.3, 17.00, 16.35)],
                               M["abs"], carrier, count=12, start=phase, sweep=0.72)
    for i, a in enumerate((0.46, 1.51, 2.55, 3.57, 4.62, 5.66)):
        airflow_round_loft(f"ABS cage · axial bridge {i+1:02}",
                           [(-63.3, 146.3, 17.10, 16.36), (-33.55, 146.3, 17.10, 16.36)],
                           M["abs"], carrier, count=6, start=a - 0.10, sweep=0.20)
    for y in (-64.9, -31.8):
        for x in (-3.0, 3.0):
            box("ABS cage · shelf key", (x, y, 163.60), (2.0, 4.8, 0.98),
                M["abs"], carrier, bevel=0.29)
    loft = airflow_round_loft("Intake duct · eccentric loft to clean air outlet", [
        (-19.33, 146.3, 10.45, 9.33), (-18.84, 146.3, 11.02, 9.93),
        (-16.35, 146.2, 12.85, 11.80), (-10.7, 146.02, 13.42, 12.36),
        (-2.75, 145.4, 13.42, 12.36), (2.70, 144.20, 13.43, 12.40),
        (8.50, 140.5, 13.70, 12.65), (13.80, 137.1, 13.86, 12.82),
        (16.98, 136.0, 13.75, 12.82),
    ], M["abs"], carrier)
    loft["Section sleeves"] = "Intake transition"


def airflow_slotted_bell(parent):
    rows = [(-86.4, 136, 21.65, 20.65), (-85.7, 136, 21.82, 20.85),
            (-83.6, 136, 21.43, 20.43), (-79.5, 137.25, 20.11, 19.12),
            (-75.0, 140.8, 17.70, 16.70), (-73.20, 142.994, 16.226, 15.226),
            (-71.8, 144.7, 15.08, 14.08), (-70.93, 145.197, 14.918, 13.943),
            (-70.35, 145.72, 14.32, 13.40)]
    segments = 120
    hole_y0, hole_y1 = 5, 7
    hole_a0, hole_a1 = 97, 111
    angles = [TAU * i / segments for i in range(segments)]
    rings = [[[(row[rad] * math.cos(a), row[0], row[1] + row[rad]*math.sin(a))
               for a in angles] for row in rows] for rad in (2, 3)]
    verts = [p for skin in rings for ring in skin for p in ring]
    layer = len(rows) * segments
    faces = []
    for j in range(len(rows)-1):
        for i in range(segments):
            k = (i+1) % segments
            if hole_y0 <= j < hole_y1 and hole_a0 <= i < hole_a1:
                continue
            a, b, c, d = (j*segments+i, j*segments+k, (j+1)*segments+k, (j+1)*segments+i)
            faces.extend(((a, b, c, d), (d+layer, c+layer, b+layer, a+layer)))
    for j in (0, hole_y0, hole_y1, len(rows)-1):
        angle_range = range(hole_a0, hole_a1) if j in (hole_y0, hole_y1) else range(segments)
        for i in angle_range:
            a, b = j*segments+i, j*segments+(i+1) % segments
            faces.append((a, b, b+layer, a+layer))
    for i in (hole_a0, hole_a1):
        for j in range(hole_y0, hole_y1):
            a, b = j*segments+i, (j+1)*segments+i
            faces.append((a, b, b+layer, a+layer))
    return mesh("Labyrinth · expansion bell with phase lead feedthrough",
                verts, faces, M["abs"], parent, smooth=True)


def airflow_tail():
    acoustic = group("acoustic", "06 · Tail labyrinth / 18 mm + 4 mm liner", "motor")
    foam = airflow_foam_material()
    diffuser = airflow_slotted_bell(acoustic)
    diffuser["Axial zone (mm)"] = 18.0
    diffuser["Section sleeves"] = "Exhaust expansion bell"
    for i in range(4):
        liner = airflow_round_loft(f"Labyrinth · porous liner sector {i+1}",
                                   [(-86.40, 136, 27.50, 23.50),
                                    (-85.95, 136, 27.68, 23.68),
                                    (-74.43, 136, 27.68, 23.68),
                                    (-74.10, 136, 27.50, 23.50)],
                                   foam, acoustic, count=28,
                                   start=TAU*i/4 + 0.117, sweep=TAU/4 - 0.23)
        liner["Nominal foam thickness (mm)"] = 4.0
        liner["Foam"] = "Open-cell polyurethane"
        liner["Section sleeves"] = "Exhaust liner"
    for i in range(6):
        a = TAU * i / 6 + 0.08
        airflow_round_loft(f"Labyrinth · molded return vane {i+1}",
                           [(-85.6, 136, 23.50, 21.91), (-83.0, 136, 23.49, 21.53),
                            (-79.8, 136, 23.49, 21.00)], M["abs"], acoustic,
                           count=7, start=a, sweep=0.19)
    # The downstream turn lip leaves an open axial clearance to the bell.
    for i in range(4):
        airflow_round_loft(f"Labyrinth · offset return lip {i+1}",
                           [(-86.72, 136, 23.31, 18.55), (-86.56, 136, 23.61, 19.43),
                            (-86.46, 136, 23.49, 20.16)], M["abs"], acoustic,
                           count=22, start=TAU*i/4 + 0.04, sweep=TAU/4 - 0.10)


def airflow_pleat_surface(mat, parent):
    # Each pleat has a distinct root, web and crown, with a thickness return at both ends.
    count = 64
    outer = [(0.0, 15.95), (0.16, 16.10), (0.44, 23.43), (0.58, 23.48),
             (0.85, 16.13)]
    inner = [(0.0, 15.67), (0.19, 15.90), (0.47, 23.09), (0.55, 23.14),
             (0.81, 16.00)]
    profile = [(phi, r) for i in range(count) for phase, r in outer
               for phi in (TAU * (i + phase) / count,)]
    lining = [(phi, r) for i in range(count) for phase, r in inner
              for phi in (TAU * (i + phase) / count,)]
    points = []
    rings = [(19.12, profile), (19.55, profile), (52.25, profile), (52.75, profile),
             (52.75, lining), (52.25, lining), (19.55, lining), (19.12, lining)]
    for j, (y, coords) in enumerate(rings):
        for phi, r in coords:
            radius = r - 0.16 if j in (0, 3, 4, 7) else r
            points.append((radius * math.cos(phi), y, 136.0 + radius * math.sin(phi)))
    faces = []
    n = len(profile)
    for j in range(len(rings)):
        off, nxt = n*j, n*((j + 1) % len(rings))
        for i in range(n):
            k = (i + 1) % n
            faces.append((off+i, nxt+i, nxt+k, off+k))
    item = mesh("H11 · 64 rolled paper pleats / sealed thickness", points, faces, mat, parent)
    item["Class"] = "H11"
    item["Pleat count"] = count


def airflow_perforated_band(mat, parent):
    # Eight-face hole walls through a rolled steel web. Adjacent tile edges share vertices.
    columns, rows = 84, 18
    pitch = TAU / columns
    lower, upper = 20.13, 51.91
    height = (upper-lower)/rows
    radius, thickness, hole = 24.61, 0.36, 0.55
    verts, faces, lookup = [], [], {}

    def v(y, a, r):
        key = tuple(round(k, 6) for k in (r*math.cos(a), y, 136 + r*math.sin(a)))
        if key not in lookup:
            lookup[key] = len(verts)
            verts.append(key)
        return lookup[key]

    for j in range(rows):
        y0, y1 = lower + j*height, lower + (j+1)*height
        cy = (y0 + y1)/2
        for i in range(columns):
            a0, a1 = i*pitch, (i+1)*pitch
            ca = (a0+a1)/2
            boundary = [(y0,a0),(y0,ca),(y0,a1),(cy,a1),
                        (y1,a1),(y1,ca),(y1,a0),(cy,a0)]
            angles = [math.atan2(y-cy,(a-ca)*radius) for y,a in boundary]
            rims = []
            for r in (radius, radius-thickness):
                rims.append(([v(y,a,r) for y,a in boundary],
                             [v(cy + hole*math.sin(t), ca + hole*math.cos(t)/radius, r)
                              for t in angles]))
            (outer, openings), (inner, bores) = rims
            for k in range(8):
                l = (k+1) % 8
                faces.extend([(outer[k], outer[l], openings[l], openings[k]),
                              (inner[l], inner[k], bores[k], bores[l]),
                              (openings[k], openings[l], bores[l], bores[k])])
                if (j == 0 and k in (0,1)) or (j == rows-1 and k in (4,5)):
                    faces.append((outer[l], outer[k], inner[k], inner[l]))
    item = mesh("Prefilter · perforated stainless micro-screen / 1512 through-holes",
                verts, faces, mat, parent)
    item["Hole count"] = columns * rows
    item["Nominal hole diameter (mm)"] = 2 * hole
    item["Steel web thickness (mm)"] = thickness
    item["Section sleeves"] = "Screen"


def airflow_tangential_inlet(mat, parent):
    # A gradually curved horn: centered inlet at the lid, tangent outlet in the cup.
    def center(t):
        s = 1 - t
        return (s**3 * Vector((0.0, 82.53, 136.0))
                + 3*s*s*t * Vector((0.0, 78.8, 136.0))
                + 3*s*t*t * Vector((21.3, 78.7, 141.0))
                + t**3 * Vector((19.0, 77.9, 149.4)))

    verts = []
    count, length = 48, 30
    for outside in (True, False):
        for j in range(length+1):
            t = j / length
            p = center(t)
            axis = (center(min(t+0.001, 1))-center(max(t-0.001, 0))).normalized()
            side = axis.cross(Vector((0, 0, 1))).normalized()
            up = axis.cross(side).normalized()
            sx, sz = 9.85-5.63*t, 9.85-6.25*t
            extent_y = math.hypot(side.y * sx, up.y * sz)
            lid_clearance = 82.54 - 0.62 * ext.ease(min(1.0, t / 0.38))
            y_scale = min(1.0, min(lid_clearance-p.y, p.y-73.0) / max(extent_y, 1e-6))
            if not outside:
                sx, sz = sx-0.9, sz-0.9
            for i in range(count):
                a = TAU * i / count
                offset = side * (sx * math.cos(a)) + up * (sz * math.sin(a))
                offset.y *= y_scale
                verts.append(tuple(p + offset))
    faces = []
    start_inner = (length+1)*count
    for start, reverse in ((0, False), (start_inner, True)):
        for j in range(length):
            for k in range(count):
                a, b = start+j*count+k, start+j*count+(k+1) % count
                face = (a, b, b+count, a+count)
                faces.append(tuple(reversed(face)) if reverse else face)
    for j in (0, length):
        for k in range(count):
            a, b = j*count+k, j*count+(k+1) % count
            faces.append((b, a, a+start_inner, b+start_inner) if j == 0 else
                         (a, b, b+start_inner, a+start_inner))
    return mesh("Cyclone · hollow tangential injection horn", verts, faces, mat, parent, smooth=True)


def airflow_filter():
    front_axis = (0, 1, 0)
    center = (0, 0, 136)
    hepa = group("hepa", "07 · Washable H11 / Ø48 × 38 pleated media", "filter")
    screen = group("screen", "08 · Stainless steel micro-perforated sleeve", "filter")
    cyclone = group("cyclone", "09 · Cyclone separation cone and tangential inlet", "filter")
    lid = group("lid", "10 · Dust bin end lid / spring hinge", "filter")
    collars = material("Filter | basalt glass filled ABS", "40494A", roughness=0.46)
    paper = material("H11 | warm mineral microfiber", "EFE6D1", roughness=0.74,
                     **{"Sheen Weight": 0.12})
    ext.surface_texture(paper, 3600, 0.18, 0.045)
    stainless = material("Prefilter | satin stainless steel", "A0A8A8", metallic=0.78,
                         roughness=0.32)
    guide = material("Cyclone | warm engineering polymer", "B07547", metallic=0.13,
                     roughness=0.41)
    seal = M["silicone"]
    airflow_pleat_surface(paper, hepa)
    for label, y in (("rear", 17.0), ("front", 52.55)):
        gasket = lathe(f"H11 · {label} captive double-lip seal", (0, y, 136), front_axis,
                       [(0, 23.51), (0, 23.55), (0.25, 23.91), (0.56, 24.0),
                        (0.93, 23.96), (1.09, 23.70), (1.73, 23.55),
                        (2.03, 23.90), (2.30, 23.99), (2.45, 23.71),
                        (2.45, 23.51)], seal, hepa, closed=True)
        gasket["Nominal outer diameter (mm)"] = 48.0
        lathe(f"H11 · {label} media bonding end cap", (0, y+.18, 136), front_axis,
              [(0, 13.13), (0, 23.45), (0.40, 23.62), (1.84, 23.62),
               (2.01, 23.37), (2.01, 13.13)], collars, hepa, closed=True)
    lathe("H11 · open clean-side inner cage ends", center, front_axis,
          [(19.20, 13.24), (19.20, 14.77), (19.70, 15.10), (20.65, 15.10),
           (20.74, 13.24)], collars, hepa, closed=True)
    lathe("H11 · front clean-side cage ring", center, front_axis,
          [(51.22, 13.24), (51.22, 15.10), (52.37, 15.10), (52.81, 14.77),
           (52.81, 13.24)], collars, hepa, closed=True)
    for i in range(12):
        phase = TAU*i/12
        airflow_round_loft(f"H11 · clean-side support rail {i+1:02}",
                           [(20.68, 136, 15.57, 14.82), (51.30, 136, 15.57, 14.82)],
                           collars, hepa, count=3, start=phase, sweep=0.082)
    airflow_perforated_band(stainless, screen)
    for suffix, y in (("rear", 19.65), ("front", 51.80)):
        ring = lathe("Prefilter · drawn rim " + suffix, (0, y, 136), front_axis,
                     [(0, 24.18), (0, 24.89), (0.22, 25.07), (1.10, 25.07),
                      (1.39, 24.85), (1.39, 24.18)], stainless, screen, closed=True)
        ring["Section sleeves"] = "Screen rim"
    for i in range(3):
        phase = TAU*i/3 + 0.55
        airflow_round_loft(f"Prefilter · indexed bayonet tab {i+1}",
                           [(51.59, 136, 25.65, 25.04), (53.52, 136, 25.65, 25.04)],
                           stainless, screen, count=8, start=phase, sweep=0.255)
    lathe("Cyclone · single tapered separation cone", center, front_axis,
          [(54.92, 18.27), (54.92, 20.20), (55.39, 20.73), (56.45, 20.69),
           (58.60, 18.87), (63.35, 15.15), (67.89, 11.69), (69.84, 10.02),
           (71.10, 8.87), (71.98, 8.56), (72.17, 7.83), (72.04, 7.40),
           (70.92, 7.51), (68.85, 9.24), (63.23, 13.71), (56.85, 18.27)],
          guide, cyclone, closed=True)
    lathe("Cyclone · central cone seat", center, front_axis,
          [(54.90, 19.29), (54.90, 22.02), (55.06, 22.71), (55.47, 22.71),
           (55.69, 22.35), (55.69, 20.68), (55.14, 20.68),
           (55.14, 19.29)], collars, cyclone, closed=True)
    airflow_tangential_inlet(collars, cyclone)
    lathe("End lid · PCTG shoulder face and valve collar", center, front_axis,
          [(82.55, 10.03), (82.55, 21.84), (82.87, 22.69), (83.24, 23.21),
           (83.38, 23.29), (83.38, 10.03)], M["cup"], lid, closed=True)
    lathe("End lid · circumferential elastomer seal", center, front_axis,
          [(82.07, 22.79), (82.07, 23.40), (82.27, 23.77),
           (82.55, 23.92), (82.84, 23.80), (83.12, 23.46), (83.12, 22.79)],
          seal, lid, closed=True)
    lathe("End lid · intake lip seal", center, front_axis,
          [(82.70, 9.93), (82.70, 10.73), (83.48, 10.73), (83.67, 10.35),
           (83.67, 9.93)], seal, lid, closed=True)
    hinge_y, hinge_z = 80.05, 112.90
    for x in (-6.0, 6.0):
        angle = math.radians(44)
        transform = lambda p: Vector((x + p.x, 81.32 + math.cos(angle)*p.y - math.sin(angle)*p.z,
                                      114.76 + math.sin(angle)*p.y + math.cos(angle)*p.z))
        box("End lid · inset hinge lug", (0, 0, 0), (2.34, 3.6, 1.3),
            collars, lid, bevel=0.31, transform=transform)
        lathe("End lid · hinge knuckle", (x, hinge_y, hinge_z), (1, 0, 0),
              [(-1.15, 0.76), (-1.15, 1.75), (-0.91, 1.86),
               (0.91, 1.86), (1.15, 1.75), (1.15, 0.76)],
              collars, lid, closed=True, segments=36)
    cyl("End lid · bright steel hinge pin", (0, hinge_y, hinge_z), (1, 0, 0),
        0.72, 14.9, M["steel"], lid, bevel=0.16)
    helix = []
    for i in range(181):
        t = i / 180
        phi = TAU*5.5*t + 0.35
        helix.append((-2.2 + 4.40*t, hinge_y + 1.55*math.cos(phi),
                      hinge_z + 1.55*math.sin(phi)))
    wire = [(helix[0][0], 82.46, 115.05), *helix, (helix[-1][0], 78.04, 114.52)]
    tube("End lid · wound stainless torsion spring", wire, 0.265, M["steel"], lid, sides=10)
    box("End lid · molded over-center latch", (0, 81.9, 157.30), (7.80, 2.65, 2.25),
        guide, lid, bevel=0.39)
    box("End lid · latch tooth", (0, 80.25, 157.98), (4.20, 1.43, 0.96),
        collars, lid, bevel=0.24)


def build_airflow():
    airflow_motor()
    airflow_tail()
    airflow_filter()


# Electrical and electromechanical packaging. All dimensions in millimetres.
def elec_text(name, body, p, right, up, size, mat, parent, align="LEFT"):
    right, up = Vector(right).normalized(), Vector(up).normalized()
    normal = right.cross(up).normalized()
    data = bpy.data.curves.new(name, "FONT")
    data.body, data.size, data.align_x = body, size * MM, align
    data.align_y = "CENTER"
    data.resolution_u = 3
    data.materials.append(mat)
    obj = bpy.data.objects.new(name, data)
    attach(obj, parent)
    obj.location = Vector(p) * MM
    obj.rotation_euler = Matrix((right, up, normal)).transposed().to_euler()
    return obj


def elec_board(name, outline, n, thickness, transform, mat, parent):
    verts = [transform((x, n + t, s)) for t in (-thickness / 2, thickness / 2)
             for x, s in outline]
    count = len(outline)
    faces = [tuple(range(count - 1, -1, -1)), tuple(range(count, 2 * count))]
    for i in range(count):
        j = (i + 1) % count
        faces.append((i, j, count+j, count+i))
    return mesh(name, verts, faces, mat, parent)


def elec_superellipse(width, height, radius):
    result = []
    for x, y, start in ((1, 1, 0), (-1, 1, 90), (-1, -1, 180), (1, -1, 270)):
        for i in range(6):
            a = math.radians(start + 18 * i)
            result.append((x * (width / 2 - radius) + radius * math.cos(a),
                           y * (height / 2 - radius) + radius * math.sin(a)))
    return result


def elec_usbc_shield(center, material_steel, parent):
    xs, ys = center
    profiles = ((0.15, 9.15, 3.20, 1.47), (0.38, 9.22, 3.26, 1.50),
                (6.65, 9.22, 3.26, 1.50), (6.65, 8.40, 2.48, 1.10),
                (0.38, 8.40, 2.48, 1.10), (0.15, 8.50, 2.58, 1.16))
    verts = [(xs + x, ys + y, z) for z, w, h, r in profiles
             for x, y in elec_superellipse(w, h, r)]
    count = len(verts) // len(profiles)
    faces = []
    for i in range(len(profiles)):
        row, next_row = i * count, ((i+1) % len(profiles)) * count
        for j in range(count):
            k = (j+1) % count
            faces.append((row+j, row+k, next_row+k, next_row+j))
    return mesh("USB-C drawn stainless receptacle shield", verts, faces, material_steel, parent)


def elec_barrel_saddle(y, parent):
    # An open crown clears the axial bridge directly above the cell.
    angles = [math.radians(108 + i*324/72) for i in range(73)]
    profile = [(-2.0, 10.56), (-2.0, 10.91), (2.0, 10.91), (2.0, 10.56)]
    verts = [(r*math.cos(a), y+d, 118.45+r*math.sin(a))
             for d, r in profile for a in angles]
    count = len(angles)
    faces = []
    for row in range(4):
        a, b = row*count, ((row+1) % 4)*count
        for i in range(count-1):
            faces.append((a+i, a+i+1, b+i+1, b+i))
    faces.extend((tuple(i*count for i in range(4)),
                  tuple((i+1)*count-1 for i in reversed(range(4)))))
    return mesh("Barrel carrier · relieved insulating saddle", verts, faces, M["abs"],
                parent, smooth=True)


def elec_cell(label, index, center, axis, wrap, ink, parent):
    ax, p = Vector(axis).normalized(), Vector(center)
    parent["Cell envelope"] = "Ø21 × 70 mm"
    parent["Nominal cell voltage"] = "3.7 V"
    can = [(-34.92, 9.75), (-34.68, 10.23), (-34.27, 10.33),
           (33.31, 10.33), (33.67, 10.21), (33.92, 9.72)]
    lathe(label + " · rolled steel can", p, ax, can, M["nickel"], parent)
    sleeve = [(-34.08, 10.18), (-33.87, 10.45), (-33.47, 10.50),
              (32.80, 10.50), (33.19, 10.42), (33.47, 10.19),
              (33.44, 10.12), (-34.05, 10.12)]
    lathe(label + " · insulating sleeve", p, ax, sleeve, wrap, parent, closed=True)
    cyl(label + " · negative terminal", p - 34.82 * ax, ax,
        7.24, 0.36, M["steel"], parent, bevel=0.10)
    lathe(label + " · positive crimp and insulator", p, ax,
          [(33.84, 4.42), (34.18, 4.42), (34.18, 8.97),
           (33.99, 9.47), (33.84, 9.47)], M["black"], parent, closed=True)
    lathe(label + " · positive raised contact", p, ax,
          [(33.89, 4.45), (34.42, 4.42), (34.51, 3.80),
           (34.90, 3.67), (35.00, 3.41)], M["nickel"], parent)
    radial = Vector((1, -0.10, 0.12))
    radial = (radial - radial.dot(ax) * ax).normalized()
    up = radial.cross(ax)
    side = p + radial * 10.53
    elec_text(label + " · laser mark", "21700", side - ax * 18, ax, up, 4.2, ink, parent)
    elec_text(label + " · voltage and lot", f"3.7 V  /  CELL {index:02d}",
              side + ax * 1, ax, up, 1.85, ink, parent)
    elec_text(label + " · positive polarity", "+", side + ax * 28, ax, up, 3.4, ink, parent)
    elec_text(label + " · negative polarity", "−", side - ax * 27, ax, up, 3.4, ink, parent)
    for sign in (-1, 1):
        foot = p + ax * (sign * 35.12)
        # The rectangular nickel straps are tangent to their cell contact faces.
        u = Vector((1, 0, 0))
        v = ax.cross(u)
        def tab_pose(q, origin=foot, u=u, v=v):
            return origin + u*q[0] + v*q[1] + ax*q[2]
        box(label + " · nickel bus tab " + ("+" if sign == 1 else "−"),
            (1.3, 0, 0), (7.8, 4.5, 0.24), M["nickel"], parent, 0.12, tab_pose)
        for x in (-1.05, 1.05):
            for y in (-0.95, 0.95):
                cyl(label + " · resistance weld", tab_pose((x, y, sign * 0.13)),
                    ax, 0.38, 0.075, M["steel"], parent, bevel=0.032, segments=16)


def build_electronics():
    ax = Vector((0, math.sin(ext.HANDLE_TILT), math.cos(ext.HANDLE_TILT)))
    normal = Vector((0, ax.z, -ax.y))
    origin = Vector((0, ext.handle_center(0), 0))
    x_axis = Vector((1, 0, 0))

    def grip(p):
        x, n, s = p
        return origin + x*x_axis + n*normal + s*ax

    cell_s = (45 + 2*ax.y) / ax.z
    cell_a = grip((0, 2, cell_s))
    cell_b = Vector((0, -33, 118.45))
    rear_axis = Vector((0, -1, 0))
    groups = {
        key: group(key, label, "electronics") for key, label in (
            ("cell_grip", "01 · 21700 / tilted grip cell"),
            ("cell_barrel", "02 · 21700 / lower rear barrel cell"),
            ("cell_carrier", "03 · grip and barrel cell carriers"),
            ("pcb", "04 · main BLDC driver and HMI PCB"),
            ("bms", "05 · 2S battery protection PCB"),
            ("charge", "06 · USB-C and twin spring contacts"),
            ("wiring", "07 · insulated power and phase harnesses"),
        )
    }
    teal = material("PC · sage battery sleeve", "5F8B80", .08, .37)
    plum = material("PC · berry battery sleeve", "74546B", .06, .40)
    ink = material("PC · warm-white legend ink", "DFDAD1", 0, .65)
    pcb_mat = material("PC · deep green solder mask", "143D35", .0, .55, **{"Specular IOR Level": .20})
    bms_mat = material("PC · deep blue solder mask", "183B49", .0, .55, **{"Specular IOR Level": .22})
    epoxy = material("PC · matte semiconductor epoxy", "262929", .06, .49)
    ferrite = material("PC · molded ferrite power choke", "49484D", .12, .68)
    ceramic = material("PC · warm ceramic packages", "AA886A", .03, .45)
    pcb_red = material("PC · red silicone insulation", "AC3A32", 0, .47)
    pcb_blk = material("PC · charcoal silicone insulation", "242B2E", 0, .5)
    pcb_blue = material("PC · petrol-blue silicone insulation", "397789", 0, .47)
    pcb_yellow = material("PC · ochre silicone insulation", "CC9540", 0, .43)
    pcb_ivory = material("PC · ivory silicone insulation", "D6C5A8", 0, .48)
    lightpipe = material("PC · amber-clear PMMA light guide", "F3D19A", 0, .18,
                         **{"Transmission Weight": .56, "IOR": 1.49})

    elec_cell("Grip 21700", 1, cell_a, ax, teal, ink, groups["cell_grip"])
    elec_cell("Barrel 21700", 2, cell_b, rear_axis, plum, ink, groups["cell_barrel"])

    carrier = groups["cell_carrier"]
    for s in (22.5, 75):
        lathe("Grip carrier · split insulating saddle", grip((0, 2, s)), ax,
              [(-2.0, 10.59), (-2.0, 11.35), (2.0, 11.35), (2.0, 10.59)],
              M["abs"], carrier, closed=True, segments=48)
        for x in (-11.50, 11.50):
            box("Grip carrier · lateral snap foot", (x, 1.7, s), (1.55, 4.2, 3.8),
                M["abs"], carrier, 0.25, grip)
    for x in (-11.45, 11.45):
        box("Grip carrier · axial guide", (x, 1.55, 48.75), (1.15, 3.5, 52.1),
            M["abs"], carrier, 0.32, grip)
    for y in (-58.4, -8.5):
        elec_barrel_saddle(y, carrier)
        for x in (-11.87, 11.87):
            box("Barrel carrier · locating foot", (x, y, 118.45), (2.10, 4.0, 3.2),
                M["abs"], carrier, 0.32)
    for x in (-11.35, 11.35):
        box("Barrel carrier · axial guide", (x, -33.45, 118.45), (1.45, 50.0, 3.3),
            M["abs"], carrier, 0.35)

    # The component face is toward the user. The lobed top of the board takes
    # advantage of the wider neck and keeps the small grip section cell-safe.
    main = groups["pcb"]
    outline = [(-4.4, 58.7), (4.4, 58.7), (6, 60.3), (6, 89.7),
               (7.60, 95.4), (7.60, 102.2), (6.6, 104), (-6.6, 104),
               (-7.60, 102.2), (-7.60, 95.4), (-6, 89.7), (-6, 60.3)]
    main_n = -11.72
    main_face = main_n - .58
    elec_board("BLDC driver · contoured 1.16 mm FR-4", outline, main_n, 1.16,
               grip, pcb_mat, main)

    def part(name, x, s, w, length, height, mat, parent=main, face=main_face,
             bevel=0.10):
        return box(name, (x, face - height/2, s), (w, height, length), mat,
                   parent, bevel, grip)

    def pad(name, x, s, radius, parent=main, face=main_face, mat=None):
        return cyl(name, grip((x, face - .045, s)), normal, radius, .09,
                   mat or M["gold"], parent, segments=16)

    def chip(name, x, s, w, length, height, parent=main, face=main_face,
             style=ceramic):
        part(name + " · core", x, s, w*.67, length, height, style, parent, face, .06)
        for dx in (-w*.41, w*.41):
            part(name + " · termination", x + dx, s, w*.18, length*1.015,
                 height*1.015, M["steel"], parent, face, .04)

    def package(name, x, s, w, length, height, pins, parent=main, face=main_face):
        part(name, x, s, w, length, height, epoxy, parent, face)
        for side in (-1, 1):
            for i in range(pins):
                dx = side * (w/2 + .22)
                ds = (i-(pins-1)/2) * length/(pins+1)
                part(name + " · gull-wing", x+dx, s+ds, .58, .20, .13,
                     M["steel"], parent, face, .027)
        elec_text(name + " · top code", name.split()[0], grip((x, face-height-.012, s)),
                  x_axis, ax, .64, ink, parent, "CENTER")
        pad(name + " · orientation dot", x - w*.27, s + length*.32, .20,
            parent, face-height, ink)

    package("U1 BLDC microcontroller", .1, 64.35, 4.25, 4.15, .72, 8)
    for x in (-5.05, 0.00, 5.05):
        package("Q1-3 phase MOSFET", x, 98.4, 2.95, 3.0, .83, 3)
    part("L1 ferrite power inductor", -.1, 92.5, 4.75, 4.65, 1.75, ferrite,
         bevel=.33)
    elec_text("L1 power inductor · value", "2R2", grip((-.1, main_face-1.77, 92.4)),
              x_axis, ax, 1.0, ink, main, "CENTER")
    for i, x in enumerate((-5.0, 5.0), 1):
        cyl(f"C{i} polymer capacitor", grip((x, main_face-.64, 94.35)), normal,
            1.17, 1.28, ferrite, main, bevel=.11, segments=32)
        cyl(f"C{i} exposed aluminum cap", grip((x, main_face-1.27, 94.35)), normal,
            .98, .13, M["nickel"], main, bevel=.03, segments=32)
    for row, s in enumerate((61.85, 66.55, 70.4, 75.45, 80.95, 83.1, 90.45, 96.4)):
        for x in (-4.45, 4.45):
            chip(f"R/C array {row+1:02d}", x, s, 1.55, .75, .43)
    for x in (-6.3, -4.2, -2.1, 2.1, 4.2, 6.3):
        chip("PWM gate resistor", x, 101.15, 1.25, .55, .35, style=epoxy)

    outward = -normal
    switch_target = ext.handle_point(88, -math.pi/2, .12)
    switch_s = (switch_target-origin).dot(ax)
    part("SW1 surface-mount tactile switch · LCP body", 0, switch_s, 5.5, 5.5,
         1.30, epoxy, bevel=.35)
    part("SW1 crimped stainless switch cap", 0, switch_s, 5.0, 4.95, .27,
         M["steel"], face=main_face-1.30, bevel=.18)
    for x in (-3, 3):
        for offset in (-1.65, 1.65):
            part("SW1 solder lug", x, switch_s + offset, 1.35, .71, .22,
                 M["nickel"])
    a = grip((0, main_face-1.55, switch_s))
    b = switch_target - outward * 1.05
    cyl("Power key switching plunger", (a+b)/2, outward, 1.35, (b-a).length,
        M["silicone"], main, bevel=.16, segments=32)
    for i, z in enumerate((78.8, 74.6, 70.4), 1):
        lens_target = ext.handle_point(z, -math.pi/2, .12)
        s = (lens_target-origin).dot(ax)
        chip(f"D{i} warm-white SMD package", 0, s, 2.45, 1.22, .47, style=ink)
        part(f"D{i} phosphor window", 0, s, .86, .68, .10, M["led"],
             face=main_face-.47, bevel=.034)
        a = grip((0, main_face-.59, s))
        b = lens_target - outward*.79
        cyl(f"D{i} aligned PMMA light guide", (a+b)/2, outward, .65,
            (b-a).length, lightpipe, main, bevel=.08, segments=32)

    for side in (-1, 1):
        for i in range(11):
            s = 60.3 + i*3.75
            pad("Ground stitching via · exposed annulus", side*5.5, s, .23)
        for s in (61.15, 91.75):
            pad("Board fastener seat", side*4.18, s, .72)
            cyl("Board fastener · pan head", grip((side*4.18, main_face-.19, s)),
                normal, .43, .27, M["steel"], main, bevel=.05, segments=16)
        for i in range(5):
            s = 66.6 + i*3.0
            tube("Soldermask-covered route",
                 [grip((side*x, main_face-.015, s+d))
                  for x, d in ((2.0, 0), (2.65, 0), (3.1, .46), (5.08, .46))],
                 .067, pcb_mat, main, sides=6)
    part("J1 motor terminal connector · keyed body", 0, 103.05, 6.7, 1.65, 1.55,
         M["abs"], bevel=.18)
    for i, x in enumerate((-2.15, 0, 2.15), 1):
        part(f"J1 contact {i}", x, 103.28, .48, 1.23, .19, M["gold"],
             face=main_face-1.57)
    part("J2 battery terminal · keyed body", -3.12, 59.88, 4.12, 1.75, 1.58,
         M["abs"], bevel=.17)
    for i, (label, x, s) in enumerate((("PC-MAIN", 2.7, 60.4),
                                       ("REV 02", 5.65, 102.77),
                                       ("SW1", -3.3, 90.3),
                                       ("D1", 1.36, 78.2),
                                       ("D2", 1.36, 73.7),
                                       ("D3", 1.36, 69.38)), 1):
        elec_text(f"Main PCB · silkscreen {i}", label, grip((x, main_face-.018, s)),
                  x_axis, ax, .67, ink, main, "CENTER")
    # A few backside parts put real structure on the cell-facing side.
    for i, s in enumerate((92.2, 95.5, 98.5), 1):
        box(f"BLDC driver back · sense IC {i}", (1.3, main_n+.91, s), (2.7, .61, 2.05),
            epoxy, main, .10, grip)
        for x in (-.32, 2.92):
            box("BLDC driver back · sense IC termination", (x, main_n+.68, s),
                (.58, .19, 1.55), M["nickel"], main, .06, grip)

    bms = groups["bms"]
    bms_n, bms_face = -11.40, -11.88
    elec_board("BMS · routed 2S protection FR-4",
               [(-4.7, 31.1), (4.7, 31.1), (5.75, 32.15), (5.75, 55.8),
                (4.7, 56.9), (-4.7, 56.9), (-5.75, 55.8), (-5.75, 32.15)],
               bms_n, .96, grip, bms_mat, bms)
    package("U2 protection supervisor", .1, 47.4, 3.65, 3.48, .68, 5, bms, bms_face)
    for s in (39.9, 43.9, 52.0):
        package("Q4-6 load MOSFET", .1, s, 3.3, 2.7, .73, 3, bms, bms_face)
    for x in (-4, 4):
        for s in (37.2, 39.7, 42.7, 46.0, 49.2, 52.5):
            chip("BMS surface-mount passives", x, s, 1.7, .81, .43, bms, bms_face)
    for i, dx in enumerate((-3.5, 0, 3.5), 1):
        part(f"BMS node {i} · solder tab", dx, 54.9, 1.7, 2.1, .20,
             M["gold"], bms, bms_face, .12)
    elec_text("BMS · silkscreen", "2S BMS", grip((0, bms_face-.02, 34.02)),
              x_axis, ax, 1.22, ink, bms, "CENTER")

    charge = groups["charge"]
    foot_y = origin.y
    board_z = 7.28
    outline = ((-8.0, -8.65), (8.0, -8.65), (9.25, -7.4),
               (9.25, 8.8), (8.0, 10.05), (-8.0, 10.05),
               (-9.25, 8.8), (-9.25, -7.4))
    elec_board("Charging PCB · USB and pogo breakout FR-4", outline, board_z, .95,
               lambda p: (p[0], foot_y + p[2], p[1]), pcb_mat, charge)
    elec_usbc_shield((0, foot_y + 6.4), M["steel"], charge)
    box("USB-C · molded rear insert", (0, foot_y + 6.4, 6.30), (8.10, 2.30, .78),
        epoxy, charge, .25)
    box("USB-C · central tongue", (0, foot_y + 6.4, 4.00), (6.85, .68, 4.12),
        epoxy, charge, .19)
    for y in (-.37, .37):
        for i in range(12):
            x = (i - 5.5)*.48
            box("USB-C · gold tongue pad", (x, foot_y + 6.4+y, 3.87),
                (.22, .047, 3.15), M["gold"], charge, .016)
    for x in (-4.7, 4.7):
        for dy in (-.78, .78):
            box("USB-C · shell mounting tab", (x, foot_y + 6.4 + dy, 6.78),
                (.84, .66, .37), M["nickel"], charge, .10)

    for x in (-4.8, 4.8):
        position = Vector((x, foot_y - 3, 0))
        axis = Vector((0, 0, 1))
        lathe("Dock contact · brass plunger", position, axis,
              [(.67, .79), (.85, 1.10), (1.33, 1.13), (1.5, .66), (4.2, .66)],
              M["brass"], charge, segments=40)
        lathe("Dock contact · spring bore cartridge", position, axis,
              [(2.31, 1.04), (2.31, 1.26), (2.55, 1.37),
               (6.55, 1.37), (6.97, 1.14), (6.97, .95)],
              M["brass"], charge, closed=True, segments=40, arc=(math.radians(75), math.radians(330)))
        spring = []
        for i in range(81):
            t = i/80
            angle = TAU*4.5*t
            spring.append(position + Vector((.85*math.cos(angle), .85*math.sin(angle),
                                               2.1 + 4.1*t)))
        tube("Dock contact · exposed miniature compression spring", spring, .125,
             M["steel"], charge, sides=8)
        cyl("Dock contact · plated PCB seat", (x, foot_y-3, 6.78), axis,
            1.48, .20, M["gold"], charge, bevel=.07, segments=36)
    for i, x in enumerate((-5.9, -2.96, 0, 2.96, 5.9), 1):
        box(f"Charging PCB · passive {i}", (x, foot_y+.42, 8.13), (1.55, 2.1, .84),
            ceramic if i%2 == 0 else epoxy, charge, .14)
    box("Charging PCB · USB power negotiation controller", (0, foot_y-1, 8.37),
        (3.7, 2.85, 1.2), epoxy, charge, .14)
    elec_text("Charging PCB · silkscreen", "USB / DOCK", (0, foot_y+3, 7.77),
              (1, 0, 0), (0, 1, 0), 1.20, ink, charge, "CENTER")

    wire_group = groups["wiring"]

    def wire(name, points, radius, mat):
        # Catmull-Rom interpolation gives consistently smooth bends and
        # leaves the endpoints exactly on their pads and bus tabs.
        anchors = list(map(Vector, points))
        knots = [anchors[0], *anchors, anchors[-1]]
        positions = []
        for i in range(len(anchors)-1):
            a, b, c, d = knots[i:i+4]
            for j in range(10):
                t = j/10
                positions.append(.5*((2*b) + (-a+c)*t + (2*a-5*b+4*c-d)*t*t
                                      + (-a+3*b-3*c+d)*t*t*t))
        tube(name, [*positions, anchors[-1]], radius, mat, wire_group, sides=10)

    a_neg = cell_a - ax*35.77 + x_axis*3.85
    a_pos = cell_a + ax*35.36 + x_axis*3.85
    b_neg = cell_b - rear_axis*35.38 + x_axis*3.85
    b_pos = cell_b + rear_axis*35.72 + x_axis*3.85

    wire("B− · grip cell to BMS", [a_neg, grip((9.55, -1, 12.2)), grip((11.35, -2.7, 16)),
         grip((11.2, -2.5, 39)), grip((8.5, -8.9, 51.2)), grip((7.15, -10.95, 52.5)),
         grip((6.15, -12.58, 53.85)),
         grip((5.55, -12.72, 54.9)), grip((3.5, -12.64, 54.9))], .70, pcb_blk)
    wire("BM · insulated series jumper", [a_pos, grip((8.3, 2, 86.5)),
         grip((9.4, 2, 99)), (10.7, -18, 106), (12.55, -11, 114.0),
         (12.49, .25, 117.1), (10.8, 3.4, 118.45),
         (7.05, 3.51, 118.45), (b_neg.x, 2.78, b_neg.z)], .80, pcb_red)
    wire("B+ · barrel cell to BMS", [b_pos, (1.6, -70.2, 118.6),
         (-8.5, -69.65, 118.7), (-12.5, -65.5, 119.0), (-14.40, -58.45, 118.5),
         (-14.3, -47, 117.5), (-12.8, -25, 116.6),
         (-10.3, -24, 106.4), grip((-10.1, -3.6, 86)),
         grip((-10.35, -5.75, 75.1)), grip((-10.7, -4.2, 64)),
         grip((-7.0, -10.0, 58.0)), grip((-6.25, -12.75, 56.7)),
         grip((-4.8, -12.76, 55.35)), grip((-3.5, -12.72, 54.9))], .75, pcb_red)
    wire("BM · midpoint BMS sense lead", [grip((7.7, 2, 87)), grip((10.5, -2.9, 82)),
         grip((10.7, -2.8, 64)), grip((5.5, -8.6, 58.1)),
         grip((2, -12.7, 57.5)), grip((0, -12.32, 54.9))],
         .35, pcb_ivory)
    for i in range(2):
        offset = float(i)
        wire(("P+" if i == 0 else "P−") + " · protected main feed",
             [grip((-4.22 + 2.2*offset, -12.35, 56.38)),
              grip((-5.35 + 2.2*offset, -12.85, 57.70)),
              grip((-4.22 + 2.2*offset, -13.44, 59.9))],
             .42, (pcb_red, pcb_blk)[i])
        wire(("C+" if i == 0 else "C−") + " · USB charge feedback",
             [(-6.7+i*2.3, foot_y+3.3, 8.4), grip((-8.6+i*.8, -3.6-i*1.05, 10.0)),
              grip((-10.2+i*.15, -5.9-i*1.2, 12.05)), grip((-10.7+i*1.5, -6.0-i*1.5, 20)),
              grip((-8.2+i*1.4, -9.1, 26)), grip((-5.15+i*1.45, -12.58, 29.9)),
              grip((-3.7+i*2.2, -12.48, 32.4))],
             .48, (pcb_red, pcb_blk)[i])
    for i, (x, z, elbow, mat, phase) in enumerate((
            (4.2, 135.7, (6.7, -71.62, 135.5), pcb_blue, "U"),
            (0, 135.2, (2.7, -72.05, 134.3), pcb_yellow, "V"),
            (-4.2, 135.7, (-1.4, -72.55, 133.3), pcb_ivory, "W"))):
        lane = 1 - i
        wire(f"{phase} · motor phase harness",
             [(x, -70.0, z), elbow,
              (11.8, -72.03+lane*.44, 134.47+lane*1.43),
              (16.85+lane*.28, -66, 135.0+lane*1.48),
              (17.15+lane*.32, -44, 134.25+lane*1.52),
              (16.2+lane*1.30, -28, 131.1+lane*1.45),
              (14.8+lane*1.55, -20.0-lane*1.03, 121.2+lane*1.47),
              grip((12.2+lane*1.48, -2.8-lane*1.4, 111.21+lane*.74)),
              grip((7.1+lane*1.42, -6.3-lane*1.22, 108.6+lane*.10)),
              grip((2.8*lane, -14.1, 105.05)),
              grip((2.15*lane, -13.87, 103.28))], .48, mat)


BRUSH_TILT = math.radians(-12)
BRUSH_ORIGIN = Vector((0, 118.26, 133.0))
BRUSH_ROTATION = Matrix.Rotation(BRUSH_TILT, 3, 'X')
BRUSH_TRANSFORM = (Matrix.Translation(BRUSH_ORIGIN * MM)
                   @ BRUSH_ROTATION.to_4x4())


def brush_point(x, y, z):
    return BRUSH_ORIGIN + BRUSH_ROTATION @ Vector((x, y, z))


def brush_panel(name, parent, mat, width, height, radius, z, profile):
    obj = ext.panel(name, parent.users_collection[0], mat, width, height,
                    radius, profile, z, BRUSH_TRANSFORM)
    attach(obj, parent)
    return obj


def brush_section(surface, rows, col, name, mat, *, inner=None):
    rings = [surface.ring(row) for row in rows]
    for a, b in zip(rings, rings[1:]):
        surface.bridge(a, b)
    if inner is None:
        surface.face(rings[0], smooth=False)
        surface.face(rings[-1], smooth=False)
    else:
        liner = [surface.ring(row) for row in inner]
        for a, b in zip(liner, liner[1:]):
            surface.bridge(a, b)
        surface.bridge(rings[0], liner[0], smooth=False)
        surface.bridge(rings[-1], liner[-1], smooth=False)
    return surface.object(name, col, (mat,))


def brush_duct_row(y, z, half_width, half_height, rise, pinch, allowance=0):
    return [brush_point((half_width + allowance) * math.cos(a), y,
                        z + rise * math.cos(a)**2
                        + (half_height + allowance - pinch * math.cos(a)**2) * math.sin(a))
            for a in ext.steps(0, TAU, 96)[:-1]]


def brush_duct_frames():
    # Match the exterior inlet profile at the front and taper into the neck bore.
    return [(-10.23, -7.35, 13.1, 11.6, 0, 0),
            (-8.55, -6.8, 13.45, 10.75, 0, 0),
            (-6.4, -5.45, 14.1, 9.2, 0.1, 0.03),
            (-4.3, -3.20, 14.8, 7.85, 0.45, 0.09),
            (-2.1, 0.55, 16.1, 6.75, 0.9, 0.15),
            (0.2, 4.7, 17.7, 6.05, 1.55, 0.28),
            (2.5, 8.55, 19.8, 5.0, 2.25, 0.43),
            (4.6, 11.45, 21.9, 3.94, 3.05, 0.61),
            (6.8, 13.8, 23.8, 2.85, 3.95, 0.81),
            (8.4, 14.35, 26.6 * .91, 3.02 * .91, 4.6 * .91, .95 * .91)]


def brush_cutaway(obj, parent, x, name):
    visual = obj.copy()
    visual.data = obj.data.copy()
    visual.name = name
    parent.users_collection[0].objects.link(visual)
    attach(visual, parent)
    tool = box('Temporary brush section half-space', (x - 100, 118, 133),
               (200, 100, 100), M['section'], parent)
    intersect(visual, tool, 'Brush section plane', transfer=True)
    bpy.data.objects.remove(tool, do_unlink=True)
    cutaway_variant(obj, visual)


def build_brush_mechanism():
    adapter = group('brush_adapter', 'Brush quick-release adapter', 'mechanism')
    body_group = group('brush_shell', 'Brush head enclosure', 'mechanism')
    paddle_group = group('brush_paddle', 'Thumb paddle and eject linkage', 'mechanism')
    spring_group = group('brush_springs', 'Dual eject return springs', 'mechanism')
    backing = group('brush_back', 'Fixed bristle carrier and guides', 'mechanism')
    floating = group('brush_plate', 'Floating perforated eject plate', 'mechanism')
    needles = group('brush_pins', '135° bristle array and safety tips', 'mechanism')
    duct_group = group('brush_duct', 'Crescent suction manifold', 'mechanism')

    body = bpy.data.objects['Brush_Main_Housing']
    neck = bpy.data.objects['Brush_Neck_Adapter']
    attach(body, body_group)
    attach(neck, adapter)
    for name in [o.name for o in bpy.data.objects if o.name.startswith('Brush_Paddle_Tactile_Rib_')]:
        attach(bpy.data.objects[name], paddle_group)
    attach(bpy.data.objects['Brush_Eject_Paddle_Orange'], paddle_group)
    attach(bpy.data.objects['Brush_Floating_Eject_Plate'], floating)
    attach(bpy.data.objects['Brush_Steel_Pins_135deg'], needles)
    attach(bpy.data.objects['Brush_Resin_Safety_Tips'], needles)
    for name in ('Brush_QuickChange_Gasket', 'Brush_Eject_Plate_Shadow_Seam'):
        bpy.data.objects.remove(bpy.data.objects[name], do_unlink=True)

    def cut(target, tool):
        difference(target, tool)
        bpy.data.objects.remove(tool, do_unlink=True)

    # The neck terminates on the rear shell surface, so the two moldings share a seam.
    brush_profile = [(-10.23, 4.2), (-10.13, 3.29), (-9.79, 2.37), (-9.15, 1.48),
                     (-8.20, 0.73), (-6.85, 0.22), (-5.15, 0), (5.65, 0), (7.12, 0.22),
                     (8.45, 0.75), (9.41, 1.52), (10.0, 2.47), (10.23, 3.58)]
    forward = BRUSH_ROTATION @ Vector((0, 1, 0))
    joint = brush_panel('Temporary neck joint', adapter, M['shell'],
                        78, 55, 10.2, 0, brush_profile)
    joint.location -= forward * (0.09 * MM)
    bpy.context.view_layer.update()
    cut(neck, joint)
    cut(body, brush_panel('Temporary brush enclosure cavity', body_group, M['shell'],
                          78, 55, 10.2, 0,
                          [(-8.02, 5.15), (-7.55, 3.52), (-5.0, 2.2),
                           (5.0, 2.2), (6.55, 2.7), (7.98, 4.55)]))
    paddle_clearance = [(-12.0, 0), (-7.62, 0)]
    cut(neck, brush_panel('Temporary thumb clearance', adapter, M['shell'],
                          47.1, 14.5, 4.35, 16.3, paddle_clearance))
    cut(body, brush_panel('Temporary paddle slot', body_group, M['shell'],
                          47.15, 14.4, 4.30, 16.3, [(-9.2, 0), (-7.5, 0)]))
    cut(body, brush_panel('Temporary bristle carrier opening', body_group, M['shell'],
                          67.45, 32.45, 5.45, -6.9, [(7.55, 0), (11.1, 0)]))
    body['Nominal wall (mm)'] = 2.2

    frames = brush_duct_frames()
    angles = ext.steps(0, TAU, 96)[:-1]
    neck_sections = [(89.4, 136, 13.3, 13.3), (91.1, 135.90, 13.72, 13.72),
                     (94.9, 135.20, 14.17, 13.95), (98.4, 133.10, 14.80, 13.80),
                     (101.1, 131.25, 15.35, 13.0), (103.48, 130.0, 15.00, 12.50)]
    rows = [[(rx * math.cos(a), y, z + rz * math.sin(a)) for a in angles]
            for y, z, rx, rz in neck_sections]
    rows += [brush_duct_row(*frame) for frame in frames[:3]]
    cut(neck, brush_section(ext.Surface(), rows, adapter.users_collection[0],
                            'Temporary swept neck bore', M['dark']))
    neck['Quick-change interface outside diameter (mm)'] = 32.0

    lathe('Brush_QuickChange_Gasket_OpenBore', (0, 0, 136), (0, 1, 0),
          [(90.03, 13.28), (90.03, 15.78), (90.09, 15.84), (90.34, 15.84),
           (90.40, 15.72), (90.40, 13.28)], M['dark'], adapter, closed=True)

    plenum_rows = [brush_duct_row(*frame) for frame in frames]
    plenum_outer = [brush_duct_row(*frame, allowance=.95) for frame in frames]
    opening_rows = [brush_duct_row(-11.8, -7.5, 13.1, 11.7, 0, 0, 1.03)]
    opening_rows += [brush_duct_row(*frame, allowance=1.03) for frame in frames]
    # Open the old shallow recess into the new duct, retaining the exterior mouth.
    opening_rows += [brush_duct_row(y, 14.35, 26.6 * s, 3.02 * s, 4.6 * s, .95 * s, .025)
                     for y, s in [(9.14, .926), (9.78, .951), (10.23, 1.003), (11.2, 1.003)]]
    cut(body, brush_section(ext.Surface(), opening_rows, body_group.users_collection[0],
                            'Temporary suction opening', M['dark']))
    plenum = brush_section(ext.Surface(), plenum_outer, duct_group.users_collection[0],
                           'Brush_Continuous_Crescent_Manifold', M['abs'], inner=plenum_rows)
    attach(plenum, duct_group)
    plenum['Nominal manifold wall (mm)'] = 0.95

    carrier = brush_panel('Brush_Fixed_135deg_Bristle_Backplate', backing, M['plate'],
                          65.3, 31.3, 5.0, -6.9,
                          [(8.76, 0.35), (8.95, 0), (10.16, 0), (10.39, 0.32)])
    carrier['Heat-staked bristle locations'] = 55
    carrier['Bristle bend (deg)'] = 135.0
    garnish = ext.Surface()
    outer = [garnish.ring(brush_point(x, y, z) for x, z in ext.rounded_outline(67.25, 32.25, 5.45, -6.9))
             for y in (9.48, 10.38)]
    inner = [garnish.ring(brush_point(x, y, z) for x, z in ext.rounded_outline(65.4, 31.4, 5.03, -6.9))
             for y in (9.48, 10.38)]
    for a, b in [(outer[0], outer[1]), (outer[1], inner[1]),
                 (inner[1], inner[0]), (inner[0], outer[0])]:
        garnish.bridge(a, b)
    seal = garnish.object('Brush_Carrier_Perimeter_Seal', backing.users_collection[0], (M['dark'],))
    attach(seal, backing)

    roots = ext.Surface()
    for z in ext.steps(-17.8, 5.1, 4):
        for x in ext.steps(-26.5, 26.5, 10):
            ext.disc(roots, brush_point(x, 8.76, z), forward,
                     [(-0.39, .35), (-0.3, .58), (-0.05, .62),
                      (0.15, .44), (1.65, .355)], segments=16)
    pressed = roots.object('Brush_55_Stainless_Bristle_Anchors', needles.users_collection[0], (M['steel'],))
    attach(pressed, needles)

    spring_z = -15.0
    for side, x in [('L', -29.9), ('R', 29.9)]:
        axis = brush_point(x, 0, spring_z)
        cut(carrier, cyl('Temporary guide bushing hole', brush_point(x, 9.65, spring_z),
                         forward, 2.06, 3.4, M['abs'], backing, segments=40))
        lathe(f'Brush_{side}_RearGuide_Socket', axis, forward,
              [(-8.12, .98), (-8.12, 2.28), (-7.92, 2.58), (-7.02, 2.58),
               (-6.84, 2.20), (-6.84, .98)], M['plate'], backing, closed=True, segments=48)
        cyl(f'Brush_{side}_Stainless_Guide_Post', brush_point(x, .55, spring_z), forward,
            .9, 16.90, M['steel'], backing, bevel=.08, segments=40)
        lathe(f'Brush_{side}_Fixed_Spring_Cup', axis, forward,
              [(7.03, 3.31), (7.03, 3.69), (7.78, 3.69), (8.93, 3.47), (8.93, 2.07),
               (7.78, 2.07), (7.78, 3.31)], M['plate'], backing, closed=True, segments=48)
        lathe(f'Brush_{side}_Moving_Guide_Bushing', axis, forward,
              [(-6.15, 1.07), (-6.15, 3.39), (-5.88, 3.39), (-5.72, 1.78),
               (10.66, 1.78), (10.66, 1.07)], M['dark'], floating, closed=True, segments=48)
        points = []
        for u in ext.steps(0, 1, 208):
            theta = TAU * 6.5 * u + (math.pi if x > 0 else 0)
            advance = u - .025 * math.sin(TAU * u)
            points.append(brush_point(x + 2.82 * math.cos(theta), -5.58 + 13.05 * advance,
                                      spring_z + 2.82 * math.sin(theta)))
        spring = tube(f'Brush_{side}_Stainless_Compression_Spring', points, .29, M['steel'],
                      spring_group, sides=12)
        spring['Coils'] = 6.5
        spring['Wire diameter (mm)'] = .58
        spring['Design travel (mm)'] = 8.5
        s = math.copysign(1, x)
        link = [(18.8 * s, -8.80, 16.2), (20.1 * s, -6.35, 15.7),
                (25.4 * s, -5.75, 13.8), (31.2 * s, -5.65, 10.1),
                (34.15 * s, -5.67, 6.8), (34.15 * s, -6.24, -12.2),
                (34.15 * s, -6.46, -14.9), (34.05 * s, -6.46, spring_z),
                (33.0 * s, -6.46, spring_z)]
        tube(f'Brush_{side}_Paddle_Plunger_Link', [brush_point(*p) for p in link],
             1.19, M['orange'], paddle_group, sides=12)

    brush_cutaway(body, body_group, 4.5, 'Brush_Housing_Longitudinal_Section')
    brush_cutaway(neck, adapter, 2.5, 'Brush_Adapter_Longitudinal_Section')
    brush_cutaway(plenum, duct_group, 9.0, 'Brush_Suction_Manifold_Longitudinal_Section')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build-only",action="store_true")
    parser.add_argument("--render-only",action="store_true")
    parser.add_argument("--preview",action="store_true")
    parser.add_argument("--views",nargs="+",choices=VIEW_NAMES)
    options = parser.parse_args(sys.argv[sys.argv.index("--")+1:] if "--" in sys.argv else [])
    if options.render_only:
        bpy.ops.wm.open_mainfile(filepath=str(BLEND))
    else:
        build()
    if not options.build_only:
        render(options.preview,options.views)


if __name__ == "__main__":
    main()

