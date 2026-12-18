"""Validate paired archive reports and the offline viewer payload without Ares."""
import base64
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from PIL import Image

from tools.archive_review import write_review


class ArchiveReviewTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.report = self.root / "captures-archive.json"
        self.output = self.root / "review/index.html"

    def pair(self, index=0, **options):
        view = dict(shot="Desk", desk=1, pier=4, animation_time=index/12,
                    position=[index, 0, 2], yaw=180, pitch=10)
        view.update(options)
        pair = []
        for side in (0, 1):
            ident = f"archive-{index}-{side}"
            image = self.root / (ident + ".png")
            Image.new("RGB", (320, 240), (128, index, side*255)).save(image)
            pair.append(dict(image=str(image), sha256=hashlib.sha256(image.read_bytes()).hexdigest(),
                             view=dict(view, id=ident, transport=bool(side))))
        return pair

    def write(self, captures):
        self.report.write_text(json.dumps(dict(captures=captures, rom_sha256="a"*64)), encoding="utf-8")
        return write_review(self.report, self.output)

    def test_original_pngs_and_matched_controls_survive_repeated_shots(self):
        captures = self.pair() + self.pair(1, motion=True, desk=3) + self.pair(2, motion=True, pier=0)
        html = self.write(captures).read_text(encoding="utf-8")
        self.assertNotIn(self.root.name, html)
        data = json.loads(html.split('id="captures">')[1].split("</script>")[0])
        self.assertEqual(data["report"], hashlib.sha256(self.report.read_bytes()).hexdigest())
        self.assertEqual(data["rom"], "a"*64)
        self.assertEqual([(f["motion"], f["desk"], f["pier"]) for f in data["frames"]],
                         [(False, 25, 100), (True, 75, 100), (True, 25, 0)])
        for index, frame in enumerate(data["frames"]):
            for offset, key in enumerate(("original", "relit")):
                prefix, raw = frame[key].split(",")
                self.assertEqual(prefix, "data:image/png;base64")
                self.assertEqual(base64.b64decode(raw), Path(captures[index*2+offset]["image"]).read_bytes())

    def test_shot_cannot_end_embedded_data(self):
        name = 'Desk </script><script>alert("test")</script>'
        html = self.write(self.pair(shot=name)).read_text(encoding="utf-8")
        self.assertNotIn(name, html)
        self.assertNotIn("<script>alert", html)
        frames = json.loads(html.split('id="captures">')[1].split("</script>")[0])["frames"]
        self.assertEqual(frames[0]["shot"], name)

    def test_missing_reversed_or_duplicate_captures_fail(self):
        pair = self.pair()
        for captures in ([], pair[:1], pair[::-1], pair+pair):
            with self.assertRaises(ValueError):
                self.write(captures)

    def test_every_field_except_id_and_transport_must_match(self):
        for field, value in (("position", [0, 1, 2]), ("yaw", 15), ("pitch", 11), ("animation_time", .01),
                             ("shot", "Wall"), ("desk", 0), ("pier", 2), ("motion", True), ("extra", 1)):
            pair = self.pair()
            pair[1]["view"][field] = value
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "mismatched views"):
                self.write(pair)

    def test_invalid_metadata_even_on_matching_views_fails(self):
        for options in (dict(desk=True), dict(pier=-1), dict(desk=5), dict(pier=2.5),
                        dict(motion=1), dict(shot=""), dict(yaw=float("inf")), dict(position=[0, 1])):
            with self.subTest(options=options), self.assertRaises(ValueError):
                self.write(self.pair(**options))

    def test_altered_or_wrong_size_images_cannot_replace_an_existing_review(self):
        pair = self.pair()
        previous = self.write(pair).read_bytes()
        image = Path(pair[1]["image"])
        Image.new("RGB", (640, 480)).save(image)
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            self.write(pair)
        pair[1]["sha256"] = hashlib.sha256(image.read_bytes()).hexdigest()
        with self.assertRaisesRegex(ValueError, "320×240"):
            self.write(pair)
        self.assertEqual(self.output.read_bytes(), previous)
