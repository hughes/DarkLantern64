"""Check Vigil's patrol clock, camera paths, gate and lighting cues."""
from itertools import groupby
import json
import math
import unittest

from pathlib import Path
from tools import build, compile_level, meridian_scene, meridian_tour, meridian_vigil as film


def eye(view):
    x,y,z = view["position"]
    return x,y+1.5,z


class VigilTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.views = film.vigil_views()
        cls.shots = {name:list(g) for name,g in groupby(cls.views,key=lambda v:v["shot"])}
        level = json.loads((meridian_scene.CONTENT/"meridian.json").read_bytes())
        cls.entities = {e["id"]:e for e in level["entities"]}

    def test_subsampling_preserves_times_cuts_and_positions(self):
        self.assertEqual(len(self.views),30*film.FPS)
        self.assertEqual(len(self.shots),11)
        self.assertEqual(sum(map(len,self.shots.values())),900)
        for stride in (12,24):
            self.assertEqual(film.vigil_views(stride),self.views[::stride])
        for stride in (0,-1,True,1.5):
            with self.assertRaises(ValueError):
                film.vigil_views(stride)
        for i,v in enumerate(self.views):
            self.assertEqual(v["id"],f"vigil-{i:04d}")
            self.assertAlmostEqual(v["animation_time"]*60,2*i)
            self.assertIsNone(v["escort"])
            self.assertTrue(v["detail"] and v["probes"])
            if i and v["shot"]==self.views[i-1]["shot"]:
                last = self.views[i-1]
                self.assertLess(math.dist(eye(v),eye(last)),.08,v["id"])
                self.assertLess(abs(v["yaw"]-last["yaw"]),2,v["id"])
                self.assertLess(abs(v["pitch"]-last["pitch"]),1.5,v["id"])

    def test_solids_and_gate(self):
        boxes = [compile_level.collider(e) for e in self.entities.values() if "collider" in e]
        self.assertTrue(all(b["yaw"]==0 for b in boxes))
        for i,v in enumerate(self.views):
            p = eye(v)
            self.assertEqual(v["door_open"],i>=film.OPEN_AT)
            self.assertGreater(math.dist(p,(0,1.88,-1.2)),1.05,v["id"])
            for b in boxes:
                if b["door"] and v["door_open"]:
                    continue
                gap = [max(0,abs(x-c)-r) for x,c,r in zip(p,b["center"],b["half_size"])]
                self.assertGreater(math.hypot(*gap),.18,(v["id"],b["id"]))
        for stride in (1,12,24):
            route = self.views[::stride]
            opened = next(v for v in route if v["door_open"])
            self.assertGreater(eye(opened)[2],-6)
            self.assertLess(eye(route[-1])[2],-9.5)

    def assert_framed(self,v,point):
        # Project into the 320 by 165 viewport using the in-game focal length.
        x,y,z = (a-b for a,b in zip(point,eye(v)))
        yaw,pitch = map(math.radians,(v["yaw"],v["pitch"]))
        forward = x*math.sin(yaw)+z*math.cos(yaw)
        depth = forward*math.cos(pitch)+y*math.sin(pitch)
        right = z*math.sin(yaw)-x*math.cos(yaw)
        up = y*math.cos(pitch)-forward*math.sin(pitch)
        self.assertGreater(depth,.5,v["id"])
        self.assertLess(abs(164*right/depth),130,v["id"])
        self.assertLess(abs(164*up/depth),75,v["id"])

    def test_guard_and_long_shadow(self):
        guard = self.entities["meridian-watchman"]
        x,_,start = guard["transform"]["position"]
        end = self.entities[guard["patrol"][1]]["transform"]["position"]
        self.assertEqual(x,end[0])
        for v in self.views[:144]:
            z = start-guard["speed"]*v["animation_time"]
            self.assertGreater(z,end[2]+.12)
            self.assertEqual(v["levels"],[0]*12)
            self.assert_framed(v,(x,1.9,z))
            self.assert_framed(v,(x,1.3,z))
            if v["shot"]!="Visor":
                self.assert_framed(v,(x,0,z))
                self.assert_framed(v,(x-.9,.02,z+2.8))

    def test_effects_and_capture_isolation(self):
        for conflict in (dict(meridian_moonlab=True),dict(meridian_afterglow=True),
                         dict(meridian_palette="eclipse"),dict(meridian_resident=True)):
            with self.assertRaisesRegex(ValueError,"Vigil"):
                build.build_rom(Path("."),meridian=True,capture=True,meridian_tour=1,
                                meridian_procession=True,meridian_vigil=True,**conflict)
        frame="DL64 vigil frame=1 mode=5 glass=1 triangles=24 bloom=31 dust=1 brass=1"
        view={"shot":"Penumbra"}
        meridian_tour.verify_vigil([view],[frame])
        self.assertEqual(view["window"]["triangles"],24)
        for invalid in ("mode=5","glass=1","triangles=24","bloom=31","dust=1","brass=1"):
            with self.assertRaises(ValueError):
                meridian_tour.verify_vigil([view],[frame.replace(invalid,invalid.split("=")[0]+"=0")])

    def test_lighting_and_landmarks(self):
        for name,point in (("Awakening",(0,1.88,-1.20)),("Orrery",(0,1.88,-1.20)),
                           ("Gilded pages",(-6.20,.92,0)),("Gilded pages",(-6.27,1.35,-.74)),
                           ("Garnet",(6.46,4.55,-6.45)),("Silver dust",(-1.91,3.73,-4)),
                           ("The rose",(0,7.28,-9.12)),("Rekindling",(0,1.88,-1.20))):
            for v in self.shots[name]:
                self.assert_framed(v,point)
        for v in self.shots["Beyond the seal"]:
            self.assert_framed(v,(0,2.36,-12.7 if v["door_open"] else -9.0))
        for v in self.views:
            self.assertEqual(len(v["levels"]),12)
            self.assertTrue(all(type(n) is int and 0<=n<=4 for n in v["levels"]))
        for lamp,levels in enumerate(zip(*(v["levels"] for v in self.views))):
            changes = [n for n,_ in groupby(levels)]
            cycle = [3,2,1,0,1,2,3,4]
            self.assertEqual(changes,[0,1,2,3,4]+cycle*(2 if lamp==1 else 1))
        for name,level in (("The rose",0),("Orrery",4),("Beyond the seal",4)):
            for v in self.shots[name]:
                self.assertEqual(v["levels"],[level]*12)
