"""Shared, fully opaque viewing room for the two window study scenes."""

import itertools
from collections import defaultdict
from math import cos, dist, sin, tau
from random import Random

from PIL import Image, ImageDraw


def _tiles():
    """Small repeating tiles in the room's own palette."""
    rng = Random(173)
    wood = Image.new("RGB", (64, 32))
    for y in range(32):
        for x in range(64):
            wave = sin(tau * x / 64) + 0.4 * sin(tau * (x / 32 + y / 16))
            grain = int(13 * sin(4 * y + 3 * wave) + 8 * sin(y + wave)) + rng.randrange(-9, 9)
            wood.putpixel((x, y), (141 + grain, 83 + grain, 46 + grain // 2))
    yield "walnut", wood

    tiles = Image.new("RGB", (32, 32), "#202336")
    paint = ImageDraw.Draw(tiles)
    for i in (0, 16):
        for j in (0, 16):
            paint.rectangle((i, j, i + 14, j + 14), "#61728a" if i == j else "#3c4052")
            paint.line([(i, j + 14), (i, j), (i + 14, j)], "#87939e")
            paint.line([(i + 1, j + 13), (i + 13, j + 1)], "#636b7a")
    for x in (0, 16, 32):
        for y in (0, 16, 32):
            paint.polygon([(x - 3, y), (x, y - 3), (x + 3, y), (x, y + 3)], "#b48246")
    yield "tiles", tiles

    damask = Image.new("RGB", (32, 32), "#28344d")
    paint = ImageDraw.Draw(damask)
    for x, y in ((0, 0), (32, 0), (16, 16), (0, 32), (32, 32)):
        for s in (-1, 1):
            paint.line(
                [(x, y - 16), (x + s * 5, y - 7), (x + s * 8, y), (x + s * 5, y + 7), (x, y + 16)], "#736451"
            )
            paint.polygon([(x, y + 2), (x + s * 2, y - 3), (x, y - 8)], "#938361")
            paint.polygon([(x, y + 4), (x + s * 5, y - 3), (x + s * 5, y + 1)], "#706857")
            paint.line([(x, y + 4), (x + s * 2, y + 6)], "#938361")
    yield "damask", damask

    trim = Image.new("RGB", (32, 16), "#472c26")
    paint = ImageDraw.Draw(trim)
    for y in (1, 14):
        paint.line((0, y, 31, y), "#f2c475")
    for i in (0, 16):
        paint.polygon([(i, 8), (i + 8, 2), (i + 16, 8), (i + 8, 13)], "#994b2a", "#ffdf85")
        paint.ellipse((i + 5, 5, i + 10, 10), "#276464", "#dea84f")
        paint.point((i + 7, 6), "#ffe8b3")
    yield "filigree", trim

    page = Image.new("RGB", (32, 32), "#dcc397")
    paint = ImageDraw.Draw(page)
    paint.rectangle((2, 2, 29, 29), outline="#ab6a33")
    paint.rectangle((5, 5, 10, 11), "#872923", "#dfaa45")
    for y in range(5, 28, 3):
        paint.line((12 if y <= 11 else 5, y, rng.randrange(20, 28), y), "#66462a")
    yield "manuscript", page


def _transform(position):
    return {"position": list(position), "rotation": [0, 0, 0], "scale": [1, 1, 1]}


class _Room:
    def __init__(self, scene, directory):
        self.scene = scene
        self.directory = directory
        self.faces = defaultdict(list)
        self.textured = set()

    def material(self, name, color, emission=(0, 0, 0), tile=None):
        mat = {
            "id": "room-mat-" + name,
            "color": [*color, 1],
            "emissive": list(emission),
            "double_sided": False,
        }
        if tile is not None:
            path = self.directory / f"room-{name}.png"
            tile.save(path)
            mat["texture"] = {
                "uri": "window_study/" + path.name,
                "width": tile.width,
                "height": tile.height,
                "format": "RGBA16",
            }
            self.textured.add(name)
        self.scene["materials"].append(mat)

    def plane(self, mat, a, b, c, d, nx=1, ny=1, repeat=(1, 1)):
        """Bilinear grid, with subdivisions for the game's baked vertex lighting."""

        def vertex(i, j):
            u, v = i / nx, j / ny
            pos = tuple(
                round((1 - v) * ((1 - u) * l + u * r) + v * ((1 - u) * p + u * q), 5)
                for l, r, q, p in zip(a, b, c, d)
            )
            uv = (round(u * repeat[0], 5), round(v * repeat[1], 5)) if mat in self.textured else ()
            return pos, uv

        for j in range(ny):
            for i in range(nx):
                self.faces[mat].append(
                    (vertex(i, j), vertex(i + 1, j), vertex(i + 1, j + 1), vertex(i, j + 1))
                )

    def lathe(self, mat, x, z, profile, sides=6, *, bottom=False):
        """Closed rings in ascending order. Adjacent sections can share a radius."""

        def ring(h, radius, offset=0):
            return [
                (x + offset + radius * cos(tau * i / sides), h, z - radius * sin(tau * i / sides))
                for i in range(sides)
            ]

        levels = [ring(*p) for p in profile]
        for lower, upper in itertools.pairwise(levels):
            for i in range(sides):
                self.plane(mat, lower[i - 1], lower[i], upper[i], upper[i - 1])
        caps = [levels[-1]]
        if bottom:
            caps.append(reversed(levels[0]))
        for cap in caps:
            self.faces[mat].append([(tuple(round(c, 5) for c in v), ()) for v in cap])

    def solid(self, name, center, half):
        self.scene["entities"].append(
            {
                "id": "room-solid-" + name,
                "kind": "static",
                "transform": _transform(center),
                "collider": {"shape": "box", "center": [0, 0, 0], "half_size": list(half)},
            }
        )

    def light(self, name, pos, color, radius, intensity):
        self.scene["entities"].append(
            {
                "id": "room-light-" + name,
                "kind": "light",
                "transform": _transform(pos),
                "color": list(color),
                "radius": radius,
                "intensity": intensity,
            }
        )

    def write(self):
        # Batch disconnected shapes by finish, preserving UV seams.
        for name, faces in self.faces.items():
            vertices = {}
            indices = [[vertices.setdefault(v, len(vertices) + 1) for v in face] for face in faces]
            lines = [f"v {x} {y} {z}" for (x, y, z), _ in vertices]
            if name in self.textured:
                lines.extend(f"vt {u} {v}" for _, (u, v) in vertices)
            for face in indices:
                lines.append("f " + " ".join(f"{i}/{i}" if name in self.textured else str(i) for i in face))
            path = self.directory / f"room-{name}.obj"
            path.write_text("\n".join(lines) + "\n", encoding="ascii", newline="\n")
            self.scene["assets"].append({"id": "room-mesh-" + name, "uri": "window_study/" + path.name})
            self.scene["entities"].append(
                {
                    "id": "room-" + name,
                    "kind": "static",
                    "model": "room-mesh-" + name,
                    "material": "room-mat-" + name,
                    "transform": _transform((0, 0, 0)),
                }
            )


def _shell(room):
    w, h, d = 2.55, 3.65, 4.6
    room.solid("floor", (0, -0.1, 2.3), (w, 0.1, 2.3))
    room.solid("ceiling", (0, h + 0.1, 2.3), (w, 0.1, 2.3))
    room.solid("back", (0, h / 2, d + 0.1), (w, h / 2, 0.1))
    for s, side in ((-1, "left"), (1, "right")):
        room.solid(side, (s * (w + 0.1), h / 2, 2.3), (0.1, h / 2, 2.3))
        room.solid(side + "-jamb", (s * 2.235, h / 2, 0), (0.315, h / 2, 0.06))
    # A full-height window stop above the sill keeps jumping players indoors.
    room.solid("window", (0, h / 2, -0.07), (1.92, h / 2, 0.03))
    room.solid("desk", (0, 0.375, 0.5), (w, 0.375, 0.5))
    room.plane("tiles", (-w, 0, d), (w, 0, d), (w, 0, 0), (-w, 0, 0), 6, 5, (4, 4))
    room.plane("walnut", (-w, h, 0), (w, h, 0), (w, h, d), (-w, h, d), 3, 3, (3, 6))

    # Order the three walls as seen from inside the room.
    corners = [(w, 0), (w, d), (-w, d), (-w, 0)]
    for (x, z), (u, v) in itertools.pairwise(corners):
        for lo, hi, mat, rows, scale in (
            (0, 0.12, "ebony", 1, (1, 1)),
            (0.12, 1, "walnut", 1, (3, 1)),
            (1, 1.09, "filigree", 1, (12, 1)),
            (1.09, 3.46, "damask", 3, (7, 4)),
            (3.46, h, "walnut", 1, (2, 1)),
        ):
            room.plane(mat, (x, lo, z), (u, lo, v), (u, hi, v), (x, hi, z), 5, rows, scale)


def _window(room):
    # The inner contour runs up the left jamb and down the right jamb.
    # Each successive strip changes the arch's width, height and relief.
    left = [
        (-1.92, 0.75),
        (-1.92, 1.15),
        (-1.92, 1.55),
        (-1.92, 2.03),
        (-1.84, 2.39),
        (-1.61, 2.68),
        (-1.22, 2.89),
        (-0.68, 3.01),
    ]
    path = left + [(0, 3.1)] + [(-x, y) for x, y in reversed(left)]

    def contour(width, depth):
        return [(x * (1 + width / 1.92), y + width * max(0, (y - 2.03) / 1.07), depth) for x, y in path]

    inner = contour(0, 0)
    for width, depth, mat in (
        (0, 0.14, "stone"),
        (0.035, 0.175, "brass"),
        (0.08, 0.175, "ebony"),
        (0.104, 0.199, "gold"),
        (0.225, 0.199, "filigree"),
        (0.261, 0.16, "brass"),
        (0.275, 0, "ebony"),
        (0.63, 0, "damask"),
    ):
        outer = contour(width, depth)
        if mat == "damask":
            # Fit the spandrels exactly into the rectangular room corners.
            outer = [(x * 2.55 / 1.92, y, 0) if y <= 2.03 else (x * 2.55 / 1.84, 3.65, 0) for x, y in path]
        for a, b, c, d in zip(inner, inner[1:], outer[1:], outer):
            copies = max(1, round(dist(a, b) / 0.25)) if mat == "filigree" else 1
            room.plane(mat, a, b, c, d, repeat=(copies, 1))
        inner = outer

    # Reading ledge, built in across the full width of the room.
    w = 2.55
    room.plane("walnut", (-w, 0.75, 1), (w, 0.75, 1), (w, 0.75, 0), (-w, 0.75, 0), 12, 4, (3, 2))
    for lo, hi, mat, repeats in (
        (0, 0.58, "walnut", 3),
        (0.58, 0.63, "ebony", 1),
        (0.63, 0.72, "filigree", 14),
        (0.72, 0.75, "brass", 1),
    ):
        room.plane(mat, (-w, lo, 1), (w, lo, 1), (w, hi, 1), (-w, hi, 1), 8, 1, (repeats, 1))


def _candles(room):
    x, z = -1.28, 0.48
    room.lathe(
        "brass",
        x,
        z,
        [
            (0.75, 0.137),
            (0.783, 0.114),
            (0.803, 0.062),
            (0.85, 0.032),
            (0.928, 0.031),
            (0.966, 0.094),
            (0.989, 0.103),
        ],
        8,
    )
    room.lathe("gold", x, z, [(0.989, 0.104), (1.008, 0.104), (1.015, 0.084)], 8)
    room.lathe("wax", x, z, [(1.015, 0.054), (1.255, 0.053), (1.276, 0.043)], 8)
    room.lathe("flame", x, z, [(1.276, 0.012), (1.312, 0.038), (1.355, 0.026), (1.425, 0.004, 0.021)])
    room.light("wick", (x, 1.346, z), (1, 0.41, 0.094), 2.15, 3.8)
    room.light("blue", (0.76, 2.03, 0.48), (0.22, 0.49, 1), 3.7, 1.25)

    # Warm pool at the far end of the room from a small hanging lamp.
    room.lathe("ebony", 0.45, 3.58, [(2.59, 0.06), (2.64, 0.137), (2.68, 0.148)], bottom=True)
    room.lathe("glass", 0.45, 3.58, [(2.68, 0.13), (2.98, 0.14)])
    room.lathe("brass", 0.45, 3.58, [(2.98, 0.17), (3.082, 0.054), (3.1, 0.019), (3.65, 0.019)])
    room.light("pendant", (0.45, 2.79, 3.58), (1, 0.52, 0.19), 3.9, 2.35)


def _folio(room):
    """An open book on the sill, with a raised gutter and a red ribbon."""

    def p(u, v, h):
        return (1.06 + 0.965 * u - 0.26 * v, 0.75 + h, 0.37 + 0.26 * u + 0.965 * v)

    for lo, hi, end, base, top, mat in (
        (-0.35, 0.35, 0.235, 0, 0.022, "leather"),
        (-0.332, 0.332, 0.22, 0.022, 0.054, "vellum"),
    ):
        room.plane(mat, p(lo, end, top), p(hi, end, top), p(hi, -end, top), p(lo, -end, top))
        room.plane(mat, p(lo, end, base), p(hi, end, base), p(hi, end, top), p(lo, end, top))
        for edge in (lo, hi):
            delta = end if edge < 0 else -end
            room.plane(
                mat, p(edge, -delta, base), p(edge, delta, base), p(edge, delta, top), p(edge, -delta, top)
            )
    for edge in (-0.332, 0.332):
        a, b = sorted(((0, 0.091), (edge, 0.054)))
        room.plane(
            "manuscript", p(a[0], 0.22, a[1]), p(b[0], 0.22, b[1]), p(b[0], -0.22, b[1]), p(a[0], -0.22, a[1])
        )
    room.plane(
        "leather",
        p(-0.018, 0.31, 0.095),
        p(0.018, 0.31, 0.095),
        p(0.018, -0.2, 0.095),
        p(-0.018, -0.2, 0.095),
    )


def furnish(scene, directory):
    """Populate the room in an ordinary level. The caller supplies the spawn and the exterior."""
    room = _Room(scene, directory)
    for name, tile in _tiles():
        room.material(name, (1, 1, 1), tile=tile)
    room.material("ebony", (0.145, 0.124, 0.14))
    room.material("stone", (0.38, 0.355, 0.34))
    room.material("brass", (0.71, 0.452, 0.168))
    room.material("gold", (0.92, 0.65, 0.31), (0.18, 0.09, 0.01))
    room.material("wax", (0.9, 0.725, 0.472), (0.26, 0.114, 0.025))
    room.material("flame", (0, 0, 0), (1, 0.925, 0.56))
    room.material("glass", (0.4, 0.2, 0.04), (0.86, 0.55, 0.18))
    room.material("vellum", (0.8, 0.635, 0.36))
    room.material("leather", (0.5, 0.095, 0.047))
    _shell(room)
    _window(room)
    _candles(room)
    _folio(room)
    room.write()
