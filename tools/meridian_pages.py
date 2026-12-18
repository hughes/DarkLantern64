"""Cook the Meridian detail layers into fixed-size, independently readable DFS pages."""
from collections import defaultdict
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import struct
from zlib import crc32

from PIL import Image

if __package__:
    from . import cook_lighting, meridian_surfaces
else:
    import cook_lighting
    import meridian_surfaces


CONTENT = Path(__file__).resolve().parents[1] / "content"
SURFACES = ("archive-10", "charts-11", "clock-10")
WIDTH, HEIGHT = 64, 32
STEP_X, STEP_Y = WIDTH-3, HEIGHT-3
GRID = 4
PAGE = struct.Struct(">2048s256H256H")


def _colors(image, original):
    """Share both color and lighting reference across overlapping page rims.

    Centre a cell on each page boundary and two between boundaries. Each
    page intersects exactly 4x4 cells, with up to 16 colors per cell. This
    bounds CI8 usage and keeps similar colors under different lights local.
    """
    portrait = original[0] < original[1]
    sx, sy = (STEP_Y, STEP_X) if portrait else (STEP_X, STEP_Y)
    w, h = GRID*sx+1, GRID*sy+1
    detail = image.resize((w, h), Image.Resampling.LANCZOS)
    cells = defaultdict(list)
    for y in range(h):
        for x in range(w):
            cells[(3*x+sx//2)//sx, (3*y+sy//2)//sy].append((x, y))
    colors = {}
    for points in cells.values():
        pixels = Image.new("RGB", (len(points), 1))
        pixels.putdata([detail.getpixel(p) for p in points])
        reduced = pixels.quantize(colors=16, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
        groups = defaultdict(list)
        for p, (r, g, b) in zip(points, reduced.convert("RGB").getdata(), strict=True):
            rgba = ((r >> 3) << 11) | ((g >> 3) << 6) | ((b >> 3) << 1) | 1
            groups[rgba].append(p)
        for rgba, members in groups.items():
            # Sample an actual member nearest the centroid. A mean position
            # alone could land on the other side of a lit shelf or mullion.
            cx, cy = (sum(axis)/len(members) for axis in zip(*members))
            x, y = min(members, key=lambda p: (p[0]-cx)**2 + (p[1]-cy)**2)
            ox, oy = original
            texel = round(y*(oy-1)/(h-1))*ox + round(x*(ox-1)/(w-1))
            for p in members:
                colors[p] = (rgba, texel)
    return colors


def _pages(image, original):
    """One shared edge centre and two adjacent filter samples overlap."""
    colors = _colors(image, original)
    portrait = original[0] < original[1]
    for row in range(GRID):
        for column in range(GRID):
            palette = {}
            indices = bytearray()
            for t in range(HEIGHT):
                for s in range(WIDTH):
                    # Transpose the portrait pages in TMEM, retaining page order.
                    u = min(GRID*STEP_X, max(0, (row if portrait else column)*STEP_X+s-1))
                    v = min(GRID*STEP_Y, max(0, (column if portrait else row)*STEP_Y+t-1))
                    key = colors[(v, u) if portrait else (u, v)]
                    indices.append(palette.setdefault(key, len(palette)))
            rgba, texels = zip(*palette)
            padding = 256-len(palette)
            yield PAGE.pack(indices, *rgba, *([1]*padding), *texels, *([0]*padding))


def write_pages(cooked: Path, header_path: Path, bin_path: Path) -> dict:
    """Bind the page table to the same source and texture IDs as the base ROM."""
    textures = json.loads((cooked/"generated/texture_report.json").read_bytes())["textures"]
    patches = {patch.name: patch for patch in meridian_surfaces.receivers()}
    blob = bytearray()
    metadata, definitions, checksums = [], [], []
    for name in SURFACES:
        uri = f"meridian/{name}.png"
        ids = [i for i, spec in enumerate(textures) if spec["uri"] == uri]
        if len(ids) != 1:
            raise ValueError(f"Missing or duplicate detail receiver {name}")
        texture = textures[ids[0]]
        patch = patches[name]
        raw = (CONTENT/uri).read_bytes()
        digest = sha256(raw).hexdigest()
        if (texture["source_sha256"] != digest or texture["format"] != "CI8"
                or (texture["width"], texture["height"]) != patch.size
                or patch.size not in ((64, 32), (32, 64))):
            raise ValueError(f"Stale source or incompatible detail receiver {name}")
        with Image.open(BytesIO(raw)) as image:
            if image.mode != "RGB" or image.format != "PNG":
                raise ValueError(f"Expected an RGB detail source for {name}")
            metadata.append(dict(name=name, texture=ids[0], source_sha256=digest,
                                 source_size=list(image.size), transposed=patch.size[0] == 32,
                                 offset=len(blob)))
            for block in _pages(image, patch.size):
                checksums.append(crc32(block))
                blob.extend(block)
        # Use the receiver corners themselves to generate game-space bounds.
        axes = list(zip(*((x, z, -y) for x, y, z in patch.corners)))
        def vector(op):
            return "{" + ",".join(str(op(axis)) for axis in axes) + "}"
        definitions.append(f"    {{{ids[0]}, {vector(min)}, {vector(max)}}}, /* {name} */")

    lines = ["/* Generated by tools/meridian_pages.py. No detail pixels linked into the ROM image. */",
             "static const PageSurface page_surfaces[] = {", *definitions, "};",
             "static const uint32_t page_crc[] = {"]
    for i in range(0, len(checksums), GRID):
        lines.append("    " + ", ".join(f"0x{v:08x}u" for v in checksums[i:i+GRID]) + ",")
    lines.append("};")
    cook_lighting.atomic(bin_path, bytes(blob))
    cook_lighting.atomic(header_path, ("\n".join(lines)+"\n").encode("ascii"))
    return dict(path="romfs/meridian.pages", sha256=sha256(blob).hexdigest(), bytes=len(blob),
                page_bytes=PAGE.size, page_count=len(checksums), page_crc32=checksums,
                surfaces=metadata, grid=[GRID, GRID], step=[STEP_X, STEP_Y])
