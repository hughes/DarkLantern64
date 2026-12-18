"""Check the offline shadow study without using the console or emulator."""
import base64
import hashlib
from pathlib import Path
import tempfile
import unittest

from tools import meridian_shadow_study as study


class ShadowStudyTests(unittest.TestCase):
    def test_projection_and_triangle_union(self):
        self.assertAlmostEqual(study.project(study.FEET)[0],0)
        u,v = study.project((-2.1,1.85,0))
        self.assertAlmostEqual(u,1.85*(9.4**2+29**2)**.5/19)
        self.assertAlmostEqual(v,0)
        a,b = study.ALONG
        c,d = study.ACROSS
        corners = [(a,c),(a,d),(b,d),(b,c)]
        self.assertEqual(study.raster(corners,[0,1,2,0,2,3]),bytes([255])*2048)
        self.assertEqual(study.raster(corners,[0,1,2]),study.raster(corners,[2,1,0,0,1,2]))
        with self.assertRaisesRegex(ValueError,"escapes"):
            study.raster([(a-1,c)],[])

    def test_few_distinct_histories_reconstruct_exactly(self):
        frames = [bytes([0]*i+[255]+[0]*(2047-i)) for i in range(8)]
        ids,rows = study.fit(frames)
        self.assertEqual(len(set(ids)),9)
        for n,frame in enumerate(frames):
            self.assertEqual(bytes(rows[8*i+n] for i in ids),frame)
        self.assertEqual(study.midpoint(frames[-1],frames[0])[:8],bytes([128]+[0]*6+[128]))

    def test_real_held_out_walk(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            report = study.run(folder)
            data = (folder/"walk.bin").read_bytes()
            self.assertEqual(len(data),4096)
            review = (folder/"review.html").read_text(encoding="utf-8")
            self.assertNotIn("{{masks}}",review)
            payload = base64.b64decode(review.split('atob("')[1].split('"')[0],validate=True)
            self.assertEqual(len(payload),16*2048+4096)
            self.assertEqual(payload[16*2048:],data)
            self.assertEqual(hashlib.sha256(data).hexdigest(),report["sha256"])
            self.assertEqual(report["compression_ratio"],4)
            self.assertEqual(report["held_out_sixteenths"],list(range(1,16,2)))
            self.assertTrue(0<report["changing_texels"]<2048)
            self.assertGreater(report["held_out"]["worst_iou"],.9)
            self.assertLess(report["held_out"]["worst_mae"],.1)
            self.assertLess(abs(report["held_out"]["mean_iou"]-
                                report["uncompressed_midpoints"]["mean_iou"]),.02)
