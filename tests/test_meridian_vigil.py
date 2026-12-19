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

    def test_patrol_tracks_the_playable_route_without_cuts(self):
        views = film.patrol_views()
        self.assertEqual(len(views),18*film.FPS)
        for stride in (12,24):
            self.assertEqual(film.patrol_views(stride),views[::stride])
        guard = self.entities["meridian-watchman"]
        path = [self.entities[p]["transform"]["position"][::2] for p in guard["patrol"]]
        pos, target = path[0], 1
        boxes = [compile_level.collider(e) for e in self.entities.values() if "collider" in e]
        for i,v in enumerate(views):
            self.assertEqual(v["shot"],"Patrol")
            self.assertAlmostEqual(v["animation_time"]*60,2*i)
            self.assertIsNone(v["escort"])
            self.assertEqual(v["levels"],[0]*12)
            self.assertFalse(v["door_open"])
            if i:
                self.assertLess(math.dist(eye(v),eye(views[i-1])),.025,v["id"])
                self.assertLess(abs(v["yaw"]-views[i-1]["yaw"]),.5,v["id"])
                self.assertLess(abs(v["pitch"]-views[i-1]["pitch"]),.15,v["id"])
            self.assertGreater(math.dist(eye(v),(0,1.88,-1.2)),1.05,v["id"])
            for b in boxes:
                gap = [max(0,abs(x-c)-r) for x,c,r in zip(eye(v),b["center"],b["half_size"])]
                self.assertGreater(math.hypot(*gap),.18,(v["id"],b["id"]))
            for y in (0,1.9):
                self.assert_framed(v,(pos[0],y,pos[1]))
            # Two 60 Hz ticks per exposure with two movement substeps each.
            for _ in range(4):
                if math.dist(path[target],pos)<.12:
                    target += 1
                fraction = guard["speed"]/120/math.dist(path[target],pos)
                pos = [x+(y-x)*fraction for x,y in zip(pos,path[target])]

    def test_west_aisle_stays_locked_as_the_watchman_passes(self):
        views = film.patrol_views(camera="fixed")
        self.assertEqual(len(views),12*film.FPS)
        self.assertEqual(film.patrol_views(12,"fixed"),views[::12])
        self.assertEqual(len({(eye(v),v["yaw"],v["pitch"]) for v in views}),1)
        guard = self.entities["meridian-watchman"]
        x,_,z = guard["transform"]["position"]
        for i,v in enumerate(views):
            self.assertAlmostEqual(v["animation_time"]*60,2*i)
            self.assertIsNone(v["escort"])
            self.assertEqual(v["levels"],[0]*12)
            if 2 <= v["animation_time"] <= 7:
                for y in (0,1.9):
                    self.assert_framed(v,(x,y,z-guard["speed"]*v["animation_time"]))

    def test_listening_take_cuts_from_face_to_shoulder(self):
        views = film.patrol_views(camera="listen")
        self.assertEqual(len(views),432)
        for stride in (12,24):
            self.assertEqual(film.patrol_views(stride,"listen"),views[::stride])
        shots = [list(rows) for _,rows in groupby(views,key=lambda v:v["shot"])]
        self.assertEqual([len(s) for s in shots],[180,252])
        for i,v in enumerate(views):
            self.assertAlmostEqual(v["animation_time"]*60,2*i)
            self.assertIsNone(v["escort"])
            self.assertEqual(v["levels"],[0]*12)
            if i and i!=180:
                self.assertLess(math.dist(eye(v),eye(views[i-1])),.025,v["id"])
                self.assertLess(abs(v["yaw"]-views[i-1]["yaw"]),.65,v["id"])
            if 132<=i<=276:
                x,y,z = eye(v)
                self.assertEqual(z<.05,i<180)
                self.assertEqual(math.cos(math.radians(v["yaw"]))>0,i<180)
                self.assert_framed(v,(-2.15,1.54,-.04))

    def test_listening_capture_rejects_drift_missing_lift_or_cut(self):
        views = film.patrol_views(12,"listen")
        for i,v in enumerate(views):
            tick = 24*i
            z = 2.45 if tick<264 else .05 if tick<=648 else -1.8
            h = 1.57 if 384<=tick<=552 else .93
            v["pose"] = (f"DL64 tour frame={i} tick={tick} guard=-2.1,{z} "
                         f"hand=-1.7,{h},0 lamp=-1.7,{h-.337},0")
        self.assertEqual(meridian_tour.verify_listen(views)["shoulder_cut_tick"],360)
        for i,field,value in ((15,"shot",views[0]["shot"]),
                              (16,"pose",views[16]["pose"].replace("-2.1","-2.4")),
                              (17,"pose",views[17]["pose"].split("hand=")[0]+
                               "hand=-1.7,1.0,0 lamp=-1.7,.663,0")):
            invalid = views.copy()
            invalid[i] = dict(views[i],**{field:value})
            with self.assertRaises(ValueError):
                meridian_tour.verify_listen(invalid)

    def test_effects_and_capture_isolation(self):
        with self.assertRaisesRegex(ValueError,"Patrol"):
            build.build_rom(Path("."),meridian=True,capture=True,meridian_tour=1,meridian_patrol="tracking")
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
