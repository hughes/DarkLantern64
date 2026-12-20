"""Exercise the authored Meridian watchman, gate, lantern and loot in the portable core."""
import json
from pathlib import Path
import subprocess
import tempfile
import unittest

from tools import compile_level, cook_lighting


ROOT = Path(__file__).resolve().parents[1]


class MeridianGameTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        source = ROOT / "content/meridian.json"
        state = compile_level.validate(json.loads(source.read_bytes()), source.parent)
        header = compile_level.header(state["resolved_document"], state)
        compiler, cls.env, _ = cook_lighting.host_compiler()
        tmp = tempfile.TemporaryDirectory(prefix="meridian-game-")
        cls.addClassCleanup(tmp.cleanup)
        folder = Path(tmp.name)
        (folder / "demo_level.h").write_text(header, encoding="utf-8")
        cls.executable = folder / "meridian-game.exe"
        cls.compile = [compiler, *cook_lighting.FLAGS, "-DDL_MERIDIAN=1",
                           "-I" + tmp.name, "-I" + str(ROOT / "src"),
                           ROOT / "src/game.c", ROOT / "src/animation.c", ROOT / "src/meridian_lantern.c",
                           ROOT / "src/meridian_archive.c", ROOT / "src/render_transform.c",
                           ROOT / "tests/meridian_game.c", "-lm"]
        cook_lighting.run([*cls.compile, "-o", cls.executable], cls.env)

    def check_route(self, route, executable=None):
        result = subprocess.run([executable or self.executable, route], env=self.env, timeout=30, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_watchman_patrol_and_moving_lantern(self):
        self.check_route("patrol")

    def test_listening_take_stops_paces_and_raises_the_actual_lantern(self):
        exe = self.executable.with_name("listening.exe")
        cook_lighting.run([*self.compile, "-DDL_MERIDIAN_LISTEN=1", "-o", exe], self.env)
        self.check_route("listen", exe)

    def test_watchman_line_of_sight_exposure_chase_and_capture(self):
        self.check_route("exposure")

    def test_archive_lamps_quarter_steps_occlusion_and_reset(self):
        self.check_route("archive")

    def test_watchman_uses_archive_lights_in_both_display_modes(self):
        self.check_route("archive-perception")

    def test_twelve_lamps_change_gameplay_visibility_independently(self):
        self.check_route("chamber-lights")

    def test_chamber_selection_group_dimming_and_reset(self):
        self.check_route("chamber-controls")

    def test_north_gate_alignment_passage_light_and_sound_occlusion(self):
        self.check_route("gate")

    def test_walk_from_spawn_up_the_gallery_and_collect_all_three_treasures(self):
        self.check_route("loot")

    def test_indexed_stairs_gate_and_visibility_match_scalar_every_tick(self):
        self.check_route("indexed")
