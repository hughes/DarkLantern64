"""Exercise the shared chamber cache without a host compiler or ROM build."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from tools import meridian_assets as assets


class MeridianAssetsTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(mock.patch.object(assets, "ROOT", self.root))
        self.compiler = self.enterContext(mock.patch.object(
            assets.cook_lighting, "host_compiler", return_value=(None, None, {"sha256": "cc"})))
        self.cooked = self.root / "cooked"
        self.generated = self.cooked / "generated"
        self.generated.mkdir(parents=True)
        self.cache = self.root / "build/meridian-assets-cache"
        for name in assets._SCRIPTS:
            self.write("tools/" + name + ".py")
        for name in assets._WORKER:
            self.write("src/" + name)
        for name in ("lantern.bin", "lantern.json", "transport.bin", "transport.json"):
            self.write("content/meridian-archive/" + name)
        self.write("content/meridian.json")
        self.write("content/assets/guard/guard.character.json")
        self.write("cooked/texture.png")
        self.write("cooked/generated/texture_report.json", dict(textures=[dict(png_path="texture.png")]))
        self.write("cooked/generated/lighting_report.json", dict(recipe=dict(header_sha256="standalone")))
        self.write("cooked/generated/level_report.json", dict(source_sha256="level", dependencies=[
            dict(uri="assets/guard/guard.character.json"), dict(uri="code:src/enemy_types.def")]))
        self.cook = self.enterContext(mock.patch.object(assets, "_cook", side_effect=self.fake_cook))

    def write(self, name, value=None):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value) if value is not None else name)

    @staticmethod
    def fake_cook(cooked, stage, grade, window, hybrid=False):
        for name in (*assets._BASE, *assets._TAIL):
            (stage / name).write_bytes(f"{grade}/{name}".encode())
        if window:
            (stage / "meridian_glass_data.h").write_bytes(b"glass")
        if hybrid:
            (stage / "meridian.nave").write_bytes(b"nave")
        return (dict(grid=[4, 4], surfaces=[dict(name="rose")]), dict(bytes=16),
                dict(grade=grade), dict(vertices=20) if window else None)

    def prepare(self, tag="play", grade=1, window=True, clean=False, hybrid=False):
        work = self.root / tag
        return assets.prepare(self.cooked, work, work / "catalog", grade, window, clean=clean, hybrid=hybrid)

    def test_nave_table_is_hybrid_only_and_corruption_invalidates_the_set(self):
        normal = self.prepare()
        self.assertNotIn("meridian.nave", [p.name for p in normal[0]])
        outputs, *_ = self.prepare("static", hybrid=True)
        self.assertEqual(outputs[-1], self.root / "static/catalog/romfs/meridian.nave")
        self.assertEqual(outputs[-1].read_bytes(), b"nave")
        self.prepare("static-repeat", hybrid=True)
        self.assertEqual(self.cook.call_count, 2)
        table, = self.cache.glob("*/meridian.nave")
        table.write_bytes(b"wrong")
        self.prepare("static", hybrid=True)
        self.assertEqual(table.read_bytes(), b"nave")
        self.assertEqual(self.cook.call_count, 3)

    def test_share_across_tags_and_restore_full_package_in_order(self):
        outputs, *reports = self.prepare()
        expected = ["meridian_sparse_data.h", "meridian.sparse", "meridian_metal_data.h",
                    "meridian_fade_data.h", "meridian.fades", "meridian_glass_data.h",
                    "archive_data.h", "archive_props.h", "lantern_data.h", "meridian_page_data.h",
                    "meridian.pages", "meridian_page_geometry.h", "meridian_focus_data.h"]
        self.assertEqual([p.name for p in outputs], expected)
        restored, *cached_reports = self.prepare("sweep")
        self.assertEqual(reports, cached_reports)
        for a, b in zip(outputs, restored, strict=True):
            where = self.root / "sweep"
            if not a.name.endswith(".h"):
                where /= "catalog/romfs"
            self.assertEqual(b, where / a.name)
            self.assertEqual(a.read_bytes(), b.read_bytes())
        # union_assets replaces catalog/romfs on every call.
        restored[1].unlink()
        restored[0].write_bytes(b"stale")
        self.prepare("sweep")
        self.assertEqual([p.read_bytes() for p in outputs], [p.read_bytes() for p in restored])
        self.cook.assert_called_once()

    def test_grade_window_clean_and_damage(self):
        plain = self.prepare(grade=0, window=False)
        self.assertIsNone(plain[-1])
        self.assertNotIn("meridian_glass_data.h", [path.name for path in plain[0]])
        cache, = self.cache.iterdir()
        for name in ("archive_data.h", "meridian.pages", "reports.json", "manifest.json"):
            with self.subTest(name=name):
                victim = cache / name
                if name == "meridian.pages":
                    victim.unlink()
                else:
                    victim.write_bytes(b"damaged")
                self.cook.reset_mock()
                self.assertEqual(self.prepare(grade=0, window=False), plain)
                self.assertEqual(self.prepare(grade=0, window=False), plain)
                self.cook.assert_called_once()
        self.cook.reset_mock()
        self.prepare(grade=0)
        self.prepare(grade=1)
        self.prepare(grade=1, clean=True)
        self.prepare(grade=2, clean=True)
        self.prepare(grade=2)
        self.assertEqual(self.cook.call_count, 5)

    def test_recipe_inputs_and_unrelated_edits(self):
        self.prepare()
        self.write("src/render.c")
        self.write("src/main.c")
        self.write("cooked/generated/demo_level.h")
        self.write("cooked/generated/lighting_report.json",
                   dict(recipe=dict(header_sha256="standalone", sources={"src/render.c": "new"})))
        self.prepare()
        self.cook.assert_called_once()
        for name in ("content/meridian.json", "content/assets/guard/guard.character.json",
                     "content/meridian-archive/transport.bin", "cooked/texture.png",
                     "src/meridian_archive.c", "src/render_shading.h", "tools/meridian_fades.py"):
            with self.subTest(name=name):
                self.cook.reset_mock()
                self.write(name, "changed")
                self.prepare()
                self.cook.assert_called_once()
        self.cook.reset_mock()
        self.write("cooked/generated/lighting_report.json", dict(recipe=dict(header_sha256="new")))
        self.prepare()
        self.compiler.return_value = (None, None, {"sha256": "new"})
        self.prepare()
        with mock.patch.object(assets.cook_lighting, "FLAGS", ["-O0"]):
            self.prepare()
        with mock.patch.dict(os.environ, CPATH="new-include-path"):
            self.prepare()
        with mock.patch.object(assets.PIL, "__version__", "other"):
            self.prepare()
        self.assertEqual(self.cook.call_count, 5)

    def test_failure_or_changed_inputs_never_publish(self):
        self.cook.side_effect = ValueError("bake failed")
        with self.assertRaisesRegex(ValueError, "bake failed"):
            self.prepare()

        def changing(*args):
            reports = self.fake_cook(*args)
            self.write("src/game.c", "changed during cook")
            return reports

        self.cook.side_effect = changing
        with self.assertRaisesRegex(ValueError, "changed during"):
            self.prepare()
        self.assertFalse(self.cache.exists())
        self.assertEqual(list((self.root / "play").iterdir()), [])


if __name__ == "__main__":
    unittest.main()
