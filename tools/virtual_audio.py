"""Run DarkLantern64 with a host audio processor driven by Ares IS-Viewer."""
from __future__ import annotations

import argparse
import ctypes as ct
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import uuid
import wave

if __package__:
    from . import build, emulator_lease, prepare_ares, smoke_ares
    from .development_environment import require_host_compiler
else:
    import build, emulator_lease, prepare_ares, smoke_ares
    from development_environment import require_host_compiler

ROOT = Path(__file__).resolve().parents[1]
DSP = ROOT / "tools/audio_dsp"
WORKSHOP = ROOT / "content/animation_workshop.json"
RATE = 32000
ROOMS = ("dry", "stone", "furnished")
MARKER = b"DL64 audio1 "


def build_dsp(directory):
    cc = require_host_compiler()
    library = directory / ("room.dll" if os.name == "nt" else "room.so")
    subprocess.run([cc, "-std=c99", "-O2", "-Wall", "-Wextra", "-Werror", "-shared", "-fPIC",
                    DSP / "room.c", "-lm", "-o", library], check=True,
                   env=dict(os.environ, PATH=str(cc.parent) + os.pathsep + os.environ.get("PATH", "")))
    dll = ct.CDLL(str(library.resolve()))
    dll.dl_room_size.argtypes = []
    dll.dl_room_size.restype = ct.c_size_t
    dll.dl_room_reset.argtypes = [ct.c_void_p, ct.c_int]
    dll.dl_room_event.argtypes = [ct.c_void_p, ct.c_int, ct.c_float, ct.c_float, ct.c_float, ct.c_int]
    dll.dl_room_render.argtypes = [ct.c_void_p, ct.c_void_p, ct.c_size_t]
    dll.dl_room_reset.restype = dll.dl_room_event.restype = dll.dl_room_render.restype = None
    return dll


def close_dsp(dll):
    # A loaded Windows DLL would otherwise prevent removing a temporary directory.
    if os.name == "nt":
        import _ctypes
        _ctypes.FreeLibrary(dll._handle)


class Room:
    def __init__(self, dll, preset="stone"):
        self.dll = dll
        self.state = ct.create_string_buffer(dll.dl_room_size())
        self.preset = ROOMS.index(preset)
        self.reset()

    def reset(self):
        self.dll.dl_room_reset(self.state, self.preset)

    def trigger(self, kind, strength, pan, distance, blocked):
        self.dll.dl_room_event(self.state, kind, strength, pan, distance, blocked)

    def render(self, frames):
        buffer = ct.create_string_buffer(frames * 4)
        self.dll.dl_room_render(self.state, buffer, frames)
        return buffer.raw


@dataclass(frozen=True)
class Command:
    tick: int
    kind: int
    strength: int
    pan: int
    distance_mm: int
    blocked: int

    def send(self, room):
        return room.trigger(self.kind, self.strength / 1000, self.pan / 1000, self.distance_mm / 1000, self.blocked)


class Decoder:
    """IS-Viewer can flush part of a line. Commit a command only after its LF."""
    def __init__(self):
        self.pending = b""
        self.tick = None

    def feed(self, data):
        *lines, self.pending = (self.pending + data).split(b"\n")
        for line in lines:
            if not line.startswith(MARKER):
                continue
            payload = line[len(MARKER):].strip()
            if payload == b"reset":
                self.tick = 0
                yield None
                continue
            fields = payload.split()
            if len(fields) != 6 or self.tick is None:
                raise ValueError("Missing audio reset or invalid audio command")
            cmd = Command(*map(int, fields))
            if not (cmd.tick >= max(1, self.tick) and 1 <= cmd.kind <= 4 and 0 <= cmd.strength <= 1000
                    and abs(cmd.pan) <= 1000 and 0 <= cmd.distance_mm < 9000 and cmd.blocked in (0, 1)):
                raise ValueError(f"Invalid or out-of-order audio command {cmd}")
            self.tick = cmd.tick
            yield cmd


def workshop_replay(directory):
    # Walk up to the door, open and close it, make a noise, then back away.
    build.compile_level(WORKSHOP, directory)
    package = json.loads((directory / "generated/play.json").read_bytes())
    inputs = ([{"forward": 1}] * 64 + [{"use": True}] + [{}] * 41 + [{"use": True}]
              + [{}] * 40 + [{"noise": True}] + [{"forward": -1}] * 66 + [{}] * 26)
    replay = dict(format="darklantern-replay", version=1, tick_rate=60, inputs=inputs,
                  fingerprint=package["fingerprint"], start_preset="default")
    path = directory / "input.json"
    path.write_text(json.dumps(replay) + "\n", encoding="utf-8")
    return path


def check_demo(raw, replay):
    """Verify the audio stream against the separate game event log for this small room."""
    text = raw.decode("utf-8", errors="replace")
    ticks = len(replay["inputs"])
    states = [json.loads(line.removeprefix("DL64 replay_tick ")) for line in text.splitlines()
              if line.startswith("DL64 replay_tick ")]
    if (f"fingerprint={replay['fingerprint']} stream_boundary=frame" not in text
            or f"DL64 input_replay_done ticks={ticks}" not in text.splitlines()
            or [s["tick"] for s in states] != list(range(1, ticks + 1))):
        raise ValueError("Missing or mismatched workshop replay")
    commands = list(Decoder().feed(raw))
    if not commands or commands[0] is not None or None in commands[1:]:
        raise ValueError("Expected one reset at workshop startup")
    commands = commands[1:]
    # The existing world enum assigns guard contact ID 6. All sources in
    # this fixture are within the ROM's nine meter culling radius.
    effects = {1: 1, 2: 2, 3: 3, 6: 4}
    expected = [(s["tick"], effects[e["kind"]], round(e["strength"] * 1000))
                for s in states for e in s["events"] if e["kind"] in effects]
    if ([(c.tick, c.kind, c.strength) for c in commands] != expected
            or {c.kind for c in commands} != set(effects.values())
            or [c.blocked for c in commands if c.kind == 3] != [0, 1]):
        raise ValueError("Audio commands disagree with gameplay or lack workshop coverage")
    return commands


def render_replay(room, commands, ticks):
    """Place events at the start of each 60 Hz tick without cumulative rounding."""
    room.reset()
    pcm = bytearray()
    for cmd in commands:
        frame = (cmd.tick - 1) * RATE // 60
        pcm.extend(room.render(frame - len(pcm) // 4))
        cmd.send(room)
    pcm.extend(room.render(ticks * RATE // 60 + 2 * RATE - len(pcm) // 4))
    return pcm


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def demo(directory, dll, exe, settings, rom, sha, replay_path):
    result = smoke_ares.exercise(exe, settings, rom, "virtual-audio", "DL64 input_replay_done",
                                 90, expected_sha256=sha)
    log = ROOT / result["log"]
    replay = json.loads(replay_path.read_bytes())
    commands = check_demo(log.read_bytes(), replay)
    output = {}
    for preset in ROOMS:
        pcm = render_replay(Room(dll, preset), commands, len(replay["inputs"]))
        if not any(pcm):
            raise ValueError(f"{preset} produced no audio")
        path = directory / (preset + ".wav")
        with wave.open(str(path), "wb") as wav:
            wav.setparams((2, 2, RATE, 0, "NONE", ""))
            wav.writeframes(pcm)
        output[path.name] = digest(path)
    if len(set(output.values())) != len(ROOMS):
        raise ValueError("Identical room outputs")
    report = dict(scope="Offline effects from Ares simulation ticks. No hardware or live latency claim.",
                  rom_sha256=sha, run_status=result["run_status"], log=str(log), log_sha256=digest(log),
                  replay_sha256=digest(replay_path), commands=[vars(c) for c in commands],
                  host_source_sha256={p.name: digest(p) for p in (Path(__file__), DSP / "room.c", DSP / "room.h")},
                  library_sha256=digest(Path(dll._name)), ares_sha256=digest(exe),
                  dsp_bytes=dll.dl_room_size(), wav_sha256=output)
    (directory / "result.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"{len(commands)} commands verified. Listen to dry.wav, stone.wav and furnished.wav in {directory}")


def listen(process, log, room, stream):
    """Play on arrival. The output stream paces the loop independently of Ares."""
    decoder = Decoder()
    count = underruns = 0
    while process.poll() is None:
        for cmd in decoder.feed(log.read(65536)):
            if cmd is None:
                room.reset()
            else:
                cmd.send(room)
                count += 1
        underruns += int(stream.write(room.render(256)))
    if process.returncode != 0 or decoder.tick is None:
        raise RuntimeError(f"Ares exited with code {process.returncode} or no audio reset. See {log.name}")
    return count, underruns


def play(directory, room, exe, settings, rom, sha):
    try:
        import sounddevice
    except ImportError as exc:
        raise RuntimeError("Live audio needs sounddevice. Run python -m pip install sounddevice") from exc
    private, _ = smoke_ares.isolate_settings(settings, directory, 8, interactive=True)
    snapshot = Path(shutil.copyfile(rom, directory / rom.name))
    if digest(snapshot) != sha:
        raise ValueError("ROM changed before playback")
    path = directory / "ares.log"
    try:
        with (emulator_lease.EmulatorLease(owner="virtual-audio") as lease,
              sounddevice.RawOutputStream(samplerate=RATE, channels=2, dtype="int16", latency="low") as stream,
              path.open("wb") as output, path.open("rb") as log, (directory / "stderr.log").open("wb") as errors):
            process = subprocess.Popen([exe, "--settings-file", private, "--no-file-prompt", snapshot],
                                       stdout=output, stderr=errors, cwd=ROOT, creationflags=lease.creationflags)
            lease.register(process)
            print(f"Close this Ares window to stop the processor. Session log at {path}", flush=True)
            count, underruns = listen(process, log, room, stream)
            print(f"{count} effects, {underruns} host output underflows")
    except sounddevice.PortAudioError as exc:
        raise RuntimeError(f"Unable to play 32 kHz stereo on the default output. {exc}") from exc


def run_profile(directory, args):
    # Keep ARM emulation and disassembly out of the real-time audio process.
    import importlib.util
    python = [sys.executable]
    if not all(importlib.util.find_spec(name) for name in ("unicorn", "capstone")):
        if not shutil.which("uv"):
            raise RuntimeError("Install uv or run python -m pip install unicorn==2.1.4 capstone==5.0.6")
        python = ["uv", "run", "--no-project", "--with", "unicorn==2.1.4", "--with", "capstone==5.0.6", "python"]
    subprocess.run([*python, "-m", "tools.audio_dsp.profile", directory, str(args.block_frames),
                    str(args.reserve_percent), "synthetic" if args.synthetic_only else "demo",
                    *map(str, args.voices)], cwd=ROOT, check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    modes.add_parser("demo", help="Verify a workshop replay in Ares and render three WAV files")
    profile = modes.add_parser("profile", help="Trace both Arm processors and estimate audio deadlines")
    profile.add_argument("--synthetic-only", action="store_true", help="Skip the ROM build and Ares replay")
    profile.add_argument("--block-frames", choices=(64, 128, 256, 512), type=int, default=256)
    profile.add_argument("--reserve-percent", type=int, default=25, help="CPU allowance for other work (0..99)")
    profile.add_argument("--voices", nargs="+", type=int, default=[8, 12, 16, 24, 32, 48, 64],
                         help="Dense step voice pools (1..64). The standard eight-voice run is always included.")
    live = modes.add_parser("play", help="Launch interactive Ares with live host sound effects")
    live.add_argument("--room", choices=ROOMS, default="stone")
    live.add_argument("--level", type=Path, default=WORKSHOP)
    args = parser.parse_args()
    directory = ROOT / "build/virtual-audio" / uuid.uuid4().hex
    if args.mode == "profile":
        if not 0 <= args.reserve_percent <= 99 or not all(1 <= v <= 64 for v in args.voices):
            parser.error("Choose a reserve from 0..99 and voice counts from 1..64")
        if args.synthetic_only:
            directory.mkdir(parents=True)
            run_profile(directory, args)
            return
    exe = Path(os.environ.get("ARES_EXE", str(Path(os.environ.get("LOCALAPPDATA", "")) / "ares/ares.exe")))
    if not exe.is_file():
        raise RuntimeError("Set ARES_EXE to the Ares executable")
    settings = ROOT / ".dev/ares/settings-8mb.bml"
    if not settings.is_file():
        settings = prepare_ares.prepare_settings(8)
    directory.mkdir(parents=True)
    replay = workshop_replay(directory) if args.mode != "play" else None
    rom = build.build_rom(Path(os.environ.get("N64_INST", "C:/n64-toolchain")), virtual_audio=True,
                          level=WORKSHOP if replay else args.level, input_replay=replay)
    manifest = json.loads((rom.parent / rom.stem / "build.json").read_bytes())
    sha = manifest["rom_sha256"]
    if not manifest["virtual_audio"] or digest(rom) != sha:
        raise ValueError("Virtual audio build identity mismatch")
    dll = build_dsp(directory)
    try:
        if replay:
            demo(directory, dll, exe, settings, rom, sha, replay)
        else:
            play(directory, Room(dll, args.room), exe, settings, rom, sha)
    finally:
        close_dsp(dll)
    if args.mode == "profile":
        run_profile(directory, args)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, RuntimeError, subprocess.CalledProcessError) as error:
        sys.exit(f"Virtual audio failed. {error}")
