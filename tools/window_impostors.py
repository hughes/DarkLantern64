"""Fit opaque N64 relief meshes to the six Blender capture boxes.

Blender X, Y, Z maps to game X, -Z (forward), Y (height). The gallery sees
only the front and returns. Collapse depth offline instead of sampling it
per fragment. Glass, trim and the night lighting stay in the color bake.
"""

import hashlib
import json
import sys
import zlib
from array import array
from collections import deque
from itertools import pairwise
from statistics import median

from PIL import Image

if __package__:
    from . import window_study as study
else:
    import window_study as study


BAKED = study.ART / "baked"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class Capture:
    def __init__(self, box, direction):
        self.direction = direction
        meta = box["faces"][direction]
        key = f"{box['id']}-{direction}"
        for ext, field in ((".png", "rgb"), (".z16", "z16")):
            if digest(BAKED / (key + ext)) != meta[field]:
                raise ValueError(f"Stale capture {key}{ext}")
        self.width, self.height = meta["size"]
        self.scale = meta["scale"]
        self.lo, self.hi = box["min"], box["max"]
        self.center = [(a + b) / 2 for a, b in zip(self.lo, self.hi)]
        self.depth = array("H")
        self.depth.frombytes(zlib.decompress((BAKED / (key + ".z16")).read_bytes()))
        if sys.byteorder != "little":
            self.depth.byteswap()
        with Image.open(BAKED / (key + ".png")) as im:
            self.rgba = im.convert("RGBA")
        if self.rgba.size != (self.width, self.height) or len(self.depth) != self.width * self.height:
            raise ValueError("Capture dimensions disagree")

    def elevation(self, z):
        return 0.5 - (z - self.center[2]) * self.scale / self.height

    def back_edge(self, point):
        """End the side where that row's last ray still hits a surface."""
        x, y, z = point
        row = round(self.elevation(z) * self.height - 0.5)
        pixels = self.depth[self.width * row : self.width * (row + 1)]
        if self.direction == "right":
            pixels.reverse()
        last = next((i for i, d in enumerate(pixels) if d), self.width)
        rear = self.center[1] + (0.5 * self.width - last - 0.5) / self.scale
        return x, max(y + 0.04, rear), z

    def profile(self, z, limits):
        """Sample a scanline in world space, rejecting unrelated overhangs."""
        y = round(self.elevation(z) * self.height - 0.5)
        row = self.depth[self.width * y : self.width * (y + 1)]
        x0 = self.center[0]
        result = []
        for i, d in enumerate(row):
            if not d:
                continue
            x = (i + 0.5 - self.width * 0.5) / self.scale
            dist = self.lo[1] + (self.hi[1] - self.lo[1]) * (d - 1) / 65534
            if limits[0] <= x <= limits[1] and limits[2] <= dist <= limits[3]:
                result.append((x + x0, dist))
        if not result:
            raise ValueError(f"No visible surface at {z} m in {limits}")
        return result


def bleed(image):
    """Populate transparent filter margins from the closest covered texel."""
    rgb = image.convert("RGB")
    mask = image.getchannel("A").point(lambda a: 255 if a >= 50 else 0)
    todo = deque((x, y) for y in range(image.height) for x in range(image.width) if mask.getpixel((x, y)))
    while todo:
        x, y = todo.popleft()
        for i, j in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            if 0 <= i < image.width and 0 <= j < image.height and not mask.getpixel((i, j)):
                rgb.putpixel((i, j), rgb.getpixel((x, y)))
                mask.putpixel((i, j), 255)
                todo.append((i, j))
    return rgb


class Atlas:
    """One strip of 64x32 uploads, with gutters on each side of every view."""

    def __init__(self, key, rows, captures):
        self.key = key
        self.pages = [study.Page() for _ in range(rows)]
        self.height = 30 * rows
        self.image = Image.new("RGB", (64, self.height + 2))
        self.slots = {}
        span = 64 // len(captures)
        for i, cam in enumerate(captures):
            tile = bleed(cam.rgba.resize((span - 2, self.height), Image.Resampling.LANCZOS))
            start = i * span
            self.image.paste(tile, (start + 1, 1))
            for x, col in ((start, 0), (start + span - 1, span - 3)):
                self.image.paste(tile.crop((col, 0, col + 1, self.height)), (x, 1))
            self.slots[cam] = (start + 0.5, span - 2)
        for y, src in ((0, 1), (self.height + 1, self.height)):
            self.image.paste(self.image.crop((0, src, 64, src + 1)), (0, y))

    def breaks(self, cam):
        return [
            cam.center[2] + (0.5 - k / len(self.pages)) * cam.height / cam.scale
            for k in range(1, len(self.pages))
        ]

    def face(self, cam, points, axis=0, sign=1):
        # Points are ordered counterclockwise as seen by the player.
        row = int(cam.elevation(sum(p[2] for p in points) / len(points)) * len(self.pages))
        base, width = self.slots[cam]
        polygon = []
        for pos in points:
            u = 0.5 + sign * (pos[axis] - cam.center[axis]) * cam.scale / cam.width
            v = cam.elevation(pos[2]) * self.height - row * 30
            u = base + max(0, min(1, u)) * width
            if not -0.001 <= v <= 30.001:
                raise ValueError("Unsplit texture boundary")
            x, y, z = pos
            polygon.append((x, z, -y, u / 64, 1 - (0.5 + min(30, max(0, v))) / 32))
        for i in range(2, len(polygon)):
            self.pages[row].face((polygon[0], polygon[i - 1], polygon[i]))

    def emit(self, scene, directory):
        for i, page in enumerate(self.pages):
            page.emit(scene, directory, f"bake-{self.key}-{i}", self.image.crop((0, i * 30, 64, i * 30 + 32)))


def simplify(points):
    """Keep breaks in depth greater than 12 cm. Smaller relief stays in the bake."""
    if len(points) < 3:
        return points
    x0, y0, _ = points[0]
    x1, y1, _ = points[-1]
    error, index = max(
        (abs(y - y0 - (x - x0) * (y1 - y0) / (x1 - x0)), i) for i, (x, y, _) in enumerate(points)
    )
    if error < 0.12:
        return [points[0], points[-1]]
    return simplify(points[: index + 1])[:-1] + simplify(points[index:])


def join(lower, upper):
    """Join unequal scan lines, retaining every shared vertex at the next strip."""
    i = j = 0
    while i + 1 < len(lower) or j + 1 < len(upper):
        if j + 1 == len(upper) or (i + 1 < len(lower) and lower[i + 1][0] <= upper[j + 1][0]):
            yield lower[i], lower[i + 1], upper[j]
            i += 1
        else:
            yield lower[i], upper[j + 1], upper[j]
            j += 1


class Relief:
    def __init__(self, box, front, sides):
        self.key = box["id"]
        self.cam = Capture(box, "front")
        self.front = Atlas(self.key, front, [self.cam])
        self.sides = sides

    def piece(self, levels, steps=4, bounds=(-10, 10, 0, 30), wrap=True):
        # Boundaries are in world metres. Include the exact page junctions
        # of the front and both returns so all three share the same vertices.
        low, high = min(levels), max(levels)
        cuts = set(levels)
        cams = [(self.front, self.cam)] + (self.sides if wrap else [])
        for atlas, cam in cams:
            cuts.update(z for z in atlas.breaks(cam) if low < z < high)

        def line(z):
            samples = self.cam.profile(z, bounds)
            left, right = samples[0][0], samples[-1][0]
            if right - left < 0.08:
                left, right = left - 0.04, right + 0.04
            points = []
            for i in range(steps + 1):
                x = left + (right - left) * i / steps
                # Median of nearby rays keeps thin glass leading and trim
                # in the texture while retaining projecting bays and dormers.
                depths = [d for px, d in samples if abs(px - x) <= 0.12]
                d = median(depths) if depths else min(samples, key=lambda p: abs(p[0] - x))[1]
                points.append((x, d, z))
            return simplify(points)

        for lower, upper in pairwise([line(z) for z in sorted(cuts)]):
            for triangle in join(lower, upper):
                self.front.face(self.cam, triangle)
            if not wrap:
                continue
            for index, (atlas, cam) in zip((0, -1), self.sides, strict=True):
                a, b = lower[index], upper[index]
                side = [a, cam.back_edge(a), cam.back_edge(b), b]
                if index == 0:
                    side.reverse()
                atlas.face(cam, side, axis=1, sign=1 if cam.direction == "right" else -1)


def add(scene, directory):
    data = json.loads((BAKED / "boxes.json").read_bytes())
    if digest(study.ART / "Canal.blend") != data["source"]:
        raise ValueError("Rebake Canal.blend before cooking")
    boxes = {b["id"]: b for b in data["boxes"]}

    for name in ("crown", "lock"):
        pair = [Capture(boxes[name], d) for d in ("left", "right")]
        returns = Atlas(name + "-side", 2, pair)
        mesh = Relief(boxes[name], 3, [(returns, cam) for cam in pair])
        if name == "lock":
            mesh.piece([-7.84, -7.5, -6.5, -5.18, -5, -4.55, -3.12, -2.86, -2.41, -1.4, -1.04, -0.82])
        else:
            mesh.piece(
                [-1.08, -0.9, -0.5, 0.05, 0.4, 0.98, 1.4, 1.8, 2.25, 2.85, 3.21, 3.37], bounds=(-3, 3, 8, 9.6)
            )
            mesh.piece([1.1, 2.15, 2.7, 3.19, 3.3, 3.53], 2, (-1.6, -0.68, 11, 13), False)
            mesh.piece([3.24, 3.47, 4.21, 4.58, 5.04, 5.23], 1, (-0.2, 0.075, 8, 10), False)
            mesh.piece([4.26, 4.39, 4.42, 4.54, 4.72, 4.83], 2, (0.055, 1.5, 8, 10), False)
        mesh.front.emit(scene, directory)
        returns.emit(scene, directory)

    names = ("guild", "guild-wing", "oriel", "oriel-wing")
    cheeks = [Capture(boxes[key], "right" if key.startswith("guild") else "left") for key in names]
    shared = Atlas("bank-sides", 1, cheeks)
    for name, cam in zip(names, cheeks, strict=True):
        mesh = Relief(boxes[name], 2, [(shared, cam)] * 2)
        if name == "guild":
            mesh.piece(
                [
                    -4.21,
                    -2.65,
                    -1.41,
                    -0.91,
                    -0.79,
                    -0.3,
                    -0.18,
                    0.32,
                    0.46,
                    0.92,
                    1.08,
                    1.57,
                    1.68,
                    2.15,
                    2.3,
                    2.78,
                    2.93,
                    3.38,
                    3.62,
                    4.25,
                    4.49,
                    4.72,
                    5,
                    5.41,
                ],
                3,
            )
        elif name == "oriel":
            mesh.piece(
                [
                    -4.2,
                    -3.56,
                    -3.14,
                    -2.43,
                    -1.05,
                    -0.82,
                    -0.61,
                    0.12,
                    0.82,
                    1.36,
                    2.18,
                    3.21,
                    3.88,
                    4.12,
                    4.56,
                    4.68,
                ],
                6,
            )
        else:
            west = name == "guild-wing"
            mesh.piece([-4.2, -2.86, -2.5, -2.25, -1.87, -1, -0.45, 0.12, 0.62 if west else 0.67], 8)
            for x in [1.5] if west else [-2.37, 1.87]:
                mesh.piece(
                    [0.41, 1.16, 1.65, 1.82, 2.14 if west else 2.01], 2, (x - 0.52, x + 0.52, 18, 21), False
                )
        mesh.front.emit(scene, directory)
    shared.emit(scene, directory)
