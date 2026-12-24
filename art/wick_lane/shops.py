"""Rebuild Wick Lane's four master shop bays in a new background Blender process."""

import sys
from math import cos, sin, tau
from pathlib import Path

import bpy

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "window_study"))
from model import Model, aim, light


def paint(image):
    mat = bpy.data.materials.new("Painted shop joinery")
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    pigment = nodes.new("ShaderNodeTexImage")
    pigment.image = image
    shader = nodes["Principled BSDF"]
    links.new(pigment.outputs[0], shader.inputs["Base Color"])
    links.new(pigment.outputs[0], shader.inputs["Emission Color"])
    shader.inputs["Emission Strength"].default_value = 0.73
    shader.inputs["Roughness"].default_value = 0.93
    return mat


def shop(m, i):
    m.group(("physic", "bread", "moon", "wick")[i])
    # Model in local metres with the front facing Blender -Y. The copper
    # lanterns and shop wares sit behind the new frame, painted into the glass.
    door_left = i in (0, 3)
    left, right = (1.57, 4.58) if door_left else (0.22, 3.23)
    door = 0.82 if door_left else 3.98
    m.box("paint", (2.4, 0.14, 1.4), (4.8, 0.28, 2.8))
    m.box("paint", (2.4, -0.09, 3.85), (4.8, 0.92, 2.1))
    m.box("paint", ((left + right) / 2, -0.15, 1.37), (right - left, 0.36, 2.74))
    for x in (0.09, left, right, 4.71):
        m.box("paint", (x, -0.21, 1.4), (0.17, 0.46, 2.8))
        for z, width, h, mat in (
            (0.15, 0.21, 0.3, "stone"),
            (0.32, 0.23, 0.07, "lightstone"),
            (2.51, 0.22, 0.06, "brass"),
            (2.63, 0.27, 0.16, "timber"),
        ):
            m.box(mat, (x, -0.22, z), (width, 0.53, h))
        for z in (0.45, 2.41):
            m.rod("brass", (x, -0.43, z), (x, -0.47, z), 0.04)
    for z, d, h in ((0.11, 0.44, 0.15), (1.04, 0.5, 0.11), (1.12, 0.45, 0.05), (2.58, 0.43, 0.12)):
        m.box("paint", ((left + right) / 2, -d / 2, z), (right - left, d, h))
    for j in range(1, 4):
        x = left + j * (right - left) / 4
        m.box("ebony" if i != 2 else "iron", (x, -0.356, 1.84), (0.048, 0.06, 1.44))
        m.box("paint", (x, -0.366, 0.59), (0.066, 0.1, 0.85))
    # Iron pulls, brass studs, threshold and carved corbels.
    x, center = ((1.23, 1.44), (3.6, 1.39), (3.78, 1.39), (1.02, 1.42))[i]
    m.rod("brass", (x, 0, center + 0.1), (x, -0.1, center + 0.1), 0.085)
    for j in range(16):

        def point(t):
            return x + 0.105 * cos(t), -0.095, center + 0.115 * sin(t)

        m.rod("gold", point(j * tau / 16), point((j + 1) * tau / 16), 0.023, 8)
    for j in range(5):
        m.box("stone", (door + (j - 2) * 0.26, -0.17, 0.065), (0.258, 0.39, 0.13))
    for x in (0.21, 1.48, 3.25, 4.59):
        m.beam("timber", (x, -0.12, 2.18), (x, -0.69, 2.84), 0.14)
        m.box("timber", (x, -0.33, 2.81), (0.23, 0.78, 0.23))
        m.rod("brass", (x, -0.71, 2.81), (x, -0.76, 2.81), 0.063)
    for x in (0.085, 2.4, 4.715):
        m.box("paint", (x, -0.58, 3.85), (0.17, 0.15, 2.1))
    for x in (1.2, 3.6):
        m.box("paint", (x, -0.63, 4.02), (1.35, 0.24, 1.23))
        for z in (3.39, 4.67):
            m.box("timber", (x, -0.698, z), (1.49, 0.33, 0.095))
        for dx in (-0.64, 0, 0.64):
            m.box("ebony", (x + dx, -0.76, 4.02), (0.069, 0.09, 1.22))
        for dx in (-0.77, 0.77):
            m.beam("ebony", (x + dx, -0.58, 3.51), (x + 1.41 * dx, -0.58, 3.02), 0.112)
    for z in (2.96, 4.83):
        m.box("timber", (2.4, -0.6, z), (4.8, 0.2, 0.14))


def main():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    image = bpy.data.images.load(str(HERE / "shops.png"))
    image.pack()
    image.filepath = "//shops.png"
    m = Model()
    m.slots["paint"] = paint(image)
    for i in range(4):
        shop(m, i)
    m.finish()
    for i, name in enumerate(m.groups):
        obj = bpy.data.objects[name]
        obj.location.x = i * 4.8
        obj["bay"] = i
        mesh = obj.data
        uv = mesh.uv_layers.new()
        # Align the midrail of each painted plate with the jetty in metres.
        rail = (270 if i < 2 else 249) / 627
        for loop in mesh.loops:
            x, _, z = mesh.vertices[loop.vertex_index].co
            t = (1 - rail) * z / 2.8 if z <= 2.8 else 1 - rail * (4.9 - z) / 2.1
            uv.data[loop.index].uv = ((i % 2 + x / 4.8) / 2, (1 - i // 2 + t) / 2)
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 96
    scene.cycles.max_bounces = 2
    scene.cycles.use_denoising = False
    scene.view_settings.view_transform = "Standard"
    scene.world = bpy.data.worlds.new("Moonlight")
    scene.world.color = (0.035, 0.067, 0.173)
    light("Moon", (5, -6, 11), (0.31, 0.52, 1), 1150, 8, (9.6, 0, 2))
    for x in (3.1, 6.5, 17.45):
        light("Lamplight", (x, -1.55, 1.87), (1, 0.39, 0.082), 42, 1.6, (x, 0, 1.46))
    camera = bpy.data.objects.new("Shop row", bpy.data.cameras.new("Shop row"))
    bpy.context.collection.objects.link(camera)
    camera.location = (4, -14, 3)
    camera.data.lens = 25
    aim(camera, (9.2, 0, 2.4))
    scene.camera = camera
    bpy.context.preferences.filepaths.save_version = 0
    bpy.ops.wm.save_as_mainfile(filepath=str(HERE / "Shops.blend"), compress=True)


if __name__ == "__main__":
    main()
