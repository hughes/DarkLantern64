"""Four independent source volumes for the guild and the oriel on the canal."""

from math import ceil, cos, sin, tau
from random import Random


class Facade:
    """A local elevation, including the sloping cheeks of the projecting bay."""

    def __init__(self, m, x, y, along=(1, 0)):
        self.m, self.x, self.y = m, x, y
        self.c, self.s = along

    def point(self, u, z, relief=0):
        return (self.x + self.c * u + self.s * relief, self.y + self.s * u - self.c * relief, z)

    def bar(self, mat, a, b, width, relief):
        self.m.beam(mat, self.point(*a, relief), self.point(*b, relief), width)

    def panel(self, mat, outline, relief):
        self.m.face(mat, [self.point(*p, relief) for p in outline])

    def rect(self, mat, l, r, b, t, relief):
        self.panel(mat, [(l, b), (r, b), (r, t), (l, t)], relief)


def _lancet(w, x, bottom, width, height, lit=True, stone=False):
    """Carved pointed frame surrounding panes with real raised diamond leading."""
    r = width / 2
    top = bottom + height
    spring = top - min(r * 1.6, height * 0.43)
    edge = [(x - r, bottom), (x + r, bottom), (x + r, spring)]
    for sign, indices in ((1, range(1, 6)), (-1, range(4, -1, -1))):
        for i in indices:
            f = i / 5
            edge.append((x + sign * r * (1 - f * f), spring + (top - spring) * f))
    w.panel("honey" if lit else "darkglass", edge, 0.063)
    if lit:
        for scale, mat, d in ((0.86, "amber", 0.067), (0.42, "glass", 0.071)):
            center = bottom + 0.38 * height
            w.panel(mat, [(x + (u - x) * scale, center + (v - center) * scale) for u, v in edge], d)

    # Clip each diagonal bar to the convex glass outline before giving it depth.
    for slope in (-0.67, 0.67):
        for i in range(-12, 13):
            offset = i * width / 3.25
            hits = []
            for a, b in zip(edge, edge[1:] + edge[:1]):
                p, q = (u - x - slope * (v - bottom) - offset for u, v in (a, b))
                if (p < 0) != (q < 0):
                    hits.append(tuple(l + (h - l) * p / (p - q) for l, h in zip(a, b)))
            if len(hits) == 2 and abs(hits[1][1] - hits[0][1]) > 0.018:
                w.bar("iron", *hits, 0.016, 0.09)
    for a, b in zip(edge, edge[1:] + edge[:1]):
        w.bar("stone" if stone else "timber", a, b, 0.094, 0.116)
        w.bar("lightstone" if stone else "brass", a, b, 0.023, 0.169)
    for u in (x - r, x + r):
        for z in (bottom, spring):
            w.bar("lightstone" if stone else "gold", (u - 0.08, z), (u + 0.08, z), 0.066, 0.14)
    w.bar(
        "lightstone" if stone else "timber",
        (x - r - 0.11, bottom - 0.075),
        (x + r + 0.11, bottom - 0.075),
        0.13,
        0.124,
    )


def _framing(w, width, bottom, top, count):
    for z in (bottom + 0.08, top - 0.065):
        w.bar("ebony", (-width / 2, z), (width / 2, z), 0.145, 0.045)
    for i in range(count + 1):
        u = width * (i / count - 0.5)
        w.bar("timber", (u, bottom), (u, top), 0.115, 0.066)
        if i < count:
            a, b = u, u + width / count
            if i % 2:
                a, b = b, a
            w.bar("timber", (a, bottom + 0.09), (b, top - 0.09), 0.09, 0.043)


def _slates(m, a, b, drop, rows):
    """Lap individual tapered slate courses from a ridge down to the gutter."""
    if (b[0] - a[0]) * drop[1] < (b[1] - a[1]) * drop[0]:
        a, b = b, a
    rng = Random(1973)
    count = ceil((abs(b[0] - a[0]) + abs(b[1] - a[1])) / 0.31)

    def at(t, v, h):
        return tuple(p + t * (q - p) + d * v for p, q, d in zip(a, b, drop[:2])) + (
            drop[2] + v * drop[3] + h,
        )

    m.face("ebony", [at(0, 0, 0), at(1, 0, 0), at(1, 1, 0), at(0, 1, 0)])
    for row in range(rows):
        for j in range(count + (row % 2)):
            l = max(0, (j - 0.5 * (row % 2)) / count) + 0.0008
            r = min(1, (j + 1 - 0.5 * (row % 2)) / count) - 0.0008
            t, v = row / rows, (row + 1) / rows
            h = rng.uniform(0.043, 0.063)
            p, q = at(l, v, h), at(r, v, h)
            m.face(
                rng.choice(("slate", "slate", "slate", "tile", "blue")),
                [at(l, t, 0.025), at(r, t, 0.025), q, p],
            )
            m.face("slate", [p, q, at(r, v, 0), at(l, v, 0)])
            m.face("tile", [at(l, t, 0.025), p, at(l, v, 0), at(l, t, 0)])
    m.beam("ebony", at(0, 1, 0), at(1, 1, 0), 0.14)


def _gable(m, x, y, half, depth, eave, peak, rows):
    m.prism("plaster", [(x - half, eave), (x + half, eave), (x, peak)], y, y + depth)
    for s in (-1, 1):
        _slates(m, (x, y - 0.16), (x, y + depth + 0.1), (s * (half + 0.12), 0, peak, eave - peak - 0.1), rows)
        a, b = (x, y - 0.18, peak), (x + s * (half + 0.12), y - 0.18, eave - 0.1)
        m.beam("ebony", a, b, 0.16)
        m.beam("timber", (x, y - 0.26, peak), (b[0], y - 0.26, b[2]), 0.075)
    m.beam("blue", (x, y - 0.2, peak + 0.045), (x, y + depth + 0.1, peak + 0.045), 0.13)


def _spire(m, x, y, bottom, top, metal="brass"):
    h = top - bottom
    for a, b, r, s in (
        (0, 0.16, 0.135, 0.092),
        (0.16, 0.47, 0.06, 0.06),
        (0.47, 0.61, 0.12, 0.073),
        (0.61, 1, 0.085, 0.006),
    ):
        m.frustum(metal, (x, y, bottom + a * h), r, s, (b - a) * h, 8)
    for side in (-1, 1):
        m.rod(metal, (x, y, bottom + 0.44 * h), (x + side * 0.17, y, bottom + 0.67 * h), 0.026, 6)
        m.rod(
            metal, (x + side * 0.17, y, bottom + 0.67 * h), (x + side * 0.105, y, bottom + 0.75 * h), 0.024, 6
        )


def _base(m, x, y, width, depth, top, count):
    m.box("plaster", (x, y + depth / 2, (-4.25 + top) / 2), (width, depth, top + 4.25))
    _framing(Facade(m, x, y), width, -4.25, top, count)
    for s in (-1, 1):
        _framing(Facade(m, x + s * width / 2, y + depth / 2, (0, s)), depth, -4.25, top, 4)
    m.box("ebony", (x, y + depth / 2, top), (width + 0.22, depth + 0.25, 0.19))
    m.box("timber", (x, y + depth / 2, top + 0.08), (width + 0.29, depth + 0.31, 0.07))


def _belfry(m, x, y):
    m.box("lightstone", (x, y, 3.49), (1.32, 1.28, 0.15))
    for a in (-0.47, 0.47):
        for b in (-0.43, 0.43):
            p = (x + a, y + b)
            m.frustum("stone", (*p, 3.55), 0.115, 0.115, 0.9, 8)
            for z in (3.56, 4.31):
                m.frustum("lightstone", (*p, z), 0.16, 0.16, 0.105, 8)
    m.box("stone", (x, y, 4.43), (1.38, 1.36, 0.12))
    m.frustum("brass", (x, y, 4.47), 0.76, 0.76, 0.07, 16)
    for a, b, r, s in ((4.54, 4.72, 0.73, 0.65), (4.72, 4.9, 0.65, 0.49), (4.9, 5.06, 0.49, 0.14)):
        m.frustum("slate", (x, y, a), r, s, b - a, 16)
        for i in range(8):
            u, v = cos(tau * i / 8), sin(tau * i / 8)
            m.rod("blue", (x + u * r, y + v * r, a), (x + u * s, y + v * s, b), 0.027, 6)
    _spire(m, x, y, 5.05, 5.5, "iron")
    for a, b, r, s in ((3.74, 3.82, 0.36, 0.32), (3.82, 4.11, 0.32, 0.21), (4.11, 4.24, 0.21, 0.055)):
        m.frustum("brass", (x, y, a), r, s, b - a, 16)
    m.frustum("gold", (x, y, 3.735), 0.375, 0.375, 0.044, 16)
    m.rod("iron", (x, y, 3.65), (x, y, 4.4), 0.043)


def _guild(m):
    m.group("guild")
    x, y = -11.45, 17.8
    _base(m, x, y, 5.4, 3.65, -2.68, 6)
    _gable(m, x, y + 0.22, 2.68, 3.43, -1.46, 3.25, 20)
    m.box("stone", (x, y + 1.9, -2.06), (5.4, 3.5, 1.27))
    for s in (-1, 1):
        side = Facade(m, x + s * 2.7, y + 1.92, (0, s))
        for i in (-1, 0, 1):
            _lancet(side, i * 1.05, -2.53, 0.54, 1.01, i != 0, True)
    # Each horizontal step has separate projecting coping and corner piers.
    w = Facade(m, x, y)
    for i in range(8):
        half = 2.7 - i * 0.31
        bottom, top = (-2.68 if not i else -0.88 + (i - 1) * 0.62), -0.88 + i * 0.62
        m.box("mortar", (x, y + 0.275, (bottom + top) / 2), (half * 2, 0.55, top - bottom))
        n = ceil((top - bottom) / 0.25)
        for j in range(n):
            z = bottom + (top - bottom) * (j + 0.5) / n
            a = -half
            while a < half - 0.018:
                b = min(half, a + (0.23 if j % 2 and a == -half else 0.46))
                if b - a > 0.022:
                    m.box(
                        "stone", (x + (a + b) / 2, y, z), (b - a - 0.017, 0.071, (top - bottom) / n - 0.016)
                    )
                a = b
        for side in (-1, 1):
            u = x + side * (half - 0.12)
            m.box("lightstone", (u, y + 0.12, top), (0.48, 0.65, 0.095))
            m.box(
                "stone", (x + side * (half - 0.07), y - 0.048, (bottom + top) / 2), (0.14, 0.1, top - bottom)
            )
            if i in (1, 3, 5):
                _spire(m, u, y + 0.08, top + 0.045, top + 0.68, "iron")
    for i in range(4):
        _lancet(w, (i - 1.5) * 0.97, -2.44, 0.77, 1.86, i != 3, True)
    for i in (-1, 0, 1):
        _lancet(w, i * 0.7, -0.13, 0.53, 1.88 - 0.15 * abs(i), True, True)
    for s in (-1, 1):
        w.bar("lightstone", (s * 1.13, 0.97), (s * 0.87, 1.93), 0.095, 0.14)
        w.bar("lightstone", (s * 0.87, 1.93), (0, 2.72), 0.105, 0.14)
    for i in range(12):
        a, b = tau * i / 12, tau * (i + 1) / 12
        w.bar(
            "lightstone",
            (0.326 * cos(a), 2.1 + 0.326 * sin(a)),
            (0.326 * cos(b), 2.1 + 0.326 * sin(b)),
            0.072,
            0.135,
        )
    _belfry(m, x, y + 0.42)


def _oriel(m):
    m.group("oriel")
    x, y = 9.6, 17.7
    _base(m, x, y, 5.3, 3.58, -1.36, 6)
    _gable(m, x, y, 2.65, 3.58, -1.36, 3.79, 21)
    wall = Facade(m, x, y)
    for h in (0, 1.02, 1.66):
        u = 2.65 * (3.79 - h) / 5.15
        wall.bar("ebony", (-u, h), (u, h), 0.14, 0.08)
    wall.bar("ebony", (0, 0.88), (0, 3.79), 0.145, 0.089)
    for s in (-1, 1):
        wall.bar("timber", (s * 0.67, 1.68), (0, 2.54), 0.104, 0.07)
        wall.bar("timber", (s * 1.4, -1.36), (s * 1.4, 0.98), 0.16, 0.10)
        wall.bar("timber", (s * 1.4, -1.36), (s * 2.01, -0.46), 0.12, 0.076)
    for i in (-1, 0, 1):
        _lancet(wall, 0.81 * i, -0.66, 0.69, 1.65 - 0.18 * abs(i))
    _spire(m, x, y - 0.12, 3.8, 4.75, "gold")
    for s in (-1, 1):
        _spire(m, x + s * 1.88, y - 0.17, 0.15, 1.07, "gold")
    # Three glazed facets with a deep timber apron, gilded cornice and corbels.
    for a, b, c, s, width in (
        (0, 0.79, 1, 0, 1.28),
        (-0.922, 0.414, 0.6, -0.8, 0.94),
        (0.922, 0.414, 0.6, 0.8, 0.94),
    ):
        panel = Facade(m, x + a, y - b, (c, s))
        u = width / 2
        panel.rect("timber", -u, u, -3.19, -0.82, 0)
        for z in (-3.19, -2.68, -0.95, -0.81):
            panel.bar("ebony", (-u, z), (u, z), 0.142, 0.06)
            panel.bar("brass", (-u, z + 0.04), (u, z + 0.04), 0.042, 0.152)
        for sign in (-1, 1):
            panel.bar("timber", (sign * u, -3.2), (sign * u, -0.8), 0.14, 0.07)
            panel.bar("brass", (sign * u, -3.2), (sign * u, -0.8), 0.038, 0.16)
        _lancet(panel, 0, -2.52, width - 0.28, 1.41)
        for i in range(3):
            l, r = -u + width * i / 3, -u + width * (i + 1) / 3
            panel.bar("brass", (l, -3.09), (r, -2.77), 0.033, 0.043)
            panel.bar("brass", (l, -2.77), (r, -3.09), 0.033, 0.043)
    for h in (-3.19, -0.825):
        m.face(
            "ebony", [(x - 1.25, y, h), (x - 0.68, y - 0.834, h), (x + 0.68, y - 0.834, h), (x + 1.25, y, h)]
        )
    for s in (-1, 1):
        m.beam("brass", (x + s * 0.58, y - 0.08, -3.96), (x + s * 0.58, y - 0.78, -3.19), 0.16)
        flank = Facade(m, x + s * 2.65, y + 1.79, (0, s))
        for i in (-1, 1):
            _lancet(flank, i * 0.86, -3.62, 0.69, 1.81, i > 0)


def _chimney(m, x, y, top):
    base = -1.45
    m.box("mortar", (x, y, (base + top - 0.41) / 2), (0.74, 0.72, top - 0.41 - base))
    for i in range(9):
        z = top - 0.63 - i * 0.217
        for s in (-1, 1):
            m.box("stone", (x + s * 0.192, y - 0.362, z), (0.37, 0.105, 0.198))
            m.box("stone", (x + 0.368 * s, y, z), (0.074, 0.717, 0.198))
    for z in (top - 0.72, top - 0.44):
        m.box("lightstone", (x, y, z), (0.96, 0.89, 0.115))
    for s in (-1, 1):
        m.frustum("red", (x + s * 0.206, y, top - 0.4), 0.158, 0.123, 0.327, 10)
        m.frustum("timber", (x + s * 0.206, y, top - 0.073), 0.166, 0.166, 0.073, 10)
        m.frustum("shadow", (x + s * 0.206, y, top - 0.002), 0.11, 0.11, 0.003, 10)


def _wing(m, name, x, width, y, peak, flues, dormers):
    m.group(name)
    _base(m, x, y, width, 3.58, -2.51, 8)
    for s in (-1, 1):
        _slates(
            m,
            (x - width / 2 - 0.08, y + 1.79),
            (x + width / 2 + 0.08, y + 1.79),
            (0, 2 * s, peak, -2.51 - peak),
            15,
        )
        u = x + s * width / 2
        points = [(u, y, -2.51), (u, y + 3.58, -2.51), (u, y + 1.79, peak)]
        m.face("stone", points if s == 1 else points[::-1])
    m.beam("blue", (x - width / 2, y + 1.79, peak), (x + width / 2, y + 1.79, peak), 0.14)
    for offset in flues:
        _chimney(m, x + offset, y + 1.15, 2.2 if name == "guild-wing" else 2.05)
    for offset in dormers:
        u = x + offset
        m.box("plaster", (u, y + 0.4, -1.71), (1.11, 1.02, 1.12))
        _gable(m, u, y - 0.11, 0.56, 1.43, -1.16, -0.4, 5)
        front = Facade(m, u, y - 0.11)
        _framing(front, 1.12, -2.26, -1.16, 2)
        _lancet(front, 0, -2.14, 0.6, 0.893, False)
        _spire(m, u, y - 0.22, -0.384, -0.056, "brass")
    arcade = Facade(m, x, y - 0.112)
    arcade.rect("stone", -1.18, 1.18, -4.2, -2.57, 0)
    for i in (-1, 0, 1):
        _lancet(arcade, i * 0.72, -4.05, 0.53, 1.27, False, True)


def build(m):
    _guild(m)
    _wing(m, "guild-wing", -5.8, 6.25, 18.45, 0.65, (1.5,), (-0.48,))
    _oriel(m)
    _wing(m, "oriel-wing", 4.2, 6.3, 18.25, 0.7, (-2.37, 1.87), (-1.13, 0.68))
