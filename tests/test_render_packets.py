import tempfile
import unittest
from pathlib import Path

from tools import build, cook_lighting


class RenderPacketTests(unittest.TestCase):
    def test_gameplay_display_defaults_and_overrides(self):
        expected = ("512x240-dedither", True)
        for levels in ([], [{}], [{"hardware_aa": False}, {}]):
            self.assertEqual(build.resolve_display(None, "t3d", levels, None), expected)
        off = [{"hardware_aa": False}]
        self.assertEqual(build.resolve_display(None, "t3d", off, None), ("512x240", False))
        self.assertEqual(build.resolve_display(None, "t3d", off, True), expected)
        self.assertEqual(build.resolve_display(None, "t3d", [{}], False), ("512x240", False))
        self.assertEqual(build.resolve_display(None, "t3d", off, None, meridian=True), expected)
        self.assertEqual(build.resolve_display(None, "cpu", [{}], None), ("320x240", False))
        self.assertEqual(build.resolve_display(None, "t3d", [{}], None, fixed_capture=True), ("320x240", True))
        for mode in build.DISPLAY_MODES:
            self.assertEqual(build.resolve_display(mode, "t3d", [{}], None), (mode, True))
        for mode in build.DEDITHER_MODES:
            with self.assertRaisesRegex(ValueError, "requires hardware AA"):
                build.build_rom(None, display_mode=mode, hardware_aa=False)

    def test_default_only_selects_resident_tiny3d_scenes(self):
        ordinary = dict(renderer="t3d", bundle=None, meridian=False, lantern_lab=False)
        self.assertTrue(build.default_scene_hybrid(**ordinary))
        for changes in (dict(renderer="cpu"), dict(bundle=Path("menu.json")),
                        dict(meridian=True), dict(lantern_lab=True)):
            with self.subTest(changes=changes):
                self.assertFalse(build.default_scene_hybrid(**(ordinary | changes)))

    def test_incompatible_flags_fail_before_cooking(self):
        for key in ("scene_hybrid", "hardware_aa", "scene_detail"):
            with self.subTest(option=key), self.assertRaisesRegex(ValueError, "Tiny3D"):
                build.build_rom(None, renderer="cpu", **{key: True})
        for key in ("scene_hybrid", "scene_detail"):
            with self.subTest(option=key), self.assertRaisesRegex(ValueError, "dedicated"):
                build.build_rom(None, meridian=True, **{key: True})
        with self.assertRaisesRegex(ValueError, "Lantern Lab"):
            build.build_rom(None, lantern_lab=True, scene_detail=True)

    def test_static_roles_stream_planning_and_conservative_packet_visibility(self):
        compiler, env, _ = cook_lighting.host_compiler()
        with tempfile.TemporaryDirectory() as temp:
            exe = Path(temp) / "render_packets.exe"
            src = build.ROOT / "src"
            cook_lighting.run([compiler, *cook_lighting.FLAGS, "-I" + str(src),
                               Path(__file__).with_name("render_packets.c"),
                               src / "render_batches.c", "-o", exe], env)
            cook_lighting.run([exe], env)
