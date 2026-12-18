"""Measure three Lantern Lab rendering modes over the same moving camera path in Ares."""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import re
import tempfile
from typing import NamedTuple

if __package__:
    from . import build, object_cache, prepare_ares, profile_report, smoke_ares
else:
    import build, object_cache, prepare_ares, profile_report, smoke_ares


ROOT = build.ROOT
RATE = 46_875_000
WARMUP = 60
FRAMES = 180
FPS = 30
MODES = ("Vertex", "CI4", "CI8")
CHANGES = range(20, FRAMES, 20)
END = "DL64 lantern_sweep_complete"
SAMPLE = re.compile(r"DL64 lantern_sample mode=(Vertex|CI4|CI8) frame=(\d+) work=(\d+) "
                    r"elapsed=(\d+) binds=(\d+) bytes=(\d+) eval=(\d+) upload=(\d+) "
                    r"relight=(\d+) responses=(\d+) lighting=(\d+) audio=(\d+)", re.ASCII)


class Sample(NamedTuple):
    frame: int
    work: int
    elapsed: int
    binds: int
    size: int
    palette_eval: int
    upload: int
    relight: int
    responses: int
    lighting: int
    audio: int

    @property
    def display_wait(self):
        return self.elapsed - self.work

    def validate(self, mode, patches, per_corner):
        # Only indexed modes subdivide the wall. Each half includes a filter gutter.
        if mode == "Vertex":
            binds, size = 1, 64 * 32 * 2
            responses = 1920 if per_corner else 299
        else:
            binds = patches
            texels = 64 * (32 if patches == 1 else 17)
            size = binds * (texels // 2 + 32 if mode == "CI4" else texels + 512)
            responses = 1152 if per_corner else 146
        if (self.binds, self.size) != (binds, size):
            raise ValueError(f"Unexpected wall bind or upload size at {mode} frame {self.frame}")
        changed = self.frame in CHANGES
        if self.responses != (responses if changed else 0) or bool(self.relight) != changed:
            raise ValueError(f"Unexpected vertex relight at {mode} frame {self.frame}")
        if mode != "Vertex" and (changed or self.frame == 0) and not self.palette_eval:
            raise ValueError(f"Missing palette evaluation at {mode} frame {self.frame}")
        # Lighting includes vertex relighting. All four outer scopes exclude one another.
        if (not 0 < self.work <= self.elapsed <= 0xffffffff or not self.upload
                or self.relight > self.lighting or (mode == "Vertex" and self.palette_eval)
                or self.palette_eval + self.upload + self.lighting + self.audio > self.work):
            raise ValueError(f"Inconsistent timing at {mode} frame {self.frame}")


def summarize(samples):
    phases = ("work", "elapsed", "display_wait", "lighting", "upload", "audio")

    def timings(rows, names):
        return {name: profile_report.distribution([getattr(s, name) for s in rows], RATE, FPS)
                for name in names}

    changes = [samples[i] for i in CHANGES]
    evaluations = [s.palette_eval for s in samples if s.palette_eval]
    return dict(frames=len(samples), **timings(samples, phases),
                over_budget_frame_indices=[s.frame for s in samples if s.elapsed * FPS > RATE],
                work_over_budget_frame_indices=[s.frame for s in samples if s.work * FPS > RATE],
                wall_binds=sum(s.binds for s in samples), logical_upload_bytes=sum(s.size for s in samples),
                palette_eval_frames=len(evaluations), palette_eval_ticks=sum(evaluations),
                palette_eval_total_ms=sum(evaluations) * 1000 / RATE,
                palette_eval_max_ms=max(evaluations, default=0) * 1000 / RATE,
                palette_eval=profile_report.distribution(evaluations, RATE, FPS) if evaluations else None,
                lamp_changes=dict(frame_indices=list(CHANGES), responses_per_frame=changes[0].responses,
                                  **timings(changes, phases + ("relight", "palette_eval"))))


def parse_sweep(text, *, patches=1, per_corner=False, profile_samples=None):
    """Require a complete ordered pass. Missing frames would bias tail latencies."""
    if patches not in (1, 2):
        raise ValueError("Expected one or two wall patches")
    expected = [(mode, i) for mode in MODES for i in range(FRAMES)]
    rows = {mode: [] for mode in MODES}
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
        sample = Sample(*map(int, match.groups()[1:]))
        if seen >= len(expected) or (mode, sample.frame) != expected[seen]:
            raise ValueError(f"Unexpected sweep sequence at {mode} frame {sample.frame}")
        sample.validate(mode, patches, per_corner)
        if profile_samples is not None and (sample.work, sample.elapsed) != profile_samples[WARMUP + seen]:
            raise ValueError(f"Sweep disagrees with profile at {mode} frame {sample.frame}")
        rows[mode].append(sample)
        seen += 1
    if not complete or seen != len(expected):
        raise ValueError(f"Incomplete sweep with {seen}/{len(expected)} frames")

    return {mode: summarize(samples) for mode, samples in rows.items()}


def analyze(log, *, patches=1, per_corner=False):
    raw = log.read_bytes()
    # Exclude any idle frames logged between completion and emulator shutdown.
    measured = raw.partition(END.encode())[0]
    profile = profile_report.make_report(measured, log, target_fps=FPS)
    if (profile["ticks_per_second"] != RATE or profile["frames"] != WARMUP + FRAMES * len(MODES)
            or not profile["exact_frame_samples_available"] or profile["ignored_trailing_partial_window"]):
        raise ValueError("Profile windows do not cover the expected sweep and warmup")
    if not profile.get("video", {}).get("tracked") or not profile["audio_calls"]:
        raise ValueError("Missing VI tracking or guest audio callbacks")
    windows, _ = profile_report.parse_windows(measured.decode("utf-8", errors="replace"))
    profile_samples = [pair for w in windows for pair in zip(w["samples"]["work"], w["samples"]["elapsed"])]
    modes = parse_sweep(raw.decode("utf-8", errors="replace"), patches=patches, per_corner=per_corner,
                        profile_samples=profile_samples)
    return dict(schema_version=2, log_sha256=hashlib.sha256(raw).hexdigest(), modes=modes,
                lantern_patches=patches, lantern_per_corner=per_corner,
                ticks_per_second=RATE, comparison_budget_fps=FPS, warmup_frames=WARMUP,
                whole_run={k: profile[k] for k in ("complete_windows", "frames", "audio_calls", "video")},
                scope="Ares moving-camera diagnostic without framebuffer export. Host video and sound disabled. "
                      "Whole-run VI and guest audio counts include warmup. Mode samples exclude warmup. "
                      "Work excludes display and fence waits. Buffered sweep records print after measurement. "
                      "Lighting includes relighting. Lighting, palette evaluation and upload submission exclude audio. "
                      "Mode palette distributions count active frames. Lamp-change distributions count all eight changes. "
                      "Bytes count logical wall texels and palettes. "
                      "No RDP completion, physical bus traffic, audible playback or hardware performance claim.")


def run(sdk, ares, timeout, *, patches=1, per_corner=False):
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

    rom = build.build_rom(sdk, lantern_lab=True, lantern_sweep=True,
                          lantern_patches=patches, lantern_per_corner=per_corner)
    raw = (ROOT / "build" / rom.stem / "build.json").read_bytes()
    manifest = json.loads(raw)
    if (manifest.get("lantern_lab") is not True or manifest.get("lantern_sweep") is not True
            or manifest.get("lantern_per_corner") is not per_corner or manifest.get("lantern_patches") != patches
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
    object_cache.assert_unchanged(manifest["input_hashes"])
    report = analyze(ROOT / result["log"], patches=patches, per_corner=per_corner)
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
    parser.add_argument("--per-corner", action="store_true",
                        help="Recompute repeated corner responses for the comparison baseline")
    parser.add_argument("--patches", type=int, choices=(1, 2), default=1,
                        help="Number of independently relit wall patches in CI4 and CI8")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    suffix = ("-per-corner" if args.per_corner else "") + ("-2" if args.patches == 2 else "")
    output = args.output or ROOT / f"build/lantern-study/sweep{suffix}.json"
    report = run(args.sdk.resolve(), args.ares.resolve(), args.timeout,
                 patches=args.patches, per_corner=args.per_corner)
    profile_report.write_report(output, report)
    print(json.dumps(report, indent=2))
    print(output)


if __name__ == "__main__":
    main()
