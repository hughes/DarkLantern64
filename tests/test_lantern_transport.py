"""Check the resident wall, its capture poses and the ROM's packed inputs."""
import json
import math
from pathlib import Path
import unittest

from PIL import Image

from tools import capture_ares, compile_level, lantern_transport as transport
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


class LanternPackingTests(unittest.TestCase):
    def test_index_order_and_size(self):
        ci4 = bytes([1, 15, 12, 0]) * 512
        self.assertEqual(transport.pack_indices(ci4, 16), bytes([0x1F, 0xC0]) * 512)
        ci8 = bytes(range(256)) * 8
        self.assertEqual(transport.pack_indices(ci8, 256), ci8)
        for data, count in ((ci8, 16), (ci4[:-1], 16), (ci4, 32)):
            with self.assertRaises(ValueError):
                transport.pack_indices(data, count)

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
