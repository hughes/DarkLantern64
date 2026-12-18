"""Render separate Cycles passes for a carried lantern and the opened threshold."""
from hashlib import sha256
import json
from pathlib import Path
import sys
import tempfile

import bpy
import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parent))
from archive_bake import aim, cycles, device, read_pass, digest
from meridian_probes import DEST, XS, ZS, HEIGHT, SIZE, SAMPLES, layout, panels

BATCH = 16


def prepare(scene,folder):
    scene.timeline_markers.clear()
    cycles(scene,128,64)
    device(scene)
    scene.render.use_persistent_data = True
    scene.cycles.use_adaptive_sampling = False
    for obj in list(scene.objects):
        if obj.type=="LIGHT" or obj.name in ("Air | light shafts","Dust | illuminated motes"):
            obj.hide_render = True
    lights = []
    for i in range(BATCH):
        name = f"Probe{i:02d}"
        scene.view_layers[0].lightgroups.add(name=name)
        lamp = bpy.data.lights.new(name,"POINT")
        obj = bpy.data.objects.new(name,lamp)
        scene.collection.objects.link(obj)
        obj.lightgroup = name
        lights.append(obj)
    tree = scene.compositing_node_group
    tree.nodes.clear()
    layers = tree.nodes.new("CompositorNodeRLayers")
    output = tree.nodes.new("CompositorNodeOutputFile")
    output.directory = str(folder)
    output.format.media_type = "IMAGE"
    output.format.file_format = "OPEN_EXR"
    output.format.color_depth = "32"
    output.file_name = "sample-"
    for i in range(BATCH):
        name = f"Probe{i:02d}"
        output.file_output_items.new("RGBA",name)
        tree.links.new(layers.outputs["Combined_"+name],output.inputs[name])
    cam = bpy.data.objects.new("Probe camera",bpy.data.cameras.new("Probe camera"))
    scene.collection.objects.link(cam)
    scene.camera = cam
    cam.data.type = "ORTHO"
    scene.render.resolution_x = scene.render.resolution_y = 64
    return cam,lights


def positions(patch):
    a,b,c,d = np.array(patch.corners)
    u,v = np.meshgrid(np.linspace(0,1,SIZE),np.linspace(0,1,SIZE))
    points = a+u[:,:,None]*(b-a)+v[:,:,None]*(d-a)
    # Smoothly truncate at the edge of the local field. Application to
    # distant texels would waste memory and amplify Monte Carlo noise.
    for i,(x,z) in enumerate((x,z) for z in ZS for x in XS):
        pos = (x,-z,HEIGHT+(.54 if z<=-7 and abs(x)<3.1 else 0))
        distance = np.linalg.norm(points-pos,axis=2)
        mask = np.clip((3.8-distance)/1.3,0,1)
        if mask.max()>0:
            yield i,pos,mask
    if patch.name in ("nave-13","landing"):
        # The source on the inside edge of the arch represents sky light
        # admitted by the opened leaves. It never enters the closed bake.
        yield SAMPLES,(0,8.73,2.5),np.ones((SIZE,SIZE))


def bake(scene):
    if not bpy.app.background or not scene.get("meridian_master"):
        raise ValueError("Open the Meridian master in a background Blender process")
    data = bytearray()
    maps = []
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        camera,lamps = prepare(scene,folder)
        for patch in panels():
            aim(scene,camera,patch)
            a,b,_,d = np.array(patch.corners)
            ratio = np.linalg.norm(b-a)/np.linalg.norm(d-a)
            camera.data.ortho_scale = max(np.linalg.norm(b-a),np.linalg.norm(d-a))*SIZE/(SIZE-1)
            scene.render.pixel_aspect_x = max(1,ratio)
            scene.render.pixel_aspect_y = max(1,1/ratio)
            offsets = [0]*(SAMPLES+1)
            samples = list(positions(patch))
            peak = 0
            for start in range(0,len(samples),BATCH):
                block = samples[start:start+BATCH]
                for i,obj in enumerate(lamps):
                    if i>=len(block):
                        obj.data.energy = 0
                        continue
                    n,obj.location,_ = block[i]
                    sky = n==SAMPLES
                    obj.data.energy = 150 if sky else 42
                    obj.data.color = (.21,.54,1) if sky else (1,.337,.07)
                    obj.data.shadow_soft_size = .6 if sky else .14
                bpy.ops.render.render()
                for i,(n,_,mask) in enumerate(block):
                    path, = folder.glob(f"*Probe{i:02d}*.exr")
                    linear = read_pass(path,(SIZE,SIZE))[::-1]
                    if not np.isfinite(linear).all():
                        raise ValueError("Non-finite lantern radiance")
                    # The single-cycle combiner adds in display space. Encode
                    # an exposed contribution, preserving RGB bounce hues.
                    value = np.sqrt(np.maximum(linear,0))*mask[:,:,None]*205
                    rgb = np.clip(value-2,0,225).round().astype("u1")
                    peak = max(peak,int(rgb.max()))
                    if rgb.max()>=4:
                        data.extend(rgb.tobytes())
                        offsets[n] = len(data)//(SIZE*SIZE*3)
                for path in folder.glob("*.exr"):
                    path.unlink()
            maps.append(offsets)
            print(f"panel {patch.name} samples {sum(bool(i) for i in offsets)} peak {peak}",flush=True)
    meta = dict(layout=layout(),maps=maps,master_sha256=digest(Path(bpy.data.filepath)),
                sha256=sha256(data).hexdigest(),blender=bpy.app.version_string)
    (DEST/"lantern.bin").write_bytes(data)
    (DEST/"lantern.json").write_text(json.dumps(meta,indent=2)+"\n",encoding="ascii",newline="\n")


if __name__=="__main__":
    bake(bpy.context.scene)
