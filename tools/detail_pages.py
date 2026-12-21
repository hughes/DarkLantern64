"""Optional one-page texture upgrades for ordinary Tiny3D levels.

Keep the resident sprite as the fallback and fade source. Opaque RGBA16
sources can add one octave on one axis without changing the UV geometry,
palette bindings or per-vertex lighting. Indexed, cutout and translucent
materials stay resident. Each record fits one complete RDP texture upload.
"""
from __future__ import annotations

from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
from typing import NamedTuple
from zlib import crc32

from PIL import Image

if __package__:
    from . import cook_lighting, cook_textures
else:
    import cook_lighting, cook_textures


PAGE_BYTES = 4096
PAGE_PATH = "romfs/detail.pages"


class _Page(NamedTuple):
    status: str
    size: tuple[int, int] | None = None
    block: bytes | None = None


def _checked(root, relative, digest):
    path = (root / relative).resolve()
    if Path(relative).is_absolute() or not path.is_relative_to(root) or not path.is_file():
        raise ValueError(f"Missing or invalid detail input {relative}")
    data = path.read_bytes()
    if sha256(data).hexdigest() != digest:
        raise ValueError(f"Detail input changed since the resident cook: {relative}")
    return data


def _page(texture, source, png):
    """Match the resident BOX filter, RGB555 truncation and big-endian words."""
    w, h = texture["width"], texture["height"]
    if texture["format"] != "RGBA16":
        return _Page("indexed")
    with Image.open(BytesIO(source)) as original:
        sizes = [(x, y) for x, y in ((2*w, h), (w, 2*h))
                 if x <= min(64, original.width) and y <= min(64, original.height)
                 and cook_textures.texture_memory(x, y, "RGBA16")["tmem_bytes"] <= PAGE_BYTES]
        if not sizes:
            return _Page("no_larger_fit")
        rgba = original.convert("RGBA")
    # Inspect source alpha before downsampling. A one-pixel cutout can vanish
    # from the resident sprite and reappear on the finer grid.
    if rgba.getchannel("A").getextrema() != (255, 255):
        return _Page("nonopaque")
    with Image.open(BytesIO(png)) as resident:
        if resident.size != (w, h) or resident.mode != "RGBA":
            raise ValueError(f"Resident texture layout changed: {texture['uri']}")
        for size in sizes:
            pixels = rgba.resize(size, Image.Resampling.BOX)
            block = cook_textures._palette_bytes(pixels.getdata())
            nearest = resident.resize(size, Image.Resampling.NEAREST)
            if block != cook_textures._palette_bytes(nearest.getdata()):
                return _Page("streamed", size, block.ljust(PAGE_BYTES, b"\0"))
    return _Page("no_extra_detail")


def preview_choices(state, root):
    """Give authors the real page size or fallback reason before a ROM build."""
    result = {}
    root = Path(root).resolve()
    for index, texture in enumerate(state["textures"]):
        aliases = [state["materials"][name] for name, i in state["texture_indices"].items() if i == index]
        chosen = [material for material in aliases if material.get("detail")]
        if not chosen:
            continue
        source = _checked(root, texture["uri"], texture["source_sha256"])
        resident = state["texture_artifacts"][texture["png_path"]]
        page = _Page("nonopaque") if any(m["color"][3] != 1 for m in aliases) else _page(texture, source, resident)
        for material in chosen:
            name = material["id"]
            has_receiver = any(e["kind"] == "static" and e["material"] == name and
                               e["model"] not in state["characters"] and state["meshes"][e["model"]].get("uvs")
                               for e in state["models"])
            result[name] = dict(status=page.status, size=page.size) if has_receiver else dict(status="no_static_uvs")
    return result


def _level_inputs(level):
    """Use the same root and linked material definitions as the level compiler."""
    content = level["content"]
    mission = content.get("mission", {})
    diagnostics = mission.get("report", content).get("renderer_diagnostics", {})
    root = Path(level.get("mission_manifest", level["source"])).resolve().parent
    raw = Path(level["source"]).read_bytes()
    digest = sha256(raw).hexdigest()
    identity = diagnostics.get("identity", {})
    if identity.get("source_file_sha256") and identity["source_file_sha256"] != digest:
        raise ValueError(f"Detail level changed since the resident cook: {level['id']}")
    # The resident cook already merged every linked pack. Mission documents
    # currently own all materials directly. Match the texture cook's content
    # identity so aliases with different filenames share a binding.
    document = content.get("resolved_catalog") or json.loads(raw)
    digests = {item["uri"]: item["sha256"] for item in content.get("dependencies", [])}
    digests.update((item["path"], item["sha256"])
                   for item in mission.get("report", {}).get("content_dependencies", []))
    digests.update((t["uri"], t["source_sha256"]) for t in level["textures"]["textures"])
    materials = {}
    for material in document.get("materials", []):
        spec = material.get("texture")
        if spec:
            palette = tuple(c.upper() for c in spec.get("palette", []))
            key = (digests.get(spec["uri"]), spec["width"], spec["height"],
                   spec.get("format", "RGBA16"), palette)
            materials.setdefault(key, []).append(material)
    bake = content.get("lighting") or {}
    lighting = dict(source="mission" if mission and bake else "standalone" if bake else "runtime",
                    signature=bake.get("signature"), sha256=bake.get("sha256"),
                    mission_sha256=mission.get("sha256"), modes=diagnostics.get("mode_counts", {}))
    return root, materials, dict(id=level["id"], source_sha256=content["source_sha256"],
                                 source_file_sha256=digest, lighting=lighting, materials=[])


def _header(pages):
    rows = [
        "/* Generated by tools/detail_pages.py. Page offset = index * DL_DETAIL_PAGE_BYTES. */",
        "#ifndef DL_GENERATED_DETAIL_PAGES_H", "#define DL_GENERATED_DETAIL_PAGES_H",
        "#include <stdint.h>",
        f"#define DL_DETAIL_PAGE_COUNT {len(pages)}",
        f"#define DL_DETAIL_PAGE_BYTES {PAGE_BYTES}",
        f'#define DL_DETAIL_PAGE_PATH "/{Path(PAGE_PATH).name}"',
        "typedef struct { const char *path; uint32_t crc32; uint16_t width, height; } DlDetailPage;",
        "static const DlDetailPage dl_detail_pages[] = {",
    ]
    for page in pages:
        rows.append('    {"%s", 0x%08xu, %d, %d},' %
                    (page["path"], page["crc32"], page["width"], page["height"]))
    if not pages:
        rows.append("    {0},")
    return ("\n".join(rows + ["};", "#endif", ""])).encode("ascii")


def prepare(catalog, bundle_output, work, *, authored_only=False):
    """Publish a checked, deduplicated DFS file and a small sprite-path table."""
    bundle_output = Path(bundle_output).resolve()
    work = Path(work).resolve()
    header, target = work / "detail_pages.h", bundle_output / PAGE_PATH
    if not target.resolve().is_relative_to(bundle_output) or header.resolve().parent != work:
        raise ValueError("Detail page destination escaped its build directory")
    levels, records, identities = [], {}, {}
    for level in catalog["levels"]:
        root, bindings, info = _level_inputs(level)
        levels.append(info)
        cooked = Path(level["cooked_dir"]).resolve()
        for index, texture in enumerate(level["textures"]["textures"]):
            sprite = texture["sprite_path"]
            if not re.fullmatch(r"romfs/textures/texture-[0-9a-f]{16}\.sprite", sprite):
                raise ValueError(f"Invalid detail sprite path: {sprite}")
            path = "rom:/" + sprite.removeprefix("romfs/")
            uri, fmt = texture["uri"], texture["format"]
            w, h = texture["width"], texture["height"]
            source = _checked(root, uri, texture["source_sha256"])
            png = _checked(cooked, texture["png_path"], texture["png_sha256"])
            identity = {key: texture[key] for key in ("source_sha256", "recipe_sha256", "png_sha256")}
            if "sprite_sha256" in texture:
                _checked(bundle_output, sprite, texture["sprite_sha256"])
                identity["sprite_sha256"] = texture["sprite_sha256"]
            palette = tuple(texture["recipe"].get("palette", []))
            materials = bindings.get((texture["source_sha256"], w, h, fmt, palette), [])
            if identities.setdefault(path, identity) != identity:
                raise ValueError(f"Conflicting detail sprite identity: {path}")
            # The runtime table addresses sprites, so all aliases must be safe.
            if any("color" in m and m["color"][3] != 1 for m in materials):
                records[path] = _Page("nonopaque")
            elif authored_only and not any(m.get("detail") for m in materials):
                records.setdefault(path, _Page("resident"))
            elif path not in records or records[path].status == "resident":
                records[path] = _page(texture, source, png)
            info["materials"].append(dict(texture=index, ids=[m["id"] for m in materials],
                                          selected=[m["id"] for m in materials if not authored_only or m.get("detail")],
                                          path=path, uri=uri, format=fmt, resident_size=[w, h],
                                          **identity))
    pages, indices, blob = [], {}, bytearray()
    for path, (_, size, block) in sorted(records.items()):
        if block is None:
            continue
        indices[path] = len(pages)
        pages.append(dict(path=path, offset=len(blob), width=size[0], height=size[1], crc32=crc32(block)))
        blob.extend(block)
    for level in levels:
        for material in level["materials"]:
            disabled = authored_only and not material["selected"]
            material["status"] = "resident" if disabled else records[material["path"]].status
            material["page"] = None if disabled else indices.get(material["path"])
    if pages:
        cook_lighting.atomic(target, bytes(blob))
    else:
        target.unlink(missing_ok=True)
    cook_lighting.atomic(header, _header(pages))
    return header, dict(path=PAGE_PATH, bytes=len(blob), sha256=sha256(blob).hexdigest(),
                        page_bytes=PAGE_BYTES, page_count=len(pages), pages=pages, levels=levels)
