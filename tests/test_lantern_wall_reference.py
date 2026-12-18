"""Check the lighting inputs before response quantization."""
import math
import unittest

from tools import lantern_wall_reference as wall


class LanternWallReferenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.layers = wall.bake()

    def test_lamps_have_separate_colors_and_spatial_influence(self):
        base, left, right = self.layers
        for layer in self.layers:
            self.assertEqual(len(layer), 64*32)
            self.assertTrue(all(len(pixel) == 3 and all(math.isfinite(c) and c >= 0 for c in pixel)
                                for pixel in layer))
        for lamp, side, dominant in ((left, 0, 0), (right, 1, 2)):
            channels = tuple(map(sum, zip(*lamp)))
            self.assertEqual(channels[dominant], max(channels))
            halves = [sum(sum(pixel) for p, pixel in enumerate(lamp) if p % 64 // 32 == half)
                      for half in range(2)]
            self.assertGreater(halves[side], 5 * halves[1-side])
        peak = max(sum(channel) for samples in zip(base, left, right) for channel in zip(*samples))
        self.assertLess(peak, 1.0)

    def test_equal_off_colors_can_require_different_response_indices(self):
        base, left, _ = self.layers

        def rgb555(pixel):
            return tuple(round(31 * math.sqrt(c)) for c in pixel)

        responses = {}
        for off, contribution in zip(base, left):
            on = rgb555(a+b for a, b in zip(off, contribution))
            responses.setdefault(rgb555(off), set()).add(on)
        self.assertTrue(any(len(group) > 1 for group in responses.values()))

    def test_non_square_texels_keep_the_same_physical_wall(self):
        # A 32 by 32 bake should average adjacent horizontal samples in
        # linear space, preserving the panel's full extent and orientation.
        for full, reduced in zip((*self.layers, wall.albedo()), (*wall.bake(32, 32), wall.albedo(32, 32))):
            self.assertEqual(len(reduced), 32*32)
            for p, pixel in enumerate(reduced):
                for a, b, c in zip(full[2*p], full[2*p+1], pixel):
                    self.assertAlmostEqual((a+b)/2, c, places=12)

    def test_invalid_dimensions(self):
        for size in [(0, 32), (64, -1), (True, 32), (1.5, 1)]:
            with self.subTest(size=size), self.assertRaises(ValueError):
                wall.bake(*size)
