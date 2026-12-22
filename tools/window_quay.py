"""The Belfry's shared lower view. One row of covered shops beside the water."""

from collections import defaultdict
from itertools import pairwise
from math import cos, exp, sin
from random import Random

from PIL import Image, ImageDraw

WATER = -7.65


def _arcade(lights):
    """Three recessed arches and a stone apron in one repeating CI8 page."""
    rng = Random(70)
    tile = Image.new("RGB", (64, 32), "#101328")
    pen = ImageDraw.Draw(tile)
    for y in range(0, 32, 4):
        for x in range(-4 if y % 8 else 0, 64, 8):
            c = rng.randrange(34, 55)
            pen.rectangle((x, y, x + 6, y + 2), (c - 5, c, c + 22))
    for i, x in enumerate((10, 31, 52)):
        for radius, color in ((9, "#687592"), (8, "#2a2d44"), (7, "#090c1a")):
            pen.rounded_rectangle((x - radius, 3 + 9 - radius, x + radius, 30), radius, color)
        lit = i in lights
        for p in range(-10, 11):
            for q in range(1, 30):
                d = max(0, abs(p) - 4) + max(0, abs(q - 15) - 6)
                alpha = 0.48 * exp(-d / 4) if lit else 0
                rgb = tile.getpixel((x + p, q))
                pen.point(
                    (x + p, q),
                    tuple(round(a + b * alpha) for a, b in zip(rgb, (185, 78, 12))),
                )
        for dx in (-3, 3):
            for y in range(10, 21):
                w = min(2, y - 10)
                color = (255, 130 + 10 * (y - 10), 35 + 7 * (y - 10)) if lit else (24, 34, 57)
                pen.line((x + dx - w, y, x + dx + w, y), color)
        pen.line((x - 6, 14, x + 6, 14), "#50291b" if lit else "#080b15")
        pen.line((x - 7, 21, x + 7, 21), "#b17549" if lit else "#343752")
        for dx in (-9, 9):
            pen.rectangle((x + dx - 1, 12, x + dx + 1, 13), "#626c88")
            pen.line((x + dx, 14, x + dx, 27), "#454d61")
    pen.rectangle((0, 0, 63, 2), "#101322")
    pen.rectangle((0, 27, 63, 31), "#15182a")
    pen.line((0, 27, 63, 27), "#444c68")
    return tile


def _slates():
    rng = Random(116)
    tile = Image.new("RGB", (64, 32), "#0c1125")
    pen = ImageDraw.Draw(tile)
    for y in range(0, 28, 4):
        for x in range(-4 if y % 8 else 0, 64, 8):
            c = rng.randrange(22, 46)
            pen.rectangle((x, y, x + 6, y + 2), (c // 2, c, c + 38))
            pen.line((x, y + 2, x + 6, y + 2), (c, c + 16, c + 58))
    for y in (0, 27):
        pen.line((0, y, 63, y), "#64769a")
    return tile


def _ripples(lights=()):
    rng = Random(371)
    tile = Image.new("RGB", (64, 32))
    for y in range(32):
        drift = rng.gauss(0, 1.8)
        for x in range(64):
            if x % 4 == 0:
                wave = rng.gauss(0, 6)
            c = int(31 + wave * 0.7 + rng.randrange(-4, 5) + 2 * sin(0.7 * y + x / 9))
            # Interrupted vertical bands below each occupied shop.
            distance = min((abs(x - (10 + 21 * i) + drift) for i in lights), default=99)
            glow = max(0, 1 - distance / 6) * (1 - y / 32) * rng.uniform(0.05, 1.4)
            glint = max(0, wave - 8)
            tile.putpixel(
                (x, y),
                (int(c * 0.42 + 216 * glow), int(c + glint * 2 + 122 * glow), int(c * 2 + 6 + glint * 4)),
            )
    return tile


def _wharf(page):
    """One atlas for both rowboats, the timber landing and quay lanterns."""
    tile = Image.new("RGB", (64, 32), "#141525")
    pen = ImageDraw.Draw(tile)
    rng = Random(32)
    for y in range(0, 24, 3):
        c = rng.randrange(49, 69)
        pen.rectangle((0, y, 63, y + 1), (c, c - 16, c - 24))
    for x in (16, 34, 51):
        pen.rectangle((x, 0, x + 5, 23), "#422b21")
        pen.rectangle((x, 0, x + 4, 23), "#95613a")
        pen.line((x, 0, x, 23), "#d49958")
    for y in (9, 14):
        pen.line((20, y, 47, y), "#e5a764")
        pen.rectangle((42, y - 1, 49, y + 1), "#ae703a")
    pen.ellipse((23, 3, 30, 10), "#835134", "#c28d56")
    pen.ellipse((25, 5, 28, 8), "#332121")
    for i, color in enumerate(
        ("#080c19", "#252133", "#714533", "#a37550", "#3e465a", "#fff3a3", "#ff9421", "#352332")
    ):
        pen.rectangle((i * 4, 24, i * 4 + 3, 31), color)
    # Two courses of planking in the unused corner of the atlas.
    for x in range(32, 64):
        for y in range(24, 32):
            c = rng.randrange(51, 67) + (8 if y < 28 else 0)
            if y % 4 == 0:
                c = 31
            if y % 4 == 3:
                c += 18
            pen.point((x, y), (c, c - 12, c - 18))

    def solid(points, color):
        page.face([(*p, (4 * color + 1) / 64, 0.125) for p in points])

    def post(x, z, profile):
        for (y, r, color), (h, s, _) in pairwise(profile):
            rim = ((-1, 1), (1, 1), (1, -1), (-1, -1), (-1, 1))
            for (a, b), (c, d) in pairwise(rim):
                solid(
                    [
                        (x + a * r, y, z + b * r),
                        (x + c * r, y, z + d * r),
                        (x + c * s, h, z + d * s),
                        (x + a * s, h, z + b * s),
                    ],
                    color,
                )
        y, r, color = profile[-1]
        solid([(x + a * r, y, z + b * r) for a, b in rim[:-1]], color)

    for x in (-13.4, -4.2, 4.6, 12.4):
        post(
            x,
            -14.85,
            [
                (-6.95, 0.09, 0),
                (-5.29, 0.05, 1),
                (-5.17, 0.21, 6),
                (-4.78, 0.21, 1),
                (-4.51, 0.04, 4),
            ],
        )

    def boat(x, z, angle):
        def point(u, v, h):
            return (x + u * cos(angle) - v * sin(angle), WATER + h, z + u * sin(angle) + v * cos(angle))

        sections = [
            (-2.4, 0.045, 0.66),
            (-1.65, 0.53, 0.48),
            (-0.55, 0.75, 0.4),
            (1.23, 0.69, 0.4),
            (2.12, 0.44, 0.5),
        ]
        for a, b in pairwise(sections):
            top = []
            for u, w, h in (a, b):
                for sign in (1, -1):
                    top.append(
                        (*point(u * 0.97, sign * w * 0.89, h), (u + 2.5) / 4.8, 1 - (12 + sign * w * 14) / 32)
                    )
            page.face([top[0], top[2], top[3], top[1]])
            solid(
                [
                    point(u * 1.03, sign * w * 1.21, 0.035)
                    for (u, w, _), sign in ((a, 1), (b, 1), (b, -1), (a, -1))
                ],
                0,
            )
        sides = [(u, w, h) for u, w, h in sections] + [(u, -w, h) for u, w, h in reversed(sections)]
        for ends in pairwise(sides + sides[:1]):

            def edge(scale, dy, length=1, pair=ends):
                return [point(u * length, w * scale, h + dy) for u, w, h in pair]

            solid([*edge(0.78, -0.7), *reversed(edge(1, -0.08))], 7)
            solid([*edge(1, -0.08), *reversed(edge(1, 0))], 2)
            solid([*edge(1, 0), *reversed(edge(0.89, 0, 0.97))], 3)

    boat(-0.68, -4.37, 0.19)
    boat(-6.3, -13.38, -0.09)
    h = WATER + 0.49
    for n in range(9):
        z = -n * 0.62
        page.face(
            [
                (1.73, h, z, 33 / 64, 1 / 32),
                (3.52, h, z, 62 / 64, 1 / 32),
                (3.52, h, z - 0.62, 62 / 64, 7.8 / 32),
                (1.73, h, z - 0.62, 33 / 64, 7.8 / 32),
            ]
        )
    solid([(1.73, h - 0.27, 0), (1.73, h, 0), (1.73, h, -5.58), (1.73, h - 0.27, -5.58)], 1)
    solid([(3.52, h - 0.27, 0), (3.52, h - 0.27, -5.58), (3.52, h, -5.58), (3.52, h, 0)], 1)
    solid(
        [
            (1.6, WATER + 0.03, 0),
            (3.74, WATER + 0.03, 0),
            (3.74, WATER + 0.03, -5.8),
            (1.6, WATER + 0.03, -5.8),
        ],
        0,
    )
    solid([(1.25, h, -4.23), (1.3, h, -4.23), (1.84, h + 0.19, -5.4), (1.79, h + 0.19, -5.4)], 3)
    for x in (1.81, 3.44):
        for z in (-0.38, -2.7, -5.4):
            post(x, z, [(WATER - 0.05, 0.12, 1), (WATER + 0.85, 0.12, 2)])
    return tile


def build(scene, directory, page_type):
    pages = defaultdict(page_type)

    def panel(key, a, b, c, d):
        # Bottom left, bottom right, top right, top left seen from the room.
        u = 1 - 0.5 / 64
        v = 0.5 / 32
        pages[key].face([(*a, 0, v), (*b, u, v), (*c, u, 1 - v), (*d, 0, 1 - v)])

    # Join the front and two returns at mitred corners. Each bay spans
    # roughly eight metres, with the awning tucked under the painted eaves.
    path = [
        (-20, 0),
        (-20, -8),
        (-20, -16),
        (-12, -16),
        (-4, -16),
        (4, -16),
        (12, -16),
        (20, -16),
        (20, -8),
        (20, 0),
    ]
    windows = ((0, 2), (), (1,))
    rise = (0, 0.4, 0.08, 0.56, 0, 0.32, 0.52, 0.15, 0)
    for bay, (a, b) in enumerate(pairwise(path)):
        index = (2, 0, 1, 2, 0, 1, 0, 2, 1)[bay]

        def edge(y, inset, ends=(a, b)):
            return [
                (
                    x - inset * (x / 20) if abs(x) == 20 else x,
                    y,
                    z + inset if z == -16 else z,
                )
                for x, z in ends
            ]

        def band(name, lower, upper):
            panel(name, *lower, *reversed(upper))

        wall = edge(-3.67, 0)
        ridge = [edge(-2.86 + h, -1.15)[i] for i, h in enumerate((rise[bay - 1], rise[bay]))]
        band("slate", edge(-4.15, 0.42), ridge)
        band(f"shops-{index}", edge(-7.1, 0), wall)
        band("walk", edge(-6.91, 1.4), edge(-6.91, 0))
        band("stone", edge(WATER - 0.2, 1.4), edge(-6.91, 1.4))
        band(f"water-{index}", edge(WATER, 6.5), edge(WATER, 1.4))

    # Shallow-looking angles and steep looks from on top of the desk both
    # terminate on the same water surface. Break the UV span into short runs.
    for left, right in pairwise((-13.5, -6.75, 0, 6.75, 13.5)):
        for near, far in pairwise((0.5, -4.5, -9.5)):
            panel(
                "water-1",
                (left, WATER, near),
                (right, WATER, near),
                (right, WATER, far),
                (left, WATER, far),
            )
    textures = {"slate": _slates(), "walk": _paving(True), "stone": _paving(False)}
    textures["wharf"] = _wharf(pages["wharf"])
    for i, lights in enumerate(windows):
        textures[f"shops-{i}"] = _arcade(lights)
        textures[f"water-{i}"] = _ripples(lights)
    for key, tile in textures.items():
        pages[key].emit(scene, directory, "quay-" + key, tile)


def _paving(walk):
    rng = Random(214)
    tile = Image.new("RGB", (64, 32), "#121523")
    pen = ImageDraw.Draw(tile)
    for y in range(0, 32, 8):
        for x in range(-4 if y % 16 else 0, 64, 8):
            c = rng.randrange(40, 58) if walk else rng.randrange(17, 29)
            pen.rectangle((x, y, x + 6, y + 6), (c, c + 4, c + 21))
    pen.line((0, 0, 63, 0), "#8292ab")
    return tile
