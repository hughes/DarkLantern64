"""Exact color matching for indexed ROM textures."""
import unittest

from PIL import Image

from tools import cook_textures


class TexturePaletteTests(unittest.TestCase):
    def test_explicit_ties_follow_first_unique_color(self):
        # Red 8 is equidistant from red 16 and black. The first two
        # authored colors snap to the same RGB555 palette entry.
        pixels = [(8, 0, 0, 255), (0, 0, 0, 255), (16, 0, 0, 255), (8, 0, 0, 255)]
        image = Image.new("RGBA", (4, 1))
        result, _ = cook_textures._palette_image(image, pixels, 16, ["#100000", "#110000", "#000000"])
        self.assertEqual(list(result.getdata()), [0, 1, 0, 0])

    def test_reduced_palettes_match_exhaustive_search_with_transparency(self):
        pixels = [cook_textures._rgb555((x * 8, y * 8, (x ^ y) * 8)) + (255,)
                  for x in range(32) for y in range(10)]
        pixels[0] = (0, 0, 0, 0)
        for size in (16, 256):
            with self.subTest(size=size):
                result, info = cook_textures._palette_image(Image.new("RGBA", (32, 10)), pixels, size)
                palette = result.getpalette()
                entries = range(1, info["palette_unique_colors"])
                expected = [0 if not p[3] else min(entries, key=lambda i:
                            sum((p[c] - palette[i*3+c])**2 for c in range(3))) for p in pixels]
                self.assertEqual(list(result.getdata()), expected)
