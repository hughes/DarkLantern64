"""Clip nonrectangular Meridian receivers into independently drawable CI8 pages."""
from collections import Counter, defaultdict
from dataclasses import dataclass
from fractions import Fraction
import json
from math import ceil, floor
from pathlib import Path

if __package__:
    from . import compile_level, cook_lighting
else:
    import compile_level, cook_lighting


GRID = 4
CACHE = 70  # DL_RENDER_BATCH_VERTICES, including Tiny3D's pair padding
UNITS = 1024
STEP = (61, 29)
CONTENT = Path(__file__).resolve().parents[1] / "content"


@dataclass(frozen=True)
class Vertex:
    pos: tuple
    st: tuple
    source: tuple  # Model-local front NightColors word offsets
    weight: tuple  # Third weight is 255 minus the first two


@dataclass
class Batch:
    lamp: int
    vertices: list
    indices: list


def _area(a, b, c):
    return (b[0]-a[0])*(c[1]-a[1]) - (c[0]-a[0])*(b[1]-a[1])


def _normal(a, b, c):
    u, v = [x-y for x,y in zip(b,a)], [x-y for x,y in zip(c,a)]
    return (u[1]*v[2]-u[2]*v[1], u[2]*v[0]-u[0]*v[2], u[0]*v[1]-u[1]*v[0])


def _clip(points, axis, edge, sign):
    """Sutherland-Hodgman half-plane cut. Keep on-edge vertices exactly once."""
    result = []
    for i, end in enumerate(points):
        start = points[i-1]
        a, b = start[axis]-edge, end[axis]-edge
        if a*b < 0:
            t = a/(a-b)
            result.append(tuple(x+t*(y-x) for x,y in zip(start,end)))
        if b*sign >= 0:
            result.append(end)
    return result


def _pages(triangle):
    xs, ys = zip(*triangle)
    for y in range(floor(min(ys)), ceil(max(ys))):
        row = _clip(_clip(triangle, 1, y, 1), 1, y+1, -1)
        for x in range(floor(min(xs)), ceil(max(xs))):
            polygon = _clip(_clip(row, 0, x, 1), 0, x+1, -1)
            if len(polygon) >= 3:
                yield x, y, polygon


def _fixed(value):
    # Match roundf for negative coordinates and ties.
    return floor(value+Fraction(1,2)) if value >= 0 else ceil(value-Fraction(1,2))


def _point(uv, triangle, area, positions, slots, x, y, portrait):
    weights = [_area(uv, triangle[i-2], triangle[i-1])/area for i in range(3)]
    pos = tuple(_fixed(sum(v*w for v,w in zip(axis,weights))*UNITS) for axis in zip(*positions))
    if any(abs(v)>32760 for v in pos):
        raise ValueError("Detail geometry exceeds the 1024-unit position scale")
    local = (uv[0]-x, uv[1]-y)
    st = tuple(_fixed(32*(1+coord*step)) for coord,step in zip(local[::-1] if portrait else local, STEP))

    # Sort active sources before rounding, so adjacent triangles agree on
    # shared edges even when they enumerate those endpoints in reverse.
    active = sorted((slot, w*255) for slot,w in zip(slots,weights) if w)
    source = tuple(slot for slot,_ in active) + (0,)*(3-len(active))
    packed = [floor(w) for _,w in active]
    order = sorted(range(len(active)), key=lambda i: packed[i]-active[i][1])
    for i in order[:255-sum(packed)]:
        packed[i] += 1
    return Vertex(pos, st, source, tuple((packed+[0])[:2]))


def _batches(lamp, triangles):
    ids, indices = {}, []
    for triangle in triangles:
        if len(ids)+sum(v not in ids for v in triangle) > CACHE:
            vertices = list(ids)
            yield Batch(lamp, vertices+vertices[:len(ids)%2], indices)
            ids, indices = {}, []
        indices.extend(ids.setdefault(v,len(ids)) for v in triangle)
    if ids:
        vertices = list(ids)
        yield Batch(lamp, vertices+vertices[:len(ids)%2], indices)


def _fixture(point):
    # Keep in sync with pier_fixture() in render_t3d.inc.
    x,_,z = point
    return (4 if x < 0 else 8) + (0 if z > 6 else 1 if z > 0 else 2 if z > -6 else 3)


def _uv(pair, size):
    # compile_level has flipped OBJ V to image-down. Restore the authored
    # decimal precision and map texel centres 0..N-1 to grid lines 0..4.
    uv = tuple(Fraction(round(value*10**9),10**9)*n*GRID/(n-1) for value,n in zip(pair,size))
    if any(v < 0 or v > GRID for v in uv):
        raise ValueError("Detail receiver UV outside its texel-centred image")
    return uv


def clip_mesh(mesh, size, *, pier_shade=False):
    """Return sixteen row-major lists of RSP batches in object coordinates."""
    if size not in ((32,64),(64,32)):
        raise ValueError("Expected a 2048-texel Meridian detail receiver")
    portrait = size[0] == 32
    results = [defaultdict(list) for _ in range(GRID*GRID)]
    uvs = [_uv(pair,size) for pair in mesh["uvs"]]
    points = [tuple(Fraction(str(v)) for v in p) for p in mesh["vertices"]]
    shared = {}
    for start in range(0,len(mesh["indices"]),3):
        face = mesh["indices"][start:start+3]
        positions = [points[i] for i in face]
        normal = _normal(*positions)
        lamp = _fixture(positions[0]) if pier_shade else 0
        if pier_shade and any(_fixture(p)!=lamp for p in positions):
            raise ValueError("Detail face straddles two pier lighting groups")
        triangle = [uvs[i] for i in face]
        area = _area(*triangle)
        if not area:
            raise ValueError("Degenerate detail UV triangle")
        # Smooth normals share one color per source vertex. Keep distinct
        # triangle corner slots for flat shading and authored normal seams.
        slots = [shared.setdefault(v,2*start+c) if mesh.get("normals") else 2*start+c
                 for c,v in enumerate(face)]
        covered = 0
        for x,y,polygon in _pages(triangle):
            clipped = [_point(uv,triangle,area,positions,slots,x,y,portrait) for uv in polygon]
            for i in range(2,len(polygon)):
                cut = _area(polygon[0],polygon[i-1],polygon[i])
                if not cut:
                    continue
                vertices = (clipped[0],clipped[i-1],clipped[i])
                packed = _normal(*(v.pos for v in vertices))
                tex = _area(*(v.st for v in vertices))
                if cut*area <= 0 or tex*area*(-1 if portrait else 1) <= 0 or sum(
                        a*b for a,b in zip(normal,packed)) <= 0:
                    raise ValueError(f"Detail triangle {start//3} lost winding in page {x},{y}")
                covered += cut
                results[y*GRID+x][lamp].append(vertices)
        if covered != area:
            raise ValueError("Incomplete detail triangle coverage")
    return [[batch for lamp, faces in page.items() for batch in _batches(lamp,faces)]
            for page in results]


def _simple(mesh, size):
    if len(mesh["vertices"]) != 4 or mesh["indices"] != [0,1,2,0,2,3]:
        return False
    if [_uv(uv,size) for uv in mesh["uvs"]] != [(0,4),(4,4),(4,0),(0,0)]:
        return False
    return all(abs(a+c-b-d)<1e-7 for a,b,c,d in zip(*mesh["vertices"]))


def layouts(state, surfaces):
    """Key by compiled mesh index. Several gate models share one texture."""
    selected = {f"meridian/{name}.png": name for name in surfaces}
    receivers = {}
    for model in state["models"]:
        texture = state["materials"][model["material"]].get("texture")
        if texture and texture["uri"] in selected:
            key = model["model"]
            name = selected[texture["uri"]]
            size = texture["width"],texture["height"]
            if receivers.setdefault(key,(name,size)) != (name,size):
                raise ValueError(f"Inconsistent texture binding for {key}")
    missing = set(selected.values()) - {name for name,_ in receivers.values()}
    if missing:
        raise ValueError(f"Missing Meridian detail receivers: {sorted(missing)}")
    result = {}
    # compile_level.header emits dl_demo_meshes in this order, including
    # shared character meshes. Never use material order as a mesh index.
    for index,(key,mesh) in enumerate(state["meshes"].items()):
        if key in receivers:
            name,size = receivers[key]
            if not _simple(mesh,size):
                result[index] = clip_mesh(mesh,size,pier_shade=name=="pier-shade")
    return result


def _array(values):
    return "{" + ",".join(map(str,values)) + "}"


def _header(state, geometry):
    mesh_ids = [0]*len(state["meshes"])
    ranges, batches, points, indices = [], [], [], []
    maximum = budget = 0
    for mesh,pages in geometry.items():
        mesh_ids[mesh] = len(ranges)+1
        rows, lamps = [], Counter()
        for page in pages:
            rows.append(_array((len(batches),len(page))))
            for batch in page:
                count = len(batch.vertices)
                lamps[batch.lamp] += count
                batches.append(_array((len(points),len(indices),count,len(batch.indices),batch.lamp)))
                for p in batch.vertices:
                    points.append(_array(map(_array,(p.pos,p.st,p.source,p.weight))))
                indices.extend(batch.indices)
        ranges.append(_array(rows))
        maximum = max(maximum,sum(lamps.values()))
        # The RSP retains the ordinary commands for all unselected piers.
        budget += max(lamps.values())
    if len(ranges)>255 or max(len(batches),len(points),len(indices))>65535:
        raise ValueError("Detail page geometry exceeds packed offsets")
    lines = [
        "/* Generated by tools/meridian_page_geometry.py. Page rows run top to bottom. */",
        "#include <stdint.h>",
        "typedef struct { uint16_t first, count; } DetailRange;",
        "typedef struct { uint16_t vertex, index, vertices, indices; uint8_t lamp; } DetailBatch;",
        "typedef struct { int16_t pos[3], st[2]; uint16_t source[3]; uint8_t weight[2]; } DetailVertex;",
        f"enum {{ DETAIL_MAX_VERTICES = {maximum}, DETAIL_VERTEX_BUDGET = {budget} }};",
        "static const uint8_t detail_mesh[] = "+_array(mesh_ids)+";",
    ]
    for declaration,rows in (("DetailRange detail_ranges[][16]",ranges),
                             ("DetailBatch detail_batches[]",batches),
                             ("DetailVertex detail_points[]",points)):
        lines.append(f"static const {declaration} = {{")
        lines.extend("    "+row+"," for row in rows)
        if not rows:
            lines.append("    {0},")
        lines.append("};")
    lines.append("static const uint8_t detail_indices[] = {")
    lines.extend("    "+",".join(map(str,indices[i:i+30]))+"," for i in range(0,len(indices),30))
    if not indices:
        lines.append("    0,")
    lines.append("};")
    return ("\n".join(lines)+"\n").encode("ascii")


def write_header(path, surfaces, cooked):
    """Check the exact mesh order and OBJ contents used by the ordinary cook."""
    data = json.loads((CONTENT/"meridian.json").read_bytes())
    state = compile_level.validate(data,CONTENT)
    state["renderer_source_sha256"] = compile_level.diagnostics.source_identity(data)
    header = compile_level.header(state["resolved_document"],state).encode()
    report = json.loads((Path(cooked)/"generated/lighting_report.json").read_bytes())
    if cook_lighting.digest(header) != report["recipe"]["header_sha256"]:
        raise ValueError("Stale Meridian scene for detail page geometry")
    cook_lighting.atomic(Path(path),_header(state,layouts(state,surfaces)))
