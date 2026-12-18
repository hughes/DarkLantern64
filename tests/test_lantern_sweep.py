"""Check the sweep log contract without launching an emulator."""
import unittest

from tools import profile_lantern as sweep


def records(*, patches=1, per_corner=False):
    rows = ["DL64 unrelated"]
    for mode, size in (("Vertex", 4096), ("CI4", 1056 if patches == 1 else 1152),
                       ("CI8", 2560 if patches == 1 else 3200)):
        binds = 1 if mode == "Vertex" else patches
        counts = (1920, 1152) if per_corner else (299, 146)
        for frame in range(180):
            evaluation = 0 if mode == "Vertex" or frame % 20 else 500
            changed = frame > 0 and frame % 20 == 0
            responses = counts[0 if mode == "Vertex" else 1] if changed else 0
            rows.append(f"DL64 lantern_sample mode={mode} frame={frame} work={(frame+1)*46875} "
                        f"elapsed=9375000 binds={binds} bytes={size} eval={evaluation} upload=200 "
                        f"relight={4000 if changed else 0} responses={responses} lighting=5000 audio=100")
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

    def test_wait_upload_lighting_and_active_palette_distributions(self):
        modes = sweep.parse_sweep("\n".join(records()))
        self.assertIsNone(modes["Vertex"]["palette_eval"])
        ci8 = modes["CI8"]
        self.assertEqual(ci8["display_wait"]["average_ms"], 109.5)
        self.assertEqual(ci8["palette_eval"]["samples"], 9)
        self.assertEqual(ci8["work_over_budget_frame_indices"], list(range(33, 180)))
        changes = ci8["lamp_changes"]
        self.assertEqual(changes["frame_indices"], list(range(20, 180, 20)))
        self.assertEqual(changes["responses_per_frame"], 146)
        self.assertEqual(changes["palette_eval"]["samples"], 8)
        self.assertEqual(changes["work"]["average_ms"], 91)
        for phase, ticks in (("relight", 4000), ("lighting", 5000), ("upload", 200), ("audio", 100)):
            self.assertAlmostEqual(changes[phase]["average_ms"], ticks / 46875)

    def test_exact_budget_is_allowed_and_overruns_include_unchanged_frames(self):
        lines = records()
        for i in range(1, 34):
            elapsed = 1562501 if i in (8, 21) else 1562500
            lines[i] = lines[i].replace("elapsed=9375000", f"elapsed={elapsed}")
        vertex = sweep.parse_sweep("\n".join(lines))["Vertex"]
        self.assertEqual(vertex["over_budget_frame_indices"], [7, 20, *range(33, 180)])

    def test_two_patches_share_one_vertex_material_and_need_two_indexed_binds(self):
        text = "\n".join(records(patches=2, per_corner=True))
        modes = sweep.parse_sweep(text, patches=2, per_corner=True)
        for mode, size, binds, count in (("Vertex", 4096, 1, 1920), ("CI4", 1152, 2, 1152),
                                         ("CI8", 3200, 2, 1152)):
            self.assertEqual(modes[mode]["wall_binds"], binds * 180)
            self.assertEqual(modes[mode]["logical_upload_bytes"], size * 180)
            self.assertEqual(modes[mode]["lamp_changes"]["responses_per_frame"], count)
        with self.assertRaisesRegex(ValueError, "wall bind"):
            sweep.parse_sweep(text, per_corner=True)
        with self.assertRaisesRegex(ValueError, "vertex relight"):
            sweep.parse_sweep(text, patches=2)

    def test_profile_and_sweep_ticks_must_agree_after_warmup(self):
        text = "\n".join(records())
        samples = [(1, 1)] * 60 + [(n * 46875, 9375000) for n in range(1, 181)] * 3
        sweep.parse_sweep(text, profile_samples=samples)
        samples[-1] = (1, 2)
        with self.assertRaisesRegex(ValueError, "disagrees with profile at CI8 frame 179"):
            sweep.parse_sweep(text, profile_samples=samples)

    def test_missing_reordered_and_repeated_records_fail(self):
        lines = records()
        for bad in (lines[:-1], lines[:-2] + lines[-1:], lines + lines[-1:],
                    lines[:10] + lines[9:], lines[:25] + lines[26:27] + lines[25:26] + lines[27:]):
            with self.assertRaises(ValueError):
                sweep.parse_sweep("\n".join(bad))

    def test_inconsistent_bind_sizes_and_timing_fail(self):
        text = "\n".join(records())
        for old, new in (("bytes=1056", "bytes=1024"), ("binds=1", "binds=0"), ("eval=0", "eval=1"),
                         ("eval=500", "eval=0"), ("upload=200", "upload=0"), ("relight=0", "relight=1"),
                         ("audio=100", "audio=45000"),
                         ("relight=4000", "relight=5001"), ("responses=299", "responses=298"),
                         ("elapsed=9375000", "elapsed=120"), ("frame=0", "frame=-1")):
            with self.subTest(field=old), self.assertRaises(ValueError):
                sweep.parse_sweep(text.replace(old, new, 1))
