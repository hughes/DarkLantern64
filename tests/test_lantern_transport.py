"""Check the resident wall, its capture poses and the ROM's packed inputs."""
import ast
import json
import math
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

from tools import build, capture_ares, compile_level, lantern_transport as transport
from tools import lantern_wall_reference as reference


CONTENT = Path(__file__).resolve().parents[1] / "content"


class LanternFixtureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.scene = json.loads((CONTENT / "lantern_lab.json").read_bytes())
        cls.level = compile_level.validate(cls.scene, CONTENT)

    def test_lighting_and_capture_alignment(self):
        transport.validate_scene(self.scene)
        views = capture_ares.validate_views(self.scene)
        self.assertEqual([v["id"] for v in views],
                         ["vertex", "ci4", "ci8", "off", "warm", "cool", "mixed", "oblique"])
        self.assertEqual(list(transport.VIEWS.values()),
                         [(0, 4, 4), (1, 4, 4), (2, 4, 4), (2, 0, 0),
                          (2, 4, 0), (2, 0, 4), (2, 1, 3), (2, 4, 4)])
        for view in views[:7]:
            self.assertEqual((view["position"], view["yaw"], view["pitch"]),
                             ([0, 0, 2.4], 180, 0), view["id"])
        self.assertNotEqual(views[-1]["yaw"], views[0]["yaw"])

    def test_return_to_vertex_changes_only_mode_after_indexed_relight(self):
        sequence = list(transport.TRANSITIONS.items())
        self.assertEqual(len(sequence), len(self.scene["views"]))
        self.assertEqual(sequence[:5], [
            ("vertex-mixed", (0, 1, 3)), ("vertex-full", (0, 4, 4)),
            ("ci8-off", (2, 0, 0)), ("ci8-mixed", (2, 1, 3)), ("vertex-return", (0, 1, 3))])
        self.assertEqual(sequence[-1], ("vertex-oblique", (0, 4, 4)))

    def test_build_variants_cannot_leak_into_ordinary_roms(self):
        for flags in (dict(lantern_patches=2), dict(lantern_per_corner=True), dict(lantern_sweep=True),
                      dict(lantern_lab=True, lantern_patches=3), dict(lantern_lab=True, lantern_transitions=True),
                      dict(lantern_lab=True, lantern_sweep=True, capture=True)):
            with self.subTest(flags=flags), self.assertRaises(ValueError):
                build.build_rom(None, **flags)

    def test_transition_check_rejects_hud_only_and_stale_wall(self):
        size = 320 * 240 * 3
        dark = (320, 240, bytes(size))
        lit = (320, 240, b"\xff" * size)
        frames = {1: dark, 2: lit, 3: dark, 4: lit, 5: dark}
        capture_ares.verify_lantern_transitions(frames)
        for index in (2, 4, 5):
            with self.subTest(index=index), self.assertRaises(ValueError):
                capture_ares.verify_lantern_transitions({**frames, index: (320, 240, b"\xff" + bytes(size-1))})

    def test_only_the_wall_binds_texture_zero_and_uses_the_reference_albedo(self):
        indices = self.level["texture_indices"]
        self.assertEqual(indices, {"mat-lantern-wall": 0})
        receivers = [m["id"] for m in self.level["models"] if m["material"] in indices]
        self.assertEqual(receivers, ["lantern-wall"])
        material = self.level["materials"]["mat-lantern-wall"]
        self.assertEqual(material["color"], [1, 1, 1, 1])
        texture = material["texture"]
        self.assertEqual((texture["format"], texture["width"], texture["height"]), ("RGBA16", 64, 32))
        expected = bytes(round(255 * math.sqrt(c)) for pixel in reference.albedo() for c in pixel)
        with Image.open(CONTENT / texture["uri"]) as image:
            self.assertEqual(image.size, (64, 32))
            self.assertEqual(image.convert("RGB").tobytes(), expected)

    def test_cooked_uvs_cover_the_front_facing_wall_from_top_left(self):
        wall = self.level["by_id"]["lantern-wall"]
        self.assertEqual(wall["transform"], dict(position=[0, 1.5, 0], rotation=[0, 0, 0], scale=[1, 1, 1]))
        mesh = self.level["meshes"][wall["model"]]
        vertices, indices = mesh["vertices"], mesh["indices"]
        self.assertEqual(len(vertices), 17 * 9)
        self.assertEqual(len(indices), 16 * 8 * 6)
        self.assertEqual({tuple(mesh["uvs"][i]) for i in indices},
                         {(i / 16, j / 8) for j in range(9) for i in range(17)})
        for (x, y, z), (u, v) in zip(vertices, mesh["uvs"], strict=True):
            self.assertEqual((x, y, z), ((u - .5) * reference.WALL_WIDTH, (.5 - v) * reference.WALL_HEIGHT, 0))
        for i in range(0, len(indices), 3):
            a, b, c = (vertices[j] for j in indices[i:i+3])
            # Each 25 cm grid cell contains two triangles facing +Z.
            self.assertEqual((b[0]-a[0])*(c[1]-a[1]) - (b[1]-a[1])*(c[0]-a[0]), .25**2)

    def test_draw_order_splits_at_the_horizontal_seam(self):
        wall = self.level["by_id"]["lantern-wall"]
        mesh = self.level["meshes"][wall["model"]]
        v = [mesh["uvs"][i][1] for i in mesh["indices"]]
        self.assertEqual(len(v), 2 * 128 * 3)
        self.assertEqual((min(v[:384]), max(v[:384])), (.5, 1))
        self.assertEqual((min(v[384:]), max(v[384:])), (0, .5))


class LanternPackingTests(unittest.TestCase):
    def test_index_order_and_size(self):
        ci4 = bytes([1, 15, 12, 0]) * 512
        self.assertEqual(transport.pack_indices(ci4, 16), bytes([0x1F, 0xC0]) * 512)
        ci8 = bytes(range(256)) * 8
        self.assertEqual(transport.pack_indices(ci8, 256), ci8)
        for data, count in ((ci8, 16), (ci4[:-1], 16), (ci4, 32)):
            with self.assertRaises(ValueError):
                transport.pack_indices(data, count)

    def test_wall_spans_require_a_gutter_for_each_half(self):
        self.assertEqual(transport.patch_rows(1), ((0, 32),))
        self.assertEqual(transport.patch_rows(2), ((15, 32), (0, 17)))
        for patches in (0, 3, 1.0, True):
            with self.assertRaises(ValueError):
                transport.patch_rows(patches)
        with self.assertRaises(ValueError):
            transport.pack_indices(bytes(64 * 16), 16, height=17)

    def test_header_reconstructs_each_patch_with_its_own_table_and_gutter(self):
        # Four exactly representable responses, with distinct rows on both
        # sides of the seam. Each half needs only three of the four entries.
        warm = [(.25, 0, 0)] * 15 + [(.5, 0, 0), (.75, 0, 0)] + [(1, 0, 0)] * 15
        dark = [(0, 0, 0)] * (64 * 32)
        layers = (dark, [rgb for rgb in warm for _ in range(64)], dark)

        def array(declaration):
            body = header.split(declaration + " = ", 1)[1].split(";", 1)[0]
            return ast.literal_eval(body.replace("{", "[").replace("}", "]"))

        with tempfile.TemporaryDirectory() as root, patch.object(reference, "bake", return_value=layers), \
                patch("tools.lantern_vertices.vertex_tables", return_value=[(0,) * 9]):
            path = Path(root) / "lantern_data.h"
            for patches, height in ((1, 32), (2, 17)):
                transport.write_header(CONTENT / "lantern_lab.json", Path(root), path, patches, transitions=patches == 2)
                header = path.read_text(encoding="ascii")
                states = transport.TRANSITIONS if patches == 2 else transport.VIEWS
                self.assertEqual(array("lab_views[]"), [list(state) for state in states.values()])
                for name, count in (("ci4", 16), ("ci8", 256)):
                    size = 64 * height // (2 if count == 16 else 1)
                    images = array(f"{name}_indices[{patches}][{size}] __attribute__((aligned(16)))")
                    tables = array(f"{name}_response[{patches}][{count}][9]")
                    for image, table, (start, stop) in zip(images, tables, transport.patch_rows(patches), strict=True):
                        self.assertEqual(len(image), size)
                        self.assertEqual(len(table), count)
                        indices = [i for b in image for i in (b >> 4, b & 15)] if count == 16 else image
                        actual = [table[i][3] for i in indices]
                        expected = [int(rgb[0] * 4096) for rgb in warm[start:stop] for _ in range(64)]
                        self.assertEqual(actual, expected)

    def test_q4_12_and_rgb555_preserve_independent_lamp_weights(self):
        table = transport.quantize([(1/8192, .25, 0, 1, 0, 0, 0, .75, 2)])
        self.assertEqual(table, [(1, 1024, 0, 4096, 0, 0, 0, 3072, 8192)])
        self.assertEqual(transport.palette(table, 0, 0), [(0, 16, 0)])
        self.assertEqual(transport.palette(table, 1, 0), [(16, 16, 0)])
        self.assertEqual(transport.palette(table, 0, 1), [(0, 21, 22)])
        self.assertEqual(transport.palette(table, 4, 4), [(31, 31, 31)])

    def test_out_of_range_coefficients_and_weights_are_rejected(self):
        for value in (-.01, 16, math.nan):
            with self.assertRaises(ValueError):
                transport.quantize([(value,) * 9])
        for weight in (-1, 5, .5, True):
            with self.assertRaises(ValueError):
                transport.palette([(0,) * 9], 0, weight)
