"""Exercise Meridian's sparse vertex updates against the ordinary two-state bake."""
import json
from pathlib import Path
import tempfile
import unittest

from tools import archive_vertices, compile_level, cook_lighting


HOST = r"""
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "content_limits.h"
#include "lighting_bake.h"
#include "static_lighting.h"
#include "meridian_archive.h"
#include "demo_level.h"

/* Stand in for the renderer's cache and fenced buffer metadata. */
enum { GPU_FRAMES = 3 };
typedef struct { uint8_t r,g,b,a; } color_t;
typedef DlStaticLightingColor NightColors;
static NightColors original[2][DL_MAX_SCENE_TRIANGLES],current[2][DL_MAX_SCENE_TRIANGLES];
static NightColors *night_colors[] = {current[0],current[1]};
static struct { int triangle_start; } models[DL_MAX_MODELS];
static struct { int color_state[GPU_FRAMES]; } gpu[DL_MAX_MODELS], *gpu_models[DL_MAX_MODELS];
static unsigned gpu_frame;
#define assertf(condition, ...) assert(condition)
#include "meridian_archive_props.inc"

static size_t read_bytes(void *file,void *out,size_t bytes){return fread(out,1,bytes,file);}

int main(int argc,char **argv){
    assert(argc==3);
    DlLevel level=dl_demo_level;
    DlGame game={.level=&level};
    DlArchive state={0};
    level.baked_lighting=argv[2];
    FILE *file=fopen(argv[1],"rb");
    assert(file);
    fseek(file,0,SEEK_END);
    long bytes=ftell(file);
    rewind(file);
    DlLightingBakeResult result=dl_lighting_bake_decode(&level,read_bytes,file,bytes,
        original[0],original[1],DL_MAX_SCENE_TRIANGLES);
    fclose(file);
    assert(result.status==DL_LIGHTING_BAKE_OK);
    assert(memcmp(original[0],original[1],sizeof original[0]));
    int start=0;
    for(int i=0;i<level.model_count;++i){
        models[i].triangle_start=start;
        start+=level.meshes[level.models[i].mesh].index_count/3;
        gpu_models[i]=&gpu[i];
    }
    assert(dl_archive_init(&state,&level));
    /* Revisit each cache after changing other lamps, restart on the same
     * allocation at the last setting, and finally restore all fixtures. */
    const struct {bool opened;int power;} steps[]={
        {true,0},{false,2},{true,1},{true,3},{false,0},{true,0},
        {true,0},{false,1},{true,2},{false,4},{true,4}
    };
    for(unsigned n=0;n<sizeof steps/sizeof steps[0];++n){
        if(n==0 || n==6){gpu_frame=0;memcpy(current,original,sizeof current);}
        game.door_open=steps[n].opened;
        int power=steps[n].power;
        uint8_t levels[DL_CHAMBER_LAMPS];
        for(int j=0;j<DL_CHAMBER_LAMPS;++j)
            levels[j]=power==0 || power==4 ? power : (power+3*j)%5;
        assert(dl_chamber_set(&state,levels,true));
        static NightColors saved[DL_MAX_SCENE_TRIANGLES],expected[DL_MAX_SCENE_TRIANGLES];
        memcpy(saved,current[!game.door_open],sizeof saved);
        memset(gpu,0,sizeof gpu);
        archive_props_update(&game,&state);
        ++gpu_frame;
        assert(!memcmp(saved,current[!game.door_open],sizeof saved));
        NightColors *cache=current[game.door_open];
        if(power==4){
            assert(!memcmp(cache,original[game.door_open],sizeof saved));
            continue;
        }
        for(int f=0;f<GPU_FRAMES;++f)assert(gpu[ARCHIVE_FIRE].color_state[f]==-1);
        const DlMesh *fire=&level.meshes[level.models[ARCHIVE_FIRE].mesh];
        const uint8_t wax[4]={73,59,43,255};
        for(int j=0;j<fire->index_count;++j){
            int v=fire->indices[j];
            if(archive_rims[v] && levels[archive_wick_lamp[v]]==0)
                assert(!memcmp(cache[models[ARCHIVE_FIRE].triangle_start+j/3].front[j%3],wax,sizeof wax));
        }
        for(int i=0;i<level.model_count;++i){
            const DlModelInstance *model=level.models+i;
            /* The flame and glass meshes have per-fixture emission overrides. */
            if(!dl_static_lighting_eligible(&level,i)||i==ARCHIVE_FIRE||!strcmp(model->id,"body-prop-amber"))continue;
            assert(dl_static_lighting_model(&level,i,game.door_open,expected,DL_MAX_SCENE_TRIANGLES));
            for(int t=0;t<level.meshes[model->mesh].index_count/3;++t){
                const NightColors *got=cache+models[i].triangle_start+t;
                if(memcmp(got,expected+t,model->double_sided?sizeof *got:sizeof got->front)){
                    fprintf(stderr,"Step %u, %s, triangle %d disagrees with static lighting",n,model->id,t);
                    return 1;
                }
            }
        }
    }
    return 0;
}
"""


class ArchiveVertexTests(unittest.TestCase):
    def test_scaled_hinge_before_authored_rotation(self):
        mesh = {"vertices": [(-1,0,-1), (-1,2,3), (1,2,1)]}
        model = {"kind": "door", "transform": {"scale": [2,3,.5], "rotation": [0,90,0], "position": [4,1,2]}}
        opened = archive_vertices._positions(model, mesh, True)
        for point, expected in zip(opened, [(4.5,1,5), (4.5,7,3), (.5,7,4)], strict=True):
            for actual, target in zip(point, expected, strict=True):
                self.assertAlmostEqual(actual, target)

    def test_independent_gate_caches_and_full_power_restoration(self):
        source = cook_lighting.ROOT / "content/meridian.json"
        data = json.loads(source.read_bytes())
        state = compile_level.validate(data, source.parent)
        self.assertEqual(len(state["kinds"]["door"]), 1)
        state["renderer_source_sha256"] = compile_level.diagnostics.source_identity(data)
        header = compile_level.header(state["resolved_document"], state).encode()
        with tempfile.TemporaryDirectory(prefix="gate-props-") as tmp:
            folder = Path(tmp)
            report, payload = cook_lighting.prepare_lighting(header, cache_root=folder)
            (folder / "lighting_report.json").write_text(json.dumps(report), encoding="utf-8")
            (folder / "lighting.bin").write_bytes(payload)
            archive_vertices.write_header(folder, folder / "archive_props.h")
            (folder / "demo_level.h").write_bytes(header)
            (folder / "check.c").write_text(HOST, encoding="ascii")
            src = cook_lighting.ROOT / "src"
            exe = folder / "check.exe"
            compiler, env, _ = cook_lighting.host_compiler()
            cook_lighting.run([compiler, *cook_lighting.FLAGS, "-I" + str(src), "-I" + str(folder),
                               folder / "check.c", src / "game.c", src / "meridian_archive.c",
                               src / "lighting_bake.c", src / "lighting_policy.c",
                               src / "static_lighting.c", "-lm", "-o", exe], env)
            cook_lighting.run([exe, folder / "lighting.bin", report["path"]], env)
