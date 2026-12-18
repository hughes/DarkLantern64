"""Meridian's ROM detail package, gutter continuity and display-safe cache."""
from hashlib import sha256
import json
from pathlib import Path
import tempfile
import unittest
from zlib import crc32

from PIL import Image

from tools import cook_lighting, meridian_pages as pages, meridian_surfaces


class MeridianPageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory(prefix="meridian-pages-")
        cls.addClassCleanup(tmp.cleanup)
        cls.root = Path(tmp.name)
        cls.bin = cls.root / "meridian.pages"
        cls.header = cls.root / "meridian_page_data.h"
        cls.report = cls.root / "generated/texture_report.json"
        cls.report.parent.mkdir()
        patches = {p.name: p for p in meridian_surfaces.transport_receivers()}
        cls.specs = []
        for name in pages.SURFACES:
            uri = f"meridian/{name}.png"
            w, h = patches[name].size
            cls.specs.append(dict(uri=uri, format="CI8", width=w, height=h,
                                  source_sha256=sha256((pages.CONTENT/uri).read_bytes()).hexdigest()))
        cls.report.write_text(json.dumps(dict(textures=cls.specs)))
        cls.meta = pages.write_pages(cls.root, cls.header, cls.bin)
        pages.write_focus(cls.root/"meridian_focus_data.h", cls.meta)
        cls.raw = cls.bin.read_bytes()

    def test_fixed_stride_and_every_crc_match_the_packaged_bytes(self):
        self.assertEqual(set(pages.SURFACES), {p.name for p in meridian_surfaces.transport_receivers()})
        self.assertEqual(len(self.raw), 44*16*3072)
        self.assertEqual(self.meta["sha256"], sha256(self.raw).hexdigest())
        self.assertEqual([x["offset"] for x in self.meta["surfaces"]], [i*16*3072 for i in range(44)])
        self.assertEqual([x["transposed"] for x in self.meta["surfaces"]], [s["width"]==32 for s in self.specs])
        expected = [crc32(self.raw[p:p+3072]) for p in range(0, len(self.raw), 3072)]
        self.assertEqual(self.meta["page_crc32"], expected)
        header = self.header.read_text()
        self.assertTrue(all(f"0x{crc:08x}u" in header for crc in expected))

    def test_every_overlap_matches_in_color_and_lighting_reference(self):
        for surface, spec in enumerate(self.specs):
            width, height = spec["width"], spec["height"]
            portrait = width == 32
            w, h = (117, 245) if portrait else (245, 117)
            colors = {}
            for page in range(16):
                record = pages.PAGE.unpack_from(self.raw, (surface*16+page)*3072)
                row, col = divmod(page, 4)
                for i, code in enumerate(record[0]):
                    t, s = divmod(i, 64)
                    x, y = (col*29+t-1, row*61+s-1) if portrait else (col*61+s-1, row*29+t-1)
                    p = min(w-1, max(0, x)), min(h-1, max(0, y))
                    color, ref = record[1+code], record[257+code]
                    self.assertEqual(color & 1, 1)
                    self.assertLess(ref, width*height)
                    self.assertEqual(colors.setdefault(p, (color, ref)), (color, ref))
                    # The representative must be local, even for the portrait clock.
                    v, u = divmod(ref, width)
                    self.assertLess(abs(u/(width-1)-p[0]/(w-1)), .105)
                    self.assertLess(abs(v/(height-1)-p[1]/(h-1)), .105)
            self.assertEqual(len(colors), w*h)
            with Image.open(pages.CONTENT/spec["uri"]) as image:
                reference = image.resize((w, h), Image.Resampling.LANCZOS)
            error = sum((((rgba >> shift) & 31)*255/31-value)**2
                        for point, (rgba, _) in colors.items()
                        for shift, value in zip((11, 6, 1), reference.getpixel(point)))
            self.assertLess((error/(w*h*3))**.5, 8, spec["uri"])

    def test_missing_duplicate_and_stale_receivers_do_not_publish(self):
        first, *others = self.specs
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            report = folder / "generated/texture_report.json"
            report.parent.mkdir()
            for specs in (others, [first, *self.specs], [dict(first, source_sha256="0"*64), *others],
                          [dict(first, format="RGBA16"), *others], [dict(first, width=32), *others]):
                report.write_text(json.dumps(dict(textures=specs)))
                with self.assertRaises(ValueError):
                    pages.write_pages(folder, folder/"data.h", folder/"data.bin")
                self.assertFalse((folder/"data.h").exists() or (folder/"data.bin").exists())

    def test_bounded_io_lru_framebuffer_pins_and_corrupt_page_fallback(self):
        compiler, env, _ = cook_lighting.host_compiler()
        src = pages.CONTENT.parent / "src"
        exe = self.root / "cache.exe"
        cook_lighting.run([compiler, *cook_lighting.FLAGS, "-I"+str(self.root), "-I"+str(src),
                           src/"meridian_pages.c", src/"mission.c", Path(__file__).with_name("meridian_pages.c"),
                           "-lm", "-o", exe], env)
        cook_lighting.run([exe, self.bin], env)

    def test_camera_targets_every_receiver_and_prefetches_through_open_gate(self):
        compiler, env, _ = cook_lighting.host_compiler()
        src = pages.CONTENT.parent / "src"
        exe = self.root / "focus.exe"
        cook_lighting.run([compiler,*cook_lighting.FLAGS,"-I"+str(self.root),"-I"+str(src),
                           src/"meridian_pages.c",src/"mission.c",
                           Path(__file__).with_name("meridian_focus.c"),"-lm","-o",exe],env)
        cook_lighting.run([exe,self.bin],env)
