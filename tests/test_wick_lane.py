"""Saved Wick Lane street, Blender bakes, traversal and performance workload."""

import json
import math
import tempfile
import unittest
from itertools import pairwise
from pathlib import Path

from PIL import Image

from tools import capture_ares, compile_level, wick_lane, wick_shadows, wick_walk


class WickLaneTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.document = json.loads(wick_walk.LEVEL.read_bytes())
        cls.level = compile_level.validate(cls.document, wick_lane.CONTENT)

    def test_regeneration_from_saved_blender_captures(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp)
            wick_lane.generate(output)
            self.assertEqual(json.loads((output / wick_walk.LEVEL.name).read_bytes()), self.document)
            folder = output / "wick_lane"
            expected = wick_lane.CONTENT / "wick_lane"
            self.assertEqual({p.name for p in folder.iterdir()}, {p.name for p in expected.iterdir()})
            for p in folder.iterdir():
                original = expected / p.name
                if p.suffix == ".png":
                    with Image.open(p) as a, Image.open(original) as b:
                        self.assertEqual((a.mode, a.size), (b.mode, b.size))
                        self.assertTrue(a.tobytes() == b.tobytes(), p.name)
                else:
                    self.assertTrue(p.read_bytes() == original.read_bytes(), p.name)

    def test_resident_render_budget_and_instances(self):
        self.assertTrue(self.document["render_settings"]["hardware_aa"])
        self.assertFalse(self.level["streamed_source"])
        self.assertTrue(any(light["dust"] > 0 for light in self.level["projectors"]))
        models = self.level["models"]
        self.assertLessEqual(len(models), 70)
        self.assertLessEqual(sum(len(self.level["meshes"][m["model"]]["indices"]) // 3 for m in models), 2100)
        self.assertTrue(all(t["tmem_bytes"] <= 4096 for t in self.level["textures"]))
        for part in ("canvas", "fruit", "wood", "trim"):
            self.assertEqual(sum(m["model"] == f"stall-{part}-mesh" for m in models), 2)
        for m in models:
            if m["id"].startswith(("physic-", "bread-", "moon-", "wick-")):
                for u, v in self.level["meshes"][m["model"]]["uvs"]:
                    self.assertTrue(0.5 <= u * 64 <= 62.5 and 0.5 <= v * 32 <= 30.5)

    def test_lanterns_and_light_receivers(self):
        materials = {m["id"]: m for m in self.document["materials"]}
        for key in ("cargo", "joists", "canvas", "quay-stone", "moon-00", "setts"):
            receiver = materials["mat-" + key]
            self.assertGreater(min(receiver["color"][:3]), 0, key)
            self.assertLess(max(receiver["emissive"]), 0.5, key)
        lantern = self.level["by_id"]["wicklight"]
        self.assertEqual(materials[lantern["material"]]["emissive"], [1, 1, 1])
        lights = {
            e["id"]: e["transform"]["position"] for e in self.document["entities"] if e["kind"] == "light"
        }
        # UV seams duplicate positions. Count each physical corner only once.
        corners = set(map(tuple, self.level["meshes"]["mesh-wicklight"]["vertices"]))
        for fixture in ("crossing", "arch", "cut", "gate-north", "gate-south"):
            center = lights["lamp-" + fixture]
            case = [p for p in corners if math.dist(p, center) < 0.30]
            self.assertEqual(len(case), 8, fixture)
            for axis in range(3):
                self.assertAlmostEqual(sum(p[axis] for p in case) / 8, center[axis], msg=fixture)

    def test_diffuse_window_light(self):
        # At street height the whole footprint can be just a few rows tall.
        # Check the cooked 5-bit transmission, including the border texels.
        masks = dict(zip((p["id"] for p in self.level["projectors"]), self.level["projector_masks"], strict=True))
        self.assertEqual(masks["bakery"], masks["underpass"])
        self.assertNotEqual(masks["bakery"], masks["rose"])
        for name, tile in masks.items():
            with self.subTest(projector=name):
                self.assertEqual(len(tile), 32 * 32)
                self.assertGreater(tile[15 * 32 + 15] >> 11, 20)
                for i, pixel in enumerate(tile):
                    y, x = divmod(i, 32)
                    if x in (0, 31) or y in (0, 31):
                        self.assertEqual(pixel, 0)
                    for neighbor in ([i - 1] if x else []) + ([i - 32] if y else []):
                        for shift in (11, 6, 1):
                            step = ((pixel >> shift) & 31) - ((tile[neighbor] >> shift) & 31)
                            self.assertLessEqual(abs(step), 7)

    def test_lintel_has_no_repeated_trim(self):
        mesh = self.level["meshes"]["mesh-goldleaf"]
        # The old underside wrapped the filigree up to three times.
        for u, v in mesh["uvs"]:
            self.assertTrue(0 <= u < 1 and 0 <= v < 1)
        self.assertTrue(any(u > .9 for u, _ in mesh["uvs"]))

    def test_cast_shadow_follows_the_light(self):
        # A 1 m crate intercepts a low light. Moving it across the crate
        # swaps the lit and unlit sides, with clear ground beyond the tip.
        box = (-0.5, -0.5, 0.5, 0.5, 1)
        for side in (-1, 1):
            light = (2 * side, 2, 0)
            self.assertTrue(wick_shadows.intersects(-side, 0, light, box))
            self.assertFalse(wick_shadows.intersects(side, 0, light, box))
            self.assertFalse(wick_shadows.intersects(-4 * side, 0, light, box))
            self.assertFalse(wick_shadows.intersects(-side, 1, (2 * side, 2, 1), box))

    def test_loop_and_treasury(self):
        boxes = self.level["colliders"]
        validate = compile_level.validate_actor_placement
        for camera in capture_ares.validate_views(self.document):
            validate(camera["position"], boxes, camera["id"])
        inputs, ticks = wick_walk.route()
        self.assertEqual(len(inputs), ticks[-1] + wick_walk.TAIL)
        self.assertEqual(wick_walk.LOOP[0], wick_walk.LOOP[-1])
        for (x, z, _), (a, b, _) in pairwise(wick_walk.LOOP):
            steps = math.ceil(math.hypot(a - x, b - z) * 10)
            for i in range(steps + 1):
                validate([x + (a - x) * i / steps, 0, z + (b - z) * i / steps], boxes, "walk")
        self.assertEqual(self.level["by_id"]["bell"]["target"], "treasury")
        validate([4.45, 0, -12.4], boxes, "switch")
        with self.assertRaisesRegex(compile_level.ContentError, "intersects collider treasury"):
            validate([12, 0, 6], boxes, "closed")
        for i in range(31):
            validate([10.25 + i / 10, 0, 6], boxes, "vault", door_open=True)
