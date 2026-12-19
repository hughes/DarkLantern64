"""Check moonlight cameras and matched exposure metadata without the emulator."""
import json
import math
import unittest

from tools import compile_level, meridian_moon_tour as tour


def eye(view):
    x,y,z = view["position"]
    return x,y+1.5,z


class MoonTourTests(unittest.TestCase):
    def test_first_patrol_leg(self):
        views = tour.moon_views()
        self.assertEqual(len(views),72)
        for stride in (12,24):
            self.assertEqual(tour.moon_views(stride),views[::stride])
        for bad in (0,-1,True,1.5):
            with self.assertRaises(ValueError):
                tour.moon_views(bad)
        scene = json.loads((tour.ROOT/"content/meridian.json").read_bytes())
        entities = {e["id"]:e for e in scene["entities"]}
        boxes = [compile_level.collider(e) for e in scene["entities"] if "collider" in e]
        guard = entities["meridian-watchman"]
        x,_,z = guard["transform"]["position"]
        end = entities[guard["patrol"][1]]["transform"]["position"]
        self.assertEqual(end[0],x)
        for i,view in enumerate(views):
            self.assertAlmostEqual(view["animation_time"]*60,4*(i+1))
            self.assertEqual(view["levels"],[0]*12)
            self.assertIsNone(view["escort"])
            self.assertTrue(view["detail"] and view["probes"])
            for b in boxes:
                gap = [max(0,abs(v-c)-r) for v,c,r in zip(eye(view),b["center"],b["half_size"])]
                self.assertGreater(math.hypot(*gap),.18,(i,b["id"]))
            foot = z-guard["speed"]*view["animation_time"]
            self.assertGreater(foot,end[2]+.12)
            self.assert_framed(view,(x,1.9,foot))
            self.assert_framed(view,(x,1.3,foot))
            if view["shot"]!=tour.SHOTS[-1]:
                self.assert_framed(view,(x,0,foot))
                self.assert_framed(view,(x-.9,0,foot+2.8))

    def assert_framed(self,view,point):
        x,y,z = (a-b for a,b in zip(point,eye(view)))
        yaw,pitch = map(math.radians,(view["yaw"],view["pitch"]))
        forward = x*math.sin(yaw)+z*math.cos(yaw)
        depth = forward*math.cos(pitch)+y*math.sin(pitch)
        right = z*math.sin(yaw)-x*math.cos(yaw)
        up = y*math.cos(pitch)-forward*math.sin(pitch)
        self.assertGreater(depth,.6,view["id"])
        self.assertLess(abs(164*right/depth),138,view["id"])
        self.assertLess(abs(164*up/depth),79,view["id"])

    def test_check_six_exposures_per_pose(self):
        views = tour.moon_views()[:1]
        scene = json.loads((tour.ROOT/"content/meridian.json").read_bytes())
        guard = next(e for e in scene["entities"] if e["id"]=="meridian-watchman")
        x,_,z = guard["transform"]["position"]
        poses = [f"DL64 tour frame=0 tick=4 guard={x:.3f},{z-guard['speed']*4/60:.3f}"]
        cues = [f"DL64 cue frame={i} key=1 binds=3 evals=0 ticks=0 gate=0 panels=0 pages=16 "
                "reads=16 bytes=49152 errors=0 evictions=0 reloads=0 fallback=0 lo=1 hi=0 resident=16"
                for i in range(1,7)]
        shadows = [f"DL64 shadows frame={i} palette=1 strength=4" for i in range(1,7)]
        moon = [f"DL64 moon frame={i+1} mode={i} sector=0 phase=270 triangles={n}"
                for i,n in enumerate((0,0,16,64,64,24))]
        tour.verify_poses(views,poses,cues,shadows,moon)
        self.assertEqual(list(views[0]["exposures"]),["off","glass","limbs","i4","ci8","soft"])
        for i in (4,5):
            changed = moon.copy()
            changed[i] = changed[i].replace("270","271")
            with self.assertRaisesRegex(ValueError,"timing"):
                tour.verify_poses(views,poses,cues,shadows,changed)
        with self.assertRaisesRegex(ValueError,"Detail"):
            tour.verify_poses(views,poses,cues[:-1]+[cues[-1].replace("lo=1","lo=2")],shadows,moon)
        with self.assertRaisesRegex(ValueError,"tick"):
            tour.verify_poses(views,[poses[0].replace("tick=4","tick=5")],cues,shadows,moon)
        with self.assertRaisesRegex(ValueError,"west aisle"):
            tour.verify_poses(views,["DL64 tour frame=0 tick=4 guard=-2.100,2.373"],cues,shadows,moon)
        with self.assertRaises(ValueError):
            tour.verify_poses(views,poses,cues,shadows,moon[:-1])
