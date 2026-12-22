"""Check the two window treatments before ROM capture and profiling."""

import json
import tempfile
import unittest
from io import BytesIO
from math import hypot
from pathlib import Path

from PIL import Image

from tools import capture_ares, compile_bundle, compile_level
from tools import window_study as study


class WindowStudyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            study.generate(root)
            _, entries = compile_bundle.read_manifest(root / "window_study.json", root)
            cls.levels = {
                entry["id"]: compile_level.validate(json.loads(entry["source"].read_bytes()), root)
                for entry in entries
            }
            cls.pages = {path.stem: path.read_bytes() for path in (root / "window_study").glob("*.png")}
        cls.flat = cls.levels["window-flat"]
        cls.depth = cls.levels["window-depth"]

    def test_only_exterior_changes(self):
        self.assertEqual(set(self.levels), {"window-flat", "window-depth"})
        flat, depth = self.flat["resolved_document"], self.depth["resolved_document"]
        self.assertEqual(capture_ares.validate_views(flat), capture_ares.validate_views(depth))
        for cameras in (flat["views"], flat["test_starts"]):
            self.assertLess(next(v["pitch"] for v in cameras if v["id"] == "at-sill"), 0)
        for key in ("environment", "test_starts"):
            self.assertEqual(flat[key], depth[key])
        for key, quay in (
            ("assets", "mesh-quay-"),
            ("materials", "mat-quay-"),
            ("entities", "quay-"),
        ):
            self.assertTrue(any(e["id"].startswith(quay) for e in flat[key]))
            self.assertEqual(
                [e for e in flat[key] if e["id"].startswith(("room-", quay))],
                [e for e in depth[key] if e["id"].startswith(("room-", quay))],
            )
        self.assertEqual(self.flat["kinds"]["spawn"], self.depth["kinds"]["spawn"])
        for level in self.levels.values():
            self.assertTrue(level["colliders"])
            self.assertTrue(all(box["id"].startswith("room-") for box in level["colliders"]))
            self.assertTrue(all(floor["id"].startswith("room-") for floor in level["floors"]))

    def test_resident_geometry_and_opaque_texture_pages(self):
        for name, level in self.levels.items():
            with self.subTest(name=name):
                meshes = [level["meshes"][m["model"]] for m in level["models"]]
                self.assertLessEqual(
                    sum(len(m["indices"]) // 3 for m in meshes),
                    level["limits"]["scene_triangles"],
                )
                self.assertLessEqual(
                    sum(len(m["vertices"]) for m in meshes),
                    level["limits"]["scene_vertices"],
                )
                for m in level["models"]:
                    if m["id"].startswith("room-"):
                        continue
                    mat = level["materials"][m["material"]]
                    self.assertFalse(mat["double_sided"])
                    self.assertEqual(mat["emissive"], [1, 1, 1])
                    tex = level["textures"][level["texture_indices"][m["material"]]]
                    self.assertEqual((tex["width"], tex["height"], tex["format"]), (64, 32, "CI8"))
                    self.assertLessEqual(tex["tmem_bytes"], 4096)
                    with Image.open(BytesIO(level["texture_artifacts"][tex["png_path"]])) as image:
                        self.assertEqual(
                            image.convert("RGBA").getchannel("A").getextrema(),
                            (255, 255),
                        )

    def test_sky_pages_share_both_filter_samples(self):
        # Test the original samples. Independent CI8 palettes can round a shared
        # colour differently after quantization.
        for level, prefix in ((self.flat, "flat"), (self.depth, "sky")):
            for x in range(5):
                for y in range(4):
                    tile = f"{prefix}-{x}-{y}"
                    with (
                        self.subTest(tile=tile),
                        Image.open(BytesIO(self.pages[tile])) as image,
                    ):
                        uv = level["meshes"]["mesh-" + tile]["uvs"]
                        samples = [64 * u for u, _ in uv]
                        self.assertEqual((min(samples), max(samples)), (0.5, 62.5))
                        self.assertEqual({32 * v for _, v in uv}, {0.5, 30.5})
                        if x < 4:
                            with Image.open(BytesIO(self.pages[f"{prefix}-{x + 1}-{y}"])) as right:
                                self.assertEqual(
                                    image.crop((62, 0, 64, 32)),
                                    right.crop((0, 0, 2, 32)),
                                )
                        if y < 3:
                            with Image.open(BytesIO(self.pages[f"{prefix}-{x}-{y + 1}"])) as lower:
                                self.assertEqual(
                                    image.crop((0, 30, 64, 32)),
                                    lower.crop((0, 0, 64, 2)),
                                )

    def test_downward_sightlines_hit_the_canal(self):
        # Standing on the desk puts the eye 2.25 m up at z=0.15. Trace
        # across the field of view to the water, including the two returns.
        triangles = []
        for model in self.depth["models"]:
            if not model["id"].startswith("quay-water-"):
                continue
            mesh = self.depth["meshes"][model["model"]]
            indices = mesh["indices"]
            for i in range(0, len(indices), 3):
                triangles.append([mesh["vertices"][n] for n in indices[i : i + 3]])

        def covers(points, x, z):
            # Upward-facing winding matters because the back faces are culled.
            return all(
                (b[2] - a[2]) * (x - a[0]) - (b[0] - a[0]) * (z - a[2]) >= -1e-5
                for a, b in zip(points, points[1:] + points[:1])
            )

        for slope in (0.75, 1, 2, 3, 4):
            distance = (2.25 - study.window_quay.WATER) / slope
            for u in range(-160, 161, 8):
                x = u * distance / study.FOCAL
                z = 0.15 - distance
                self.assertTrue(any(covers(t, x, z) for t in triangles), (x, z))

    def test_roofs_register_at_spawn_and_move_faster_than_flat_painting(self):
        # Reproject the exported vertices, including the OBJ-to-ROM V flip.
        # Compare the regular panorama inside its horizontal limits, excluding caps.
        eye_z = self.flat["kinds"]["spawn"][0]["transform"]["position"][2]
        near = []
        for model in self.depth["models"]:
            if not model["id"].startswith("roof-"):
                continue
            _, column, row = model["id"].split("-")
            mesh = self.depth["meshes"][model["model"]]
            for point, (u, v) in zip(mesh["vertices"], mesh["uvs"], strict=True):
                x, y, z = compile_level.transform_point(point, model["transform"])
                self.assertGreaterEqual(eye_z - z, 20)
                scale = study.FOCAL / (eye_z - z)
                self.assertAlmostEqual(
                    x * scale + study.WIDTH / 2,
                    (int(column) + 1) * study.DX + u * 64,
                    places=4,
                )
                self.assertAlmostEqual(
                    (1.5 - y) * scale,
                    study.ROOF_TOP + int(row) * study.DY + v * 32,
                    places=4,
                )
                near.append(scale)

        far = []
        for model in self.flat["models"]:
            if model["id"].startswith("flat-"):
                mesh = self.flat["meshes"][model["model"]]
                self.assertEqual(mesh, self.depth["meshes"][model["model"].replace("flat-", "sky-")])
                for point in mesh["vertices"]:
                    x, y, z = compile_level.transform_point(point, model["transform"])
                    if z >= eye_z:
                        continue
                    scale = study.FOCAL / (eye_z - z)
                    if abs(x * scale) < study.WIDTH / 2 - 0.01:
                        self.assertAlmostEqual(hypot(x, eye_z - z), study.FAR, places=4)
                        # Forward depth is shorter at the curved edges. Test
                        # the depth behind the actual 3-column roof strip.
                        if abs(x * scale) <= 1.5 * study.DX + 0.01:
                            self.assertGreater(eye_z - z, 44)
                        far.append(scale)
        # Pixels per metre of lateral camera motion at the authored yaw.
        self.assertTrue(near and far)
        self.assertGreater(min(near), max(far))
        self.assertGreater(max(near), min(near))

        # At the right-hand stop the left gable moves several pixels past the clock.
        gable = study.FOCAL / study.roof_depth(85)
        clock = hypot(study.FOCAL, 106 - study.WIDTH / 2) / study.FAR
        self.assertAlmostEqual(1.2 * (gable - clock), 5, delta=1)
