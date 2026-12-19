"""Camera, lighting and timing contracts for the silent chamber tour."""
from itertools import groupby
import json
import math
import unittest

from tools import compile_level, meridian_nocturne, meridian_procession as film, meridian_scene


def eye(view):
    x,y,z = view["position"]
    return x,y+1.5,z


def project(view, point):
    """Offsets from the centre of the 320 by 165 pixel game viewport."""
    x,y,z = (a-b for a,b in zip(point,eye(view)))
    yaw,pitch = map(math.radians,(view["yaw"],view["pitch"]))
    forward = x*math.sin(yaw)+z*math.cos(yaw)
    right = z*math.sin(yaw)-x*math.cos(yaw)
    depth = forward*math.cos(pitch)+y*math.sin(pitch)
    up = y*math.cos(pitch)-forward*math.sin(pitch)
    return depth,164*right/depth,164*up/depth


class ProcessionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.frames = film.procession_views()
        cls.shots = {k:list(v) for k,v in groupby(cls.frames,key=lambda f:f["shot"])}
        scene = json.loads((meridian_scene.CONTENT/"meridian.json").read_bytes())
        cls.entities = {e["id"]:e for e in scene["entities"]}

    def test_one_continuous_clock_and_unique_cut_names(self):
        self.assertEqual(film.FPS,30)
        self.assertEqual(len(self.frames),29*film.FPS)
        self.assertEqual(len(self.shots),10)
        self.assertEqual(sum(map(len,self.shots.values())),len(self.frames))
        for stride in (12,24):
            self.assertEqual(film.procession_views(stride),self.frames[::stride])
        for stride in (0,-1,True,2.5):
            with self.assertRaises(ValueError):
                film.procession_views(stride)
        for i,view in enumerate(self.frames):
            self.assertEqual(view["id"],f"procession-{i:04d}")
            self.assertAlmostEqual(view["animation_time"]*60,2*i)
            self.assertTrue(view["detail"] and view["probes"])
            self.assertIsNone(view["escort"])
            self.assertLess(abs(view["pitch"]),70)
            if i and view["shot"]==self.frames[i-1]["shot"]:
                last = self.frames[i-1]
                self.assertLess(math.dist(eye(view),eye(last)),.08,view["id"])
                self.assertLess(abs(view["yaw"]-last["yaw"]),2,view["id"])
                self.assertLess(abs(view["pitch"]-last["pitch"]),1.5,view["id"])

    def test_camera_clears_authored_solids_and_crosses_only_the_open_gate(self):
        boxes = [compile_level.collider(e) for e in self.entities.values() if "collider" in e]
        self.assertTrue(all(box["yaw"]==0 for box in boxes))
        self.assertEqual([k for k,_ in groupby(f["door_open"] for f in self.frames)],[False,True])
        for frame in self.frames:
            p = eye(frame)
            self.assertGreater(math.dist(p,(0,1.88,-1.2)),1.05,frame["id"])
            for box in boxes:
                if box["door"] and frame["door_open"]:
                    continue
                gaps = [max(0,abs(x-c)-r) for x,c,r in zip(p,box["center"],box["half_size"])]
                self.assertGreater(math.hypot(*gaps),.18,(frame["id"],box["id"]))
        gate = self.shots["Threshold"]
        self.assertFalse(gate[0]["door_open"])
        opening = next(v for v in gate if v["door_open"])
        self.assertGreater(eye(opening)[2],-6)
        self.assertLess(eye(gate[-1])[2],-9.5)

    def assert_framed(self,view,point):
        depth,x,y = project(view,point)
        self.assertGreater(depth,.3,view["id"])
        self.assertLess(abs(x),130,view["id"])
        self.assertLess(abs(y),65,view["id"])

    def test_landmarks_and_natural_patrol_stay_in_frame(self):
        for name,point in (("Hours",(0,7.04,11.5)), ("Nave",(0,1.88,-1.20)),
                           ("Compass",(-1.55,0,-1.2)), ("Compass",(1.55,0,-1.2)),
                           ("Stone",(-3.63,1.63,3)), ("Charts",(7.85,5.26,0)),
                           ("Motes",(-1.91,3.73,-4)), ("Gold",(-6.2,.92,0))):
            for view in self.shots[name]:
                self.assert_framed(view,point)
        rose = self.shots["Rose"]
        for i,view in enumerate(rose):
            self.assert_framed(view,(0,6.1 if i<len(rose)//2 else 8.3,-9))
        self.assert_framed(self.shots["Threshold"][0],(0,2.36,-9))
        self.assert_framed(self.shots["Threshold"][-1],(0,2.34,-12.70))

    def test_watch_cameras_frame_the_northwest_turn(self):
        # Follow the level's unobstructed waypoints at the two 120 Hz
        # substeps per gameplay tick, including the 12 cm turn threshold.
        guard = self.entities["meridian-watchman"]
        route = [self.entities[key]["transform"]["position"] for key in guard["patrol"]]
        positions = []
        x,_,z = guard["transform"]["position"]
        target = 1
        for _ in range(14*120):
            positions.append((x,z))
            if math.dist((x,0,z),route[target]) < .12:
                target += 1
            tx,_,tz = route[target]
            step = guard["speed"]/120/math.hypot(tx-x,tz-z)
            x += (tx-x)*step
            z += (tz-z)*step
        for frames,start in ((self.frames,10),(meridian_nocturne.nocturne_views(),10.5)):
            watch = [v for v in frames if v["shot"]=="Watch"]
            self.assertEqual(watch[0]["animation_time"],start)
            for view in watch:
                x,z = positions[round(view["animation_time"]*120)]
                self.assert_framed(view,(x,.94,z))
                for y in (0,1.9):
                    depth,dx,dy = project(view,(x,y,z))
                    self.assertGreater(depth,.6,view["id"])
                    self.assertLess(abs(dx),130,view["id"])
                    self.assertLess(abs(dy),79,view["id"])

    def test_candles_dip_and_recover_while_the_desk_is_visible(self):
        lamp = self.entities["candle-1"]["transform"]["position"]
        levels = [v["levels"][1] for v in self.frames]
        self.assertEqual([k for k,_ in groupby(levels)],[4,3,2,1,2,3,4])
        for view in self.frames:
            power = view["levels"]
            self.assertEqual(power[:1]+power[2:],[4]*11)
            if power[1]!=4:
                self.assertEqual(view["shot"],"Gold")
                self.assert_framed(view,lamp)
