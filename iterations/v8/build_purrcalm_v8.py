"""PurrCalm v8 | soft household form, retained assembly and matched studio study.

Blender 4.5: blender --background --python-exit-code 1 --python build_purrcalm_v8.py
"""

import argparse
import importlib.util
import math
from pathlib import Path
import shutil
import subprocess
import sys

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT.parent / "v7" / "purrcalm_v7.blend"
OUTPUT = ROOT / "purrcalm_v8.blend"
RENDERS = ROOT / "renders"
STAGING = ROOT / "_preview"
MM = 0.001
TAU = math.tau
Z = 136.0
RAISE = 22.0
BRUSH_ORIGIN = np.array((0.0, 118.26, 133.0))
BRUSH_ROT = np.asarray(Matrix.Rotation(math.radians(-12), 3, "X"))
SHELL = "CMF_Oatmeal_PC_ABS"
sys.dont_write_bytecode = True
spec = importlib.util.spec_from_file_location("purrcalm_geo", ROOT.parent / "v4" / "source" / "exterior_geometry.py")
geo = importlib.util.module_from_spec(spec)
spec.loader.exec_module(geo)

VIEWS = {
    "01_hero": ((1.0, .48, .265), (1, 17, 111), 285, (2400, 1700)),
    "02_rear": ((.91, -.88, .44), (0, 16, 108), 322, (2400, 1700)),
    "03_side": ((1.0, 0, 0), (0, 20, 107), 272, (2400, 1700)),
    "04_brush_detail": ((.42, 1., .12), (0, 125, 154), 112, (2240, 1600)),
    "05_hand_scale": ((1.0, .015, .015), (0, -4, 106), 350, (2400, 1720)),
}


def ease(v):
    t = np.clip(v, 0.0, 1.0)
    return t*t*t*(10+t*(-15+6*t))


def radius_direction(x, z):
    r = np.maximum(np.hypot(x,z),0.0001)
    return r, x/r, z/r


def body_field(points):
    """Keep the motor/battery datum and docking foot; sculpt the outer shoulders."""
    x, y, z = points.T
    r,nx,nz = radius_direction(x,z-Z)
    perimeter = ease((r-22.5)/7.0)
    barrel = ease((z-103)/18)*ease((89-y)/18)
    rear = np.exp(-((y+62)/32)**2)
    pinch = np.exp(-((y-23)/35)**2)
    quadrant = (2*nx*nz)**2
    # Broad aft cheeks, tighter front junction and a barely squared transverse shoulder.
    dx = nx*barrel*perimeter*(1.91*rear-1.48*pinch+1.85*quadrant*(.58+.42*rear))
    crown = ease((nz+.17)/1.10)
    dz = barrel*perimeter*(1.42*rear-3.0*pinch)*crown
    dz += barrel*perimeter*nz*quadrant*(.88*rear+.37)
    # The lower front and rear blends start below the barrel and retain the controls.
    grip_y = y-(-14-(136-z)*geo.HANDLE_SLOPE)
    upland = np.exp(-((z-107)/20.0)**2)*ease((z-77)/18)*ease((132-z)/18)
    bow = 8.6*ease((grip_y-3)/13)*ease((11.51-y)/17)
    heel = 8.0*ease((-grip_y-4)/15)*ease((y+73.65)/16)*ease((z-91)/13)
    dy = upland*(bow-heel)
    dx += np.sign(x)*ease(np.abs(x)/15)*1.18*upland*np.exp(-((grip_y)/22)**4)
    return points + np.column_stack((dx,dy,dz))


def grip_profile(z,angle):
    taper = np.maximum(18-z,0)**2/18**2
    scoop = 2*np.exp(-((z-91)/11.5)**2)*np.maximum(np.sin(angle),0)**2.5
    return np.column_stack(((15.38-.78*taper)*np.cos(angle),
        -14-(136-z)*geo.HANDLE_SLOPE
        +(17.88-1.2*taper)/math.cos(geo.HANDLE_TILT)*np.sin(angle)-scoop,z))


def grip_coordinates(points):
    x,y,z = points.T
    grip_y = y-(-14-(136-z)*geo.HANDLE_SLOPE)
    base_x = 15.38-0.78*np.maximum(18-z,0)**2/18**2
    base_y = (17.88-1.2*np.maximum(18-z,0)**2/18**2)/math.cos(geo.HANDLE_TILT)
    angle = np.arctan2(grip_y/base_y,x/base_x)
    for _ in range(3):
        scoop = 2.0*np.exp(-((z-91)/11.5)**2)*np.maximum(np.sin(angle),0)**2.5
        angle = np.arctan2((grip_y+scoop)/base_y,x/base_x)
    rho = np.hypot(x/base_x,(grip_y+scoop)/base_y)
    wells = (ease((8.45-np.abs(x))/1.65)*ease((-grip_y-9)/3.0)
             *ease((z-68)/2.3)*ease((95.4-z)/1.9))
    weight = ease((rho-.927)/.040)*ease((z-1.55)/1.15)*ease((97.40-z)/1.8)*(1-wells)
    return z,angle,weight


def clamshell_field(points):
    """Fair the old circumferential grooves into one continuous grip A-surface."""
    z,angle,weight = grip_coordinates(points)
    nominal = grip_profile(z,angle)
    cleaned = points+(nominal-points)*.985*weight[:,None]
    return body_field(cleaned)


def power_bezel_field(points):
    center=np.asarray(geo.handle_point(88,-math.pi/2,.12))
    axis=np.array((0,-math.cos(geo.HANDLE_TILT),math.sin(geo.HANDLE_TILT)))
    d=points-center
    radial=d-(d@axis)[:,None]*axis
    return body_field(points-.013*radial)


def tilted_head(local,engagement=1):
    x,y,z = local.T
    pitch = -math.radians(4.0)*engagement
    yp, zp = y+0.95, z+4.0
    yr = np.cos(pitch)*yp-np.sin(pitch)*zp
    zr = np.sin(pitch)*yp+np.cos(pitch)*zp
    return np.column_stack((x,yr-.95,zr-4)) @ BRUSH_ROT.T + BRUSH_ORIGIN


def brush_mechanism_field(points):
    """Rigid pitch revision preserves bearing, spring and pin clearances."""
    return tilted_head((points-BRUSH_ORIGIN) @ BRUSH_ROT)


def brush_adapter_field(points):
    """Keep the cylindrical latch and bore while widening the outside of the throat."""
    p = (points-BRUSH_ORIGIN) @ BRUSH_ROT
    x,y,z = p.T
    r = np.hypot(x,z+7)
    flank = ease((r-14.4)/4.1)*np.exp(-((points[:,1]-105.8)/5.3)**2)
    p[:,0] += x*.255*flank*ease((112.5-points[:,1])/3)
    return tilted_head(p,ease((points[:,1]-90.45)/15.6))


def brush_enclosure_field(points):
    """Fair the outer skirt and brow; leave the working cavity and press seats rigid."""
    p = (points-BRUSH_ORIGIN) @ BRUSH_ROT
    x,y,z = p.T
    qx,qz = np.abs(x)-28.8,np.abs(z)-17.3
    rim_distance = (np.hypot(np.maximum(qx,0),np.maximum(qz,0))
                    +np.minimum(np.maximum(qx,qz),0)-10.2)
    offset = np.interp(y,[-10.23,-10.13,-9.79,-9.15,-8.20,-6.85,-5.15,
                           5.65,7.12,8.45,9.41,10,10.23],
                          [4.2,3.29,2.37,1.48,.73,.22,0,0,.22,.75,1.52,2.47,3.58])
    outer = ease((rim_distance+offset+.83)/.69)
    sides = ease((np.abs(x)-24)/14)
    top = ease((z-15)/11)
    skirt = ease((-z-14)/12)
    dx = -np.sign(x)*outer*sides*(.50+.37*skirt)
    dz = outer*(-.75*top*sides+.55*skirt)
    dy = -.74*outer*sides*ease((y+5)/15)
    # Broaden the curve at the shoulder corners, outside the slot and needle carrier.
    shoulder = ease((np.abs(x)-24.5)/12.6)*ease((z-14.5)/12.3)
    lower_edge = ease((np.abs(x)-29.0)/8.7)*ease((-z-19.5)/7.4)
    dx -= np.sign(x)*(.24*shoulder+.38*lower_edge)
    dz += -.54*shoulder+.26*lower_edge
    return tilted_head(p+np.column_stack((dx,dy,dz)))


def mesh_points(mesh):
    points = np.empty((len(mesh.vertices),3),dtype=np.float64)
    mesh.vertices.foreach_get("co",points.ravel())
    return points/MM


def warp(mesh, field):
    xyz = mesh_points(mesh)
    if not len(xyz):
        return
    normals = np.asarray([n.vector[:] for n in mesh.corner_normals])
    ids = np.empty(len(mesh.loops), dtype=np.int32)
    mesh.loops.foreach_get("vertex_index",ids)
    derivatives = []
    for axis in range(3):
        step = np.zeros(3)
        step[axis] = .007
        derivatives.append((field(xyz+step)-field(xyz-step))/.014)
    jacobian = np.stack(derivatives,axis=2)
    inv = np.linalg.inv(jacobian).transpose(0,2,1)
    transported = np.einsum('nij,nj->ni',inv[ids],normals)
    transported /= np.maximum(np.linalg.norm(transported,axis=1)[:,None],1.e-10)
    if field is clamshell_field:
        z,angle,weight = grip_coordinates(xyz)
        tangent_a = body_field(grip_profile(z,angle+.001))-body_field(grip_profile(z,angle-.001))
        tangent_z = body_field(grip_profile(z+.01,angle))-body_field(grip_profile(z-.01,angle))
        loft_normal = np.cross(tangent_a,tangent_z)
        loft_normal /= np.maximum(1.e-10,np.linalg.norm(loft_normal,axis=1)[:,None])
        suitable = np.abs(xyz[ids,0])>.075
        interpolation = weight[ids,None]*suitable[:,None]
        transported = transported*(1-interpolation)+loft_normal[ids]*interpolation
        transported /= np.maximum(1.e-10,np.linalg.norm(transported,axis=1)[:,None])
    mesh.vertices.foreach_set("co",(field(xyz)*MM).ravel())
    mesh.update()
    mesh.normals_split_custom_set(transported.tolist())


def grip_material():
    """Blend two physical materials across a swept, narrow overmold boundary."""
    mat = bpy.data.materials[SHELL].copy()
    mat.name = "V8 • seamless oatmeal shell / swept palm TPE"
    nt = mat.node_tree
    nodes, links = nt.nodes, nt.links
    shell = next(n for n in nodes if n.type=="BSDF_PRINCIPLED")
    out = next(n for n in nodes if n.type=="OUTPUT_MATERIAL")
    tpe = nodes.new("ShaderNodeBsdfPrincipled")
    tpe.inputs["Base Color"].default_value = (.278,.245,.214,1)
    tpe.inputs["Roughness"].default_value = .67
    tpe.inputs["Specular IOR Level"].default_value = .26
    coords = nodes.new("ShaderNodeTexCoord")
    xyz = nodes.new("ShaderNodeSeparateXYZ")
    links.new(coords.outputs["Object"],xyz.inputs[0])

    def math_node(op,a,b):
        node = nodes.new("ShaderNodeMath")
        node.operation = op
        for i,value in enumerate((a,b)):
            if isinstance(value,(float,int)):
                node.inputs[i].default_value = value
            else:
                links.new(value,node.inputs[i])
        return node.outputs[0]

    def ramp(signal,low,high,a,b):
        n = nodes.new("ShaderNodeMapRange")
        n.interpolation_type = "SMOOTHSTEP"
        for key,value in (("From Min",low),("From Max",high),("To Min",a),("To Max",b)):
            n.inputs[key].default_value = value
        links.new(signal,n.inputs["Value"])
        return n.outputs["Result"]

    x,y,z = (xyz.outputs[k] for k in "XYZ")
    grip_side = math_node("ADD",math_node("SUBTRACT",y,math_node("MULTIPLY",z,geo.HANDLE_SLOPE)),
                         .014+.136*geo.HANDLE_SLOPE)
    side_boundary = math_node("ADD",math_node("SUBTRACT",grip_side,.0057),
                              math_node("MULTIPLY",math_node("SUBTRACT",z,.052),.10))
    palm = ramp(side_boundary,-.00025,.00025,1,0)
    top = math_node("SUBTRACT",z,math_node("ADD",.084,
                    math_node("ADD",math_node("MULTIPLY",x,.62),
                              math_node("MULTIPLY",
                                        math_node("MAXIMUM",grip_side,-.018),-.33))))
    foot = math_node("SUBTRACT",z,math_node("ADD",.0036,math_node("MULTIPLY",x,.04)))
    handle_only = ramp(z,.096,.099,1,0)
    weight = math_node("MULTIPLY",math_node("MULTIPLY",palm,handle_only),
                       math_node("MULTIPLY",ramp(top,-.00036,.00040,1,0),
                                             ramp(foot,-.00024,.00031,0,1)))
    noise = nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 4820
    noise.inputs["Detail"].default_value = 2.3
    links.new(coords.outputs["Object"],noise.inputs["Vector"])
    bump = nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = .25
    bump.inputs["Distance"].default_value = .020*MM
    links.new(noise.outputs["Fac"],bump.inputs["Height"])
    links.new(bump.outputs["Normal"],tpe.inputs["Normal"])
    mix = nodes.new("ShaderNodeMixShader")
    links.new(weight,mix.inputs[0])
    links.new(shell.outputs[0],mix.inputs[1])
    links.new(tpe.outputs[0],mix.inputs[2])
    links.new(mix.outputs[0],out.inputs["Surface"])
    return mat


def cmf():
    def edit(mat,values):
        node = next(n for n in mat.node_tree.nodes if n.type=="BSDF_PRINCIPLED")
        for key,value in values.items():
            node.inputs[key].default_value = value
        if "Base Color" in values:
            mat.diffuse_color = values["Base Color"]

    shell = bpy.data.materials[SHELL]
    edit(shell,{"Base Color":(.60,.522,.434,1),"Roughness":.40,"Coat Weight":.028})
    amber = bpy.data.materials["CMF_SmokedAmber_PCTG"]
    edit(amber,{"Base Color":(.92,.864,.784,1),"Transmission Weight":1,"IOR":1.51,
                "Coat Weight":.010,"Specular IOR Level":.29})
    edit(bpy.data.materials["Cyclone | warm engineering polymer"],
         {"Base Color":(.055,.058,.057,1),"Roughness":.51,"Metallic":.02})
    bpy.data.materials["Cyclone | warm engineering polymer"].name = "V8 • smoky graphite cyclone"
    edit(bpy.data.materials["CMF_Caramel_Orange_ABS"],
         {"Base Color":(.350,.081,.027,1),"Roughness":.43,"Coat Weight":.018})
    edit(bpy.data.materials["CMF_Champagne_Aluminum"],
         {"Base Color":(.52,.438,.348,1),"Roughness":.355,"Metallic":.72})
    tips = shell.copy()
    tips.name = "V8 • warm translucent bristle ends"
    edit(tips,{"Base Color":(.28,.252,.217,1),"Roughness":.31,"Transmission Weight":.26,"IOR":1.45})
    trim = shell.copy()
    trim.name = "V8 • tonal HMI shadow line"
    edit(trim,{"Base Color":(.318,.274,.224,1),"Roughness":.43})
    airway = bpy.data.materials["ABS | structural warm grey"].copy()
    airway.name = "V8 • smoke gray inlet throat"
    edit(airway,{"Base Color":(.072,.066,.059,1),"Roughness":.58})
    for obj in bpy.data.objects:
        if obj.type!="MESH":
            continue
        if obj.name.startswith("Brush_Resin_Safety_Tips"):
            obj.data.materials[0] = tips
        elif obj.name.startswith("Control_Power_Caramel_Bezel"):
            obj.data.materials[0] = trim
            obj.name = obj.name.replace("Caramel_Bezel","Tonal_Recess_Bezel")
        elif obj.name.startswith(("Brush_L_Paddle_Plunger_Link","Brush_R_Paddle_Plunger_Link")):
            obj.data.materials[0] = bpy.data.materials["ABS | structural warm grey"]
        elif obj.name.startswith("Brush_Rounded_Slot_Manifold"):
            obj.data.materials[0] = airway
    return grip_material()


def integrate_lip(obj):
    surf = obj.data
    points = (mesh_points(surf)-BRUSH_ORIGIN) @ BRUSH_ROT
    if bpy.data.materials[SHELL] not in list(surf.materials):
        surf.materials.append(bpy.data.materials[SHELL])
    index = list(surf.materials).index(bpy.data.materials[SHELL])
    for face in surf.polygons:
        if np.mean(points[list(face.vertices),1]) >= 9.48:
            face.material_index = index


def deform(grip):
    done = set()
    body_groups = {"housing_left","housing_right","tail_cover","front_trim","cup","bulkhead",
                   "boss_left","boss_right","screws","controls","lid","motor_carrier","acoustic"}
    for obj in tuple(bpy.data.objects):
        if obj.type!="MESH" or not obj.parent or obj.data.as_pointer() in done:
            continue
        key = obj.parent.get("Assembly group","")
        if obj.name.startswith(("Barrel_Rear_Acoustic_Cap","Barrel_Rear_End_Inlay",
                                "Tail vent ring")):
            continue
        if key in ("housing_left","housing_right"):
            for i in range(min(3,len(obj.data.materials))):
                obj.data.materials[i] = grip
            field = clamshell_field
        elif obj.name.startswith("Control_Power_Tonal_Recess_Bezel"):
            field = power_bezel_field
        elif key in body_groups:
            field = body_field
        elif key.startswith("brush_"):
            if obj.name.startswith("Brush_Rounded_Slot_Manifold"):
                integrate_lip(obj)
            if key=="brush_adapter":
                field = brush_adapter_field
            elif key=="brush_shell":
                field = brush_enclosure_field
            else:
                field = brush_mechanism_field
        else:
            continue
        done.add(obj.data.as_pointer())
        warp(obj.data,field)
    print("V8 shaped mesh datablocks",len(done),flush=True)


def part_cut(obj, cutter, operation="DIFFERENCE"):
    modifier = obj.modifiers.new("Machined feature", "BOOLEAN")
    modifier.operation,modifier.solver,modifier.object = operation,"EXACT",cutter
    geo.apply_modifier(obj,modifier)
    bpy.data.objects.remove(cutter,do_unlink=True)


def fit_control_bezel(scene):
    bezel=scene.objects["Control_Power_Tonal_Recess_Bezel"]
    original=bezel.data
    bezel.data=original.copy()
    for name in ("PC+ABS left clamshell","PC+ABS right clamshell"):
        shell=scene.objects[name]
        tool=shell.copy()
        tool.name="Finished clamshell clearance tool"
        scene.collection.objects.link(tool)
        tool.matrix_world=shell.matrix_world.copy()
        part_cut(bezel,tool)
    for obj in bpy.data.objects:
        if obj.type=="MESH" and obj.data==original:
            obj.data=bezel.data


def tail_cap(col):
    shell = bpy.data.materials[SHELL]
    profile = [
        (-94.12,.07),(-94.12,6),(-94.17,10),(-94.36,14),(-94.74,17.4),
        (-95.36,20.35),(-96.14,22.8),(-96.98,24.5),(-97.70,25.75),
        (-97.99,26.55),(-97.96,27.27),(-97.52,28.11),(-96.77,28.87),
        (-95.21,29.55),(-93.44,29.97),(-90.85,30.23),(-88.3,30.27),(-86.78,30.02),
        (-86.78,28.27),(-89.4,28.42),(-92.54,28.07),(-94.59,27.27),
        (-95.75,26.48),(-96.10,25.91),(-95.82,25.04),(-95.19,24.18),
        (-94.51,22.62),(-93.71,20.29),(-93.08,17.4),(-92.66,14),
        (-92.45,10),(-92.40,6),(-92.40,.07),
    ]
    surface = geo.Surface()
    angles = [TAU*i/192 for i in range(192)]
    rows = [surface.ring(geo.barrel_point(y,a,r) for a in angles) for y,r in profile]
    for a,b in zip(rows,rows[1:]):
        surface.bridge(a,b)
    surface.face(rows[0])
    surface.face(rows[-1])
    cap = surface.object("V8 tail tool part",col,(shell,))
    cutters = geo.Surface()
    for i in range(34):
        u = TAU*i/34
        phase = u + .24*math.sin(u+.42)
        size = .5+.5*math.cos(u+.58)
        inner,outer = 18.8-.90*size,22.9+.92*size
        rr = .28+.13*size
        arc = [(-math.pi/2+math.pi*j/8,inner+rr) for j in range(9)]
        arc.extend((math.pi/2+math.pi*j/8,outer-rr) for j in range(9))
        cs,sn = math.cos(phase),math.sin(phase)
        # Radial capsule, with exact semicircular ends.
        outline = []
        for phi, anchor in arc:
            radial = anchor-rr*math.cos(phi)
            tangent = rr*math.sin(phi)
            outline.append((radial*cs-tangent*sn,Z+radial*sn+tangent*cs))
        geo.prism(cutters,(-102,-90.5),(outline,outline))
    tool = cutters.object("Radial slot tooling",col,(shell,))
    part_cut(cap,tool)
    warp(cap.data,body_field)
    return cap


def graduated_vent(col):
    shell,dark = (bpy.data.materials[k] for k in (SHELL,"CMF_Dark_Acoustic"))
    n, count = 7,36
    surface = geo.Surface()
    def radial(y,v,depth):
        angle = v+.32*math.sin(v+.8)+.055*math.sin(2*v-.2)
        return geo.barrel_point(y,angle,30.33+.26*(y+87)/13.4-depth)

    def full(y,phase,d):
        return surface.ring(radial(y,phase+TAU*i/(count*n),d) for i in range(count*n))

    pitch = TAU/count
    for depth in (0,2.2):
        last = full(-86.55,0,depth)
        for row,(cy,phase) in enumerate(((-83.63,0),(-80.25,pitch/2),(-76.87,0))):
            y0,y1 = cy-1.39,cy+1.39
            surface.bridge(last,full(y0,phase,depth))
            for i in range(count):
                a0,a1 = phase+i*pitch,phase+(i+1)*pitch
                middle = (a0+a1)/2
                pitch_scale = 1+.32*math.cos(middle+.8)+.11*math.cos(2*middle-.2)
                rim = ([(y0,t) for t in geo.steps(a0,a1,n)[:-1]]
                       + [(y,a1) for y in geo.steps(y0,y1,n)[:-1]]
                       + [(y1,t) for t in geo.steps(a1,a0,n)[:-1]]
                       + [(y,a0) for y in geo.steps(y1,y0,n)[:-1]])
                angles = [math.atan2(y-cy,(a-middle)*30.4*pitch_scale) for y,a in rim]
                outer = surface.ring(radial(y,a,depth) for y,a in rim)
                amount = (.90+.10*math.cos(middle-.9))*(1-.11*row)

                def ring(radius,d):
                    return surface.ring(radial(cy+.29*d+radius*amount*math.sin(t),
                                               middle+radius*amount*math.cos(t)/(30.4*pitch_scale),d)
                                        for t in angles)

                if depth==0:
                    for radius,d in ((1.10,0),(.96,.10),(.80,.30),(.72,2.02),(.80,2.20)):
                        inner = ring(radius,d)
                        surface.bridge(outer,inner,int(d>=.30))
                        outer = inner
                else:
                    surface.bridge(outer,ring(.80,depth))
            last = full(y1,phase,depth)
        surface.bridge(last,full(-73.92,0,depth))
    for y in (-86.55,-73.92):
        surface.bridge(full(y,0,0),full(y,0,2.20))
    obj = surface.object("Graduated vent tooling result",col,(shell,dark))
    warp(obj.data,body_field)
    return obj


def replace_tail(scene):
    col = bpy.data.collections.new("Temporary V8 tooling")
    scene.collection.children.link(col)
    cap = tail_cap(col)
    vent = graduated_vent(col)
    for prefix,generated,title in (
        ("Barrel_Rear_Acoustic_Cap",cap,"V8 tail | dished radial micro-slot cap"),
        ("Tail vent ring",vent,"V8 tail | density graded exhaust ring"),
    ):
        part = generated.data
        split = bpy.data.objects.new("Section work",part.copy())
        col.objects.link(split)
        blade = geo.rounded_part("Section tooling",col,bpy.data.materials[SHELL],
                                 (200,300,300),(-99.97,0,100),0)
        part_cut(split,blade,"INTERSECT")
        for obj in tuple(bpy.data.objects):
            if obj.name.startswith(prefix) and obj.type=="MESH":
                obj.data = split.data if "cutaway" in obj.name.lower() else part
                suffix = next((s for s in (" | cutaway"," | exploded") if s in obj.name),"")
                obj.name = title+suffix
                obj["True vents"] = "34 radial cap slots" if generated==cap else "108 graduated side bores"
        bpy.data.objects.remove(split,do_unlink=True)
        bpy.data.objects.remove(generated,do_unlink=True)
    for obj in tuple(bpy.data.objects):
        if obj.name.startswith("Barrel_Rear_End_Inlay"):
            bpy.data.objects.remove(obj,do_unlink=True)
    logo_material = bpy.data.materials[SHELL].copy()
    logo_material.name = "V8 tail | tone-on-tone molded wordmark"
    shader = next(n for n in logo_material.node_tree.nodes if n.type=="BSDF_PRINCIPLED")
    shader.inputs["Base Color"].default_value = (.36,.302,.248,1)
    shader.inputs["Roughness"].default_value = .54
    font = bpy.data.curves.new("PurrCalm molded mark","FONT")
    font.body,font.size,font.align_x,font.align_y = "PurrCalm",2.68*MM,"CENTER","CENTER"
    font.extrude,font.bevel_depth,font.bevel_resolution = .025*MM,.020*MM,2
    font.materials.append(logo_material)
    for parent in [o for o in bpy.data.objects if o.get("Assembly group")=="tail_cover"]:
        if "cutaway" in parent.name.lower():
            continue
        obj = bpy.data.objects.new("PurrCalm | quiet rear wordmark",font)
        parent.users_collection[0].objects.link(obj)
        obj.parent = parent
        obj.location = Vector((0,-94.16,Z))*MM
        obj.rotation_euler = (math.pi/2,0,0)
    bpy.data.collections.remove(col)


def studio_material(name,color,rough=.5):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    shader = next(n for n in mat.node_tree.nodes if n.type=="BSDF_PRINCIPLED")
    shader.inputs["Base Color"].default_value = (*color,1)
    shader.inputs["Roughness"].default_value = rough
    mat.diffuse_color = (*color,1)
    return mat


def camera_aim(obj,target):
    obj.rotation_euler = (Vector(target)-obj.location).to_track_quat("-Z","Y").to_euler()


def paper(col,camera,scene):
    width = camera.data.ortho_scale*.53
    data = bpy.data.meshes.new("Seamless backdrop")
    data.from_pydata([(-width,-width,0),(width,-width,0),(width,width,0),(-width,width,0)],
                     [],[(0,1,2,3)])
    obj = bpy.data.objects.new("Warm stone | seamless feathered backdrop",data)
    col.objects.link(obj)
    obj.rotation_euler = camera.rotation_euler
    obj.location = camera.location+camera.rotation_euler.to_matrix() @ Vector((0,0,-.91))
    obj.visible_glossy = obj.visible_diffuse = obj.visible_shadow = False
    obj.visible_transmission = False
    mat = bpy.data.materials.new("V8 studio | warm stone paper")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    tex = nt.nodes.new("ShaderNodeTexCoord")
    gradient = nt.nodes.new("ShaderNodeVectorMath")
    gradient.operation = "DISTANCE"
    gradient.inputs[1].default_value = (.43,.66,0)
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.interpolation = "EASE"
    ramp.color_ramp.elements[0].position = .04
    ramp.color_ramp.elements[0].color = (.68,.618,.552,1)
    ramp.color_ramp.elements[1].position = .79
    ramp.color_ramp.elements[1].color = (.23,.224,.213,1)
    emission = nt.nodes.new("ShaderNodeEmission")
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    nt.links.new(tex.outputs["Generated"],gradient.inputs[0])
    nt.links.new(gradient.outputs["Value"],ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"],emission.inputs["Color"])
    nt.links.new(emission.outputs[0],out.inputs["Surface"])
    data.materials.append(mat)
    obj.hide_set(True,view_layer=scene.view_layers[0])


def prefer_gpu(scene):
    pref = bpy.context.preferences.addons["cycles"].preferences
    for backend in ("OPTIX","CUDA","HIP"):
        try:
            pref.compute_device_type = backend
            pref.refresh_devices()
        except (ValueError,TypeError,RuntimeError):
            continue
        devices = [d for d in pref.devices if d.type==backend]
        if devices:
            for d in pref.devices:
                d.use = d in devices
            scene.cycles.device = "GPU"
            return


def studio(base,key,*,comparison=False):
    direction,target,scale,size = VIEWS[key]
    title = key if not comparison else "V7 match reference"
    scene = bpy.data.scenes.new("V8 | "+title)
    for col in base.collection.children:
        if col.name.startswith(("PurrCalm_Exterior","PurrCalm_Internals")):
            scene.collection.children.link(col)
    bpy.context.window.scene = scene
    col = bpy.data.collections.new("Studio | "+title)
    scene.collection.children.link(col)
    cam = bpy.data.objects.new("Matched product camera",bpy.data.cameras.new("Orthographic form lens"))
    col.objects.link(cam)
    cam.data.type,cam.data.ortho_scale = "ORTHO",scale*MM
    cam.data.clip_start,cam.data.clip_end = .001,5
    target = Vector(target)*MM
    cam.location = target+Vector(direction).normalized()*.64
    camera_aim(cam,target)
    scene.camera = cam
    world = bpy.data.worlds.new("Neutral textile bounce | "+title)
    scene.world = world
    world.use_nodes = True
    bg = next(n for n in world.node_tree.nodes if n.type=="BACKGROUND")
    bg.inputs["Color"].default_value = (.84,.875,.94,1)
    bg.inputs["Strength"].default_value = .25
    for label,where,energy,dims,color in (
        ("Key | high soft scrim",(.250,-.135,.375),11.7,(.245,.310),(1,.95,.88)),
        ("Fill | clean glass control",(.14,.238,.276),3.55,(.220,.200),(.92,.96,1)),
        ("Rim | aft silhouette",(-.23,-.160,.346),14.5,(.155,.280),(1,.95,.87)),
        ("Brush key | soft low return",(.04,.318,.194),3.9,(.21,.16),(1,.98,.94)),
    ):
        lamp = bpy.data.lights.new(label,"AREA")
        lamp.shape,lamp.energy,lamp.color = "RECTANGLE",energy,color
        lamp.size,lamp.size_y = dims
        obj = bpy.data.objects.new(label,lamp)
        col.objects.link(obj)
        obj.location = where
        camera_aim(obj,(0,.006,.117))
        obj.hide_set(True,view_layer=scene.view_layers[0])
    scene.render.engine = "CYCLES"
    scene.cycles.samples = 128
    scene.cycles.adaptive_min_samples = 48
    scene.cycles.adaptive_threshold = .010
    scene.cycles.use_denoising = True
    scene.cycles.denoiser = "OPENIMAGEDENOISE"
    scene.cycles.max_bounces = 12
    scene.cycles.transmission_bounces = 9
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.look = "AgX - Medium High Contrast"
    scene.view_settings.exposure = -.67
    scene.render.resolution_x,scene.render.resolution_y = size
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.filepath = f"//renders/{key}.png"
    scene.unit_settings.system = 'METRIC'
    scene.unit_settings.length_unit = 'MILLIMETERS'
    paper(col,cam,scene)
    if key=="05_hand_scale":
        hand = bpy.data.collections.new("V8 | adult hand scale reference")
        scene.collection.children.link(hand)
        add_hand(scene,hand)
    prefer_gpu(scene)
    return scene


def report_design(base):
    base["V8 body"] = "Fulsome rear, squircle section, narrowed forward shoulder and continuous grip root."
    base["V8 interfaces"] = "Motor, cells, board, charging contact and quick-lock datums retained."
    base["V8 grip"] = "110° styling datum. Swept selective TPE overlay, 3.6 mm terminal reveal."
    base["V8 verification scope"] = "Geometric concept assembly. No airflow or user-fit testing."
    for name in ("PC+ABS left clamshell","PC+ABS right clamshell","DustCup_PCTG_2_2mm"):
        obj = bpy.data.objects[name]
        bm = bmesh.new()
        bm.from_mesh(obj.data)
        bad = sum(not e.is_manifold or not e.is_contiguous for e in bm.edges)
        print("V8 solid",name,len(bm.faces),"invalid edges",bad,"cm3",round(bm.calc_volume()*1e6,3))
        bm.free()
        assert not bad,name


def build(save):
    bpy.ops.wm.open_mainfile(filepath=str(SOURCE))
    base = bpy.data.scenes["00_docked_hero"]
    bpy.context.window.scene = base
    deform(cmf())
    fit_control_bezel(base)
    replace_tail(base)
    report_design(base)
    for previous in tuple(bpy.data.scenes):
        if previous.name.startswith("PurrCalm handheld studio"):
            bpy.data.scenes.remove(previous)
    for key in VIEWS:
        studio(base,key)
    bpy.context.window.scene = bpy.data.scenes["V8 | 01_hero"]
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type=="VIEW_3D":
                area.spaces.active.region_3d.view_perspective = "CAMERA"
                area.spaces.active.shading.color_type = "MATERIAL"
                area.spaces.active.overlay.show_overlays = False
    if save:
        bpy.context.preferences.filepaths.save_version = 0
        bpy.ops.wm.save_as_mainfile(filepath=str(OUTPUT))


def render(scene,destination,preview=False):
    bpy.context.window.scene = scene
    prefer_gpu(scene)
    if preview:
        scene.cycles.samples = 24
        scene.cycles.adaptive_min_samples = 10
        scene.render.resolution_percentage = 41
    scene.render.filepath = str(destination)
    bpy.ops.render.render(write_still=True)
    print("V8 rendered",destination,flush=True)


def compose(old,new,destination):
    python = shutil.which("python")
    if not python:
        raise RuntimeError("Python with Pillow is required to lay out the matched comparison.")
    layout = """
from PIL import Image, ImageDraw, ImageFont
import sys
with Image.open(sys.argv[1]) as a, Image.open(sys.argv[2]) as b:
    assert a.size == b.size
    w,h = a.size
    result = Image.new('RGB',(w*2+12,h+88),'#e6dfd5')
    result.paste(a,(0,88))
    result.paste(b,(w+12,88))
    text = ImageDraw.Draw(result)
    font = ImageFont.truetype('C:/Windows/Fonts/seguisb.ttf',40)
    for x,label in ((34,'V7'),(w+46,'V8')):
        text.text((x,44),label,fill='#3c3733',font=font,anchor='lm')
    result.save(sys.argv[3],compress_level=4)
"""
    subprocess.run([python,"-c",layout,str(old),str(new),str(destination)],check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--preview",action="store_true")
    parser.add_argument("--build-only",action="store_true")
    parser.add_argument("--render-only",action="store_true")
    parser.add_argument("--views",nargs="+",choices=tuple(VIEWS))
    parser.add_argument("--skip-comparison",action="store_true")
    args = parser.parse_args(sys.argv[sys.argv.index("--")+1:] if "--" in sys.argv else [])
    selected = args.views or tuple(VIEWS)
    target = STAGING if args.preview else RENDERS
    target.mkdir(parents=True,exist_ok=True)
    compare = not args.preview and not args.build_only and not args.skip_comparison and "01_hero" in selected
    if compare:
        bpy.ops.wm.open_mainfile(filepath=str(SOURCE))
        STAGING.mkdir(exist_ok=True)
        render(studio(bpy.data.scenes["00_docked_hero"],"01_hero",comparison=True),STAGING/"v7_match.png")
    if args.render_only:
        bpy.ops.wm.open_mainfile(filepath=str(OUTPUT))
    else:
        build(save=not args.preview or args.build_only)
    if args.build_only:
        return
    for key in selected:
        render(bpy.data.scenes["V8 | "+key],target/(key+".png"),args.preview)
    if compare:
        compose(STAGING/"v7_match.png",RENDERS/"01_hero.png",RENDERS/"06_v7_vs_v8.png")


_TILT = math.radians(20)
_GRIP_ORIGIN = Vector((0, -14 - 136 * math.tan(_TILT), RAISE))
_GRIP_FORWARD = Vector((0, math.cos(_TILT), -math.sin(_TILT)))
_GRIP_AXIS = Vector((0, math.sin(_TILT), math.cos(_TILT)))
_RING_SIZE = 32


def _spline(stations, steps=7):
    """Interpolate centerline and section dimensions through anatomy landmarks."""
    samples = []
    for i in range(len(stations) - 1):
        a, b, c, d = (
            stations[max(i - 1, 0)], stations[i], stations[i + 1],
            stations[min(i + 2, len(stations) - 1)],
        )
        for step in range(steps):
            t = step / steps
            samples.append(tuple(
                0.5 * (2 * y + (z - x) * t + (2 * x - 5 * y + 4 * z - w) * t * t
                       + (3 * y - x - 3 * z + w) * t * t * t)
                for x, y, z, w in zip(a, b, c, d)
            ))
    return samples + [stations[-1]]


def _world(point):
    x, forward, along = point
    return 0.001 * (_GRIP_ORIGIN + Vector((x, 0, 0))
                    + forward * _GRIP_FORWARD + along * _GRIP_AXIS)


def _loft(vertices, faces, stations, reference):
    samples = _spline(stations)
    centers = [Vector(sample[:3]) for sample in samples]
    rings = []
    for i, (center, sample) in enumerate(zip(centers, samples)):
        direction = (centers[min(i + 1, len(centers) - 1)] - centers[max(0, i - 1)]).normalized()
        horizontal = direction.cross(reference).normalized()
        vertical = horizontal.cross(direction).normalized()
        radius_h, radius_v = sample[3:]
        first = len(vertices)
        for j in range(_RING_SIZE):
            angle = math.tau * j / _RING_SIZE
            point = center + (horizontal * (radius_h * math.cos(angle))
                              + vertical * (radius_v * math.sin(angle)))
            vertices.append(_world(point))
        rings.append(first)
    faces.append(tuple(rings[0] + j for j in range(_RING_SIZE)))
    for a, b in zip(rings, rings[1:]):
        for j in range(_RING_SIZE):
            k = (j + 1) % _RING_SIZE
            faces.append((a+j, b+j, b+k, a+k))
    faces.append(tuple(rings[-1] + j for j in reversed(range(_RING_SIZE))))


def _finger(level, length, width):
    """A flexed set of phalanges from the back of the hand to the visible pad."""
    return [
        (-28.0, -8.0, level - 2.1, 7.2, width),
        (-26.0, 4.0, level - 1.0, 7.5, width),
        (-21.0, 15.5, level + 0.2, 7.3, width - 0.3),
        (-11.5, 23.5, level + 0.6, 7.0, width - 0.4),
        (0.0, 26.0, level + 0.1, 7.4, width - 0.6),
        (11.0, 23.0, level - 0.1, 6.8, width - 1.2),
        (18.9, 17.2, level - 0.2, 6.6, width - 1.5),
        (23.1, 10.4, level - 0.6, 6.3, width - 1.6),
        (23.2, 5.0 - length * 0.35, level - 1.5, 5.9, width - 1.65),
        (22.6, 4.3 - length, level - 2.7, 5.0, width - 2.5),
        (22.0, 2.4 - length, level - 3.4, 3.5, width - 4.0),
        (21.4, 1.3 - length, level - 3.7, 1.2, 2.0),
        (21.2, 1.1 - length, level - 3.8, 0.22, 0.35),
    ]


def add_hand(scene, collection):
    """Link the reference into the collection local to the ergonomics scene."""
    vertices, faces = [], []
    # The wide axis of the wrist is across X. The palm narrows against the far
    # side of the grip where the four MCP joints join the finger lofts.
    _loft(vertices, faces, [
        (-20.0, -87.0, 0.0, 2.2, 3.0),
        (-20.0, -85.0, 1.0, 12.0, 18.0),
        (-20.0, -81.5, 2.2, 16.0, 23.0),
        (-20.5, -70.0, 7.0, 16.8, 24.0),
        (-22.5, -58.0, 15.0, 18.5, 22.0),
        (-26.5, -47.0, 27.0, 21.5, 18.0),
        (-28.0, -32.5, 42.0, 24.0, 14.3),
        (-29.0, -22.0, 57.0, 23.0, 12.9),
        (-29.0, -18.0, 73.0, 19.0, 12.7),
        (-28.0, -14.0, 84.0, 16.5, 11.9),
        (-27.5, -11.0, 91.0, 11.0, 8.5),
        (-27.0, -9.0, 94.0, 5.0, 4.5),
        (-27.0, -8.0, 95.0, 1.0, 1.0),
    ], Vector((1, 0, 0)))

    for level, length, width in ((27.0, 3.0, 7.5), (44.5, 6.2, 8.9),
                                 (63.0, 10.0, 9.6), (82.5, 7.4, 9.0)):
        _loft(vertices, faces, _finger(level, length, width), Vector((0, 0, 1)))

    # Thenar eminence and the thumb wrap the rear edge. The distal thumb stays
    # alongside the rear control instead of sitting over its face.
    _loft(vertices, faces, [
        (-20.0, -54.0, 25.0, 11.0, 10.0),
        (-14.0, -51.0, 36.0, 14.0, 12.0),
        (-5.5, -45.5, 48.0, 14.0, 13.0),
        (3.8, -39.8, 59.0, 13.0, 12.0),
        (9.9, -34.2, 70.0, 9.5, 9.0),
        (11.8, -29.7, 78.5, 7.5, 7.8),
        (11.9, -25.2, 87.0, 6.5, 7.4),
        (11.0, -22.7, 92.0, 5.7, 6.1),
        (10.4, -21.1, 95.2, 4.2, 4.5),
        (10.0, -20.5, 96.8, 2.0, 2.3),
        (9.9, -20.3, 97.2, 0.35, 0.45),
    ], Vector((0, 1, 0)))

    mesh = bpy.data.meshes.new("Adult hand lofts · four fingers, thumb and palm")
    mesh.from_pydata(vertices, [], faces)
    mesh.update()
    for polygon in mesh.polygons:
        polygon.use_smooth = True

    material = studio_material("Hand reference · matte warm stone",(0.31,0.282,0.247),0.82)
    shader = next(node for node in material.node_tree.nodes if node.type == "BSDF_PRINCIPLED")
    shader.inputs["Specular IOR Level"].default_value = 0.30
    mesh.materials.append(material)

    hand = bpy.data.objects.new("Adult right hand · neutral solid scale reference", mesh)
    collection.objects.link(hand)
    union = hand.modifiers.new("Continuous palm and finger webbing", "REMESH")
    union.mode = "VOXEL"
    union.voxel_size = 0.00058
    union.use_smooth_shade = True
    smooth = hand.modifiers.new("Soft molded contours", "SMOOTH")
    smooth.factor = 0.72
    smooth.iterations = 7
    hand["Purpose"] = "Approximate adult right-hand scale reference in a flexed power grip."
    scene["Hand reference"] = "Illustrative adult grasp, staged around the existing 110° grip."
    return hand


if __name__ == "__main__":
    main()
