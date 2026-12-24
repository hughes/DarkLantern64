"""Build the blockout demo with the installed Windows SDK; no shell interpolation."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import copy
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import re
import subprocess
import sys
import time
import uuid

try:
    from character_assets import character_cache
    from compile_level import compile_level
    from compile_bundle import prepare_bundle, read_manifest, selection
    from input_replay import load as load_input_replay, header as input_replay_header
    import object_cache
except ModuleNotFoundError:
    from tools.character_assets import character_cache
    from tools.compile_level import compile_level
    from tools.compile_bundle import prepare_bundle, read_manifest, selection
    from tools.input_replay import load as load_input_replay, header as input_replay_header
    from tools import object_cache

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "build"
MERIDIAN_PALETTES = {"original": 0, "midnight": 1, "eclipse": 2}


DISPLAY_MODES = {"320x240": (320, 240), "400x240": (400, 240), "512x240": (512, 240),
                 "640x480i": (640, 480), "dedither": (320, 240), "512x240-dedither": (512, 240)}
DEDITHER_MODES = {"dedither", "512x240-dedither"}


def resolve_display(mode, renderer, settings, hardware_aa, *, meridian=False, fixed_capture=False):
    """Resolve the display once per ROM. The raw image tools use fixed-size decoders."""
    if renderer != "t3d":
        return "320x240", False
    if meridian or mode in DEDITHER_MODES:
        hardware_aa = True
    elif hardware_aa is None:
        # One VI mode for the whole bundle. A streamed level may have no settings.
        hardware_aa = not settings or any(s.get("hardware_aa", True) for s in settings)
    if mode is None:
        mode = "320x240" if fixed_capture else ("512x240-dedither" if hardware_aa else "512x240")
    return mode, hardware_aa


def meridian_palette_for_build(requested, *, meridian, capture, blackout_tour):
    """Play and performance sweeps use Midnight. Keep diagnostic captures opt-in."""
    if requested is None:
        return "midnight" if meridian and not capture else "original"
    if requested not in MERIDIAN_PALETTES:
        raise ValueError("Unknown Meridian cutscene palette")
    if requested!="original" and not (meridian and capture and blackout_tour):
        raise ValueError("Shadow palettes require a Nocturne, Trials or Afterglow cutscene")
    return requested


def build_tag_name(tag):
    if not isinstance(tag, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,23}", tag):
        raise ValueError("Build tag must be a 1..24 character ASCII identifier")
    return "DarkLantern64-" + tag


def run(args, *, cwd=ROOT, env=None, capture=False):
    args = [a.as_posix() if isinstance(a, Path) else str(a) for a in args]
    print("[run] " + subprocess.list2cmdline(args), flush=True)
    return subprocess.run(args, cwd=cwd, env=env,
                          check=True, text=True, capture_output=capture)


def fingerprint(paths, flags, *, content_hashes=(), frozen_inputs=None):
    # Linked-resource metadata can change without changing generated C arrays.
    # Its cook hash must still invalidate the build's provenance manifest.
    # Preserve the link order separately from the sorted file inventory. Use
    # the same byte hashes as the manifest instead of reading the SDK again.
    paths = list(paths)
    if frozen_inputs is None:
        frozen_inputs = object_cache.snapshot(paths)
    metadata = {"flags": flags, "content_hashes": list(content_hashes),
                "paths": list(map(str, paths)), "sha256": object_cache.hashes(frozen_inputs)}
    return hashlib.sha256(object_cache.canonical(metadata)).hexdigest()


def sdk_link_inputs(sdk):
    # The driver also selects libc/libm/libgcc, C++ support and startup objects.
    # Keep the installed target/runtime library trees in the link recipe, even
    # when an archive is implicit in GCC's specs rather than on our command.
    # This conservative link set does not enter individual object cache keys.
    roots = (Path(sdk) / "mips64-elf/lib", Path(sdk) / "lib/gcc")
    return sorted({path.resolve() for root in roots for path in root.rglob("*")
                   if path.is_file()}, key=lambda path: path.as_posix())


def scene_paths(level=None):
    source = Path(level or ROOT / "content/first_room.json").resolve()
    if source.parent != ROOT / "content" or source.suffix != ".json" or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]*", source.stem):
        raise ValueError("Level must be a content JSON file with an ASCII identifier filename")
    default = source == ROOT / "content/first_room.json"
    return source, BUILD if default else BUILD / "scenes" / source.stem, default


def build_runtime_debug_map(catalog, build_id, rom_sha256, render_options=None):
    """Bind authored ID maps to one immutable executable and content catalog."""
    levels = []
    for entry in catalog["levels"]:
        mission = entry["content"].get("mission")
        mapped = dict(mission["report"]["runtime_debug_map"]) if mission else dict(
            regions=[], transitions=[], entities=[], surfaces=[], colliders=[], object_entity_ids=[], enemy_entity_ids=[])
        mapped.update(id=entry["id"], source=entry["source"],
                      compiled_source_sha256=entry["content"]["source_sha256"])
        diagnostics = copy.deepcopy(entry["content"].get("renderer_diagnostics") or
                                    (mission["report"].get("renderer_diagnostics") if mission else None))
        if diagnostics:
            try:
                from cook_diagnostics import apply_renderer_settings
            except ModuleNotFoundError:
                from tools.cook_diagnostics import apply_renderer_settings
            options = render_options or {"bake_enabled": True}
            diagnostics = apply_renderer_settings(diagnostics, bake_enabled=options.get("bake_enabled", True))
            diagnostics["identity"].update(build_id=build_id, rom_sha256=rom_sha256)
            mapped.update(renderer_source_sha256=diagnostics["identity"]["renderer_source_sha256"],
                          renderer_diagnostics=diagnostics, render_options=options)
            bridge = copy.deepcopy(entry["content"].get("bridge_diagnostics") or
                                   (mission["report"].get("bridge_diagnostics") if mission else None))
            if bridge:
                mapped["bridge_diagnostics"] = bridge
                peak = 0
                cache_witnesses = []
                for working in bridge.get("working_sets", []):
                    predicted = copy.deepcopy(diagnostics)
                    predicted["model_entries"] = working.get("renderer", {}).get("model_entries", [])
                    predicted = apply_renderer_settings(predicted, bake_enabled=options.get("bake_enabled", True))
                    working["renderer"] = dict(predicted, basis="potential_membership_upper_bound")
                    cache = 48*working["usage"]["scene_triangles"] if any(row.get("environment_enabled") for row in predicted["model_entries"]) and any(row["mode"]!="inline_two_state" for row in predicted["model_entries"]) else 0
                    working["renderer"]["renderer_night_cache_bytes"] = cache
                    working["usage"]["renderer_night_cache_bytes"] = cache
                    witness = {key: copy.deepcopy(working[key]) for key in
                               ("anchor", "gates", "source_regions", "regions", "groups", "contributors")}
                    witness.update(usage=cache, cap=None)
                    if cache > peak:
                        peak, cache_witnesses = cache, [witness]
                    elif cache == peak:
                        cache_witnesses.append(witness)
                bridge["maxima"]["renderer_night_cache_bytes"] = dict(usage=peak, cap=None, witnesses=cache_witnesses)
                memory = bridge.get("memory", {})
                if memory:
                    old = memory.get("renderer_night_cache_peak_bytes", 0)
                    memory["renderer_night_cache_peak_bytes"] = peak
                    if memory.get("known_target_resident_bytes") is not None:
                        memory["known_target_resident_bytes"] += peak-old
        if entry.get("mission_manifest"):
            mapped["mission_manifest"] = entry["mission_manifest"]
            mapped["mission_manifest_sha256"] = entry["content"]["mission_manifest_sha256"]
        levels.append(mapped)
    return dict(schema_version=1, build_id=build_id, rom_sha256=rom_sha256, levels=levels)


def default_scene_hybrid(renderer, *, bundle, meridian, lantern_lab):
    """Only resident scenes use the shared path by default.

    Meridian selects its own packet renderer. Bundle builds also have to
    budget for two live working sets during streamed level transitions.
    """
    return renderer == "t3d" and bundle is None and not (meridian or lantern_lab)


def build_rom(sdk, autoplay=False, debug_overlay=False, level=None, capture=False,
              scale_bench=False, disable_model_cull=False, *, bundle=None,
              start_level=None, start_preset=None, menu_test=False, renderer="t3d",
              lighting_bake_verify=False, disable_lighting_bake=False, input_replay=None, stream_test=False,
              stream_test_capture=False, bafford_stream_test=False, bafford_stream_test_capture=False,
              bafford_expanded_test=False, bafford_expanded_test_capture=False,
              bafford_district_test=False, bafford_district_test_capture=False,
              bafford_district_performance_test=False, runtime_trace=False, disable_render_diagnostics=False,
              clean_build=False, build_tag=None, lantern_lab=False, lantern_sweep=False,
              lantern_per_corner=False, lantern_patches=1, lantern_transitions=False,
              meridian=False, meridian_sweep=False, meridian_motion=False, meridian_tour=0,
              archive_compare=False, meridian_nocturne=False, meridian_trials=False, meridian_lamp_sweep=False,
              meridian_procession=False, meridian_resident=False, meridian_afterglow=False,
              meridian_bloom_sweep=False, meridian_brass=False, meridian_brass_sweep=False,
              meridian_palette=None, meridian_moonlab=False, meridian_moon_tour=False, meridian_vigil=False,
              meridian_patrol=None, jobs=None, meridian_hybrid=None, meridian_fixed_ticks=False,
              meridian_lamp_capture=False, meridian_prelit=None, meridian_routes=False, meridian_one_tick=False,
              scene_hybrid=None, hardware_aa=None, scene_detail=None, virtual_audio=False,
              display_mode=None, display_view=None, display_still=False):
    if display_mode is not None and display_mode not in DISPLAY_MODES:
        raise ValueError("Unknown display mode")
    if display_mode is not None or display_view is not None or display_still:
        if (renderer != "t3d" or bundle or lantern_lab or meridian_tour or archive_compare or
                meridian_motion or autoplay or scale_bench or meridian_sweep or input_replay):
            raise ValueError("Display studies require a standalone Tiny3D level without replays or sweeps")
        if display_still and display_view is None:
            raise ValueError("--display-still requires --display-view")
        if (display_view is not None) != bool(capture):
            raise ValueError("Display captures require both --capture and --display-view")
    if display_mode in DEDITHER_MODES and hardware_aa is False:
        raise ValueError("Dedithering requires hardware AA")
    scene_default = default_scene_hybrid(renderer, bundle=bundle, meridian=meridian, lantern_lab=lantern_lab)
    if scene_hybrid is None:
        scene_hybrid = scene_default
    if (scene_hybrid or hardware_aa or scene_detail) and renderer != "t3d":
        raise ValueError("Hybrid rendering, hardware AA and detail pages require the Tiny3D renderer")
    if meridian and (scene_hybrid or scene_detail):
        raise ValueError("Use Meridian's dedicated hybrid and detail path for --meridian")
    if scene_detail and lantern_lab:
        raise ValueError("Lantern Lab controls its own texture bindings")
    if jobs is None:
        jobs = min(8, os.cpu_count() or 1)
    if type(jobs) is not int or jobs < 1:
        raise ValueError("jobs must be a positive integer")
    if meridian_hybrid is None:
        meridian_hybrid = meridian
    elif not meridian:
        raise ValueError("--hybrid requires --meridian" if meridian_hybrid else "--no-hybrid requires --meridian")
    if meridian_prelit is None:
        meridian_prelit = meridian_hybrid
    if meridian_prelit and not meridian_hybrid:
        raise ValueError("Prelit Tiny3D requires Meridian hybrid rendering")
    if meridian_one_tick and (not meridian_fixed_ticks or meridian_lamp_capture):
        raise ValueError("One tick per frame requires a fixed-tick timing sweep without readback")
    if meridian_routes and (not meridian_fixed_ticks or meridian_brass_sweep or meridian_lamp_sweep
                            or meridian_moonlab or meridian_bloom_sweep):
        raise ValueError("Gameplay routes require a dedicated fixed-tick sweep")
    if meridian_lamp_capture and not (meridian_fixed_ticks and (meridian_lamp_sweep or meridian_routes)):
        raise ValueError("Lamp readback requires a fixed-tick lamp or gameplay sweep")
    if meridian_fixed_ticks and not (meridian and meridian_sweep and (meridian_brass_sweep or meridian_lamp_sweep or meridian_routes)):
        raise ValueError("Fixed ticks require a Meridian brass, lamp or gameplay sweep")
    if meridian_patrol is not None and (meridian_patrol not in ("tracking","fixed","listen") or not meridian_vigil):
        raise ValueError("Patrol requires the Vigil lighting and capture controls")
    if meridian_vigil and (not meridian_procession or meridian_moonlab or meridian_afterglow or meridian_resident
                           or meridian_palette not in (None,"midnight")):
        raise ValueError("Vigil requires a streamed Midnight tour with the gameplay lighting")
    if meridian_vigil:
        meridian_palette="midnight"
    # Retain the older diagnostic captures as references. Gameplay and its
    # timing sweeps use the same window and limb pass as the Vigil movie.
    diagnostic_capture = capture and display_view is None
    meridian_window=meridian and (not diagnostic_capture or meridian_moonlab or meridian_vigil)
    if meridian_moon_tour and not (meridian_moonlab and meridian_procession and not meridian_resident):
        raise ValueError("Moonlight comparison requires the streamed Meridian procession")
    if meridian_moonlab and (not meridian or bool(capture)!=bool(meridian_moon_tour)
                             or meridian_afterglow or meridian_bloom_sweep or meridian_brass_sweep
                             or meridian_lamp_sweep or meridian_palette not in (None,"midnight")):
        raise ValueError("Moonlight lab requires a dedicated Midnight Meridian build")
    if meridian_moonlab:
        meridian_palette="midnight" if capture else None
    meridian_palette=meridian_palette_for_build(
        meridian_palette, meridian=meridian, capture=diagnostic_capture,
        blackout_tour=meridian_nocturne and not meridian_brass and
        (not meridian_procession or meridian_afterglow or meridian_moon_tour or meridian_vigil))
    if meridian_brass_sweep and (not meridian_sweep or meridian_lamp_sweep or meridian_bloom_sweep):
        raise ValueError("Brass timing requires its own Meridian sweep")
    if meridian_brass and not meridian_afterglow:
        raise ValueError("Brass comparison requires paired exposures")
    if meridian_bloom_sweep and (not meridian_sweep or meridian_lamp_sweep):
        raise ValueError("Bloom timing requires its own Meridian sweep")
    if meridian_afterglow and (not meridian_procession or meridian_resident):
        raise ValueError("Afterglow requires paired streaming capture")
    if meridian_resident and not meridian_procession:
        raise ValueError("Resident comparison requires a Procession capture")
    if meridian_procession and not meridian_trials:
        raise ValueError("Procession requires the chamber trial controls")
    if meridian_lamp_sweep and not meridian_sweep:
        raise ValueError("Meridian lamp timing requires the dedicated sweep")
    if meridian_trials and not meridian_nocturne:
        raise ValueError("Meridian trials require the illuminated tour build")
    if meridian_nocturne and not meridian_tour:
        raise ValueError("Meridian Nocturne needs a tour capture")
    if archive_compare and (archive_compare not in ("motion","stills") or not (meridian and capture)
                            or meridian_tour or meridian_motion or debug_overlay):
        raise ValueError("The archive comparison requires a dedicated Meridian capture ROM")
    if meridian_tour and (not (meridian and capture) or meridian_motion or meridian_tour not in (1, 12, 24)):
        raise ValueError("The Meridian tour needs a dedicated capture ROM and a supported frame stride")
    if meridian_motion and not (meridian and capture):
        raise ValueError("The Meridian motion sequence requires a Meridian capture ROM")
    if meridian_sweep and (not meridian or capture or start_preset is not None or debug_overlay):
        raise ValueError("The Meridian timing sweep requires Meridian without captures, presets or overlays")
    if meridian:
        fixture = ROOT / "content/meridian.json"
        if (lantern_lab or bundle is not None or renderer != "t3d"
                or (level is not None and Path(level).resolve() != fixture)):
            raise ValueError("--meridian requires the standalone Meridian Chamber and Tiny3D")
        if input_replay is not None or autoplay or scale_bench:
            raise ValueError("Meridian uses its own interactive and capture controls")
        level = fixture
    if lantern_transitions and not (lantern_lab and capture):
        raise ValueError("The Lantern Lab transition sequence requires a capture ROM")
    if lantern_patches not in (1, 2) or (not lantern_lab and (lantern_patches != 1 or lantern_per_corner)):
        raise ValueError("One or two wall patches and the per-corner control require Lantern Lab")
    if lantern_sweep and (not lantern_lab or capture or start_preset is not None or debug_overlay):
        raise ValueError("The Lantern Lab timing sweep is separate from captures, presets and overlays")
    if lantern_lab:
        fixture = ROOT / "content/lantern_lab.json"
        if (level is not None and Path(level).resolve() != fixture) or bundle is not None or renderer != "t3d":
            raise ValueError("--lantern-lab requires the standalone Lantern Lab and Tiny3D")
        if input_replay is not None or scale_bench:
            raise ValueError("Lantern Lab uses its own interactive and capture controls")
        level = fixture
    if build_tag is not None:
        build_tag_name(build_tag)
    start = time.perf_counter()
    # Include complete authored assets before cooking: a global shadow
    # occluder/light dependency must not be weakened to a regional cache key.
    # Generated outputs live under build/.dev and are deliberately excluded.
    project_paths = [path for folder in (ROOT / "src", ROOT / "content") for path in folder.rglob("*") if path.is_file()]
    project_paths += [path for path in (ROOT / "tools").rglob("*") if path.is_file() and
                     path.suffix in (".py", ".c", ".h", ".inc", ".def", ".json") and "__pycache__" not in path.parts]
    project_inputs = object_cache.snapshot(project_paths, jobs=jobs)
    replay = None
    if bafford_district_performance_test:
        if bafford_district_test_capture:
            raise ValueError('--bafford-district-performance-test runs separately from framebuffer capture')
        bafford_district_test = True
    if sum(bool(flag) for flag in (stream_test, bafford_stream_test, bafford_expanded_test, bafford_district_test)) > 1:
        raise ValueError('Streaming diagnostics must run separately')
    if bafford_district_test_capture and not bafford_district_test:
        raise ValueError('--bafford-district-test-capture requires --bafford-district-test')
    if bafford_district_test and (bundle is None or level is not None or start_level is not None or start_preset is not None or
                                 autoplay or capture or scale_bench or menu_test or input_replay is not None):
        raise ValueError('--bafford-district-test requires a bundle menu and runs separately from other diagnostics')
    if bafford_expanded_test_capture and not bafford_expanded_test:
        raise ValueError("--bafford-expanded-test-capture requires --bafford-expanded-test")
    if bafford_expanded_test and (bundle is None or level is not None or start_level is not None or start_preset is not None or
                                 autoplay or capture or scale_bench or menu_test or input_replay is not None or stream_test or bafford_stream_test):
        raise ValueError("--bafford-expanded-test requires a bundle menu and runs separately from other diagnostics")
    if bafford_stream_test_capture and not bafford_stream_test:
        raise ValueError("--bafford-stream-test-capture requires --bafford-stream-test")
    if bafford_stream_test and (bundle is None or level is not None or start_level is not None or start_preset is not None or
                               autoplay or capture or scale_bench or menu_test or input_replay is not None or stream_test):
        raise ValueError("--bafford-stream-test requires a bundle menu and runs separately from other diagnostics")
    if stream_test_capture and not stream_test:
        raise ValueError("--stream-test-capture requires --stream-test")
    if stream_test and (bundle is None or level is not None or start_level is not None or start_preset is not None or
                        autoplay or capture or scale_bench or menu_test or input_replay is not None):
        raise ValueError("--stream-test requires a bundle starting in its menu and runs separately from other diagnostics")
    if input_replay is not None:
        if autoplay or capture or scale_bench or menu_test or (bundle is not None and start_level is None):
            raise ValueError("Recorded input replay requires a direct level launch")
        replay=load_input_replay(input_replay)
        start_preset=replay.get("start_preset","default")
    if renderer not in ("cpu", "t3d"):
        raise ValueError("Renderer must be cpu or t3d")
    if lighting_bake_verify and disable_lighting_bake:
        raise ValueError("Lighting bake verification and bypass are separate diagnostics")
    if bundle is not None and level is not None:
        raise ValueError("--level and --bundle are mutually exclusive")
    if (bundle is not None or start_preset is not None) and (autoplay or capture or scale_bench):
        raise ValueError("Bundles and test starts run separately from replay, capture and scale modes")
    if start_level is not None and bundle is None:
        raise ValueError("--start-level requires --bundle; a single-level build uses --level")
    if menu_test and (bundle is None or start_level is not None or start_preset is not None):
        raise ValueError("--menu-test requires a bundle that starts in its menu")
    if bundle is not None:
        bundle = Path(bundle).resolve()
        bundle_data, entries = read_manifest(bundle)
        # Invalid selection must fail before any cook or SDK invocation.
        selection(entries, start_level, start_preset, menu=True)
        level, cooked_dir, default_scene = None, None, False
    else:
        level, cooked_dir, default_scene = scene_paths(level)
        entries = [{"id": level.stem, "source": level}]
        bundle_data = {"title": "DarkLantern64"}
        selection(entries, start_preset=start_preset)
    if scale_bench and (autoplay or capture or debug_overlay):
        raise ValueError("Scale microbenchmarks run separately from replay, capture and overlay modes")
    if autoplay and not default_scene:
        raise ValueError("The input replay is authored for first_room.json; use a manual or capture build for other scenes")
    name = "DarkLantern64-autoplay" if autoplay else "DarkLantern64"
    if replay is not None: name += "-input-replay"
    if debug_overlay:
        name += "-debug"
    if runtime_trace:
        name += "-trace"
    if virtual_audio:
        name += "-virtual-audio"
    if bundle is not None:
        name += "-bundle-" + bundle.stem
        name += "-start-" + start_level if start_level else "-menu"
    elif not default_scene:
        name += "-" + level.stem
    if start_preset is not None:
        name += "-preset-" + start_preset
    if display_mode:
        name += "-" + display_mode
    if display_view is not None:
        name += f"-view{display_view}" + ("-still" if display_still else "")
    if capture:
        name += "-capture"
    if lantern_lab:
        name += "-transport"
    if meridian:
        name += "-dust"
    if meridian and not meridian_hybrid:
        name += "-baseline"
    if scene_hybrid != scene_default:
        name += "-hybrid" if scene_hybrid else "-baseline"
    if hardware_aa and not meridian:
        name += "-aa"
    if scene_detail:
        name += "-detail"
    if meridian_fixed_ticks:
        name += "-fixed"
    if meridian_one_tick:
        name += "-60hz"
    if meridian_routes:
        name += "-routes"
    if meridian_lamp_capture:
        name += "-readback"
    if meridian_moonlab:
        name += "-moonlab"
    if meridian_motion:
        name += "-motion"
    if archive_compare:
        name += "-archive-"+archive_compare
    if meridian_tour:
        name += (f"-patrol-{meridian_patrol}-" if meridian_patrol else "-vigil-" if meridian_vigil else "-brass-" if meridian_brass
                 else "-afterglow-" if meridian_afterglow else "-resident-" if meridian_resident else "-procession-" if meridian_procession
                 else "-trials-" if meridian_trials else "-nocturne-" if meridian_nocturne else "-tour-")+str(meridian_tour)
        if meridian_palette!="original":
            name += "-"+meridian_palette
    if lantern_sweep or meridian_sweep:
        name += "-sweep"
    if meridian_lamp_sweep:
        name += "-lamps"
    if meridian_bloom_sweep:
        name += "-bloom"
    if meridian_brass_sweep:
        name += "-brass"
    if lantern_per_corner:
        name += "-per-corner"
    if lantern_patches == 2:
        name += "-split"
    if lantern_transitions:
        name += "-transitions"
    if scale_bench:
        name += "-scale"
    if disable_model_cull:
        name += "-unculled"
    if menu_test:
        name += "-menu-test"
    if stream_test:
        name += "-stream-test"
    if stream_test_capture:
        name += "-capture"
    if bafford_stream_test:
        name += "-bafford-stream-test"
    if bafford_stream_test_capture:
        name += "-capture"
    if bafford_expanded_test:
        name += "-bafford-expanded-test"
    if bafford_expanded_test_capture:
        name += "-capture"
    if bafford_district_test:
        name += '-district' if bafford_district_performance_test else '-bafford-district-test'
    if bafford_district_test_capture:
        name += '-capture'
    if bafford_district_performance_test:
        name += '-perf'
    if lighting_bake_verify:
        name += "-verify-lighting"
    if disable_lighting_bake:
        name += "-runtime-lighting"
    if disable_render_diagnostics:
        name += "-no-rdiag"
    if renderer != "cpu":
        name += "-" + renderer
    if build_tag is not None:
        name = build_tag_name(build_tag)
    work = BUILD / name
    work.mkdir(parents=True, exist_ok=True)
    bundle_output = work / "catalog"
    def cook_catalog():
        with character_cache(None if clean_build else BUILD / "character-cache"):
            return prepare_bundle(entries, bundle_data["title"], bundle_output, sdk,
                                  start_level=start_level, start_preset=start_preset,
                                  menu=bundle is not None,
                                  cooked_dirs=None if bundle is not None else [cooked_dir])

    if renderer == "t3d":
        try:
            from build_tiny3d import build_library, BUILD_SOURCE as t3d_source, REVISION as t3d_revision, patch_inputs
        except ModuleNotFoundError:
            from tools.build_tiny3d import build_library, BUILD_SOURCE as t3d_source, REVISION as t3d_revision, patch_inputs
        # The frozen stock dependency facade supports the original API.
        tiny3d_options = {"prelit": True} if meridian_prelit or scene_hybrid else {}
        if meridian_prelit or scene_hybrid:
            try:
                from build_tiny3d import build_source
            except ModuleNotFoundError:
                from tools.build_tiny3d import build_source
            t3d_source = build_source(prelit=True)
        tiny3d_patches = patch_inputs(**tiny3d_options)
    if renderer == "t3d" and jobs > 1:
        # Tiny3D checks its own SDK, patches and disposable stage. None of
        # these depend on generated scene files or the ROM object cache.
        with ThreadPoolExecutor(max_workers=1) as pool:
            library = pool.submit(build_library, sdk, **tiny3d_options)
            catalog, generated_sources = cook_catalog()
            t3d_library = library.result()
    else:
        catalog, generated_sources = cook_catalog()
        if renderer == "t3d":
            t3d_library = build_library(sdk, **tiny3d_options)
    content = catalog["levels"][0]["content"]
    # Resolve authored defaults from the same cooked snapshot as the ROM.
    # VI filtering is a display-wide setting, so a bundle uses one AA mode.
    # Explicit comparison flags override the source in either direction.
    settings = [item["content"].get("render_settings", {}) for item in catalog["levels"]
                if item["content"].get("playable", True) and renderer == "t3d" and not (meridian or lantern_lab)]
    fixed_capture = (diagnostic_capture or menu_test or meridian_lamp_capture or stream_test_capture
                     or bafford_stream_test_capture or bafford_expanded_test_capture or bafford_district_test_capture)
    display_mode, hardware_aa = resolve_display(display_mode, renderer, settings, hardware_aa,
                                                meridian=meridian, fixed_capture=fixed_capture)
    width, height = DISPLAY_MODES[display_mode]
    authored_detail = scene_detail is None
    if authored_detail:
        scene_detail = any(s.get("detail") for s in settings)
    scene_metals = any(s.get("metals") for s in settings)
    scene_projectors = any(s.get("projectors") for s in settings)
    detail_report = None
    if scene_detail:
        try:
            from detail_pages import prepare as prepare_pages
        except ModuleNotFoundError:
            from tools.detail_pages import prepare as prepare_pages
        detail_header, detail_report = prepare_pages(catalog, bundle_output, work, authored_only=authored_detail)
        if detail_report["page_count"]:
            catalog["rom_assets"].append(dict(kind="detail", **{
                key: detail_report[key] for key in ("path", "bytes", "sha256")}))
    texture_report = catalog["textures"] if bundle is not None else catalog["levels"][0]["textures"]
    bins = sdk / "bin"
    lib = sdk / "mips64-elf/lib"
    tool_names = ["mips64-elf-gcc", "mips64-elf-g++", "n64sym",
                  "mips64-elf-strip", "n64elfcompress", "n64tool", "mips64-elf-size"]
    tools = {n: bins / (n + ".exe") for n in tool_names}
    if catalog["rom_assets"]:
        tools["mkdfs"] = bins / "mkdfs.exe"
    for path in list(tools.values()) + [lib / n for n in ("libdragon.a", "libdragonsys.a", "n64.ld")]:
        if not path.is_file():
            raise RuntimeError(f"Missing SDK file: {path}. Set N64_INST or pass -Sdk.")
    env = dict(os.environ, N64_INST=str(sdk), PATH=str(bins) + os.pathsep + os.environ.get("PATH", ""))
    common = ["-march=vr4300", "-mtune=vr4300", "-mabi=o64", "-std=gnu17",
              "-O2", "-g", "-Wall", "-Wextra", "-Werror", "-Wno-error=deprecated-declarations",
              "-falign-functions=32", "-ffunction-sections", "-fdata-sections", "-DN64",
              "-I" + str(sdk / "mips64-elf/include"), "-I" + str(ROOT / "src"),
              "-I" + str(bundle_output / "generated"), "-I" + str(work)]
    renderer_libraries = []
    renderer_inputs = []
    renderer_dependency = None
    if renderer == "t3d":
        renderer_libraries.append(t3d_library)
        renderer_inputs = [t3d_library, ROOT / "tools/build_tiny3d.py", ROOT / "dependencies.json", *tiny3d_patches]
        renderer_inputs += sorted((t3d_source / "src").rglob("*.h"))
        common += ["-DDL_RENDER_T3D=1", "-I" + str(t3d_source / "src")]
        renderer_dependency = {"revision": t3d_revision, "library": str(t3d_library), "include": str(t3d_source / "src"),
                               "patches": [{"path": path.relative_to(ROOT).as_posix(), "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
                                           for path in tiny3d_patches],
                               "library_sha256": hashlib.sha256(t3d_library.read_bytes()).hexdigest()}
    if autoplay:
        common += ["-DDL_AUTOPLAY=1"]
    if debug_overlay:
        common += ["-DDL_DEBUG_OVERLAY=1"]
    if runtime_trace:
        common += ["-DDL_RUNTIME_TRACE=1"]
    if virtual_audio:
        common += ["-DDL_VIRTUAL_AUDIO=1"]
    if scale_bench:
        common += ["-DDL_SCALE_BENCH=1"]
    if disable_model_cull:
        common += ["-DDL_DISABLE_MODEL_CULL=1"]
    if menu_test:
        common += ["-DDL_MENU_TEST=1"]
    if stream_test:
        common += ["-DDL_STREAM_TEST=1"]
    if stream_test_capture:
        common += ["-DDL_STREAM_TEST_CAPTURE=1"]
    if bafford_stream_test:
        common += ["-DDL_BAFFORD_STREAM_TEST=1"]
    if bafford_stream_test_capture:
        common += ["-DDL_BAFFORD_STREAM_TEST_CAPTURE=1"]
    if bafford_expanded_test:
        common += ["-DDL_BAFFORD_EXPANDED_TEST=1"]
    if bafford_expanded_test_capture:
        common += ["-DDL_BAFFORD_EXPANDED_TEST_CAPTURE=1"]
    if bafford_district_test:
        common += ['-DDL_BAFFORD_DISTRICT_TEST=1']
    if bafford_district_test_capture:
        common += ['-DDL_BAFFORD_DISTRICT_TEST_CAPTURE=1']
    if bafford_district_performance_test:
        common += ['-DDL_BAFFORD_DISTRICT_PERFORMANCE_TEST=1']
    if lighting_bake_verify:
        common += ["-DDL_VERIFY_LIGHTING_BAKE=1"]
    if disable_lighting_bake:
        common += ["-DDL_DISABLE_LIGHTING_BAKE=1"]
    if disable_render_diagnostics:
        common += ["-DDL_DISABLE_RENDER_DIAGNOSTICS=1"]
    extra_headers = []
    if (width, height) != (320, 240):
        common += [f"-DDL_DISPLAY_WIDTH={width}", f"-DDL_DISPLAY_HEIGHT={height}"]
        if height == 480:
            common += ["-DDL_DISPLAY_INTERLACED=1"]
    if display_mode in DEDITHER_MODES:
        common += ["-DDL_DISPLAY_DEDITHER=1"]
    if scene_hybrid:
        common += ["-DDL_RENDER_HYBRID=1", "-DDL_RENDER_PRELIT=1"]
    if hardware_aa and not meridian:
        common += ["-DDL_RENDER_AA=1"]
    if scene_metals:
        common += ["-DDL_RENDER_METALS=1"]
    if scene_projectors:
        common += ["-DDL_RENDER_PROJECTORS=1"]
    if scene_detail:
        extra_headers.append(detail_header)
        if detail_report["page_count"]:
            common += ["-DDL_RENDER_DETAIL=1"]
            if authored_detail:
                common += ["-DDL_RENDER_AUTHORED_DETAIL=1"]
    if meridian:
        common += ["-DDL_MERIDIAN=1"]
        if meridian_hybrid:
            common += ["-DDL_MERIDIAN_HYBRID=1"]
        if meridian_prelit:
            common += ["-DDL_MERIDIAN_PRELIT=1"]
        if meridian_fixed_ticks:
            common += ["-DDL_MERIDIAN_FIXED_TICKS=1"]
        if meridian_one_tick:
            common += ["-DDL_MERIDIAN_ONE_TICK=1"]
        if meridian_routes:
            common += ["-DDL_MERIDIAN_ROUTES=1"]
        grade = MERIDIAN_PALETTES[meridian_palette]
        if grade:
            common += [f"-DDL_MERIDIAN_GRADE={grade}"]
        if __package__:
            from . import meridian_assets
        else:
            import meridian_assets
        extra_headers, page_report, sparse_report, fade_report, glass_report = meridian_assets.prepare(
            cooked_dir, work, bundle_output, grade, meridian_window, clean=clean_build, hybrid=meridian_hybrid)
        if meridian_window:
            common += ["-DDL_MERIDIAN_WINDOW=1"]
        if meridian_moonlab:
            if __package__:
                from . import meridian_shadow_atlas
            else:
                import meridian_shadow_atlas
            common += ["-DDL_MERIDIAN_MOONLAB=1"]
            if meridian_sweep:
                common += ["-DDL_MERIDIAN_MOON_SWEEP=1"]
            atlas_header=work/"meridian_shadow_data.h"
            atlas=bundle_output/"romfs/meridian.shadow"
            atlas_report=meridian_shadow_atlas.write_atlas(atlas_header,atlas,cooked_dir/"generated/demo_level.h")
            extra_headers.extend([atlas_header,atlas])
        if meridian_sweep:
            common += ["-DDL_MERIDIAN_SWEEP=1"]
        if meridian_lamp_sweep:
            common += ["-DDL_MERIDIAN_LAMP_SWEEP=1"]
        if meridian_lamp_capture:
            common += ["-DDL_MERIDIAN_LAMP_CAPTURE=1"]
        if meridian_bloom_sweep:
            common += ["-DDL_MERIDIAN_BLOOM_SWEEP=1"]
        if meridian_brass_sweep:
            common += ["-DDL_MERIDIAN_BRASS_SWEEP=1"]
    if lantern_lab:
        if __package__:
            from .lantern_transport import write_header
        else:
            from lantern_transport import write_header
        transport_header = work / "lantern_data.h"
        write_header(level, cooked_dir / "generated", transport_header,
                     patches=lantern_patches, transitions=lantern_transitions)
        extra_headers.append(transport_header)
        common += ["-DDL_LANTERN_LAB=1", f"-DDL_LANTERN_PATCHES={lantern_patches}"]
        if lantern_per_corner:
            common += ["-DDL_LANTERN_PER_CORNER=1"]
        if lantern_sweep:
            common += ["-DDL_LANTERN_SWEEP=1"]
    if replay is not None:
        selected = catalog["levels"][catalog["initial_level"]]
        package=json.loads((Path(selected["cooked_dir"])/"generated/play.json").read_bytes())
        if replay.get("fingerprint")!=package["fingerprint"]:
            raise ValueError("Replay/content fingerprint mismatch; cook and record again")
        replay_header=work/"input_replay.h"
        replay_header.write_text(input_replay_header(replay))
        extra_headers.extend([replay_header,Path(input_replay),ROOT/"tools/input_replay.py"])
        common += ["-DDL_INPUT_REPLAY=1"]
        if replay.get("stream_boundary") == "settled":
            common += ["-DDL_REPLAY_STREAM_SETTLED=1"]
    if capture:
        common += ["-DDL_CAPTURE=1"]
        data = json.loads(level.read_text())
        if __package__:
            from .capture_ares import validate_views, meridian_sequence
        else:
            from capture_ares import validate_views, meridian_sequence
        views = validate_views(data)
        if display_view is not None:
            if type(display_view) is not int or not 0 <= display_view < len(views):
                raise ValueError("Display view must be a zero-based index into the level's capture views")
            common += [f"-DDL_DISPLAY_VIEW={display_view}"]
            if display_still:
                common += ["-DDL_DISPLAY_STILL=1"]
        if archive_compare:
            if __package__:
                from .archive_compare import comparison_views
            else:
                from archive_compare import comparison_views
            views = comparison_views(archive_compare=="motion")
            common += ["-DDL_MERIDIAN_COMPARE=1"]
        if meridian_motion:
            views = meridian_sequence(views)
        if meridian_tour:
            if __package__:
                from .meridian_tour import tour_views
                from .meridian_nocturne import nocturne_views
            else:
                from meridian_tour import tour_views
                from meridian_nocturne import nocturne_views
            views = nocturne_views(meridian_tour) if meridian_nocturne else tour_views(meridian_tour)
            common += ["-DDL_MERIDIAN_TOUR=1"]
            if meridian_nocturne:
                common += ["-DDL_MERIDIAN_NOCTURNE=1"]
            if meridian_trials:
                if __package__:
                    from .meridian_trials import trial_views
                else:
                    from meridian_trials import trial_views
                views = trial_views(meridian_tour)
                common += ["-DDL_MERIDIAN_TRIALS=1"]
                if meridian_procession:
                    if __package__:
                        from .meridian_procession import procession_views
                    else:
                        from meridian_procession import procession_views
                    views = procession_views(meridian_tour)
                    common += ["-DDL_MERIDIAN_PROCESSION=1"]
                    if meridian_vigil:
                        if __package__:
                            from .meridian_vigil import patrol_views, vigil_views
                        else:
                            from meridian_vigil import patrol_views, vigil_views
                        views = patrol_views(meridian_tour,meridian_patrol) if meridian_patrol else vigil_views(meridian_tour)
                        common += ["-DDL_MERIDIAN_VIGIL=1"]
                        if meridian_patrol=="listen":
                            common += ["-DDL_MERIDIAN_LISTEN=1"]
                    if meridian_moon_tour:
                        if __package__:
                            from .meridian_moon_tour import moon_views
                        else:
                            from meridian_moon_tour import moon_views
                        views = moon_views(meridian_tour)
                        common += ["-DDL_MERIDIAN_MOON_TOUR=1"]
                    if meridian_afterglow:
                        if __package__:
                            from .meridian_afterglow import afterglow_views
                        else:
                            from meridian_afterglow import afterglow_views
                        views = afterglow_views(meridian_tour)
                        common += ["-DDL_MERIDIAN_AFTERGLOW=1"]
                        if meridian_brass:
                            if __package__:
                                from .meridian_brass import brass_views
                            else:
                                from meridian_brass import brass_views
                            views = brass_views(meridian_tour)
                            common += ["-DDL_MERIDIAN_BRASS=1"]
            if __package__:
                from . import meridian_cameras
            else:
                import meridian_cameras
            capture_header=work/"capture_views.h"
            cameras=bundle_output/"romfs/meridian.cameras"
            camera_report=meridian_cameras.write_cameras(views,capture_header,cameras,
                nocturne=meridian_nocturne,trials=meridian_trials,resident=meridian_resident)
            extra_headers.extend([capture_header,cameras])
    if capture and not meridian_tour:
        rows = []
        for view in views:
            door_open = view.get("door_open", False)
            if not isinstance(door_open, bool):
                raise ValueError("Capture view door_open must be a boolean")
            values = view["position"] + [view["yaw"], view["pitch"]]
            if len(values) != 5 or any(type(v) not in (int, float) or not math.isfinite(v) for v in values):
                raise ValueError("Capture view needs finite XYZ, yaw and pitch")
            position = ",".join(f"{float(v):.6f}f" for v in values[:3])
            rows.append("{{" + position + "}," + f"{math.radians(values[3]):.6f}f,{math.radians(values[4]):.6f}f," + ("true" if door_open else "false") + f",{float(view.get('animation_time',0)):.6f}f," + json.dumps(view.get("animation_clip", "")) + f",{math.radians(view.get('head_yaw',0)):.6f}f,{math.radians(view.get('head_pitch',0)):.6f}f" + "}")
        capture_header = work / "capture_views.h"
        capture_header.write_text("static const struct { DlVec3 position; float yaw,pitch; bool door_open; float animation_time; const char *animation_clip; float head_yaw,head_pitch; } dl_capture_views[]={" +
                                  ",".join(rows) + "};\n#define DL_CAPTURE_VIEW_COUNT " + str(len(rows)) + "\n" +
                                  "#define DL_CAPTURE_STRIDE " + ("1" if meridian else "30") + "\n")
        if archive_compare:
            settings = ["{%d,%d,%d}"%(v["desk"],v["pier"],v["transport"]) for v in views]
            with capture_header.open("a") as out:
                out.write("static const uint8_t archive_settings[][3]={"+",".join(settings)+"};\n")
        extra_headers.append(capture_header)
    sources = [ROOT / "src" / f for f in ("game.c", "tick.c", "main.c", "dl_profile.c", "dl_music.c", "launch.c", "animation.c",
                                         "render_lighting.c", "render_batches.c", "render_transform.c", "render_texture_packing.c",
                                         "static_lighting.c", "lighting_policy.c", "lighting_bake.c", "mission.c", "world_stream.c",
                                         "stream_scene.c", "stream_coordinator.c", "stream_rom.c", "runtime_trace.c", "runtime_diagnostics.c")]
    sources += generated_sources
    if meridian:
        sources.extend([ROOT / "src/meridian_dust.c", ROOT / "src/meridian_lantern.c",
                        ROOT / "src/meridian_archive.c", ROOT / "src/meridian_pages.c"])
    if lantern_lab:
        sources.append(ROOT / "src/lantern_lab.c")
    if runtime_trace:
        sources.append(ROOT / "src/runtime_trace_text.c")
    if scale_bench:
        sources.append(ROOT / "src/scale_bench.c")
    if (ROOT / "src/render.c").exists():
        sources.append(ROOT / "src/render.c")
    headers = (sorted((ROOT / "src").glob("*.h")) + sorted((ROOT / "src").glob("*.def"))
               + sorted((ROOT / "src").glob("*.inc")) + extra_headers)
    headers += [bundle_output / "generated/bundle.h"]
    for entry in catalog["levels"]:
        entry_output = Path(entry["cooked_dir"])
        headers += [Path(entry["source"]), entry_output / "generated/demo_level.h"]
        if entry["content"].get("experimental_stream"):
            headers += [Path(entry["mission_manifest"]), entry_output / "generated/mission_report.json",
                        ROOT / "tools/compile_mission.py"]
        else:
            headers += [entry_output / "generated/texture_runtime_report.json"]
    headers += [bundle_output / asset["path"] for asset in catalog["rom_assets"]]
    headers += [Path(path) for path in catalog["music"]["inputs"]]
    if bundle is not None:
        headers.append(bundle)
    headers += [ROOT / "tools" / name for name in ("compile_bundle.py", "compile_level.py", "cook_textures.py", "cook_lighting.py",
                                                  "bake_lighting.c", "cook_stream_lighting.py", "bake_stream_lighting.c",
                                                  "character_assets.py", "asset_pack.py", "cook_music.py", "cook_diagnostics.py")]
    sdk_inputs = sdk_link_inputs(sdk)
    sdk_inputs += sorted((sdk / "mips64-elf/include").rglob("*.h"))
    kernel_flags = {name: ["-O3"] for name in (
        "render_lighting.c", "render_transform.c", "render.c", "render_batches.c", "game.c",
        "mission.c", "stream_scene.c", "stream_coordinator.c", "stream_rom.c", "runtime_trace_text.c")}
    # Consumers use a stable declaration; only the tiny binding TU contains
    # the changing build hash. Unrelated objects no longer depend on its value.
    trace_header = work / "runtime_trace_build.h"
    trace_text = ("#ifndef DL_RUNTIME_TRACE_BUILD_H\n#define DL_RUNTIME_TRACE_BUILD_H\n"
                  "extern const char dl_runtime_build_id[];\n#define DL_RUNTIME_BUILD_ID dl_runtime_build_id\n"
                  "#define DL_RUNTIME_TRACE_BUILD_ID DL_RUNTIME_BUILD_ID\n#endif\n")
    if not trace_header.is_file() or trace_header.read_text() != trace_text:
        trace_header.write_text(trace_text, encoding="utf-8")
    compiler_info = object_cache.compiler_identity(tools["mips64-elf-gcc"], env=env, cwd=ROOT)
    compiler_version = compiler_info["version"].splitlines()[0]
    cache = object_cache.ObjectCache(work / "object-cache", tools["mips64-elf-gcc"], compiler_info, cwd=ROOT, env=env)
    attempt = work / "build-attempts" / uuid.uuid4().hex[:12]
    attempt.mkdir(parents=True)
    attempt_report = dict(schema_version=1, status="discovering", build_tag=build_tag, clean_build=clean_build,
                          compiler_identity=compiler_info, compilation=dict(objects=[]))
    object_cache.write_json(attempt / "report.json", attempt_report)
    flags_by_source = {}
    try:
        for source in sources:
            flags = [*common, *kernel_flags.get(source.name, [])]
            if source.name in ("render.c", "stream_rom.c"):
                flags += ["-include", str(trace_header)]
            flags_by_source[source] = flags
        print(f"[dependencies] {len(sources)} sources, up to {jobs} jobs", flush=True)
        discovered = cache.discover_many(sources, flags_by_source, jobs)
        actual_dependencies = [Path(row["path"]) for item in discovered.values() for row in item["dependency_hashes"]]
        paths = list(dict.fromkeys(sources + headers + sdk_inputs + renderer_inputs + actual_dependencies + project_paths +
                                  [Path(__file__).resolve(), Path(object_cache.__file__).resolve(), *tools.values()] +
                                  [Path(row["path"]) for row in compiler_info["files"]]))
        frozen_inputs = object_cache.snapshot(paths, jobs=jobs)
        # The new snapshot already hashed every project and compiler input.
        # Compare complete rows to catch changes since the start of cooking.
        frozen = {row["path"]: row for row in frozen_inputs}
        for row in project_inputs:
            if frozen.get(row["path"]) != row:
                raise RuntimeError("Build input changed: " + row["path"])
        for row in compiler_info["files"]:
            if frozen[row["path"]]["sha256"] != row["sha256"]:
                raise RuntimeError("Compiler changed during dependency discovery: " + row["path"])
        signature = fingerprint(paths, {"flags": common, "kernel_flags": kernel_flags, "compiler": compiler_info,
                                       "renderer": renderer, "build_tag": build_tag},
                                content_hashes=[entry["content"]["source_sha256"] for entry in catalog["levels"]],
                                frozen_inputs=frozen_inputs)
        binding = work / "runtime_build_identity.c"
        binding_text = "const char dl_runtime_build_id[] = " + json.dumps(signature) + ";\n"
        if not binding.is_file() or binding.read_text() != binding_text:
            binding.write_text(binding_text, encoding="utf-8")
        sources.append(binding)
        flags_by_source[binding] = list(common)
        discovered[binding] = cache.discover(binding, flags_by_source[binding])
        frozen_inputs += object_cache.snapshot([binding])
        input_manifest = attempt / "inputs.json"
        object_cache.write_json(input_manifest, dict(schema_version=1, recipe_signature=signature, inputs=frozen_inputs))
        attempt_report.update(status="compiling", signature=signature, input_manifest=str(input_manifest),
                              input_manifest_sha256=object_cache.digest(input_manifest))
        object_cache.write_json(attempt / "report.json", attempt_report)
        outputs = {source: work / (source.stem + ".o") for source in sources}
        results = cache.compile_many(sources, outputs, flags_by_source, discovered, jobs, clean=clean_build)
        for result in results:
            print("[" + result["status"] + "] " + result["source"] + ": " + ", ".join(result["reasons"]), flush=True)
        objects = [outputs[source] for source in sources]
        object_cache.assert_unchanged(frozen_inputs, jobs=jobs)
    except Exception as error:
        reports = list(cache.reports)
        if isinstance(error, object_cache.CompileFailure) and error.report not in reports:
            reports.append(error.report)
        attempt_report.update(status="failed", error=str(error), compilation=dict(objects=reports))
        object_cache.write_json(attempt / "report.json", attempt_report)
        print("[partial build report] " + str(attempt / "report.json"), flush=True)
        raise
    compilation = dict(schema_version=1, cache_enabled=not clean_build, jobs=jobs, objects=cache.reports,
                       rebuilt=sum(item["status"] == "rebuilt" for item in cache.reports),
                       reused=sum(item["status"] == "reused" for item in cache.reports),
                       attempt_report=str(attempt / "report.json"))
    manifest = work / "build.json"
    rom = BUILD / (name + ".z64")
    previous, artifact_reasons = None, []
    if manifest.exists() and rom.exists():
        previous = json.loads(manifest.read_text())
        artifacts_valid = all(Path(path).is_file() and object_cache.digest(path) == checksum
                              for path, checksum in previous.get("artifact_hashes", {}).items())
        if not clean_build and previous.get("signature") == signature and previous.get("rom_sha256") == object_cache.digest(rom) and not compilation["rebuilt"] and previous.get("artifact_hashes") and artifacts_valid:
            debug_map = build_runtime_debug_map(catalog, signature, previous["rom_sha256"],
                {"bake_enabled": not disable_lighting_bake, "renderer": renderer, "reporting_enabled": not disable_render_diagnostics})
            debug_map_path = work / "runtime_debug_map.json"
            debug_map_path.write_text(json.dumps(debug_map, indent=2) + "\n", encoding="utf-8")
            previous.update(elapsed_seconds=round(time.perf_counter() - start, 3),
                            runtime_trace=runtime_trace, runtime_debug_map=str(debug_map_path.relative_to(ROOT)),
                            runtime_debug_map_sha256=object_cache.digest(debug_map_path), compilation=compilation,
                            input_hashes=frozen_inputs, input_manifest=str(input_manifest),
                            input_manifest_sha256=object_cache.digest(input_manifest),
                            artifact_decisions={"elf": {"status": "reused", "reasons": ["recipe_and_object_bytes_unchanged"]},
                                                "rom": {"status": "reused", "reasons": ["recipe_and_rom_bytes_unchanged"]}})
            object_cache.write_json(manifest, previous)
            attempt_report.update(status="complete", compilation=compilation, artifact_decisions=previous["artifact_decisions"])
            object_cache.write_json(attempt / "report.json", attempt_report)
            object_cache.assert_unchanged(frozen_inputs, jobs=jobs)
            print(f"[cached] {rom} ({time.perf_counter()-start:.2f}s)")
            return rom
        if previous.get("signature") != signature:
            before, now = object_cache.hashes(previous.get("input_hashes", [])), object_cache.hashes(frozen_inputs)
            artifact_reasons += ["input_changed:" + path for path in sorted(set(before) | set(now)) if before.get(path) != now.get(path)]
            artifact_reasons.append("build_recipe_changed")
        if previous.get("rom_sha256") != object_cache.digest(rom):
            artifact_reasons.append("rom_bytes_changed")
        if not previous.get("artifact_hashes") or not artifacts_valid:
            artifact_reasons.append("linked_or_packaged_artifact_missing_or_changed")
    else:
        artifact_reasons.append("no_valid_existing_artifact")
    if clean_build:
        artifact_reasons.append("clean_build_requested")
    if compilation["rebuilt"]:
        artifact_reasons.append("objects_rebuilt")
    attempt_report.update(status="linking", compilation=compilation,
                          artifact_decisions={"elf": {"status": "rebuilding", "reasons": artifact_reasons},
                                              "rom": {"status": "rebuilding", "reasons": artifact_reasons}})
    object_cache.write_json(attempt / "report.json", attempt_report)
    def artifact_run(args, *, capture=False, env=env):
        index = len(attempt_report.get("artifact_steps", []))
        log = attempt / ("artifact-" + str(index) + ".log")
        command = [arg.as_posix() if isinstance(arg, Path) else str(arg) for arg in args]
        try:
            result = run(command, env=env, capture=True)
            log.write_text(result.stdout + result.stderr, encoding="utf-8")
            if not capture and result.stdout:
                print(result.stdout, end="", flush=True)
            if result.stderr:
                print(result.stderr, end="", file=sys.stderr, flush=True)
            attempt_report.setdefault("artifact_steps", []).append(dict(command=command, log=str(log), returncode=0))
            object_cache.write_json(attempt / "report.json", attempt_report)
            return result
        except Exception as error:
            log.write_text((getattr(error, "stdout", "") or "") + (getattr(error, "stderr", "") or str(error)), encoding="utf-8")
            attempt_report.setdefault("artifact_steps", []).append(dict(command=command, log=str(log), returncode=getattr(error, "returncode", None)))
            attempt_report.update(status="failed", error=str(error))
            object_cache.write_json(attempt / "report.json", attempt_report)
            print("[partial build report] " + str(attempt / "report.json"), flush=True)
            raise
    elf = work / (name + ".elf")
    # Only Meridian's hybrid records the fixed-address texture fast path.
    # All other ROMs link the installed RDPQ implementation directly.
    image_hook = ["-Wl,--wrap=__rdpq_fixup_write8_syncchange"] if meridian_hybrid else []
    artifact_run([tools["mips64-elf-g++"], "-mabi=o64", "-g", "-o", elf, *objects,
         *renderer_libraries, "-L" + str(lib), "-lc", "-ldragon", "-lm", "-ldragonsys",
         *image_hook,
         "-Wl,-T," + str(lib / "n64.ld"), "-Wl,--gc-sections,--wrap,__do_global_ctors",
         "-Wl,-Map=" + str(work / (name + ".map"))], env=env)
    symbols = work / (name + ".sym")
    artifact_run([tools["n64sym"], elf, symbols], env=env)
    stripped = work / "uncompressed/program.elf"
    compressed_dir = work / "compressed"
    stripped.parent.mkdir(exist_ok=True)
    compressed_dir.mkdir(exist_ok=True)
    artifact_run([tools["mips64-elf-strip"], "-s", "-o", stripped, elf], env=env)
    artifact_run([tools["n64elfcompress"], "-o", compressed_dir, "-c", "1", stripped], env=env)
    if not (compressed_dir / "program.elf").is_file():
        raise RuntimeError("n64elfcompress did not produce the expected output.")
    candidate = work / (name + ".z64")
    pack = [tools["n64tool"], "--title", "DarkLantern64", "--toc", "--output", candidate,
         "--align", "256", compressed_dir / "program.elf", "--align", "8", symbols,
         "--align", "8"]
    if catalog["rom_assets"]:
        # Keep the established artifact name for the video-study freezer;
        # the filesystem now contains lighting as well as texture assets.
        filesystem = work / "textures.dfs"
        artifact_run([tools["mkdfs"], filesystem, bundle_output / "romfs"], env=env, capture=True)
        pack = pack[:-2] + ["--align", "16", filesystem]
    artifact_run(pack, env=env)
    size = artifact_run([tools["mips64-elf-size"], elf], env=env, capture=True).stdout
    print(size)
    # Keep a bootable image small enough to reach the 4 MiB error screen.
    values = size.splitlines()[-1].split()
    image_bytes = sum(int(v) for v in values[:3])
    if image_bytes > 3 * 1024 * 1024:
        raise RuntimeError("Startup image exceeds the prototype 3 MiB guard; inspect static allocations.")
    object_cache.assert_unchanged(frozen_inputs, jobs=jobs)
    rom_temp = rom.with_suffix(".z64.tmp")
    shutil.copyfile(candidate, rom_temp)
    os.replace(rom_temp, rom)
    source_sha256 = content["source_sha256"] if bundle is None else hashlib.sha256(
        bundle.read_bytes() + "".join(entry["content"]["source_sha256"] for entry in catalog["levels"]).encode()).hexdigest()
    rom_sha256 = hashlib.sha256(rom.read_bytes()).hexdigest()
    debug_map_path = work / "runtime_debug_map.json"
    debug_map_path.write_text(json.dumps(build_runtime_debug_map(catalog, signature, rom_sha256,
        {"bake_enabled": not disable_lighting_bake, "renderer": renderer, "reporting_enabled": not disable_render_diagnostics}), indent=2) + "\n", encoding="utf-8")
    report = {"signature": signature, "compiler": compiler_version, "sdk": str(sdk),
              "renderer": renderer, "renderer_dependency": renderer_dependency, "kernel_flags": kernel_flags,
              "scene_hybrid": scene_hybrid, "hardware_aa": hardware_aa,
              "display_width": width, "display_height": height, "display_bpp": 16,
              "display_dedither": display_mode in DEDITHER_MODES,
              "display_mode": display_mode, "display_view": display_view, "display_still": display_still,
              "scene_metals": scene_metals, "scene_projectors": scene_projectors,
              "scene_detail": scene_detail, "detail_pages": detail_report, "virtual_audio": virtual_audio,
              "source_sha256": source_sha256, "rom": str(rom.relative_to(ROOT)),
              "rom_bytes": rom.stat().st_size, "rom_sha256": rom_sha256,
              "runtime_trace": runtime_trace, "runtime_debug_map": str(debug_map_path.relative_to(ROOT)),
              "runtime_debug_map_sha256": hashlib.sha256(debug_map_path.read_bytes()).hexdigest(),
              "static_image_bytes": image_bytes, "elapsed_seconds": round(time.perf_counter() - start, 3),
              "autoplay": autoplay, "debug_overlay": debug_overlay, "capture": capture, "lantern_lab": lantern_lab,
              "lantern_sweep": lantern_sweep, "lantern_per_corner": lantern_per_corner,
              "lantern_patches": lantern_patches if lantern_lab else None,
              "lantern_transitions": lantern_transitions,
              "meridian": meridian, "meridian_sweep": meridian_sweep, "meridian_motion": meridian_motion,
              "meridian_hybrid": meridian_hybrid, "meridian_fixed_ticks": meridian_fixed_ticks,
              "meridian_prelit": meridian_prelit,
              "meridian_lamp_capture": meridian_lamp_capture,
              "meridian_routes": meridian_routes,
              "meridian_one_tick": meridian_one_tick,
              "meridian_tour": meridian_tour,
              "meridian_nocturne": meridian_nocturne,
              "meridian_palette": meridian_palette,
              "meridian_trials": meridian_trials,
              "meridian_procession": meridian_procession, "meridian_resident": meridian_resident,
              "meridian_afterglow": meridian_afterglow,
              "meridian_brass": meridian_brass,
              "meridian_lamp_sweep": meridian_lamp_sweep,
              "meridian_bloom_sweep": meridian_bloom_sweep,
              "meridian_brass_sweep": meridian_brass_sweep,
              "meridian_pages": page_report if meridian else None,
              "meridian_fades": fade_report if meridian else None,
              "meridian_sparse": sparse_report if meridian else None,
              "meridian_moonlab": meridian_moonlab, "meridian_moon_tour": meridian_moon_tour,
              "meridian_shadow": atlas_report if meridian_moonlab else None,
              "meridian_glass": glass_report if meridian_window else None,
              "meridian_soft_limbs": meridian_window, "meridian_vigil": meridian_vigil,
              "meridian_patrol": meridian_patrol,
              "meridian_cameras": camera_report if meridian_tour else None,
              "archive_compare": archive_compare,
              "scale_bench": scale_bench, "model_culling": not disable_model_cull,
              "lighting_bake_verify": lighting_bake_verify, "disable_lighting_bake": disable_lighting_bake,
              "render_diagnostics": not disable_render_diagnostics,
              "build_tag": build_tag, "compilation": compilation, "input_hashes": frozen_inputs,
              "input_manifest": str(input_manifest), "input_manifest_sha256": object_cache.digest(input_manifest),
              "artifact_hashes": {str(path): object_cache.digest(path) for path in (elf, symbols, candidate, stripped, compressed_dir / "program.elf")},
              "artifact_decisions": {"elf": {"status": "rebuilt", "reasons": artifact_reasons},
                                     "rom": {"status": "rebuilt", "reasons": artifact_reasons}},
              "level": str(level.relative_to(ROOT)) if level is not None else None,
              "bundle": str(bundle.relative_to(ROOT)) if bundle is not None else None,
              "start_level": start_level, "start_preset": start_preset, "menu_test": menu_test, "stream_test": stream_test,
              "stream_test_capture": stream_test_capture,
              "bafford_stream_test": bafford_stream_test,
              "bafford_stream_test_capture": bafford_stream_test_capture,
              "bafford_expanded_test": bafford_expanded_test,
              "bafford_expanded_test_capture": bafford_expanded_test_capture,
              "bafford_district_test": bafford_district_test,
              "bafford_district_test_capture": bafford_district_test_capture,
              "bafford_district_performance_test": bafford_district_performance_test,
              "level_catalog": catalog, "textures": texture_report, "lighting": catalog["lighting"], "size_output": size}
    manifest.write_text(json.dumps(report, indent=2) + "\n")
    attempt_report.update(status="complete", compilation=compilation, artifact_decisions=report["artifact_decisions"],
                          rom_sha256=rom_sha256, manifest=str(manifest))
    object_cache.write_json(attempt / "report.json", attempt_report)
    print(json.dumps({"manifest": str(manifest.relative_to(ROOT)), "rom": report["rom"],
                      "renderer": renderer,
                      "runtime_trace": runtime_trace, "runtime_debug_map": report["runtime_debug_map"],
                      "rom_bytes": report["rom_bytes"], "rom_sha256": report["rom_sha256"],
                      "static_image_bytes": image_bytes, "elapsed_seconds": report["elapsed_seconds"],
                      "start_in_menu": catalog["start_in_menu"],
                      "start_level": catalog["levels"][catalog["initial_level"]]["id"],
                      "start_preset": start_preset or "default",
                      "levels": [{"id": entry["id"], "title": entry["content"]["title"],
                                  "models": entry["content"]["counts"]["models"],
                                  "enemies": entry["content"]["counts"]["enemies"],
                                  "test_starts": len(entry["content"].get("test_starts", []))}
                                 for entry in catalog["levels"]],
                      "resident_geometry_bytes": catalog["resident_geometry_bytes"],
                      "packaged_sprite_bytes": catalog["textures"]["sprite_bytes"],
                      "packaged_lighting_bytes": catalog["lighting"]["bytes"],
                      "maximum_level_sprite_bytes": catalog["textures"]["maximum_level_sprite_bytes"]}, indent=2))
    return rom


def run_tests():
    BUILD.mkdir(exist_ok=True)
    compile_level()
    run([sys.executable, ROOT / "tools/run_tests.py"])
    run_portable_tests()


def run_portable_tests():
    """Run portable C checks independently of Python content regression tests."""
    BUILD.mkdir(exist_ok=True)
    compile_level()
    try:
        from tools.development_environment import require_host_compiler
    except ModuleNotFoundError:
        from development_environment import require_host_compiler
    compiler = require_host_compiler()
    env = dict(os.environ, PATH=str(Path(compiler).parent) + os.pathsep + os.environ.get("PATH", ""))
    for name in ("test_game", "test_first_room", "test_interactions"):
        output = BUILD / (name + ".exe")
        run([compiler, "-std=c17", "-O2", "-Wall", "-Wextra", "-Werror", "-Isrc", "-Ibuild/generated",
             "src/game.c", f"tests/{name}.c", "-lm", "-o", output], env=env)
        run([output], env=env)
    output = BUILD / "test_tick.exe"
    run([compiler, "-std=c17", "-O2", "-Wall", "-Wextra", "-Werror", "-Isrc",
         "src/tick.c", "tests/test_tick.c", "-lm", "-o", output], env=env)
    run([output], env=env)
    output = BUILD / "test_animation.exe"
    run([compiler, "-std=c17", "-O2", "-Wall", "-Wextra", "-Werror", "-Isrc",
         "src/animation.c", "tests/test_animation.c", "-lm", "-o", output], env=env)
    run([output], env=env)
    output = BUILD / "test_profile.exe"
    run([compiler, "-std=c17", "-O2", "-Wall", "-Wextra", "-Werror", "-DDL_PROFILE_TEST", "-Isrc",
         "src/dl_profile.c", "tests/test_profile.c", "-lm", "-o", output], env=env)
    run([output], env=env)

    output = BUILD / "test_scale_bench.exe"
    run([compiler, "-std=c17", "-O2", "-Wall", "-Wextra", "-Werror", "-Isrc",
         "-DDL_SCALE_BENCH", "-DDL_SCALE_BENCH_TEST", "src/game.c", "src/scale_bench.c",
         "tests/test_scale_bench.c", "-lm", "-o", output], env=env)
    result = run([output], env=env, capture=True)
    try:
        from scale_study import parse_microbench
    except ModuleNotFoundError:
        from tools.scale_study import parse_microbench
    parsed = parse_microbench("DL64 scale_boot memory=8388608\n" + result.stdout)
    assert all(case["average_ms"] == 75 for case in parsed["cases"])
    print("Scale benchmark: guard equivalence, immutable inputs, timer wrap and audio subtraction passed.")

    output = BUILD / "test_render_visibility.exe"
    run([compiler, "-std=c17", "-O2", "-Wall", "-Wextra", "-Werror", "-Isrc",
         "tests/test_render_visibility.c", "-lm", "-o", output], env=env)
    run([output], env=env)

    output = BUILD / "test_launch.exe"
    shading_output = BUILD / "test_render_shading.exe"
    run([compiler, "-std=c17", "-O2", "-Wall", "-Wextra", "-Werror", "-Isrc",
         "tests/test_render_shading.c", "-lm", "-o", shading_output], env=env)
    run([shading_output], env=env)

    render_checks = {
        "test_meridian_dust": ["src/meridian_dust.c"],
        "test_render_lighting": ["src/render_lighting.c", "src/render_transform.c", "src/animation.c"],
        "test_render_batches": ["src/render_batches.c"],
        "test_render_transform": ["src/render_transform.c", "src/animation.c"],
        "test_hud_cache": [],
        "test_render_texture_packing": ["src/render_texture_packing.c", "src/render_batches.c"],
        "test_collision_cache": ["src/game.c"],
        "test_lighting_bake": ["src/lighting_bake.c", "src/static_lighting.c", "src/lighting_policy.c", "src/game.c"],
        "test_static_lighting": ["src/static_lighting.c", "src/lighting_policy.c", "src/game.c"],
        "test_lighting_policy": ["src/lighting_policy.c"],
        "test_mission": ["src/mission.c"],
        "test_world_stream": ["src/mission.c", "src/world_stream.c"],
        "test_stream_scene": ["src/mission.c", "src/world_stream.c", "src/stream_scene.c", "src/game.c"],
        "test_stream_coordinator": ["src/mission.c", "src/world_stream.c", "src/stream_scene.c", "src/stream_coordinator.c", "src/game.c"],
        "test_runtime_trace": ["src/runtime_trace.c", "src/mission.c", "src/world_stream.c"],
        "test_runtime_trace_text": ["src/runtime_trace_text.c"],
        "test_runtime_diagnostics": ["src/game.c", "src/mission.c", "src/world_stream.c", "src/stream_scene.c", "src/runtime_diagnostics.c", "src/runtime_diagnostic_fixture.c", "src/runtime_trace.c"],
    }
    for name, sources in render_checks.items():
        render_output = BUILD / (name + ".exe")
        run([compiler, "-std=c17", "-O2", "-Wall", "-Wextra", "-Werror", "-Isrc",
             *(["-DDL_RUNTIME_TRACE=1"] if name == "test_runtime_trace" else []),
             # The blocker fixture requires provenance banks independently of
             # emitting trace records; ordinary builds omit those banks.
             *(["-DDL_RUNTIME_DIAGNOSTICS=1"] if name == "test_runtime_diagnostics" else []),
             *sources, f"tests/{name}.c", "-lm", "-o", render_output], env=env)
        run([render_output], env=env)

    wide_hud = BUILD / "test_hud_cache_512.exe"
    run([compiler, "-std=c17", "-O2", "-Wall", "-Wextra", "-Werror", "-Isrc",
         "-DDL_DISPLAY_WIDTH=512", "tests/test_hud_cache.c", "-lm", "-o", wide_hud], env=env)
    run([wide_hud], env=env)

    # Cross-language package contract: cook the original two-region probe and
    # traverse its chunks through the same bounded C loader as platform builds.
    try:
        from compile_mission import cook_mission
    except ModuleNotFoundError:
        from tools.compile_mission import cook_mission
    probe_manifest = json.loads((ROOT / "content/streaming_probe.mission.json").read_text())
    probe_bytes, _ = cook_mission(probe_manifest, ROOT / "content")
    probe_path = BUILD / "streaming_probe.dlm"
    probe_path.write_bytes(probe_bytes)
    run([BUILD / "test_world_stream.exe", probe_path], env=env)

    run([compiler, "-std=c17", "-O2", "-Wall", "-Wextra", "-Werror", "-Isrc",
         "src/launch.c", "tests/test_launch.c", "-lm", "-o", output], env=env)
    run([output], env=env)


def build_editor(launch, level=None):
    try:
        from .setup_editor import setup
        from .editor_dependencies import editor_environment
    except ImportError:
        from setup_editor import setup
        from editor_dependencies import editor_environment
    setup()
    initial_level = scene_paths(level)[0] if level is not None else None
    run([sys.executable, ROOT / "tools/estimate_audio.py", "--manifest", ROOT / "content/audio_budget.json",
         "--output", BUILD / "generated/audio_memory_report.json"])
    bazel = shutil.which("bazelisk") or shutil.which("bazel")
    if not bazel:
        raise RuntimeError("Bazelisk must be on PATH to build the LightEngine editor.")
    target = "darklantern64_project_editor" if initial_level is None else "darklantern64_scene_editor"
    editor_env = editor_environment(ROOT)
    run([bazel, "build", "--config=dbg", "//:" + target], cwd=ROOT / "editor", env=editor_env)
    exe = ROOT / "editor/bazel-bin" / (target + ".exe")
    if launch:
        # This is the visible, interactive editor requested by the user.
        subprocess.Popen([str(exe), str(ROOT)] + ([str(initial_level)] if initial_level else []), cwd=ROOT, env=editor_env)
    return exe


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sdk", type=Path, default=Path(os.environ.get("N64_INST", "C:/n64-toolchain")))
    parser.add_argument("--run", action="store_true")
    parser.add_argument("--autoplay", action="store_true")
    fixtures = parser.add_mutually_exclusive_group()
    fixtures.add_argument("--lantern-lab", action="store_true", help="Build the standalone two-lamp Tiny3D experiment")
    fixtures.add_argument("--meridian", action="store_true", help="Build the standalone Meridian Chamber with dust")
    parser.add_argument("--hybrid", action=argparse.BooleanOptionalAction,
                        help="Use static packets and the prelit overlay (default for standalone Tiny3D levels and Meridian)")
    parser.add_argument("--display-mode", choices=DISPLAY_MODES,
                        help="Tiny3D gameplay defaults to 512x240-dedither. Bare resolutions omit dedithering. "
                             "Use dedither for 320x240 with AA and dedithering.")
    parser.add_argument("--display-view", type=int, help="Hold one zero-based --capture view with gameplay lighting")
    parser.add_argument("--display-still", action="store_true", help="Wait for a VI screenshot without framebuffer readback")
    parser.add_argument("--hardware-aa", action=argparse.BooleanOptionalAction,
                        help="Override authored RDP coverage and VI antialiasing (always on for Meridian)")
    parser.add_argument("--detail-pages", action=argparse.BooleanOptionalAction,
                        help="Override authored detail choices for all eligible materials")
    parser.add_argument("--moonlab", action="store_true", help="Use with --meridian to compare live window lighting and guard shadows")
    parser.add_argument("--lantern-patches", type=int, choices=(1, 2), default=1,
                        help="Split the Lantern Lab wall across independently fitted palettes")
    parser.add_argument("--input-replay",type=Path,help="Replay native tick commands in a diagnostic ROM")
    parser.add_argument("--debug-overlay", action="store_true", help="Start with the timing overlay visible")
    parser.add_argument("--runtime-trace", action="store_true", help="Opt in to bounded runtime lifecycle tracing and snapshots")
    parser.add_argument("--renderer", choices=("cpu", "t3d"), default="t3d",
                        help="Developer renderer selection; Tiny3D writes separate ROM/build outputs")
    sources = parser.add_mutually_exclusive_group()
    sources.add_argument("--level", type=Path, help="Canonical content JSON (default: content/first_room.json)")
    sources.add_argument("--bundle", type=Path, help="Level catalog JSON; starts in the level menu")
    parser.add_argument("--start-level", help="Bundle level ID to launch directly")
    parser.add_argument("--start-preset", help="Authored test start ID (or default for the normal spawn)")
    parser.add_argument("--menu-test", action="store_true", help="Diagnostic scripted menu and level-switch exercise")
    parser.add_argument("--stream-test", action="store_true", help="Diagnostic input-driven traversal of Streaming Rooms from the menu")
    parser.add_argument("--stream-test-capture", action="store_true", help="Export two diagnostic framebuffers during --stream-test; excludes audio/timing acceptance")
    parser.add_argument("--bafford-stream-test", action="store_true", help="Diagnostic input traversal of the streamed Bafford entry")
    parser.add_argument("--bafford-stream-test-capture", action="store_true", help="Separate Bafford framebuffer-export diagnostic")
    parser.add_argument("--bafford-expanded-test", action="store_true", help="Diagnostic input traversal of the expanded Bafford street")
    parser.add_argument("--bafford-expanded-test-capture", action="store_true", help="Separate expanded Bafford framebuffer-export diagnostic")
    parser.add_argument('--bafford-district-test', action='store_true', help='Diagnostic walking tour of the multi-region Bafford district')
    parser.add_argument('--bafford-district-test-capture', action='store_true', help='Separate Bafford district framebuffer diagnostic')
    parser.add_argument('--bafford-district-performance-test', action='store_true', help='Wall-time district route with exact transition/frame/tick timing')
    parser.add_argument("--capture", action="store_true", help="Diagnostic framebuffer export at authored views")
    parser.add_argument("--scale-bench", action="store_true", help="Diagnostic CPU workload sweeps, without rendering")
    parser.add_argument("--disable-model-cull", action="store_true", help="Disable early bounds rejection for controlled A/B measurements")
    parser.add_argument("--verify-lighting-bake", action="store_true", help="Diagnostic comparison of baked colors with runtime lighting")
    parser.add_argument("--disable-lighting-bake", action="store_true", help="Diagnostic runtime lighting fallback for load comparisons")
    parser.add_argument("--disable-render-diagnostics", action="store_true", help="Suppress renderer policy reporting for controlled overhead measurements")
    parser.add_argument("--clean-build", "--no-object-cache", dest="clean_build", action="store_true",
                        help="Compile every object and relink without removing or updating reusable object cache entries")
    parser.add_argument("--build-tag", help="Compact 1..24 character ASCII output identifier for owned validation variants")
    parser.add_argument("-j", "--jobs", type=int, help="Parallel ROM compiler jobs (default up to 8, use 1 for serial)")
    parser.add_argument("--editor", action="store_true")
    parser.add_argument("--test", action="store_true")
    args = parser.parse_args()
    try:
        if args.editor and args.meridian:
            raise ValueError("--meridian builds a ROM. Open the scene with --editor --level content/meridian.json")
        if args.editor and (args.bundle is not None or args.start_level is not None or args.start_preset is not None or args.menu_test):
            raise ValueError("The editor opens one --level; bundle and test-start options build game ROMs")
        if args.test:
            run_tests()
        if args.editor:
            build_editor(args.run, args.level)
        elif not args.test:
            rom = build_rom(args.sdk.resolve(), args.autoplay, args.debug_overlay, args.level, args.capture,
                            args.scale_bench, args.disable_model_cull, bundle=args.bundle,
                            start_level=args.start_level, start_preset=args.start_preset, menu_test=args.menu_test,
                            renderer=args.renderer, lighting_bake_verify=args.verify_lighting_bake,
                            disable_lighting_bake=args.disable_lighting_bake,input_replay=args.input_replay,stream_test=args.stream_test,
                            stream_test_capture=args.stream_test_capture,
                            bafford_stream_test=args.bafford_stream_test,
                            bafford_stream_test_capture=args.bafford_stream_test_capture,
                            bafford_expanded_test=args.bafford_expanded_test,
                            bafford_expanded_test_capture=args.bafford_expanded_test_capture,
                            bafford_district_test=args.bafford_district_test,
                            bafford_district_test_capture=args.bafford_district_test_capture,
                            bafford_district_performance_test=args.bafford_district_performance_test,
                            runtime_trace=args.runtime_trace, disable_render_diagnostics=args.disable_render_diagnostics,
                            clean_build=args.clean_build, build_tag=args.build_tag, jobs=args.jobs, lantern_lab=args.lantern_lab,
                            lantern_patches=args.lantern_patches, meridian=args.meridian, meridian_moonlab=args.moonlab,
                            meridian_hybrid=args.hybrid if args.meridian else None,
                            scene_hybrid=None if args.meridian else args.hybrid,
                            hardware_aa=args.hardware_aa, scene_detail=args.detail_pages,
                            display_mode=args.display_mode, display_view=args.display_view, display_still=args.display_still)
            if args.run:
                ares = os.environ.get("ARES_EXE", str(Path(os.environ.get("LOCALAPPDATA", "")) / "ares/ares.exe"))
                if not Path(ares).is_file():
                    raise RuntimeError("Ares not found; set ARES_EXE to its executable.")
                from prepare_ares import prepare_settings
                settings = ROOT / ".dev/ares/settings-8mb.bml"
                if not settings.is_file():
                    settings = prepare_settings(memory=8)
                # Retain hand-tuned controller mappings. Give every launch its
                # own log so two sessions cannot interleave profiler windows.
                session = ROOT / ".dev/ares/sessions" / uuid.uuid4().hex
                session.mkdir(parents=True)
                log = session / "manual-session.log"
                with log.open("w") as output, (session / "stderr.log").open("w") as errors:
                    process = subprocess.Popen([ares, "--settings-file", str(settings), "--no-file-prompt", str(rom)],
                                               cwd=ROOT, stdout=output, stderr=errors)
                session_info = {"log": str(log), "pid": process.pid, "rom": str(rom),
                                "rom_sha256": hashlib.sha256(rom.read_bytes()).hexdigest(),
                                "started_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
                latest = ROOT / ".dev/ares/latest-session.json"
                temp = latest.with_suffix(".json.tmp")
                temp.write_text(json.dumps(session_info, indent=2) + "\n", encoding="utf-8")
                os.replace(temp, latest)
                print(f"Game log: {log}")
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as error:
        print(f"Build failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
