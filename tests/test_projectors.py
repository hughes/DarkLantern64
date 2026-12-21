"""An ordinary resident room should get the same window shape on host and ROM."""
import json
from pathlib import Path
import tempfile
import unittest

from PIL import Image

from level_fixtures import gameplay_baseline, copy_level_dependencies
from tools import compile_level as compiler, cook_lighting


def window(name="skylight", **fields):
    return dict(id=name, position=[-2, 4, 5], target=[1, 0, 2], **fields)


class ProjectorTests(unittest.TestCase):
    def setUp(self):
        self.room = gameplay_baseline()
        self.room["environment"] = dict(ambient=[.1, .1, .2], moon_color=[.8, .8, 1],
            moon_intensity=1, moon_direction=[1, -1, 0], sky_top=[0, 0, .1], sky_bottom=[0, 0, .2],
            fog_color=[.1, .2, .3], fog_near=10, fog_far=40, exposure=1)

    def test_opt_in_and_validation(self):
        level = self.room
        state = compiler.validate(level)
        self.assertNotIn("dl_demo_projectors", compiler.header(level, state))
        self.assertNotIn("projectors", compiler.play_package(level, state))
        with self.assertRaisesRegex(compiler.ContentError, "night environment"):
            compiler.validate(dict(level, environment=None, projectors=[window()]))
        bad = [
            ([window("pane"+str(i)) for i in range(5)], "at most four"),
            ([window(), window()], "duplicate ID"),
            ([window(level["materials"][0]["id"])], "duplicate ID"),
            ([window(pattern="stained")], "unknown window pattern"),
            ([window(pattern="material", texture="missing")], "textured material"),
            ([window(pattern="material", texture=level["materials"][0]["id"])], "textured material"),
            ([window(texture="unused")], "texture requires"),
            ([window(typo=1)], "unknown projector properties"),
            ([dict(window(), target=[1, 3.75, 2])], "above the receiving floor"),
        ]
        for name, value in dict(width=0, height=33, intensity=5, open_intensity=-1, shaft=True,
                                dust=float("nan"), shadow=2, softness=-.1, color=[1, 1, -1]).items():
            bad.append(([window(**{name: value})], name))
        for lights, reason in bad:
            with self.subTest(lights=lights), self.assertRaisesRegex(compiler.ContentError, reason):
                compiler.validate(dict(level, projectors=lights))

    def test_defaults_clear_and_repeated_glass(self):
        level = dict(self.room, projectors=[window(), window("twin", intensity=.75, open_intensity=0),
            window("clear", pattern="clear", intensity=2), window("bevel", pattern="lattice")])
        state = compiler.validate(level)
        rose, twin, clear, lattice = state["projector_masks"]
        self.assertIsNone(clear)
        self.assertEqual(twin, rose)
        self.assertNotEqual(rose, lattice)
        for mask in (rose, lattice):
            self.assertEqual(len(mask), 32 * 32)
            self.assertEqual(mask[0], 0)
            self.assertGreater(len(set(mask)), 2)
            self.assertTrue(all(0 <= w <= 65535 and (not w or w & 1) for w in mask))
        header = compiler.header(level, state)
        self.assertEqual(header.count("static const uint16_t dl_demo_pane_"), 2)
        self.assertEqual(header.count(".transmission=dl_demo_pane_0"), 2)
        self.assertIn(".projector_count=4", header)
        self.assertIn(".open_intensity=0.0f, .transmission=dl_demo_pane_0", header)
        self.assertIn(".open_intensity=2.0f, .transmission=NULL", header)
        package = compiler.play_package(level, state)
        self.assertEqual(package["projectors"][0], {**compiler.PROJECTOR_DEFAULTS, **window()})
        self.assertNotIn("projector_masks", package)
        scene = compiler.preview_scene(level, state)
        actors = {e["name"]: e for e in scene["entities"]}
        self.assertNotIn("gelTextureUri", actors["Projector clear"]["light"])
        self.assertEqual(actors["Receiver twin"]["transform"]["position"], window()["target"])

    def test_material_pixels_reach_rom_editor_and_dependency_hash(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source, out = root / "scene.json", root / "out"
            copy_level_dependencies(self.room, root)
            self.room["materials"].append(dict(id="glass", color=[1, 1, 1, 1],
                texture=dict(uri="glass.png", format="CI4", width=16, height=16)))
            self.room["projectors"] = [window(pattern="material", texture="glass", shadow=0)]
            source.write_text(json.dumps(self.room))
            image = Image.new("RGBA", (32, 32), (0, 255, 0, 255))
            image.putpixel((0, 0), (255, 0, 0, 128))
            image.putpixel((1, 0), (255, 0, 0, 127))
            image.putpixel((3, 0), (0, 0, 0, 255))
            image.putpixel((4, 0), (7, 6, 7, 255))
            image.putpixel((5, 0), (0, 8, 0, 255))
            image.putpixel((0, 31), (0, 0, 255, 255))
            image.save(root / "glass.png")
            report = compiler.compile_level(source, out)
            self.assertEqual(report["render_settings"]["projectors"], 1)
            header = (out / "generated/demo_level.h").read_text()
            self.assertIn("dl_demo_pane_0[1024] __attribute__((aligned(16)))", header)
            self.assertIn("0xf801, 0x0000, 0x07c1, 0x0000, 0x0000, 0x0041", header)
            self.assertIn("0x003f, 0x07c1", header)
            scene = json.loads((out / "editor-assets/levels/first_room.json").read_bytes())
            light = next(e for e in scene["entities"] if e["name"] == "Projector skylight")["light"]
            self.assertFalse(light["castShadows"])
            self.assertEqual(light["gelTextureUri"], "file://textures/pane-skylight.png")
            with Image.open(out / "editor-assets/textures/pane-skylight.png") as pane:
                self.assertEqual(pane.size, (32, 32))
                self.assertEqual(pane.getpixel((0, 0)), (255, 0, 0))
                self.assertEqual(pane.getpixel((1, 0)), (0, 0, 0))
                self.assertEqual(pane.getpixel((0, 31)), (0, 0, 255))
            image.putpixel((0, 0), (255, 255, 255, 255))
            image.save(root / "glass.png")
            after = compiler.compile_level(source, out)
            self.assertNotEqual(after["source_sha256"], report["source_sha256"])
            self.assertIn("0xffff, 0x0000, 0x07c1", (out / "generated/demo_level.h").read_text())

    def test_vesper_hall_ordinary_cook_and_playthrough(self):
        src = Path(__file__).resolve().parents[1] / "src"
        cc, env, _ = cook_lighting.host_compiler()
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp)
            source = src.parent / "content/vesper_hall.json"
            report = compiler.compile_level(source, out)
            settings = report["render_settings"]
            self.assertTrue(settings["hardware_aa"])
            self.assertEqual(settings["projectors"], 1)
            self.assertIn("mat-sunburst", settings["detail"])
            self.assertIn("mat-mercury", settings["metals"])
            data = json.loads(source.read_bytes())
            preview = compiler.preview_scene(data, compiler.validate(data, source.parent))
            glass = next(m for m in preview["materials"] if m["name"] == "mat-sunburst")
            self.assertEqual(glass["textures"]["albedo"], glass["textures"]["emissive"])
            camera = next(e for e in preview["entities"] if e["name"] == "Editor camera")
            start = next(e for e in data["entities"] if e["kind"] == "spawn")
            x, y, z = start["transform"]["position"]
            self.assertEqual(camera["transform"]["position"], [x, y+1.5, z])
            exe = out / "hall.exe"
            cook_lighting.run([cc, *cook_lighting.FLAGS, "-I" + str(src), "-I" + str(out/"generated"),
                               src/"game.c", Path(__file__).with_name("vesper_hall.c"), "-lm", "-o", exe], env)
            cook_lighting.run([exe], env)

    def test_portable_projection_and_rigid_casters(self):
        cc, env, _ = cook_lighting.host_compiler()
        src = Path(__file__).resolve().parents[1] / "src"
        with tempfile.TemporaryDirectory() as temp:
            exe = Path(temp) / "projectors.exe"
            cook_lighting.run([cc, *cook_lighting.FLAGS, "-I" + str(src),
                               Path(__file__).with_name("projectors.c"), "-lm", "-o", exe], env)
            cook_lighting.run([exe], env)
