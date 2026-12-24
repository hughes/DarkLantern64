"""Collapse six orthographic views of Fruit.blend onto a reusable four-page stall."""

import hashlib
import json
from collections import defaultdict
from itertools import pairwise
from pathlib import Path

from PIL import Image

if __package__:
    from .window_impostors import bleed
    from .window_study import Page
else:
    from window_impostors import bleed
    from window_study import Page


ART = Path(__file__).resolve().parents[1] / "art/wick_lane/stall"
STANDS = (("west", [-3, 0, -13.9]), ("east", [7.9, 0, -13.9]))


def tiles():
    manifest = json.loads((ART / "bake.json").read_bytes())
    if hashlib.sha256((ART / "Fruit.blend").read_bytes()).hexdigest() != manifest["source"]:
        raise ValueError("Rebake Fruit.blend before cooking")

    def capture(name, size=(64, 32)):
        source = ART / f"{name}.png"
        if hashlib.sha256(source.read_bytes()).hexdigest() != manifest["captures"][name]:
            raise ValueError(f"Stale stall bake {name}")
        with Image.open(source) as image:
            return bleed(image.resize(size, Image.Resampling.LANCZOS))

    # Keep the two-sided cloth on its own page. This keeps the renderer
    # from submitting the reverse sides of all the closed wooden supports.
    trim = Image.new("RGB", (64, 32), "#1b1019")
    trim.paste(capture("lamp", (24, 32)))
    trim.paste(capture("post", (8, 32)), (24, 0))
    canvas = Image.new("RGB", (64, 32))
    canvas.paste(capture("hem", (64, 12)))
    canvas.paste(capture("canvas", (64, 20)), (0, 12))
    return {
        "wood": capture("wood"),
        "fruit": capture("fruit"),
        "canvas": canvas,
        "trim": trim,
    }


def geometry():
    pages = defaultdict(Page)

    def quad(mat, points, rect=(1, 1, 62, 30)):
        l, t, r, b = rect
        uv = [(l, b), (r, b), (r, t), (l, t)]
        pages[mat].face([(*p, u / 64, 1 - v / 32) for p, (u, v) in zip(points, uv, strict=True)])

    def wrap(mat, x, z, rx, rz, base, front, back, rect):
        corners = [
            (x - rx, z + rz, front),
            (x + rx, z + rz, front),
            (x + rx, z - rz, back),
            (x - rx, z - rz, back),
        ]
        for (a, b, h), (c, d, k) in pairwise(corners + corners[:1]):
            quad(mat, [(a, base, b), (c, base, d), (c, k, d), (a, h, b)], rect)

    wrap("wood", 0, 0, 1.38, 0.69, 0, 0.85, 1.39, (1, 1, 62, 30))
    quad(
        "fruit",
        [
            (-1.38, 0.85, 0.69),
            (1.38, 0.85, 0.69),
            (1.38, 1.39, -0.69),
            (-1.38, 1.39, -0.69),
        ],
    )
    for side in (-1, 1):
        for z, height in ((0.66, 2.36), (-0.66, 2.71)):
            wrap("trim", side * 1.42, z, 0.06, 0.06, 0, height, height, (25, 1, 30, 30))
        x = side * 1.13
        wrap("trim", x, 0.655, 0.12, 0.12, 1.55, 1.91, 1.91, (1, 1, 22, 30))
        for y, sign in ((1.55, -1), (1.91, 1)):
            rim = [(-1, 1), (1, 1), (1, -1), (-1, -1)]
            quad(
                "trim",
                [(x + i * 0.12, y, 0.655 + j * 0.12) for i, j in rim[::sign]],
                (25, 1, 30, 2),
            )
        for dx, dz in ((0.017, 0), (0, 0.017)):
            quad(
                "canvas",
                [
                    (x - dx, 1.91, 0.655 - dz),
                    (x + dx, 1.91, 0.655 + dz),
                    (x + dx, 2.37, 0.655 + dz),
                    (x - dx, 2.37, 0.655 - dz),
                ],
                (2, 13, 4, 30),
            )

    # Two-sided cloth with a real sag. Bake the scallops into the valance.
    for (z, y, v), (d, h, t) in pairwise([(0.91, 2.32, 30), (0, 2.45, 22), (-0.91, 2.8, 13)]):
        quad(
            "canvas",
            [(-1.54, y, z), (1.54, y, z), (1.54, h, d), (-1.54, h, d)],
            (1, t, 62, v),
        )
    for side, y in ((1, 2.32), (-1, 2.8)):
        z = side * 0.91
        quad(
            "canvas", [(-1.54, y - 0.23, z), (1.54, y - 0.23, z), (1.54, y, z), (-1.54, y, z)], (1, 1, 62, 10)
        )
    return pages


def add(scene, directory):
    pages = geometry()
    # Keep the flame and the baked speculars on the fruit. Let the stall
    # timbers fall into shadow below the counter and behind the stand.
    response = {
        "wood": ([1, 1, 1], [0.22, 0.23, 0.29]),
        "canvas": ([0.87, 0.87, 0.93], [0.32, 0.29, 0.33]),
        "fruit": ([0.46, 0.52, 0.58], [0.81, 0.72, 0.62]),
        "trim": ([0, 0, 0], [1, 1, 1]),
    }
    for key, pixels in tiles().items():
        page = pages[key]
        name = "stall-" + key
        lines = [f"v {x:.5f} {y:.5f} {z:.5f}" for x, y, z, _, _ in page.vertices]
        lines += [f"vt {u:.8f} {v:.8f}" for _, _, _, u, v in page.vertices]
        lines += ["f " + " ".join(f"{i}/{i}" for i in face) for face in page.faces]
        (directory / (name + ".obj")).write_text("\n".join(lines) + "\n", encoding="ascii", newline="\n")
        pixels.save(directory / (name + ".png"))
        uri = "wick_lane/" + name
        scene["assets"].append({"id": name + "-mesh", "uri": uri + ".obj"})
        scene["materials"].append(
            {
                "id": name + "-mat",
                "color": [*response[key][0], 1],
                "emissive": response[key][1],
                "double_sided": key == "canvas",
                "texture": {
                    "uri": uri + ".png",
                    "width": pixels.width,
                    "height": 32,
                    "format": "CI8",
                },
            }
        )
        for side, pos in STANDS:
            entity = {
                "id": name + "-" + side,
                "kind": "static",
                "model": name + "-mesh",
                "material": name + "-mat",
                "transform": {
                    "position": pos,
                    "rotation": [0, 0, 0],
                    "scale": [1, 1, 1],
                },
            }
            if key == "wood":
                entity["collider"] = {
                    "shape": "box",
                    "center": [0, 1.17, 0],
                    "half_size": [1.48, 1.17, 0.72],
                }
            scene["entities"].append(entity)
