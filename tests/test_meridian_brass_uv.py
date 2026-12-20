"""Check the renderer's packed brass updates against full UV projection."""
from pathlib import Path
import tempfile
import unittest

from tools import cook_lighting


DATA = r"""
typedef struct { float nx,ny,nz; int16_t row; } BrassNormal;
static const BrassNormal brass_normals[9] = {[4]={1,0,0,352}};
static const uint16_t brass_offset[] = {1,5};
static uint16_t brass_map[9][1];
"""

HOST = r"""
#include <assert.h>
#include <string.h>
#include "render_batches.h"
#include "render_visibility.h"

enum { GPU_FRAMES=3, DL_CHAMBER_LAMPS=12 };
typedef struct {
    int16_t position[8];
    uint32_t rgbaA,rgbaB;
    int16_t stA[2],stB[2];
} T3DVertPacked;
typedef struct { DlRenderBatches batches; } GpuMesh;
typedef struct {
    GpuMesh *mesh;
    T3DVertPacked *vertices[GPU_FRAMES][2];
    bool metal_valid[GPU_FRAMES];
    DlVec3 metal_eye[GPU_FRAMES];
} GpuModel;
static const void *write_start;
static size_t write_bytes;
static void data_cache_hit_writeback(const void *p,size_t size){
    assert(!write_start);
    write_start=p;
    write_bytes=size;
}

/* Only the packed vertex path runs on the host. */
typedef struct { DlVec3 eye,right,up,forward; } Camera;
static DlRenderFrustum frustum;
static DlVec3 sub(DlVec3 a,DlVec3 b){return (DlVec3){a.x-b.x,a.y-b.y,a.z-b.z};}
static float dot(DlVec3 a,DlVec3 b){return a.x*b.x+a.y*b.y+a.z*b.z;}
static struct { unsigned levels[DL_CHAMBER_LAMPS]; } dl_archive;
static unsigned texture_uploads;
typedef void *surface_t;
#define surface_make_linear(p,...) (p)
#define rdpq_mode_tlut(...) ((void)0)
#define rdpq_mode_combiner(...) ((void)0)
#define rdpq_mode_filter(...) ((void)0)
#define rdpq_tex_upload(tile,map,params) ((void)(map))
#include "meridian_metal.inc"

int main(void){
    (void)brass_visible;
    (void)brass_bind;
    /* Packed duplicates, odd boundaries and neutral vertices inside the span. */
    DlRenderVertexRef refs[]={{0,0},{0,0},{1,0},{3,0},{2,0},{1,0},{3,0},{0,0},{2,0},{2,0}};
    DlVec3 points[]={{0,0,0},{1,0,0},{0,1,0},{0,0,1}};
    DlMesh mesh={.vertices=points,.vertex_count=4};
    GpuMesh gpu={.batches={.vertices=refs,.vertex_count=10}};
    for(unsigned index=0;index<2;++index){
        GpuModel model={.mesh=&gpu};
        T3DVertPacked slots[GPU_FRAMES][5],expected[GPU_FRAMES][5];
        memset(slots,0x5a,sizeof slots);
        for(unsigned f=0;f<GPU_FRAMES;++f)model.vertices[f][0]=slots[f];
        for(unsigned step=0;step<9;++step){
            unsigned f=step%GPU_FRAMES;
            DlVec3 eye={2.f,f*.25f,step<3?4.f:-3.f};
            /* A separate lighting refresh can touch colors across the whole model. */
            for(unsigned k=0;k<5;++k)slots[f][k].rgbaA=0x12340000u+10*step+k;
            memcpy(expected,slots,sizeof slots);
            for(unsigned i=0;i<10;++i){
                unsigned src=refs[i].source_vertex;
                const BrassNormal *n=&brass_normals[brass_offset[index]+src];
                T3DVertPacked *pair=&expected[f][i/2];
                int16_t *st=i&1?pair->stB:pair->stA;
                st[0]=n->row?dl_brass_s(eye,points[src],n->nx,n->ny,n->nz):0;
                st[1]=n->row;
            }
            write_start=NULL;
            write_bytes=0;
            brass_uvs(&model,&mesh,index,f,eye);
            assert(!memcmp(expected,slots,sizeof slots));
            if(step>=6)assert(!write_start);
#ifdef DL_MERIDIAN_HYBRID
            else if(step>=3){
                if(index==0){
                    assert(write_start==slots[f]+1);
                    assert(write_bytes==3*sizeof(T3DVertPacked));
                }else assert(!write_start);
            }
#endif
            else assert(write_start==slots[f] && write_bytes==sizeof slots[f]);
        }
    }
    assert(brass_draws==18);
    return 0;
}
"""


class BrassUVTests(unittest.TestCase):
    def test_fenced_copies_preserve_colors_and_neutral_vertices(self):
        cc, env, _ = cook_lighting.host_compiler()
        src = Path(__file__).resolve().parents[1] / "src"
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "meridian_metal_data.h").write_text(DATA, encoding="ascii")
            code = folder / "brass.c"
            code.write_text(HOST, encoding="ascii")
            for hybrid in (False, True):
                with self.subTest(hybrid=hybrid):
                    exe = folder / f"brass-{hybrid}.exe"
                    flags = ["-DDL_MERIDIAN_HYBRID=1"] if hybrid else []
                    cook_lighting.run([cc, *cook_lighting.FLAGS, *flags, "-I"+str(src),
                                       "-I"+str(folder), code, "-lm", "-o", exe], env)
                    cook_lighting.run([exe], env)
