"""Bake wall relief and flagstones with Cycles. Run after loading the master .blend."""
import sys
from pathlib import Path

import bpy
from mathutils import Vector

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1])]
from chamber import device, cycles, ROOT
from meridian_surfaces import transport_receivers

LAYERS = {"rose": (1,5,6,9), "left": (1,5,6,9), "right": (1,5,6,9),
          "nave": (4,), "archive": (1,10), "charts": (1,14), "clock": (1,15), "pier": (3,),
          "landing": (8,)}


def aim(scene, camera, patch):
    name = patch.name.split("-")[0]
    # Retain the furniture's shadows and indirect light on these receivers.
    for obj in scene.objects:
        if obj.type == 'MESH':
            obj.visible_camera = (any(int(c.name[:2]) in LAYERS[name] for c in obj.users_collection)
                                  and not obj.name.startswith(("Chart-maker", "The pole | landing", "The pole | wicks")))
    a,b,c,d = map(Vector, patch.corners)
    normal = (b-a).cross(d-a).normalized()
    camera.location = (a+c)*.5 + 2.5*normal
    camera.rotation_euler = (0,0,0) if normal.z > .99 else (-normal).to_track_quat('-Z','Y').to_euler()
    w,h = patch.extent
    camera.data.ortho_scale = max(w,h)
    scene.render.pixel_aspect_x = scene.render.pixel_aspect_y = 1
    return w,h


def bake(scene, output, subset):
    output.mkdir(parents=True, exist_ok=True)
    scene.timeline_markers.clear()
    cycles(scene, 256, 32)
    device(scene)
    scene.render.use_persistent_data = True
    scene.compositing_node_group = None
    scene.view_settings.exposure = -.3
    for name in ("Air | light shafts", "Dust | illuminated motes"):
        bpy.data.objects[name].hide_render = True
    camera = bpy.data.objects.new("Receiver", bpy.data.cameras.new("Receiver"))
    scene.collection.objects.link(camera)
    scene.camera = camera
    camera.data.type = 'ORTHO'
    # The west shaft faces the amber lamp. Also bake it without the direct
    # moon for use on piers outside the pool of light.
    for patch in transport_receivers():
        name = patch.name.split("-")[0]
        if subset and name not in subset:
            continue
        w,h = aim(scene, camera, patch)
        if patch.name == "pier-shade":
            bpy.data.objects["Cold moon | transmitted"].hide_render = True
        samples_per_metre = 120 if name == 'pier' else 40
        scene.render.resolution_x = round(samples_per_metre*w)
        scene.render.resolution_y = round(samples_per_metre*h)
        scene.render.filepath = str(output/(patch.name + ".png"))
        bpy.ops.render.render(write_still=True)


if __name__ == "__main__":
    args = sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else []
    bake(bpy.context.scene, ROOT/'content/meridian', args)
