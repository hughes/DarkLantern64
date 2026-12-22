"""Build three controlled gallery scenes with shared textures and a single exterior."""

import copy
import json
from collections import defaultdict
from itertools import pairwise
from math import cos, sin, tau

from PIL import Image, ImageDraw

if __package__:
    from . import window_gallery_room, window_impostors
    from . import window_study as study
else:
    import window_gallery_room
    import window_impostors
    import window_study as study


def _facades(directory, scene):
    """Two bays per CI8 upload. Keep the samples inside each bay's own border."""
    with Image.open(study.ART / "gables.png") as image:
        w, h = image.size

        # The original plate ends partway through each facade. Map just the
        # intact timberwork onto real gable triangles and wrap the corners.
        def piece(box):
            x, y, u, v = box
            return (
                image.crop((round(x * w), round(y * h), round(u * w), round(v * h)))
                .convert("RGB")
                .resize((32, 32), Image.Resampling.LANCZOS)
            )

        gables = (piece((0.025, 0.207, 0.193, 0.682)), piece((0.849, 0.24, 0.994, 0.687)))
        timber = (piece((0.011, 0.687, 0.175, 0.987)), piece((0.208, 0.805, 0.384, 0.989)))

    # The canal-level gate and the lock keeper's round window share a tile.
    stone = Image.new("RGB", (32, 32), "#10182a")
    p = ImageDraw.Draw(stone)
    for y in range(0, 31, 4):
        for x in range(-4 if y % 8 else 0, 32, 8):
            c = 32 + (x * 7 + y * 5) % 14
            p.rectangle((x, y, x + 6, y + 2), (c - 11, c - 1, c + 18))
    door = stone.copy()
    p = ImageDraw.Draw(door)
    for r, colour in ((12, "#495270"), (10, "#0a1020"), (9, "#281f22")):
        p.rounded_rectangle((16 - r, 15 - r, 16 + r, 41), r, colour)
    for x in range(9, 25, 3):
        p.line((x, 11, x, 31), "#100f19")
    for y in (14, 23):
        p.rectangle((7, y, 25, y + 1), "#0a1020")
    for x in range(12, 22, 3):
        p.line((x, 8, x, 11), "#ffb443")
    peak = Image.new("RGB", (32, 32), "#100f19")
    p = ImageDraw.Draw(peak)
    for x in range(2, 32, 3):
        p.line((x, 0, x, 31), "#39313a", 2)
    for x in (1, 30):
        p.line((x, 31, 16, 1), "#101123", 4)
        p.line((x, 31, 16, 1), "#4f6483")
    for r, color in ((8, "#060910"), (7, "#a46728"), (6, "#ffb328"), (4, "#ffe697")):
        p.ellipse((16 - r, 21 - r, 16 + r, 21 + r), color)
    for i in range(8):
        p.line((16, 21, 16 + round(6 * cos(i * tau / 8)), 21 + round(6 * sin(i * tau / 8))), "#572910")
    p.ellipse((14, 19, 18, 23), "#ffcd54", "#643214")
    p.rectangle((0, 29, 31, 31), "#120d18")
    for key, bays in (("peaks", gables), ("bays", timber), ("base", (door, peak))):
        tile = Image.new("RGB", (64, 32))
        for i, bay in enumerate(bays):
            tile.paste(bay, (i * 32, 0))
        tile.save(directory / f"gallery-{key}.png")
        mat = copy.deepcopy(next(m for m in scene["materials"] if m["id"] == "mat-quay-stone"))
        mat["id"] = "mat-gallery-" + key
        mat["texture"]["uri"] = f"window_study/gallery-{key}.png"
        scene["materials"].append(mat)


def _house(scene, directory, name, position, width, depth, rise, style, angle):
    """Local coordinates start on the front eave. All parts share one transform."""
    half = width / 2
    pages = defaultdict(study.Page)

    def face(mat, points, slot=None):
        lo, hi = (1.5, 61.5) if slot is None else (slot * 32 + 1.5, slot * 32 + 29.5)
        uv = [(lo, 29.5), (hi, 29.5)]
        uv += [((lo + hi) / 2, 1.5)] if len(points) == 3 else [(hi, 1.5), (lo, 1.5)]
        pages[mat].face([(*p, u / 64, 1 - v / 32) for p, (u, v) in zip(points, uv, strict=True)])

    # A peaked front, two roof pitches and a back. Looking through the other
    # window exposes the opposite side, even for the house in mid-channel.
    a, b, c, d = (-half, 0, 0), (half, 0, 0), (half, 0, -depth), (-half, 0, -depth)
    front, rear = (0, rise, 0), (0, rise, -depth)
    lock = name == "lock"
    gable = "gallery-base" if lock else "gallery-peaks"
    face(gable, [a, b, front], style)
    face(gable, [c, d, rear], style)
    face("quay-slate", [d, a, front, rear])
    face("quay-slate", [b, c, rear, front])
    bottom = -7.9 - position[1]
    for i, (left, right) in enumerate(pairwise([a, b, c, d, a])):

        def floor(y, ends=(left, right)):
            return [(x, y, z) for x, _, z in ends]

        for j in range(2):
            face(
                "gallery-bays",
                [*floor(-2.45 * (j + 1)), *reversed(floor(-2.45 * j))],
                0 if (i + style + j) % 3 == 0 else 1,
            )
        base = [*floor(bottom), *reversed(floor(-4.9))]
        if i == 0:
            face("gallery-base", base, 0)
        else:
            face("quay-stone", base)

    # Shared stone texture for the stack. The foot intersects the pitched roof.
    x = 0.48 * half if style == 0 else -0.48 * half
    z = -depth * 0.68
    corners = [(x - 0.29, z + 0.29), (x + 0.29, z + 0.29), (x + 0.29, z - 0.29), (x - 0.29, z - 0.29)]
    tip = 0.93 * rise
    for (l, m), (r, n) in pairwise(corners + corners[:1]):
        face("quay-stone", [(l, 0, m), (r, 0, n), (r, tip, n), (l, tip, m)])
    face("quay-stone", [(i, tip, k) for i, k in corners])

    if lock:
        # A signal pennant distinguishes the near silhouette from either bank.
        def brass(points, lit):
            u, v = (12, 9) if lit else (6, 15)
            pages["gallery-base"].face([(*pt, u / 64, 1 - v / 32) for pt in points])

        z = -0.38
        brass(
            [
                (-0.045, rise - 0.2, z),
                (0.045, rise - 0.2, z),
                (0.045, rise + 1.12, z),
                (-0.045, rise + 1.12, z),
            ],
            False,
        )
        brass([(0, rise + 0.58, z), (0.91, rise + 0.88, z), (0, rise + 1.08, z)], True)
        # The timber landing wraps around the water door.
        landing = bottom + 0.94
        face(
            "quay-stone",
            [
                (-2.15, landing, 0.95),
                (2.15, landing, 0.95),
                (2.15, landing, -depth),
                (-2.15, landing, -depth),
            ],
        )
        face(
            "quay-stone",
            [(-2.15, bottom, 0.95), (2.15, bottom, 0.95), (2.15, landing, 0.95), (-2.15, landing, 0.95)],
        )
        for s in (-1, 1):
            start, end = (0.95, -depth) if s > 0 else (-depth, 0.95)
            x = s * 2.15
            face("quay-stone", [(x, bottom, start), (x, bottom, end), (x, landing, end), (x, landing, start)])
    else:
        # Lower wings connect the taller buildings to the quay roof.
        edge = -half if name == "east" else half
        left, right = sorted((edge, edge + (5 if edge > 0 else -5.6)))
        height = 0.42 if name == "east" else -0.27
        face("quay-slate", [(left, -1.75, 0), (right, -1.75, 0), (right, height, -2.1), (left, height, -2.1)])
        face("gallery-bays", [(left, -4.7, 0), (right, -4.7, 0), (right, -1.75, 0), (left, -1.75, 0)], 1)
        x = left if edge < 0 else right
        end = [(x, -1.75, 0), (x, -1.75, -2.1), (x, height, -2.1)]
        side = [(x, -4.7, 0), (x, -4.7, -2.1), (x, -1.75, -2.1), (x, -1.75, 0)]
        face("gallery-peaks", end if edge > 0 else end[::-1], 0)
        face("gallery-bays", side if edge > 0 else side[::-1], 1)
    for mat, page in pages.items():
        key = f"house-{name}-{mat}"
        lines = [f"v {x:.6f} {y:.6f} {z:.6f}" for x, y, z, _, _ in page.vertices]
        lines += [f"vt {u:.8f} {v:.8f}" for _, _, _, u, v in page.vertices]
        lines += ["f " + " ".join(f"{v}/{v}" for v in f) for f in page.faces]
        (directory / (key + ".obj")).write_text("\n".join(lines) + "\n", encoding="ascii", newline="\n")
        scene["assets"].append({"id": "mesh-" + key, "uri": "window_study/" + key + ".obj"})
        scene["entities"].append(
            {
                "id": key,
                "kind": "static",
                "material": "mat-" + mat,
                "model": "mesh-" + key,
                "transform": {"position": position, "rotation": [0, angle, 0], "scale": [1, 1, 1]},
            }
        )


def generate(content=study.CONTENT):
    directory = content / "window_study"
    # Reference the original sky and quay files directly in both versions.
    gallery = json.loads((content / "window_depth.json").read_bytes())
    for group in ("assets", "materials", "entities"):
        gallery[group] = [item for item in gallery[group] if not item["id"].startswith("room-")]
    window_gallery_room.furnish(gallery, directory)
    view = study.view
    gallery["views"] = views = [
        view("west", -3.5),
        view("east", 3.5),
        view("middle", 0),
        view("west-sill", -3.5, 1.19, 180, -9),
        view("east-sill", 3.5, 1.19, 180, -9),
        dict(view("oblique", -3.5, 0.17, 163, -34), position=[-3.5, 0.75, 0.17]),
        view("west-inner", -2.3),
        view("east-inner", 2.3),
    ]
    gallery["test_starts"] = [
        dict(views[i], label=label)
        for i, label in [(1, "East window"), (3, "West sill"), (4, "East sill"), (2, "Between windows")]
    ]
    spawn = next(e for e in gallery["entities"] if e["kind"] == "spawn")
    spawn["transform"]["position"] = views[0]["position"]
    gallery["title"] = "03  Continuous roof strip"
    houses = copy.deepcopy(gallery)
    houses["title"] = "02  Individual houses"
    for group, prefix in (("assets", "mesh-roof-"), ("materials", "mat-roof-"), ("entities", "roof-")):
        houses[group] = [item for item in houses[group] if not item["id"].startswith(prefix)]
    painted = copy.deepcopy(houses)
    painted["title"] = "01  Blender impostors"
    window_impostors.add(painted, directory)
    _facades(directory, houses)
    _house(houses, directory, "west", [-11.6, 0.18, -17.8], 5.8, 4.8, 3.7, 0, 3)
    _house(houses, directory, "east", [9.55, 0.45, -17.7], 5.5, 4.5, 3.6, 1, -4)
    _house(houses, directory, "lock", [-1.16, -0.35, -9.2], 3.5, 3.9, 2.95, 1, 0)
    # Tiny3D retains only the current texture binding. Draw these opaque
    # pieces alongside the first use of their page, including the quay's
    # reused slate and stone. Keep each piece's own transform and bounds.
    entities = houses["entities"]
    first_use = {}
    for i, entity in enumerate(entities):
        if entity["id"].startswith(("house-", "quay-")):
            first_use.setdefault(entity["material"], i)
    houses["entities"] = [
        entity
        for _, entity in sorted(
            enumerate(entities), key=lambda item: first_use.get(item[1].get("material"), item[0])
        )
    ]
    manifest = {"version": 1, "title": "The Canal Gallery", "levels": []}

    def write(filename, data):
        (content / filename).write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8", newline="\n")

    for label, scene in (("painted", painted), ("houses", houses), ("strip", gallery)):
        filename = f"gallery_{label}.json"
        write(filename, scene)
        manifest["levels"].append({"id": "gallery-" + label, "source": filename})
    write("canal_gallery.json", manifest)


if __name__ == "__main__":
    generate()
