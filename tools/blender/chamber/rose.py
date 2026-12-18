"""The star rose. All drawings use metres on the XZ plane, viewed from the nave."""
from math import atan2, cos, hypot, pi, sin, sqrt, tau

import bpy

if __package__:
    from .atelier import Batch, X, Y, Z, collection, material
else:
    from atelier import Batch, X, Y, Z, collection, material


CENTER = (0, 9.18, 7.28)
HALF = pi / 12
OCULUS = 1.864
RADIUS = .284
STEPS = 32  # shared tessellation along the roundels and their spandrels

# Camera radiance in scene-linear RGB. Dark glass frames the pale lights.
COLOURS = {
    "Midnight": (.025, .055, .23),
    "Lapis": (.055, .19, 1.19),
    "Cobalt": (.075, .36, 2.6),
    "Azure": (.095, .85, 3.8),
    "Glacier": (.54, 2.38, 5.0),
    "Silver": (2.6, 4.0, 5.25),
    "Peacock": (.025, .84, 1.04),
    "Turquoise": (.095, 1.9, 2.08),
    "Ivory": (5.45, 4.05, 2.0),
    "Honey": (4.25, 1.43, .115),
    "Garnet": (2.20, .075, .045),
}


def glass(name, rgb):
    """Let the moon pass through the panes. The raised leads and stone cast shadows."""
    mat = bpy.data.materials.new("Rose glass | " + name)
    mat.use_nodes = True
    mat.diffuse_color = (*(v / max(1, *rgb) for v in rgb), 1)
    nodes = mat.node_tree.nodes
    nodes.clear()
    link = mat.node_tree.links.new

    def node(kind, x, y):
        n = nodes.new("ShaderNode" + kind)
        n.location = x, y
        return n

    # Subtle variations in thickness across the hand-blown sheets.
    coord = node("TexCoord", -960, 100)
    ripple = node("TexNoise", -740, 100)
    ripple.inputs["Scale"].default_value = 14
    ripple.inputs["Detail"].default_value = 4
    ripple.inputs["Distortion"].default_value = .6
    link(coord.outputs["Object"], ripple.inputs["Vector"])
    value = node("MapRange", -510, 100)
    for i, v in enumerate((.22, .78, .66, 1.34), 1):
        value.inputs[i].default_value = v
    link(ripple.outputs["Fac"], value.inputs[0])
    lit = node("Emission", -265, 30)
    lit.inputs["Color"].default_value = (*rgb, 1)
    link(value.outputs[0], lit.inputs["Strength"])
    clear = node("BsdfTransparent", -265, 200)
    # Filter the shafts through the coloured panes. The lead stays opaque.
    clear.inputs["Color"].default_value = (*(.12 + .84 * v / max(rgb) for v in rgb), 1)
    path = node("LightPath", -265, 550)
    mix = node("MixShader", -20, 200)
    seen=node("Math",-260,540)
    seen.operation="MAXIMUM"
    link(path.outputs["Is Camera Ray"],seen.inputs[0])
    link(path.outputs["Is Glossy Ray"],seen.inputs[1])
    link(seen.outputs[0], mix.inputs[0])
    link(clear.outputs[0], mix.inputs[1])
    link(lit.outputs[0], mix.inputs[2])
    link(mix.outputs[0], node("OutputMaterial", 210, 200).inputs["Surface"])
    return mat


def polar(r, a, offset=(0, 0)):
    return offset[0] + r * cos(a), offset[1] + r * sin(a)


def point(p, depth=0):
    return p[0], CENTER[1] - depth, CENTER[2] + p[1]


def circle(r, n=144, center=(0, 0)):
    return [polar(r, tau * i / n, center) for i in range(n)]


class Rose:
    def __init__(self):
        self.panes, self.leads, self.tracery = Batch(), Batch(), Batch()
        self.arch, self.inlay = Batch(), Batch()
        self.glass = {k: glass(k, v) for k, v in COLOURS.items()}
        self.lead = material("Rose | Blackened lead", (.028, .031, .04), .38, .59)
        self.gold = material("Rose | Burnished leaf", (.69, .39, .089), .32, .84, .09)
        self.brass = material("Rose | Old bronze", (.285, .132, .043), .39, .72, .14)
        self.ashlar = [
            material("Rose | " + name, col, .71, grain=.34, scale=3.3, variation=.34)
            for name, col in (("Dove limestone", (.39, .358, .315)),
                              ("Pearl limestone", (.48, .448, .393)),
                              ("Blue limestone", (.275, .282, .3)),
                              ("Shadow course", (.108, .113, .134)))
        ]

    def pane(self, path, tint):
        """Make a single planar piece, collapsing any coincident points at a cusp."""
        pts = []
        for p in path:
            if not pts or hypot(p[0] - pts[-1][0], p[1] - pts[-1][1]) > 1e-6:
                pts.append(p)
        if hypot(pts[0][0] - pts[-1][0], pts[0][1] - pts[-1][1]) < 1e-6:
            pts.pop()
        area = sum(x * v - z * u for (x, z), (u, v) in zip(pts, pts[1:] + pts[:1]))
        if area < 0:
            pts.reverse()
        self.panes.add([point(p) for p in pts], [tuple(range(len(pts)))], self.glass[tint])

    def rail(self, path, width=.006, *, stone=False, loop=False):
        """Sweep a pitched came or a shouldered stone fillet along the drawing."""
        if stone:
            profile = [(-1, -.015), (1, -.015), (1, .014), (.72, .027),
                       (.72, .037), (0, .050), (-.72, .037), (-.72, .027), (-1, .014)]
            batch, mat = self.tracery, self.ashlar[0]
        else:
            profile = [(-1, -.004), (1, -.004), (1, .006), (0, .010), (-1, .006)]
            batch, mat = self.leads, self.lead
        rings = []
        for i, (x, z) in enumerate(path):
            a = path[i-1] if i or loop else path[0]
            b = path[(i+1) % len(path)] if i+1 < len(path) or loop else path[-1]
            dx, dz = b[0] - a[0], b[1] - a[1]
            k = width / hypot(dx, dz)
            rings.append([point((x + s*k*dz, z - s*k*dx), d) for s, d in profile])
        batch.strip(rings, mat, loop)

    def band(self, a, b, cuts, tints):
        """Divide a curved strip into individually leaded panes at selected knots."""
        for i, (lo, hi) in enumerate(zip(cuts, cuts[1:])):
            self.pane(a[lo:hi+1] + b[lo:hi+1][::-1], tints[i % len(tints)])
            if lo:
                self.rail([a[lo], b[lo]])

    def compass(self):
        # Eight folded rays, alternating long and short. A sixteen-piece crown
        # of small blue kites fits between the sun and the stone hub.
        self.pane(circle(.085, 16), "Garnet")
        self.rail(circle(.085, 16), .011, loop=True)
        for i in range(8):
            axis = i * tau / 8
            for side in (-1, 1):
                def at(r, t):
                    return polar(r, axis + side * t * pi / 8)
                a, b = at(.085, 0), at(.085, 1)
                tip, valley = at(.475 if i % 2 == 0 else .365, 0), at(.19, 1)
                notch, outer = at(.365, 1), at(.57, 1)
                ridge = at(.463, .60)
                self.pane([a, b, valley, tip], "Honey" if side < 0 else "Ivory")
                self.pane([tip, valley, notch, ridge], "Midnight" if side < 0 else "Lapis")
                self.pane([notch, ridge, outer], "Turquoise" if side < 0 else "Glacier")
                self.pane([tip, ridge, outer, at(.57, .5), at(.57, 0)], "Cobalt")
                self.rail([tip, valley, notch, ridge, tip], .008)
                self.rail([ridge, outer])
                if side > 0:
                    self.rail([a, tip, at(.57, 0)], .008)
                    self.rail([b, valley])
                    self.rail([notch, outer])
        self.rail(circle(.57, 96), .037, stone=True, loop=True)
        self.inlay.ring(point((0, 0), .049), .57, .009, self.gold, Y, 96, 6)

    def lancet(self, i, side):
        """One half of a lancet. The outer edge follows its neighbour's oculus."""
        axis = i * pi / 6
        # Radius, angle of the stone rib and two interior leaves as fractions
        # of that angle. Narrow waists fold the centre into a chain of diamonds.
        knots = [
            (.57, .130, .18, .55), (.695, .176, .41, .67), (.82, .198, .09, .54),
            (.97, .201, .26, .59), (1.13, .190, .46, .72), (1.28, .170, .26, .59),
            (1.43, .148, .07, .49), (OCULUS-RADIUS, .121, .24, .62),
        ]
        rows = [(r, h, f, g, HALF) for r, h, f, g in knots]
        for j in range(1, STEPS//2+1):
            t = pi - j * tau / STEPS
            x, z = polar(RADIUS, t, (OCULUS, 0))
            r = hypot(x, z)
            h = .121 * (OCULUS + RADIUS - r) / (2 * RADIUS)
            rows.append((r, h, .30, .65, HALF - atan2(z, x)))

        def at(r, angle):
            return polar(r, axis + side * angle)

        spine, leaf, light, rib, fillet, border = [], [], [], [], [], []
        for r, h, f, g, edge in rows:
            spine.append(at(r, 0))
            leaf.append(at(r, f * h))
            light.append(at(r, g * h))
            rib.append(at(r, h))
            fillet.append(at(r, .56*h + .44*edge))
            border.append(at(r, edge))
        even = i % 2 == 0
        self.band(spine, leaf, [0, 2, 4, 6, 11, 16, 23],
                  ["Honey", "Silver" if side == 1 else "Glacier", "Turquoise",
                   "Ivory" if even else "Glacier", "Glacier", "Lapis"])
        self.band(leaf, light, [0, 1, 3, 5, 7, 13, 23],
                  ["Cobalt", "Azure", "Lapis" if even else "Peacock", "Azure", "Turquoise", "Azure"])
        self.band(light, rib, [0, 2, 4, 6, 11, 23],
                  ["Azure", "Glacier", "Turquoise", "Glacier", "Cobalt"])
        self.band(rib, fillet, [0, 3, 6, 10, 15, 20, 23],
                  ["Midnight", "Lapis", "Cobalt", "Midnight", "Azure", "Lapis"])
        self.band(fillet, border, [0, 2, 4, 6, 7, 12, 17, 21, 23],
                  ["Lapis", "Peacock", "Azure", "Honey" if even else "Garnet",
                   "Cobalt", "Lapis", "Peacock", "Glacier"])
        for curve in (leaf, light, fillet):
            self.rail(curve)
        if side > 0:
            self.rail(spine, .007)
            self.rail(border[:8], .009)
        self.rail(rib, .026, stone=True)

    def quatrefoil(self, i):
        axis = i * pi / 6 + HALF
        center = polar(OCULUS, axis)
        self.rail(circle(RADIUS, STEPS, center), .022, stone=True, loop=True)
        clover, heart = [], []
        for arm in range(4):
            a = axis + arm*pi/2
            for side in (-1, 1):
                inner, leaf, lobes, rim = [], [], [], []
                for j in range(STEPS//8+1):
                    t = j * tau / STEPS
                    angle = a + side*t
                    # Four intersecting circular arcs produce genuine cusps.
                    r = .120*cos(t) + sqrt(.091**2 - (.120*sin(t))**2)
                    inner.append(polar(.058, angle, center))
                    leaf.append(polar(.084 + .072*cos(2*t), angle, center))
                    lobes.append(polar(r, angle, center))
                    rim.append(polar(RADIUS, angle, center))
                self.pane(inner + leaf[::-1], "Silver" if side > 0 else "Glacier")
                self.pane(leaf + lobes[::-1], "Peacock" if arm % 2 else "Azure")
                self.band(lobes, rim, [0, 2, 4], ["Lapis", "Garnet" if (i+arm) % 3 == 0 else "Cobalt"])
                self.rail(leaf, .004)
                if side < 0:
                    self.rail([inner[0], leaf[0], lobes[0], rim[0]], .004)
                    clover.extend(lobes[:0:-1])
                    heart.extend(inner[:0:-1])
                    self.rail([inner[-1], leaf[-1], lobes[-1], rim[-1]])
                else:
                    clover.extend(lobes[:-1])
                    heart.extend(inner[:-1])
        self.rail(clover, .012, stone=True, loop=True)
        self.pane(heart, "Honey" if i % 2 else "Garnet")
        self.rail(heart, .007, loop=True)

    def jewels(self):
        # A final necklace of alternating lozenges locks the roundels together.
        r0, r1 = OCULUS + RADIUS, 2.31
        self.rail(circle(r0, 192), .026, stone=True, loop=True)
        for i in range(48):
            a, da = i * tau / 48, pi / 48
            top, base = polar(r1, a), polar(r0, a)
            left, right = (polar((r0+r1)/2, a+s*da) for s in (-1, 1))
            self.pane([base, left, top, right], ("Ivory", "Turquoise", "Honey", "Glacier")[i % 4])
            self.rail([base, left, top, right], .007, loop=True)
            self.pane([base, right, polar(r0, a+2*da)], "Lapis")
            self.pane([top, right, polar(r1, a+2*da)], "Cobalt")

    def archivolts(self):
        """Turn profiled courses around the opening and set individual radial voussoirs."""
        def course(profile, mat, start=0, sweep=tau, segments=192):
            loop = sweep == tau
            rings = [[point(polar(r, start + sweep*i/segments), depth) for r, depth in profile]
                     for i in range(segments if loop else segments+1)]
            self.arch.strip(rings, mat, loop)

        # The reveal returns into the wall. All other courses sit on its nave face.
        course([(2.302,-.24), (2.359,-.24), (2.359,.19), (2.697,.19),
                (2.697,.317), (2.301,.317), (2.286,.302), (2.286,.22),
                (2.307,.14)], self.ashlar[3])
        course([(2.281,.240), (2.309,.225), (2.337,.311), (2.468,.311),
                (2.468,.401), (2.443,.418), (2.420,.419), (2.399,.401),
                (2.386,.367), (2.361,.352), (2.332,.352), (2.318,.370),
                (2.303,.370), (2.281,.348)], self.ashlar[1])
        course([(2.630,.308), (2.684,.235), (2.717,.251), (2.717,.370),
                (2.705,.394), (2.686,.404), (2.663,.402), (2.644,.384),
                (2.630,.350)], self.ashlar[0])
        self.inlay.ring(point((0, 0), .368), 2.316, .009, self.brass, Y, 192, 6)
        self.inlay.ring(point((0, 0), .418), 2.432, .013, self.gold, Y, 192, 8)
        profile = [(2.459,.304), (2.639,.304), (2.639,.383), (2.623,.395),
                   (2.606,.395), (2.590,.369), (2.571,.358), (2.513,.358),
                   (2.489,.372), (2.473,.396), (2.459,.396)]
        for i in range(48):
            a = i * tau / 48
            course(profile, self.ashlar[(1, 0, 2, 0, 0, 2)[i % 6]],
                   a - pi/48 + .002, pi/24 - .004, 5)
            # Faceted nail-head carving with a gilt star at each hour.
            origin = point(polar(2.546, a), .357)
            radial, tangent = X*cos(a) + Z*sin(a), Z*cos(a) - X*sin(a)
            if i % 4 == 0:
                self.inlay.star(origin, .076, self.gold, radial, tangent, depth=.071)
            else:
                self.arch.star(origin, .062, self.ashlar[1], tangent, -radial, n=4, inner=.48, depth=.047)
            for s in (-1, 1):
                self.inlay.star(point(polar(2.546, a+s*.045), .357), .024, self.brass,
                                radial, tangent, n=4, inner=.53, depth=.025)


def build():
    coll = collection("06 | The star rose")
    rose = Rose()
    rose.compass()
    for i in range(12):
        rose.lancet(i, -1)
        rose.lancet(i, 1)
        rose.quatrefoil(i)
    rose.jewels()
    rose.archivolts()
    for batch, name in ((rose.panes, "Glass | The mariner's star"),
                        (rose.leads, "Leads | Folded rays and lozenges"),
                        (rose.tracery, "Tracery | Twelve lights and twelve quatrefoils"),
                        (rose.arch, "Archivolts | Carved limestone"),
                        (rose.inlay, "Inlay | The hours")):
        batch.finish(coll, name, origin=CENTER, normals=batch is not rose.panes)
    return coll
