"""Compare the packed dust and bloom streams with the original per-vertex math."""
from pathlib import Path
import tempfile
import unittest

from tools import cook_lighting


def function(source, signature):
    start = source.index(signature)
    return source[start:source.index("\n}", start) + 2]


class BillboardTests(unittest.TestCase):
    def test_diamond_and_mica_streams(self):
        src = Path(__file__).resolve().parents[1] / "src"
        render = (src / "meridian_render.inc").read_text(encoding="utf-8")
        bloom = (src / "meridian_bloom.inc").read_text(encoding="utf-8")
        # Compile the actual packing and culling functions without the RSP queue.
        effects = [
            render[render.index("enum { MOON_RAYS"):render.index("typedef struct {")],
            function(render, "static void moon_vertex("),
            function(render, "static void moon_diamond("),
            bloom[bloom.index("enum { GLOW_MAX"):bloom.index("static GlowBuffer *glow_buffers;")],
            "static GlowBuffer *glow_buffer;",
            bloom[bloom.index("typedef struct { DlVec3 point;"):bloom.index("static inline void glow_core(")],
            function(render, "static int moon_grains("),
        ]
        cc, env, _ = cook_lighting.host_compiler()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "effects.inc").write_text("\n".join(effects), encoding="utf-8")
            check = root / "check.c"
            check.write_text(HOST, encoding="ascii")
            exe = root / "check.exe"
            cook_lighting.run([cc, *cook_lighting.FLAGS, "-I" + str(src), check,
                               src / "meridian_dust.c", "-lm", "-o", exe], env)
            cook_lighting.run([exe], env)


HOST = r"""
#include <assert.h>
#include <math.h>
#include <string.h>
#include "meridian_dust.h"
#include "meridian_bloom.h"
#include "render_camera.h"

typedef struct {DlVec3 eye,right,up,forward;} Camera;
typedef struct {
    int16_t posA[3],normA,posB[3],normB;
    uint32_t rgbaA,rgbaB;
    int16_t stA[2],stB[2];
} T3DVertPacked;
_Static_assert(sizeof(T3DVertPacked)==32,"Tiny3D pair layout");
static DlVec3 add(DlVec3 a,DlVec3 b){return (DlVec3){a.x+b.x,a.y+b.y,a.z+b.z};}
static DlVec3 sub(DlVec3 a,DlVec3 b){return (DlVec3){a.x-b.x,a.y-b.y,a.z-b.z};}
static DlVec3 mul(DlVec3 a,float b){return (DlVec3){a.x*b,a.y*b,a.z*b};}
static float dot(DlVec3 a,DlVec3 b){return a.x*b.x+a.y*b.y+a.z*b.z;}
static float clampf(float x,float a,float b){return x<a?a:x>b?b:x;}
static const float focal=164.f;
static const Camera *glow_camera;
static unsigned glow_count,glow_effects;
static DlBloom dl_bloom;
static DlMeridianMote motes_in[DL_MERIDIAN_MOTES];
/* Inject the same sample into both paths, including deliberate edge cases. */
#define dl_meridian_draw_motes(t,paths,out) ((void)(t),memcpy(out,motes_in,sizeof motes_in))
#include "effects.inc"

enum { PAIRS=(2*DL_MERIDIAN_MOTES+MAX_HALOS)*GRAIN_VERTS/2 };
static T3DVertPacked actual[PAIRS],expected[PAIRS];
static GlowBuffer sprites,reference;
static unsigned ref_count;

static void diamond(int index,DlVec3 p,DlVec3 dx,DlVec3 dy,uint32_t center,uint32_t tint){
    DlVec3 v[]={p,sub(p,dx),add(p,dy),add(p,dx),sub(p,dy)};
    for(int i=0;i<5;++i)moon_vertex(expected,5*index+i,v[i],i?tint:center);
}

/* Project each sprite separately and quantize all four corners independently. */
static void sprite(unsigned effect,DlVec3 p,float w,float h,float bias,uint32_t rgb,float opacity){
    const Camera *c=glow_camera;
    DlVec3 rel=sub(p,c->eye);
    float z=dot(rel,c->forward);
    if(ref_count>=GLOW_MAX||opacity<1||z<.21f||fabsf(dot(rel,c->right))>z+w||
       fabsf(dot(rel,c->up))>.51f*z+h)return;
    if(bias>0){
        float push=fminf(bias,.34f*z);
        p=sub(p,mul(rel,push/sqrtf(dot(rel,rel))));
        z-=push;
    }
    DlVec3 dx={w,0,0},dy={0,h,0};
    if(effect!=DL_GLOW_GLASS){
        opacity*=clampf((z-.16f)*3,0,1);
        if(opacity<1)return;
        float scale=fminf(1,(effect==DL_GLOW_SUN?.52f:.34f)*z/fmaxf(w,h));
        dx=mul(c->right,scale*w);dy=mul(c->up,scale*h);
    }
    DlVec3 a=sub(p,dy),b=add(p,dy);
    DlVec3 v[]={sub(a,dx),add(a,dx),add(b,dx),sub(b,dx)};
    for(int i=0;i<4;++i)
        moon_vertex(reference.quads,4*ref_count+i,v[i],rgb|(uint32_t)clampf(opacity,0,255));
    ++ref_count;
}

static void compare(const Camera *c,int prefix,unsigned occupied,bool mica){
    /* Compare the entire backing arrays, including any untouched half pair,
     * pre-existing lamp halos, UVs and the slots past the last sprite. */
    memset(actual,0xa5,sizeof actual);
    memset(expected,0xa5,sizeof expected);
    memset(&sprites,0x5a,sizeof sprites);
    memset(&reference,0x5a,sizeof reference);
    dl_bloom.mask=mica?DL_GLOW_MICA:0;
    glow_camera=c;
    glow_buffer=&sprites;
    glow_count=ref_count=occupied;
    glow_effects=0;
    int n=moon_grains(actual,c,0,prefix),count=prefix;
    for(int i=0;i<DL_MERIDIAN_MOTES;++i){
        float value=motes_in[i].intensity;
        if(value<DL_MOTE_CUTOFF)continue;
        DlVec3 p=motes_in[i].position,rel=sub(p,c->eye);
        float z=dot(rel,c->forward);
        if(z<.33f||fabsf(dot(rel,c->right))>z*1.02f||fabsf(dot(rel,c->up))>z*.55f)continue;
        float glint=clampf((value-.49f)*2,0,1);
        if(mica&&value>.26f){
            float halo=(3.9f+glint*5.2f)*z/focal;
            sprite(DL_GLOW_MICA,p,halo,halo,.003f,i%5?0x95dfff00:0xffca6200,
                   clampf((value-.26f)*1.45f,0,1)*182);
        }
        float radius=.013f+z*(1.29f/focal);
        DlVec3 dx=mul(c->right,radius),dy=mul(c->up,radius);
        uint32_t tint=i%5?0xd5f2ff00:0xffe2a300;
        unsigned alpha=(unsigned)(clampf(value*1.93f,0,1)*255);
        diamond(count++,p,dx,mul(dy,1+2*glint),0xfffcf000|alpha,tint);
        if(glint>.04f)diamond(count++,p,mul(dx,1+1.4f*glint),mul(dy,.72f),
                               0xfffff000|(unsigned)(glint*240),tint);
    }
    assert(n==count&&!memcmp(actual,expected,sizeof actual));
    assert(glow_count==ref_count&&glow_effects==(ref_count>occupied?DL_GLOW_MICA:0));
    assert(!memcmp(&sprites,&reference,sizeof sprites));
}

int main(void){
    Camera c={.right={1,0,0},.up={0,1,0},.forward={0,0,1}};
    /* Fill every available slot and test truncation at the glow limit. */
    for(int i=0;i<DL_MERIDIAN_MOTES;++i)motes_in[i]=(DlMeridianMote){{-.75f,.313f,2},1};
    compare(&c,MAX_HALOS,GLOW_MAX-1,true);
    assert(glow_count==GLOW_MAX);
    compare(&c,1,GLOW_MAX,true);
    compare(&c,0,0,false);
    /* One float on each side of the near plane and the independent grain
     * and halo edge tests. Check both signs and both starting parities. */
    memset(motes_in,0,sizeof motes_in);
    const float levels[]={DL_MOTE_CUTOFF,.26f,.264f,.4f,.51f,.6f,1};
    const float depths[]={nextafterf(.33f,0),.33f,nextafterf(.33f,1),1,12};
    for(unsigned j=0;j<sizeof depths/sizeof *depths;++j)
    for(unsigned k=0;k<sizeof levels/sizeof *levels;++k){
        float z=depths[j],value=levels[k],halo=(3.9f+clampf((value-.49f)*2,0,1)*5.2f)*z/focal;
        float edges[]={1.02f*z,.55f*z,.51f*z+halo};
        for(int side=-1;side<=1;side+=2)for(int i=0;i<3;++i)for(int w=-1;w<=1;++w){
            float d=edges[i];
            if(w)d=nextafterf(d,w>0?INFINITY:0);
            motes_in[0]=(DlMeridianMote){{i?0:side*d,i?side*d:0,z},value};
            compare(&c,i&1,0,true);
        }
    }
    for(int i=0;i<512;++i){
        DlCameraBasis b=dl_camera_basis(i*.057f,.6f*sinf(i*.047f));
        assert(b.right.y==0);
        c=(Camera){{2*sinf(i*.013f),1.6f,3},b.right,b.up,b.forward};
        dl_meridian_motes(i*.51f,motes_in);
        compare(&c,i%(MAX_HALOS+1),i%7,true);
        DlVec3 p=add(c.eye,mul(c.forward,.41f+(i%14)));
        unsigned effect=1u<<(i%DL_GLOW_COUNT);
        glow_sprite(effect,p,.47f,.89f,.12f,0x82afef00,135);
        sprite(effect,p,.47f,.89f,.12f,0x82afef00,135);
        assert(glow_count==ref_count&&!memcmp(&sprites,&reference,sizeof sprites));
    }
    return 0;
}
"""
