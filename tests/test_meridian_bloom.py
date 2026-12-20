"""Verify the five independent light controls and the paired Ares capture contract."""
from pathlib import Path
import tempfile
import unittest

from tools import cook_lighting, meridian_tour


class BloomTests(unittest.TestCase):
    def test_concentric_flames_match_separate_sprites_at_view_edges(self):
        cc,env,_=cook_lighting.host_compiler()
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            src=Path(__file__).resolve().parents[1]/"src"
            render=(src/"meridian_render.inc").read_text(encoding="utf-8")
            bloom=(src/"meridian_bloom.inc").read_text(encoding="utf-8")
            vertex=render.index("static void moon_vertex(")
            (root/"effects.inc").write_text(
                render[vertex:render.index("\n}",vertex)+2]+"\n"
                +bloom[:bloom.index("static void glow_lamps(")],encoding="utf-8")
            check=root/"check.c"
            check.write_text(r"""
#include <assert.h>
#include <math.h>
#include <stdlib.h>
#include <string.h>
#include "game.h"
#include "meridian_bloom.h"
enum {GPU_FRAMES=3,MOON_SCALE=1024};
typedef struct { DlVec3 eye,right,up,forward; } Camera;
typedef struct {int16_t posA[3],posB[3],stA[2],stB[2];uint32_t rgbaA,rgbaB;} T3DVertPacked;
#define assertf(c,...) assert(c)
#define memalign(a,n) malloc(n)
#define data_cache_hit_writeback(p,n) ((void)(p))
static float clampf(float x,float a,float b){return x<a?a:x>b?b:x;}
static DlVec3 add(DlVec3 a,DlVec3 b){return (DlVec3){a.x+b.x,a.y+b.y,a.z+b.z};}
static DlVec3 sub(DlVec3 a,DlVec3 b){return (DlVec3){a.x-b.x,a.y-b.y,a.z-b.z};}
static DlVec3 mul(DlVec3 a,float b){return (DlVec3){a.x*b,a.y*b,a.z*b};}
static float dot(DlVec3 a,DlVec3 b){return a.x*b.x+a.y*b.y+a.z*b.z;}
#include "effects.inc"
int main(void){
    Camera c={.right={1,0,0},.up={0,1,0},.forward={0,0,1}};
    glow_camera=&c;
    glow_prepare();
    glow_buffer=&glow_buffers[0];
    glow_glass();
    assert(!glow_count);
    unsigned seen=0;
    for(int i=0;i<500;++i){
        float z=.1f+(i/10)*.03f,edge=(i%10)*.12f;
        DlVec3 p={i&16?0:z+edge,i&16?-.51f*z-edge:0,z};
        glow_buffer=&glow_buffers[0];glow_count=0;
        glow_flame(p,1,.94f,.23f);
        unsigned n=glow_count;
        assert(n<=2);
        seen|=1u<<n;
        glow_buffer=&glow_buffers[1];glow_count=0;
        glow_sprite(DL_GLOW_LAMPS,p,.94f,.94f*1.08f,.23f,0xff761b00,117.f);
        glow_sprite(DL_GLOW_LAMPS,p,.94f*.37f,.94f*.48f,.23f,0xffdc7900,190.f);
        assert(glow_count==n);
        assert(!memcmp(glow_buffers[0].quads,glow_buffers[1].quads,n*2*sizeof(T3DVertPacked)));
    }
    assert(seen==7);
    for(int f=0;f<GPU_FRAMES;++f)for(int i=0;i<GLOW_MAX;++i){
        T3DVertPacked *q=glow_buffers[f].quads+2*i;
        assert(!q[0].stA[0]&&q[0].stA[1]==992&&q[0].stB[0]==992&&q[0].stB[1]==992);
        assert(q[1].stA[0]==992&&!q[1].stA[1]&&!q[1].stB[0]&&!q[1].stB[1]);
    }
    free(glow_buffers);
    return 0;
}
""",encoding="ascii")
            exe=root/"check.exe"
            cook_lighting.run([cc,*cook_lighting.FLAGS,"-I"+str(src),check,"-lm","-o",exe],env)
            cook_lighting.run([exe],env)

    def test_independent_controls_and_symmetric_falloff(self):
        cc,env,_=cook_lighting.host_compiler()
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            src=Path(__file__).resolve().parents[1]/"src"
            check=root/"check.c"
            check.write_text(r"""
#include <assert.h>
#include "meridian_bloom.h"
int main(void){
    DlBloom state={DL_GLOW_ALL,0};
    dl_bloom_adjust(&state,true,false,false);
    assert(!state.mask);
    unsigned seen=0;
    for(unsigned i=0;i<DL_GLOW_COUNT;i++){
        assert(state.selected==i && *dl_bloom_label(i));
        dl_bloom_adjust(&state,false,false,true);
        assert(state.mask==(1u<<i));
        seen|=state.mask;
        dl_bloom_adjust(&state,false,false,true);
        dl_bloom_adjust(&state,false,true,false);
        assert(!state.mask);
    }
    dl_bloom_adjust(&state,true,false,false);
    assert(state.mask==seen && seen==31 && !state.selected);
    assert(dl_bloom_texel(15,16)==255);
    for(int y=0;y<32;y++)for(int x=0;x<32;x++){
        unsigned a=dl_bloom_texel(x,y);
        assert(a==dl_bloom_texel(31-x,y)&&a==dl_bloom_texel(y,x));
        if(!x||!y)assert(!a);
        if(x<15)assert(a<=dl_bloom_texel(x+1,y));
    }
    return 0;
}
""",encoding="ascii")
            exe=root/"check.exe"
            cook_lighting.run([cc,*cook_lighting.FLAGS,"-I"+str(src),check,"-o",exe],env)
            cook_lighting.run([exe],env)

    def test_exposures_must_share_the_same_texture_state(self):
        view=dict(shot="A",levels=[4]*12)
        cues=[f"DL64 cue frame={n} key=244140625 binds=2 evals=1 ticks=10 gate=0 panels=3 "
              "pages=16 reads=16 bytes=49152 errors=0 evictions=0 reloads=0 fallback=0 lo=1 hi=0 resident=16"
              for n in (1,2)]
        glows=["DL64 glow frame=1 mask=0 effects=0 sprites=0",
               "DL64 glow frame=2 mask=31 effects=6 sprites=4"]
        meridian_tour.verify_pairs([view],cues,glows)
        self.assertEqual(view["glow"]["effects"],6)
        for field,other in (("lo=1","lo=2"),("panels=3","panels=4"),("resident=16","resident=129")):
            with self.assertRaises(ValueError):
                meridian_tour.verify_pairs([view],[cues[0],cues[1].replace(field,other)],glows)
        for bad in (glows[::-1], glows[:1], [glows[0],glows[1].replace("mask=31","mask=7")]):
            with self.assertRaises(ValueError):
                meridian_tour.verify_pairs([view],cues,bad)
