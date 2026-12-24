"""Build Fruit.blend in a fresh background process, or bake the open Fruit.blend."""

import hashlib
import itertools
import json
import sys
from math import cos, pi, sin, tau
from pathlib import Path
from random import Random

import bpy

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "window_study"))
from model import Model, aim, light, material

SOURCE = HERE / "Fruit.blend"


def fruit(model):
    """Turn individual pieces of fruit on their own axes, then vary their tilt and hue."""
    rng = Random(84)
    for bin_index, colors in enumerate(
        (
            ("apple", "crimson"),
            ("pear", "citron"),
            ("grape", "plum"),
            ("orange", "apricot"),
        )
    ):
        for row in range(8):
            for col in range(4):
                x = (bin_index - 1.5) * 0.68 + (col - 1.5) * 0.153 + rng.uniform(-0.018, 0.018)
                y = (row - 3.5) * 0.154 + rng.uniform(-0.02, 0.02)
                z = 1.02 + 0.4 * y + rng.uniform(0.005, 0.062)
                angle, r = rng.random() * tau, rng.uniform(0.077, 0.095)
                name = rng.choice(colors)
                profile = [
                    (0, -1),
                    (0.76, -0.75),
                    (1, -0.3),
                    (0.97, 0.23),
                    (0.74, 0.74),
                    (0.4, 1),
                    (0, 0.78),
                ]
                if bin_index == 1:
                    profile[3:] = [(0.86, 0.22), (0.5, 0.87), (0.36, 1.29), (0, 1.45)]
                rings = []
                for radius, high in profile:
                    rings.append(
                        [
                            (
                                x + r * (cos(a) * radius + high * 0.28 * cos(angle)),
                                y + r * (sin(a) * radius + high * 0.28 * sin(angle)),
                                z + high * r,
                            )
                            for a in [tau * i / 10 for i in range(10)]
                        ]
                    )
                for lower, upper in itertools.pairwise(rings):
                    for i in range(10):
                        model.face(
                            name,
                            list(dict.fromkeys([lower[i - 1], lower[i], upper[i], upper[i - 1]])),
                        )
                if bin_index < 2:
                    tip = rings[-1][0]
                    model.rod("ebony", tip, (tip[0] + 0.01, tip[1], tip[2] + 0.04), 0.007, 5)
                    if rng.random() < 0.5:
                        model.face(
                            "leaf",
                            [
                                tip,
                                (tip[0] - 0.07, tip[1] - 0.055, tip[2] + 0.05),
                                (tip[0] - 0.053, tip[1] + 0.018, tip[2] + 0.041),
                            ],
                        )


def counter(m):
    m.group("counter")
    for i in range(18):
        x = (i - 8.5) * 0.15
        m.box(
            ("cedar", "timber", "walnut", "cedar")[i % 4],
            (x, 0, 0.41),
            (0.148, 1.32, 0.82),
        )
    for s in (-1, 1):
        for z in (0.1, 0.72):
            m.box("ebony", (0, 0.68 * s, z), (2.74, 0.05, 0.127))
            m.box("brass", (0, 0.71 * s, z), (2.74, 0.015, 0.022))
            for i in range(-4, 5):
                m.rod("gold", (i * 0.31, 0.70 * s, z), (i * 0.31, 0.728 * s, z), 0.026)
        m.box("walnut", (s * 1.28, 0, 0.65), (0.14, 1.36, 1.3))
        m.beam("timber", (s * 0.12, -0.692, 0.655), (s * 1.18, -0.692, 0.14), 0.092)
    m.box("iron", (0, -0.718, 0.416), (0.391, 0.04, 0.391), pi / 4)
    for i in range(8):
        a = tau * i / 8
        m.box(
            "brass",
            (0.11 * sin(a), -0.753, 0.416 + 0.11 * cos(a)),
            (0.065, 0.033, 0.155),
            a,
        )
    m.rod("gold", (0, -0.77, 0.416), (0, -0.8, 0.416), 0.08)
    m.group("harvest")
    m.box("walnut", (0, 0, 0.72), (2.72, 1.38, 0.08))
    for i in range(5):
        x = (i - 2) * 0.68
        m.beam("timber", (x, -0.68, 0.785), (x, 0.68, 1.33), 0.064)
    for s in (-1, 1):
        m.box("cedar", (0, s * 0.66, 1.03 + s * 0.264), (2.76, 0.077, 0.133))
    fruit(m)


def canopy(m):
    m.group("canvas")
    for stripe in range(11):
        left = (stripe - 5.5) * 0.28
        dye = "oxblood" if stripe % 2 == 0 else "ochre"

        def cloth(u, v, left=left):
            return (
                left + u * 0.28,
                (v - 0.5) * 1.82,
                2.32 + v * 0.48 - sin(v * pi) * 0.114 + 0.034 * sin(pi * u),
            )

        for i in range(6):
            a, b = i / 6, (i + 1) / 6
            for j in range(10):
                c, d = j / 10, (j + 1) / 10
                m.face(dye, [cloth(a, c), cloth(b, c), cloth(b, d), cloth(a, d)])
            for s in (0, 1):

                def hem(u, h, s=s):
                    x, y, z = cloth(u, s)
                    return x, y, z - h * (0.18 + 0.115 * sin(pi * u))

                for start, end, mat in (
                    (0, 0.76, dye),
                    (0.76, 0.88, "gold"),
                    (0.88, 1, dye),
                ):
                    m.face(mat, [hem(a, end), hem(b, end), hem(b, start), hem(a, start)])
        for j in range(10):
            m.rod("gold", cloth(0.01, j / 10), cloth(0.01, (j + 1) / 10), 0.008, 5)
    m.group("frame")
    for s in (-1, 1):
        h = 2.42 + s * 0.18
        m.box("timber", (0, s * 0.66, h), (2.98, 0.108, 0.117))
        for x in (-1.42, 1.42):
            m.box("timber", (x, s * 0.66, h / 2), (0.12, 0.12, h))
            for z in (0.12, 0.78, 1.89, h - 0.12):
                m.box("iron", (x, s * 0.66, z), (0.137, 0.14, 0.122))
                m.box("brass", (x, s * 0.66, z), (0.145, 0.15, 0.052))
            m.beam("timber", (x, s * 0.66, h - 0.36), (x * 0.75, s * 0.66, h), 0.08)
    m.group("lamps")
    for s in (-1, 1):
        x, y = s * 1.13, -0.655
        m.rod("brass", (x, y, 1.91), (x, y, 2.24), 0.02)
        m.box("glass", (x, y, 1.73), (0.196, 0.194, 0.291))
        for z in (1.57, 1.89):
            m.box("ebony", (x, y, z), (0.254, 0.248, 0.058))
            m.box("gold", (x, y, z), (0.26, 0.25, 0.018))
        for i in (-1, 0, 1):
            m.box("iron", (x + i * 0.095, y - 0.102, 1.73), (0.012, 0.01, 0.3))
        light(
            f"Lamp {s}",
            (x, y - 0.14, 1.68),
            (1, 0.34, 0.075),
            11,
            0.34,
            (x, y + 0.2, 0.85),
        )


def construct():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    m = Model()
    for key, rgb in {
        "apple": "e52318",
        "crimson": "a01921",
        "pear": "c4e531",
        "citron": "e4b62c",
        "grape": "765d97",
        "plum": "4a2e88",
        "orange": "ef6818",
        "apricot": "ff992a",
        "leaf": "458013",
        "cedar": "ad5631",
        "walnut": "513429",
        "oxblood": "941326",
        "ochre": "ffcc6b",
    }.items():
        m.slots[key] = material(key, rgb)
    counter(m)
    canopy(m)
    m.finish()
    scene = bpy.context.scene
    for obj in scene.objects:
        if obj.type == "MESH":
            if obj.name in ("harvest", "canvas"):
                obj.modifiers.clear()
            else:
                obj.modifiers[0].width = 0.004
    scene.world = bpy.data.worlds.new("Indigo")
    scene.world.color = (0.082, 0.125, 0.33)
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 20
    scene.cycles.max_bounces = 1
    scene.cycles.use_denoising = False
    scene.render.film_transparent = True
    scene.view_settings.view_transform = "Standard"
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    light("Dusk", (2, 2, 6), (0.36, 0.54, 1), 550, 3, (0, 0, 1))
    light("Window", (-2, -3, 3.1), (1, 0.54, 0.21), 240, 2.4, (0, 0, 1.4))
    light("Fruit", (0, -0.51, 2), (1, 0.61, 0.31), 26, 1.3, (0, 0, 0.89))
    camera = bpy.data.objects.new("View", bpy.data.cameras.new("View"))
    bpy.context.collection.objects.link(camera)
    camera.location = (3.7, -5.2, 2.53)
    aim(camera, (0, 0, 1.38))
    scene.camera = camera
    bpy.context.preferences.filepaths.save_version = 0
    bpy.ops.wm.save_as_mainfile(filepath=str(SOURCE), compress=True)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def bake():
    scene = bpy.context.scene
    scene.cycles.device = "CPU"
    deps = bpy.context.evaluated_depsgraph_get()
    objects = [o for o in scene.objects if o.type == "MESH"]
    total = sum(len(o.evaluated_get(deps).data.loop_triangles) for o in objects)
    manifest = {
        "source": digest(SOURCE),
        "blender": bpy.app.version_string,
        "triangles": total,
        "captures": {},
    }
    scene.render.resolution_percentage = 100
    scene.render.resolution_x = 640
    scene.render.resolution_y = 480
    overview = HERE.parents[2] / "build" / "wick-stall.png"
    scene.render.filepath = str(overview)
    bpy.ops.render.render(write_still=True)
    camera = scene.camera
    camera.data.type = "ORTHO"

    def plate(name, groups, pos, width, height, top=False):
        # Leave other surfaces in the light paths. Only the camera needs
        # to see through the canopy to resolve the bins of fruit.
        for obj in objects:
            obj.visible_camera = obj.name in groups
        camera.location = pos
        camera.rotation_euler = (0 if top else pi / 2, 0, 0)
        camera.data.ortho_scale = max(width, height)
        scene.render.resolution_x = round(width * 160)
        scene.render.resolution_y = round(height * 160)
        path = HERE / f"{name}.png"
        scene.render.filepath = str(path)
        bpy.ops.render.render(write_still=True)
        manifest["captures"][name] = digest(path)

    plate("wood", ["counter"], (0, -3, 0.41), 2.7, 0.82)
    plate("fruit", ["harvest"], (0, 0, 4), 2.76, 1.38, True)
    plate("canvas", ["canvas"], (0, 0, 4), 3.08, 1.82, True)
    plate("hem", ["canvas"], (0, -3, 2.17), 3.08, 0.32)
    plate("lamp", ["lamps"], (-1.13, -3, 1.73), 0.24, 0.36)
    plate("post", ["frame"], (1.42, -3, 1.12), 0.12, 2.24)
    (HERE / "bake.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    if not bpy.data.filepath:
        construct()
    if Path(bpy.data.filepath) != SOURCE:
        raise ValueError("Use a fresh background process or open Fruit.blend")
    bake()
