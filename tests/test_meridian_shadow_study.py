"""Check the offline shadow study without using the console or emulator."""
import base64
import hashlib
from pathlib import Path
import tempfile
import unittest

from tools import meridian_shadow_study as study


TEXELS = study.W*study.H


class ShadowStudyTests(unittest.TestCase):
    def test_projection_and_triangle_union(self):
        self.assertAlmostEqual(study.project(study.FEET)[0],0)
        u,v = study.project((-2.1,1.85,0))
        self.assertAlmostEqual(u,1.85*(9.4**2+29**2)**.5/19)
        self.assertAlmostEqual(v,0)
        a,b = study.ALONG
        c,d = study.ACROSS
        corners = [(a,c),(a,d),(b,d),(b,c)]
        self.assertEqual(study.raster(corners,[0,1,2,0,2,3]),bytes([255])*TEXELS)
        self.assertEqual(study.raster(corners,[0,1,2]),study.raster(corners,[2,1,0,0,1,2]))
        with self.assertRaisesRegex(ValueError,"escapes"):
            study.raster([(a-1,c)],[])

    def test_few_distinct_histories_reconstruct_exactly(self):
        phases = study.PHASES
        frames = [bytes(i)+b"\xff"+bytes(TEXELS-i-1) for i in range(phases)]
        ids,rows = study.fit(frames)
        self.assertEqual(len(set(ids)),phases+1)
        for n,frame in enumerate(frames):
            self.assertEqual(bytes(rows[phases*i+n] for i in ids),frame)
        self.assertEqual(study.midpoint(frames[-1],frames[0])[:phases],bytes([128]+[0]*(phases-2)+[128]))
        with self.assertRaises(ValueError):
            study.fit(frames[:-1])

    def test_real_held_out_walk(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            report = study.run(folder)
            data = (folder/"walk.bin").read_bytes()
            phases,poses = report["phases"],report["pose_count"]
            self.assertEqual((phases,poses),(16,32))
            self.assertEqual(report["raw_phase_bytes"],phases*TEXELS)
            self.assertEqual(report["index_bytes"],TEXELS)
            self.assertEqual(report["coefficient_bytes"],256*phases)
            self.assertEqual(len(data),TEXELS+256*phases)
            review = (folder/"review.html").read_text(encoding="utf-8")
            self.assertNotIn("{{",review)
            self.assertIn(f'{report["triangles"]} triangles',review)
            self.assertIn(f"{len(data)/1024:g} KiB · {phases} poses",review)
            payload = base64.b64decode(review.split('atob("')[1].split('"')[0],validate=True)
            self.assertEqual(len(payload),poses*TEXELS+len(data))
            self.assertEqual(payload[poses*TEXELS:],data)
            self.assertEqual(hashlib.sha256(data).hexdigest(),report["sha256"])
            self.assertEqual(report["compression_ratio"],phases*TEXELS/len(data))
            self.assertEqual(report["train_indices"],list(range(0,poses,2)))
            self.assertEqual(report["held_out_indices"],list(range(1,poses,2)))
            self.assertTrue(0<report["changing_texels"]<TEXELS)
            # Independently decode the held-out wrap from the viewer's bytes.
            ids,rows = data[:TEXELS],data[TEXELS:]
            actual = payload[(poses-1)*TEXELS:poses*TEXELS]
            predicted = bytes((rows[phases*i+phases-1]+rows[phases*i]+1)//2 for i in ids)
            overlap = sum(map(min,actual,predicted))/sum(map(max,actual,predicted))
            self.assertEqual(report["held_out"]["phases"][-1]["iou"],overlap)
            self.assertGreater(report["held_out"]["worst_iou"],.9)
            self.assertLess(report["held_out"]["worst_mae"],.1)
            self.assertLess(abs(report["held_out"]["mean_iou"]-
                                report["uncompressed_midpoints"]["mean_iou"]),.02)
