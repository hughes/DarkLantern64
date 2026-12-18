"""Round-trip the ROM row encoder against the actual Meridian movie decoder."""
from array import array
from pathlib import Path
import tempfile
import unittest

from PIL import Image

from tools import cook_lighting, meridian_movie


HOST = r"""
#include <stdint.h>
#include <stdio.h>
#include <unistd.h>
enum { SCREEN_W=320, VIEW_TOP=27, VIEW_BOTTOM=192 };
typedef struct { void *buffer; int stride; } surface_t;
#define debugf printf
#define write(fd, data, length) fwrite(data, 1, length, stdout)
#include "meridian_movie.inc"

int main(int argc, char **argv) {
    if (argc != 2) return 1;
    FILE *input = fopen(argv[1], "rb");
    if (!input) return 2;
    static uint16_t pixels[240][328];
    surface_t display = {pixels, sizeof pixels[0]};
    for (int id = 1; id <= 2; ++id) {
        if (fread(pixels, sizeof pixels, 1, input) != 1) return 3;
        meridian_movie_frame(&display, id);
    }
    return fclose(input);
}
"""


class MovieTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory(prefix="meridian-movie-")
        cls.addClassCleanup(tmp.cleanup)
        folder = Path(tmp.name)
        cls.log = folder / "tour.log"
        cls.output = folder / "frames"
        source, exe, raw = folder / "encode.c", folder / "encode.exe", folder / "input.bin"
        source.write_text(HOST, encoding="ascii")
        compiler, env, _ = cook_lighting.host_compiler()
        cook_lighting.run([compiler, *cook_lighting.FLAGS, "-I" + str(cook_lighting.ROOT / "src"),
                           source, "-o", exe], env)
        # All RGB555 colours, long repeated runs, both signs of every short
        # delta, and a worst-case all-literals frame with alternating coverage.
        colors = list(range(32768))
        for step in meridian_movie.STEPS:
            colors.extend([16384, 16384 + step, 16384])
        colors.extend([0] * (320*165-len(colors)))
        cls.frames = [colors, [32767, 0] * (160*165)]
        with raw.open("wb") as stream:
            for frame in cls.frames:
                for y in range(240):
                    start = (y-27)*320
                    row = frame[start:start+320] if 27 <= y < 192 else [1]*320
                    array("H", [2*p+(i & 1) for i, p in enumerate(row)] + [65535]*8).tofile(stream)
        cls.lines = cook_lighting.run([exe, raw], env).stdout.splitlines()

    def test_host_round_trip(self):
        self.assertLess(max(map(len, self.lines)), 1000)
        self.log.write_bytes(("DL64 unrelated\r\n" + "\r\n".join(self.lines) + "\r\n").encode())
        paths = meridian_movie.decode(self.log, 2, self.output)
        self.assertEqual([p.name for p in paths], ["frame-0001.png", "frame-0002.png"])
        for path, frame in zip(paths, self.frames, strict=True):
            with Image.open(path) as image:
                self.assertEqual(image.size, (320, 165))
                self.assertEqual(image.tobytes(), bytes(((p >> shift) & 31) * 255 // 31
                                                       for p in frame for shift in (10, 5, 0)))

    def test_broken_streams_rejected_before_publication(self):
        lines = self.lines
        # A complete black row in place of the first still has the right length.
        altered = lines[1][:9] + '0' * 20
        broken = self.output / "broken"
        for bad in (lines[:-1], lines + lines[:1], lines[1:], lines[:2] + lines[1:],
                    lines[:1] + [altered] + lines[2:], lines[:1] + lines[2:]):
            self.log.write_bytes(("\n".join(bad) + "\n").encode())
            with self.assertRaises(ValueError):
                meridian_movie.decode(self.log, 2, broken)
            self.assertFalse(list(broken.glob("*.png")))

    def test_short_literal_invalid_delta_and_row_lengths(self):
        for data in (b"w", b"w??", b"w? ", b"2", b"0"*21, b"0"*19, b"?"*961):
            with self.subTest(data=data), self.assertRaises(ValueError):
                meridian_movie._row(data)
