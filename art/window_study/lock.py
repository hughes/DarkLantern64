"""Lock keeper's house. Dimensions in metres. The rose, lead and shingles are modeled."""

from math import cos, sin, sqrt, tau
from random import Random

X, Y = -1.16, 9.2


def build(m):
    rng = Random(821)
    m.group("lock")

    def box(mat, x, y, z, w, d, h):
        m.box(mat, (X + x, Y + y, z), (w, d, h))

    def point(x, y, z):
        return X + x, Y + y, z

    def arch(x, y, z, r, h, glowing, gate=False):
        box("shadow", x, y, z + h * 0.5, 2 * r + 0.14, 0.11, h + 0.08)
        m.prism(
            "amber" if glowing else "darkglass",
            [(X + x + r * cos(a * tau / 48), z + h + r * sin(a * tau / 48)) for a in range(25)],
            Y + y - 0.07,
            Y + y + 0.01,
        )
        for i in range(12):
            a, b = i * tau / 24, (i + 1) * tau / 24
            m.prism(
                "stone" if i % 2 else "lightstone",
                [
                    (X + x + k * cos(t), z + h + k * sin(t))
                    for k, t in ((r, a), (r + 0.135, a), (r + 0.135, b), (r, b))
                ],
                Y + y - 0.13,
                Y + y,
            )
        for sign in (-1, 1):
            box("stone", x + sign * (r + 0.072), y - 0.06, z + h / 2, 0.155, 0.12, h)
            box("lightstone", x + sign * (r + 0.072), y - 0.095, z + h, 0.225, 0.22, 0.13)
        if gate:
            for i in range(14):
                u = r * ((i + 0.5) / 7 - 1)
                hh = h + sqrt(r * r - u * u)
                box("timber" if i % 3 else "ebony", x + u, y - 0.105, z + hh / 2, r / 7 - 0.012, 0.052, hh)
            for k in (0.22, 0.76):
                box("iron", x, y - 0.155, z + k * h, 1.96 * r, 0.09, 0.10)
                for sign in (-1, 1):
                    for f in (0.22, 0.7):
                        box("brass", x + sign * f * r, y - 0.225, z + k * h, 0.07, 0.04, 0.07)
        else:
            for u in (-0.5, 0.5):
                for v in (0.25, 0.75):
                    box(
                        ("glass" if v < 0.5 else "amber") if glowing else "darkglass",
                        x + u * r,
                        y - 0.045,
                        z + v * h,
                        r - 0.035,
                        0.066,
                        h * 0.5 - 0.03,
                    )
            box("iron", x, y - 0.11, z + h * 0.5, 0.04, 0.04, h + r)
            for n in range(1, 5):
                box("brass" if glowing else "iron", x, y - 0.11, z + h * n / 5, 2 * r, 0.03, 0.024)
        box("lightstone", x, y - 0.08, z, 2 * r + 0.51, 0.28, 0.115)

    # Quoin blocks surround a recessed water-level gate.
    box("mortar", 0, 1.91, -6.48, 3.62, 3.86, 2.96)
    for j in range(9):
        z = -7.81 + 0.32 * j
        for i in range(6):
            x = (i - 2.5) * 0.61
            box(rng.choice(("mortar", "stone", "stone")), x, -0.038, z, 0.594, 0.09, 0.303)
            for s in (-1, 1):
                box("stone" if i % 3 else "mortar", s * 1.835, 1.89 + x, z, 0.11, 0.595, 0.30)
    arch(0, -0.14, -7.59, 1.08, 1.18, False, True)
    for z in (-7.56, -5.1):
        box("lightstone", 0, 1.89, z, 4.03, 4.27, 0.2)
    for s in (-1, 1):
        for i in range(8):
            box("stone" if i % 3 else "lightstone", s * 1.69, 0, -7.45 + i * 0.306, 0.52, 0.55, 0.281)
    box("plaster", 0, 1.94, -2.92, 3.68, 3.83, 4.21)
    for i, z in enumerate((-5.02, -3, -0.94)):
        box("ebony", 0, 1.93, z, 3.96, 4.16, 0.23)
        box("timber", 0, 1.93, z + 0.115, 4.04, 4.20, 0.083)
        for s in (-1, 1):
            box("timber", s * 1.8, 1.92, z, 0.23, 4.08, 0.17)
        if i == 2:
            break
        for sign in (-1, 1):
            arch(0.385 * sign, -0.082, z + 0.43, 0.28, 0.965, i == 1)
            for u in (0.91, 1.78):
                box("ebony", sign * u, -0.05, z + 1, 0.15, 0.22, 2)
            m.beam("timber", point(0.91 * sign, -0.05, z + 0.1), point(1.78 * sign, -0.05, z + 1.95), 0.15)
            for n in range(5):
                box("ebony", 1.85 * sign, n * 0.94, z + 1, 0.15, 0.14, 2)
                if n == 4:
                    continue
                if n in (1, 2):
                    box(
                        "amber" if i == 0 else "darkglass",
                        1.862 * sign,
                        n * 0.94 + 0.47,
                        z + 1,
                        0.08,
                        0.68,
                        1.2,
                    )
                    for k in (0.38, 1, 1.61):
                        box("ebony", 1.9 * sign, n * 0.94 + 0.47, z + k, 0.12, 0.72, 0.075)
                else:
                    m.beam(
                        "timber",
                        point(sign * 1.84, n * 0.94, z + 0.07),
                        point(sign * 1.84, (n + 1) * 0.94, z + 1.96),
                        0.125,
                    )
    for u in range(-3, 4):
        m.beam("timber", point(u * 0.56, 0.02, -1.55), point(u * 0.56, -0.4, -0.88), 0.16)

    m.group("crown")
    m.prism("ebony", [(X - 2, -1.04), (X + 2, -1.04), (X, 3.13)], Y - 0.18, Y + 4.04)
    # Timber infill, slate courses and the raised verge on both pitches.
    for s in (-1, 1):
        m.prism(
            "timber",
            [(X + s * 0.08, -0.76), (X + s * 1.96, -0.76), (X + s * 0.08, 2.96)],
            Y - 0.195,
            Y - 0.16,
        )
        for i in range(21):
            for j in range(13):
                u = 0.10 + i * 0.105
                m.box(
                    rng.choice(("slate", "tile", "blue", "blue")),
                    point(s * u, -0.22 + j * 0.36, 3.35 - 1.94 * u),
                    (0.32, 0.353, 0.073),
                    s * 1.01,
                )
        for k, mat, thick in ((0, "ebony", 0.27), (0.075, "brass", 0.05), (-0.13, "slate", 0.09)):
            m.beam(mat, point(s * (2.34 + k), -0.49, -1.02), point(s * k, -0.49, 3.36), thick)
        for j in range(14):
            box("timber", s * 2.10, -0.24 + j * 0.34, -1.02, 0.48, 0.185, 0.22)
        for i in range(11):
            box("brass", s * (2.18 - i * 0.196), -0.643, -0.82 + i * 0.373, 0.05, 0.038, 0.067)
    for j in range(22):
        m.rod("slate", point(0, -0.5 + j * 0.22, 3.26), point(0, -0.25 + j * 0.22, 3.26), 0.155)
    box("timber", 0, -0.28, -0.89, 4.48, 0.4, 0.21)
    box("brass", 0, -0.505, -0.88, 4.4, 0.05, 0.056)

    # Recessed rose, eight lobes, individually leaded panes and a central boss.
    def polar(r, a, y):
        return point(r * cos(a), y, 0.42 + r * sin(a))

    for n in range(32):
        a, b = n * tau / 32, (n + 1) * tau / 32
        m.face(
            ("glass", "amber", "amber", "honey")[n % 4],
            [point(0, -0.35, 0.42), polar(1.015, a, -0.35), polar(1.015, b, -0.35)],
        )
        for r, t, mat in (
            (1.15, 0.084, "ebony"),
            (1.055, 0.058, "gold"),
            (0.99, 0.046, "iron"),
            (0.23, 0.045, "brass"),
        ):
            m.rod(mat, polar(r, a, -0.424), polar(r, b, -0.424), t, 8)
        if n % 4 == 0:
            m.rod("iron", polar(0.12, a, -0.408), polar(1.02, a, -0.408), 0.041)
            for j in range(16):

                def petal(k, angle=a + tau / 16):
                    t = k * tau / 16
                    return polar(0.595 + 0.34 * cos(t), angle + 0.29 * sin(t), -0.40)

                m.rod("ebony", petal(j), petal(j + 1), 0.029, 6)
    m.rod("glass", point(0, -0.41, 0.42), point(0, -0.49, 0.42), 0.195, 24)
    for z, r, h, mat in (
        (3.24, 0.205, 0.2, "gold"),
        (3.44, 0.14, 0.34, "iron"),
        (3.78, 0.07, 1.28, "brass"),
        (5.06, 0.13, 0.22, "gold"),
    ):
        m.frustum(mat, point(0, -0.28, z), r, r * 0.48, h)
    for j in range(9):

        def flag(k, top):
            u = k / 9
            return point(
                0.03 + 1.33 * u,
                -0.28 + 0.22 * sin(5 * u),
                4.86 - 0.26 * u + 0.10 * sin(6 * u) - (0 if top else 0.46 * (1 - u**4)),
            )

        m.face(
            "amber" if j % 3 == 0 else "honey",
            [flag(j, False), flag(j + 1, False), flag(j + 1, True), flag(j, True)],
        )
    x, y = -1.14, 2.99
    for i in range(14):
        box("mortar" if i % 3 else "stone", x, y, 0.76 + i * 0.177, 0.55, 0.61, 0.168)
    for z in (2.73, 3.18):
        box("lightstone", x, y, z, 0.72, 0.75, 0.12)
    for j in (-1, 1):
        m.frustum("red", point(x, y + j * 0.15, 3.22), 0.115, 0.13, 0.37)
