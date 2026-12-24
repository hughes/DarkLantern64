"""Measure a complete Wick Lane loop in a fixed-tick diagnostic ROM after a normal build."""

import json
import math
import os
import tempfile
from bisect import bisect_left, bisect_right
from itertools import accumulate, pairwise
from pathlib import Path

if __package__:
    from . import (
        build,
        compare_renderers,
        object_cache,
        prepare_ares,
        profile_report,
        smoke_ares,
    )
else:
    import compare_renderers
    import object_cache
    import prepare_ares
    import profile_report
    import smoke_ares

    import build


LEVEL = build.ROOT / "content/wick_lane.json"
OUTPUT = build.BUILD / "wick-walk"
WARMUP, TAIL = 150, 72
# World X, Z and heading *after* turning at each corner. Spawn faces north.
LOOP = [(0, 12.6, 180), (0, -11, 90), (10.25, -11, 0), (10.25, 6, -90), (0, 6, 0), (0, 12.6, 180)]


def route():
    inputs = [{}] * WARMUP
    corners = [WARMUP]
    for (x, z, yaw), (nx, nz, heading) in pairwise(LOOP):
        # Match game.c's 2.1 m/s walk and 2.3 rad/s turn without teleporting.
        distance = math.hypot(nx - x, nz - z) * 60 / 2.1
        turn = math.radians(yaw - heading) * 60 / 2.3
        steps, spins = math.ceil(distance), math.ceil(abs(turn))
        inputs += [{"forward": distance / steps}] * steps
        inputs += [{"turn": turn / spins}] * spins
        corners.append(len(inputs))
    return inputs + [{}] * TAIL, corners


def objective():
    """Continue from spawn after the timing interval. Face north throughout."""

    def walk(axis, metres):
        duration = metres * 60 / 2.1
        steps = math.ceil(abs(duration))
        return [{axis: duration / steps}] * steps

    switch = walk("forward", 24.85) + walk("strafe", 4.45) + [{"use": True}]
    vault = walk("strafe", 5.8) + walk("forward", -18.25) + walk("strafe", 2.9)
    return switch + vault + [{"use": True}]


def measure(log, fingerprint, corners):
    raw = log.read_bytes()
    text = raw.decode(errors="replace")
    states = [
        json.loads(line.removeprefix("DL64 replay_tick "))
        for line in text.splitlines()
        if line.startswith("DL64 replay_tick ")
    ]
    if (
        text.count("DL64 level_start ") != 1
        or "DL64 level_start id=wick_lane preset=default " not in text
        or f"fingerprint={fingerprint} stream_boundary=frame" not in text
        or len(states) != corners[-1] + TAIL + len(objective())
    ):
        raise ValueError("Incomplete replay or wrong level, start or fingerprint")
    for i, state in enumerate(states, 1):
        if (
            state["tick"] != i
            or state["caught"]
            or bool(state["complete"]) != (i == len(states))
            or not state["grounded"]
        ):
            raise ValueError(f"Interrupted walk at tick {i}")
    opened = next((s for s in states if s["door_open"]), None)
    if (
        not opened
        or math.dist(opened["player"], (4.45, 0, -12.25)) > 0.05
        or math.dist(states[-1]["player"], (13.15, 0, 6)) > 0.05
    ):
        raise ValueError("Expected the silver switch to open the gate and the relic to finish the run")
    for tick, (x, z, yaw) in zip(corners, LOOP, strict=True):
        state = states[tick - 1]
        if not (
            math.dist(state["player"], (x, 0, z)) < 0.05
            and abs(math.remainder(state["yaw"] - math.radians(yaw), math.tau)) < 0.005
        ):
            raise ValueError(f"Missed corner at tick {tick}, got {state['player']} yaw {state['yaw']}")

    # Replay advances one tick per rendered frame. Include every complete
    # profiler window overlapping motion, even if it contains a few idle ticks.
    windows, _ = profile_report.parse_windows(text)
    ends = list(accumulate(w["frames"] for w in windows))
    first, last = bisect_right(ends, WARMUP), bisect_left(ends, corners[-1])
    if first < 2 or last >= len(ends) or ends[last] > corners[-1] + TAIL:
        raise ValueError("Profiling windows do not span the full loop")
    p = profile_report.make_report(raw, log, target_fps=60, skip_windows=first, max_windows=last - first + 1)
    video = p["video"]
    if (
        not video["tracked"]
        or not 59 <= video["native_refresh_hz"] <= 61
        or video["max_interval_ms"] > 1500 / video["native_refresh_hz"]
        or abs(video["presents"] - p["frames"]) > 3
        or not p["exact_frame_samples_available"]
        or not p["audio_calls"]
        or p["debug_states"] != [0]
    ):
        raise ValueError("Missing or unreliable NTSC replay measurements")
    worst = min(
        w["video"]["presents"] * w["ticks_per_second"] / w["video"]["ticks"]
        for w in windows[first : last + 1]
    )
    return {
        "scope": "Ares NTSC 8 MiB diagnostic replay, one simulation tick per frame with tick logging. "
        "Whole windows overlapping movement. Work excludes display wait.",
        "corners": LOOP,
        "corner_ticks": corners,
        "measured_ticks": [ends[first - 1] + 1, ends[last]],
        "windows": [first + 1, last + 1],
        "frames": p["frames"],
        "audio_calls": p["audio_calls"],
        "after_measurement": {"switch_tick": opened["tick"], "relic_tick": len(states)},
        "lowest_window_fps": worst,
        "submitted_triangles_max": p["workload"]["triangles_max"],
        "video": video,
        "work": p["distributions"]["work"],
        "log_sha256": p["source_log_sha256"],
    }


def main():
    OUTPUT.mkdir(parents=True, exist_ok=True)
    package = build.scene_paths(LEVEL)[1] / "generated/play.json"
    fingerprint = json.loads(package.read_bytes())["fingerprint"]
    inputs, corners = route()
    inputs.extend(objective())
    replay = OUTPUT / "input.json"
    object_cache.write_json(
        replay,
        {
            "format": "darklantern-replay",
            "version": 1,
            "tick_rate": 60,
            "fingerprint": fingerprint,
            "start_preset": "default",
            "inputs": inputs,
        },
    )
    sdk = Path(os.environ.get("N64_INST", "C:/n64-toolchain"))
    exe = Path(os.environ.get("ARES_EXE", str(Path(os.environ.get("LOCALAPPDATA", "")) / "ares/ares.exe")))
    rom = build.build_rom(sdk.resolve(), level=LEVEL, input_replay=replay, build_tag="wick-walk")
    meta = build.BUILD / rom.stem / "build.json"
    manifest = json.loads(meta.read_bytes())
    expected = {
        "level": LEVEL,
        "start_preset": "default",
        "renderer": "t3d",
        "scene_hybrid": True,
        "display_mode": "512x240-dedither",
        "display_bpp": 16,
        "hardware_aa": True,
        "capture": False,
        "display_width": 512,
        "display_height": 240,
        "display_dedither": True,
    }
    project = compare_renderers.verify_build(rom, manifest, expected)
    digest = object_cache.digest
    emulator = digest(exe)
    lines = (build.ROOT / ".dev/ares/settings-8mb.bml").read_text(encoding="utf-8-sig").splitlines()
    with tempfile.TemporaryDirectory(dir=OUTPUT) as folder:
        settings = Path(folder) / "settings.bml"
        for driver in ("Video/Driver", "Audio/Driver"):
            prepare_ares.set_value(lines, driver, "None")
        settings.write_text("\n".join(lines) + "\n", encoding="utf-8")
        provenance = {"build_id": manifest["signature"], "source_sha256": manifest["source_sha256"]}
        run = smoke_ares.exercise(
            exe,
            settings,
            rom,
            "wick-walk",
            f"DL64 input_replay_done ticks={len(inputs)}",
            300,
            manifest["rom_sha256"],
            provenance=provenance,
        )
        print(run["log"], flush=True)
        if (
            not run["passed"]
            or not run["cleanup_complete"]
            or run["settings_source_sha256"] != digest(settings)
            or digest(exe) != emulator
            or json.loads(meta.read_bytes()) != manifest
        ):
            raise ValueError("Incomplete run or changed ROM build or emulator")
    object_cache.assert_unchanged(manifest["input_hashes"])
    report = measure(build.ROOT / run["log"], fingerprint, corners)
    report.update(
        source_sha256=digest(LEVEL),
        content_sha256=manifest["source_sha256"],
        project_sha256=project,
        replay_sha256=digest(replay),
        rom_sha256=manifest["rom_sha256"],
        build_id=manifest["signature"],
        ares_sha256=emulator,
        settings_sha256=run["settings_source_sha256"],
        renderer={key: manifest[key] for key in expected if key != "level"},
    )
    object_cache.write_json(OUTPUT / "report.json", report)
    print(OUTPUT / "report.json", json.dumps(report, indent=2), sep="\n")


if __name__ == "__main__":
    main()
