import json
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch

from tools import sponza_level
from tools.verify_sponza_physics import ROOT, check_scene_colliders, verify


CONTENT = ROOT / "content"
LEVEL = CONTENT / "sponza_courtyard.json"
GEOMETRY = CONTENT / "assets/sponza/geometry.json"


class AuthoredSponzaPhysics(unittest.TestCase):
    def test_actual_core_traverses_authored_stairs_and_respects_stacked_floors(self):
        with tempfile.TemporaryDirectory() as directory:
            report = verify(Path(directory), LEVEL)
        self.assertTrue(report["passed"])
        sides = ("east", "north", "south", "west")
        self.assertEqual(report["fitted_proxies"], ["sponza-collision-parapet-" + side for side in sides])
        for side in sides:
            self.assertIn(f"content/assets/sponza/models/parapet-{side}.obj", report["input_sha256"])
        self.assertEqual(report["traversals"], 36)
        self.assertTrue(report["level_colliders_included"])
        self.assertGreater(report["actor_samples"], 5000)
        self.assertEqual(report["clearance_checks"], 6)
        self.assertEqual(report["los_checks"], 12)
        self.assertTrue(report["mission_ordinary_guards"])
        self.assertGreater(report["mission_seconds"], 60)

    def test_bounds_require_current_import_mesh_and_review(self):
        data = json.loads(GEOMETRY.read_bytes())
        for change in ("import", "source_sha256", "baseline_export_sha256", "review", "link"):
            with self.subTest(change=change):
                scene = json.loads(LEVEL.read_bytes())
                state = next(iter(scene["blender_imports"].values()))
                owner = "sponza-parapet-north"
                visual = next(e for e in scene["entities"] if e["id"] == owner)
                if change == "import":
                    del scene["blender_imports"]
                elif change == "review":
                    for row in (visual, state["entities"][owner]):
                        row["collision_authoring"]["review_boxes"][0][0] += .01
                elif change == "link":
                    visual["collision_authoring"]["colliders"].append("sponza-collision-parapet-east")
                else:
                    state["meshes"][visual["model"]][change] = "0"*64
                with self.assertRaisesRegex(ValueError, "bounds (import|source|owner)|proxy differs"):
                    check_scene_colliders(data, scene, CONTENT, {})

    def test_collision_drift_cannot_be_approved_by_editing_both_snapshots(self):
        data = json.loads(GEOMETRY.read_bytes())
        scene = json.loads(LEVEL.read_bytes())
        entities = {e["id"]: e for e in scene["entities"]}
        imported = next(iter(scene["blender_imports"].values()))["entities"]
        ident = "sponza-collision-parapet-west"
        entities[ident]["collider"]["center"][0] += .0000001
        with self.assertRaisesRegex(ValueError, "Level collision differs from fitted mesh"):
            check_scene_colliders(data, scene, CONTENT, {})
        imported[ident]["collider"]["center"][0] += .0000001
        with self.assertRaisesRegex(ValueError, "Blender proxy differs from fitted mesh"):
            check_scene_colliders(data, scene, CONTENT, {})

    def test_original_boxes_still_require_the_geometry_manifest(self):
        for ident in ("sponza-collision-column-north-0", "sponza-collision-parapet-south"):
            with self.subTest(ident=ident):
                data = json.loads(GEOMETRY.read_bytes())
                box = next(e for e in data["colliders"] if e["id"] == ident)
                box["collider"]["half_size"][0] += .001
                with self.assertRaisesRegex(ValueError, "differs from geometry"):
                    check_scene_colliders(data, json.loads(LEVEL.read_bytes()), CONTENT, {})

    def test_pristine_assembly_requires_exact_generated_boxes(self):
        # Capture both authoring outputs in memory. Never replace the saved level.
        with patch.object(sponza_level, "write_json") as publish, patch("builtins.print"):
            sponza_level.assemble()
        path, original = publish.call_args.args
        self.assertEqual(path, LEVEL)
        self.assertNotIn("blender_imports", original)
        data = json.loads(GEOMETRY.read_bytes())
        self.assertEqual(check_scene_colliders(data, original, CONTENT, {}), [])
        north = next(e for e in original["entities"] if e["id"] == "sponza-collision-parapet-north")
        north["collider"]["half_size"][2] += 1e-7
        with self.assertRaisesRegex(ValueError, "Level collision differs from geometry: sponza-collision-parapet-north"):
            check_scene_colliders(data, original, CONTENT, {})


if __name__ == "__main__":
    unittest.main()
