import tempfile
import unittest
from pathlib import Path

from tools import build, cook_lighting


class RenderPacketTests(unittest.TestCase):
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
