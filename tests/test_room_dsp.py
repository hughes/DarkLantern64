"""Exercise the portable room processor without an emulator or audio device."""
from pathlib import Path
import struct
import tempfile
import unittest

from tools.virtual_audio import Room, build_dsp, close_dsp


STEP, CLATTER, DOOR, GUARD = 1, 2, 3, 4


def energy(samples):
    return sum(x * x for x in samples)


class RoomDspTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        directory = tempfile.TemporaryDirectory()
        cls.addClassCleanup(directory.cleanup)
        cls.dll = build_dsp(Path(directory.name))

    @classmethod
    def tearDownClass(cls):
        close_dsp(cls.dll)

    def impact(self, kind, preset="dry", pan=0, distance=0, blocked=False):
        room = Room(self.dll, preset)
        room.trigger(kind, 1.0, pan, distance, blocked)
        return struct.unpack("<32000h", room.render(16000))

    def test_stereo_pan_and_distance(self):
        left = self.impact(GUARD, pan=-.75)
        right = self.impact(GUARD, pan=.75)
        self.assertEqual(left[::2], right[1::2])
        self.assertEqual(left[1::2], right[::2])
        self.assertGreater(energy(left[::2]), 3 * energy(left[1::2]))
        far = self.impact(GUARD, pan=-.75, distance=8)
        self.assertGreater(energy(far), 0)
        self.assertLess(energy(far), energy(left) / 4)

    def test_obstruction_attenuates_and_filters(self):
        clear = self.impact(CLATTER)[::2]
        blocked = self.impact(CLATTER, blocked=True)[::2]
        self.assertGreater(energy(blocked), 0)
        self.assertLess(energy(blocked), energy(clear) / 2)
        # Normalizing the first differences rejects a volume-only change.
        def roughness(samples):
            return energy(b - a for a, b in zip(samples, samples[1:])) / energy(samples)
        self.assertLess(roughness(blocked), roughness(clear) / 2)

    def test_reflections_after_direct_step_ends(self):
        dry, furnished, stone = (self.impact(STEP, preset) for preset in ("dry", "furnished", "stone"))
        self.assertEqual(dry[:1024], stone[:1024])
        # At 32 kHz, the last quarter second is past the 240 ms direct sound.
        self.assertEqual(energy(dry[16000:]), 0)
        self.assertGreater(energy(furnished[16000:]), 0)
        self.assertGreater(energy(stone[16000:]), energy(furnished[16000:]))

    def test_reset_and_irregular_pulls_are_sample_exact(self):
        room = Room(self.dll, "stone")
        event = (DOOR, .8, -.25, 2, False)
        chunks = (1, 127, 513, 2048, 11003, 9000)
        room.trigger(*event)
        expected = room.render(sum(chunks))
        self.assertTrue(any(expected))
        room.reset()
        room.trigger(*event)
        self.assertEqual(b"".join(room.render(n) for n in chunks), expected)
        room.reset()
        self.assertEqual(room.render(2048), bytes(2048 * 4))

    def test_overlap_beyond_voice_capacity_stays_limited(self):
        room = Room(self.dll, "stone")
        for _ in range(32):
            room.trigger(CLATTER, 1.0, 0, 0, False)
        burst = struct.unpack("<32000h", room.render(16000))
        self.assertGreater(max(map(abs, burst)), max(map(abs, self.impact(CLATTER))))
        self.assertLessEqual(max(map(abs, burst)), 32000)
