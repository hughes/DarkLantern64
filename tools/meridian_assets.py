"""Share the Meridian Chamber's generated headers and DragonFS payloads across ROM tags."""
from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import tempfile

import PIL

if __package__:
    from . import (archive_transport, archive_vertices, cook_lighting, meridian_fades,
                   meridian_glass, meridian_page_geometry, meridian_pages, meridian_probes,
                   object_cache)
else:
    import archive_transport, archive_vertices, cook_lighting, meridian_fades
    import meridian_glass, meridian_page_geometry, meridian_pages, meridian_probes, object_cache


ROOT = Path(__file__).resolve().parents[1]

# Keep the existing order of the shared outputs for the ROM fingerprint.
_BASE = ("meridian_sparse_data.h", "meridian.sparse", "meridian_metal_data.h",
         "meridian_fade_data.h", "meridian.fades")
_TAIL = ("archive_data.h", "archive_props.h", "lantern_data.h", "meridian_page_data.h",
         "meridian.pages", "meridian_page_geometry.h", "meridian_focus_data.h")

# Include the generators and their local imports, including the C worker's
# embedded source in archive_vertices.py and its host toolchain selection.
_SCRIPTS = (
    "meridian_assets", "archive_transport", "archive_vertices", "meridian_sparse",
    "meridian_probes", "meridian_pages", "meridian_page_geometry", "meridian_surfaces",
    "meridian_fades", "meridian_glass", "meridian_polish", "meridian_finish",
    "meridian_scene", "meridian_props", "meridian_architecture", "meridian_gate",
    "compile_level", "content_profile", "asset_pack", "character_assets", "editor_cache",
    "cook_identity", "blockout",
    "cook_diagnostics", "cook_lighting", "cook_textures", "development_environment",
    "object_cache",
)
_WORKER = (
    "game.c", "meridian_archive.c", "static_lighting.c", "lighting_policy.c",
    "game.h", "animation.h", "content_limits.h", "enemy_types.def", "meridian_archive.h",
    "static_lighting.h", "lighting_policy.h", "render_shading.h", "meridian_lantern.h",
    "meridian_listen.h",
)


def _signature(cooked, grade, window, hybrid=False):
    generated = cooked / "generated"
    level = json.loads((generated / "level_report.json").read_bytes())
    textures = (generated / "texture_report.json").read_bytes()
    lighting = json.loads((generated / "lighting_report.json").read_bytes())["recipe"]
    inputs = {"tools/" + name + ".py" for name in _SCRIPTS}
    inputs.update("src/" + name for name in _WORKER)
    inputs.update("content/meridian-archive/" + name for name in
                  ("lantern.bin", "lantern.json", "transport.bin", "transport.json"))
    inputs.add("content/meridian.json")
    for dep in level["dependencies"]:
        uri = dep["uri"]
        inputs.add(uri[5:] if uri.startswith("code:") else "content/" + uri)
    # Both archive_vertices and meridian_page_geometry recreate the standalone
    # header and check this hash. The linked demo_level.h instead points to an
    # external guard and includes an unrelated renderer-dependent lighting URI.
    _, _, compiler = cook_lighting.host_compiler()
    recipe = dict(
        version=1, grade=grade, window=window, hybrid=hybrid, python=sys.version, pillow=PIL.__version__,
        host=sys.platform, compiler=compiler, flags=cook_lighting.FLAGS,
        env={key: os.environ.get(key) for key in object_cache.ENVIRONMENT_KEYS},
        level=level["source_sha256"], standalone_header=lighting["header_sha256"],
        sources={name: object_cache.digest(ROOT / name) for name in sorted(inputs)},
        textures=cook_lighting.digest(textures),
        pngs={t["png_path"]: object_cache.digest(cooked / t["png_path"])
              for t in json.loads(textures)["textures"]},
    )
    return cook_lighting.digest(object_cache.canonical(recipe))


def _cook(cooked, stage, grade, window, hybrid=False):
    sparse = stage / "meridian.sparse"
    tiles, uniform = archive_transport.write_header(
        cooked, stage / "archive_data.h", grade=grade,
        sparse=(stage / "meridian_sparse_data.h", sparse))
    sparse_report = dict(bytes=sparse.stat().st_size, sha256=object_cache.digest(sparse))
    archive_vertices.write_header(cooked / "generated", stage / "archive_props.h",
                                  stage / "meridian_metal_data.h")
    meridian_probes.write_header(cooked, stage / "lantern_data.h")
    pages = stage / "meridian.pages"
    page_report = meridian_pages.write_pages(cooked, stage / "meridian_page_data.h", pages)
    fade_report = meridian_fades.write_fades(tiles, uniform, pages, stage / "meridian_fade_data.h",
                                             stage / "meridian.fades",
                                             nave=(sparse, stage / "meridian.nave") if hybrid else None)
    glass_report = meridian_glass.write_glass(stage / "meridian_glass_data.h") if window else None
    meridian_page_geometry.write_header(stage / "meridian_page_geometry.h",
                                         meridian_pages.SURFACES, cooked)
    meridian_pages.write_focus(stage / "meridian_focus_data.h", page_report)
    return page_report, sparse_report, fade_report, glass_report


def _manifest(key, files):
    return dict(key=key, hashes={name: cook_lighting.digest(data) for name, data in files.items()})


def _load(cache, key, names):
    # A missing or damaged member invalidates the set. Read and check all
    # bytes before publishing any of them, using only known output names.
    try:
        manifest = json.loads((cache / "manifest.json").read_bytes())
        files = {name: (cache / name).read_bytes() for name in (*names, "reports.json")}
        if manifest == _manifest(key, files):
            reports = json.loads(files.pop("reports.json"))
            if isinstance(reports, list) and len(reports) == 4:
                return files, reports
    except (OSError, ValueError):
        pass
    return None


def prepare(cooked_dir, work, bundle_output, grade, window, *, clean=False, hybrid=False):
    """Materialize a checked recipe after prepare_bundle replaces catalog/romfs."""
    cooked, work = Path(cooked_dir), Path(work)
    romfs = Path(bundle_output) / "romfs"
    names = _BASE + (("meridian_glass_data.h",) if window else ()) + _TAIL
    if hybrid:
        names += ("meridian.nave",)
    outputs = [(work if name.endswith(".h") else romfs) / name for name in names]
    key = _signature(cooked, grade, window, hybrid)
    cache = ROOT / "build" / "meridian-assets-cache" / key
    hit = None if clean else _load(cache, key, names)
    if hit is not None:
        files, reports = hit
        print("[cached] Meridian assets " + key[:12], flush=True)
    else:
        work.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="meridian-assets-", dir=work) as temp:
            stage = Path(temp)
            reports = _cook(cooked, stage, grade, window, hybrid)
            files = {name: (stage / name).read_bytes() for name in names}
        if key != _signature(cooked, grade, window, hybrid):
            raise ValueError("Meridian asset inputs changed during the cook")
        if not clean:
            files["reports.json"] = json.dumps(reports).encode()
            for name, data in files.items():
                cook_lighting.atomic(cache / name, data)
            # Commit last, so interrupted writers cannot establish a hit.
            cook_lighting.atomic(cache / "manifest.json", object_cache.canonical(_manifest(key, files)))
    for output in outputs:
        cook_lighting.atomic(output, files[output.name])
    return outputs, *reports
