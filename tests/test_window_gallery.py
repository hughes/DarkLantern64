"""Content checks for two points of view onto one shared exterior."""

import json
import tempfile
import unittest
from pathlib import Path

from tools import (
    capture_ares,
    compile_bundle,
    compile_level,
    window_gallery,
    window_impostors,
    window_study,
)


class WindowGalleryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            window_study.generate(root)
            original = {f: f.read_bytes() for f in root.rglob("*") if f.is_file()}
            window_gallery.generate(root)
            cls.changed = [f.name for f, data in original.items() if f.read_bytes() != data]
            _, entries = compile_bundle.read_manifest(root / "canal_gallery.json", root)
            cls.levels = {
                entry["id"]: compile_level.validate(json.loads(entry["source"].read_bytes()), root)
                for entry in entries
            }
        cls.houses = cls.levels["gallery-houses"]
        cls.strip = cls.levels["gallery-strip"]
        cls.painted = cls.levels["gallery-painted"]

    def test_identical_gallery_and_walkable_route(self):
        self.assertEqual(self.changed, [])
        a, b = (level["resolved_document"] for level in (self.houses, self.strip))
        painted = self.painted["resolved_document"]
        self.assertEqual(capture_ares.validate_views(a), capture_ares.validate_views(painted))
        self.assertEqual(capture_ares.validate_views(a), capture_ares.validate_views(b))
        for key in ("test_starts", "environment"):
            self.assertEqual(a[key], b[key])
            self.assertEqual(a[key], painted[key])
        for key in ("assets", "materials", "entities"):

            def common(scene, group=key):
                return [
                    e
                    for e in scene[group]
                    if not any(s in e["id"] for s in ("house-", "roof-", "mat-gallery-", "bake-"))
                ]

            self.assertEqual(common(a), common(b))
            self.assertEqual(common(a), common(painted))
        for x in range(-35, 36):
            compile_level.validate_actor_placement([x / 10, 0, 3.32], self.houses["colliders"], "strafe")

    def test_blender_bake_sources_and_six_faces(self):
        data = json.loads((window_impostors.BAKED / "boxes.json").read_bytes())
        self.assertEqual(data["source"], window_impostors.digest(window_study.ART / "Canal.blend"))
        self.assertEqual(len(data["boxes"]), 6)
        for box in data["boxes"]:
            self.assertEqual(set(box["faces"]), {"front", "back", "left", "right", "top", "bottom"})
            for direction in box["faces"]:
                with self.subTest(box=box["id"], direction=direction):
                    face = window_impostors.Capture(box, direction)
                    self.assertTrue(any(face.depth))
                    self.assertIn(0, face.depth)
                    self.assertIsNotNone(face.rgba.getbbox())

    def test_baked_geometry_and_texture_budget(self):
        level = self.painted
        models = [m for m in level["models"] if m["id"].startswith("bake-")]
        self.assertEqual(len(models), 19)
        self.assertLessEqual(len(level["materials"]), 64)
        triangles = 0
        for model in models:
            page = level["textures"][level["texture_indices"][model["material"]]]
            self.assertEqual((page["width"], page["height"], page["format"]), (64, 32, "CI8"))
            self.assertEqual(page["decoded_total_bytes"], 2560)
            self.assertLessEqual(page["tmem_bytes"], 4096)
            mesh = level["meshes"][model["model"]]
            triangles += len(mesh["indices"]) // 3
            for u, v in mesh["uvs"]:
                self.assertTrue(0.499 <= 64 * u <= 62.501 and 0.499 <= 32 * v <= 30.501)
        self.assertLess(triangles, 1000)

    def test_baked_lock_returns_span_both_windows(self):
        west, east = self.painted["resolved_document"]["views"][:2]
        points = [
            compile_level.transform_point(v, model["transform"])
            for model in self.painted["models"]
            if model["id"].startswith("bake-lock-side-")
            for v in self.painted["meshes"][model["model"]]["vertices"]
        ]
        xs, _, zs = zip(*points)
        self.assertLess(west["position"][0], min(xs))
        self.assertGreater(east["position"][0], max(xs))
        self.assertGreater(max(zs) - min(zs), 3)
        shift = window_study.FOCAL * 7 / (west["position"][2] - max(zs))
        self.assertTrue(85 < shift < 105)

    def test_windows_reveal_opposite_sides_of_one_lock_house(self):
        west, east = self.houses["resolved_document"]["views"][:2]
        surfaces = [m for m in self.houses["models"] if m["id"].startswith("house-lock-")]
        transform = surfaces[0]["transform"]
        self.assertTrue(all(m["transform"] == transform for m in surfaces))
        body = next(m for m in surfaces if m["material"] == "mat-gallery-bays")
        points = [
            compile_level.transform_point(v, transform)
            for v in self.houses["meshes"][body["model"]]["vertices"]
        ]
        xs = [p[0] for p in points]
        self.assertLess(west["position"][0], min(xs))
        self.assertGreater(east["position"][0], max(xs))
        separation = east["position"][0] - west["position"][0]
        self.assertEqual(separation, 7)
        shift = window_study.FOCAL * separation / (west["position"][2] - max(p[2] for p in points))
        self.assertGreater(shift, 85)
        self.assertLess(shift, 100)

    def test_buildings_reuse_three_atlases(self):
        # A shared page costs another upload if draw order separates its users.
        bindings = [m["material"] for m in self.houses["models"]]
        for mat in {m["material"] for m in self.houses["models"] if m["id"].startswith("house-")}:
            first = bindings.index(mat)
            count = bindings.count(mat)
            self.assertEqual(bindings[first : first + count], [mat] * count)
        unique = {m["id"] for m in self.houses["materials"].values() if m["id"].startswith("mat-gallery-")}
        self.assertEqual(unique, {"mat-gallery-base", "mat-gallery-bays", "mat-gallery-peaks"})
        for material in unique:
            page = self.houses["textures"][self.houses["texture_indices"][material]]
            self.assertEqual((page["width"], page["height"], page["format"]), (64, 32, "CI8"))
            self.assertLessEqual(page["tmem_bytes"], 4096)
        self.assertLessEqual(len(self.houses["textures"]), len(self.strip["textures"]))
        for model in self.houses["models"]:
            if not model["id"].startswith("house-"):
                continue
            self.assertIn(model["material"], unique | {"mat-quay-stone", "mat-quay-slate"})
            if model["material"] in unique:
                for u, v in self.houses["meshes"][model["model"]]["uvs"]:
                    self.assertTrue(1 <= (64 * u) % 32 <= 30 and 1 <= 32 * v <= 30)
