"""Check the sweep log contract without launching an emulator."""
import unittest

from tools import profile_lantern as sweep


def records():
    rows = ["DL64 unrelated"]
    for mode, size in (("Vertex", 4096), ("CI4", 1056), ("CI8", 2560)):
        for frame in range(180):
            evaluation = 0 if mode == "Vertex" or frame % 20 else 500
            rows.append(f"DL64 lantern_sample mode={mode} frame={frame} work={(frame+1)*46875} "
                        f"elapsed=9375000 binds=1 bytes={size} eval={evaluation}")
    rows.append("DL64 lantern_sweep_complete")
    return rows


class SweepTests(unittest.TestCase):
    def test_all_samples_contribute_to_mode_totals_and_tail_times(self):
        modes = sweep.parse_sweep("\r\n".join(records()))
        self.assertEqual(list(modes), ["Vertex", "CI4", "CI8"])
        self.assertEqual(modes["CI4"]["logical_upload_bytes"], 1056 * 180)
        self.assertEqual(modes["CI8"]["wall_binds"], 180)
        self.assertEqual(modes["CI8"]["palette_eval_ticks"], 9 * 500)
        self.assertEqual(modes["Vertex"]["palette_eval_frames"], 0)
        self.assertEqual(modes["CI8"]["elapsed"]["average_ms"], 200)
        work = modes["Vertex"]["work"]
        self.assertEqual((work["average_ms"], work["p95_ms"], work["p99_ms"], work["max_ms"]),
                         (90.5, 171, 179, 180))

    def test_missing_reordered_and_repeated_records_fail(self):
        lines = records()
        for bad in (lines[:-1], lines[:-2] + lines[-1:], lines + lines[-1:],
                    lines[:10] + lines[9:], lines[:25] + lines[26:27] + lines[25:26] + lines[27:]):
            with self.assertRaises(ValueError):
                sweep.parse_sweep("\n".join(bad))

    def test_inconsistent_bind_sizes_and_timing_fail(self):
        text = "\n".join(records())
        for old, new in (("bytes=1056", "bytes=1024"), ("binds=1", "binds=0"), ("eval=0", "eval=1"),
                         ("elapsed=9375000", "elapsed=120"), ("frame=0", "frame=-1")):
            with self.subTest(field=old), self.assertRaises(ValueError):
                sweep.parse_sweep(text.replace(old, new, 1))
