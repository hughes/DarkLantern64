"""Benchmark selected Tiny3D scenes with matched, serialized Ares runs."""
from __future__ import annotations

import argparse
import hashlib
from itertools import combinations
import json
import math
import os
from pathlib import Path
import re
import sys
import tempfile
import uuid

if __package__:
    from . import build, capture_ares, object_cache, prepare_ares, profile_report, smoke_ares
    from . import verify_bafford_district as district, verify_bafford_district_performance as performance
else:
    import build, capture_ares, object_cache, prepare_ares, profile_report, smoke_ares
    import verify_bafford_district as district, verify_bafford_district_performance as performance


ROOT = build.ROOT
SCENES = {
    "court": ("sponza_courtyard", "courtyard"),
    "upper": ("sponza_courtyard", "upper-gallery"),
    "entry": ("thief_bafford_entry", None),
    "moon": ("moonlit_courtyard", None),
    "guards": ("animation_workshop", "two-guards"),
    "room": ("first_room", None),
    "patrol": ("enemy_patrols", None),
    "lab": ("lantern_lab", "wide"),
}
VARIANTS = {
    "stock":  dict(scene_hybrid=False, hardware_aa=False, scene_detail=False),
    "hybrid": dict(scene_hybrid=True,  hardware_aa=False, scene_detail=False),
    "aa":     dict(scene_hybrid=False, hardware_aa=True,  scene_detail=False),
    "both":   dict(scene_hybrid=True,  hardware_aa=True,  scene_detail=False),
    "detail": dict(scene_hybrid=True,  hardware_aa=False, scene_detail=True),
    "full":   dict(scene_hybrid=True,  hardware_aa=True,  scene_detail=True),
}


def plan(scene, variant, capture):
    name = scene + ("-cap" if capture else "")
    options = dict(renderer="t3d", build_tag=f"s-{variant}-{name}", **VARIANTS[variant])
    if scene == "district":
        options.update(bundle=ROOT / "content/level_bundle.json", bafford_district_test=True,
                       bafford_district_test_capture=capture, bafford_district_performance_test=not capture)
        return name, options, district.COMPLETE, 3, None
    level, preset = SCENES[scene]
    options.update(level=ROOT / "content" / (level + ".json"), start_preset=None if capture else preset,
                   capture=capture, lantern_lab=scene == "lab")
    if capture:
        views = len(json.loads(options["level"].read_bytes())["views"])
        return name, options, f"DL64 capture_complete views={views}", views, None
    warmup, count = (3, 30) if scene in ("court", "upper") else (2, 8)
    return name, options, f"DL64 profile_end window={warmup+count}", None, (warmup, count)


def verify_build(rom, manifest, options):
    for key, value in options.items():
        expected = str(value.relative_to(ROOT)) if isinstance(value, Path) else value
        if manifest[key] != expected:
            raise ValueError(f"Wrong {key} for {rom.name}")
    if ROOT / manifest["rom"] != rom or object_cache.digest(rom) != manifest["rom_sha256"]:
        raise ValueError(f"ROM differs from the build report for {rom.name}")
    raw = Path(manifest["input_manifest"]).read_bytes()
    if hashlib.sha256(raw).hexdigest() != manifest["input_manifest_sha256"]:
        raise ValueError("Changed build input manifest")
    rows = manifest["input_hashes"]
    inputs = json.loads(raw)
    if inputs["recipe_signature"] != manifest["signature"] or inputs["inputs"] != rows:
        raise ValueError("Build input manifest does not match the ROM recipe")
    object_cache.assert_unchanged(rows)
    # Generated outputs, the embedded build ID and the prelit overlay differ by design.
    project, sdk = {}, Path(manifest["sdk"])
    for row in rows:
        path = Path(row["path"])
        if path.is_relative_to(sdk):
            project["sdk/" + path.relative_to(sdk).as_posix()] = row["sha256"]
        if path.is_relative_to(ROOT):
            relative = path.relative_to(ROOT)
            if (relative.parts[0] in ("src", "content", "tools", "dependencies.json")
                    and relative.parts[:3] != ("tools", "tiny3d", "prelit")):
                project[relative.as_posix()] = row["sha256"]
    source = options.get("level") or options["bundle"]
    if source.relative_to(ROOT).as_posix() not in project:
        raise ValueError("Scene missing from build inputs")
    return hashlib.sha256(object_cache.canonical(project)).hexdigest()


def measure(args, scene, variant, capture, output, settings):
    name, options, end, views, windows = plan(scene, variant, capture)
    print(f"BEGIN {variant} {name}", flush=True)
    cfg_hash, exe_hash = object_cache.digest(settings), object_cache.digest(args.ares)
    rom = build.build_rom(args.sdk, **options)
    meta = ROOT / "build" / rom.stem / "build.json"
    raw = meta.read_bytes()
    manifest = json.loads(raw)
    project = verify_build(rom, manifest, options)
    (output / f"{name}.build.json").write_bytes(raw)
    # exercise owns the emulator lease, input isolation and private ROM snapshot.
    run = smoke_ares.exercise(args.ares, settings, rom, options["build_tag"], end, args.timeout,
                              manifest["rom_sha256"], provenance={"build_id": manifest["signature"],
                                                                 "source_sha256": manifest["source_sha256"]})
    object_cache.assert_unchanged(manifest["input_hashes"])
    if (not run["passed"] or run["settings_source_sha256"] != cfg_hash or object_cache.digest(args.ares) != exe_hash
            or object_cache.digest(ROOT / run["tested_rom"]) != manifest["rom_sha256"] or meta.read_bytes() != raw):
        raise ValueError(f"Changed or mismatched Ares evidence for {name}")
    log = ROOT / run["log"]
    data = log.read_bytes()
    text = data.decode(errors="replace")
    messages = [line for line in text.splitlines() if line.startswith((
        "DL64 hybrid_", "DL64 detail_", "DL64 scene_detail", "DL64 scene_work", "DL64 scene_load", "DL64 level_start"))]
    if any(line.startswith("DL64 hybrid_ready ") for line in messages) != options["scene_hybrid"]:
        raise ValueError(f"Unexpected runtime hybrid packet setup for {name}")
    if any(re.search(r"\berrors=[1-9]", line) for line in messages if line.startswith("DL64 scene_detail ")):
        raise ValueError(f"Detail page errors in {log}")
    result = dict(name=name, variant=variant, rom=manifest["rom_sha256"], source=manifest["source_sha256"],
                  project=project, sdk=manifest["renderer_dependency"]["library_sha256"], settings=cfg_hash,
                  ares=exe_hash, build=manifest["signature"], manifest=hashlib.sha256(raw).hexdigest(),
                  log=hashlib.sha256(data).hexdigest(), run=run, bytes=manifest["static_image_bytes"],
                  instrumentation=messages)
    if scene == "district":
        levels = manifest["level_catalog"]["levels"]
        content = next(entry["content"] for entry in levels if entry["id"] == "bafford-district")
        result["functional"] = district.decode_log(text, content, capture=capture, wall_time=not capture,
                                                    require_audio_continuity=capture)
        if not capture:
            result["performance"] = performance.decode_performance(
                text, functional=result["functional"], allow_incomplete=True)
    else:
        expected = f"DL64 level_start id={options['level'].stem} preset={options['start_preset'] or 'default'} "
        if not any(line.startswith(expected) for line in messages):
            raise ValueError(f"Expected scene and preset missing from {log}")
    if capture:
        frames = capture_ares.decode_captures(text, views, (320, 240))
        result.update(rgb={}, viewport={})
        for index, (width, _, pixels) in frames.items():
            result["rgb"][index] = hashlib.sha256(pixels).hexdigest()
            result["viewport"][index] = hashlib.sha256(pixels[27*width*3:192*width*3]).hexdigest()
            (output / f"{name}-{index}.rgb").write_bytes(pixels)
    elif windows:
        warmup, count = windows
        profile = profile_report.make_report(data, log, target_fps=60, skip_windows=warmup, max_windows=count)
        if not (profile["exact_frame_samples_available"] and profile["video"]["tracked"]
                and profile["audio_calls"] > 0 and profile["complete_windows"] == count):
            raise ValueError(f"Incomplete timing, audio or VI samples in {log}")
        result.update(profile=profile, terminal=bool(re.search(r"\b(?:caught|complete)=1\b", text)))
    object_cache.write_json(output / f"{name}.json", result)
    return result


def summarize(result):
    if "rgb" in result:
        return dict(views=len(result["rgb"]))
    if "performance" in result:
        report = result["performance"]
        return dict(accepted=report["accepted"], failures=report["failures"], frames=report.get("frame_count"),
                    timings=report.get("frames"))
    profile = result["profile"]
    return dict(frames=profile["frames"], presented_fps=profile["video"]["presented_fps"],
                work_ms=profile["distributions"]["work"]["average_ms"], repeats=profile["video"]["repeats"],
                terminal=result["terminal"])


def compare(left, right):
    for key in ("name", "source", "project", "ares", "settings"):
        if left[key] != right[key]:
            raise ValueError(f"Unmatched {key} between {left['variant']} and {right['variant']}")
    a, b = VARIANTS[left["variant"]], VARIANTS[right["variant"]]
    parity = all(a[key] == b[key] for key in ("hardware_aa", "scene_detail"))
    row = dict(name=left["name"], variants=[left["variant"], right["variant"]],
               comparison="equivalent" if parity else "optional visual change")
    if "rgb" in left:
        if left["rgb"].keys() != right["rgb"].keys():
            raise ValueError("Unmatched capture view IDs")
        for field in ("rgb", "viewport"):
            row[field + "_changed_views"] = [i for i, digest in left[field].items() if right[field][i] != digest]
        row["passed"] = not parity or not row["rgb_changed_views"]
    elif "profile" in left:
        for key in ("selected_window_ids", "ticks_per_second"):
            if left["profile"][key] != right["profile"][key]:
                raise ValueError(f"Unmatched timing {key}")
        a, b = summarize(left), summarize(right)
        row["right_minus_left"] = {key: b[key]-a[key] for key in ("presented_fps", "work_ms")}
    return row


def run_case(args, scene, capture, settings, path, report):
    results = []
    for variant in args.variants:
        key = f"{variant}/{scene}" + ("-cap" if capture else "")
        directory = path.parent / variant
        directory.mkdir(exist_ok=True)
        try:
            result = measure(args, scene, variant, capture, directory, settings)
            summary = summarize(result)
            report["runs"][key] = summary
            print(key, json.dumps(summary), flush=True)
            if summary.get("accepted") is False:
                report["failures"].append(f"{key}: district performance rejected")
            results.append(result)
        except Exception as error:
            report["failures"].append(f"{key}: {error}")
        object_cache.write_json(path, report)
    for left, right in combinations(results, 2):
        comparison = compare(left, right)
        report["comparisons"].append(comparison)
        if comparison.get("passed") is False:
            report["failures"].append(f"{left['name']}: RGB mismatch {comparison['variants']}")


def run(args, output):
    output.mkdir(parents=True, exist_ok=False)
    path = output / "report.json"
    print(path, flush=True)
    report = dict(passed=False, platform="Ares emulator", variants={v: VARIANTS[v] for v in args.variants},
                  capture="320x240 RGB before VI filtering. Viewport rows 27 through 191. Capture timing excluded.",
                  runs={}, comparisons=[], failures=[])
    try:
        lines = args.settings.read_text(encoding="utf-8-sig").splitlines()
        for driver in ("Video/Driver", "Audio/Driver"):
            prepare_ares.set_value(lines, driver, "None")
        with tempfile.TemporaryDirectory(dir=output) as temp:
            settings = Path(temp) / "settings.bml"
            settings.write_text("\n".join(lines) + "\n", encoding="utf-8")
            for scene in args.scenes:
                for capture in args.modes:
                    if capture and scene == "upper" and "court" in args.scenes:
                        report["capture_aliases"] = {"upper-cap": "court-cap"}
                        continue
                    run_case(args, scene, capture, settings, path, report)
        report["passed"] = not report["failures"]
    except Exception as error:
        report["failures"].append(str(error))
    finally:
        object_cache.write_json(path, report)
    for failure in report["failures"]:
        print(failure, file=sys.stderr)
    return report["passed"]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, epilog=(
        "Stock/hybrid and aa/both require identical capture RGB. AA and detail changes are visual comparisons. "
        "Timing uses the selected preset. Captures cover all authored views, so court and upper share a capture."))
    parser.add_argument("scenes", nargs="+", choices=(*SCENES, "district"))
    parser.add_argument("--variants", nargs="+", choices=VARIANTS, default=["stock", "hybrid"],
                        help="stock, hybrid, aa (stock + AA), both (hybrid + AA), detail (hybrid + pages), "
                             "full (hybrid + pages + AA). Default is stock hybrid.")
    parser.add_argument("--sdk", type=Path, default=Path(os.environ.get("N64_INST", "C:/n64-toolchain")))
    parser.add_argument("--ares", type=Path, default=Path(os.environ.get("ARES_EXE", str(
        Path(os.environ.get("LOCALAPPDATA", "")) / "ares/ares.exe"))))
    parser.add_argument("--settings", type=Path, help="Ares profile to copy. Defaults to .dev/ares/settings-8mb.bml "
                        "or settings.bml beside the executable.")
    parser.add_argument("--timeout", type=float, default=600, help="Ares timeout in seconds per run")
    parser.add_argument("--output", type=Path, help="New output directory. Defaults to build/scene-study/<unique ID>")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--timing-only", action="store_true")
    modes.add_argument("--capture-only", action="store_true")
    args = parser.parse_args(argv)
    if not math.isfinite(args.timeout) or args.timeout <= 0:
        parser.error("timeout must be finite and positive")
    if "lab" in args.scenes and any(VARIANTS[v]["scene_detail"] for v in args.variants):
        parser.error("Lantern Lab owns its texture bindings. Omit detail and full.")
    args.scenes = list(dict.fromkeys(args.scenes))
    args.variants = list(dict.fromkeys(args.variants))
    args.modes = [False] if args.timing_only else [True] if args.capture_only else [False, True]
    args.sdk, args.ares = args.sdk.resolve(), args.ares.resolve()
    if args.settings is None:
        args.settings = ROOT / ".dev/ares/settings-8mb.bml"
        if not args.settings.is_file():
            args.settings = args.ares.parent / "settings.bml"
    output = args.output or ROOT / "build/scene-study" / uuid.uuid4().hex[:12]
    if output.exists():
        parser.error("Choose a new output directory to preserve previous evidence")
    return 0 if run(args, output.resolve()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
