"""Single-core, per-buffer estimates from executed Thumb blocks of the real room DSP."""
from array import array
from collections import Counter
from dataclasses import dataclass
import json
from pathlib import Path
import sys
import wave

from tools.virtual_audio import Command, RATE, digest


@dataclass(frozen=True)
class Processor:
    name: str
    core: str
    mhz: int
    ram_bytes: int
    divide: int
    dependent_divide: int
    dependent_sqrt: int
    dependent_mac: int
    dependent_fp: int

    def cycles(self, c, stalls=False):
        """Scalar issue model. One slot per instruction plus incremental costs."""
        div, sqrt, mac = (self.dependent_divide, self.dependent_sqrt, self.dependent_mac) if stalls else (self.divide, 14, 3)
        total = (c["slots"] + c["extra_words"] + c["branches"]
                 + (div - 1) * c["vdiv"] + (sqrt - 1) * c["vsqrt"] + (mac - 1) * c["mac"])
        if stalls:
            total += c["branches"] + c["memory"] + (self.dependent_fp - 1) * c["other_fp"]
        return total


# See docs/audio-design.md for source tables, assumptions and limitations.
CHIPS = (Processor("RP2350A", "cortex-m33", 150, 520 * 1024, 14, 15, 15, 4, 2),
         Processor("STM32H750", "cortex-m7", 480, 1024 * 1024, 16, 18, 16, 6, 3))


def summarize(chip, records, block_frames, reserve):
    deadline = chip.mhz * 1_000_000 * block_frames // RATE
    budget = deadline * (100 - reserve) // 100
    nominal = [chip.cycles(r) for r in records]
    slower = [chip.cycles(r, True) for r in records]
    peak = nominal.index(max(nominal))
    return dict(block_cycles=deadline, budget_cycles=budget, blocks=len(records),
                mean_cycles=round(sum(nominal) / len(records)), peak_cycles=nominal[peak],
                peak_block=peak, peak_counts=dict(records[peak]), stress_cycles=max(slower),
                stress_peak_block=slower.index(max(slower)),
                over_budget=sum(x > budget for x in nominal), late=sum(x > deadline for x in nominal),
                stress_over_budget=sum(x > budget for x in slower), stress_late=sum(x > deadline for x in slower))


def trace(room, preset, events, frames, block_frames):
    """Split output exactly at events, billing every split and trigger to its audio block."""
    room.reset(preset)
    records, pcm = [], bytearray()
    index = peak = 0
    for base in range(0, frames, block_frames):
        stop = base + block_frames
        pos, costs = base, Counter()
        while index < len(events) and events[index][0] < stop:
            start, cmd = events[index]
            if start < pos:
                raise ValueError("Events must be ordered")
            if start > pos:
                buf, counts = room.render(start - pos)
                pcm.extend(buf)
                costs.update(counts)
            counts, active = cmd.send(room)
            costs.update(counts)
            peak = max(peak, active)
            pos = start
            index += 1
        buf, counts = room.render(stop - pos)
        pcm.extend(buf)
        costs.update(counts)
        records.append(costs)
    if index != len(events) or len(pcm) != frames * 4:
        raise ValueError("Expected complete blocks covering every event")
    return records, pcm, peak


def replay_data(directory):
    result = json.loads((directory / "result.json").read_bytes())
    inputs = directory / "input.json"
    wav = directory / "stone.wav"
    if (digest(wav) != result["wav_sha256"][wav.name] or digest(inputs) != result["replay_sha256"]
            or digest(Path(result["log"])) != result["log_sha256"]):
        raise ValueError("Workshop inputs or audio changed")
    for path in (Path(__file__).resolve().parents[1] / "virtual_audio.py",
                 Path(__file__).with_name("room.c"), Path(__file__).with_name("room.h")):
        if digest(path) != result["host_source_sha256"][path.name]:
            raise ValueError(f"Rebuild the demo after changing {path.name}")
    cmds = [Command(**c) for c in result["commands"]]
    frames = len(json.loads(inputs.read_bytes())["inputs"]) * RATE // 60
    with wave.open(str(wav), "rb") as f:
        reference = array("h", f.readframes(frames))
    return [((c.tick - 1) * RATE // 60, c) for c in cmds], frames, reference


def workloads(voices, workshop):
    if voices == 8:
        if workshop:
            events, frames, ref = workshop
            yield "Workshop", 1, events, frames, ref
        yield "Dry idle", 0, [], 1024, None
        yield "Stone idle", 1, [], 1024, None
        for name, preset, kinds in (("Dry mix", 0, [1, 2, 3, 4] * 2),
                                    ("Stone mix", 1, [1, 2, 3, 4] * 2),
                                    ("Clatter burst", 1, [2] * voices)):
            yield name, preset, [(0, Command(1, k, 700, 0, 0, 0)) for k in kinds], 4096, None
    # A 128 ms window includes all four overlapping step envelopes and all echo taps.
    yield "Dense steps", 1, [(0, Command(1, 1, 700, 0, 0, 0))] * voices, 4096, None


def profile(directory, pools, block_frames, reserve, use_workshop):
    import capstone
    import unicorn
    from .arm_trace import ArmRoom

    folder = Path(__file__).parent
    html = folder / "profile.html"
    sources = [folder / f for f in ("arm_build.py", "arm_trace.py", "profile.py", "room.c", "room.h", "profile.html")]
    sources += [folder.parent / "virtual_audio.py"]
    identity = {p.name: digest(p) for p in sources}
    workshop = replay_data(directory) if use_workshop else None
    report = dict(sample_rate=RATE, block_frames=block_frames, reserve_percent=reserve, processors=[],
                  scope="Estimated single-core timing from traced instruction slots, not hardware measurements.",
                  sources=identity, unicorn=unicorn.__version__, capstone=capstone.__version__,
                  demo_sha256=digest(directory / "result.json") if use_workshop else None)
    for chip in CHIPS:
        proc = dict(vars(chip), workloads=[], builds=[])
        report["processors"].append(proc)
        print(f"\n{chip.name} at {chip.mhz} MHz, one core. Percentages use the full block deadline.")
        print("Workload           Slots   Active   Mean    Peak    Stalls    Over budget / late")
        for voices in sorted(set(pools) | {8}):
            arm = ArmRoom(directory / chip.core / str(voices), chip.core, voices)
            proc["builds"].append(arm.metadata)
            for name, preset, events, frames, reference in workloads(voices, workshop):
                records, pcm, active = trace(arm, preset, events, frames, block_frames)
                if (events and not any(pcm)) or (not events and any(pcm)):
                    raise ValueError(f"Unexpected audio from {chip.name} {name}")
                if name == "Dense steps" and active != voices:
                    raise ValueError("Voice pool was not saturated")
                stats = summarize(chip, records, block_frames, reserve)
                if reference is not None:
                    diff = max(abs(a-b) for a, b in zip(array("h", pcm), reference, strict=True))
                    if diff > 2:
                        raise ValueError(f"{chip.name} replay differs from host by {diff} PCM units")
                    stats["max_pcm_error"] = diff
                stats.update(name=name, voices=voices, peak_voices=active, state_bytes=arm.size,
                             state_and_double_buffer_bytes=arm.size + 2 * block_frames * 4, events=len(events))
                proc["workloads"].append(stats)
                frac = [stats[k] / stats["block_cycles"] for k in ("mean_cycles", "peak_cycles", "stress_cycles")]
                print(f"{name:18} {voices:4} {active:7} {frac[0]:7.1%} {frac[1]:7.1%} {frac[2]:8.1%}"
                      f"    {stats['over_budget']} / {stats['late']} of {len(records)}", flush=True)
    if identity != {p.name: digest(p) for p in sources}:
        raise ValueError("Profiling sources changed during tracing")
    data = json.dumps(report, indent=2, allow_nan=False)
    (directory / "profile.json").write_text(data + "\n", encoding="utf-8")
    page = html.read_text(encoding="utf-8").replace("__PROFILE_DATA__", data.replace("<", "\\u003c"))
    (directory / "profile.html").write_text(page, encoding="utf-8")
    print(f"Open {directory / 'profile.html'}")


if __name__ == "__main__":
    # Internal worker launched by virtual_audio.py with isolated tracing dependencies.
    profile(Path(sys.argv[1]), list(map(int, sys.argv[5:])), int(sys.argv[2]), int(sys.argv[3]), sys.argv[4] == "demo")
