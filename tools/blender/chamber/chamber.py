"""Build and render the editable Meridian Chamber from a clean Blender process."""
import argparse
import sys
import random
import math
from pathlib import Path

import bpy
from mathutils import Vector

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
sys.path.insert(0,str(HERE))
from atelier import Batch, collection, light, material
import stonework
import orrery
import gate
import rose
import banners
import archive
import lanterns
import south
import east

VIEWS={
    'Rays': ((3.35,-2.09,1.32),(-1.57,3.80,3.10),17.2),
    'Nave': ((0,-8.78,1.59),(0,2.25,3.96),21.9),
    'Gate': ((2.62,1.02,2.1),(-.5,9.0,4.89),17.7),
    'Atlas': ((5.53,-4.7,2.88),(6.53,-.33,4.68),18.6),
    'Gallery': ((4.64,5.92,5.42),(-1.4,1.55,1.52),20.1),
    'Return': ((-1.39,5.58,1.89),(1.19,-3.3,2.80),19.8),
    'West': ((-4.62,-1.61,1.51),(-6.55,.50,1.34),29.5),
}


def atmosphere(sc):
    c=collection("12 | Winter moon and haze")
    world=bpy.data.worlds.new("Midnight")
    sc.world=world
    world.use_nodes=True
    bg=world.node_tree.nodes['Background']
    bg.inputs[0].default_value=(.009,.021,.049,1)
    bg.inputs[1].default_value=.25
    # A real source outside the aperture, with both the stones and the
    # leads in the shadow path. Aim through the window to the west floor.
    moon=light(c,"Cold moon | transmitted",(7.3,29,20.85),2680000,(.48,.74,1.0),.134,"SPOT",
               (0,9.18,7.28),.249)
    moon.data.spot_blend=.16
    # A slotted shadow flag on the *outside* isolates shafts; each still
    # passes through the actual rose panes, tracery and the stone reveal.
    mesh=Batch()
    mask=material("Moon | shadow flag",(.01,.01,.01))
    trans=mask.node_tree.nodes.new('ShaderNodeBsdfTransparent')
    trans.inputs[0].default_value=(.052,.052,.052,1)
    mask.node_tree.links.new(trans.outputs[0],mask.node_tree.nodes['Material Output'].inputs[0])
    gaps=[(-1.74,-1.55),(-1.33,-1.14),(-.76,-.44),(-.21,-.085),(.15,.20),(.44,.73),(.9,1.02),(1.40,1.58)]
    for u,v in zip([-4]+[g[1] for g in gaps],[g[0] for g in gaps]+[4]):
        mesh.add([(x,9.72,7.59+z+.255*x) for x,z in [(-3,u),(3,u),(3,v),(-3,v)]],
                 [(0,1,2,3)],mask)
    mesh.finish(c,"Moon | exterior light breaks")
    light(c,"Rose | sky bounce",(0,8.59,7.48),140,(.12,.39,1),3.7,"AREA",(0,0,3))
    light(c,"North | vault bounce",(0,4,6.58),95,(.12,.35,1),4.1,"AREA",(0,7.4,10.5))
    light(c,"Nave | ambient bounce",(.8,-4.5,6),105,(.23,.42,1),6.5,"AREA",(0,.4,1.8))
    light(c,"Nave | painted webs",(-1,-3.25,6),145,(.23,.46,1),5.5,"AREA",(0,0,10.4))
    light(c,"Gallery | upper sky",(6.5,5,6.4),105,(.21,.41,1),3.0,"AREA",(0,-3,2))
    vol=bpy.data.materials.new("Dust | nave atmosphere")
    vol.use_nodes=True
    nodes=vol.node_tree.nodes
    nodes.remove(nodes.get('Principled BSDF'))
    scatter=nodes.new("ShaderNodeVolumeScatter")
    scatter.inputs["Color"].default_value=(.71,.81,1,1)
    scatter.inputs["Density"].default_value=.018
    scatter.inputs["Anisotropy"].default_value=.31
    vol.node_tree.links.new(scatter.outputs[0],nodes.get('Material Output').inputs["Volume"])
    b=Batch()
    b.box((0,-1.28,5.45),(16.25,20.24,11.8),vol)
    air=b.finish(c,"Air | light shafts")
    air.display_type="WIRE"
    air.hide_select=True
    # Tiny dust grains catch the same light as the floor.
    rng=random.Random(718)
    dust=Batch()
    fleck=material("Mica",(.73,.68,.54),rough=.64)
    for j in range(3100):
        d=rng.uniform(1.0,12.4)
        r=math.sqrt(rng.random())*2.27*(1+d/19.82)
        a=rng.random()*math.tau
        p=Vector((r*math.cos(a)-d*.368,9.18-d,7.28+r*math.sin(a)-d*.685))
        if p.z<.14:
            continue
        w=rng.uniform(.002,.0075)
        dust.add([p+w*Vector(v) for v in ((1,0,0),(-.57,.92,0),(-.57,-.92,0),(0,0,1.3))],
                 [(0,1,2),(0,2,3),(0,3,1),(1,3,2)],fleck)
    dust.finish(c,"Dust | illuminated motes").visible_shadow=False


def lens_glow(sc):
    tree=bpy.data.node_groups.new("Candle bloom","CompositorNodeTree")
    sc.compositing_node_group=tree
    tree.interface.new_socket(name="Image",in_out='OUTPUT',socket_type="NodeSocketColor")
    view=tree.nodes.new('CompositorNodeRLayers')
    view.location=(-450,0)
    glow=tree.nodes.new("CompositorNodeGlare")
    glow.inputs["Type"].default_value="Fog Glow"
    glow.inputs["Quality"].default_value="High"
    glow.inputs["Threshold"].default_value=1.1
    glow.inputs["Strength"].default_value=.16
    glow.inputs["Size"].default_value=.41
    out=tree.nodes.new("NodeGroupOutput")
    out.location=(310,0)
    tree.links.new(view.outputs["Image"],glow.inputs['Image'])
    tree.links.new(glow.outputs["Image"],out.inputs[0])


def optics(sc):
    c=collection("13 | Review cameras")
    sc.frame_start=1
    sc.frame_end=len(VIEWS)
    for index,(key,(pos,target,lens)) in enumerate(VIEWS.items(),1):
        d=bpy.data.cameras.new(key)
        d.lens=lens
        d.clip_start=.045
        d.clip_end=100
        obj=bpy.data.objects.new(key,d)
        c.objects.link(obj)
        obj.location=pos
        obj.rotation_euler=(Vector(target)-Vector(pos)).to_track_quat('-Z','Y').to_euler()
        sc.timeline_markers.new(key,frame=index).camera=obj
    sc.frame_set(1)
    sc.camera=bpy.data.objects['Rays']
    for area in bpy.context.screen.areas:
        if area.type=='VIEW_3D':
            space=area.spaces.active
            space.region_3d.view_perspective='CAMERA'
            space.region_3d.view_camera_zoom=8
            space.overlay.show_overlays=False
            space.shading.color_type='MATERIAL'
            space.shading.show_cavity=True


def cycles(sc,width,samples):
    sc.render.engine='CYCLES'
    sc.render.resolution_x=width
    sc.render.resolution_y=round(width*.625)
    sc.render.resolution_percentage=100
    sc.render.image_settings.file_format='PNG'
    sc.render.image_settings.color_mode='RGB'
    sc.render.image_settings.color_depth='8'
    sc.cycles.samples=samples
    sc.cycles.use_denoising=True
    sc.cycles.use_adaptive_sampling=True
    sc.cycles.adaptive_threshold=.032
    sc.cycles.max_bounces=7
    sc.cycles.transparent_max_bounces=8
    sc.cycles.diffuse_bounces=3
    sc.cycles.glossy_bounces=3
    sc.cycles.volume_bounces=1
    sc.cycles.sample_clamp_indirect=6
    sc.cycles.use_light_tree=True
    sc.view_settings.view_transform='AgX'
    sc.view_settings.look='AgX - Medium High Contrast'
    sc.view_settings.exposure=-.95
    sc.render.filepath='//renders/meridian-'
    sc.render.film_transparent=False


def device(sc):
    prefs=bpy.context.preferences.addons['cycles'].preferences
    for kind in ('OPTIX','CUDA','HIP','METAL'):
        try:
            prefs.compute_device_type=kind
        except TypeError:
            continue
        prefs.refresh_devices()
        if any(d.type==kind for d in prefs.devices):
            for d in prefs.devices:
                d.use=d.type==kind
            sc.cycles.device='GPU'
            return


def main():
    cli=argparse.ArgumentParser()
    cli.add_argument("--save",type=Path)
    cli.add_argument("--views",nargs='+',choices=list(VIEWS),default=[])
    cli.add_argument("--out",type=Path,default=ROOT/'build/lantern-study/meridian')
    cli.add_argument("--width",type=int)
    cli.add_argument("--samples",type=int)
    opts=cli.parse_args(sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else [])
    if not bpy.app.background:
        raise RuntimeError('Run with --background, outside your editing session')
    if bpy.data.filepath:
        sc=bpy.context.scene
        if opts.save or not sc.get('meridian_master'):
            raise RuntimeError('An existing file can only be used for a Meridian review render')
    else:
        if opts.save and opts.save.exists():
            raise FileExistsError(opts.save)
        bpy.ops.wm.read_factory_settings(use_empty=True)
        sc=bpy.context.scene
        sc.name="DarkLantern64 | The Meridian Chamber"
        sc['meridian_master']=True
        sc['Review']='Frames 1 to 7 switch between still cameras. F12 renders the active view.'
        sc.unit_settings.system='METRIC'
        stonework.shell()
        gate.build()
        rose.build()
        orrery.build()
        banners.build()
        archive.build()
        lanterns.lamps()
        south.build()
        east.build()
        atmosphere(sc)
        optics(sc)
        cycles(sc,1920,144)
        lens_glow(sc)
    if opts.width:
        sc.render.resolution_x=opts.width
        sc.render.resolution_y=round(opts.width*.625)
    if opts.samples:
        sc.cycles.samples=opts.samples
    bpy.context.view_layer.update()
    print('MERIDIAN',len(bpy.data.objects),'objects',sum(len(m.polygons) for m in bpy.data.meshes),'faces',flush=True)
    if opts.save:
        bpy.ops.wm.save_as_mainfile(filepath=str(opts.save.resolve()),compress=True)
    if opts.views:
        device(sc)
        opts.out.mkdir(exist_ok=True,parents=True)
        for key in opts.views:
            marker=sc.timeline_markers[key]
            sc.frame_set(marker.frame)
            if sc.camera != marker.camera:
                raise RuntimeError("Expected the saved review camera for "+key)
            sc.render.filepath=str((opts.out/('meridian-'+key.lower()+'.png')).resolve())
            bpy.ops.render.render(write_still=True)


if __name__=="__main__":
    main()
