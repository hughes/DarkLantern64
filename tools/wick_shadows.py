"""Bake small, stationary cast shadows into Wick Lane's existing paving geometry."""

from itertools import product
from math import floor, hypot

from PIL import Image

# World-space extents on the paving grid and the fixture that lights each patch.
# Only the cobbles beside these crates need individual texels. The surrounding
# street repeats the original tile, and all of it still receives vertex lighting.
PATCHES = {
    "crossing": (-2.65, 8, 0, 10.5),
    "apothecary": (0, 0, 2.65, 1.65),
    "bridge": (10.25, -6.25, 12, -1.75),
    "cut": (8.5, 1.65, 10.25, 4),
}
SCALE = 22


def coords(bounds, x, z):
    left, near, right, far = bounds
    return 1 + 61 * (x - left) / (right - left), 1 + 29 * (z - near) / (far - near)


def intersects(x, z, source, bounds):
    """Clip the segment from a cobble to a light against a ground-level box."""
    lx, ly, lz = source
    left, near, right, far, height = bounds
    start, end = 0, min(1, height / ly)
    for origin, delta, low, high in ((x, lx - x, left, right), (z, lz - z, near, far)):
        if abs(delta) < 1e-8:
            if not low <= origin <= high:
                return False
            continue
        lo, hi = (low - origin) / delta, (high - origin) / delta
        start, end = max(start, min(lo, hi)), min(end, max(lo, hi))
        if end < start:
            return False
    return True


def bake(tile, bounds, source, boxes):
    """Occlusion of an area source, with a short soft contact skirt at the base."""
    left, near, right, far = bounds
    lx, ly, lz = source
    samples = [(lx + a, ly, lz + b) for a, b in product((-0.16, 0, 0.16), repeat=2)]
    result = Image.new("RGB", (64, 32))
    pixels = tile.load()
    for v in range(32):
        z = near + (far - near) * (v - 1) / 29
        for u in range(64):
            x = left + (right - left) * (u - 1) / 61
            distance = min(hypot(max(a - x, x - c, 0), max(b - z, z - d, 0)) for a, b, c, d, _ in boxes)
            shadow = sum(any(intersects(x, z, p, box) for box in boxes) for p in samples) / len(samples)
            contact = max(0, 1 - distance / 0.24) ** 2
            edge = max(0, min(1, (u - 1) / 4, (62 - u) / 4, (v - 1) / 3, (30 - v) / 3))
            occlusion = edge * max(shadow, contact)
            rgb = pixels[floor(x * SCALE + 0.5) % 64, floor(z * SCALE + 0.5) % 32]
            # Block amber light more than the cool sky contribution.
            result.putpixel(
                (u, v), tuple(round(c * (1 - occlusion * k)) for c, k in zip(rgb, (0.89, 0.8, 0.56)))
            )
    return result


def prepare(street, path):
    entities = street.scene["entities"]
    lamps = {e["id"]: e["transform"]["position"] for e in entities if e["kind"] == "light"}
    crates = []
    for entity in entities:
        if entity["id"].startswith("wall-cargo-"):
            x, _, z = entity["transform"]["position"]
            w, h, d = entity["collider"]["half_size"]
            crates.append((x - w, z - d, x + w, z + d, 2 * h))
    with Image.open(path) as image:
        tile = image.convert("RGB").resize((64, 32), Image.Resampling.BOX)
    for name, bounds in PATCHES.items():
        x, z, x1, z1 = bounds
        boxes = [b for b in crates if b[0] < x1 and b[1] < z1 and b[2] > x and b[3] > z]
        shade = bake(tile, bounds, lamps["lamp-" + name], boxes)
        street.texture("shade-" + name, tile=shade, emission=(0, 0, 0))
