"""The two swallowtail standards of the Meridian Guild."""
from math import cos, exp, pi, sin, tau

from atelier import Batch, X, collection, material


HALF = .605
TOP = 6.76
ROD_Y = 8.65
ROD_Z = 6.884
TABS = tuple((i-2.5)*.2 for i in range(6))


def _palette():
    cloth = material("Guild | Madder velvet", (.218, .027, .036), .81, grain=.054, scale=4)
    damask = material("Guild | Wine damask", (.084, .012, .022), .75, grain=.062, scale=6)
    for m in (cloth, damask):
        silk = m.node_tree.nodes.get("Principled BSDF")
        silk.inputs["Sheen Weight"].default_value = .14
    return dict(cloth=cloth, border=damask,
                gold=material("Guild | Gold couching", (.738, .405, .113), .46, .61, .065, scale=9),
                pale=material("Guild | Pale gilt silk", (.92, .666, .297), .49, .48, .063, scale=12),
                ochre=material("Guild | Tarnished braid", (.416, .191, .048), .52, .59, .068, scale=8),
                brass=material("Guild | Cast finials", (.68, .342, .077), .34, .82, .14),
                iron=material("Guild | Blued bronze", (.087, .068, .047), .41, .73, .14))


def _hem(u):
    return 3.36 - .675*abs(u)/HALF


class _Standard:
    def __init__(self, side, palette):
        self.side = side
        self.x = side*2.99
        self.m = palette
        self.fabric = Batch()
        self.cast = Batch()
        self.thread = Batch()
        self.stitches = {}

    def drape(self, u, z, relief=0):
        """All ornament follows the same folds as the cloth beneath it."""
        v = (TOP-z)/4.08
        fall = 1-exp(-10*v)
        gathers = tau*(u+.5)/.2
        phase = tau*(2.55*u + .065*self.side + .058*sin(8*v+3*u))
        # Tight gathers under the tabs give way to broader wandering folds.
        x = self.x + u + .017*v*sin(5*v+self.side) + .008*fall*sin(6*v+5*u)
        y = 8.61 + .022*sin(gathers)*exp(-8*v)
        y += fall*(.044*sin(phase) + .012*cos(1.87*phase+3*v) + .014*sin(7*v+self.side))
        z -= .018*(1-cos(gathers))*exp(-9*v)
        z += v*(.042*sin(3*u+self.side) + .017*cos(phase))
        return (x, y-relief, z)

    def field(self):
        # The woven selvages and forked hem are actual strips in the fabric,
        # so the trim remains continuous around the cut and through each fold.
        strips = [HALF, .587, .567, .52, .508]
        cols = [-u for u in strips] + [i*.0127 for i in range(-39, 40)] + strips[::-1]
        points = []
        for u in cols:
            lo = _hem(u)
            heights = [lo+t for t in (0, .023, .052, .113, .132)]
            heights.extend(lo+.132 + i*(TOP-lo-.264)/58 for i in range(1, 58))
            heights.extend(TOP-t for t in (.132, .113, .052, .023, 0))
            points.extend(self.drape(u, z) for z in heights)
        h = len(heights)
        faces = {k: [] for k in ("cloth", "border", "gold", "ochre")}
        for i in range(len(cols)-1):
            for j in range(h-1):
                k = i*h+j
                edge = min(i, len(cols)-2-i, j, h-2-j)
                key = ("border", "gold", "border", "ochre")[edge] if edge < 4 else "cloth"
                faces[key].append((k, k+h, k+h+1, k+1))
        self.fabric.v.extend(points)
        for key, group in faces.items():
            slot = self.fabric.mats.setdefault(self.m[key], len(self.fabric.mats))
            self.fabric.f.extend(group)
            self.fabric.ids.extend([slot]*len(group))

    def _stitch(self, p, lift):
        key = (*p, lift)
        if key not in self.stitches:
            self.stitches[key] = len(self.thread.v)
            self.thread.v.append(self.drape(*p, lift))
        return self.stitches[key]

    def triangle(self, a, b, c, finish, lift):
        # Subdivide long edges in pattern space. A single flat emblem would
        # bridge the folds and disappear into the fabric on alternate pleats.
        length, p, q, r = max((max(abs(p[0]-q[0])/.016, abs(p[1]-q[1])/.069), p, q, r)
                               for p, q, r in ((a, b, c), (b, c, a), (c, a, b)))
        if length > 1:
            mid = ((p[0]+q[0])/2, (p[1]+q[1])/2)
            self.triangle(p, mid, r, finish, lift)
            self.triangle(mid, q, r, finish, lift)
            return
        if (b[0]-a[0])*(c[1]-a[1]) < (c[0]-a[0])*(b[1]-a[1]):
            b, c = c, b
        self.thread.f.append(tuple(self._stitch(p, lift) for p in (a, b, c)))
        self.thread.ids.append(self.thread.mats.setdefault(self.m[finish], len(self.thread.mats)))

    def ribbon(self, pairs, finish, lift):
        for (a, b), (c, d) in zip(pairs, pairs[1:]):
            self.triangle(a, b, c, finish, lift)
            self.triangle(b, c, d, finish, lift)

    def orbit(self, x, z, rx, rz, width, finish="gold", lift=.005, tilt=0):
        def polar(a, t):
            u, v = (rx+t)*cos(a), (rz+t)*sin(a)
            return (x+u*cos(tilt)-v*sin(tilt), z+u*sin(tilt)+v*cos(tilt))
        self.ribbon([(polar(i*tau/96, 0), polar(i*tau/96, -width)) for i in range(97)], finish, lift)

    def star(self, x, z, radius, points=4, lift=.006, stretch=1):
        for i in range(points):
            a = tau*i/points
            r = radius*(.72 if points == 8 and i % 2 else 1)
            tip = (x+r*cos(a), z+stretch*r*sin(a))
            for s in (-1, 1):
                t = a+s*pi/points
                base = (x+.31*radius*cos(t), z+.31*stretch*radius*sin(t))
                self.triangle((x, z), tip, base, "pale" if s == 1 else "gold", lift)

    def emblem(self):
        # A crescent cradles the pole star above an armillary sphere.
        horn = []
        for i in range(49):
            t = pi*i/48
            x = .262*cos(t)
            horn.append(((x, 6.183-.291*sin(t)), (x, 6.187-.157*sin(t))))
        self.ribbon(horn, "gold", .006)
        self.star(0, 6.225, .137, 8, stretch=1.27)
        for s in (-1, 1):
            self.star(s*.353, 6.089, .046)
            self.star(s*.224, 5.852, .03)
            self.star(s*.41, 5.717, .057, stretch=1.31)
        self.star(0, 5.762, .057, stretch=1.69)

        center = 5.184
        self.orbit(0, center, .452, .452, .027)
        self.orbit(0, center, .363, .363, .012, "ochre")
        for i in range(32):
            a = i*tau/32
            t = .041 if i % 4 == 0 else .025
            self.triangle((.372*cos(a), center+.372*sin(a)),
                          (.417*cos(a-t), center+.417*sin(a-t)),
                          (.417*cos(a+t), center+.417*sin(a+t)), "gold", .006)
        self.orbit(0, center, .34, .156, .011, "ochre", .006, -.55)
        self.orbit(0, center, .333, .162, .014, "gold", .009, .55)
        self.star(0, center, .342, 8, .013)
        self.orbit(0, center, .081, .081, .036, "border", .016)
        self.orbit(0, center, .068, .068, .014, "pale", .019)

        # The sphere's southern axis becomes a downward-pointing sword.
        self.orbit(0, 4.677, .065, .065, .022)
        for s in (-1, 1):
            quillon = []
            for i in range(21):
                t = i/20
                x = s*.355*t
                z = 4.57 - .103*sin(t*2.53)
                w = .044 - .027*sin(t*pi)
                quillon.append(((x, z-w), (x, z+w)))
            self.ribbon(quillon, "gold", .005)
            self.star(s*.355, 4.511, .052, stretch=1.61, lift=.009)
            self.star(s*.248, 4.109, .051, stretch=1.65)
            self.star(s*.329, 3.71, .032)
            self.star(s*.302, 3.368, .068, stretch=1.52)
            blade = [((0, z), (s*r, z)) for z, r in
                     ((4.554, .04), (4.406, .073), (3.806, .039), (3.523, .001))]
            self.ribbon(blade, "pale" if s > 0 else "gold", .009)
        self.star(0, 4.564, .086, 8, .013)

    def borders(self):
        for s in (-1, 1):
            for i in range(21):
                self.star(s*.544, 2.968+i*.175, .017, stretch=2.9)
            for i in range(7):
                u = s*(.042+i*.07)
                self.star(u, _hem(u)+.081, .014)
        for i in range(-5, 6):
            self.star(i*.09, TOP-.081, .019)

    def fittings(self):
        b = self.cast
        brass, iron = self.m["brass"], self.m["iron"]
        b.rod((self.x-.72, ROD_Y, ROD_Z), (self.x+.72, ROD_Y, ROD_Z), .033, brass, 16)
        for s in (-1, 1):
            def at(t):
                return (self.x+s*t, ROD_Y, ROD_Z)
            for t in (.592, .618, .707):
                b.ring(at(t), .042, .011, brass, X, 16, 6)
            b.rod(at(.623), at(.662), .035, brass, 12, .072)
            b.rod(at(.662), at(.711), .072, brass, 12, .025)
            b.rod(at(.711), at(.766), .031, brass, 8, .003)
        for t in (0, .48):
            x = self.x + self.side*t
            b.rod((x, 9, ROD_Z), (x, ROD_Y, ROD_Z), .022, iron)
            b.rod((x, 9, ROD_Z-.23), (x, ROD_Y+.063, ROD_Z), .015, iron)
            b.box((x, 8.98, ROD_Z-.089), (.103, .064, .368), iron)
        # Cloth loops wrap the rail and end in small gilded fasteners.
        for x in TABS:
            row = [self.drape(x, TOP-.09, .005)]
            for i in range(13):
                a = pi*i/12
                row.append((self.x+x, ROD_Y-.046*cos(a), ROD_Z+.046*sin(a)))
            row.append((self.x+x, ROD_Y+.046, TOP-.048))
            for u, w, mat in ((-.047, .007, brass), (-.04, .08, self.m["cloth"]), (.04, .007, brass)):
                pts = [(a+dx, y, z) for a, y, z in row for dx in (u, u+w)]
                b.add(pts, [(k, k+1, k+3, k+2) for k in range(0, len(pts)-2, 2)], mat)
            b.rod(self.drape(x, TOP-.05), self.drape(x, TOP-.05, .023), .018, brass)
        for s in (-1, 1):
            x, y, z = self.drape(s*.579, _hem(.579)+.045)
            b.lathe((x, y, z), [(-.168, .036), (-.086, .024), (-.067, .012)], self.m["ochre"])
            b.lathe((x, y, z), [(-.082, .026), (-.068, .027), (-.05, .014),
                                (-.037, .024), (-.021, .017), (.016, .008)], brass)

    def hang(self, coll, label):
        self.field()
        self.borders()
        self.emblem()
        self.fittings()
        origin = (self.x, ROD_Y, ROD_Z)
        cloth = self.fabric.finish(coll, label+" | Swallowtail", origin=origin, normals=False)
        backing = cloth.modifiers.new("Velvet lining", "SOLIDIFY")
        backing.thickness = .006
        backing.offset = -1
        gold = self.thread.finish(coll, label+" | Embroidered heavens", origin=origin, normals=False)
        for obj in (cloth, gold):
            for poly in obj.data.polygons:
                poly.use_smooth = True
        self.cast.finish(coll, label+" | Pole and tassels", origin=origin)


def build():
    coll = collection("09 | Guild standards")
    palette = _palette()
    for side, label in ((-1, "West"), (1, "East")):
        _Standard(side, palette).hang(coll, label)
    return coll
