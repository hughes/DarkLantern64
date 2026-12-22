"""Cook a matched flat and depth-layered view from the Belfry reading room.

The far matte and the foreground share a reference pinhole camera. The
foreground needs only a skyline contour and a few depth samples. Neither
the alpha mask nor a depth texture needs to survive into the ROM.
"""

import copy
import itertools
import json
from collections import defaultdict
from math import hypot
from pathlib import Path
from random import Random

from PIL import Image

if __package__:
    from . import window_quay, window_room
else:
    import window_quay
    import window_room

ROOT = Path(__file__).resolve().parents[1]
CONTENT = ROOT / "content"
ART = ROOT / "art/window_study"
EYE_Z = 3.32
FOCAL = 164
FAR = 52
# Reference image coordinates. Roof pages share the edge texel centres.
DX, DY = 63, 31
WIDTH, HEIGHT = 5 * DX, 4 * DY
SKY_TOP, ROOF_TOP = -67, -19
ROOF_HEIGHT = 2 * DY
DEPTHS = ((63, 22), (107, 22), (135, 29), (180, 29), (207, 21), (252, 21))


def view(name, x, z=EYE_Z, yaw=180, pitch=0):
    return {"id": name, "position": [x, 0, z], "yaw": yaw, "pitch": pitch}


def room(directory):
    views = [view(f"slide-{i}", x) for i, x in enumerate((-1.2, -0.8, -0.4, 0, 0.4, 0.8, 1.2))]
    views.append(view("at-sill", 0.55, 1.19, 180, -16))
    scene = {
        "version": 2,
        "title": "The Belfry",
        "views": views,
        "test_starts": [
            dict(views[i], label=label) for i, label in ((0, "Left"), (6, "Right"), (7, "At the sill"))
        ],
        "environment": {
            "ambient": [0.09, 0.114, 0.2],
            "moon_direction": [0.3, 0.68, -0.77],
            "moon_color": [0.37, 0.57, 1],
            "moon_intensity": 0.56,
            "exposure": 1,
            "fog_color": [0.04, 0.08, 0.17],
            "fog_near": 61,
            "fog_far": 64,
            "sky_top": [0.02, 0.04, 0.13],
            "sky_bottom": [0.12, 0.18, 0.29],
        },
        "assets": [],
        "materials": [],
        "entities": [
            {
                "id": "reader",
                "kind": "spawn",
                "transform": {
                    "position": [0, 0, EYE_Z],
                    "rotation": [0, 180, 0],
                    "scale": [1, 1, 1],
                },
            }
        ],
    }
    window_room.furnish(scene, directory)
    window_quay.build(scene, directory, Page)
    return scene


def projection(x, y, depth):
    """x is measured from the left texel, y from the eye line, both in design pixels."""
    side = max(0, -x, x - WIDTH)
    # Turn the panorama's ends toward the window. At grazing angles the
    # player sees a continuation, even when crouching against the desk.
    px = (min(WIDTH, max(0, x)) - WIDTH / 2) * depth / FOCAL
    return px, 1.5 - y * depth / FOCAL, (EYE_Z - depth) * (1 - side / (2 * DX))


def roof_depth(x):
    for (left, a), (right, b) in itertools.pairwise(DEPTHS):
        if x <= right:
            return a + (b - a) * (x - left) / (right - left)
    raise ValueError(x)


def sky_depth(x):
    # A plane 52 m away would clip at the 64 m far plane as the player
    # turns. Inscribe its front in a cylinder and return the sides to z=0.
    offset = min(WIDTH / 2, abs(x - WIDTH / 2))
    return FAR * FOCAL / hypot(FOCAL, offset)


class Page:
    """Opaque triangles using a single 64x32 CI8 upload."""

    def __init__(self):
        self.vertices = {}
        self.faces = []

    def face(self, corners):
        self.faces.append([self.vertices.setdefault(p, len(self.vertices) + 1) for p in corners])

    def strip(self, left, right):
        # Each endpoint contains x, distance, upper and lower y, and local UVs.
        def pair(p):
            x, d, top, bottom, u, v0, v1 = p
            return [(*projection(x, y, d), u / 64, 1 - v / 32) for y, v in ((top, v0), (bottom, v1))]

        a, b = pair(left)
        c, d = pair(right)
        corners = list(dict.fromkeys([b, d, c, a]))
        if len(corners) >= 3:
            self.face(corners)

    def emit(self, scene, directory, key, pixels):
        if not self.faces:
            return
        lines = [f"v {x:.6f} {y:.6f} {z:.6f}" for x, y, z, _, _ in self.vertices]
        lines += [f"vt {u:.8f} {v:.8f}" for _, _, _, u, v in self.vertices]
        lines += ["f " + " ".join(f"{i}/{i}" for i in face) for face in self.faces]
        (directory / (key + ".obj")).write_text("\n".join(lines) + "\n", encoding="ascii", newline="\n")
        pixels.save(directory / (key + ".png"))
        uri = "window_study/" + key
        scene["assets"].append({"id": "mesh-" + key, "uri": uri + ".obj"})
        scene["materials"].append(
            {
                "id": "mat-" + key,
                "color": [0, 0, 0, 1],
                "emissive": [1, 1, 1],
                "double_sided": False,
                "texture": {
                    "uri": uri + ".png",
                    "width": 64,
                    "height": 32,
                    "format": "CI8",
                },
            }
        )
        scene["entities"].append(
            {
                "id": key,
                "kind": "static",
                "material": "mat-" + key,
                "model": "mesh-" + key,
                "transform": {
                    "position": [0, 0, 0],
                    "rotation": [0, 0, 0],
                    "scale": [1, 1, 1],
                },
            }
        )


def fold(x):
    return abs(x) if x < 0 else min(x, 2 * WIDTH - x)


def background(scene, directory, name, image):
    # The RDP can sample just beyond an antialiased edge. Each page draws
    # 62 x 30 texels and borrows one texel of the next page on every side.
    # Both neighbouring triangles interpolate the same two rows at a seam.
    interior = image.resize((310, 120), Image.Resampling.LANCZOS)
    atlas = Image.new("RGB", (312, 122))
    atlas.paste(interior, (1, 1))
    for x, line in ((0, 1), (311, 310)):
        atlas.paste(atlas.crop((line, 1, line + 1, 121)), (x, 1))
    for y, line in ((0, 1), (121, 120)):
        atlas.paste(atlas.crop((0, line, 312, line + 1)), (0, y))
    pages = defaultdict(Page)
    cap = Page()
    for column in range(-2, 7):
        a, b = column * DX, (column + 1) * DX
        tile = min(fold(a), fold(b))
        step = DX // 3 if 0 <= column < 5 else DX
        for left in range(a, b, step):
            samples = [(x, sky_depth(x), 0.5 + (fold(x) - tile) * 62 / DX) for x in (left, left + step)]
            for row in range(4):
                top = SKY_TOP + row * DY
                pages[tile, row].strip(*[(x, d, top, top + DY, u, 0.5, 30.5) for x, d, u in samples])
            # Close over the room, including the view straight up from the
            # desk. Project the stars in XZ so the triangular fan stays seamless.
            rim = [projection(x, SKY_TOP, d) for x, d, _ in samples]
            cap.face([(x, y, z, x / 23, z / 12) for x, y, z in (*rim, (0, 26, EYE_Z))])
    stars = Image.new("RGB", (64, 32), (8, 13, 54))
    rng = Random(130)
    for _ in range(17):
        v = rng.randrange(26, 88)
        stars.putpixel((rng.randrange(64), rng.randrange(32)), (v - 8, v, v + 48))
    cap.emit(scene, directory, "stars", stars)
    for (tile, row), page in pages.items():
        x, y = (tile // DX) * 62, row * 30
        page.emit(
            scene,
            directory,
            f"{name}-{tile // DX}-{row}",
            atlas.crop((x, y, x + 64, y + 32)),
        )


def pad_edge(image, row, target, rows):
    """Converge to a uniform border so the overscan quads won't stretch stars or windows."""
    for i in range(rows):
        y = row + (i if row == 0 else -i)
        for x in range(image.width):
            src = image.getpixel((x, y))
            color = tuple(round(dst + (s - dst) * i / rows) for dst, s in zip(target, src))
            image.putpixel((x, y), color + src[3:])


def plates(art):
    sky = art[0].convert("RGB").resize((WIDTH + 1, HEIGHT + 1), Image.Resampling.LANCZOS)
    strip = art[1].convert("RGBA").resize((3 * DX + 1, ROOF_HEIGHT + 1), Image.Resampling.LANCZOS)
    pad_edge(sky, 0, (8, 13, 54), 7)
    pad_edge(sky, HEIGHT, (8, 10, 25), 6)
    pad_edge(strip, ROOF_HEIGHT, (7, 8, 17), 3)
    control = sky.copy()
    # Resolve both layers once for the flat control, before quantization.
    for x in range(DX, 4 * DX + 1):
        for y in range(ROOF_TOP - SKY_TOP, HEIGHT + 1):
            rgba = strip.getpixel((x - DX, min(ROOF_HEIGHT, y + SKY_TOP - ROOF_TOP)))
            alpha = rgba[3]
            bg = sky.getpixel((x, y))
            control.putpixel(
                (x, y),
                tuple((s * alpha + t * (255 - alpha) + 127) // 255 for s, t in zip(rgba, bg)),
            )
    return sky, strip, control


def contour(strip):
    # The source has solid eaves. Fill the filtering margin from the first
    # covered texel in each column to avoid a dark seam at the contour.
    pixels = strip.convert("RGB")
    heights = []
    for x in range(strip.width):
        top = next(y for y in range(strip.height) if strip.getpixel((x, y))[3] >= 128)
        heights.append(top)
        for y in range(top):
            pixels.putpixel((x, y), pixels.getpixel((x, top)))
    return pixels, heights


def simplify(heights, a, b):
    """Retain silhouette corners to within one sample along the roofline."""
    error, mid = max(
        (
            abs(heights[x] - heights[a] - (heights[b] - heights[a]) * (x - a) / (b - a)),
            x,
        )
        for x in range(a, b + 1)
    )
    if error <= 0.9:
        return [a, b]
    return simplify(heights, a, mid)[:-1] + simplify(heights, mid, b)


def foreground(scene, directory, strip):
    pixels, heights = contour(strip)
    pages = defaultdict(Page)
    for column in range(1, 4):
        start, end = column * DX, (column + 1) * DX
        tile = start - DX
        samples = heights[tile : tile + DX + 1]
        cuts = {start + i for i in simplify(samples, 0, DX)}
        base = sorted({start, end} | {x for x, _ in DEPTHS if start < x < end})
        cuts.update(base)
        # Split gradual changes of distance to bound perspective distortion.
        cuts.update(x for x in range(start + 6, end, 6) if roof_depth(x - 6) != roof_depth(x))
        xs = sorted(cuts)
        for a, b in itertools.pairwise(xs):
            left, right = samples[a - start], samples[b - start]
            points = [(a, left), (b, right)]
            if min(left, right) < DY < max(left, right):
                points.insert(1, (a + (DY - left) * (b - a) / (right - left), DY))
            for p, q in itertools.pairwise(points):
                for row in (0, 1):
                    edge = (row + 1) * DY
                    if min(p[1], q[1]) >= edge:
                        continue
                    ends = []
                    for x, height in (p, q):
                        top = max(row * DY, height)
                        ends.append(
                            (
                                x,
                                roof_depth(x),
                                ROOF_TOP + top,
                                ROOF_TOP + edge,
                                x - start,
                                top - row * DY,
                                DY,
                            )
                        )
                    pages[tile, row].strip(*ends)
    for (tile, row), page in pages.items():
        y = row * DY
        page.emit(
            scene,
            directory,
            f"roof-{tile // DX}-{row}",
            pixels.crop((tile, y, tile + 64, y + 32)),
        )


def generate(content=CONTENT):
    directory = content / "window_study"
    directory.mkdir(parents=True, exist_ok=True)
    base = room(directory)
    with (
        Image.open(ART / "belfry.png") as city,
        Image.open(ART / "gables.png") as houses,
    ):
        sky, strip, control = plates((city, houses))
    levels = []
    for label, title in (("depth", "01  Layered roofs"), ("flat", "02  Flat painting")):
        scene = copy.deepcopy(base)
        scene["title"] = title
        if label == "depth":
            foreground(scene, directory, strip)
            background(scene, directory, "sky", sky)
        else:
            background(scene, directory, "flat", control)
        source = f"window_{label}.json"
        (content / source).write_text(json.dumps(scene, indent=2) + "\n", encoding="utf-8", newline="\n")
        levels.append({"id": "window-" + label, "source": source})
    manifest = {"version": 1, "title": "The Belfry  /  Window study", "levels": levels}
    (content / "window_study.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8", newline="\n"
    )


if __name__ == "__main__":
    generate()
