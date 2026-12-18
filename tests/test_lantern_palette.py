"""Offline transport palette tests. No SDK or emulator required."""
import unittest

from tools.lantern_palette import fit, fit_rgb


BLACK = (0.0, 0.0, 0.0)
WARM = (0.5, 0.25, 0.125)


class LanternPaletteTests(unittest.TestCase):
    def test_equal_dark_and_both_on_but_different_under_one_lamp(self):
        # Symmetric relief: two texels with identical base and total radiance
        # face opposite lamps. Relighting a single RGB group loses the shadow.
        layers = ([BLACK] * 4, [WARM, BLACK] * 2, [BLACK, WARM] * 2)
        indices, table = fit(layers, 16)
        self.assertNotEqual(indices[0], indices[1])
        self.assertEqual(indices[:2], indices[2:])
        self.assertEqual(table[indices[0]], BLACK + WARM + BLACK)
        self.assertEqual(table[indices[1]], BLACK + BLACK + WARM)

        baseline, rgb = fit_rgb(layers, 16)
        self.assertEqual(len(set(baseline)), 1)
        half = tuple(c / 2 for c in WARM)
        self.assertEqual(rgb[baseline[0]], BLACK + half + half)

    def test_rgb_uses_both_on_and_preserves_unclipped_coefficients(self):
        layers = ([WARM] * 3, [WARM, BLACK, WARM], [BLACK, BLACK, WARM])
        indices, table = fit_rgb(layers, 16)
        self.assertEqual(len(set(indices)), 3)
        self.assertEqual(table[indices[2]], WARM * 3)

    def test_average_linear_response_weights_repeated_texels(self):
        layers = ([BLACK, BLACK, WARM, BLACK], [WARM] * 4, [BLACK] * 4)
        quarter = tuple(c / 4 for c in WARM)
        for train in (fit, fit_rgb):
            self.assertEqual(train(layers, 1), (bytes(4), [quarter + WARM + BLACK]))

    def test_deterministic_unpacked_indices_and_full_tables(self):
        gray = [(x / 255,) * 3 for x in range(256)]
        layers = (gray, [BLACK] * 256, [BLACK] * 256)
        for count in (16, 256):
            with self.subTest(count=count):
                result = fit(layers, count)
                self.assertEqual(result, fit(layers, count))
                indices, table = result
                self.assertIsInstance(indices, bytes)
                self.assertEqual(len(indices), 256)
                self.assertEqual(set(indices), set(range(count)))
                self.assertEqual(len(table), count)
                self.assertTrue(all(len(row) == 9 for row in table))
                if count == 256:
                    self.assertEqual([table[i][:3] for i in indices], gray)

    def test_constant_tile_and_padding(self):
        indices, table = fit(([BLACK], [WARM], [BLACK]), 256)
        self.assertEqual(indices, bytes(1))
        self.assertEqual(table, [BLACK + WARM + BLACK] + [(0.0,) * 9] * 255)

    def test_rejects_bad_shape_range_and_index_width(self):
        for layers in (([], [], []), ([BLACK], [WARM]), ([BLACK], [WARM], [BLACK] * 2),
                       ([(1, 1)], [BLACK], [BLACK]), ([(float("nan"), 0, 0)], [BLACK], [BLACK]),
                       ([(1.01, 0, 0)], [BLACK], [BLACK])):
            with self.subTest(layers=layers), self.assertRaises(ValueError):
                fit(layers, 16)
        for count in (0, -1, 257, True, 1.5):
            with self.subTest(count=count), self.assertRaises(ValueError):
                fit(([BLACK], [BLACK], [BLACK]), count)
