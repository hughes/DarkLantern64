"""The Meridian gate, a hinged pair of doors for the north landing.

Run build() inside Blender. Dimensions are metres. In the construction plane
x points out from the centre seam, z is world height and d measures relief
towards the visitor from the wall at y = 9. The two leaves turn about Z.
"""
from math import acos, atan2, cos, hypot, pi, sin, sqrt, tau

import bpy


SPRING = 2.25
OFFSET = 0.45  # The right arc is struck from a centre on the left of the seam.
SEAM = 0.008


def _finish(name, low, high, metal=0.0, rough=0.72, wood=False):
    mat = bpy.data.materials.new("Meridian / " + name)
    mat.diffuse_color = (*high, 1)
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    link = mat.node_tree.links.new
    bsdf = nodes.get("Principled BSDF")
    bsdf.inputs["Metallic"].default_value = metal
    bsdf.inputs["Roughness"].default_value = rough

    def node(kind, x, y):
        n = nodes.new(kind)
        n.location = (x, y)
        return n

    # Object coordinates stay in metres and move with each leaf.
    coords = node("ShaderNodeTexCoord", -1180, 100).outputs["Object"]
    if wood:
        grain = node("ShaderNodeVectorMath", -980, 100)
        grain.operation = "MULTIPLY"
        grain.inputs[1].default_value = (8.5, 5, 0.48)
        link(coords, grain.inputs[0])
        coords = grain.outputs[0]

    def noise(scale, y):
        n = node("ShaderNodeTexNoise", -740, y)
        n.inputs["Scale"].default_value = scale
        n.inputs["Detail"].default_value = 4.0
        n.inputs["Roughness"].default_value = 0.65
        n.inputs["Distortion"].default_value = 0.48 if wood else 0.15
        link(coords, n.inputs["Vector"])
        return n.outputs["Fac"]

    ramp = node("ShaderNodeValToRGB", -475, 200)
    for stop, t, rgb in zip(ramp.color_ramp.elements, (0.27, 0.72), (low, high)):
        stop.position = t
        stop.color = (*rgb, 1)
    link(noise(5 if wood else 13 if metal else 4, 200), ramp.inputs[0])
    link(ramp.outputs[0], bsdf.inputs["Base Color"])
    bump = node("ShaderNodeBump", -385, -155)
    bump.inputs["Strength"].default_value = 0.24 if metal else 0.36
    bump.inputs["Distance"].default_value = 0.0014 if metal or wood else 0.004
    link(noise(17 if wood else 66 if metal else 120, -180), bump.inputs["Height"])
    link(bump.outputs[0], bsdf.inputs["Normal"])
    return mat


def _materials():
    return {
        "ashlar": _finish("Smoke limestone", (.13, .12, .11), (.39, .35, .29)),
        "trim": _finish("Honed stone", (.22, .20, .17), (.52, .47, .39)),
        "slate": _finish("Blue basalt", (.041, .046, .052), (.16, .18, .19)),
        "wood": _finish("Black walnut", (.041, .012, .006), (.24, .071, .026), rough=.49, wood=True),
        "heart": _finish("Oiled heartwood", (.026, .008, .004), (.14, .038, .012), rough=.43, wood=True),
        "iron": _finish("Hammered iron", (.012, .014, .021), (.078, .085, .10), .81, .39),
        "enamel": _finish("Peacock enamel", (.003, .019, .027), (.014, .096, .111), .32, .26),
        "bronze": _finish("Weathered bronze", (.036, .074, .066), (.32, .126, .037), .76, .42),
        "brass": _finish("Chased brass", (.22, .082, .016), (.78, .41, .091), .84, .33),
        "gold": _finish("Burnished high points", (.61, .246, .045), (.98, .73, .28), .77, .26),
    }


class _Parts:
    """Small solids share one editable mesh per assembly, including its material slots."""

    def __init__(self):
        self.verts = []
        self.faces = []
        self.finishes = []

    def _add(self, key, verts, faces):
        start = len(self.verts)
        self.verts.extend(verts)
        for face in faces:
            self.faces.append(tuple(i + start for i in face))
            self.finishes.append(key)

    def poly(self, key, outline, back, front):
        """Extrude an x,z profile. The front may also be a depth per vertex."""
        n = len(outline)
        if isinstance(front, (float, int)):
            front = [front] * n
        if sum(x * outline[(i+1) % n][1] - z * outline[(i+1) % n][0]
               for i, (x, z) in enumerate(outline)) < 0:
            outline, front = outline[::-1], front[::-1]
        verts = [(x, back, z) for x, z in outline]
        verts += [(x, d, z) for (x, z), d in zip(outline, front)]
        faces = [range(n-1, -1, -1), range(n, n*2)]
        for i in range(n):
            j = (i+1) % n
            faces.append((i, j, j+n, i+n))
        self._add(key, verts, faces)

    def box(self, key, x0, x1, z0, z1, back, front):
        self.poly(key, [(x0, z0), (x1, z0), (x1, z1), (x0, z1)], back, front)

    def bar(self, key, a, b, width, back, front):
        x, z = a
        u, v = b
        ratio = width / (2 * hypot(v-z, u-x))
        dx, dz = (v-z)*ratio, (x-u)*ratio
        self.poly(key, [(x+dx, z+dz), (u+dx, v+dz), (u-dx, v-dz), (x-dx, z-dz)], back, front)

    def lathe(self, key, x, d, profile, sides=16, vertical=True):
        # Profile is a sequence of axis position, radius pairs. For a stud
        # the axis is depth, and the second coordinate of the centre is Z.
        verts, faces = [], [range(sides-1, -1, -1)]
        for t, r in profile:
            for i in range(sides):
                u, v = r*cos(tau*i/sides), r*sin(tau*i/sides)
                verts.append((x+u, d-v, t) if vertical else (x+u, t, d+v))
        for row in range(len(profile)-1):
            for i in range(sides):
                a, b = row*sides+i, row*sides+(i+1) % sides
                faces.append((a, b, b+sides, a+sides))
        faces.append(range(len(verts)-sides, len(verts)))
        self._add(key, verts, faces)

    def stud(self, key, x, z, d, r):
        self.lathe(key, x, z, [(d-.003, r), (d+r*.24, r), (d+r*.71, r*.57)], 8, False)

    def pull(self, x, d, z, radius, section):
        verts, faces = [], []
        n, m = 40, 10
        for i in range(n):
            angle = tau*i/n
            for j in range(m):
                a = tau*j/m
                r = radius + section*cos(a)
                verts.append((x+r*cos(angle), d+section*sin(a), z+r*sin(angle)))
                u, v = i*m, (i+1) % n*m
                k = (j+1) % m
                faces.append((u+j, v+j, v+k, u+k))
        self._add("brass", verts, faces)

    def publish(self, coll, mats, name, sign, parent=None, bevel=0.0):
        hinge = (1.17, .078, .54) if parent else (0, 0, 0)
        x0, d0, z0 = hinge
        mesh = bpy.data.meshes.new(name)
        verts = [(sign*(x-x0), d0-d, z-z0) for x, d, z in self.verts]
        faces = self.faces if sign == 1 else [f[::-1] for f in self.faces]
        mesh.from_pydata(verts, [], faces)
        slots = {}
        for key in dict.fromkeys(self.finishes):
            slots[key] = len(mesh.materials)
            mesh.materials.append(mats[key])
        mesh.polygons.foreach_set("material_index", [slots[k] for k in self.finishes])
        mesh.update()
        obj = bpy.data.objects.new(name, mesh)
        coll.objects.link(obj)
        if parent:
            obj.parent = parent
        else:
            obj.location.y = 9
        if bevel:
            mod = obj.modifiers.new("Worn edges", "BEVEL")
            mod.width = bevel
            mod.segments = 2
            mod.limit_method = "ANGLE"
            mod.harden_normals = True


def _arch(r, start=0, end=1, steps=24, seam=0):
    stop = acos((OFFSET+seam)/r)
    angles = (stop*(start+(end-start)*i/steps) for i in range(steps+1))
    return [(r*cos(a)-OFFSET, SPRING+r*sin(a)) for a in angles]


def _band(parts, key, lo, hi, back, front, **kwargs):
    parts.poly(key, _arch(hi, **kwargs) + _arch(lo, **kwargs)[::-1], back, front)


def _surround():
    blocks, carving, details = _Parts(), _Parts(), _Parts()
    for i in range(6):
        z = .54 + (SPRING-.54)*i/6
        blocks.box("ashlar", 1.19, 1.76, z+.002, z+.281, .01, .177)
    for r0, r1, key, d in (
            (1.64, 1.714, "slate", .19), (1.657, 1.676, "brass", .204),
            (1.702, 1.825, "ashlar", .266), (1.722, 1.803, "trim", .312),
            (1.738, 1.79, "trim", .33), (1.825, 1.885, "slate", .214),
            (1.881, 1.90, "brass", .258), (2.084, 2.215, "slate", .239),
            (2.098, 2.18, "ashlar", .302), (2.118, 2.157, "trim", .334)):
        _band(carving, key, r0, r1, .01, d)
        if r0 < 1.70:
            carving.box(key, r0-OFFSET, r1-OFFSET, .54, SPRING, .018, d)

    for i in range(13):
        _band(blocks, "ashlar" if i % 3 else "trim", 1.895, 2.088, .01, .247,
              start=(i+.018)/13, end=(i+.982)/13, steps=3)
        a = (i+.5)/13 * acos(OFFSET/1.99)
        x, z = 1.99*cos(a)-OFFSET, SPRING+1.99*sin(a)
        dx, dz = .074*cos(a), .074*sin(a)
        if i % 2 == 0:
            details.poly("bronze", [(x+dx, z+dz), (x-dz*.62, z+dx*.62),
                                    (x-dx, z-dz), (x+dz*.62, z-dx*.62)], .241, .257)
            details.stud("brass", x, z, .257, .019)
    for x, z in _arch(1.853, start=.015, end=.955, steps=23):
        details.stud("brass", x, z, .214, .014)

    # Clustered colonnettes, with separate turned bases and foliate capitals.
    for z0, z1, left, right, d, key in (
            (.54, .66, 1.155, 1.836, .417, "slate"), (.66, .725, 1.172, 1.812, .392, "ashlar"),
            (.725, .765, 1.19, 1.79, .366, "trim"), (2.126, 2.165, 1.19, 1.776, .35, "trim"),
            (2.165, 2.219, 1.16, 1.806, .396, "ashlar"), (2.219, SPRING, 1.149, 1.817, .412, "trim")):
        blocks.box(key, left, right, z0, z1, .01, d)
    for x, d, r in ((1.306, .288, .078), (1.491, .23, .059), (1.672, .285, .089)):
        profile = [(.754, 1.43), (.798, 1.43), (.816, 1.17), (.854, 1.17),
                   (.889, 1.01), (1.862, .93), (1.915, .98), (1.935, 1.16),
                   (1.962, 1.16), (1.98, 1), (2.04, 1.14), (2.104, 1.44), (2.14, 1.44)]
        carving.lathe("slate" if x == 1.491 else "trim", x, d, [(z, m*r) for z, m in profile])
        for z in (.831, 1.94):
            details.lathe("brass", x, d, [(z, 1.17*r), (z+.008, 1.23*r), (z+.019, 1.17*r)])
        for k in (-1, 0, 1):
            u = x + k*.85*r
            details.poly("ashlar", [(x+k*r*.4, 1.97), (u-r*.31, 2.055), (u, 2.118),
                                     (u+r*.31, 2.055)], d+.44*r, d+(1.54-.27*abs(k))*r)
    return blocks, carving, details


def _timber():
    oak, trim = _Parts(), _Parts()
    top = _arch(1.636, seam=SEAM)
    oak.poly("heart", [(SEAM, .552), (1.186, .552)] + top, .01, .044)
    for i in range(7):
        left, right = .012+i*.167, .012+i*.167+.163
        curve = []
        for j in range(5):
            x = right+(left-right)*j/4
            curve.append((x, SPRING + sqrt(1.633**2-(x+OFFSET)**2)))
        oak.poly("wood" if i % 3 else "heart", [(left, .56), (right, .56)] + curve, .043, .062)
    _band(oak, "heart", 1.525, 1.633, .058, .094, seam=SEAM)
    _band(trim, "brass", 1.544, 1.559, .092, .102, seam=SEAM)
    for x0, x1 in ((SEAM, .104), (1.075, 1.183)):
        high = SPRING if x0 > 1 else SPRING + sqrt(1.53**2-(x0+OFFSET)**2)
        oak.box("heart", x0, x1, .553, high, .043, .093)
        trim.box("brass", x0+.014, x0+.028, .57, high, .09, .101)
    for lo, hi in ((.555, .728), (1.653, 1.766)):
        oak.box("heart", .104, 1.075, lo, hi, .055, .093)
    for x in (.346, .836):
        # Stepped panel mouldings enclose recessed quarter-sawn boards.
        for half, inset, key, d in ((.236, 0, "wood", .088), (.205, .032, "bronze", .093),
                                    (.189, .048, "heart", .098), (.165, .074, "wood", .102)):
            oak.box(key, x-half, x+half, .739+inset, 1.638-inset, .06, d)
        trim.poly("heart", [(x, .846), (x-.146, 1.17), (x, 1.517), (x+.146, 1.17)], .1, .112)
        trim.stud("brass", x, 1.17, .112, .034)

    # Paired blind lancets in the crown, backed by dark enamel.
    for w, z0, z1, key, d in ((.238, 2.96, 3.551, "heart", .09),
                               (.206, 2.995, 3.511, "brass", .097),
                               (.184, 3.015, 3.469, "iron", .103),
                               (.169, 3.03, 3.443, "enamel", .107)):
        x = .366
        oak.poly(key, [(x-w, z0), (x+w, z0), (x+w, z1-w), (x+.66*w, z1-.45*w),
                       (x, z1), (x-.66*w, z1-.45*w), (x-w, z1-w)], .06, d)
    for dx in (-.11, -.055, 0, .055, .11):
        trim.box("iron", .357+dx, .375+dx, 3.018, 3.451-.8*abs(dx), .103, .119)
    for z in (3.108, 3.249):
        trim.box("bronze", .185, .547, z-.009, z+.009, .097, .127)
        trim.stud("gold", .366, z, .127, .013)
    return oak, trim


def _ironwork():
    plates, fittings = _Parts(), _Parts()
    plates.box("iron", .015, 1.176, .568, .713, .089, .111)
    for z in (.579, .69):
        plates.box("brass", .025, 1.166, z, z+.012, .108, .12)
    for i in range(10):
        fittings.stud("bronze", .083+i*.114, .639, .111, .022)
    for z in (.784, 1.716, 2.224):
        outline = [(1.187, .062), (1.087, .062), (1.027, .036), (.823, .03),
                   (.756, .074), (.718, .048), (.596, 0)]
        strap = [(x, z+t) for x, t in outline] + [(x, z-t) for x, t in outline[-2::-1]]
        plates.poly("iron", strap, .058, .127)
        plates.box("bronze", .723, 1.132, z-.009, z+.009, .125, .135)
        for x in (.754, .945, 1.087):
            fittings.stud("brass", x, z, .135, .021 if x != .945 else .013)
        fittings.lathe("iron", 1.158, .131, [(z-.096, .035), (z+.096, .035)], 12)
        for t in (-.085, .066):
            fittings.lathe("brass", 1.158, .131, [(z+t, .039), (z+t+.019, .039)], 12)

    x = .296
    plates.poly("bronze", [(x, 1.246), (x-.108, 1.369), (x-.081, 1.489),
                           (x-.11, 1.546), (x, 1.669), (x+.11, 1.546),
                           (x+.081, 1.489), (x+.108, 1.369)], .093, .129)
    for z in (1.31, 1.616):
        fittings.stud("gold", x, z, .129, .018)
    fittings.lathe("brass", x, 1.523, [(.125, .068), (.143, .068), (.172, .044),
                                       (.228, .044), (.239, .033)], 16, False)
    fittings.stud("gold", x, 1.523, .239, .022)
    fittings.pull(x, .202, 1.413, .11, .022)
    return plates, fittings


def _compass():
    """Each leaf carries half the wind rose, including the central boss."""
    dial, facets = _Parts(), _Parts()
    z = 2.364

    def polar(r, a):
        return (SEAM+r*cos(a), z+r*sin(a))

    def arc(r):
        return [polar(r, pi*(i/48-.5)) for i in range(49)]

    dial.poly("iron", arc(.711), .058, .137)
    dial.poly("enamel", arc(.638), .135, .147)
    for outer, inner, d, key in ((.707, .678, .158, "bronze"), (.684, .663, .166, "brass"),
                                 (.663, .587, .155, "iron"), (.595, .567, .174, "gold"),
                                 (.533, .521, .157, "brass"), (.33, .321, .155, "brass")):
        dial.poly(key, arc(outer)+arc(inner)[::-1], .135, d)
    for i in range(-11, 12):
        a = tau*i/48
        if i % 3 == 0:
            u, v = polar(.628, a)
            facets.stud("gold", u, v, .155, .021)
        else:
            facets.bar("brass", polar(.606, a), polar(.645, a), .011, .154, .163)
    # Separate wedge faces catch the light on opposite sides of each point.
    for i in range(-2, 3):
        a = pi*i/4
        tip = polar(.56 if i % 2 == 0 else .415, a)
        for side in (-1, 1):
            if abs(i) == 2 and i*side > 0:
                continue
            edge = polar(.192, a+side*pi/8)
            facets.poly("gold" if side > 0 else "brass", [(SEAM, z), edge, tip],
                        .146, [.218, .168, .172])
    for r, d, key in ((.133, .224, "bronze"), (.112, .234, "gold"),
                      (.094, .241, "brass"), (.075, .253, "enamel")):
        facets.poly(key, arc(r), .194, d)
    return dial, facets


def build():
    """Add the gate without touching lights, the camera or the active scene selection."""
    coll = bpy.data.collections.new("05 | Meridian gate")
    bpy.context.scene.collection.children.link(coll)
    mats = _materials()
    stone = _surround()
    leaf = (*_timber(), *_ironwork(), *_compass())
    for sign, side in ((-1, "West"), (1, "East")):
        for part, title, bevel in zip(stone, ("Voussoirs", "Mouldings and shafts", "Gilded carvings"),
                                      (.006, .003, .001)):
            part.publish(coll, mats, side+" / "+title, sign, bevel=bevel)
        pivot = bpy.data.objects.new(side+" / Door hinge", None)
        pivot.empty_display_type = "PLAIN_AXES"
        pivot.empty_display_size = .15
        pivot.location = (sign*1.17, 9-.078, .54)
        coll.objects.link(pivot)
        for part, title, bevel in zip(leaf, ("Walnut joinery", "Beading and grille", "Strap hinges",
                                             "Ring and rivets", "Meridian dial", "Wind rose"),
                                      (.003, .001, .002, .0008, .002, .0009)):
            part.publish(coll, mats, side+" / "+title, sign, pivot, bevel)
    crown = _Parts()
    crown.poly("trim", [(-.156, 4.243), (0, 4.469), (.156, 4.243),
                        (.104, 4.005), (0, 3.879), (-.104, 4.005)], .021, .351)
    crown.poly("bronze", [(0, 3.954), (.113, 4.212), (0, 4.403), (-.113, 4.212)], .344, .368)
    crown.poly("gold", [((.027 if i%2 else .087)*cos(i*pi/8),
                         4.195+(.043 if i%2 else .165)*sin(i*pi/8)) for i in range(16)], .365, .389)
    crown.stud("enamel", 0, 4.195, .389, .033)
    crown.publish(coll, mats, "Zenith / Keystone", 1, bevel=.002)
    return coll
