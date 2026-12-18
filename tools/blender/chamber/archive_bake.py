"""Extract per-texel linear light contributions from the editable Cycles scene."""
import hashlib
import json
from pathlib import Path
import sys
import tempfile

import bpy
import bmesh
import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from receivers import ROOT, aim, cycles, device
from meridian_surfaces import CHAMBER_GROUPS, transport_receivers
DEST = ROOT/"content/meridian-archive"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_pass(path,size):
    image = bpy.data.images.load(str(path),check_existing=False)
    try:
        w,h = image.size
        pixels = np.empty(w*h*4,dtype=np.float32)
        image.pixels.foreach_get(pixels)
        # Blender's first row is at the bottom. Box integrate the rays over
        # each texel before calculating the relative lighting contributions.
        tw,th = size
        return pixels.reshape(h,w,4)[::-1,:,:3].reshape(th,h//th,tw,w//tw,3).mean(axis=(1,3))
    finally:
        bpy.data.images.remove(image)


def split_sconces():
    # The master combines the east and west oil flames into a single mesh.
    # Split its disconnected halves in memory to assign separate light groups.
    original = bpy.data.objects["South | Corbel lamps"]
    for side,sign in (("West",-1),("East",1)):
        obj = original.copy()
        obj.data = original.data.copy()
        obj.name = f"South | {side} corbels"
        original.users_collection[0].objects.link(obj)
        bm = bmesh.new()
        bm.from_mesh(obj.data)
        remove = [v for v in bm.verts if (obj.matrix_world @ v.co).x*sign < 0]
        if not 0 < len(remove) < len(bm.verts):
            raise ValueError("Missing clock sconce")
        bmesh.ops.delete(bm,geom=remove,context="VERTS")
        bm.to_mesh(obj.data)
        bm.free()
    original.hide_render = True


def setup(scene,folder):
    scene.timeline_markers.clear()
    cycles(scene,256,128)
    device(scene)
    scene.render.use_persistent_data = True
    scene.cycles.use_adaptive_sampling = False
    for name in ("Air | light shafts","Dust | illuminated motes"):
        bpy.data.objects[name].hide_render = True
    split_sconces()
    for group,names in CHAMBER_GROUPS.items():
        scene.view_layers[0].lightgroups.add(name=group)
        for name in names:
            if bpy.data.objects[name].lightgroup:
                raise ValueError(f"Duplicate light assignment for {name}")
            bpy.data.objects[name].lightgroup = group
    for obj in scene.objects:
        if obj.type=="LIGHT" and obj.data.color.r>obj.data.color.b and not obj.lightgroup:
            raise ValueError(f"Unassigned warm source {obj.name}")
    tree = scene.compositing_node_group
    tree.nodes.clear()
    layers = tree.nodes.new("CompositorNodeRLayers")
    output = tree.nodes.new("CompositorNodeOutputFile")
    output.directory = str(folder)
    output.format.media_type = "IMAGE"
    output.format.file_format = "OPEN_EXR"
    output.format.color_depth = '32'
    output.file_name = "light-"
    for i,source in enumerate(["Noisy Image",*("Combined_"+key for key in CHAMBER_GROUPS)]):
        name = f"layer{i:02d}"
        output.file_output_items.new("RGBA",name)
        tree.links.new(layers.outputs[source],output.inputs[name])
    camera = bpy.data.objects.new("Transport",bpy.data.cameras.new("Transport"))
    scene.collection.objects.link(camera)
    camera.data.type = 'ORTHO'
    scene.camera = camera
    return camera


def bake(scene):
    if not bpy.app.background or not scene.get("meridian_master"):
        raise ValueError("Load the Meridian master in a background Blender process")
    payload = bytearray()
    manifest = dict(version=2, master_sha256=digest(Path(bpy.data.filepath)),
                    blender=bpy.app.version_string, groups=CHAMBER_GROUPS, patches=[])
    (ROOT/"build").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT/"build") as temp:
        folder = Path(temp)
        camera = setup(scene,folder)
        for patch in transport_receivers():
            w,h = aim(scene,camera,patch)
            bpy.data.objects["Cold moon | transmitted"].hide_render = patch.name=="pier-shade"
            # Supersample equally in both texture directions with a non-square
            # pixel aspect so cameras exactly span the original receivers.
            tw,th = patch.size
            ratio = th*w/(tw*h)
            scene.render.pixel_aspect_x = max(1,ratio)
            scene.render.pixel_aspect_y = max(1,1/ratio)
            scene.render.resolution_x = tw*6
            scene.render.resolution_y = th*6
            bpy.ops.render.render()
            planes = []
            for i in range(len(CHAMBER_GROUPS)+1):
                path, = folder.glob(f"*layer{i:02d}*.exr")
                planes.append(read_pass(path,patch.size))
                path.unlink()
            # Non-negative scene-linear transport grouped by the emitting
            # source. The residual includes moonlight and all other fixtures.
            planes[0] = np.maximum(planes[0]-np.sum(planes[1:],axis=0),0)
            values = np.stack(planes,axis=2)
            if not np.isfinite(values).all() or values.min() < -.001 or values.max() > 65504:
                raise ValueError(f"Invalid transport for {patch.name}")
            print(patch.name, "peak", values.max(axis=(0,1,3)), "mean", values.mean(axis=(0,1,3)),flush=True)
            payload.extend(np.maximum(values,0).astype('<f2').tobytes())
            manifest["patches"].append(dict(name=patch.name,corners=patch.corners,size=patch.size,
                albedo_sha256=digest(ROOT/"content/meridian"/(patch.name+".png"))))
    DEST.mkdir(exist_ok=True)
    manifest["transport_sha256"] = hashlib.sha256(payload).hexdigest()
    (DEST/"transport.bin").write_bytes(payload)
    (DEST/"transport.json").write_text(json.dumps(manifest,indent=2)+"\n",encoding="utf-8",newline="\n")


if __name__ == '__main__':
    bake(bpy.context.scene)
