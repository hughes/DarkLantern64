"""Measure an ordinary resident level in Ares at its authored test starts."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import re
import sys
import tempfile
import uuid

if __package__:
    from . import build, compare_renderers, object_cache, prepare_ares, profile_report, smoke_ares
else:
    import build, compare_renderers, object_cache, prepare_ares, profile_report, smoke_ares


ROOT = build.ROOT
WARMUP = 2


def starts(document, preset=None):
    if document.get("authoring_profile"):
        raise ValueError("Choose a resident level. Streaming missions need a traversal benchmark.")
    names = ["default", *(start["id"] for start in document.get("test_starts", []))]
    if preset is not None and preset not in names:
        raise ValueError("Unknown test start " + preset)
    return [preset] if preset is not None else names


def runtime_inputs(manifest):
    """Keep the project's compiled runtime and build sources portable for editor rechecks."""
    dependencies = []
    for row in manifest["input_hashes"]:
        path = Path(row["path"])
        if not path.is_relative_to(ROOT):
            continue
        name = path.relative_to(ROOT)
        if name.parts[0] in ("src", "tools", "dependencies.json") and name.parts[:3] != ("tools", "tiny3d", "prelit"):
            dependencies.append(dict(uri="code:" + name.as_posix(), sha256=row["sha256"]))
    return dependencies


def summarize(raw, path, level_id, preset, windows):
    """Reject partial timing and keep missed work budgets distinct from missed refreshes."""
    profile = profile_report.make_report(raw, path, target_fps=60, skip_windows=WARMUP, max_windows=windows)
    text = raw.decode("utf-8", errors="replace")
    seen = re.findall(r"^DL64 level_start id=(\S+) preset=(\S+)", text, re.MULTILINE)
    if seen != [(level_id, preset)]:
        raise ValueError(f"Expected one start at {level_id}/{preset}, found {seen}")
    if (profile["selected_window_ids"] != list(range(WARMUP + 1, WARMUP + windows + 1))
            or not profile["exact_frame_samples_available"] or not profile["audio_calls"]
            or profile["debug_states"] != [0] or not profile["slots"]["gameplay"]["total_ticks"]
            or any(token in text for token in ("DL64 capture_", "DL64 replay_", "RSP CRASH |"))):
        raise ValueError("Incomplete or non-gameplay sample")
    video = profile.get("video", {})
    rate = video.get("native_refresh_hz", 0)
    if (not video.get("tracked") or not 59 <= rate <= 61 or video["max_interval_ms"] > 1500 / rate
            or abs(video["presents"] - profile["frames"]) > 3):
        raise ValueError("Missing or unreliable NTSC refresh observations")
    terminal = re.search(r"\b(caught|complete)=1\b", text)
    music = re.findall(r"^DL64 music cue=.*?\bunderruns=(\d+)", text, re.MULTILINE)
    work = profile["distributions"]["work"]
    slots = {key: row["average_ms"] for key, row in profile["slots"].items() if key != "display_wait"}
    return dict(start=preset, frames=profile["frames"], work=work, video=video, slots_ms=slots,
                workload=profile["workload"], music_underruns=max(map(int, music), default=None),
                terminal=terminal.group(1) if terminal else None,
                log_sha256=profile["source_log_sha256"]), profile


def finish(rows):
    # A stationary player may be spotted. An end screen is never representative.
    live = [row for row in rows if not row["terminal"]]
    if not live:
        return dict(worst_start=None, all_refreshes_presented=False, within_budget=False)
    worst = max(live, key=lambda r: (r["video"]["repeats"] / r["video"]["vis"],
                                    r["work"]["p95_ms"], r["work"]["max_ms"]))
    presented = len(live) == len(rows) and all(
        r["video"]["repeats"] == 0 and r["video"]["max_gap_vis"] == 1 for r in live)
    return dict(worst_start=worst["start"], all_refreshes_presented=presented,
                within_budget=presented and all(r["work"]["over_budget_frames"] == 0 for r in live))


def measure(args, output):
    level = args.level.resolve()
    if level.parent != ROOT / "content" or level.suffix != ".json":
        raise ValueError("Select a saved level directly under content/")
    source = level.read_bytes()
    source_hash = hashlib.sha256(source).hexdigest()
    if args.expected_source and source_hash != args.expected_source:
        raise ValueError("Level changed on disk before the benchmark")
    selected = starts(json.loads(source), args.preset)
    output.mkdir(parents=True, exist_ok=False)
    progress = output / "report.json"
    results = dict(schema_version=1, level=level.name, source_sha256=source_hash,
                   starts=selected, warmup=WARMUP, windows=args.windows, runs=[],
                   scope="Stationary test starts, live guest simulation. Ares NTSC, 8 MiB. "
                         "Work excludes display wait. No console or moving-route timing is implied.")

    def publish(phase):
        results["phase"] = phase
        object_cache.write_json(progress, results)
        print(phase, flush=True)

    try:
        publish("Preparing Ares")
        settings = args.settings or ROOT / ".dev/ares/settings-8mb.bml"
        if not args.settings and not settings.is_file():
            settings = args.ares.parent / "settings.bml"
        if not args.ares.is_file() or not settings.is_file():
            raise ValueError("Ares or its settings are missing. Run python tools/prepare_ares.py first.")
        lines = settings.read_text(encoding="utf-8-sig").splitlines()
        for driver in ("Video/Driver", "Audio/Driver"):
            prepare_ares.set_value(lines, driver, "None")
        results["ares_sha256"] = object_cache.digest(args.ares)
        with tempfile.TemporaryDirectory(dir=output) as temp:
            private = Path(temp) / "settings.bml"
            private.write_text("\n".join(lines) + "\n", encoding="utf-8")
            results["settings_sha256"] = object_cache.digest(private)
            for index, preset in enumerate(selected, 1):
                label = f"{index} / {len(selected)}   {preset}"
                publish(f"Building   {label}")
                # Stable short tags preserve the object cache across editor iterations.
                tag = "bench-" + hashlib.sha256((level.name + "/" + preset).encode()).hexdigest()[:12]
                options = dict(level=level, renderer="t3d", build_tag=tag, start_preset=None if preset == "default" else preset,
                               meridian=level == ROOT / "content/meridian.json")
                rom = build.build_rom(args.sdk.resolve(), **options)
                meta = ROOT / "build" / rom.stem / "build.json"
                raw = meta.read_bytes()
                manifest = json.loads(raw)
                project = compare_renderers.verify_build(rom, manifest, options)
                entry, = manifest["level_catalog"]["levels"]
                content = entry["content"]
                if (object_cache.digest(level) != source_hash or manifest["source_sha256"] != content["source_sha256"]
                        or project != results.setdefault("project_sha256", project)
                        or content["source_sha256"] != results.setdefault("content_sha256", content["source_sha256"])):
                    raise ValueError("Build inputs changed between samples. Run again on the same source.")
                results["dependencies"] = content["dependencies"]
                results["runtime_inputs"] = runtime_inputs(manifest)
                results["renderer"] = {k: manifest[k] for k in
                    ("scene_hybrid", "meridian_hybrid", "hardware_aa", "scene_detail", "scene_projectors", "scene_metals",
                     "display_mode", "display_width", "display_height", "display_bpp", "display_dedither")}
                (output / f"{index}.build.json").write_bytes(raw)
                publish(f"Measuring   {label}")
                run = smoke_ares.exercise(args.ares, private, rom, tag,
                        f"DL64 profile_end window={WARMUP + args.windows}", args.timeout, manifest["rom_sha256"],
                        provenance=dict(build_id=manifest["signature"], source_sha256=content["source_sha256"]))
                object_cache.assert_unchanged(manifest["input_hashes"])
                if (not run["passed"] or not run["cleanup_complete"] or raw != meta.read_bytes()
                        or object_cache.digest(level) != source_hash
                        or object_cache.digest(ROOT / run["tested_rom"]) != manifest["rom_sha256"]
                        or run["settings_source_sha256"] != results["settings_sha256"]
                        or object_cache.digest(args.ares) != results["ares_sha256"]):
                    raise ValueError("ROM, manifest or emulator changed during measurement")
                log = ROOT / run["log"]
                row, profile = summarize(log.read_bytes(), log, entry["id"], preset, args.windows)
                row.update(build_id=manifest["signature"], rom_sha256=manifest["rom_sha256"],
                           manifest_sha256=hashlib.sha256(raw).hexdigest(), log=run["log"],
                           heap_peak_bytes=run.get("peak_sampled_heap_bytes"))
                object_cache.write_json(output / f"{index}.timing.json", dict(profile=profile, run=run))
                results["runs"].append(row)
        results.update(finish(results["runs"]))
        publish("Complete")
    except Exception as error:
        results["error"] = str(error)
        publish("Failed")
        raise
    return results


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--level", type=Path, required=True)
    parser.add_argument("--preset", help="One test start, including default. Omit to measure every start.")
    parser.add_argument("--windows", type=int, default=6, help="One-second measurement windows after warmup")
    parser.add_argument("--timeout", type=float, default=300, help="Ares timeout per test start in seconds")
    parser.add_argument("--output", type=Path, help="New directory for manifests, measurements and report.json")
    parser.add_argument("--expected-source", help="Expected SHA-256 of the saved level")
    parser.add_argument("--settings", type=Path)
    parser.add_argument("--sdk", type=Path, default=Path(os.environ.get("N64_INST", "C:/n64-toolchain")))
    parser.add_argument("--ares", type=Path, default=Path(os.environ.get("ARES_EXE", str(
        Path(os.environ.get("LOCALAPPDATA", "")) / "ares/ares.exe"))))
    args = parser.parse_args(argv)
    if not 1 <= args.windows <= 120 or not math.isfinite(args.timeout) or args.timeout <= 0:
        parser.error("Choose 1 to 120 windows and a positive timeout")
    output = args.output or ROOT / "build/level-benchmarks" / uuid.uuid4().hex
    print(output / "report.json", flush=True)
    try:
        result = measure(args, output)
    except Exception as error:
        print(str(error), file=sys.stderr)
        return 1
    for row in result["runs"]:
        print(f"{row['start']:<20} {row['video']['presented_fps']:.2f} fps   "
              f"p95 work {row['work']['p95_ms']:.2f} ms   {row['video']['repeats']} repeats   "
              f"{row['terminal'] or 'live'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
