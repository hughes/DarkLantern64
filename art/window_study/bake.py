"""Bake six orthographic views per fitted box from the saved Blender source."""

import hashlib
import json
import sys
import zlib
from array import array
from math import ceil
from pathlib import Path

import bpy
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree

HERE = Path(__file__).resolve().parent
OUT = HERE / "baked"
# Facing normals, in Blender coordinates.
FACES = {
    "front": (0, -1, 0),
    "right": (1, 0, 0),
    "left": (-1, 0, 0),
    "back": (0, 1, 0),
    "top": (0, 0, 1),
    "bottom": (0, 0, -1),
}


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def render(scene, name, w, h):
    render_settings = scene.render
    render_settings.resolution_x = w
    render_settings.resolution_y = h
    render_settings.resolution_percentage = 100
    render_settings.filepath = str(name)
    bpy.ops.render.render(write_still=True)


def bake_face(scene, box, which, tree, directory):
    normal = Vector(FACES[which])
    up = Vector((0, 1, 0) if normal.z else (0, 0, 1))
    right = up.cross(normal)
    lo, hi = Vector(box["min"]), Vector(box["max"])
    size = hi - lo
    center = (hi + lo) * 0.5
    length = abs(size.dot(normal))
    # Round the raster up to full pixels, and leave a small transparent rim.
    scale = 56 if which in ("front", "left", "right") else 24
    width, height = [ceil(abs(size.dot(v)) * scale) + 4 for v in (right, up)]
    pose = center + normal * (length * 0.5 + 1)
    cam = scene.camera
    cam.location = pose
    cam.rotation_euler = Matrix((right, up, normal)).transposed().to_euler()
    cam.data.type = "ORTHO"
    cam.data.ortho_scale = max(width, height) / scale
    scene.cycles.samples = 28 if which in ("front", "left", "right") else 4
    name = box["id"] + "-" + which
    color = directory / (name + ".png")
    depth = directory / (name + ".z16")
    render(scene, color, width, height)
    # Trace the same evaluated (beveled) mesh as Cycles. Store first-hit
    # depth relative to this box, with zero reserved for empty pixels.
    samples = array("H")
    delta = right / scale
    for y in range(height):
        p = pose + up * ((height * 0.5 - y - 0.5) / scale) - delta * ((width - 1) * 0.5)
        for x in range(width):
            t = tree.ray_cast(p, -normal, length + 1.1)[3]
            samples.append(0 if t is None else min(65535, max(1, 1 + round((t - 1) * 65534 / length))))
            p += delta
    if sys.byteorder != "little":
        samples.byteswap()
    depth.write_bytes(zlib.compress(samples.tobytes()))
    return {"rgb": digest(color), "z16": digest(depth), "size": [width, height], "scale": scale}


def main():
    src = Path(bpy.data.filepath)
    if not src.is_file():
        raise ValueError("Open the saved Canal.blend in a separate background process.")
    scene = bpy.context.scene
    pieces = [o for o in scene.objects if "capture_box" in o]
    OUT.mkdir(exist_ok=True)
    overview = HERE.parents[1] / "build/gallery/overview.png"
    overview.parent.mkdir(exist_ok=True, parents=True)
    render(scene, overview, 1200, 600)
    boxes = []
    for obj in sorted(pieces, key=lambda o: o.name):
        for other in pieces:
            other.hide_render = other != obj
        deps = bpy.context.evaluated_depsgraph_get()
        deps.update()
        model = obj.evaluated_get(deps)
        coords = [model.matrix_world @ Vector(c) for c in model.bound_box]
        tree = BVHTree.FromObject(obj, deps)
        box = {
            "id": obj["capture_box"],
            "min": list(map(min, zip(*coords))),
            "max": list(map(max, zip(*coords))),
            "triangles": len(model.data.loop_triangles),
        }
        box["faces"] = {key: bake_face(scene, box, key, tree, OUT) for key in FACES}
        boxes.append(box)
        print("Baked", box["id"], box["triangles"], flush=True)
    manifest = {"source": digest(src), "blender": bpy.app.version_string, "boxes": boxes}
    (OUT / "boxes.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
