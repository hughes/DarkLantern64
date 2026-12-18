"""Measure three Lantern Lab rendering modes over the same moving camera path in Ares."""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import re
import tempfile

if __package__:
    from . import build, object_cache, prepare_ares, profile_report, smoke_ares
else:
    import build, object_cache, prepare_ares, profile_report, smoke_ares


ROOT = build.ROOT
RATE = 46_875_000
WARMUP = 60
FRAMES = 180
BYTES = {"Vertex": 64 * 32 * 2, "CI4": 64 * 32 // 2 + 32, "CI8": 64 * 32 + 512}
END = "DL64 lantern_sweep_complete"
SAMPLE = re.compile(r"DL64 lantern_sample mode=(Vertex|CI4|CI8) frame=(\d+) work=(\d+) "
                    r"elapsed=(\d+) binds=(\d+) bytes=(\d+) eval=(\d+)")


def parse_sweep(text):
    """Require a complete ordered pass. Missing frames would bias tail latencies."""
    expected = [(mode, i) for mode in BYTES for i in range(FRAMES)]
    rows = {mode: [] for mode in BYTES}
    complete = False
    seen = 0
    for line in text.splitlines():
        if not line.startswith(("DL64 lantern_sample", END)):
            continue
        if complete:
            raise ValueError("Unexpected sweep record after completion")
        if line == END:
            complete = True
            continue
        match = SAMPLE.fullmatch(line)
        if not match:
            raise ValueError(f"Malformed Lantern Lab sample: {line}")
        mode = match[1]
        frame, work, elapsed, binds, size, evaluation = map(int, match.groups()[1:])
        if seen >= len(expected) or (mode, frame) != expected[seen]:
            raise ValueError(f"Unexpected sweep sequence at {mode} frame {frame}")
        if binds != 1 or size != BYTES[mode]:
            raise ValueError(f"Unexpected wall bind or upload size at {mode} frame {frame}")
        if not 0 < work <= elapsed or evaluation > work or (mode == "Vertex" and evaluation):
            raise ValueError(f"Inconsistent timing at {mode} frame {frame}")
        rows[mode].append((work, elapsed, binds, size, evaluation))
        seen += 1
    if not complete or seen != len(expected):
        raise ValueError(f"Incomplete sweep with {seen}/{len(expected)} frames")

    modes = {}
    for mode, samples in rows.items():
        work, elapsed, binds, sizes, evaluations = zip(*samples)
        modes[mode] = dict(frames=len(samples), work=profile_report.distribution(work, RATE, 30),
                           elapsed=profile_report.distribution(elapsed, RATE, 30),
                           wall_binds=sum(binds), logical_upload_bytes=sum(sizes),
                           palette_eval_frames=sum(t > 0 for t in evaluations),
                           palette_eval_ticks=sum(evaluations),
                           palette_eval_total_ms=sum(evaluations) * 1000 / RATE,
                           palette_eval_max_ms=max(evaluations) * 1000 / RATE)
    return modes


def analyze(log):
    raw = log.read_bytes()
    modes = parse_sweep(raw.decode("utf-8", errors="replace"))
    # Exclude any idle frames logged between completion and emulator shutdown.
    profile = profile_report.make_report(raw.partition(END.encode())[0], log, target_fps=30)
    if profile["ticks_per_second"] != RATE or profile["frames"] != WARMUP + FRAMES * len(BYTES):
        raise ValueError("Profile windows do not cover the expected sweep and warmup")
    if not profile.get("video", {}).get("tracked") or not profile["audio_calls"]:
        raise ValueError("Missing VI tracking or guest audio callbacks")
    return dict(schema_version=1, log_sha256=hashlib.sha256(raw).hexdigest(), modes=modes,
                ticks_per_second=RATE, comparison_budget_fps=30, warmup_frames=WARMUP,
                whole_run={k: profile[k] for k in ("complete_windows", "frames", "audio_calls", "video")},
                scope="Ares moving-camera diagnostic without framebuffer export. Host video and sound disabled. "
                      "Whole-run VI and guest audio counts include warmup. Mode samples exclude warmup. "
                      "Work excludes display waits. Logging overhead carries into the following frame. "
                      "Palette evaluation is included in work. Bytes count logical wall texels and palettes. "
                      "No RDP completion, physical bus traffic, audible playback or hardware performance claim.")


def run(sdk, ares, timeout):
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

    rom = build.build_rom(sdk, lantern_lab=True, lantern_sweep=True)
    raw = (ROOT / "build" / rom.stem / "build.json").read_bytes()
    manifest = json.loads(raw)
    if (manifest.get("lantern_lab") is not True or manifest.get("lantern_sweep") is not True
            or manifest.get("renderer") != "t3d" or manifest.get("capture") is not False
            or manifest.get("debug_overlay") is not False or manifest.get("autoplay") is not False
            or Path(manifest["level"]) != Path("content/lantern_lab.json")
            or manifest.get("rom_sha256") != object_cache.digest(rom)):
        raise ValueError("Expected the source-matched Tiny3D Lantern Lab sweep ROM")
    object_cache.assert_unchanged(manifest["input_hashes"])
    with tempfile.TemporaryDirectory(dir=ROOT / "build") as staging:
        private = Path(staging) / "settings.bml"
        private.write_text("\n".join(lines) + "\n", encoding="utf-8")
        result = smoke_ares.exercise(ares, private, rom, "lantern-sweep", END, timeout,
                                     manifest["rom_sha256"], provenance={"build_id": manifest["signature"]})
    if result["rom_sha256"] != manifest["rom_sha256"] or object_cache.digest(ares) != exe_hash:
        raise ValueError("ROM or emulator changed during sweep")
    report = analyze(ROOT / result["log"])
    report.update(build_id=manifest["signature"], source_sha256=manifest["source_sha256"],
                  build_manifest_sha256=hashlib.sha256(raw).hexdigest(),
                  rom_bytes=manifest["rom_bytes"], static_image_bytes=manifest["static_image_bytes"],
                  ares=str(ares), ares_sha256=exe_hash, settings_sha256=object_cache.digest(ROOT / result["settings"]),
                  source_settings_sha256=hashlib.sha256(original).hexdigest(),
                  **{k: result[k] for k in ("rom_sha256", "tested_rom", "log", "run_status", "settings",
                                            "started_at_utc", "peak_sampled_heap_bytes")})
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sdk", type=Path, default=Path(os.environ.get("N64_INST", "C:/n64-toolchain")))
    parser.add_argument("--ares", type=Path, default=Path(os.environ.get("ARES_EXE", str(
        Path(os.environ.get("LOCALAPPDATA", "")) / "ares/ares.exe"))))
    parser.add_argument("--timeout", type=float, default=120)
    parser.add_argument("--output", type=Path, default=ROOT / "build/lantern-study/sweep.json")
    args = parser.parse_args()
    report = run(args.sdk.resolve(), args.ares.resolve(), args.timeout)
    profile_report.write_report(args.output, report)
    print(json.dumps(report, indent=2))
    print(args.output)


if __name__ == "__main__":
    main()
