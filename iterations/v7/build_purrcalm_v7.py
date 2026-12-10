"""Replace the crescent inlet with a radiused slot and a continuous collector."""

import importlib.util
import json
import math
from pathlib import Path

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT.parent / 'v6' / 'purrcalm_v6.blend'
OUTPUT = ROOT / 'purrcalm_v7.blend'
spec = importlib.util.spec_from_file_location('geo', ROOT.parent/'v4'/'source'/'exterior_geometry.py')
geo = importlib.util.module_from_spec(spec)
spec.loader.exec_module(geo)
ROTATION = Matrix.Rotation(math.radians(-12), 3, 'X')
ORIGIN = Vector((0, 118.26, 133))
TRANSFORM = Matrix.Translation(ORIGIN*.001) @ ROTATION.to_4x4()
ANGLES = np.linspace(0, math.tau, 384, endpoint=False)

# y, center height, half-width, half-height, stadium blend.
# The first three interface stations retain the existing adapter bore.
FRAMES = np.array([
    [-10.23, -7.35, 13.1, 11.6, 0],
    [-8.55, -6.8, 13.45, 10.75, 0],
    [-6.4, -5.45, 14.1, 9.2, 0],
    [-4.3, -3.2, 18.0, 10.0, 0],
    [-2.1, .55, 22.0, 9.5, .10],
    [.2, 4.7, 25.0, 8.8, .25],
    [2.5, 8.55, 27.0, 7.5, .45],
    [4.6, 11.45, 27.0, 6.1, .70],
    [6.8, 14.3, 27.0, 4.2, .95],
    [8.4, 15.3, 27.0, 3.25, 1],
    [9.13, 15.3, 27.0, 2.75, 1],
])


def contour(a, b, stadium):
    c, s = np.cos(ANGLES), np.sin(ANGLES)
    ellipse = 1/np.sqrt((c/a)**2+(s/b)**2)
    run = a-b
    on_line = np.abs(c)*b <= run*np.abs(s)
    line_radius = b/np.maximum(np.abs(s), 1e-12)
    end_radius = run*np.abs(c)+np.sqrt(np.maximum(0, b*b-(run*s)**2))
    capsule = np.where(on_line, line_radius, end_radius)
    radius = ellipse*(1-stadium)+capsule*stadium
    return np.column_stack((radius*c, radius*s))


def point(x, y, z):
    return ORIGIN + ROTATION @ Vector((x, y, z))


def interpolate_frames():
    # Shape-preserving cubic Hermite interpolation avoids shoulders at loft stations.
    y, values = FRAMES[:, 0], FRAMES[:, 1:]
    h = np.diff(y)
    delta = np.diff(values, axis=0)/h[:, None]
    slopes = np.zeros_like(values)
    slopes[0], slopes[-1] = delta[0], 0
    for i in range(1, len(y)-1):
        for j in range(values.shape[1]):
            before, after = delta[i-1, j], delta[i, j]
            if before*after > 0:
                w1, w2 = 2*h[i]+h[i-1], h[i]+2*h[i-1]
                slopes[i, j] = (w1+w2)/(w1/before+w2/after)
    rows = []
    for i in range(len(y)-1):
        for t in np.linspace(0, 1, max(3, math.ceil(h[i]/.3)), endpoint=False):
            v = ((2*t**3-3*t*t+1)*values[i] + (t**3-2*t*t+t)*h[i]*slopes[i]
                 + (-2*t**3+3*t*t)*values[i+1] + (t**3-t*t)*h[i]*slopes[i+1])
            rows.append((y[i]+h[i]*t, *v))
    rows.append(tuple(FRAMES[-1]))
    # R1.10 rolled entry is tangent to the throat and the front annular face.
    for angle in np.linspace(0, math.pi/2, 17)[1:]:
        offset = 1.10*(1-math.cos(angle))
        rows.append((9.13+1.10*math.sin(angle), 15.3, 27+offset, 2.75+offset, 1))
    return rows


def loft(name, col, mat, rows, wall=None, clearance=0):
    surface = geo.Surface()
    inner = []
    outer = []
    for y, z, a, b, blend in rows:
        shape = contour(a+clearance, b+clearance, blend)
        inner.append(surface.ring(point(x, y, z+dz) for x, dz in shape))
        if wall:
            thickness = wall(y) if callable(wall) else wall
            shape = contour(a+thickness, b+thickness, blend)
            outer.append(surface.ring(point(x, y, z+dz) for x, dz in shape))
    for first, last in zip(inner, inner[1:]):
        surface.bridge(first, last)
    if wall:
        for first, last in zip(outer, outer[1:]):
            surface.bridge(first, last)
        surface.bridge(inner[0], outer[0], smooth=False)
        surface.bridge(inner[-1], outer[-1], smooth=False)
    else:
        surface.face(inner[0], smooth=False)
        surface.face(inner[-1], smooth=False)
    return surface.object(name, col, (mat,))


def groove_wall(y):
    def ease(value):
        t = max(0, min(1, value))
        return t*t*(3-2*t)
    groove = ease((y-9.15)/.18)*ease((9.95-y)/.18)
    return .95-.40*groove


def boolean(obj, tool, operation='DIFFERENCE'):
    mod = obj.modifiers.new('Inlet tooling', 'BOOLEAN')
    mod.operation, mod.solver, mod.object = operation, 'EXACT', tool
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.modifier_apply(modifier=mod.name)
    bpy.data.objects.remove(tool, do_unlink=True)


def section(mesh, col, split_x):
    obj = bpy.data.objects.new('Section workpiece', mesh.copy())
    col.objects.link(obj)
    tool = geo.rounded_part('Section cutter', col, mesh.materials[0], (200, 100, 100),
                            (split_x-100, 118, 133), 0)
    boolean(obj, tool, 'INTERSECT')
    result = obj.data
    bpy.data.objects.remove(obj, do_unlink=True)
    return result


def replace_family(prefix, generated, split_x, new_name=None):
    full_mesh = generated.data
    split_mesh = section(full_mesh, generated.users_collection[0], split_x)
    for obj in list(bpy.data.objects):
        if obj.type != 'MESH' or not obj.name.startswith(prefix):
            continue
        obj.data = split_mesh if 'cutaway' in obj.name else full_mesh
        if new_name:
            obj.name = obj.name.replace(prefix, new_name)
        obj['V7 intake revision'] = 'Radiused constant-height slot and continuously lofted collector'
    bpy.data.objects.remove(generated, do_unlink=True)


def main():
    bpy.ops.wm.open_mainfile(filepath=str(SOURCE))
    bpy.context.window.scene = bpy.data.scenes['00_docked_hero']
    col = bpy.data.objects['Brush_Main_Housing'].users_collection[0]
    shell = bpy.data.objects['Brush_Main_Housing'].data.materials[0]
    duct_mat = bpy.data.objects['Brush_Continuous_Crescent_Manifold'].data.materials[0]
    profile = [(-10.23, 4.2), (-10.13, 3.29), (-9.79, 2.37), (-9.15, 1.48),
               (-8.20, .73), (-6.85, .22), (-5.15, 0), (5.65, 0), (7.12, .22),
               (8.45, .75), (9.41, 1.52), (10.0, 2.47), (10.23, 3.58)]

    def panel(name, w, h, r, z, depths):
        return geo.panel(name, col, shell, w, h, r, depths, z, TRANSFORM)

    body = panel('New brush enclosure', 78, 55, 10.2, 0, profile)
    boolean(body, panel('Rear paddle counterbore', 47.2, 14.6, 4.4, 16.3,
                       [(-12, 0), (-10.19, 0), (-9.9, .09), (-8.36, .12)]))
    boolean(body, panel('Cavity', 78, 55, 10.2, 0,
                       [(-8.02, 5.15), (-7.55, 3.52), (-5, 2.2), (5, 2.2),
                        (6.55, 2.7), (7.98, 4.55)]))
    boolean(body, panel('Paddle opening', 47.15, 14.4, 4.30, 16.3, [(-9.2, 0), (-7.5, 0)]))
    boolean(body, panel('Bristle carrier opening', 67.45, 32.45, 5.45, -6.9, [(7.55, 0), (11.1, 0)]))
    rows = interpolate_frames()
    tool_rows = [(-11.8, *rows[0][1:])] + rows + [(12, *rows[-1][1:])]
    boolean(body, loft('Insert recess', col, shell, tool_rows, clearance=1.07))
    duct = loft('New slot collector', col, duct_mat, rows, wall=groove_wall)
    replace_family('Brush_Main_Housing', body, 4.5)
    replace_family('Brush_Continuous_Crescent_Manifold', duct, 9.0, 'Brush_Rounded_Slot_Manifold')
    gasket_mat = bpy.data.objects['Brush_Carrier_Perimeter_Seal'].data.materials[0]
    seal_rows = [row for row in rows if 9.34 <= row[0] <= 9.75]
    gasket = loft('Brush_Inlet_Perimeter_Seal', col, gasket_mat, seal_rows, wall=1.08, clearance=.54)
    gasket.parent = bpy.data.objects['Brush_Rounded_Slot_Manifold'].parent
    gasket['Nominal compression interference mm'] = .01
    gasket['Purpose'] = 'Continuous elastomer perimeter seal in an outer collector groove'
    for variant in ('cutaway', 'exploded'):
        target = bpy.data.objects['Brush_Rounded_Slot_Manifold | '+variant]
        clone = gasket.copy()
        clone.name = gasket.name+' | '+variant
        clone.parent = target.parent
        target.users_collection[0].objects.link(clone)
        if variant == 'cutaway':
            clone.data = section(gasket.data, col, 9.0)
    for obj in bpy.data.objects:
        if obj.get('Assembly group') == 'brush_duct':
            obj.name = obj.name.replace('Crescent suction', 'Rounded-slot suction')
    throat = 54*5.5-(4-math.pi)*2.75**2
    old_throat = math.pi*26.6*(3.02-.95/4)*.91**2
    areas = []
    for y,z,a,b,s in rows:
        polygon = contour(a,b,s)
        areas.append(.5*abs(np.sum(polygon[:,0]*np.roll(polygon[:,1],-1)
                                   -polygon[:,1]*np.roll(polygon[:,0],-1))))
    stations = np.array(rows)
    slopes = np.gradient(stations[:,1], stations[:,0])
    projected = np.array(areas)/np.sqrt(1+slopes**2)
    assert min(projected) > 289.0, min(projected)
    report = {
        'throat_width_height_mm': [54, 5.5], 'entry_radius_mm': 1.10,
        'front_visible_opening_mm': [56.2, 7.7], 'central_constant_height_span_mm': 48.5,
        'throat_area_mm2': throat, 'previous_throat_area_mm2': old_throat,
        'area_increase_percent': (throat/old_throat-1)*100,
        'minimum_centerline_normal_projected_section_estimate_mm2': float(min(projected)),
        'section_estimate_method': 'Station polygon area projected normal to local centerline tangent. Geometric screening, not a flow solution.',
        'same_flow_mean_velocity_ratio': old_throat/throat,
        'insert_wall_nominal_mm': .95, 'insert_radial_clearance_mm': .12,
        'inlet_gasket': 'Continuous elastomer ring, 0.01 mm nominal contact interference per face; prototype sealing validation required.',
        'geometry_basis': 'Existing adapter and bristle mechanism, smooth slot-to-oval collector.',
        'limitations': ['Fan pressure-flow curve is absent. Flow rate and pressure loss are unverified.',
                       'No CFD, flow-uniformity measurement, clogging or animal-use testing performed.',
                       'Slot dimensions are an engineering prototype starting point.'],
        'reference': 'https://handbook.ashrae.org/Handbooks/A15/IP/a15_ch32/a15_ch32_ip.aspx',
    }
    (ROOT/'inlet_design.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    notes = bpy.data.texts.new('V7 | intake design basis')
    notes.write(json.dumps(report, ensure_ascii=False, indent=2))
    bpy.context.preferences.filepaths.save_version = 0
    bpy.ops.wm.save_as_mainfile(filepath=str(OUTPUT))
    print('INLET', json.dumps(report), flush=True)


if __name__ == '__main__':
    main()
