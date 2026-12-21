"""Author a level, then check its ROM table, preview settings and build inputs."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest

from level_fixtures import gameplay_baseline
from tools import compile_level


ROOT = Path(__file__).resolve().parents[1]


class SurfaceSettingsTests(unittest.TestCase):
    def setUp(self):
        self.level = gameplay_baseline()

    def test_unspecified_aa_is_on_and_authored_off_survives_cooking(self):
        with tempfile.TemporaryDirectory() as temp:
            source = Path(temp)/"test.json"
            for settings, expected in (({}, True), ({"hardware_aa": False}, False)):
                self.level["render_settings"] = settings
                source.write_text(json.dumps(self.level), encoding="utf-8")
                report = compile_level.compile_level(source, Path(temp)/"out", ROOT/"content", authoring=True)
                self.assertIs(report["render_settings"]["hardware_aa"], expected)

    def test_legacy_levels_do_not_allocate_surface_table(self):
        state = compile_level.validate(self.level)
        self.assertNotIn("dl_demo_surfaces", compile_level.header(self.level, state))
        self.assertTrue(all(m["metallic"] == 0 for m in compile_level.preview_scene(self.level, state)["materials"]))

    def test_surface_order_preview_and_build_selection(self):
        self.level["render_settings"] = {"hardware_aa": True}
        brass, steel = self.level["materials"][:2]
        self.level["assets"].append(dict(id="pane", uri="models/lantern-wall.obj"))
        self.level["assets"].append(dict(id="pane-spare", uri="models/lantern-wall.obj"))
        for obj in self.level["entities"]:
            if obj.get("material") == brass["id"]:
                obj["model"] = "pane"
        brass.update(finish="brass", polish=.2, detail=True,
                     texture=dict(uri="textures/lantern-wall.png", width=16, height=16, format="RGBA16"))
        steel.update(finish="steel", polish=1)
        before = deepcopy(self.level)
        state = compile_level.validate(self.level)
        with tempfile.TemporaryDirectory() as temp:
            source = Path(temp)/"surface.json"
            source.write_text(json.dumps(self.level), encoding="utf-8")
            out = Path(temp)/"out"
            report = compile_level.compile_level(source, out, ROOT/"content", authoring=True)
            header = (out/"generated/demo_level.h").read_text()
            preview = json.loads((out/"editor-assets/levels/first_room.json").read_text())
        self.assertEqual(before, self.level)
        self.assertTrue(report["material_uvs"]["pane"])
        self.assertTrue(report["material_uvs"]["pane-spare"])
        self.assertFalse(report["material_uvs"][next(asset["id"] for asset in self.level["assets"]
                                                  if asset["uri"] == "models/block.obj")])
        self.assertEqual(report["detail_advice"][brass["id"]]["status"], "streamed")
        self.assertEqual(report["render_settings"], dict(hardware_aa=True, projectors=0, detail=[brass["id"]],
                                                         metals=[brass["id"], steel["id"]]))
        self.assertIn(".surfaces=dl_demo_surfaces", header)
        rows = header.split("dl_demo_surfaces[] = {\n")[1].split("\n};")[0].split(",\n")
        expected = {brass["id"]: "{DL_FINISH_BRASS, 51, 1}", steel["id"]: "{DL_FINISH_STEEL, 255, 0}"}
        self.assertEqual([line.strip() for line in rows],
                         [expected.get(e["material"], "{DL_FINISH_MATTE, 204, 0}") for e in state["models"]])
        gold, silver = preview["materials"][:2]
        self.assertEqual(gold["metallic"], .9)
        self.assertIn("albedo", gold["textures"])
        self.assertLess(gold["baseColor"][2], brass["color"][2])
        self.assertLess(silver["roughness"], gold["roughness"])

    def test_strict_surface_and_level_settings(self):
        for key, value in (("finish", "chrome"), ("finish", []), ("polish", True), ("polish", 1.01),
                           ("polish", -.1), ("polish", float("nan")), ("detail", 1), ("detail", True)):
            data = deepcopy(self.level)
            data["materials"][0][key] = value
            with self.subTest(key=key, value=value), self.assertRaisesRegex(compile_level.ContentError, key):
                compile_level.validate(data)
        for settings in (1, None, {"hardware_aa": 1}, {"unknown": True}):
            self.level["render_settings"] = settings
            with self.subTest(settings=settings), self.assertRaisesRegex(compile_level.ContentError, "render_settings"):
                compile_level.validate(self.level)
