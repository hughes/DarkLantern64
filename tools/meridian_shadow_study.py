"""Measure a camera-independent CI8 walk shadow at one west patrol position."""
import argparse
import base64
import json
import math
from pathlib import Path
from statistics import median
import struct
import tempfile

from PIL import Image, ImageDraw, ImageFont

if __package__:
    from . import compile_level, cook_lighting, lantern_palette
else:
    import compile_level, cook_lighting, lantern_palette


ROOT = cook_lighting.ROOT
W,H,SAMPLES = 64,32,16
PHASES = 16
POSES = 2*PHASES  # Alternate baked phases with independent midpoint references.
MOON = (7.3,20.85,-29.)
FEET = (-2.1,0.,0.)
# The head projects about 3 m from the feet. Orient S along the shadow
# and reserve space for the trailing foot, independently of the poses.
ALONG,ACROSS = (-.6,3.4),(-.75,.75)

HOST = r"""
#include "render_transform.h"
#include "demo_level.h"
#include <stdio.h>

int main(int argc,char **argv){
    const DlLevel *level=&dl_demo_level;
    const DlModelInstance *m=NULL;
    for(int i=0;i<level->model_count;++i)
        if(level->models[i].role==DL_MODEL_GUARD)m=&level->models[i];
    if(argc!=2||!m||m->enemy_index!=0||level->enemy_count!=1)return 1;
    const DlMesh *mesh=level->meshes+m->mesh;
    const DlAnimationAsset *rig=mesh->animation;
    if(!dl_animation_validate(rig,mesh->vertex_count))return 2;
    int walk=dl_animation_find_clip(rig,"walk");
    if(walk<0||!rig->clips[walk].loop)return 3;
    DlRenderPoseCache pose={0};
    DlVec3 feet={-2.1f,0,0},rotation=m->rotation;
    rotation.y+=3.141592653589793f-level->enemies[0].yaw;
    dl_render_pose_cache_update(&pose,true,&feet,&rotation,&m->scale,false,0,0);
    FILE *out=fopen(argv[1],"wb");
    if(!out)return 4;
    for(int frame=0;frame<DL_WALK_POSES;++frame){
        DlAnimMatrix skin[DL_ANIMATION_MAX_BONES];
        float time=rig->clips[walk].duration*((float)frame/DL_WALK_POSES);
        if(!dl_animation_pose(rig,walk,time,-1,0,0,0,0,skin))return 5;
        for(int b=0;b<rig->bone_count;++b)
            dl_render_affine_compose(skin+b,&pose.world,skin+b);
        for(int i=0;i<mesh->vertex_count;++i){
            DlVec3 p=dl_render_matrix_point(skin+rig->vertex_bones[i],mesh->vertices[i]);
            float xyz[]={p.x,p.y,p.z};
            if(fwrite(xyz,sizeof(float),3,out)!=3)return 6;
        }
    }
    return fclose(out);
}
"""


def _poses(work):
    source = ROOT/"content/meridian.json"
    state = compile_level.validate(json.loads(source.read_bytes()),source.parent)
    guard, = (m for m in state["models"] if m["id"]=="meridian-watchman")
    mesh = state["meshes"][guard["model"]]
    header = compile_level.header(state["resolved_document"],state).encode()
    files = ("animation.c","animation.h","game.h","enemy_types.def",
             "render_transform.c","render_transform.h","render_camera.h")
    snapshot = {name:(ROOT/"src"/name).read_bytes() for name in files}
    for name,raw in snapshot.items():
        (work/name).write_bytes(raw)
    (work/"demo_level.h").write_bytes(header)
    (work/"pose.c").write_text(HOST,encoding="ascii")
    cc,env,identity = cook_lighting.host_compiler()
    exe,output = work/"pose.exe",work/"posed.bin"
    cook_lighting.run([cc,*cook_lighting.FLAGS,"-DDL_MERIDIAN=1",f"-DDL_WALK_POSES={POSES}",
                       "-I"+str(work),work/"pose.c",
                       work/"animation.c",work/"render_transform.c","-lm","-o",exe],env)
    cook_lighting.run([exe,output],env)
    n = len(mesh["vertices"])
    points = list(struct.iter_unpack("=fff",output.read_bytes()))
    if len(points)!=POSES*n:
        raise ValueError("Unexpected guard pose size")
    digest = cook_lighting.digest
    evidence = dict(header_sha256=digest(header),compiler_sha256=identity["sha256"],
                    sources={name:digest(data) for name,data in snapshot.items()},
                    tool_sha256=digest(Path(__file__).read_bytes()),
                    cluster_sha256=digest(Path(lantern_palette.__file__).read_bytes()))
    return [points[i:i+n] for i in range(0,len(points),n)],mesh["indices"],evidence


def project(p):
    """Intersect the moon ray with Y=0, then rotate into a fixed floor frame."""
    x,y,z = p
    lx,ly,lz = MOON
    dx,dz = FEET[0]-lx,FEET[2]-lz
    length = math.hypot(dx,dz)
    x = lx+(x-lx)*ly/(ly-y)-FEET[0]
    z = lz+(z-lz)*ly/(ly-y)-FEET[2]
    return (dx*x+dz*z)/length,(dx*z-dz*x)/length


def raster(points,indices):
    """Union both windings before resolving 16x16 samples per texel."""
    width,height = W*SAMPLES,H*SAMPLES
    vertices = []
    for u,v in points:
        if not (ALONG[0]<=u<=ALONG[1] and ACROSS[0]<=v<=ACROSS[1]):
            raise ValueError("Projected guard escapes the fixed receiver")
        vertices.append(((u-ALONG[0])*width/(ALONG[1]-ALONG[0]),
                         (v-ACROSS[0])*height/(ACROSS[1]-ACROSS[0])))
    pixels = bytearray(width*height)

    def edge(a,b,y):
        x = a[0]+(y+.5-a[1])*(b[0]-a[0])/(b[1]-a[1])
        return math.ceil(x-.5)

    for i in range(0,len(indices),3):
        a,b,c = sorted((vertices[k] for k in indices[i:i+3]),key=lambda p:p[1])
        for lo,hi in ((a,b),(b,c)):
            for y in range(math.ceil(lo[1]-.5),math.ceil(hi[1]-.5)):
                l,r = sorted((edge(a,c,y),edge(lo,hi,y)))
                pixels[y*width+l:y*width+r] = b"\1"*(r-l)
    result = bytearray()
    for y in range(0,height,SAMPLES):
        for x in range(0,width,SAMPLES):
            total = sum(sum(pixels[i:i+SAMPLES]) for i in range(y*width+x,(y+SAMPLES)*width+x,width))
            result.append((255*total+SAMPLES**2//2)//SAMPLES**2)
    return bytes(result)


def fit(frames):
    """One index per texel and one alpha sample per baked phase in each row."""
    if len(frames)!=PHASES or any(len(frame)!=W*H for frame in frames):
        raise ValueError(f"Expected {PHASES} masks of {W} by {H} texels")
    vectors = list(zip(*frames))
    indices = lantern_palette._cluster(vectors,256)
    buckets = [[] for _ in range(256)]
    for index,point in zip(indices,vectors,strict=True):
        buckets[index].append(point)
    # Boot edges can cross a whole texel between samples. A median minimizes
    # absolute coverage error and keeps outliers from tinting an empty floor.
    rows = [bytes(round(median(c)) for c in zip(*b)) if b else bytes(PHASES) for b in buckets]
    return indices,b"".join(rows)


def midpoint(a,b):
    return bytes((x+y+1)//2 for x,y in zip(a,b,strict=True))


def measure(expected,actual,changing):
    """Soft IoU has no credit for empty padding. MAE uses moving texels only."""
    union = sum(map(max,expected,actual))
    return dict(iou=sum(map(min,expected,actual))/union,
                mae=sum(abs(expected[i]-actual[i]) for i in changing)/(255*len(changing)))


def _sheet(reference,predicted,path):
    # Upright for inspection. A 4 by 3 pixel enlargement per texel restores
    # the 4 m by 1.5 m floor aspect ratio without interpolating the samples.
    width,height = 3*H,4*W
    sheet = Image.new("RGB",(len(reference)*(width+6)+156,3*(height+6)+46),"#10141c")
    draw = ImageDraw.Draw(sheet)
    font = ImageFont.load_default(size=16)
    for n,label in enumerate(("Reference","CI8 midpoint","Absolute error")):
        draw.text((16,46+n*(height+6)+height//2),label,fill="#ebc384",anchor="lm",font=font)
    for i,(a,b) in enumerate(zip(reference,predicted,strict=True)):
        x = 156+i*(width+6)
        draw.text((x+width//2,23),f"{2*i+1}/{POSES}",fill="white",anchor="mm",font=font)
        for j,mask in enumerate((a,b,bytes(abs(u-v) for u,v in zip(a,b)))):
            image = Image.frombytes("L",(W,H),mask).transpose(Image.Transpose.ROTATE_90)
            sheet.paste(image.resize((width,height),Image.Resampling.NEAREST),(x,46+(height+6)*j))
    sheet.save(path)


def run(output: Path) -> dict:
    output = Path(output)
    output.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output) as tmp:
        poses,indices,evidence = _poses(Path(tmp))
    projected = [[project(p) for p in pose] for pose in poses]
    bounds = [[min(axis),max(axis)] for axis in zip(*(p for pose in projected for p in pose))]
    frames = [raster(points,indices) for points in projected]
    train,held = frames[::2],frames[1::2]
    ids,rows = fit(train)
    decoded = [bytes(rows[PHASES*i+n] for i in ids) for n in range(PHASES)]
    changing = [i for i,values in enumerate(zip(*frames)) if min(values)!=max(values)]
    def evaluate(target,images):
        scores = [measure(a,b,changing) for a,b in zip(target,images,strict=True)]
        return dict(mean_iou=sum(s["iou"] for s in scores)/len(scores),
                    mean_mae=sum(s["mae"] for s in scores)/len(scores),
                    worst_iou=min(s["iou"] for s in scores),worst_mae=max(s["mae"] for s in scores),
                    phases=scores)
    def between(images):
        return [midpoint(image,images[(i+1)%len(images)]) for i,image in enumerate(images)]
    predicted = between(decoded)
    packed = ids+rows
    (output/"walk.bin").write_bytes(packed)
    _sheet(held,predicted,output/"coverage.png")
    template = Path(__file__).with_suffix(".html").read_text(encoding="utf-8")
    masks = base64.b64encode(b"".join(frames)+packed).decode("ascii")
    review = (template.replace("{{masks}}",masks).replace("{{phases}}",str(PHASES))
              .replace("{{triangles}}",str(len(indices)//3)).replace("{{kib}}",f"{len(packed)/1024:g}"))
    (output/"review.html").write_text(review,encoding="utf-8")
    report = dict(scope="One heading, geometric occlusion only. No receiver lighting, ROM or hardware timing.",
                  inputs=evidence,feet=FEET,heading_degrees=180,moon=MOON,vertices=len(poses[0]),
                  triangles=len(indices)//3,size=[W,H],along_m=ALONG,across_m=ACROSS,occupied_bounds_m=bounds,
                  samples_per_texel=SAMPLES**2,changing_texels=len(changing),used_entries=len(set(ids)),
                  raw_phase_bytes=PHASES*W*H,index_bytes=len(ids),coefficient_bytes=len(rows),
                  compression_ratio=PHASES*W*H/len(packed),sha256=cook_lighting.digest(packed),
                  metrics=f"Soft IoU over all texels. MAE in [0,1] across texels varying over the {POSES} references.",
                  phases=PHASES,pose_count=POSES,
                  train_indices=list(range(0,POSES,2)),held_out_indices=list(range(1,POSES,2)),
                  training=evaluate(train,decoded),held_out=evaluate(held,predicted),
                  uncompressed_midpoints=evaluate(held,between(train)))
    (output/"summary.json").write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8")
    return report


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output",type=Path,default=ROOT/"build/meridian-shadow")
    result = run(parser.parse_args().output)
    print(json.dumps(result,indent=2))
