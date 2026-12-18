"""The Nocturne storyboard samples the final camera, guard clock and lamp fades."""
from itertools import groupby
import math
import unittest

from tools import meridian_nocturne as film, meridian_scene


def project(view, point):
    """Camera convention of render_camera.h, relative to the 320×165 viewport centre."""
    yaw, pitch = map(math.radians, (view["yaw"], view["pitch"]))
    x, y, z = (a-b for a, b in zip(point, view["position"]))
    y -= 1.5
    forward = x*math.sin(yaw)+z*math.cos(yaw)
    depth = forward*math.cos(pitch)+y*math.sin(pitch)
    right = z*math.sin(yaw)-x*math.cos(yaw)
    up = y*math.cos(pitch)-forward*math.sin(pitch)
    return depth, 164*right/depth, 164*up/depth


class NocturneTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.frames = film.nocturne_views()

    def test_sparse_boards_sample_the_same_two_tick_film(self):
        self.assertEqual(film.FPS, 30)
        self.assertEqual(len(self.frames), 34*film.FPS)
        self.assertEqual(len({v["id"] for v in self.frames}), len(self.frames))
        for stride in (12, 24):
            self.assertEqual(film.nocturne_views(stride), self.frames[::stride])
        for stride in (0, -1, True, 2.5):
            with self.assertRaises(ValueError):
                film.nocturne_views(stride)
        for i, view in enumerate(self.frames):
            self.assertAlmostEqual(view["animation_time"]*60, 2*i)
            self.assertLess(abs(view["pitch"]), 70)
            if i and view["shot"] == self.frames[i-1]["shot"]:
                previous = self.frames[i-1]
                self.assertLess(math.dist(view["position"], previous["position"]), .08)
                self.assertLess(abs(math.remainder(view["yaw"]-previous["yaw"], 360)), 2)

    def test_each_lamp_extinguishes_and_returns_by_quarters(self):
        for view in self.frames:
            self.assertEqual(len(view["levels"]), 12)
            self.assertTrue(all(type(q) is int for q in view["levels"]))
        for lamp in zip(*(v["levels"] for v in self.frames)):
            steps = [(level, len(list(frames))) for level, frames in groupby(lamp)]
            self.assertEqual([q for q, _ in steps], [4, 3, 2, 1, 0, 1, 2, 3, 4])
            self.assertGreaterEqual(min(n for _, n in steps), 6)
        dark = [i for i, v in enumerate(self.frames) if not any(v["levels"])]
        self.assertGreaterEqual(len(dark), 5*film.FPS)
        self.assertEqual(dark, list(range(dark[0], dark[-1]+1)))
        self.assertEqual(self.frames[dark[0]]["shot"], "Watch")
        self.assertEqual(self.frames[dark[-1]]["shot"], "First spark")

    def test_each_change_has_the_actual_lamp_in_frame_on_both_sides_of_the_step(self):
        scene = meridian_scene.Scene()
        scene.lighting()
        lamps = [e for e in scene.entities if e["kind"] == "light"][:12]
        self.assertEqual([e["id"] for e in lamps], [f"candle-{i}" for i in range(12)])
        for before, after in zip(self.frames, self.frames[1:]):
            for i, lamp in enumerate(lamps):
                if before["levels"][i] == after["levels"][i]:
                    continue
                self.assertEqual(before["shot"], after["shot"])
                for view in (before, after):
                    depth, x, y = project(view, lamp["transform"]["position"])
                    self.assertGreater(depth, .6, view["id"])
                    self.assertLess(abs(x), 144, view["id"])
                    self.assertLess(abs(y), 66, view["id"])
