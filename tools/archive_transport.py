"""Compile scene-linear light groups into fixed-index CI8 chamber textures."""
from collections import defaultdict
from hashlib import sha256
from io import BytesIO
import json
from math import dist, isfinite, sqrt
from pathlib import Path
import struct

from PIL import Image

if __package__:
    from .meridian_surfaces import CHAMBER_GROUPS, transport_receivers
else:
    from meridian_surfaces import CHAMBER_GROUPS, transport_receivers

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT/"content/meridian-archive"
CHANNEL = bytes(int(sqrt(q/4096)*31+.5) for q in range(4097))
LIGHTS = len(CHAMBER_GROUPS)
FULL = (4,)*LIGHTS
DARK = (0,)*LIGHTS
ROW = struct.Struct(f"<{3*(LIGHTS+1)}e")
ENERGY = tuple(round((code/31)**2*4096) for code in range(32))
# Largest loss in quarter steps that still rounds to the full RGB555 code.
# The runtime adds two before truncating the two fractional bits.
LOSS_LIMIT = tuple(4*(energy-CHANNEL.index(code))+2 for code,energy in enumerate(ENERGY))


def calibrated(rgb, response):
    """Use the authored RGB555 as the white point, then apportion its
    linear energy using the Cycles light-group ratios for each channel."""
    if len(response)!=3*(LIGHTS+1) or not all(isfinite(v) and v>=0 for v in response):
        raise ValueError("Invalid chamber light response")
    row = [0.]*len(response)
    for c,code in enumerate(rgb):
        total = sum(response[c::3])
        full = (code/31)**2
        if total:
            for k in range(c,len(row),3):
                row[k] = full*response[k]/total
        else:
            row[c] = full
    return tuple(row)


def appearance(row):
    """The moonlit room, then each group alone against that same backdrop."""
    return tuple(sqrt(r) for r in row[:3])+tuple(sqrt(row[i%3]+row[i]) for i in range(3,len(row)))


def _mean(rows):
    return tuple(sum(values)/len(values) for values in zip(*rows))


def fit(rgb, rows):
    """Keep one cluster per distinct source color, then spend spare entries
    splitting the highest-error groups across all isolated lamp responses."""
    if len(rows)!=len(rgb) or not rows:
        raise ValueError("Mismatched transport texels")
    colors = defaultdict(list)
    for i,key in enumerate(rgb):
        colors[key].append(i)
    if len(colors)>256:
        raise ValueError("The original must already be CI8")
    vectors = [appearance(r) for r in rows]

    def group(members):
        mean = _mean([vectors[i] for i in members])
        error = sum(dist(vectors[i],mean)**2 for i in members)
        return error,mean,members

    groups = [group(m) for m in colors.values()]
    while len(groups)<256:
        k = max(range(len(groups)), key=lambda j:groups[j][0])
        error,mean,members = groups[k]
        if error < 1e-10:
            break
        a = vectors[max(members,key=lambda i:dist(vectors[i],mean))]
        b = vectors[max(members,key=lambda i:dist(vectors[i],a))]
        for _ in range(4):
            left,right = [],[]
            for i in members:
                (left if dist(vectors[i],a)<=dist(vectors[i],b) else right).append(i)
            if not left or not right:
                raise ValueError("Empty transport cluster")
            first,second = group(left),group(right)
            a,b = first[1],second[1]
        groups[k] = first
        groups.append(second)

    indices = bytearray(len(rows))
    table = [(0,)*(3*(LIGHTS+1))]*256
    for k,(_,_,members) in enumerate(groups):
        mean = _mean([rows[i] for i in members])
        for i in members:
            indices[i] = k
        # Q4.12, conserving energy even at the darkest RGB555 levels.
        coeff = [0]*len(mean)
        for c,code in enumerate(rgb[members[0]]):
            # Round cumulative energy. No negative terms and no drift from
            # rounding twelve small contributions individually.
            total = 0.
            previous = 0
            for j in range(c,len(mean),3):
                total += mean[j]
                q = round(total*4096)
                coeff[j] = q-previous
                previous = q
            if previous!=ENERGY[code]:
                raise ValueError("Light transport failed to conserve full-power color")
        table[k] = tuple(coeff)
    return bytes(indices),table


def palette(table,levels):
    if len(levels)!=LIGHTS or not all(type(v) is int and 0<=v<=4 for v in levels):
        raise ValueError("Expected lamp levels in quarter steps")
    powers = (4,*levels)
    return [tuple(CHANNEL[(sum(a*b for a,b in zip(r[c::3],powers,strict=True))+2)//4]
                  for c in range(3)) for r in table]


def patches(cooked):
    manifest = json.loads((SOURCE/"transport.json").read_bytes())
    data = (SOURCE/"transport.bin").read_bytes()
    if manifest["version"]!=2 or sha256(data).hexdigest()!=manifest["transport_sha256"]:
        raise ValueError("Invalid chamber light groups. Rebake the receivers")
    textures = json.loads((cooked/"generated/texture_report.json").read_bytes())["textures"]
    targets = {p.name:p for p in transport_receivers()}
    if (list(manifest["groups"].items())!=list(CHAMBER_GROUPS.items()) or
            [s["name"] for s in manifest["patches"]]!=list(targets)):
        raise ValueError("Chamber groups or tile order changed. Rebake the receivers")
    stride = 2048*ROW.size
    if len(data)!=len(manifest["patches"])*stride:
        raise ValueError("Incomplete archive bake")
    bound = set()
    for n,spec in enumerate(manifest["patches"]):
        name = spec["name"]
        patch = targets[name]
        if spec["corners"] != [list(p) for p in patch.corners] or spec["size"] != list(patch.size):
            raise ValueError(f"Receiver changed for {name}")
        texture_id,texture = next(((i,t) for i,t in enumerate(textures) if t["uri"]==f"meridian/{name}.png"),(-1,None))
        if (texture is None or texture_id in bound or texture["source_sha256"] != spec["albedo_sha256"]
                or (texture["format"],texture["width"],texture["height"]) != ("CI8",*patch.size)):
            raise ValueError(f"Missing, duplicate or stale archive receiver {name}")
        bound.add(texture_id)
        raw = (cooked/texture["png_path"]).read_bytes()
        if sha256(raw).hexdigest()!=texture["png_sha256"]:
            raise ValueError(f"Changed cooked pixels for {name}")
        with Image.open(BytesIO(raw)) as image:
            rgb = [tuple(v>>3 for v in pixel[:3]) for pixel in image.convert("RGBA").getdata()]
        linear = ROW.iter_unpack(data[n*stride:(n+1)*stride])
        if name=="pier-shade":
            # This carved relief repeats on eight shafts. Give each copy the
            # same warm response, controlled by its own adjacent lamp.
            linear = (r[:3]+tuple(sum(r[c+3::3]) for c in range(3))+(0.,)*(3*(LIGHTS-1)) for r in linear)
        rows = [calibrated(color,r) for color,r in zip(rgb,linear,strict=True)]
        indices,table = fit(rgb,rows)
        full = palette(table,FULL)
        if [full[i] for i in indices] != rgb:
            raise ValueError(f"Archive full-power mismatch in {name}")
        yield name,texture_id,indices,table,rows


def compact(indices,table):
    # Nonnegative coefficients make every channel monotone. Entries with
    # equal endpoints need no response data or runtime multiplies.
    full, dark = palette(table,FULL), palette(table,DARK)
    order = sorted(range(256),key=lambda i: full[i]==dark[i])
    remap = bytearray(256)
    for i,old in enumerate(order):
        remap[old] = i
    colors = [(r<<11)|(g<<6)|(b<<1)|1 for r,g,b in (full[j] for j in order)]
    return indices.translate(remap),colors,[table[j] for j in order if full[j]!=dark[j]]


def eclipse_mix_ci8(color,grade,strength):
    """Match dl_eclipse_mix_ci8, including quantization before the fade."""
    if not grade or not strength:
        return color
    r,g,b = color>>11, (color>>6)&31, (color>>1)&31
    y = (r+2*g+b+2)>>2
    if y>=10:
        return color
    t = max(0,y-2)
    v = t*t*(12-t)//4
    k = 36 if grade==1 else 19

    def mix(code,gain):
        end = (code*(gain+(64-gain)*v//64)+32)>>6
        return (code*(4-strength)+end*strength+2)>>2

    return (mix(r,k)<<11)|(mix(g,k+6)<<6)|(mix(b,k+19)<<1)|(color&1)


def write_header(cooked,path,grade=0,*,sparse=None):
    if type(grade) is not int or grade not in (0,1,2):
        raise ValueError("Unknown Meridian shadow grade")
    tiles,terms,offsets,widths,active_counts = [],[],[0],[],[]
    uniform,prefixes,lookup_terms = [],[],[]
    sizes = {p.name:p.size for p in transport_receivers()}
    lookup = [0]*64
    for name,texture,indices,table,_ in patches(cooked):
        remapped,colors,active = compact(indices,table)
        if active:
            # Uniform levels fix the global exposure, except on the shared
            # pier carving whose local dimmer can differ from the brightest
            # fixture. Grade the inactive colors too, after RGB555 rounding.
            rows = []
            for step in range(4):
                row = colors.copy()
                for j,(r,g,b) in enumerate(palette(active,(step,)*LIGHTS)):
                    row[j] = (r<<11)|(g<<6)|(b<<1)|1
                if grade and name!="pier-shade":
                    row = [eclipse_mix_ci8(code,grade,4-step) for code in row]
                rows.append(row)
            dark = rows[0]
            uniform.extend(rows[1:])
            # Pack the three Q14 channel sums in independent 16-bit lanes.
            # The low two bits retain the quarter-step rounding bias.
            radiance = [(4*ENERGY[c>>11]+2)<<32 | (4*ENERGY[(c>>6)&31]+2)<<16 |
                        (4*ENERGY[(c>>1)&31]+2) for c in colors]
            tiles.append((name,remapped,colors,dark,radiance))
            widths.append(sizes[name][0])
            active_counts.append(len(active))
            for i in range(LIGHTS):
                # Bucket zero crosses on the first quarter step. Keep the
                # tail beyond eight steps for the general incremental path
                # and for exact lookups of the other lamp in a pair.
                buckets = [[] for _ in range(9)]
                for index,row in enumerate(active):
                    rgb = row[3+3*i:6+3*i]
                    if any(rgb):
                        full = colors[index]
                        channels = (full>>11,(full>>6)&31,(full>>1)&31)
                        unchanged = min(LOSS_LIMIT[code]//delta
                                        for code,delta in zip(channels,rgb) if delta)
                        buckets[min(unchanged,8)].append(index<<48 | rgb[0]<<32 | rgb[1]<<16 | rgb[2])
                for bucket in buckets[:8]:
                    terms.extend(bucket)
                    prefixes.append(len(terms)-offsets[-1])
                terms.extend(buckets[8])
                reverse = bytearray(256)
                for ordinal,term in enumerate(terms[offsets[-1]:]):
                    reverse[term>>48] = ordinal
                lookup_terms.extend(reverse)
                offsets.append(len(terms))
            lookup[texture] = len(tiles)
    shade, = [i for i,t in enumerate(tiles) if t[0]=="pier-shade"]
    lines = ["/* Generated by archive_transport.py. Table selector zero uses the stock texture. */",
             f"#define CHAMBER_COOKED_GRADE {grade}",
             f"enum {{ ARCHIVE_TILES = {len(tiles)}, PIER_SHADE_TILE = {shade}, "
             f"CHAMBER_GROUPS = {LIGHTS}, CHAMBER_FULL_KEY = {5**LIGHTS} }};"]
    def array(definition, values):
        lines.append("static const "+definition+" = {")
        for i in range(0,len(values),32):
            lines.append("    "+",".join(map(str,values[i:i+32]))+",")
        lines.append("};")
    array("uint8_t archive_channel[4097]",CHANNEL)
    array("uint8_t archive_tile[64]",lookup)
    array("uint8_t archive_width[ARCHIVE_TILES]",widths)
    array("uint16_t archive_active[ARCHIVE_TILES]",active_counts)
    array("uint32_t archive_offset[ARCHIVE_TILES*CHAMBER_GROUPS+1]",offsets)
    array("uint16_t archive_prefix[ARCHIVE_TILES*CHAMBER_GROUPS*8]",prefixes)
    array("uint8_t archive_ordinal[ARCHIVE_TILES*CHAMBER_GROUPS*256]",lookup_terms)
    lines.append("static const uint16_t archive_uniform[][256] __attribute__((aligned(16))) = {")
    lines.extend("    {"+",".join(map(str,row))+"}," for row in uniform)
    lines.append("};")
    for n,decl in enumerate(("uint8_t archive_indices[ARCHIVE_TILES][2048]",
                             "uint16_t archive_full[ARCHIVE_TILES][256]",
                             "uint16_t archive_dark[ARCHIVE_TILES][256]",
                             "uint64_t archive_radiance[ARCHIVE_TILES][256]"),1):
        lines.append("static const "+decl+" __attribute__((aligned(16))) = {")
        for tile in tiles:
            lines.append("    { /* "+tile[0]+" */")
            for start in range(0,len(tile[n]),32):
                lines.append("        "+",".join(str(v)+("ULL" if n==4 else "") for v in tile[n][start:start+32])+",")
            lines.append("    },")
        lines.append("};")
    array("uint64_t archive_response[]",[f"0x{v:x}ULL" for v in terms])
    path.write_text("\n".join(lines)+"\n",encoding="ascii",newline="\n")
    if sparse is not None:
        if __package__:
            from .meridian_sparse import write_sparse
        else:
            from meridian_sparse import write_sparse
        write_sparse(tiles,terms,offsets,*sparse)
    return tiles,uniform


if __name__=="__main__":
    for name,tex,indices,table,rows in patches(ROOT/"build/scenes/meridian"):
        full,dark = palette(table,FULL),palette(table,DARK)
        print(name,tex,len(set(indices)),len(compact(indices,table)[2]),sum(full[i]!=dark[i] for i in indices))
