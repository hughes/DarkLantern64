"""Run with uv run --with unicorn==2.1.4 --with capstone==5.0.6 python -m tools.audio_dsp.verify_arm"""
from pathlib import Path
import struct
import tempfile

from ..virtual_audio import Room, build_dsp, close_dsp
from .arm_trace import ArmRoom


def check(condition, message):
    if not condition:
        raise AssertionError(message)


def verify(directory, core, dll):
    native = Room(dll, "stone")
    arm = ArmRoom(directory / core / "8", core, voices=8)
    check(arm.size == dll.dl_room_size(), f"{core} state size differs from host")
    arm.reset(native.preset)
    # Stagger entries so later comparisons include the first room reflections.
    events = [(1, .7, 0, 0, False), (2, 1, -.5, .5, False),
              (4, .4, .8, 2, True), (3, .65, -.25, 1, False)]
    peak = 0
    for index, event in enumerate(events, 1):
        native.trigger(*event)
        dispatch, active = arm.trigger(*event)
        check(active == index and dispatch["slots"] > 0, f"{core} event {index} dispatch")
        pcm, counts = arm.render(512)
        expected = struct.unpack("<1024h", native.render(512))
        actual = struct.unpack("<1024h", pcm)
        peak = max(peak, max(abs(a - b) for a, b in zip(expected, actual)))
        check(any(actual) and peak <= 2, f"{core} event {index} PCM error {peak} LSB")
        check(all(counts[k] > 0 for k in ("slots", "branches", "memory", "other_fp")),
              f"{core} missing instruction counts")
        check(counts["vsqrt"] == 1024 and counts["vdiv"] >= 1024, f"{core} limiter counts")

    larger = ArmRoom(directory / core / "12", core, voices=12)
    check(larger.size > arm.size, f"{core} state did not grow with voice capacity")
    for room, capacity in ((arm, 8), (larger, 12)):
        room.reset(native.preset)
        silence, idle = room.render(64)
        # Even without voices, the limiter divides once per stereo channel.
        check(not any(silence) and idle["vdiv"] == 128, f"{core} reset or idle count")
        for n in range(1, capacity + 2):
            _, active = room.trigger(*events[0])
            check(active == min(n, capacity), f"{core} capacity {capacity}, event {n}")
    print(f"{core} passed, peak difference {peak} LSB, 8/12 voices use {arm.size}/{larger.size} bytes")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        library = build_dsp(root)
        try:
            for cpu in ("cortex-m33", "cortex-m7"):
                verify(root, cpu, library)
        finally:
            close_dsp(library)
