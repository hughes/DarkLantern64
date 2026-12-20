"""Pack uniform detail TLUTs and optional two-lamp nave rows."""
from hashlib import sha256
from itertools import combinations, product
from pathlib import Path
import struct
from zlib import crc32

if __package__:
    from . import cook_lighting, meridian_pages, meridian_sparse
else:
    import cook_lighting
    import meridian_pages
    import meridian_sparse


NAVE_SURFACES = ("nave-11", "nave-12")
NAVE_LIMIT = 128*1024


def _gains(full, lit):
    """The same upward-rounded Q11 gains as meridian_detail_palette.h."""
    def gain(base, current):
        base &= 31
        return ((current & 31)*2048 + base-1)//base if base else 2048

    return [None if old==new else (gain(old>>11,new>>11), gain(old>>6,new>>6), gain(old>>1,new>>1))
            for old,new in zip(full,lit,strict=True)]


def _relight(code, gains):
    if gains is None:
        return code
    r = ((code>>11)*gains[0]+1024)>>11
    g = (((code>>6)&31)*gains[1]+1024)>>11
    b = (((code>>1)&31)*gains[2]+1024)>>11
    return (r<<11)|(g<<6)|(b<<1)|1


def _nave(tiles, pages, sparse):
    """Apply the same solo, solo, correction streams as dl_sparse_apply."""
    lights = meridian_sparse.LIGHTS
    west, east = 5, 9
    pair = list(combinations(range(lights), 2)).index((west, east))
    size = 4*meridian_sparse.STATES*len(tiles)
    if len(sparse) < size:
        raise ValueError("Truncated Meridian sparse descriptors")
    descriptors = struct.unpack_from(f">{size//4}I", sparse)
    # Unique sparse streams are contiguous. The greatest end index is
    # the number of color words preceding the byte index array.
    patches = max((d & 0x7fffff)+(d >> 23) for d in descriptors)
    if len(sparse) != (size+3*patches+15)&~15:
        raise ValueError("Invalid Meridian sparse package size")

    names = [tile[0] for tile in tiles]
    surfaces = [meridian_pages.SURFACES.index(name) for name in NAVE_SURFACES]
    rows, units = [], []
    for name, surface in zip(NAVE_SURFACES, surfaces, strict=True):
        tile = names.index(name)
        _,indices,full,_,_ = tiles[tile]
        records = []
        for page in range(16):
            record = meridian_pages.PAGE
            data = record.unpack_from(pages, (surface*16+page)*record.size)
            count = 256
            while count and data[count] == 1:
                count -= 1
            refs = [indices[t] for t in data[257:257+count]]
            records.append((data[1:1+count], refs, max(data[0])+1))
        rows.append((tile, full, records))
        units.append([(len(colors)+3)//4 for colors,_,_ in records])

    directory, blob = bytearray(), bytearray()
    stored = 0
    for a,b in product(range(5), repeat=2):
        states = []
        if a < 4:
            states.append(4*west+a)
        if b < 4:
            states.append(4*east+b)
        if len(states) == 2:
            states.append(4*lights+16*pair+4*a+b)
        for tile,full,records in rows:
            lit = list(full)
            for state in states:
                d = descriptors[state*len(tiles)+tile]
                first = d & 0x7fffff
                for i in range(first,first+(d>>23)):
                    lit[sparse[size+2*patches+i]] = struct.unpack_from(">H", sparse, size+2*i)[0]
            gains = _gains(full, lit)
            mask, start = 0, len(blob)//8
            for page,(colors,refs,used) in enumerate(records):
                changed = tuple(_relight(c,gains[j]) for c,j in zip(colors,refs,strict=True))
                if changed == colors:
                    continue
                # Zero fill cannot replace an opaque black entry the RDP samples.
                if used > len(colors):
                    raise ValueError("Referenced black tail in Meridian nave palette")
                mask |= 1 << page
                stored += 1
                blob.extend(struct.pack(f">{len(colors)}H", *changed))
                blob.extend(bytes(-len(blob)%8))
            directory.extend(struct.pack(">HH", mask, start))
    payload = bytes(directory+blob+bytes(512))
    if len(payload) > NAVE_LIMIT:
        raise ValueError(f"Meridian nave tables need {len(payload)} bytes, limit {NAVE_LIMIT}")
    checksum = crc32(payload)
    lines = [f"#define MERIDIAN_NAVE_BYTES {len(payload)}",
             f"#define MERIDIAN_NAVE_CRC32 0x{checksum:08x}u",
             f"#define MERIDIAN_NAVE_DIRECTORY_BYTES {len(directory)}",
             f"#define MERIDIAN_NAVE_SURFACE_0 {surfaces[0]}",
             f"#define MERIDIAN_NAVE_SURFACE_1 {surfaces[1]}",
             "static const uint8_t meridian_nave_units[2][16] = {"]
    lines.extend("    {"+",".join(map(str,row))+"}," for row in units)
    lines.append("};")
    report = dict(path="romfs/meridian.nave", sha256=sha256(payload).hexdigest(), bytes=len(payload),
                  crc32=checksum, lamps=[west,east], surfaces=list(NAVE_SURFACES), states=25,
                  stored_pages=stored, directory_bytes=len(directory), guard_bytes=512)
    return payload, lines, report


def write_fades(tiles, uniform, pages: Path, header_path: Path, bin_path: Path, *, nave=None) -> dict:
    """Reuse the exact resident tables and page indices from this cook.

    A page has four equally long rows, each aligned to 8 bytes. Offsets
    therefore fit in uint16_t units of 32 bytes. The final offset points
    just past the last row, before the guard for full-width TLUT uploads.
    """
    source = pages.read_bytes()
    record = meridian_pages.PAGE
    per_surface = meridian_pages.GRID**2
    surfaces = meridian_pages.SURFACES
    if len(source)!=len(surfaces)*per_surface*record.size:
        raise ValueError("Unexpected Meridian page package size")
    lookup = {tile[0]:i for i,tile in enumerate(tiles)}
    if len(lookup)!=len(tiles) or len(uniform)!=3*len(tiles):
        raise ValueError("Invalid Meridian transport tables")

    blob = bytearray()
    offsets = [0]
    for surface,name in enumerate(surfaces):
        if name=="pier-shade":
            # Each shaft uses a local lamp plus global exposure at runtime.
            offsets.extend([offsets[-1]]*per_surface)
            continue
        if name not in lookup:
            raise ValueError(f"Missing Meridian transport tile {name}")
        tile = lookup[name]
        _,indices,full,dark,_ = tiles[tile]
        rows = (dark,*uniform[3*tile:3*tile+3])
        if len(indices)!=2048 or len(full)!=256 or any(len(row)!=256 for row in rows):
            raise ValueError(f"Invalid Meridian transport tile {name}")
        gains = [_gains(full,row) for row in rows]
        for page in range(per_surface):
            start = (surface*per_surface+page)*record.size
            data = record.unpack_from(source,start)
            # Trailing opaque black can be referenced. Only the indices
            # establish how much of a palette the RDP actually samples.
            n = max(data[0])+1
            palette,texels = data[1:1+n],data[257:257+n]
            if max(texels)>=len(indices):
                raise ValueError(f"Invalid lighting reference in {name} page {page}")
            refs = [indices[t] for t in texels]
            for row in gains:
                colors = [_relight(code,row[j]) for code,j in zip(palette,refs,strict=True)]
                blob.extend(struct.pack(f">{n}H",*colors))
                blob.extend(bytes(-len(blob)%8))
            offsets.append(len(blob)//32)

    if offsets[-1]>65535:
        raise ValueError("Meridian fade offsets exceed uint16_t")
    blob.extend(bytes(512))
    checksum = crc32(blob)
    lines = ["/* Generated by meridian_fades.py. Page offsets in units of 32 bytes. */",
             f"#define MERIDIAN_FADE_BYTES {len(blob)}",
             f"#define MERIDIAN_FADE_CRC32 0x{checksum:08x}u",
             "static const uint16_t meridian_fade_offset[] = {"]
    for i in range(0,len(offsets),per_surface):
        lines.append("    "+",".join(map(str,offsets[i:i+per_surface]))+",")
    lines.append("};")
    report = dict(path="romfs/meridian.fades",sha256=sha256(blob).hexdigest(),bytes=len(blob),
                  crc32=checksum,pages_sha256=sha256(source).hexdigest(),page_count=len(offsets)-1)
    if nave is not None:
        sparse, destination = nave
        payload, definitions, report["nave"] = _nave(tiles, source, sparse.read_bytes())
        lines.extend(definitions)
        cook_lighting.atomic(destination, payload)
    cook_lighting.atomic(bin_path,bytes(blob))
    cook_lighting.atomic(header_path,("\n".join(lines)+"\n").encode("ascii"))
    return report
