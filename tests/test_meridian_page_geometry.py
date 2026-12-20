"""Geometric and shading seams for the actual Meridian page receivers."""
from collections import Counter
import json
from pathlib import Path
import tempfile
import unittest

from tools import compile_level, cook_lighting, meridian_page_geometry as geometry, meridian_pages


BATCH_HOST = r"""
#include <assert.h>
#include <stdbool.h>
#include <string.h>
#include "geometry.h"
#define DL_MERIDIAN_HYBRID 1
#define assertf(condition,...) assert(condition)
enum { N=sizeof detail_batches/sizeof *detail_batches, DETAIL_PAIRS=DETAIL_VERTEX_BUDGET/2 };
typedef struct {
    int16_t posA[3],normA,posB[3],normB;
    uint32_t rgbaA,rgbaB;
    int16_t stA[2],stB[2];
} T3DVertPacked;
typedef struct { uint8_t indices[sizeof detail_indices]; unsigned count,sync; } Block;
static struct {
    T3DVertPacked vertices[3][DETAIL_PAIRS];
    struct { T3DVertPacked *pairs; Block *triangles; } white[N];
} arena, *detail=&arena;
static _Alignas(16) T3DVertPacked pool[DETAIL_PAIRS];
static unsigned detail_used,submitted_triangles,blocks,writes;
static bool fail;
static Block commands[N],direct,*record=&direct,*submitted;
static const T3DVertPacked *loaded;
static unsigned loaded_count;
static void *allocate(unsigned alignment,unsigned bytes){
    assert(alignment==16&&bytes<=sizeof pool);
    return fail?NULL:pool;
}
#define memalign allocate
static void data_cache_hit_writeback(const void *p,unsigned bytes){assert(p&&bytes);++writes;}
static void rspq_block_begin(void){assert(blocks<N);record=&commands[blocks++];}
static Block *rspq_block_end(void){Block *b=record;record=&direct;return b;}
static void rspq_block_run(Block *block){submitted=block;}
static void t3d_vert_load(const T3DVertPacked *p,unsigned first,unsigned count){
    assert(first==0);loaded=p;loaded_count=count;
}
static void t3d_tri_draw(unsigned a,unsigned b,unsigned c){
    record->indices[record->count++]=a;
    record->indices[record->count++]=b;
    record->indices[record->count++]=c;
}
static void t3d_tri_sync(void){record->sync++;}
#include "batch.inc"

int main(void){
    static uint8_t light[4*65536];
    memset(light,0x33,sizeof light);
    for(int pass=0;pass<2;++pass){
        fail=pass==0;
        writes=0;
        detail_prepare_white();
        assert(writes==!fail);
        unsigned reused=0;
        for(unsigned i=0;i<N;++i){
            const DetailBatch *b=&detail_batches[i];
            for(int lit=0;lit<2;++lit){
                bool cached=!fail&&!lit&&!b->lamp;
                writes=detail_used=submitted_triangles=direct.count=direct.sync=0;
                submitted=&direct;
                loaded=NULL;
                detail_batch(2,b,lit?light:NULL);
                assert(loaded_count==b->vertices);
                assert(loaded==(cached?detail->white[i].pairs:detail->vertices[2]));
                assert(writes==!cached && detail_used==(cached?0u:b->vertices/2u));
                assert(submitted->sync==1&&submitted->count==b->indices);
                assert(!memcmp(submitted->indices,detail_indices+b->index,b->indices));
                assert(submitted_triangles==b->indices/3u);
                if(submitted!=&direct){assert(cached);++reused;}
                for(unsigned j=0;j<b->vertices;++j){
                    const T3DVertPacked *p=&loaded[j/2];
                    const DetailVertex *v=&detail_points[b->vertex+j];
                    assert(!memcmp(j&1?p->posB:p->posA,v->pos,sizeof v->pos));
                    assert(!memcmp(j&1?p->stB:p->stA,v->st,sizeof v->st));
                    assert((j&1?p->rgbaB:p->rgbaA)==(lit?0x333333ffu:0xffffffffu));
                }
            }
        }
        if(!fail)assert(blocks&&reused>=2*blocks);
    }
    return 0;
}
"""


def faces(batches):
    for batch in batches:
        for i in range(0,len(batch.indices),3):
            yield [batch.vertices[j] for j in batch.indices[i:i+3]]


def boundary(batches, axis, end):
    edges = Counter()
    for face in faces(batches):
        for i,v in enumerate(face):
            other = face[i-1]
            if v.st[axis] == other.st[axis] == end:
                # Include the lighting interpolation as well as object-space
                # positions and the coordinate along the page border.
                edges[tuple(sorted((p.pos,p.st[1-axis],p.source,p.weight) for p in (v,other)))] += 1
    return edges


class ClippingTests(unittest.TestCase):
    def test_skewed_object_space_and_portrait_transpose(self):
        for width,height in ((64,32),(32,64)):
            u,v = 1-1/width,1-1/height
            mesh = dict(vertices=[(-2,-2,1),(2,0,1),(3,4,-1),(-1,2,-1)],
                        indices=[0,1,2,0,2,3], normals=[(0,0,1)]*4,
                        uvs=[(0,v),(u,v),(u,0),(0,0)])
            for page,batches in enumerate(geometry.clip_mesh(mesh,(width,height))):
                self.assertEqual(len(batches),1)
                self.assertEqual(len(batches[0].indices),6)
                expected = {}
                for right,down in ((0,0),(1,0),(1,1),(0,1)):
                    s,t = (down,right) if width==32 else (right,down)
                    a,b = (page%4+right)/4, 1-(page//4+down)/4
                    xyz = (-2+4*a+b,-2+2*a+4*b,1-2*b)
                    expected[32*(1+s*61),32*(1+t*29)] = tuple(int(v*1024) for v in xyz)
                self.assertEqual({v.st:v.pos for v in batches[0].vertices},expected)
                for a,b,c in faces(batches):
                    self.assertGreater(geometry._area(a.pos,b.pos,c.pos),0)

    def test_bad_uv_and_collapsed_positions_rejected(self):
        mesh = dict(vertices=[(0,0,0),(1,0,0),(0,1,0)],indices=[0,1,2])
        for uv in ([(0,0),(0,0),(0,0)],[(0,0),(1,0),(0,.5)]):
            with self.assertRaises(ValueError):
                geometry.clip_mesh(dict(mesh,uvs=uv),(64,32))
        mesh.update(vertices=[(0,0,0),(.00001,0,0),(0,1,0)],uvs=[(0,0),(.1,0),(0,.1)])
        with self.assertRaisesRegex(ValueError,"winding"):
            geometry.clip_mesh(mesh,(64,32))


class ReceiverTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        data = json.loads((geometry.CONTENT/"meridian.json").read_bytes())
        cls.state = compile_level.validate(data,geometry.CONTENT)
        cls.cuts = geometry.layouts(cls.state,meridian_pages.SURFACES)
        meshes = list(cls.state["meshes"])
        cls.pages = {meshes[i]:pages for i,pages in cls.cuts.items()}

    def test_preloaded_batches_match_fenced_submission(self):
        # Isolate the packed batch functions from the surrounding N64 texture
        # and display calls. Exercise the actual generated page tables.
        source = (geometry.CONTENT.parent/"src/meridian_detail.inc").read_text()
        start = source.index("static T3DVertPacked *detail_alloc(")
        end = source.index("static T3DVertPacked *detail_grid(", start)
        cc, env, _ = cook_lighting.host_compiler()
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            (folder/"geometry.h").write_bytes(geometry._header(self.state, self.cuts))
            (folder/"batch.inc").write_text(source[start:end], encoding="utf-8")
            code = folder/"batches.c"
            code.write_text(BATCH_HOST, encoding="ascii")
            exe = folder/"batches.exe"
            cook_lighting.run([cc, *cook_lighting.FLAGS, code, "-o", exe], env)
            cook_lighting.run([exe], env)

    def test_shared_texture_and_model_mapping(self):
        gate = {"mesh-"+part+"rose-"+n for part in ("","leaf-") for n in ("00","01","10","11")}
        self.assertEqual(set(self.pages),gate|{"mesh-rose-02","mesh-rose-03","mesh-rose-12","mesh-rose-13",
                         "mesh-archive-11","mesh-archive-21","mesh-pier","mesh-pier-shade"})
        mesh_ids = list(self.state["meshes"])
        header = geometry._header(self.state,self.cuts).decode()
        mapping = header.split("detail_mesh[] = {")[1].split("};")[0]
        self.assertEqual(list(map(int,mapping.split(","))),
                         [list(self.pages).index(key)+1 if key in self.pages else 0 for key in mesh_ids])
        budget = 0
        for mesh,pages in self.pages.items():
            totals = Counter()
            for page in pages:
                for batch in page:
                    totals[batch.lamp] += len(batch.vertices)
                    self.assertLessEqual(len(batch.vertices),70)
                    self.assertEqual(len(batch.vertices)%2,0)
                    self.assertGreater(len(batch.indices),0)
                    self.assertEqual(len(batch.indices)%3,0)
                    self.assertLess(max(batch.indices),len(batch.vertices))
                    for point in batch.vertices:
                        self.assertLessEqual(sum(point.weight),255)
                        for slot in point.source:
                            self.assertLess(slot%6,3)
                            self.assertLess(slot//6,len(self.state["meshes"][mesh]["indices"])//3)
                        if mesh=="mesh-pier-shade":
                            self.assertEqual(batch.lamp,geometry._fixture(tuple(x/1024 for x in point.pos)))
            self.assertEqual(set(totals),set(range(4,12)) if mesh=="mesh-pier-shade" else {0})
            budget += max(totals.values())
        self.assertIn(f"DETAIL_VERTEX_BUDGET = {budget}",header)

    def test_adjacent_pages_match_positions_filter_samples_and_lighting(self):
        for mesh,pages in self.pages.items():
            portrait = mesh.startswith("mesh-pier")
            for i,page in enumerate(pages):
                for direction,step in enumerate((1,4)):
                    if (i//step)%4==3:
                        continue
                    # Pier facets are separate UV islands at the vertical
                    # midpoint. Some islands deliberately end here.
                    if portrait and direction==0 and i%4==1:
                        continue
                    axis = direction ^ int(portrait)
                    high = 32*(62,30)[axis]
                    with self.subTest(mesh=mesh,page=i,axis=axis):
                        self.assertEqual(boundary(page,axis,high),boundary(pages[i+step],axis,32))

    def test_absolute_coverage_after_quantization(self):
        for mesh,pages in self.pages.items():
            source = self.state["meshes"][mesh]
            uv = [source["uvs"][v] for v in source["indices"]]
            area = sum(abs(geometry._area(*uv[i:i+3])) for i in range(0,len(uv),3))
            packed = sum(abs(geometry._area(*(v.st for v in face))) for page in pages for face in faces(page))
            # Normalize both the original N-1 texel extents and the 4x4
            # packed interior intervals. Both are doubled triangle areas.
            expected = area*64*32/(63*31)
            actual = packed/(4*4*32*32*61*29)
            self.assertAlmostEqual(actual,expected,delta=expected*.001,msg=mesh)
