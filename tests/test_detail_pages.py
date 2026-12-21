"""Verify opt-in sprite detail pages without an N64 SDK or renderer."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import struct
import tempfile
import unittest
from zlib import crc32

from PIL import Image

from tools import cook_textures, detail_pages


class DetailPageTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.bundle = self.root / "catalog"
        self.work = self.root / "work"
        self.target = self.bundle / "romfs/detail.pages"

    def texture(self, name, size=(64, 64), base=(32, 32), fmt="RGBA16", alpha=255, flat=False):
        image = Image.new("RGBA", size, (32, 64, 128, 255))
        if not flat:
            image.putdata([((x % 2)*255, (y % 2)*255, 128, 255)
                           for y in range(size[1]) for x in range(size[0])])
        image.putpixel((0, 0), image.getpixel((0, 0))[:3] + (alpha,))
        spec = dict(uri=name+".png", width=base[0], height=base[1], format=fmt)
        image.save(self.root / spec["uri"])
        record, raw = cook_textures.prepare_texture(spec, self.root)
        png = self.work / record["png_path"]
        png.parent.mkdir(parents=True, exist_ok=True)
        png.write_bytes(raw)
        sprite = self.bundle / record["sprite_path"]
        sprite.parent.mkdir(parents=True, exist_ok=True)
        # The bundle already verified the sprite layout. This fixture only
        # needs a distinct opaque payload for the package digest check.
        sprite.write_bytes(b"sprite" + raw)
        record["sprite_sha256"] = sha256(sprite.read_bytes()).hexdigest()
        return dict(id=name, texture=spec), record

    def level(self, name, textures, mission=False):
        source = self.root / (name + ".json")
        source.write_text(json.dumps(dict(materials=[m for m, _ in textures])), encoding="utf-8")
        digest = sha256(source.read_bytes()).hexdigest()
        diagnostics = dict(identity=dict(source_file_sha256=digest),
                           mode_counts={"inline_two_state" if mission else "standalone_baked": {"models": 1}})
        content = dict(source_sha256=digest, lighting=dict(signature="1"*64, sha256="2"*64))
        if mission:
            content["mission"] = dict(sha256="3"*64, report=dict(renderer_diagnostics=diagnostics))
        else:
            content["renderer_diagnostics"] = diagnostics
        return dict(id=name, source=str(source), cooked_dir=str(self.work), content=content,
                    textures=dict(textures=[t for _, t in textures]))

    def prepare(self, *levels):
        return detail_pages.prepare(dict(levels=levels), self.bundle, self.work)

    def test_shared_sprite_indices_digests_lighting_and_exact_big_endian_texels(self):
        horizontal = self.texture("stone")
        vertical = self.texture("panel", size=(32, 64))
        small = self.texture("trim", size=(32, 16), base=(16, 16))
        a = self.level("first", [horizontal, vertical])
        b = self.level("second", [small, horizontal], mission=True)
        before = deepcopy((a, b))
        header, report = self.prepare(a, b)
        self.assertEqual(before, (a, b))
        self.assertEqual(header, self.work / "detail_pages.h")
        data = self.target.read_bytes()
        self.assertEqual(len(data), 3*4096)
        self.assertEqual(report["sha256"], sha256(data).hexdigest())
        first, second = report["levels"]
        self.assertEqual(first["materials"][0]["page"], second["materials"][1]["page"])
        self.assertEqual(first["lighting"]["source"], "standalone")
        self.assertEqual(second["lighting"]["mission_sha256"], "3"*64)
        self.assertIn("inline_two_state", second["lighting"]["modes"])
        for material, size in zip(first["materials"]+second["materials"][:1],
                                  ((64, 32), (32, 64), (32, 16)), strict=True):
            offset = 4096*material["page"]
            page = report["pages"][material["page"]]
            self.assertEqual((page["width"], page["height"]), size)
            self.assertEqual(page["offset"], offset)
            block = data[offset:offset+4096]
            with Image.open(self.root / material["uri"]) as source:
                pixels = source.resize(size, Image.Resampling.BOX)
                expected = b"".join(struct.pack(">H", (r//8)*2048+(g//8)*64+(b//8)*2+1)
                                    for r, g, b, _ in pixels.getdata())
            self.assertEqual(block, expected.ljust(4096, b"\0"))
            self.assertEqual(page["crc32"], crc32(block))
            self.assertIn(f"0x{crc32(block):08x}u", header.read_text())
            self.assertIn('"' + material["path"] + '"', header.read_text())
            self.assertEqual(material["ids"], [Path(material["uri"]).stem])
        text = header.read_bytes()
        self.prepare(b, a)
        self.assertEqual(self.target.read_bytes(), data)
        self.assertEqual(header.read_bytes(), text)

    def test_unsuitable_materials_stay_resident_and_empty_cook_clears_previous_blob(self):
        self.prepare(self.level("lit", [self.texture("opaque")]))
        self.assertTrue(self.target.is_file())
        level = self.level("unsupported", [
            self.texture("cutout", alpha=0), self.texture("blend", alpha=254),
            self.texture("palette", fmt="CI8"), self.texture("native", size=(32, 32)),
            self.texture("full", base=(64, 32)), self.texture("flat", flat=True)])
        header, report = self.prepare(level)
        self.assertFalse(self.target.exists())
        self.assertEqual(report["page_count"], 0)
        self.assertIn("#define DL_DETAIL_PAGE_COUNT 0", header.read_text())
        materials = report["levels"][0]["materials"]
        self.assertTrue(all(row["page"] is None for row in materials))
        self.assertEqual([row["status"] for row in materials],
                         ["nonopaque", "nonopaque", "indexed", "no_larger_fit",
                          "no_larger_fit", "no_extra_detail"])

    def test_linked_aliases_share_one_sprite_and_any_nonopaque_use_keeps_it_resident(self):
        tile = self.texture("stone")
        level = self.level("hall", [tile])
        alias = dict(id="column", color=[1, 1, 1, 1], texture=dict(tile[0]["texture"], uri="other.png"))
        level["content"]["resolved_catalog"] = dict(materials=[tile[0], alias])
        level["content"]["dependencies"] = [dict(uri="other.png", sha256=tile[1]["source_sha256"])]
        _, report = self.prepare(level)
        self.assertEqual(report["page_count"], 1)
        self.assertEqual(report["levels"][0]["materials"][0]["ids"], ["stone", "column"])
        alias["color"][3] = .5
        _, report = self.prepare(self.level("other", [tile]), level)
        self.assertEqual(report["page_count"], 0)
        self.assertTrue(all(row["materials"][0]["status"] == "nonopaque" for row in report["levels"]))

    def test_authored_selection_is_per_material_even_for_shared_sprites(self):
        tile = self.texture("stone")
        a = self.level("hall", [tile])
        b = self.level("vault", [tile, self.texture("wood", size=(32, 64))])
        alias = dict(tile[0], id="polished", detail=True)
        b["content"]["resolved_catalog"] = dict(materials=[tile[0], alias])
        for levels in ((a, b), (b, a)):
            _, report = detail_pages.prepare(dict(levels=levels), self.bundle, self.work, authored_only=True)
            self.assertEqual(report["page_count"], 1)
            rows = {level["id"]: level["materials"] for level in report["levels"]}
            self.assertEqual(rows["hall"][0]["status"], "resident")
            self.assertIsNone(rows["hall"][0]["page"])
            self.assertEqual(rows["vault"][0]["selected"], ["polished"])
            self.assertEqual(rows["vault"][0]["page"], 0)
            self.assertEqual(rows["vault"][1]["status"], "resident")

    def test_stale_inputs_fail_before_replacing_an_existing_package(self):
        tile = self.texture("floor")
        level = self.level("room", [tile])
        header, _ = self.prepare(level)
        old = self.target.read_bytes(), header.read_bytes()
        for file in (self.root / "floor.png", self.work / tile[1]["png_path"],
                     self.bundle / tile[1]["sprite_path"], Path(level["source"])):
            with self.subTest(file=file):
                raw = file.read_bytes()
                file.write_bytes(raw + b" ")
                with self.assertRaisesRegex(ValueError, "changed"):
                    self.prepare(level)
                self.assertEqual(old, (self.target.read_bytes(), header.read_bytes()))
                file.write_bytes(raw)
