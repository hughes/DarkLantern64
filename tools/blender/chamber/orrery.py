"""The Meridian Chamber's solar clock. Dimensions in metres, with Z up."""
from math import cos, pi, sin, tau

from mathutils import Vector

from atelier import Batch, X, Y, Z, collection, light, material


FOOT = 1.2 * Y
CENTER = FOOT + 1.88 * Z


def _marble():
    stone = material("Orrery | Verde antico", (.025, .073, .052), rough=.27)
    nodes, link = stone.node_tree.nodes, stone.node_tree.links.new
    bs = nodes.get("Principled BSDF")
    uv = nodes.new("ShaderNodeTexCoord")
    uv.location = (-940, 230)
    noise = nodes.new("ShaderNodeTexNoise")
    noise.location = (-700, 230)
    noise.inputs["Scale"].default_value = 3.7
    noise.inputs["Detail"].default_value = 6
    noise.inputs["Distortion"].default_value = .58
    link(uv.outputs["Object"], noise.inputs["Vector"])
    veins = nodes.new("ShaderNodeValToRGB")
    veins.location = (-420, 230)
    ramp = veins.color_ramp
    ramp.elements[0].color = (.009, .018, .015, 1)
    ramp.elements[1].color = (.005, .018, .020, 1)
    for at, rgb in ((.34, (.013, .045, .034)), (.46, (.035, .108, .069)),
                    (.468, (.23, .29, .18)), (.473, (.038, .089, .063)),
                    (.55, (.009, .031, .029)), (.59, (.024, .071, .050)),
                    (.602, (.088, .144, .107)), (.61, (.012, .036, .03))):
        ramp.elements.new(at).color = (*rgb, 1)
    link(noise.outputs["Fac"], veins.inputs["Fac"])
    link(veins.outputs["Color"], bs.inputs["Base Color"])
    return stone


def _solar_glass():
    glass = material("Orrery | Fire opal", (1, .25, .022), rough=.25, emission=6)
    nodes, link = glass.node_tree.nodes, glass.node_tree.links.new
    facing = nodes.new("ShaderNodeLayerWeight")
    facing.location = (-735, -160)
    edge = nodes.new("ShaderNodeValToRGB")
    edge.location = (-490, -110)
    edge.color_ramp.elements[0].color = (1, .64, .2, 1)
    edge.color_ramp.elements[1].color = (.9, .066, .003, 1)
    edge.color_ramp.elements.new(.38).color = (1, .27, .028, 1)
    link(facing.outputs["Facing"], edge.inputs["Fac"])
    link(edge.outputs["Color"], nodes.get("Principled BSDF").inputs["Emission Color"])
    return glass


class _Finish:
    def __init__(self):
        self.marble = _marble()
        self.gold = material("Orrery | Raised gilding", (.91, .536, .152), .225, .86, .022, scale=14)
        self.brass = material("Orrery | Chased brass", (.54, .267, .065), .32, .78, .047, scale=9)
        self.bronze = material("Orrery | Cast umber bronze", (.17, .07, .023), .35, .72, .07, scale=11)
        self.ink = material("Orrery | Peacock enamel", (.007, .05, .059), .19, .23)
        self.silver = material("Orrery | Pale electrum", (.74, .66, .48), .25, .76, .025)
        self.lapis = material("Orrery | Lapis lazuli", (.018, .112, .286), .18, .18, .05, scale=32)
        self.jasper = material("Orrery | Red jasper", (.38, .069, .022), .23, .30, .035, scale=45)
        self.sun = _solar_glass()


def _basis(axis):
    u = (X if abs(axis.x) < .95 else Y).cross(axis).normalized()
    return u, axis.cross(u)


def _turn(mesh, center, axis, profile, mat, n=48, closed=False):
    """Turn a sequence of (axial distance, radius) samples around a unit axis."""
    u, v = _basis(axis)
    directions = [u * cos(tau*i/n) + v * sin(tau*i/n) for i in range(n)]
    mesh.strip([[center + h*axis + r*d for d in directions] for h, r in profile], mat, closed)


def _bead(mesh, p, r, mat, n=16):
    profile = [(r*sin(t), r*cos(t)) for t in (pi*(i/n - .5) for i in range(1, n))]
    _turn(mesh, p, Z, profile, mat, n*2)


def _wire(mesh, p, axis, radius, gauge, mat, n=96):
    _turn(mesh, p, axis, [(gauge*sin(i*pi/4), radius + gauge*cos(i*pi/4))
                         for i in range(8)], mat, n, True)


def _cubic(a, b, c, d):
    for i in range(17):
        t = i/16
        s = 1 - t
        yield s**3*a + 3*s*s*t*b + 3*s*t*t*c + t**3*d


def _plinth(coll, m):
    base = Batch()
    # The octagon presents a flat face to the stair and the approaching viewer.
    def octagon(mat, *profile):
        base.lathe(FOOT, profile, mat, 8, pi/8)

    octagon(m.marble, (0, .789), (.016, .807), (.06, .807), (.072, .797), (.082, .765))
    octagon(m.brass, (.071, .791), (.076, .791), (.082, .782), (.086, .754))
    octagon(m.marble, (.085, .687), (.094, .699), (.133, .699), (.148, .683), (.16, .628))
    octagon(m.gold, (.133, .70), (.14, .70), (.149, .681))
    octagon(m.bronze, (.155, .542), (.17, .553), (.195, .55), (.231, .453))
    octagon(m.gold, (.173, .557), (.186, .557), (.19, .548))
    octagon(m.marble, (.223, .45), (.235, .465), (.26, .465), (.28, .44), (.31, .352),
            (.692, .352), (.722, .42), (.759, .455), (.777, .455))
    octagon(m.brass, (.247, .469), (.26, .469), (.274, .451))
    octagon(m.gold, (.292, .395), (.303, .397), (.316, .375))
    octagon(m.gold, (.675, .37), (.685, .385), (.7, .385))
    octagon(m.bronze, (.712, .406), (.739, .45), (.747, .463))
    octagon(m.brass, (.747, .473), (.764, .478), (.78, .463))
    octagon(m.marble, (.779, .454), (.792, .495), (.821, .495), (.835, .47))
    octagon(m.gold, (.818, .496), (.825, .496), (.833, .474))
    base.finish(coll, "Verde antico | three steps and moulded capital", .0018, FOOT)

    relief = Batch()
    for i in range(8):
        angle = i*pi/4
        face = X*cos(angle) + Y*sin(angle)
        across = Z.cross(face)
        corner = FOOT + .354*(cos(pi/8)*face + sin(pi/8)*across)
        relief.lathe(corner, [(.292,.034), (.324,.042), (.349,.022), (.373,.019),
                             (.612,.019), (.634,.024), (.666,.042), (.693,.035)], m.brass, 12)
        for z in (.331, .358, .627, .656):
            _wire(relief, corner + z*Z, Z, .026, .0055, m.gold, 20)
        panel = FOOT + face*(.352*cos(pi/8))
        for side in (-1, 1):
            # Pointed arches, with a second mirrored pair of leaves inside each.
            u = side*across
            start = panel + .102*u + .536*Z
            arch = _cubic(start, start + .077*Z, panel + .05*u + .595*Z, panel + .661*Z)
            relief.path([panel + .321*Z, panel + .102*u + .321*Z, *arch], .006, m.gold, face)
            leaf = _cubic(panel + .338*Z, panel + .013*u + .392*Z,
                          panel + .076*u + .363*Z, panel + .073*u + .458*Z)
            relief.path(leaf, .0042, m.brass, face)
        p = panel + .505*Z
        relief.star(p, .086, m.gold, across, Z, depth=.016)
        _wire(relief, p + .011*face, face, .025, .004, m.brass, 24)
        _bead(relief, p + .012*face, .022, m.lapis if i % 2 else m.jasper, 8)
    relief.finish(coll, "Eight lancets | gilded tracery and stone cabochons", origin=FOOT)


def _cradle(coll, m, u, normal):
    b = Batch()
    b.lathe(FOOT, [(.825,.38), (.846,.39), (.879,.322), (.896,.303), (.899,.217),
                   (.926,.195), (.963,.113), (.99,.092), (1.039,.092)], m.bronze, 64)
    for z, r in ((.851,.38), (.882,.316), (.901,.216), (.966,.113), (1.018,.093)):
        _wire(b, FOOT + z*Z, Z, r, .009, m.gold)
    for i in range(48):
        d = cos(tau*i/48)*X + sin(tau*i/48)*Y
        _bead(b, FOOT + .862*Z + .354*d, .012, m.brass, 5)
    for side in (-1, 1):
        d = side*u
        root = FOOT + .87*Z + .2*d
        bearing = CENTER + .83*(.60*d - .80*Z)
        brace = _cubic(root, root + .2*Z, bearing - .28*d, bearing)
        b.path(brace, .032, m.brass, normal, 12)
        scroll = _cubic(root + .06*d, root + .10*d + .17*Z, bearing - .028*Z, bearing)
        b.path(scroll, .012, m.gold, normal)
        b.rod(bearing - .047*normal, bearing + .047*normal, .046, m.bronze, 24)
        for sign in (-1, 1):
            p = bearing + sign*.046*normal
            _wire(b, p, normal, .036, .006, m.gold, 24)
            _bead(b, p, .021, m.silver, 8)
    b.finish(coll, "Meridian cradle | twin cast volutes", origin=FOOT)


def _band(mesh, axis, r, width, depth, mat):
    # A small chamfer on each of the four edges catches the blue skylight.
    d, w = depth/2, width/2
    c = min(.003, .42*d)
    _turn(mesh, CENTER, axis,
          [(-d, r+w-c), (-d+c, r+w), (d-c, r+w), (d, r+w-c),
           (d, r-w+c), (d-c, r-w), (-d+c, r-w), (-d, r-w+c)], mat, 144, True)


def _graduations(b, m, axis, r, width, depth, divisions):
    u, v = _basis(axis)
    for sign in (-1, 1):
        face = CENTER + sign*depth/2*axis
        for edge in (-1, 1):
            _wire(b, face, axis, r + edge*width*.39, .0037, m.gold, 144)
        for i in range(divisions):
            a = tau*i/divisions
            radial = cos(a)*u + sin(a)*v
            tangent = axis.cross(radial)
            if i % (divisions//12) == 0:
                p = face + r*radial
                if sign < 0:
                    tangent = -tangent
                b.star(p, .38*width, m.gold, radial, tangent, 4, .37, .006)
                _bead(b, p + sign*.005*axis, .109*width, m.jasper if i % (divisions//4) == 0 else m.silver, 5)
                continue
            height = width*(.56 if i % 3 == 0 else .26)
            foot = face + (r + width*.32)*radial
            side = tangent*(.003 if i % 3 == 0 else .0017)
            b.solid([foot - side, foot + side, foot + side - height*radial,
                     foot - side - height*radial], sign*.0014*axis, m.ink)


def _pivots(b, m, axis, inner, outer, hinge):
    """Two opposed trunnions lie along the intersection of consecutive planes."""
    for sign in (-1, 1):
        d = sign*hinge
        p = CENTER + outer*d
        b.rod(CENTER + inner*d, p, .012, m.bronze, 16)
        _turn(b, p, d, [(-.045,.018), (-.039,.026), (-.033,.026), (-.03,.016)], m.gold, 24)
        b.rod(p - .037*axis, p + .037*axis, .042, m.brass, 24)
        for side in (-1, 1):
            q = p + side*.037*axis
            _wire(b, q, axis, .033, .005, m.gold, 28)
            b.rod(q, q + side*.012*axis, .021, m.bronze, 8)
            _bead(b, q + side*.012*axis, .013, m.gold, 8)


def _planets(coll, m, axis):
    b = Batch()
    for angle, radius, stone in ((.70,.077,m.lapis), (2.94,.062,m.jasper),
                                 (4.47,.042,m.silver), (5.88,.029,m.lapis)):
        # Place each moon on the tilted track by its apparent position from the nave.
        x, z = cos(angle), sin(angle)
        radial = Vector((x, -(x*axis.x + z*axis.z)/axis.y, z)).normalized()
        p = CENTER + .453*radial
        tangent = axis.cross(radial)
        _bead(b, p, radius, stone, 22)
        _wire(b, p, tangent, radius, .003, m.gold, 48)
        for sign in (-1, 1):
            _bead(b, p + sign*radius*tangent, .012, m.gold, 8)
        if stone == m.lapis and radius > .05:
            _wire(b, p, tangent, radius*1.21, .003, m.silver, 48)
    b.finish(coll, "Four moons | lapis, jasper and electrum", origin=CENTER)


def _sun(coll, m, track):
    axis = Vector((.11, -1, .105)).normalized()
    u, v = _basis(axis)
    b = Batch()
    hinge = track.cross(axis).normalized()
    b.rod(CENTER - .453*hinge, CENTER + .453*hinge, .007, m.brass, 12)
    for sign in (-1, 1):
        _bead(b, CENTER + sign*.453*hinge, .023, m.gold, 10)
    _wire(b, CENTER, axis, .151, .008, m.gold)
    _wire(b, CENTER, axis, .194, .003, m.brass)
    # Folded, swept blades of alternating lengths form the solar corona.
    for i in range(32):
        a = tau*i/32
        d = u*cos(a) + v*sin(a)
        t = axis.cross(d)
        length = (.33, .207, .261, .207)[i % 4]
        w = .016 if i % 2 == 0 else .009
        p = CENTER + .121*d
        q = CENTER + .172*d + .008*t
        tip = CENTER + length*d - .009*t
        b.add([p, q-w*t, q+w*t, q+.014*axis, q-.014*axis, tip],
              [(0,1,3), (0,3,2), (0,2,4), (0,4,1), (5,3,1), (5,2,3),
               (5,4,2), (5,1,4)], m.gold if i % 2 == 0 else m.brass)
        if i % 4 == 0:
            _bead(b, tip, .009, m.silver, 6)
    b.finish(coll, "Solar escapement | thirty-two rays", origin=CENTER).visible_shadow = False
    core = Batch()
    _bead(core, CENTER, .137, m.sun, 40)
    globe = core.finish(coll, "Lamp | amber solar glass", origin=CENTER)
    globe.data.polygons.foreach_set("use_smooth", [True] * len(globe.data.polygons))
    globe.visible_shadow = False
    light(coll, "Lamp | heart of the armillary", CENTER, 55, (1, .358, .076), .11)


def build():
    coll = collection("07 | The armillary")
    m = _Finish()
    _plinth(coll, m)
    # Each gimbal has its origin at the common centre for manual posing.
    meridian = Vector((.259, -.966, 0)).normalized()
    _cradle(coll, m, Z.cross(meridian), meridian)
    rings = [
        ("I | Meridian", meridian, .83, .066, .042, 180),
        ("II | Ecliptic", Vector((.584, -.392, -.711)).normalized(), .737, .049, .033, 144),
        ("III | Equinoctial", Vector((-.619, -.546, -.563)).normalized(), .652, .037, .027, 120),
        ("IV | Lunar nodes", Vector((.18, -.545, .817)).normalized(), .567, .024, .018, 0),
        ("V | Planetary track", Vector((.456, -.856, -.24)).normalized(), .453, .010, .01, 0),
    ]
    for i, (name, axis, r, width, depth, ticks) in enumerate(rings):
        b = Batch()
        if ticks:
            _band(b, axis, r, width, depth, m.brass)
            _graduations(b, m, axis, r, width, depth, ticks)
        elif i == 3:
            _band(b, axis, r, width, depth, m.ink)
            for sign in (-1, 1):
                _wire(b, CENTER, axis, r + sign*width/2, .006, m.gold, 120)
        else:
            _wire(b, CENTER, axis, r, .007, m.gold, 120)
        if i + 1 < len(rings):
            hinge = axis.cross(rings[i+1][1]).normalized()
            _pivots(b, m, axis, rings[i+1][2], r, hinge)
        if i == 0:
            b.lathe(CENTER, [(.855,.028), (.87,.049), (.888,.032), (.92,.021), (.969,.002)], m.gold, 16)
            _bead(b, CENTER + .906*Z, .032, m.lapis, 12)
        b.finish(coll, name, origin=CENTER)
    track = rings[-1][1]
    _planets(coll, m, track)
    _sun(coll, m, track)
    return coll
