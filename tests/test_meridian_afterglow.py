"""Check the paired Afterglow camera and lamp cues without rendering."""
from itertools import groupby
import json
import math
import unittest

from tools import compile_level, meridian_afterglow as film, meridian_scene


def eye(view):
    x,y,z = view["position"]
    return x,y+1.5,z


class AfterglowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.frames = film.afterglow_views()
        scene = json.loads((meridian_scene.CONTENT/"meridian.json").read_bytes())
        cls.entities = {e["id"]:e for e in scene["entities"]}

    def test_boards_keep_the_two_tick_clock_and_cut_boundaries(self):
        self.assertEqual(film.FPS,30)
        self.assertEqual(len(self.frames),24*film.FPS)
        cuts = [name for name,_ in groupby(f["shot"] for f in self.frames)]
        self.assertEqual(len(cuts),len(set(cuts)))
        self.assertEqual(len(cuts),8)
        for stride in (12,24):
            self.assertEqual(film.afterglow_views(stride),self.frames[::stride])
        for stride in (0,-1,True,1.5):
            with self.assertRaises(ValueError):
                film.afterglow_views(stride)
        for i,v in enumerate(self.frames):
            self.assertEqual(v["id"],f"afterglow-{i:04d}")
            self.assertAlmostEqual(v["animation_time"]*60,2*i)
            self.assertTrue(v["probes"] and v["detail"])
            self.assertFalse(v["door_open"])
            self.assertIsNone(v["escort"])
            if i and v["shot"]==self.frames[i-1]["shot"]:
                last = self.frames[i-1]
                self.assertLess(math.dist(eye(last),eye(v)),.08,v["id"])
                self.assertLess(abs(last["yaw"]-v["yaw"]),2,v["id"])
                self.assertLess(abs(last["pitch"]-v["pitch"]),1.5,v["id"])

    def test_camera_clears_the_room_and_the_armillary_rim(self):
        boxes = [compile_level.collider(e) for e in self.entities.values() if "collider" in e]
        self.assertTrue(all(b["yaw"]==0 for b in boxes))
        for view in self.frames:
            p = eye(view)
            self.assertGreater(math.dist(p,(0,1.88,-1.2)),1.05,view["id"])
            for box in boxes:
                gaps = [max(0,abs(x-c)-r) for x,c,r in zip(p,box["center"],box["half_size"])]
                self.assertGreater(math.hypot(*gaps),.18,(view["id"],box["id"]))

    def test_quarter_steps_leave_an_unbroken_moonlit_interval(self):
        for v in self.frames:
            self.assertEqual(len(v["levels"]),12)
            self.assertTrue(all(type(q) is int for q in v["levels"]))
        for lamp in zip(*(v["levels"] for v in self.frames)):
            steps = [(q,len(list(frames))) for q,frames in groupby(lamp)]
            self.assertEqual([q for q,_ in steps],[4,3,2,1,0,1,2,3,4])
            self.assertGreaterEqual(min(n for _,n in steps),8)
        dark = [i for i,v in enumerate(self.frames) if not any(v["levels"])]
        self.assertEqual(dark,list(range(328,556)))
        for i in (327,556):
            self.assertEqual(self.frames[i]["levels"],[1]+[0]*11)

    def assert_framed(self,view,point):
        # Test against the 320 x 165 game viewport with a margin for the halo.
        x,y,z = (a-b for a,b in zip(point,eye(view)))
        yaw,pitch = map(math.radians,(view["yaw"],view["pitch"]))
        forward = x*math.sin(yaw)+z*math.cos(yaw)
        depth = forward*math.cos(pitch)+y*math.sin(pitch)
        right = z*math.sin(yaw)-x*math.cos(yaw)
        up = y*math.cos(pitch)-forward*math.sin(pitch)
        self.assertGreater(depth,.6,view["id"])
        self.assertLess(abs(164*right/depth),125,view["id"])
        self.assertLess(abs(164*up/depth),65,view["id"])

    def test_glass_shafts_sun_and_lamp_highlights(self):
        for v in self.frames:
            if v["shot"] in ("Lustre","Eclipse","Kindle"):
                self.assert_framed(v,(0,1.88,-1.2))
            elif v["shot"]=="Glass":
                self.assert_framed(v,(0,7.28,-9))
            elif v["shot"]=="Silver":
                self.assert_framed(v,(-1.91,3.73,-4))
            elif v["shot"]=="Wicks":
                self.assert_framed(v,(-6.2,.94,0))
                self.assert_framed(v,(-6.40,1.18,-.76))
        for v in self.frames[638:663]:
            self.assert_framed(v,(-2.39,2.5,-7.44))

    def test_camera_tracks_the_lantern_on_the_first_patrol_leg(self):
        guard = self.entities["meridian-watchman"]
        x,_,z = guard["transform"]["position"]
        for view in self.frames[84:156]:
            self.assertEqual(view["shot"],"Bearer")
            along = z-guard["speed"]*view["animation_time"]
            # The right glove leads the eye toward the lit side of the coat.
            self.assert_framed(view,(x+.325,.46,along))
            self.assert_framed(view,(x,1.45,along))
