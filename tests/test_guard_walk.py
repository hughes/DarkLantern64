"""Check the exported watchman's walk with the cooked, interpolated keys."""
import json
import math
from pathlib import Path
import unittest

from tools import character_assets as character


CONTENT = Path(__file__).resolve().parents[1] / "content"


class WatchmanWalkTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        guard = character.load_character(CONTENT/"assets/guard/guard.character.json", compare_15hz=False)
        cls.mesh = guard["mesh"]
        cls.bones = guard["bones"]
        cls.ids = {b["id"]: i for i, b in enumerate(cls.bones)}
        cls.walk = next(c for c in guard["clips"] if c["id"] == "walk")
        cls.listen = next(c for c in guard["clips"] if c["id"] == "watch-listen")

    def pose(self, phase):
        local = character.cooked_pose(self.bones, self.walk, phase % 1)
        return character.globals_for(self.bones, local)

    def test_contacts_and_patrol_cadence(self):
        scene = json.loads((CONTENT/"meridian.json").read_bytes())
        speed = next(e["speed"] for e in scene["entities"] if e["id"] == "meridian-watchman")
        self.assertTrue(self.walk["loop"])
        self.assertEqual(self.walk["events"], [{"phase": 0, "kind": 0}, {"phase": 32768, "kind": 1}])
        self.assertAlmostEqual(self.walk["stride_length"]/speed, self.walk["duration"])
        self.assertAlmostEqual(120*speed/self.walk["stride_length"], 56.25)

    def test_listening_stop_enters_and_leaves_on_the_same_heel(self):
        self.assertFalse(self.listen["loop"])
        self.assertFalse(self.listen["events"])
        self.assertAlmostEqual(self.listen["duration"],6.4)
        # The wrist has a keyed rotation in this action and uses the rest
        # channel in the walk. Check the skinned seam after quantization.
        def vertices(clip,phase):
            local = character.cooked_pose(self.bones,clip,phase)
            joints = character.globals_for(self.bones,local)
            skin = [character.compose(j,b["inverse_bind"]) for j,b in zip(joints,self.bones)]
            return [character.point(skin[i],v) for v,i in zip(self.mesh["vertices"],self.mesh["joints"])]
        first = vertices(self.walk,0)
        for phase in (0,1):
            self.assertLess(max(math.dist(a,b) for a,b in zip(first,vertices(self.listen,phase))),.00001)
        # The left heel and right toe remain fixed as both soles settle.
        for side,select in (("l",min),("r",max)):
            foot = self.ids["foot_"+side]
            boot = [v for v,j in zip(self.mesh["vertices"],self.mesh["joints"]) if j==foot]
            sole = [v for v in boot if v[1]==min(p[1] for p in boot)]
            pivot = select(sole,key=lambda v:v[2])
            planted = []
            for tick in range(385):
                pose = character.cooked_pose(self.bones,self.listen,tick/384)
                joint = character.globals_for(self.bones,pose)[foot]
                skin = character.compose(joint,self.bones[foot]["inverse_bind"])
                x,y,z = character.point(skin,pivot)
                self.assertTrue(0<=y<.004)
                planted.append((x,z))
            for axis in zip(*planted):
                self.assertLess(max(axis)-min(axis),.001)

    def test_heel_plant_and_toe_release(self):
        # Sample twice per game tick. Translate the in-place animation by
        # distance traveled and check the supporting edge in world space.
        for side, contact in (("l", 0), ("r", .5)):
            foot = self.ids["foot_"+side]
            boot = [v for v, j in zip(self.mesh["vertices"], self.mesh["joints"]) if j == foot]
            sole = [v for v in boot if v[1] == min(p[1] for p in boot)]
            heel = min(sole, key=lambda p: p[2])
            toe = max(sole, key=lambda p: p[2])
            for pivot, start, end in ((heel, 0, 72), (toe, 72, 160)):
                planted = []
                for step in range(start, end+1):
                    t = step/256
                    skin = character.compose(self.pose(contact+t)[foot], self.bones[foot]["inverse_bind"])
                    x, height, z = character.point(skin, pivot)
                    self.assertGreaterEqual(height, 0)
                    self.assertLess(height, .004)
                    planted.append((x, z+t*self.walk["stride_length"]))
                for axis in zip(*planted):
                    self.assertLess(max(axis)-min(axis), .001)
            for step in range(256):
                skin = character.compose(self.pose(contact+step/256)[foot], self.bones[foot]["inverse_bind"])
                height = min(character.point(skin, v)[1] for v in boot)
                self.assertGreaterEqual(height, 0)
                if step == 192:
                    self.assertGreater(height, .045)
