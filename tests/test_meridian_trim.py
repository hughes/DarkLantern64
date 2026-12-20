"""Compare the mixed-lamp renderer with scalar corner colors in fenced slots."""
from pathlib import Path
import tempfile
import unittest

from tools import cook_lighting


ARCHIVE = r"""
/* Interleave models, reverse a lamp pair and reuse a corner across door bakes. */
static const ArchiveGroup archive_groups[]={
    {0,3,5,9,0,2}, {1,3,9,5,2,2},
    {0,1,5,DL_CHAMBER_LAMPS,4,1}, {0,2,9,DL_CHAMBER_LAMPS,5,1},
    {1,3,5,DL_CHAMBER_LAMPS,6,1}
};
static const ArchiveCorner archive_corners[]={
    {0,0},{10,25}, {1,50},{6,75}, {1,100},{1,105}, {0,110}
};
static color_t archive_colors[115];
static const unsigned archive_rims[1]={0};
"""

HOST = r"""
#include <assert.h>
#include <math.h>
#include <stdlib.h>
#include <string.h>
#include "meridian_archive.h"
#include "meridian_eclipse.h"
#include "render_batches.h"

#define DL_MERIDIAN_HYBRID 1
#define DL_MERIDIAN_GRADE 2
static void debugf(const char *fmt,...){(void)fmt;}
#define assertf(c,...) assert(c)
#define memalign(a,n) malloc(n)
enum { MAX_MODELS=2, ARCHIVE_FIRE=2, GPU_FRAMES=3, PAIRS=4 };
typedef uint32_t color_t;
typedef struct { color_t front[3],back[3]; } NightColors;
typedef struct {
    int16_t posA[3],normA,posB[3],normB;
    uint32_t rgbaA,rgbaB;
    int16_t stA[2],stB[2];
} T3DVertPacked;
typedef struct { DlRenderBatches batches; float packed_units; } GpuMesh;
typedef struct {
    GpuMesh *mesh;
    T3DVertPacked *vertices[GPU_FRAMES][2];
    int color_state[GPU_FRAMES];
    bool color_fog[GPU_FRAMES],room_pose;
    uint8_t trim_strength[GPU_FRAMES];
    void *uniform[2];
    uint16_t *night_slots;
} GpuModel;
static GpuModel *gpu_models[MAX_MODELS];
static unsigned gpu_frame,gpu_model_count=MAX_MODELS;
static NightColors bake[2][4],*night_colors[]={bake[0],bake[1]};
static const struct { unsigned triangle_start; } models[]={{0},{2}};
static const unsigned brass_offset[]={0,1};
static uint16_t slots[]={0,1,2,6,7,8,1,0}; /* Includes two packet duplicates. */
static T3DVertPacked packed[MAX_MODELS][GPU_FRAMES][2][PAIRS];
static T3DVertPacked (*target)[PAIRS];
static unsigned written[2];

/* During a draw only the selected frame has cleared its RSP fence. */
static void data_cache_hit_writeback(const void *p,size_t bytes){
    if(!target)return; /* Initial bake and publication have no outstanding draws. */
    for(unsigned s=0;s<2;++s)for(unsigned j=0;j<PAIRS;++j){
        if(p!=target[s]+j)continue;
        unsigned count=bytes/sizeof(T3DVertPacked);
        assert(count && count*sizeof(T3DVertPacked)==bytes && j+count<=PAIRS);
        written[s]|=((1u<<count)-1)<<j;
        return;
    }
    assert(0 && "writeback outside the fenced model slot");
}
uint32_t dl_game_lighting_revision(const DlGame *g){return g->object_revision*2+g->door_open;}
static bool inline_lighting(const DlGame *g,unsigned i){(void)g;(void)i;return false;}
static void free_uniform_trim(GpuModel *m){
    if(m->uniform[0]!=m->uniform[1])free(m->uniform[1]);
    free(m->uniform[0]);
}
typedef unsigned TrimRamp;
static const TrimRamp *gpu_trim_ramp(unsigned strength){
    static const unsigned steps[]={0,1,2,3,4};
    return &steps[strength];
}
static uint32_t gpu_trim_color(const TrimRamp *ramp,const uint8_t *c){
    uint32_t rgba;
    memcpy(&rgba,c,4);
    return dl_eclipse_mix_rgba(rgba,DL_MERIDIAN_GRADE,*ramp);
}
#include "meridian_archive_props.inc"
#include "meridian_trim.inc"
#include "meridian_trim_patch.inc"

/* Direct evaluation of the authored fixture, independent of the edit plan. */
static uint32_t scalar(unsigned model,unsigned slot,bool open,const uint8_t *levels){
    unsigned a=levels[5],b=levels[9];
    if(!model){
        if(slot==0)return archive_colors[5*a+b];
        if(slot==10)return archive_colors[25+5*a+b];
        if(slot==1)return archive_colors[open?105+b:100+a];
    }else{
        if(slot==1)return archive_colors[50+5*b+a];
        if(slot==6)return archive_colors[75+5*b+a];
        if(slot==0)return archive_colors[110+a];
    }
    return open?0xb1b1b1b1u:0xa0a0a0a0u;
}

static void check(const DlGame *g,unsigned i,unsigned f,const uint8_t *levels){
    T3DVertPacked expected[MAX_MODELS][GPU_FRAMES][2][PAIRS];
    memcpy(expected,packed,sizeof packed);
    target=packed[i][f];
    written[0]=written[1]=0;
    int revision=dl_game_lighting_revision(g);
    trim_patch_upload(g,i,f,levels,revision);
    for(unsigned s=0;s<1u+g->level->models[i].double_sided;++s){
        for(unsigned v=0;v<2*PAIRS;++v){
            T3DVertPacked *pair=&expected[i][f][s][v/2];
            uint32_t *dst=v&1?&pair->rgbaB:&pair->rgbaA;
            uint32_t rgba=scalar(i,slots[v]+3*s,g->door_open,levels);
            if(*dst!=rgba)assert(written[s]&(1u<<(v/2)));
            *dst=rgba;
        }
    }
    /* Includes positions, live brass UVs, the other model and in-flight frames. */
    assert(!memcmp(packed,expected,sizeof packed));
    assert(gpu_models[i]->color_state[f]==revision && !gpu_models[i]->color_fog[f]);
    written[0]=written[1]=0;
    trim_patch_upload(g,i,f,levels,revision);
    assert(!written[0] && !written[1] && !memcmp(packed,expected,sizeof packed));
    target=NULL;
}

static void brass_uniform(const DlGame *g,unsigned f,unsigned step){
    T3DVertPacked expected[MAX_MODELS][GPU_FRAMES][2][PAIRS];
    memcpy(expected,packed,sizeof packed);
    uint8_t levels[DL_CHAMBER_LAMPS];
    memset(levels,step,sizeof levels);
    for(unsigned v=0;v<2*PAIRS;++v){
        T3DVertPacked *pair=&expected[1][f][0][v/2];
        uint32_t rgba=scalar(1,slots[v],g->door_open,levels);
        *(v&1?&pair->rgbaB:&pair->rgbaA)=dl_eclipse_mix_rgba(rgba,DL_MERIDIAN_GRADE,4-step);
    }
    GpuModel *m=gpu_models[1];
    target=packed[1][f];
    written[0]=written[1]=0;
    upload_brass_colors(m,f,m->uniform[g->door_open],step);
    assert(written[0]==(1u<<PAIRS)-1 && !written[1]);
    assert(!memcmp(packed,expected,sizeof packed));
    m->trim_strength[f]=5+step;
    target=NULL;
}

int main(void){
    DlMesh mesh={.index_count=6};
    DlModelInstance instances[]={{.double_sided=true},{.double_sided=false}};
    DlLevel level={.models=instances,.meshes=&mesh};
    DlGame g={.level=&level};
    DlArchive state={0};
    GpuMesh gpu={.batches={.vertex_count=2*PAIRS}};
    GpuModel model[MAX_MODELS]={0};
    for(unsigned i=0;i<MAX_MODELS;++i){
        gpu_models[i]=&model[i];
        model[i]=(GpuModel){.mesh=&gpu,.room_pose=true,.night_slots=slots};
        for(unsigned f=0;f<GPU_FRAMES;++f)for(unsigned s=0;s<2;++s){
            model[i].vertices[f][s]=packed[i][f][s];
            memset(packed[i][f][s],0x51+s+(i?f:0),sizeof packed[i][f][s]);
        }
    }
    memset(bake[0],0xa0,sizeof bake[0]);
    memset(bake[1],0xb1,sizeof bake[1]);
    for(unsigned n=0;n<115;++n)archive_colors[n]=0x12345678u+n*0x01020305u;
    prepare_uniform_trim(&g);
    trim_patch_prepare(&g);
    assert(trim_patch_plan);
    memset(state.levels,4,sizeof state.levels);
    for(unsigned door=0;door<2;++door){
        g.door_open=door;
        for(unsigned key=0;key<25;++key){
            state.levels[5]=key/5;
            state.levels[9]=key%5;
            archive_props_update(&g,&state);
            unsigned f=gpu_frame++%GPU_FRAMES;
            packed[1][f][0][1].stB[0]+=7;
            for(unsigned i=0;i<MAX_MODELS;++i)check(&g,i,f,state.levels);
        }
        /* Return to the same mixed key after each whole-room brass row.
         * The ordinary model instead draws from an immutable uniform buffer. */
        state.levels[5]=1;
        state.levels[9]=2;
        archive_props_update(&g,&state);
        for(unsigned step=0;step<=4;++step){
            unsigned f=step%GPU_FRAMES;
            check(&g,1,f,state.levels);
            brass_uniform(&g,f,step);
            check(&g,1,f,state.levels);
        }
        /* A later CPU fallback must still receive changes from sparse draws. */
        for(unsigned i=0;i<MAX_MODELS;++i){
            assert(trim_groups[i].pending[door]);
            archive_sync_trim(i,door,state.levels);
            const NightColors *colors=night_colors[door]+models[i].triangle_start;
            for(unsigned slot=0;slot<12;++slot){
                const NightColors *face=&colors[slot/6];
                const color_t *side=slot%6<3?face->front:face->back;
                assert(side[slot%3]==scalar(i,slot,door,state.levels));
            }
            for(unsigned f=0;f<GPU_FRAMES;++f){
                assert(model[i].color_state[f]==-1);
                packed[i][f][0][1].rgbaA=0;
                check(&g,i,f,state.levels);
                model[i].color_fog[f]=true;
                packed[i][f][0][1].rgbaA=0;
                check(&g,i,f,state.levels);
            }
        }
    }
    trim_patch_dispose();
    for(unsigned i=0;i<MAX_MODELS;++i)free_uniform_trim(&model[i]);
    return 0;
}
"""


class MeridianTrimTests(unittest.TestCase):
    def test_sparse_corners_match_scalar_colors_across_fenced_slots(self):
        cc, env, _ = cook_lighting.host_compiler()
        src = Path(__file__).resolve().parents[1] / "src"
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "archive_props.h").write_text(ARCHIVE, encoding="ascii")
            code = folder / "trim.c"
            code.write_text(HOST, encoding="ascii")
            exe = folder / "trim.exe"
            cook_lighting.run([cc, *cook_lighting.FLAGS, "-I"+str(src),
                               "-I"+str(folder), code, "-lm", "-o", exe], env)
            cook_lighting.run([exe], env)
