"""Keep the paired armillary views synchronised and the whole rim in frame."""
from itertools import groupby
import math
import unittest

from tools import meridian_brass as film


class BrassTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.views = film.brass_views()

    def test_two_passes_share_one_clock_with_the_sparse_boards(self):
        self.assertEqual(film.FPS,30)
        self.assertEqual(len(self.views),312)
        shots = [(k,len(list(v))) for k,v in groupby(self.views,key=lambda f:f["shot"])]
        self.assertEqual(shots,[("Engraving",168),("Reverse",144)])
        for stride in (12,24):
            self.assertEqual(film.brass_views(stride),self.views[::stride])
        for stride in (0,-1,True,1.5):
            with self.assertRaises(ValueError):
                film.brass_views(stride)
        for i,v in enumerate(self.views):
            self.assertEqual(v["id"],f"brass-{i:04d}")
            self.assertAlmostEqual(v["animation_time"]*60,2*i)
            self.assertTrue(v["detail"] and v["probes"])
            self.assertFalse(v["door_open"])
            self.assertIsNone(v["escort"])
            if i and v["shot"]==self.views[i-1]["shot"]:
                last = self.views[i-1]
                self.assertLess(math.dist(v["position"],last["position"]),.04)
                self.assertLess(abs(v["yaw"]-last["yaw"]),1)
                self.assertLess(abs(v["pitch"]-last["pitch"]),.4)

    def test_both_arcs_frame_the_complete_instrument_above_the_plinth(self):
        for v in self.views:
            x,y,z = v["position"]
            yaw,pitch = map(math.radians,(v["yaw"],v["pitch"]))
            eye = (x,y+1.5,z)
            forward = (math.sin(yaw)*math.cos(pitch),math.sin(pitch),math.cos(yaw)*math.cos(pitch))
            center = (0,1.88,-1.2)
            distance = math.dist(eye,center)
            target = [p+distance*d for p,d in zip(eye,forward)]
            self.assertLess(math.dist(target,center),.001)
            # A sphere of radius 90 cm bounds the 87.95 cm outer ring.
            # Project its tangent with the game's 164 px focal length.
            half_height = 164*.9/math.sqrt(distance**2-.9**2)
            self.assertGreater(half_height,65)
            self.assertLess(half_height,75)
        self.assertGreater(self.views[0]["pitch"],15)
        self.assertLess(self.views[167]["pitch"],-15)
        self.assertLess(self.views[168]["pitch"],-15)
        self.assertGreater(self.views[-1]["pitch"],15)
        glint = self.views[72]
        self.assertGreater(abs(math.cos(math.radians(glint["yaw"]))*math.cos(math.radians(glint["pitch"]))),.99)

    def test_only_the_sun_dims_and_each_quarter_step_reaches_the_boards(self):
        for v in self.views:
            self.assertEqual(v["levels"][1:],[4]*11)
        steps = [(k,len(list(v))) for k,v in groupby(self.views,key=lambda f:f["levels"][0])]
        self.assertEqual(steps,[(4,180),(3,12),(2,12),(1,12),(0,36),(1,12),(2,12),(3,12),(4,24)])
        self.assertEqual([v["levels"][0] for v in film.brass_views(12)],
                         [4]*15+[3,2,1,0,0,0,1,2,3,4,4])
