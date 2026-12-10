def micro_solid_loop(rows, vertices, faces, *, closed=False):
    """Append a solid shaped by equal-sized rims to a mesh batch."""
    first = len(vertices)
    count = len(rows[0])
    vertices.extend(v for row in rows for v in row)
    pairs = zip(range(len(rows)), (*range(1, len(rows)), 0) if closed else range(1, len(rows)))
    for i, j in pairs:
        a, b = first + i * count, first + j * count
        for k in range(count):
            t = (k + 1) % count
            faces.append((a+k, a+t, b+t, b+k))
    if not closed:
        end = first + (len(rows)-1)*count
        faces.extend((tuple(range(first+count-1, first-1, -1)), tuple(range(end, end+count))))


def micro_trace_rim(path, span):
    points = [Vector(p) for p in path]
    edges = [(b-a).normalized() for a,b in zip(points, points[1:])]
    normals = [Vector((-e.y,e.x)) for e in edges]
    offsets = [normals[0]]
    for a,b in zip(normals,normals[1:]):
        bisector = (a+b).normalized()
        offsets.append(bisector / bisector.dot(a))
    offsets.append(normals[-1])
    edge = [p + n * span/2 for p,n in zip(points,offsets)]
    edge.extend(p - n * span/2 for p,n in reversed(tuple(zip(points,offsets))))
    return edge


def micro_pcb_routing(board, parent, frame, face, thickness, paths, via_locations):
    # The dark FR-4 face remains visible between physical etched copper/epoxy layers.
    mask = board.data.materials[0]
    relief = mask.copy()
    relief.name = mask.name + " / mask over etched copper"
    shader = next(n for n in relief.node_tree.nodes if n.type == 'BSDF_PRINCIPLED')
    base = tuple(shader.inputs['Base Color'].default_value)
    shader.inputs['Base Color'].default_value = tuple(v*1.29 for v in base[:3]) + (1.0,)
    shader.inputs['Roughness'].default_value = 0.48
    shader.inputs['Specular IOR Level'].default_value = 0.24
    relief.diffuse_color = shader.inputs['Base Color'].default_value
    foil = material("PCB | etched 35 µm copper foil", "96654E", .80, .32)
    copper_vertices,copper_faces,skin_vertices,skin_faces = [],[],[],[]
    for path,width in paths:
        rim = micro_trace_rim(path,width)
        micro_solid_loop([[frame((u,face-depth,v)) for u,v in rim] for depth in (.002,.034)],
                         copper_vertices,copper_faces)
        micro_solid_loop([[frame((u,face-depth,v)) for u,v in micro_trace_rim(path,width+allowance)]
                          for depth,allowance in [(-.002,.068),(.035,.068),(.057,.014)]],
                         skin_vertices,skin_faces)
    mesh("Etched copper foil · 35 µm under mask",copper_vertices,copper_faces,foil,parent)
    mesh("Solder mask · raised copper trace geometry",skin_vertices,skin_faces,relief,parent)

    cuts,cut_faces,sleeves,sleeve_faces = [],[],[],[]
    angles = [TAU*i/18 for i in range(18)]
    for u,v,r in via_locations:
        hole = 0.190 if r < .39 else 0.255

        def rim(y, r0):
            return [frame((u+r0*math.cos(a),y,v+r0*math.sin(a))) for a in angles]

        micro_solid_loop([rim(face-.25,hole),rim(face+thickness+.25,hole)],
                         cuts,cut_faces)
        rims = [(-.048,r*.92),(-.039,r),(-.003,r),(-.003,hole-.012),
                (thickness,hole-.012),(thickness,r),(thickness+.018,r),
                (thickness+.028,r*.92),(thickness+.028,hole-.049),(-.048,hole-.049)]
        micro_solid_loop([rim(face+dy,r0) for dy,r0 in rims],sleeves,sleeve_faces,closed=True)
    cutter = mesh("PTH the FR-4 drill tool",cuts,cut_faces,None,None)
    if board.data.users > 1:
        board.data = board.data.copy()
    difference(board,cutter,"Plated through-hole drills")
    remove(cutter)
    mesh("ENIG gold pads and plated through barrels",sleeves,sleeve_faces,M["gold"],parent)
    board["Copper foil (µm)"] = 35
    board["Finish"] = "ENIG plated drilled pads and soldermask-over-copper relief"


def micro_jst(name, parent, frame, face, center, dims, pitches, polymer):
    u,v = center
    w,d,h = dims
    shroud = box(name + " · molded ivory LCP shroud",(u,face-h/2,v),(w,h,d),polymer,
                 parent,0,frame)
    cavity = box("JST terminal cavity tool",(u,face-h*.62,v+.015),(w-.58,h*.92,d-.52),
                 None,None,.12,frame)
    difference(shroud,cavity,"Open header receptacle")
    remove(cavity)
    slot = box("JST latch window tool",(u,face-h*.87,v+d/2),(.76,h*.35,.45),
               None,None,.025,frame)
    difference(shroud,slot,"Polarized latch")
    remove(slot)
    edge_finish(shroud,.055)
    for i,dx in enumerate(pitches,1):
        box(f"{name} · stamped contact {i}",(u+dx,face-h*.49,v+.05),
            (.38,h*.68,.38),M["gold"],parent,.065,frame)
        box(f"{name} · solder tail {i}",(u+dx,face-.095,v-d/2+.03),
            (.43,.19,.46),M["nickel"],parent,.04,frame)
    for dx in (-w/2+.37,w/2-.37):
        box(name+" · retention lug",(u+dx,face-.075,v+d/2+.06),
            (.47,.15,.35),M["nickel"],parent,.04,frame)
    shroud["Connector family"] = "JST-type low-profile polarized micro header"


def micro_smd(parent, frame, face, positions, body_mat):
    for i,(u,v) in enumerate(positions,1):
        label = f"0603 · bypass/passive {i:02d}"
        box(label,(u,face-.188,v),(.73,.31,1.10),body_mat,parent,.055,frame)
        for sign in (-1,1):
            box(label+" Ni/Sn end cap",(u,face-.171,v+sign*.635),
                (.80,.34,.35),M["nickel"],parent,.052,frame)
            box(label+" exposed land",(u,face-.025,v+sign*.70),
                (.87,.050,.35),M["gold"],parent,.022,frame)


def refine_pcb_components():
    axis = Vector((0,math.sin(ext.HANDLE_TILT),math.cos(ext.HANDLE_TILT)))
    normal = Vector((0,axis.z,-axis.y))
    origin = Vector((0,ext.handle_center(0),0))

    def frame(p):
        u,n,v = p
        return origin + Vector((u,0,0)) + n*normal + v*axis

    pcb,bms = GROUPS["pcb"],GROUPS["bms"]
    obsolete = ("Ground stitching via", "Soldermask-covered route", "J1 motor terminal connector",
                "J1 contact", "J2 battery terminal")
    remove(*(obj for obj in tuple(pcb.children) if obj.name.startswith(obsolete)))
    main_parts, main_vias = [],[]
    for sign in (-1,1):
        for i,v in enumerate((66.96,69.06,72.27,74.76,77.56,79.38,82.15,84.06,90.85,91.96,95.7)):
            a,b = (2.0,3.55) if i % 2 else (2.36,3.88)
            path = [(sign*a,v),(sign*(a+.63),v),(sign*b,v+b-a-.63),
                    (sign*(5.2 if i%3 else 5.51),v+b-a-.63)]
            main_parts.append((path,.22 if i%3 else .29))
            if i in (1,4,6,7,10):
                main_vias.append((*path[-1],.28))
        for j,(u,v) in enumerate(((5.45,61.54),(3.05,62.1),(5.46,67.4),(5.46,71.52),
                                 (5.46,79.80),(5.51,86.2),(5.51,88.1),(5.5,93.2),
                                 (6.81,99.14),(4.0,102.35))):
            main_vias.append((sign*u,v,.42 if j in (1,6) else .27))
        for i,(u,v) in enumerate(((.50,82.9),(1.0,81.5),(1.55,80.1))):
            main_parts.append(([(sign*u,v),(sign*u,v-.52),(sign*(u-.39),v-.91),
                                (sign*(u-.39),v-1.8)],.18))
    micro_pcb_routing(bpy.data.objects["BLDC driver · contoured 1.16 mm FR-4"],pcb,
                      frame,-12.3,1.16,main_parts,main_vias)

    bms_paths,bms_vias = [],[]
    for sign in (-1,1):
        for i,v in enumerate((36.0,37.45,39.6,42.15,44.9,47.0,48.65,50.8,53.75)):
            path = [(sign*1.93,v),(sign*2.47,v),(sign*2.94,v+.47),(sign*5.13,v+.47)]
            bms_paths.append((path,.22 if i%2 else .32))
            bms_vias.append((*path[-1],.29))
        for j,v in enumerate((35.61,40.91,45.61,55.10)):
            bms_vias.append((sign*4.74,v,.34 if j != 1 else .44))
        bms_paths.append(([(sign*2.4,53.7),(sign*2.4,54.75),(sign*1.82,55.33),
                           (sign*1.82,56.0)],.36))
    micro_pcb_routing(bpy.data.objects["BMS · routed 2S protection FR-4"],bms,
                      frame,-11.88,.96,bms_paths,bms_vias)
    ivory = material("Connectors | matte ivory LCP", "E2DBCA", roughness=.49)
    passives = material("PCB | high density resistor and MLCC ceramic", "6E5947",roughness=.49)
    micro_jst("J1 motor phase micro header",pcb,frame,-12.3,(0,103.05),(6.7,1.65,1.55),
              (-2.15,0,2.15),ivory)
    micro_jst("J2 pack micro header",pcb,frame,-12.3,(-3.12,59.88),(4.12,1.75,1.55),
              (-1.06,1.06),ivory)
    micro_jst("J3 protection service micro header",bms,frame,-11.88,(2.26,32.49),
              (3.6,1.60,.83),(-.87,.87),ivory)
    micro_smd(pcb,frame,-12.3,[(s*x,v) for s in (-1,1)
              for x,v in [(2.71,71.74),(2.71,76.6),(2.70,81.82),(2.88,93.12)]],passives)
    micro_smd(bms,frame,-11.88,[(s*2.72,v) for s in (-1,1)
              for v in (36.32,41.42,50.70)],passives)


def micro_brushed_case(case):
    steel = case.data.materials[0]
    steel.name = "BLDC | circumferentially brushed stainless steel"
    nt = steel.node_tree
    nodes,links = nt.nodes,nt.links
    specular = next(n for n in nodes if n.type == 'BSDF_PRINCIPLED')
    specular.inputs['Metallic'].default_value = .90
    specular.inputs['Anisotropic'].default_value = .46
    tangent = nodes.new('ShaderNodeTangent')
    tangent.direction_type = 'RADIAL'
    tangent.axis = 'Y'
    links.new(tangent.outputs['Tangent'],specular.inputs['Tangent'])
    coords = nodes.new('ShaderNodeTexCoord')
    stretch = nodes.new('ShaderNodeVectorMath')
    stretch.operation = 'MULTIPLY'
    stretch.inputs[1].default_value = (165,25300,165)
    links.new(coords.outputs['Object'],stretch.inputs[0])
    finish = nodes.new('ShaderNodeTexNoise')
    finish.inputs['Scale'].default_value = 1.0
    finish.inputs['Detail'].default_value = 2.3
    finish.inputs['Roughness'].default_value = .60
    links.new(stretch.outputs['Vector'],finish.inputs['Vector'])
    sheen = nodes.new('ShaderNodeMapRange')
    sheen.inputs['To Min'].default_value = .24
    sheen.inputs['To Max'].default_value = .40
    links.new(finish.outputs['Fac'],sheen.inputs['Value'])
    links.new(sheen.outputs['Result'],specular.inputs['Roughness'])
    bump = nodes.new('ShaderNodeBump')
    bump.inputs['Strength'].default_value = .29
    bump.inputs['Distance'].default_value = .009*MM
    links.new(finish.outputs['Fac'],bump.inputs['Height'])
    links.new(bump.outputs['Normal'],specular.inputs['Normal'])


def refine_motor_details():
    motor = GROUPS["motor"]
    case = bpy.data.objects["BLDC · stepped steel can"]
    micro_brushed_case(case)
    enamel = material("BLDC | warm varnished copper stator wire","BC6135",.70,.30,
                      **{"Coat Weight":.28,"Coat Roughness":.24})
    slot_verts,slot_faces = [],[]
    for i in range(6):
        phase = TAU*(i+.5)/6
        radial = Vector((math.cos(phase),0,math.sin(phase)))
        tangent = Vector((-math.sin(phase),0,math.cos(phase)))
        profiles = []
        for y,growth in ((-30.15,1),(-27.40,1),(-27.03,1.15),(-26.94,1.15)):
            center = Vector((0,y,146.3)) + radial*8.88
            profiles.append([center + growth*(radial*(1.13*math.cos(a))+tangent*(2.49*math.sin(a)))
                             for a in [TAU*j/28 for j in range(28)]])
        micro_solid_loop(profiles,slot_verts,slot_faces)
        path = []
        for j in range(193):
            f = j/192
            a = TAU*(f*7.5+.125)
            y = -31.23 + .96*math.sin(a)
            path.append(Vector((0,y,146.3)) + radial*(7.51+2.82*f) + tangent*(2.13*math.cos(a)))
        winding = tube(f"Stator · varnished copper winding {i+1:02d}",path,.149,enamel,motor,sides=10)
        winding["End turn wire diameter (mm)"] = .298
    cap = bpy.data.objects["BLDC · bearing endbell"]
    cutter = mesh("Motor endbell louver machining tool",slot_verts,slot_faces,None,None)
    if cap.data.users > 1:
        cap.data = cap.data.copy()
    difference(cap,cutter,"Six open tapered ventilation slots")
    remove(cutter)
    cap["Ventilation slots"] = 6


def refine_microdetails():
    refine_pcb_components()
    refine_motor_details()
