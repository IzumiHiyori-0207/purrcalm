def molded_roof_web(y, side, parent):
    """Drafted transverse rib joined to the inner barrel wall."""
    sign = -1 if side == 1 else 1
    surface = ext.Surface()
    sections = []
    for angle in ext.steps(math.radians(21), math.radians(107), 24):
        t = (angle-math.radians(21)) / math.radians(86)
        h = 0.13 + 1.55 * min(1, t*5, (1-t)*5)
        x, z = sign * math.sin(angle), math.cos(angle)
        ring = []
        for dy, rise in ((-.59, -.19),(.59, -.19),(.43,h),(-.43,h)):
            r = ext.housing_radius(y+dy)-WALL-rise
            ring.append((x*r,y+dy,Z+z*r))
        sections.append(surface.ring(ring))
    for before, after in zip(sections,sections[1:]):
        surface.bridge(before,after, smooth=False)
    for end in (sections[0],sections[-1]):
        surface.face(end,smooth=False)
    rib = attach(surface.object("Drafted barrel stiffener",parent.users_collection[0],
                                (M["shell"],)),parent)
    rib["Root thickness (mm)"] = 1.18
    rib["Maximum height inside bore (mm)"] = 1.68
    rib["Molding note"] = "2.2 mm wall; 54% root gauge, tapered top and feathered ends"
    return edge_finish(rib,0.13)


def molded_grip_web(z, side, parent):
    """Short saddle rib, profiled from the actual twisted grip inner wall."""
    surface = ext.Surface()
    sections = []
    for a in ext.steps(math.radians(113),math.radians(193),24):
        t = (a-math.radians(113)) / math.radians(80)
        h = 0.10 + 1.36*min(1,t*4,(1-t)*4)
        angle = a if side == 1 else math.pi-a
        sections.append(surface.ring(ext.handle_point(z+dz,angle,-WALL-rise)
                                     for dz,rise in ((-.57,-.18),(.57,-.18),(.40,h),(-.40,h))))
    for before,after in zip(sections,sections[1:]):
        surface.bridge(before,after,smooth=False)
    for end in (sections[0],sections[-1]):
        surface.face(end,smooth=False)
    rib = attach(surface.object("Drafted grip saddle stiffener",parent.users_collection[0],
                                (M["shell"],)),parent)
    rib["Root thickness (mm)"] = 1.14
    rib["Maximum height inside bore (mm)"] = 1.46
    return edge_finish(rib,0.12)


def molded_seam_profile(name, y0, y1, points, mat, parent):
    """Follow the top longitudinal seam at its inner surface."""
    surface = ext.Surface()
    rings = [surface.ring((x,y,Z+ext.housing_radius(y)-WALL+z) for x,z in points)
             for y in ext.steps(y0,y1,max(1,math.ceil((y1-y0)/2)))]
    for first,last in zip(rings,rings[1:]):
        surface.bridge(first,last,smooth=False)
    surface.face(rings[0],smooth=False)
    surface.face(rings[-1],smooth=False)
    col = parent.users_collection[0] if parent else bpy.context.scene.collection
    return attach(surface.object(name,col,(mat,) if mat else ()),parent)


def molded_knurled_insert(index, y, z, parent, mat):
    """Counter-wound knurls, undercut waist and a continuous threaded bore."""
    surface = ext.Surface()
    angles = ext.steps(0,TAU,144)[:-1]
    rows = [
        (0.00,1.43,0,0), (0.11,1.63,0,0), (0.27,1.72,0,0),
        (0.52,1.72,0,0), (0.72,1.61,0.10,0.05), (0.96,1.61,0.105,0.16),
        (1.20,1.61,0.105,0.27), (1.44,1.61,0.105,0.38),
        (1.55,1.59,0.08,0.43), (1.70,1.45,0,0), (1.97,1.45,0,0),
        (2.09,1.59,0.08,0.42), (2.31,1.61,0.105,0.33),
        (2.54,1.61,0.105,0.23), (2.77,1.61,0.105,0.13),
        (2.98,1.61,0.105,0.04), (3.12,1.55,0.03,0),
        (3.40,1.46,0,0), (3.70,1.38,0,0),
        (3.70,1.11,0,0), (0.17,1.11,0,0), (0.00,1.25,0,0),
    ]
    rings = []
    for d,r,amp,phase in rows:
        points = []
        for a in angles:
            rr = r + amp*math.cos(24*(a-phase))
            points.append((0.11-d,y+rr*math.cos(a),z+rr*math.sin(a)))
        rings.append(surface.ring(points))
    for first,last in zip(rings,rings[1:]+rings[:1]):
        surface.bridge(first,last,smooth=False)
    insert = attach(surface.object(f"Heat-set insert {index:02d} | brass double knurl",
                                   parent.users_collection[0],(mat,)),parent)
    insert["Bore"] = "M2-class, drawn with threaded minor bore"
    insert["Body envelope (mm)"] = "Ø3.44 × 3.70"
    insert["Seat"] = "Cored PC+ABS, 0.04 mm geometric radial clearance"
    pts = []
    for t in ext.steps(0,1,226):
        a = TAU*7.4*t
        pts.append((-.18-3.15*t, y+1.113*math.cos(a), z+1.113*math.sin(a)))
    thread = tube(f"Heat-set insert {index:02d} | internal thread crest",pts,.036,mat,parent,sides=8)
    thread["Thread pitch (mm)"] = round(3.15/7.4,3)


def refine_molded():
    """Molding details that retain the existing PC+ABS outside A-surfaces."""
    left,right = GROUPS["boss_left"],GROUPS["boss_right"]
    right_shell = bpy.data.objects["PC+ABS right clamshell"]
    for side,parent in ((1,left),(-1,right)):
        for y in (-57.5,-44.0,-29.5,-13.0,2.0):
            molded_roof_web(y,side,parent)
        for z in (25.0,44.0,62.0,80.0):
            molded_grip_web(z,side,parent)

    rails = [(-66.1,-49.0),(-45.7,-30.1),(-26.8,-10.8),(-7.5,3.1)]
    locators = [(start,end,False) for start,end in rails]
    locators.extend((a+.28,b-.28,True) for (_,a),(b,_) in zip(rails,rails[1:]))
    for index,(a,b,lug) in enumerate(locators,1):
        if lug:
            section = [(-3.20,-.36),(-2.82,.34),(.37,.56),(1.62,.56),
                       (1.86,.25),(1.86,.01),(.86,-.37)]
            maximum = 2.02
            name = f"Snap-fit detent {index//2:02d} | lead ramp"
        else:
            section = [(-1.95,-.31),(-1.95,.43),(.85,.59),(1.19,.29),
                       (1.19,.02),(.79,-.27)]
            maximum = 1.36
            name = f"Longitudinal tongue {index:02d} | split-line register"
        tongue = molded_seam_profile(name,a,b,section,M["shell"],left)
        tongue["Mating fit"] = "Concealed capture pocket in opposing clamshell"
        p = [(-.12,-.58),(-.12,.83),(maximum,.83),(maximum,-.58)]
        tool = molded_seam_profile("Snap lip pocket tooling",a-.12,b+.12,p,None,None)
        difference(right_shell,tool,"Internal snap/registration groove")
        remove(tool)
        edge_finish(tongue,.075)

    brass = material("Brass | machined heat-set insert", "C49243", .86, .28,
                     **{"Anisotropic": .28})
    fasteners = GROUPS["screws"]
    positions = [(-71.15,163.0,8.1),(-71.15,109.35,7.8),(8.3,161.6,9.5),(7.8,111.1,9.8)]
    for index,(y,z,reach) in enumerate(positions,1):
        boss = bpy.data.objects[f"Blind screw boss left {index}"]
        tool = cyl("Heat-set pilot and relief",(-1.97,y,z),(1,0,0),1.76,4.48,None,None,segments=96)
        difference(boss,tool,"Cored brass insert seat")
        remove(tool)
        boss.name = f"Heat-set boss {index:02d} | PC+ABS cored seat"
        boss["Insert seat diameter (mm)"] = 3.52
        if index in (1,3):
            section = duplicate(boss,boss.name+" | parted",left)
            tool = box("Insert seat half section",(0,y+45,135),(80,90,90),M["section"],None)
            intersect(section,tool,"Reveal embedded brass knurl",transfer=True)
            remove(tool)
            cutaway_variant(boss,section)
        molded_knurled_insert(index,y,z,left,brass)

        boss_r = bpy.data.objects[f"Blind screw boss right {index}"]
        heading = reach-1.17
        spot_r = 1.64 if index in (1,2) else 1.85
        d0,d1 = heading-.73,reach+.44
        relief = cyl("Internal screw-head relief",((d0+d1)/2,y,z),(1,0,0),spot_r,d1-d0,
                     None,None,segments=72)
        difference(boss_r,relief,"Counterbored screw shoulder")
        difference(right_shell,relief,"Closed internal screw relief")
        remove(relief)
        boss_r.name = f"Counterbored pilot post {index:02d} | mounting side"
        old = bpy.data.objects[f"Hidden screw {index} | flange and shank"]
        remove(old)
        screw = lathe(f"M2 shell screw {index:02d} | low-profile flange", (heading,y,z), (-1,0,0),
                      [(0,1.26),(.105,spot_r-.11),(.54,spot_r-.11),(.70,1.18),(.71,1.044),
                       (heading+3.30,1.044),(heading+3.76,.83)], M["nickel"],fasteners,
                      segments=64)
        for j in range(2):
            slot = box("Recessed drive tooling",(heading-.04,y,z),
                       (.68,1.98 if j else .42,.42 if j else 1.98),None,None,.055)
            difference(screw,slot,"Phillips recess")
            remove(slot)
        screw["Hide in cutaway"] = index in (1,3)
    print("FIT drafted rib roots 1.14-1.18 mm; snap pocket nominal side allowance .15 mm; four cored brass inserts")
