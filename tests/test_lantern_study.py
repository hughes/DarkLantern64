"""Offline lantern comparisons with analytic errors and the real wall bake."""
import hashlib
import json
import math
from pathlib import Path
import tempfile
import unittest

from PIL import Image
from tools import lantern_study as study


class LanternStudyTests(unittest.TestCase):
    def test_reference_blends_before_square_root_and_clamps_highlights(self):
        layers = ([(0, 0.25, 1)], [(1, 0, 0)], [(0, 1, 1)])
        self.assertEqual(study.reference_frame(layers, 1, 3), bytes([128, 255, 255]))

    def test_rgb5_bit_replication_and_index_order(self):
        # 1/4 linear maps to 16/31, replicated to 132 on the 8-bit scale.
        table = [(0,) * 9, (1024, 0, 0, 0, 4096, 0, 0, 0, 4096)]
        frame = study.indexed_frame(bytes([1, 0]), table, 4, 1)
        self.assertEqual(frame, bytes([132, 255, 132, 0, 0, 0]))

    def test_one_interior_error_affects_four_of_forty_edges(self):
        target = {(a, b): bytes([a + b] * 3) for a, b in study.STATES}
        actual = dict(target)
        actual[1, 3] = bytes([11] * 3)
        result = study.metrics(target, actual)
        self.assertEqual(result["train_rmse"], 0)
        self.assertAlmostEqual(result["held_out_rmse"], 7 / math.sqrt(21), places=5)
        self.assertEqual(result["rmse"], 7 / 5)
        self.assertEqual(result["worst_state"], dict(weights=(1, 3), rmse=7))
        self.assertAlmostEqual(result["temporal_rmse"], 7 * math.sqrt(4 / 40), places=5)

    def test_constant_bias_does_not_count_as_dimming_error(self):
        target = {(a, b): bytes([a, b, a + b]) for a, b in study.STATES}
        actual = {key: bytes(v + 2 for v in rgb) for key, rgb in target.items()}
        result = study.metrics(target, actual)
        self.assertEqual(result["rmse"], 2)
        self.assertEqual(result["temporal_rmse"], 0)

    def test_wall_report_identifies_inputs_and_counts_actual_payloads(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "study"
            study.run(output)
            report = json.loads((output / "metrics.json").read_bytes())
            for name, digest in report["source_sha256"].items():
                path = Path(study.__file__).with_name(name)
                self.assertEqual(digest, hashlib.sha256(path.read_bytes()).hexdigest())
            image = output / "comparison.png"
            self.assertEqual(report["comparison_sha256"], hashlib.sha256(image.read_bytes()).hexdigest())
            with Image.open(image) as png:
                png.verify()
            self.assertEqual(report["grid_states"], 25)
            self.assertEqual(report["held_out_states"], 21)
            for fmt, indices, table, palette in (("ci4", 1024, 288, 32), ("ci8", 2048, 4608, 512)):
                for method in ("rgb", "response"):
                    result = report["results"][fmt + "_" + method]
                    self.assertEqual(result["bytes"], dict(
                        packed_indices=indices, q12_table=table, static_payload=indices + table,
                        rgba16_palette=palette, tmem_with_tlut_reservation=indices + 2048))
                    self.assertEqual(len(result["view_rmse"]), 5)
                    self.assertGreater(result["held_out_rmse"], 0)
                    self.assertGreaterEqual(result["worst_state"]["rmse"], result["rmse"])
