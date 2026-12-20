"""Compare dust or lamp changes in two matched Meridian Ares phases."""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import tempfile

if __package__:
    from . import build, meridian_shadow_atlas, object_cache, prepare_ares, profile_report, smoke_ares
else:
    import build, meridian_shadow_atlas, object_cache, prepare_ares, profile_report, smoke_ares


ROOT = build.ROOT
LEVEL = Path("content/meridian.json")
END = "DL64 meridian_sweep_complete"
WARMUP, FRAMES = 60, 120
RATE, FPS = 46_875_000, 30


MOON_MODES=("off","glass","limbs","i4","ci8","soft")
GAME_ROUTES=("stairs","archive","plinth","gate")


def analyze(log, lamps=False,bloom=False,brass=False,moonlab=False, *, fixed_ticks=False, routes=False, one_tick=False):
    """Match each phase marker to its own complete, contiguous profile windows."""
    raw = log.read_bytes()
    lines = raw.decode("utf-8", errors="replace").splitlines()
    if lines.count(END) != 1:
        raise ValueError("Missing or repeated Meridian completion marker")
    measured = raw.partition(END.encode())[0]
    windows, partial = profile_report.parse_windows(measured.decode("utf-8", errors="replace"))
    if partial or any(w["ticks_per_second"] != RATE or w["debug"] for w in windows):
        raise ValueError("Expected complete Meridian profiles without an overlay")

    # The profiler also closes windows on each elapsed second, so the number
    # of windows in a phase varies with the actual guest frame rate.
    markers = []
    count = 0
    for line in lines:
        if line.startswith("DL64 profile_end "):
            count += 1
        elif line.startswith("DL64 meridian_phase"):
            markers.append((line, count))
        elif line == END:
            break
    names = GAME_ROUTES if routes else MOON_MODES if moonlab else ("off","on")
    scale = 2 if one_tick else 1
    sample_count, fps = FRAMES*scale, FPS*scale
    warmup = 15 if moonlab else WARMUP*scale
    if len(markers) != 2*len(names) or markers[-1][1] != len(windows):
        raise ValueError("Expected complete Meridian warmup and measurement pairs")
    modes = {}
    start = 0
    for i, (marker, stop) in enumerate(markers):
        dust = i // 2
        phase, frames = ("measured", sample_count) if i % 2 else ("warmup", warmup)
        selected = windows[start:stop]
        label = "route" if routes else "moon" if moonlab else "switching" if lamps else "brass" if brass else "bloom" if bloom else "dust"
        if (marker != f"DL64 meridian_phase {label}={dust} phase={phase} frames={frames}"
                or sum(w["frames"] for w in selected) != frames):
            raise ValueError(f"Unexpected Meridian phase or frame count at {marker}")
        if phase == "measured":
            report = profile_report.make_report(measured, log, target_fps=fps,
                                                skip_windows=start, max_windows=stop-start)
            workload = report.get("workload", {})
            if (not report["exact_frame_samples_available"] or not report["audio_calls"]
                    or not report.get("video", {}).get("tracked") or not report["video"]["presents"]
                    or workload.get("frames") != sample_count or workload["geometry_modes"] != [1]
                    or not workload["triangles_min"]):
                raise ValueError("Missing guest timing, VI, audio or Tiny3D workload evidence")
            waits = [elapsed - work for w in selected
                     for elapsed, work in zip(w["samples"]["elapsed"], w["samples"]["work"], strict=True)]
            modes[names[dust]] = dict(
                frames=sample_count, windows=report["selected_window_ids"], **report["distributions"],
                display_wait=profile_report.distribution(waits, RATE, fps), video=report["video"],
                workload=workload, audio_calls=report["audio_calls"], slots=report["slots"])
            if lamps:
                elapsed = [s for w in selected for s in w["samples"]["elapsed"]]
                for name,steps in (("solo",range(5)),("all",range(5,10)),("mixed",range(10,20))):
                    modes["on" if dust else "off"][name] = profile_report.distribution(
                        [elapsed[6*scale*i] for i in steps],RATE,fps)
        start = stop

    if fixed_ticks:
        totals = [int(line.removeprefix("DL64 hybrid_workload triangles=")) for line in lines
                  if line.startswith("DL64 hybrid_workload ")]
        for mode, total in zip(modes.values(), totals, strict=True):
            workload = mode["workload"]
            if not workload["triangles_min"]*sample_count <= total <= workload["triangles_max"]*sample_count:
                raise ValueError("Submitted triangle count disagrees with the profile")
            workload.update(triangles_total=total, triangles_average=total/sample_count)
    cadence = "One simulation tick" if one_tick else "Two simulation ticks"
    if routes:
        return dict(schema_version=1, log_sha256=hashlib.sha256(raw).hexdigest(),
                    camera=dict(route=list(names), dust=True,brass=True,bloom=True),
                    ticks_per_second=RATE, comparison_budget_fps=fps, warmup_frames_per_mode=warmup,
                    modes=modes, scope=cadence+" per frame with ordinary player movement in Ares.")
    if moonlab:
        atlas_bytes = meridian_shadow_atlas.I4_BYTES + meridian_shadow_atlas.CI8_BYTES
        if f"DL64 moon_atlas bytes={atlas_bytes}" not in lines:
            raise ValueError("The shadow atlas did not load")
        return dict(schema_version=1, log_sha256=hashlib.sha256(raw).hexdigest(),
                    camera=dict(route="West aisle, elevated tracking",dust=True,brass=True,bloom=True),
                    ticks_per_second=RATE, comparison_budget_fps=FPS, warmup_frames_per_mode=warmup,
                    modes=modes, scope="Ares, fixed two simulation ticks per frame, west patrol, all room lamps off. "
                    "Normal guest audio, no capture readback or host output. No hardware timing claim.")
    delta = {metric: {key: modes["on"][metric][key] - modes["off"][metric][key]
                      for key in ("average_ms", "p95_ms", "p99_ms", "max_ms", "over_budget_frames")}
             for metric in ("work", "elapsed", "display_wait")}
    return dict(schema_version=1, log_sha256=hashlib.sha256(raw).hexdigest(),
                camera=(dict(route="Entrance strafe and turn",changes=20,dust=True,brass=True,bloom=True) if lamps else
                        dict(route="Armillary orbit",radius=2.3,bloom=True,dust=True) if brass else
                        dict(feet=[3.35, 0, 2.09], yaw_degrees=220, pitch_degrees=13)),
                ticks_per_second=RATE, comparison_budget_fps=fps, warmup_frames_per_mode=warmup,
                modes=modes, on_minus_off=delta,
                scope=("Ares moving player with polished brass and bloom, steady lamps then single, grouped and alternating changes. "
                       if lamps else "Ares moving camera, bloom and dust on, polished metal off then on. " if brass else
                       "Ares fixed camera, dust on, bloom off then on. " if bloom else
                       "Ares fixed-camera diagnostic. ")+"Host video and sound disabled. "
                      + (cadence+" per rendered frame with normal guest audio. " if fixed_ticks else
                         "Guest gameplay, audio and the dust clock advance normally. ") +
                      "Work excludes display and fence waits. VI counts observe scanout. "
                      "Differences compare summary statistics across successive windows. "
                      "No RDP completion timing, sustained gameplay or hardware claim.")


def run(sdk, ares, timeout, lamps=False,bloom=False,brass=False,moonlab=False, *, routes=False, one_tick=False,
        meridian_hybrid=True, meridian_fixed_ticks=False, build_tag=None, lamp_capture=False, meridian_prelit=None):
    if not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("Timeout must be positive and finite")
    exe_hash = object_cache.digest(ares)
    settings = ROOT / ".dev/ares/settings-8mb.bml"
    if not settings.is_file():
        settings = ares.parent / "settings.bml"
    original = settings.read_bytes()
    lines = original.decode("utf-8-sig").splitlines()
    for path in ("Video/Driver", "Audio/Driver"):
        prepare_ares.set_value(lines, path, "None")

    rom = build.build_rom(sdk, meridian=True, meridian_sweep=True,meridian_lamp_sweep=lamps,
                          meridian_bloom_sweep=bloom,meridian_brass_sweep=brass,meridian_moonlab=moonlab,
                          meridian_hybrid=meridian_hybrid,meridian_fixed_ticks=meridian_fixed_ticks,
                          meridian_lamp_capture=lamp_capture, meridian_routes=routes, meridian_one_tick=one_tick,
                          meridian_prelit=meridian_prelit,
                          build_tag=build_tag)
    raw = (ROOT / "build" / rom.stem / "build.json").read_bytes()
    manifest = json.loads(raw)
    if (manifest.get("meridian") is not True or manifest.get("meridian_sweep") is not True
            or manifest.get("meridian_hybrid",False)!=meridian_hybrid
            or manifest.get("meridian_prelit",False)!=(meridian_hybrid if meridian_prelit is None else meridian_prelit)
            or manifest.get("meridian_fixed_ticks",False)!=meridian_fixed_ticks
            or manifest.get("meridian_lamp_capture",False)!=lamp_capture
            or manifest.get("meridian_routes",False)!=routes
            or manifest.get("meridian_one_tick",False)!=one_tick
            or manifest.get("build_tag")!=build_tag
            or manifest["meridian_lamp_sweep"]!=lamps
            or manifest["meridian_bloom_sweep"]!=bloom
            or manifest["meridian_brass_sweep"]!=brass or manifest["meridian_moonlab"]!=moonlab
            or manifest.get("renderer") != "t3d" or manifest.get("capture") is not False
            or manifest.get("debug_overlay") is not False or manifest.get("autoplay") is not False
            or Path(manifest["level"]) != LEVEL or manifest.get("rom_sha256") != object_cache.digest(rom)):
        raise ValueError("Expected the source-matched Tiny3D Meridian sweep ROM")
    object_cache.assert_unchanged(manifest["input_hashes"])
    with tempfile.TemporaryDirectory(dir=ROOT / "build") as staging:
        private = Path(staging) / "settings.bml"
        private.write_text("\n".join(lines) + "\n", encoding="utf-8")
        result = smoke_ares.exercise(ares, private, rom, "meridian-sweep", END, timeout,
                                     manifest["rom_sha256"], provenance={"build_id": manifest["signature"]})
    if result["rom_sha256"] != manifest["rom_sha256"] or object_cache.digest(ares) != exe_hash:
        raise ValueError("ROM or emulator changed during sweep")
    object_cache.assert_unchanged(manifest["input_hashes"])
    if lamp_capture:
        # Synchronous RDP readbacks stall the guest. Never publish their timings.
        report = dict(log_sha256=object_cache.digest(ROOT / result["log"]), scope="Sweep readback only")
    else:
        report = analyze(ROOT / result["log"],lamps,bloom,brass,moonlab,fixed_ticks=meridian_fixed_ticks,
                         routes=routes,one_tick=one_tick)
    if routes:
        report["endpoints"] = [line for line in (ROOT/result["log"]).read_text(errors="replace").splitlines()
                               if line.startswith("DL64 route_end ")]
        if len(report["endpoints"]) != len(GAME_ROUTES):
            raise ValueError("Incomplete Meridian route endpoints")
    report.update(build_id=manifest["signature"], source_sha256=manifest["source_sha256"],
                  scene_sha256=object_cache.digest(ROOT / LEVEL), build_manifest_sha256=hashlib.sha256(raw).hexdigest(),
                  rom_bytes=manifest["rom_bytes"], static_image_bytes=manifest["static_image_bytes"],
                  ares=str(ares), ares_sha256=exe_hash, settings_sha256=object_cache.digest(ROOT / result["settings"]),
                  source_settings_sha256=hashlib.sha256(original).hexdigest(),
                  **{k: result[k] for k in ("rom_sha256", "tested_rom", "log", "run_status", "settings",
                                            "boot", "started_at_utc", "peak_sampled_heap_bytes")})
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sdk", type=Path, default=Path(os.environ.get("N64_INST", "C:/n64-toolchain")))
    parser.add_argument("--ares", type=Path, default=Path(os.environ.get("ARES_EXE", str(
        Path(os.environ.get("LOCALAPPDATA", "")) / "ares/ares.exe"))))
    parser.add_argument("--timeout", type=float, default=120)
    modes=parser.add_mutually_exclusive_group()
    modes.add_argument("--routes",action="store_true",help="Time stairs, archive, plinth and gate with fixed simulation ticks")
    parser.add_argument("--one-tick",action="store_true",help="Test 60 fps at one tick per frame on routes, lamps or brass")
    modes.add_argument("--moonlab",action="store_true",help="Measure six window light and walk shadow modes")
    modes.add_argument("--lamps",action="store_true",help="Measure single, grouped and mixed changes during play")
    modes.add_argument("--bloom",action="store_true",help="Measure bloom with dust enabled in both phases")
    modes.add_argument("--brass",action="store_true",help="Measure polished brass during an orbit with bloom enabled")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.one_tick and not (args.lamps or args.routes or args.brass):
        parser.error("--one-tick requires --routes, --lamps or --brass")
    if not args.output:
        args.output=ROOT/"build/lantern-study/meridian"/("moon-timing.json" if args.moonlab else "switches.json" if args.lamps else
                                                        "bloom.json" if args.bloom else "brass.json" if args.brass else "sweep.json")
        if args.routes:
            args.output=args.output.with_name("routes.json")
        if args.one_tick:
            args.output=args.output.with_stem(args.output.stem+"-60hz")
    report = run(args.sdk.resolve(), args.ares.resolve(), args.timeout,args.lamps,args.bloom,args.brass,args.moonlab,
                 routes=args.routes,one_tick=args.one_tick,meridian_fixed_ticks=args.routes or args.one_tick)
    profile_report.write_report(args.output, report)
    print(json.dumps(report, indent=2))
    print(args.output)


if __name__ == "__main__":
    main()
