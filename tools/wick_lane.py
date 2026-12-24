"""Wick Lane. Cook the Blender shop row, market and Belfry scenery into one resident street."""

import json
from collections import defaultdict
from itertools import pairwise
from math import dist, exp
from pathlib import Path

from PIL import Image

if __package__:
    from . import wick_shadows, wick_stall
    from .window_impostors import digest
    from .window_study import Page, view
else:
    import wick_shadows
    import wick_stall
    from window_impostors import digest
    from window_study import Page, view

ROOT = Path(__file__).resolve().parents[1]
CONTENT = ROOT / "content"
ART = ROOT / "art/wick_lane"
BAKED = ART / "baked"
UNIT = (1, 1, 1)
DARK = (0, 0, 0)
FULL = (0.5, 0.5, 62.5, 30.5)
NIGHT = (0.15, 0.18, 0.28)
PAVING = "textures/streetlight-pavingstone.jpg"


def pose(pos, yaw=0, scale=UNIT):
    return {"position": list(pos), "rotation": [0, yaw, 0], "scale": list(scale)}


def collider(w, h, d):
    return {"shape": "box", "center": [0, 0, 0], "half_size": [w / 2, h / 2, d / 2]}


class Street:
    """Batch faces by material, keeping neighboring houses together within a page."""

    def __init__(self, scene, directory):
        self.scene, self.directory = scene, directory
        self.pages = defaultdict(Page)

    def texture(self, name, uri=None, tile=None, *, color=UNIT, emission=NIGHT, both=False):
        if tile is not None:
            uri = f"wick_lane/{name}.png"
            tile.save(self.directory / (name + ".png"))
        self.scene["materials"].append(
            {
                "id": "mat-" + name,
                "color": [*color, 1],
                "emissive": list(emission),
                "double_sided": both,
                "texture": {"uri": uri, "width": tile.width if tile is not None else 64, "height": 32, "format": "CI8"},
            }
        )

    def face(self, mat, points, rect=FULL, *, uv=None):
        if uv is None:
            a, b, c, d = rect
            uv = [(a, d), (c, d)]
            uv += [((a + c) / 2, b)] if len(points) == 3 else [(c, b), (a, b)]
        page = self.pages[mat]
        page.face(
            [(*(round(x, 6) for x in p), u / 64, 1 - v / 32) for p, (u, v) in zip(points, uv, strict=True)]
        )

    def solid(self, name, x, z, w, d, h=8, y=0):
        self.scene["entities"].append(
            {
                "id": "wall-" + name,
                "kind": "static",
                "transform": pose((x, y + h / 2, z)),
                "collider": collider(w, h, d),
            }
        )

    def light(self, name, pos, intensity, radius, color=(1, 0.34, 0.065)):
        self.scene["entities"].append(
            {
                "id": "lamp-" + name,
                "kind": "light",
                "transform": pose(tuple(round(v, 5) for v in pos)),
                "color": list(color),
                "radius": radius,
                "intensity": intensity,
            }
        )

    def mesh(self, name, page):
        lines = [f"v {x} {y} {z}" for x, y, z, _, _ in page.vertices]
        lines.extend(f"vt {u} {v}" for _, _, _, u, v in page.vertices)
        lines.extend("f " + " ".join(f"{i}/{i}" for i in f) for f in page.faces)
        (self.directory / (name + ".obj")).write_text("\n".join(lines) + "\n", encoding="ascii", newline="\n")
        self.scene["assets"].append({"id": "mesh-" + name, "uri": f"wick_lane/{name}.obj"})

    def write(self, shared_materials):
        for name, page in self.pages.items():
            self.mesh(name, page)
            self.scene["entities"].append(
                {
                    "id": name,
                    "kind": "static",
                    "model": "mesh-" + name,
                    "material": shared_materials.get(name, "mat-" + name),
                    "transform": pose(DARK),
                }
            )


def shop_lighting(image, key):
    """Retain the warm glass in each Blender elevation, darken unlit wood.

    The loft and display each share one material across their windows and
    framing. Encode the difference in the CI8 pages before palette reduction.
    """
    pixels = image.load()
    for y in range(392):
        if y < 168:
            # Cool reflected sky on plaster, warm transmission through panes.
            for x in range(384):
                r, g, b = pixels[x, y][:3]
                glass = max(0, min(1, (r - b - 18) / 70))
                pixels[x, y] = tuple(
                    round(c * (k + (1 - k) * glass)) for c, k in zip((r, g, b), (0.59, 0.64, 0.8))
                )
        elif key != "moon":
            # The door recess sits inside the collision wall. Bake reflected
            # warm light along its jamb, and roll off below the window sill.
            jamb = 270 if key == "bread" else 114
            below = max(0, min(1, (y - 300) / 24))
            foot = max(0, (y - 364) / 28)
            for x in range(384):
                door = x >= jamb if key == "bread" else x <= jamb
                if door:
                    spill = max(0, 1 - abs(x - jamb) / 93) ** 2 * max(0, 1 - abs(y - 241) / 135)
                    gain = (1 + 2.1 * spill, 1 + 0.94 * spill, 1 + 0.22 * spill)
                else:
                    gain = (1 - 0.46 * below - 0.18 * foot,) * 3
                pixels[x, y] = tuple(min(255, round(c * k)) for c, k in zip(pixels[x, y], gain))


def textures(s):
    data = json.loads((BAKED / "row.json").read_bytes())
    if digest(ART / "Shops.blend") != data["source"]:
        raise ValueError("Rebake Shops.blend before cooking")
    for bay in data["bays"]:
        key = bay["name"]
        src = BAKED / (key + ".png")
        if digest(src) != bay["rgb"]:
            raise ValueError("Stale shop bake " + key)
        with Image.open(src) as source:
            image = source.convert("RGB")
            shop_lighting(image, key)
            # Align the tile boundary with the door jamb. One portrait
            # CI8 page for the door, three for the glass, no horizontal cuts.
            for i, ((l, _), (r, _)) in enumerate(pairwise(bay["front"])):
                if i == 1:
                    continue
                count = 1 if r - l < 2 else 3
                strip = image.crop((round(l * 80), 168, round(r * 80), 392))
                strip = strip.resize((30 * count + 2, 64), Image.Resampling.LANCZOS)
                for j in range(count):
                    tile = strip.crop((j * 30, 0, j * 30 + 32, 64))
                    glass = count == 3 and key != "moon"
                    s.texture(
                        f"{key}-{i}{j}",
                        tile=tile.transpose(Image.Transpose.ROTATE_90),
                        color=(0.46, 0.5, 0.52) if glass else UNIT,
                        emission=(0.89, 0.79, 0.62) if glass else (0.27, 0.3, 0.39),
                    )
            s.texture(
                key + "-loft",
                tile=image.crop((0, 0, 384, 168)).resize((64, 32), Image.Resampling.LANCZOS),
                color=(0.55, 0.6, 0.68),
                emission=(0.8, 0.73, 0.59),
            )
    with Image.open(ART / "signs.png") as image:
        for i, (a, b) in enumerate([(0, 598), (598, 1254)]):
            s.texture(
                f"trade-{i}",
                tile=image.convert("RGB").crop((0, a, 1254, b)).resize((64, 32), Image.Resampling.LANCZOS),
                both=True,
                emission=(0.47, 0.44, 0.42),
            )
    for key in ("gallery-peaks", "gallery-bays", "quay-stone", "quay-slate"):
        s.texture(key, f"window_study/{key}.png")
    s.texture("flags", "window_study/quay-wharf.png", both=True)
    s.texture("joists", "window_study/room-walnut.png", color=(0.58, 0.6, 0.67), emission=(0.045, 0.06, 0.1))
    s.texture("setts", PAVING, emission=DARK)
    return data["bays"]


def bay_at(s, a, b, style, index, sign):
    """Front edges are ordered left to right as seen from the street."""
    width = dist(a, b)
    dx, dz = (b[0] - a[0]) / width, (b[1] - a[1]) / width

    def p(u, height, depth):
        return (a[0] + dx * width * u - dz * depth, height, a[1] + dz * width * u + dx * depth)

    # The portrait strips are stored rotated to fit the same 64x32 upload.
    key = style["name"]
    front = [(x / 4.8, d) for x, d in style["front"]]
    jetty = style["jetty"] + (0, 0.14, -0.09, 0.29, 0.04)[index % 5]
    sill = 2.8
    for i, ((l, dl), (r, dr)) in enumerate(pairwise(front)):
        if i == 1:
            s.face("joists", [p(l, 0, dl), p(r, 0, dr), p(r, sill, dr), p(l, sill, dl)])
            continue
        count = 1 if r - l < 0.5 else 3
        for j in range(count):
            u, v = l + (r - l) * j / count, l + (r - l) * (j + 1) / count
            s.face(
                f"{key}-{i}{j}",
                [p(u, 0, dl), p(v, 0, dr), p(v, sill, dr), p(u, sill, dl)],
                uv=[(62.5, 30.5), (62.5, 0.5), (0.5, 0.5), (0.5, 30.5)],
            )
    # Solid soffit, upper floor, end cheeks and pitched slate roof. Never
    # rely on a one-sided facade to close a right-angle street corner.
    height = sill + (2.18, 2.57, 1.96, 2.4, 2.05)[index % 5]
    s.face("joists", [p(0, sill, -0.1), p(1, sill, -0.1), p(1, sill, jetty), p(0, sill, jetty)])
    s.face(key + "-loft", [p(0, sill, jetty), p(1, sill, jetty), p(1, height, jetty), p(0, height, jetty)])
    for end, (_, depth) in enumerate((front[0], front[-1])):
        order = 1 if end else -1
        if depth:
            s.face("joists", [p(end, 0, depth), p(end, 0, 0), p(end, sill, 0), p(end, sill, depth)][::order])
        s.face(
            "gallery-bays",
            [p(end, sill, jetty), p(end, sill, -1.8), p(end, height, -1.8), p(end, height, jetty)][::order],
            (1, 1, 30, 30),
        )
    roof = height + min(3.1, width * 0.61)
    ridge = 0.43 if index % 2 else 0.54
    left, right, top = p(0, height, jetty), p(1, height, jetty), p(ridge, roof, jetty)
    offset = 32 * (index % 2)
    s.face("gallery-peaks", [left, right, top], (offset + 1, 1, offset + 30, 30))
    back = p(ridge, roof, -2.3)
    s.face("quay-slate", [p(0, height, -2.3), left, top, back])
    s.face("quay-slate", [right, p(1, height, -2.3), back, top])

    if sign:
        i = ("physic", "bread", "moon", "wick").index(key)
        u = 0.19 if i in (0, 3) else 0.81
        # A thin trade sign, perpendicular to the facade. The wooden
        # bracket continues beneath the overhanging first floor.
        x = 32 * (i % 2)
        s.face(
            f"trade-{i // 2}",
            [p(u, 2.03, 0.68), p(u, 2.03, 1.51), p(u, 2.79, 1.51), p(u, 2.79, 0.68)],
            (x + 1, 1, x + 30, 30),
        )
        s.face(
            "flags", [p(u, 2.79, 0.25), p(u, 2.79, 1.62), p(u, 2.89, 1.62), p(u, 2.89, 0.25)], (9, 25, 9, 25)
        )
    if key in ("physic", "bread") and width > 3.4:
        # A short canvas hood directly above the glass. Keep the trade
        # sign over the recessed door clear of both edges of the cloth.
        a0, b0 = (0.34, 0.97) if key == "physic" else (0.03, 0.66)
        s.face(
            "canvas",
            [p(a0, 2.37, 0.96), p(b0, 2.37, 0.96), p(b0, 2.76, 0.32), p(a0, 2.76, 0.32)],
            (1, 13, 62, 30),
        )
        s.face(
            "canvas",
            [p(a0, 2.22, 0.96), p(b0, 2.22, 0.96), p(b0, 2.37, 0.96), p(a0, 2.37, 0.96)],
            (1, 1, 62, 10),
        )


def blocks(s, bays):
    def row(a, b, sequence):
        # Uppercase places the trade sign. Small changes in plot widths and
        # staggered eaves break the rhythm of the four reusable shop designs.
        weights = [1, 0.87, 1.13, 0.98, 1.02][: len(sequence)]
        edge = a
        for j, (letter, weight) in enumerate(zip(sequence, weights, strict=True)):
            fraction = sum(weights[: j + 1]) / sum(weights)
            end = tuple(v + (w - v) * fraction for v, w in zip(a, b))
            i = "pbmw".index(letter.lower())
            bay_at(s, edge, end, bays[i], i + j, letter.isupper())
            edge = end

    row((-2.65, 15), (-2.65, -8), "pBmWp")
    row((2.65, 8), (2.65, 15), "Pm")
    row((2.65, -8), (2.65, 4), "mPm")
    row((2.65, 15), (-2.65, 15), "m")
    s.solid("west", -3.98, 3.5, 3.3, 23)
    s.solid("south", 0, 15.2, 5.3, 1.06)
    s.solid("corner", 7.7, 11.4, 10.76, 7.46)
    s.solid("island", 5.575, -2, 6.51, 12.66)

    row((-5, -8), (-5, -16), "Mb")
    row((-2.65, -8), (-5, -8), "m")
    row((8.5, -8), (2.65, -8), "p")
    row((-5, -16), (-1.9, -16), "m")
    row((1.9, -16), (12, -16), "Wmp")
    row((12, -16), (12, -8), "bm")
    s.solid("north", 3.5, -16.17, 17, 1)
    s.solid("court", -5.17, -12, 1, 8)
    s.solid("clocks", 0, -15.68, 4.32, 1.03)
    s.solid("east", 12.17, -5.5, 1, 21)

    row((8.5, 4), (8.5, -8), "wmm")
    row((12, -8), (12, 5), "pMb")
    row((2.65, 4), (8.5, 4), "W")
    row((12, 8), (2.65, 8), "mp")
    s.solid("doorpost", 12.17, 7.5, 1, 1)
    s.solid("transom", 12.17, 6, 1, 2, 5, 2.5)


def paving(s):
    # Short runs of quads support baked falloff on the paving. All sections
    # share world UVs and meet at the same edge vertices.
    s.solid("ground", 5.5, -0.5, 21, 31, 0.2, -0.2)
    wick_shadows.prepare(s, CONTENT / PAVING)
    xs = [-5, -2.65, -1.56, 0, 1.56, 2.65, 4.5, 6.5, 8.5, 10.25, 12, 13.8, 15.6]
    zs = [-16, -14.4, -12.6, -10.4, -8, -6.25, -4, -1.75, 0, 1.65, 4, 5, 7, 8, 10.5, 12, 13.5, 15]
    for z, z1 in pairwise(zs):
        for x, x1 in pairwise(xs):
            if (
                (x < 12 and z < -8)
                or (-2.65 <= x < 2.65)
                or (8.5 <= x < 12 and z < 8)
                or (2.65 <= x < 8.5 and 4 <= z < 8)
                or (x >= 12 and z == 5)
            ):
                points = [(x, 0, z1), (x1, 0, z1), (x1, 0, z), (x, 0, z)]
                # Sample the edge of each pool inside the quad. Keep the
                # shared edges intact, including where the streets meet.
                if (x, z) in {
                    (-1.56, 5),
                    (0, -6.25),
                    (8.5, 0),
                    (10.25, 0),
                    (10.25, 5),
                    (-5, -12.6),
                    (6.5, -12.6),
                    (4.5, 4),
                    (-2.65, 8),
                    (1.56, 0),
                    (-2.65, 1.65),
                    (-2.65, -8),
                    (10.25, -6.25),
                    (10.25, -4),
                    (8.5, 1.65),
                }:
                    mid = ((x + x1) / 2, 0, (z + z1) / 2)
                    faces = [(a, b, mid) for a, b in pairwise(points + points[:1])]
                else:
                    faces = [points]
                for name, bounds in wick_shadows.PATCHES.items():
                    left, near, right, far = bounds
                    if left <= x < right and near <= z < far:
                        for face in faces:
                            uv = [wick_shadows.coords(bounds, u, v) for u, _, v in face]
                            s.face("shade-" + name, face, uv=uv)
                        break
                else:
                    for face in faces:
                        s.face(
                            "setts",
                            face,
                            uv=[(u * wick_shadows.SCALE, v * wick_shadows.SCALE) for u, _, v in face],
                        )


def belfry(s):
    # Only use the gallery's open-backed relief beyond the north boundary.
    gallery = json.loads((CONTENT / "gallery_painted.json").read_bytes())
    for group in ("assets", "materials", "entities"):
        for row in gallery[group]:
            if "bake-lock-" in row["id"] or "bake-crown-" in row["id"]:
                if group == "entities":
                    row["transform"] = pose((1.16, 7.84, -6.6))
                elif group == "materials" and not row["id"].endswith(("lock-0", "crown-1", "crown-2")):
                    row["color"] = [*UNIT, 1]
                    row["emissive"] = [0.26, 0.28, 0.38]
                s.scene[group].append(row)
    # Backstop behind the tapered bottom course of the tower.
    s.face("quay-stone", [(-2, 0, -16), (2, 0, -16), (2, 6, -16), (-2, 6, -16)])


def twilight(s):
    # Fold the two upper rows of the Belfry panorama around the play area.
    # Reuse the cloud strips on the other three sides so there is only one moon.
    corners = [(-21, -24), (27, -24), (27, 24), (-21, 24), (-21, -24)]
    for col in (0, 2, 3, 4):
        for row in range(2):
            s.texture(f"sky-{col}-{row}", f"window_study/sky-{col}-{row}.png", color=DARK, emission=UNIT)
    s.texture("stars", "window_study/stars.png", color=DARK, emission=UNIT)
    for side, ((x, z), (a, b)) in enumerate(pairwise(corners)):
        for j, k in enumerate((0, 3 if not side else 4, 2)):
            for row in range(2):
                low = 11 - 8 * row

                def point(i, y, a=a, b=b, x=x, z=z):
                    return x + (a - x) * i / 3, y, z + (b - z) * i / 3

                s.face(
                    f"sky-{k}-{row}",
                    [point(j, low), point(j + 1, low), point(j + 1, low + 8), point(j, low + 8)],
                )
    s.face("stars", [(x, 19, z) for x, z in corners[:-1]], (0, 0, 320, 320))


def gate_mesh():
    # With just the four corners the whole leaf samples the dark doorframe.
    # Add two interior columns where the lanterns spill across the closed
    # face. Preserve the unit box and hinge used by both collision and use.
    gate = Page()
    for x, x1 in pairwise([-0.5, -0.35, 0.35, 0.5]):
        for y, y1 in pairwise([-0.5, 0.21, 0.5]):
            gate.face([(u, v, 0.5, u + 0.5, v + 0.5) for u, v in ((x, y), (x1, y), (x1, y1), (x, y1))])
    for a, b, c, d in [(0, 1, 2, 3), (3, 4, 7, 0), (2, 1, 6, 5), (0, 7, 6, 1), (3, 2, 5, 4)]:
        corners = [
            (-1, 1, -1),
            (1, 1, -1),
            (1, -1, -1),
            (-1, -1, -1),
            (-1, -1, 1),
            (1, -1, 1),
            (1, 1, 1),
            (-1, 1, 1),
        ]
        gate.face(
            [
                (*(n / 2 for n in corners[i]), u, v)
                for i, (u, v) in zip((a, b, c, d), ((0, 0), (1, 0), (1, 1), (0, 1)), strict=True)
            ]
        )
    return gate


def quests(s):
    # Vesper Hall's metal control and relic, in a small recess off the cut.
    hall = json.loads((CONTENT / "vesper_hall.json").read_bytes())
    s.scene["assets"].extend(a for a in hall["assets"] if a["id"] == "mesh-relic")
    s.mesh("gate", gate_mesh())
    s.scene["materials"].extend(
        m for m in hall["materials"] if m["id"] in ("mat-oak", "mat-mercury", "mat-relic")
    )
    # The door moves and cannot use a streamed static detail overlay.
    for m in s.scene["materials"]:
        if m["id"] == "mat-oak":
            m.pop("detail", None)
    s.scene["entities"].extend(
        [
            {
                "id": "treasury",
                "kind": "door",
                "model": "mesh-gate",
                "material": "mat-oak",
                "transform": pose((12, 1.25, 6), -90, (2, 2.5, 0.28)),
                "interaction_radius": 0.12,
                "collider": collider(1, 1, 1),
            },
            {
                "id": "bell",
                "kind": "control",
                "model": "mesh-relic",
                "material": "mat-mercury",
                "transform": pose((4.45, 1.35, -13.42), 0, (1.4, 1.4, 1.4)),
                "target": "treasury",
            },
            {
                "id": "star",
                "kind": "objective",
                "model": "mesh-relic",
                "material": "mat-relic",
                "transform": pose((14.18, 1.2, 6), -90, (1.18, 1.32, 1.18)),
            },
        ]
    )
    s.solid("vault-back", 15.8, 6, 0.4, 2)
    for z in (4.8, 7.2):
        s.solid("vault-" + str(int(z)), 13.8, z, 3.6, 0.4)
    s.solid("vault-top", 13.8, 6, 3.6, 2, 0.2, 2.5)
    path = [(11.67, 5), (15.6, 5), (15.6, 7), (11.67, 7)]
    for (x, z), (a, b) in pairwise(path):
        s.face("quay-stone", [(x, 0, z), (a, 0, b), (a, 2.5, b), (x, 2.5, z)])
    s.face("joists", [(x, 2.5, z) for x, z in path])
    s.face("quay-stone", [(11.67, 0, 7), (11.67, 0, 8), (11.67, 6, 8), (11.67, 6, 7)])
    s.face("quay-stone", [(11.67, 2.5, 5), (11.67, 2.5, 7), (11.67, 6, 7), (11.67, 6, 5)])
    s.face("quay-slate", [(11.67, 6, 5), (11.67, 6, 8), (13, 7.5, 8), (13, 7.5, 5)])
    for i, (x, z, h) in enumerate(((4.45, -13.42, 1.05), (14.18, 6, 0.76))):
        s.solid("base-" + str(i), x, z, 0.86, 0.86, h)

        def rim(w, y, x=x, z=z):
            return [(x + u * w, y, z + v * w) for u, v in ((-1, 1), (1, 1), (1, -1), (-1, -1))]

        for (w, y), (r, t) in pairwise([(0.44, 0), (0.28, 0.22), (0.28, h - 0.16), (0.45, h)]):
            low, high = rim(w, y), rim(r, t)
            for j in range(4):
                s.face("quay-stone", [low[j - 1], low[j], high[j], high[j - 1]])
        s.face("quay-wharf", rim(0.45, h), (12, 1, 45, 22))


def smooth(t):
    t = min(1, max(0, t))
    return t * t * (3 - 2 * t)


def lintel():
    """One brass lozenge on stained oak. Even the bevels span several texels."""
    tile = Image.new("RGB", (64, 32))
    for j in range(32):
        y = (j - 15.5) / 15.5
        for i in range(64):
            x = (i - 31.5) / 31.5
            bevel = exp(-((y + .65) / .24) ** 2) + .55 * exp(-((y - .57) / .19) ** 2)
            wood = (70 - 14 * y, 35 - 8 * y, 22 - 4 * y)
            base = [c + bevel * b for c, b in zip(wood, (68, 52, 24))]
            # The broad diamond echoes the gold relic inside the treasury.
            inset = smooth((1 - abs(x) * 4.6 - abs(y) * 1.35) * 3.5)
            brass = (231 - 43 * y, 165 - 88 * y, 69 - 63 * y)
            tile.putpixel((i, j), tuple(round(a + (b - a) * inset) for a, b in zip(base, brass)))
    return tile


def dress(s):
    def box(mat, x, z, y, w, d, h, rect=FULL, *, ornament=False):
        def rim(level):
            return [(x + a * w / 2, level, z + b * d / 2) for a, b in ((-1, 1), (1, 1), (1, -1), (-1, -1))]

        bottom, top = rim(y), rim(y + h)
        # Keep the ornament on the long upright faces. The narrow ends
        # and foreshortened undersides sample plain timber from the same page.
        cap = (7, 15, 7, 15) if mat == "goldleaf" else rect
        long_side = 0 if d > w else 1
        for j in range(4):
            face = FULL if ornament and j % 2 == long_side else rect
            s.face(mat, [bottom[j - 1], bottom[j], top[j], top[j - 1]], face)
        s.face(mat, top, cap)
        if y > 0:
            s.face(mat, bottom[::-1], cap)

    def lantern(name, x, z, y, power, reach):
        box("wicklight", x, z, y, 0.26, 0.26, 0.45, (1, 1, 22, 30))
        s.light(name, (x, y + 0.225, z), power, reach)

    # Painted fabric, iron suspension and luminous panes reuse the market sheets.
    s.texture("canvas", "wick_lane/stall-canvas.png", both=True, emission=(0.21, 0.21, 0.31))
    s.texture("cargo", "wick_lane/stall-wood.png", emission=(0.17, 0.18, 0.26))
    s.texture("goldleaf", tile=lintel(), emission=(0.34, 0.33, 0.31))
    plain = (7, 1, 7, 30)
    for name, x, z, radius, height, slope in [
        ("crossing", -0.84, 6.85, 2.6, 3.38, -0.23),
        ("arch", 0.67, -4.1, 2.6, 3.72, 0.35),
        ("cut", 10.25, 1.6, 1.72, 3.41, 0.27),
    ]:

        def point(t, drop, x=x, z=z, radius=radius, height=height, slope=slope):
            shift = x if x < 2 else 0
            return (x + radius * t - shift * abs(t), height + 0.73 * t * t - drop, z + t * slope)

        for i in range(-3, 3):
            a, b = i / 3, (i + 1) / 3
            s.face("flags", [point(a, 0.031), point(b, 0.031), point(b, 0), point(a, 0)], (2, 25, 2, 25))
            if i not in (-1, 0):
                mid = (a + b) / 2
                color = 3 if i % 2 else 36
                s.face(
                    "canvas",
                    [point(a + 0.03, 0.01), point(b - 0.03, 0.01), point(mid, 0.43)],
                    (color, 15, color + 4, 29),
                )
        s.face(
            "flags", [point(-0.01, 0.21), point(0.01, 0.21), point(0.01, 0), point(-0.01, 0)], (1, 25, 1, 25)
        )
        lantern(name, x, z, height - 0.69, 10.5, height + 0.95)

    # An enclosed passage between the upper rooms. The bridge breaks
    # the back street's silhouette and frames the exit from the market.
    s.solid("bridge", 10.25, -3.4, 3.5, 2.4, 2.3, 2.83)
    for z, left, right in ((-4.6, 12, 8.5), (-2.2, 8.5, 12)):
        s.face("wick-loft", [(left, 2.83, z), (right, 2.83, z), (right, 5.13, z), (left, 5.13, z)])
        box("goldleaf", 10.25, z, 2.76, 3.5, 0.17, 0.21, plain, ornament=True)
        s.face("quay-slate", [(left, 5.13, z), (right, 5.13, z), (right, 6.34, -3.4), (left, 6.34, -3.4)])
    s.face("joists", [(8.5, 2.83, -4.6), (12, 2.83, -4.6), (12, 2.83, -2.2), (8.5, 2.83, -2.2)])
    # Gold and silver at the treasury echo the isolated switch on the square.
    for side, z in (("north", 4.89), ("south", 7.11)):
        box("joists", 11.63, z, 0, 0.46, 0.24, 2.65)
        for y in (0.22, 2.34):
            box("goldleaf", 11.63, z, y, 0.48, 0.27, 0.15, plain)
        lantern("gate-" + side, 11.29, z, 1.86, 7.5, 3.62)
        box("joists", 11.32, z, 2.36, 0.42, 0.13, 0.07)
    box("goldleaf", 11.62, 6, 2.5, 0.56, 2.86, 0.32, plain, ornament=True)
    s.face("wick-loft", [(11.63, 2.82, 4.74), (11.63, 2.82, 7.26), (11.63, 5.81, 7.26), (11.63, 5.81, 4.74)])

    # Leave the centre of each lane and the loop through the market clear.
    for i, (x, z, count) in enumerate(
        [
            (-1.87, 9.41, 1),
            (-1.91, 3.11, 2),
            (1.79, 1.16, 1),
            (1.86, 0.34, 1),
            (1.85, -7.42, 2),
            (-3.94, -8.88, 1),
            (8.87, -9.06, 1),
            (11.21, -4.24, 1),
            (9.29, 2.91, 2),
            (6.53, 7.24, 1),
        ]
    ):
        for j in range(count):
            box("cargo", x, z, j * 0.61, 0.78 - 0.08 * j, 0.74 - 0.1 * j, 0.61)
        s.solid(f"cargo-{i}", x, z, 0.78, 0.74, 0.61 * count)


def spill_mask(rose):
    """Bake incident light across the paving. Rows run away from the source."""
    tile = Image.new("RGB", (32, 32))
    for j in range(32):
        y = (j - 15.5) / 15.5
        for i in range(32):
            x = (i - 15.5) / 15.5
            if rose:
                # The high window leaves an amber core between soft washes
                # of colored glass. Its tracery is visible only on the tower.
                falloff = smooth(1.12 * (1 - x * x - y * y))
                gold = exp(-3.5 * (x * x + (y + .15) ** 2))
                red = exp(-5 * ((x + .45) ** 2 + (y - .17) ** 2))
                blue = exp(-5 * ((x - .44) ** 2 + (y - .12) ** 2))
                tint = (
                    .35 + .74 * gold + .52 * red,
                    .19 + .7 * gold + .34 * blue,
                    .11 + .11 * gold + .53 * blue + .14 * red,
                )
            else:
                # The nearby shop window casts a broad pool that widens
                # and cools as it reaches across the lane.
                across = (x + .055 * y) / (.83 + .1 * y)
                along = (y + .25) / (.75 if y < -.25 else 1.25)
                falloff = smooth(1.09 * (1 - across ** 2)) * smooth(1 - along ** 2)
                hot = exp(-2.4 * (x * x + (y + .42) ** 2))
                tint = (.7 + .33 * hot - .14 * y, .51 + .49 * hot, .36 + .49 * hot)
            tile.putpixel((i, j), tuple(round(255 * falloff * min(1, c)) for c in tint))
    return tile


def light_street(s):
    # Seven nearby window groups. A short throw leaves a run of dark
    # cobbles between them. The bakery already casts a pool of light.
    for name, x, z in [
        ("herbs", -1.79, 11.92),
        ("physic", 1.79, 10.51),
        ("apothecary", 1.79, -1.67),
        ("square", -1.79, -6.45),
        ("bridge", 11.14, -5.1),
        ("wick", 6.57, 4.78),
        ("lane", 4.09, 7.22),
    ]:
        s.light(name, (x, 1.46, z), 4.7, 2.92, (1, 0.29, 0.05))
    # Each stall shares one emitter between its two small lanterns.
    for name, (x, _, z) in wick_stall.STANDS:
        s.light(name, (x, 1.73, z + 0.93), 6.4, 3.64)
    s.light("control", (4.45, 1.58, -13.1), 5.7, 3.42, (0.14, 0.59, 1))
    s.light("relic", (14.18, 1.42, 6), 5.4, 3.0, (1, 0.55, 0.09))
    s.texture("window-spill", tile=spill_mask(rose=False))
    s.texture("rose-spill", tile=spill_mask(rose=True))
    for name, src, end in [
        ("bakery", (-2.22, 1.85, 8.1), (-0.36, 0, 7.3)),
        ("rose", (0, 8.3, -14.9), (0.13, 0, -11.53)),
        ("underpass", (11.6, 1.69, -5.9), (10.12, 0, -5.83)),
    ]:
        rose = name == "rose"
        s.scene["projectors"].append(
            {
                "id": name,
                "position": list(src),
                "target": list(end),
                "pattern": "material",
                "texture": "mat-rose-spill" if rose else "mat-window-spill",
                "width": 4.5 if rose else 2.65,
                "height": 5.2 if rose else 3 if name == "underpass" else 4,
                "color": [1, 0.78, 0.72] if rose else [1, 0.59, 0.23],
                "shaft": 0.22 if name == "bakery" else 0,
                "dust": 0.66 if name == "bakery" else 0,
                "intensity": 0.77 if name == "underpass" else 1.06,
                "shadow": 0,
            }
        )


def generate(content=CONTENT):
    directory = content / "wick_lane"
    directory.mkdir(exist_ok=True)
    views = [
        view("lane", 0, 12.6),
        view("crossing", -1.4, 7.1, 130, 8),
        view("market", 0.85, -5.3, 177, 13),
        view("fruit", 0.32, -10.1, 219, 3),
        view("baker", 0.86, 5.92, 304, 2),
        view("return", 10.35, -10.97, -7, 8),
        view("treasury", 7.95, 6.18, 93, 3),
        view("reverse", -0.77, -12.96, 3, 7),
    ]
    scene = {
        "version": 2,
        "title": "Wick Lane",
        "render_settings": {"hardware_aa": True},
        "views": views,
        "test_starts": [
            dict(views[i], label=label)
            for i, label in [(1, "Crossing"), (2, "Market"), (5, "Back lane"), (7, "Southward")]
        ],
        "environment": {
            "ambient": [0.014, 0.025, 0.065],
            "moon_direction": [0.13, 0.94, -0.23],
            "moon_color": [0.36, 0.57, 1],
            "moon_intensity": 0.14,
            "exposure": 1,
            "fog_color": [0.066, 0.097, 0.205],
            "fog_near": 58,
            "fog_far": 64,
            "sky_top": [0.021, 0.036, 0.12],
            "sky_bottom": [0.08, 0.14, 0.24],
        },
        "assets": [],
        "materials": [],
        "projectors": [],
        "entities": [{"id": "visitor", "kind": "spawn", "transform": pose(views[0]["position"], 180)}],
    }
    s = Street(scene, directory)
    bays = textures(s)
    blocks(s, bays)
    belfry(s)
    light_street(s)
    quests(s)
    wick_stall.add(scene, directory)
    dress(s)
    paving(s)
    twilight(s)
    # Share the stall lanterns and the painted wood on the plinth caps.
    # That leaves two of the 64 material slots for the transmission maps.
    s.write({"wicklight": "stall-trim-mat", "quay-wharf": "mat-flags"})
    # Keep all users of each CI8 upload adjacent. Opaque surfaces own depth.
    scene["entities"].sort(
        key=lambda e: (e.get("material", "").startswith(("mat-sky", "mat-stars")), e.get("material", ""))
    )
    (content / "wick_lane.json").write_text(
        json.dumps(scene, indent=2) + "\n", encoding="ascii", newline="\n"
    )


if __name__ == "__main__":
    generate()
