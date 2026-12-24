"""Bake the saved shop row into perpendicular color captures and depth profiles."""

import hashlib
import json
from math import pi
from pathlib import Path
from statistics import median

import bpy
from mathutils.bvhtree import BVHTree

HERE = Path(__file__).resolve().parent


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def profile(tree, i):
    # A full-height shop display and a recessed door. Keep their shoulders,
    # discard iron pulls and thin mullions via median first-hit distance.
    xs = [0, 1.36, 1.63, 4.8] if i in (0, 3) else [0, 3.17, 3.44, 4.8]

    def sample(x, z):
        return round(2 - median(tree.ray_cast((x + j * 0.035, -2, z), (0, 1, 0))[3] for j in range(-4, 5)), 3)

    door, window = (sample(x, 1.58) for x in ((0.75, 2.69) if i in (0, 3) else (4.04, 2.11)))
    d = [door, door, window, window] if i in (0, 3) else [window, window, door, door]
    return {"front": list(zip(xs, d)), "jetty": sample(2.04, 3.76)}


def main():
    scene = bpy.context.scene
    camera = scene.camera
    camera.data.type = "ORTHO"
    camera.data.ortho_scale = 4.9
    camera.rotation_euler = (pi / 2, 0, 0)
    scene.render.resolution_percentage = 100
    scene.render.resolution_x, scene.render.resolution_y = 384, 392
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    out = HERE / "baked"
    out.mkdir(exist_ok=True)
    source = Path(bpy.data.filepath)
    data = {"source": digest(source), "blender": bpy.app.version_string, "bays": []}
    for obj in sorted((o for o in scene.objects if "bay" in o), key=lambda o: o["bay"]):
        camera.location = (obj.location.x + 2.4, -4, 2.45)
        dest = out / (obj.name + ".png")
        scene.render.filepath = str(dest)
        bpy.ops.render.render(write_still=True)
        graph = bpy.context.evaluated_depsgraph_get()
        tree = BVHTree.FromObject(obj, graph)
        triangles = len(obj.evaluated_get(graph).data.loop_triangles)
        data["bays"].append(
            dict(name=obj.name, triangles=triangles, rgb=digest(dest), **profile(tree, obj["bay"]))
        )
    (out / "row.json").write_text(json.dumps(data, indent=2) + "\n", encoding="ascii", newline="\n")


if __name__ == "__main__":
    main()
