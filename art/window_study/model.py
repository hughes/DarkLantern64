"""Build the Canal Gallery source architecture in a fresh Blender background process."""

import sys
from math import cos, sin, tau
from pathlib import Path

import bpy
from mathutils import Vector

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
PALETTE = {
    "timber": "724936",
    "ebony": "301e25",
    "brass": "ad6932",
    "gold": "eea944",
    "slate": "384564",
    "tile": "435579",
    "blue": "2c3757",
    "plaster": "a79587",
    "shadow": "161624",
    "stone": "757382",
    "mortar": "413f4a",
    "lightstone": "a19a98",
    "glass": "ffb43c",
    "amber": "ff8813",
    "honey": "e75607",
    "darkglass": "17213a",
    "red": "a53524",
    "iron": "363448",
}


def material(name, rgb):
    mat = bpy.data.materials.new(name)
    values = [(n / 255) ** 2.2 for n in bytes.fromhex(rgb)]
    mat.diffuse_color = (*values, 1)
    if not mat.use_nodes:
        mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = mat.diffuse_color
    bsdf.inputs["Roughness"].default_value = 0.68
    if name in ("iron", "gold", "brass", "darkglass"):
        bsdf.inputs["Metallic"].default_value = 0.52
        bsdf.inputs["Roughness"].default_value = 0.32
    if name in ("glass", "amber", "honey"):
        bsdf.inputs["Emission Color"].default_value = mat.diffuse_color
        bsdf.inputs["Emission Strength"].default_value = {"glass": 1.68, "amber": 1.43, "honey": 1.19}[name]
    return mat


class Model:
    """Parts sharing a capture volume are one Blender mesh with material slots."""

    def __init__(self):
        self.groups = {}
        self.slots = {key: material(key, value) for key, value in PALETTE.items()}

    def group(self, name):
        self.verts, self.faces, self.mats = self.groups.setdefault(name, ([], [], []))

    def surface(self, mat, vertices, faces):
        offset = len(self.verts)
        self.verts.extend(vertices)
        for indices in faces:
            self.faces.append(tuple(i + offset for i in indices))
            self.mats.append(mat)

    def face(self, mat, points):
        self.surface(mat, points, [range(len(points))])

    def prism(self, mat, outline, front, back):
        self.extrude(mat, [(x, front, z) for x, z in outline], [(x, back, z) for x, z in outline])

    def extrude(self, mat, base, top):
        n = len(base)
        faces = [tuple(range(n)), tuple(reversed(range(n, 2 * n)))]
        for i in range(n):
            j = (i + 1) % n
            faces.append((i, i + n, j + n, j))
        self.surface(mat, base + top, faces)

    def box(self, mat, loc, size, angle=0):
        x, y, z = loc
        dx, dy, dz = [v * 0.5 for v in size]
        s, c = sin(angle), cos(angle)
        self.prism(
            mat,
            [(x + i * c + j * s, z - i * s + j * c) for i, j in ((-dx, -dz), (dx, -dz), (dx, dz), (-dx, dz))],
            y - dy,
            y + dy,
        )

    def rod(self, mat, p1, p2, radius, sides=10):
        self.taper(mat, p1, p2, radius, radius, sides)

    def taper(self, mat, p1, p2, r1, r2, sides, phase=0):
        p, q = Vector(p1), Vector(p2)
        if (q - p).length < 1e-6:
            return
        d = (q - p).normalized()
        u = d.cross(Vector((0, 0, 1) if abs(d.z) < 0.999 else (0, 1, 0))).normalized()
        v = u.cross(d)
        angles = [i * tau / sides + phase for i in range(sides)]

        def ring(o, r):
            return [tuple(o + max(0.0001, r) * (u * cos(a) + v * sin(a))) for a in angles]

        self.extrude(mat, ring(p, r1), ring(q, r2))

    def beam(self, mat, p1, p2, thickness):
        self.taper(mat, p1, p2, thickness * 0.707107, thickness * 0.707107, 4, tau / 8)

    def frustum(self, mat, loc, radius_bottom, radius_top, height, sides=12):
        x, y, z = loc
        self.taper(mat, loc, (x, y, z + height), radius_bottom, radius_top, sides)

    def finish(self):
        for name, (verts, faces, materials) in self.groups.items():
            mesh = bpy.data.meshes.new(name)
            mesh.from_pydata(verts, [], faces)
            mesh.validate()
            order = list(self.slots)
            for key in order:
                mesh.materials.append(self.slots[key])
            for face, slot in zip(mesh.polygons, materials, strict=True):
                face.material_index = order.index(slot)
            obj = bpy.data.objects.new(name, mesh)
            bpy.context.collection.objects.link(obj)
            bev = obj.modifiers.new("Catch moonlight", "BEVEL")
            bev.width = 0.012
            bev.segments = 2
            bev.use_clamp_overlap = False
            bev.harden_normals = True
            obj["capture_box"] = name


def aim(obj, point):
    obj.rotation_euler = (Vector(point) - obj.location).to_track_quat("-Z", "Y").to_euler()


def light(name, loc, color, power, size, focus):
    data = bpy.data.lights.new(name, "AREA")
    data.energy = power
    data.color = color
    data.shape = "DISK"
    data.size = size
    ob = bpy.data.objects.new(name, data)
    bpy.context.collection.objects.link(ob)
    ob.location = loc
    aim(ob, focus)


def construct():
    import banks
    import lock

    bpy.ops.wm.read_factory_settings(use_empty=True)
    model = Model()
    banks.build(model)
    lock.build(model)
    model.finish()
    scene = bpy.context.scene
    world = bpy.data.worlds.new("Indigo dusk")
    scene.world = world
    world.color = (0.095, 0.138, 0.32)
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 48
    scene.cycles.max_bounces = 1
    scene.cycles.use_denoising = False
    scene.render.film_transparent = True
    scene.view_settings.view_transform = "Standard"
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    light("Moon", (9, 11, 16), (0.37, 0.57, 1), 4800, 6, (0, 16, 0))
    light("Roof light", (-6, 23, 9), (0.17, 0.40, 1), 3200, 4, (0, 15, 2))
    light("Canal", (-7, 1, 6), (0.35, 0.56, 1), 1700, 8, (0, 12, 0))
    light("Lantern", (-2, 6, -1), (1, 0.33, 0.068), 55, 3, (-1, 10, 0))
    camera = bpy.data.objects.new("Canal", bpy.data.cameras.new("Canal"))
    bpy.context.collection.objects.link(camera)
    camera.location = (-6, -13, 2)
    aim(camera, (-0.4, 16, -1.85))
    camera.data.lens = 26
    scene.camera = camera
    return scene


if __name__ == "__main__":
    construct()
    bpy.context.preferences.filepaths.save_version = 0
    bpy.ops.wm.save_as_mainfile(filepath=str(ROOT / "Canal.blend"), compress=True)
