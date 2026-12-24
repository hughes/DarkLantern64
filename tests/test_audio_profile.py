"""Test the cost model without requiring an ARM toolchain, sound device or Ares."""
from collections import Counter
import unittest

from tools.audio_dsp.profile import CHIPS, summarize, trace, workloads
from tools.virtual_audio import Command


class CountingRoom:
    def reset(self, preset):
        self.active = 0

    def trigger(self, *args):
        self.active += 1
        return Counter(slots=10), self.active

    def render(self, frames):
        return bytes([self.active] * (4 * frames)), Counter(slots=frames)


class AudioProfileTests(unittest.TestCase):
    def test_budget_is_one_core_and_peak_is_per_block(self):
        samples = [Counter(slots=n) for n in (900000, 900001, 1200000, 1200001)]
        rp, st = (summarize(chip, samples, 256, 25) for chip in CHIPS)
        self.assertEqual((rp["block_cycles"], rp["budget_cycles"]), (1200000, 900000))
        self.assertEqual((rp["over_budget"], rp["late"], rp["peak_block"]), (3, 1, 3))
        self.assertEqual((st["block_cycles"], st["budget_cycles"]), (3840000, 2880000))
        self.assertEqual((st["over_budget"], st["late"]), (0, 0))
        reduced = summarize(CHIPS[0], samples, 128, 0)
        self.assertEqual(reduced["budget_cycles"], 600000)
        self.assertEqual(reduced["late"], 4)

    def test_cycle_costs_replace_base_slots(self):
        mix = Counter(slots=6, memory=1, extra_words=2, branches=1, mac=1, other_fp=1, vdiv=1, vsqrt=1)
        rp, st = CHIPS
        self.assertEqual(rp.cycles(mix), 3 + 2 + 3 + 1 + 14 + 14)
        self.assertEqual(st.cycles(mix), 3 + 2 + 3 + 1 + 16 + 14)
        self.assertEqual(rp.cycles(mix, True), 4 + 3 + 4 + 2 + 15 + 15)
        self.assertEqual(st.cycles(mix, True), 4 + 3 + 6 + 3 + 18 + 16)
        row = summarize(rp, [Counter(slots=400000, other_fp=400000)], 128, 25)
        self.assertEqual((row["late"], row["stress_over_budget"], row["stress_late"]), (0, 1, 1))

    def test_command_submission_billed_to_its_block(self):
        cmd = Command(1, 1, 700, 0, 0, 0)
        counts, pcm, peak = trace(CountingRoom(), 1, [(63, cmd), (64, cmd), (64, cmd)], 128, 64)
        self.assertEqual(pcm, bytes(63 * 4) + bytes([1] * 4 + [3] * 256))
        self.assertEqual(peak, 3)
        self.assertEqual([c["slots"] for c in counts], [74, 84])
        for bad in ([(128, cmd)], [(2, cmd), (1, cmd)], [(-1, cmd)]):
            with self.assertRaises(ValueError):
                trace(CountingRoom(), 1, bad, 128, 64)

    def test_voice_sweep_grows_requested_work_instead_of_stealing(self):
        for n in (1, 8, 12, 64):
            name, _, events, frames, _ = list(workloads(n, None))[-1]
            self.assertEqual(name, "Dense steps")
            self.assertEqual(len(events), n)
            self.assertEqual({position for position, _ in events}, {0})
            self.assertGreater(frames, 32000 * .105)
