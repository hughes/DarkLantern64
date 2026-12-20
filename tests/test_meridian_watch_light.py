"""Check fused watchman lighting against the original passes byte for byte."""
from pathlib import Path
import tempfile
import unittest

from tools import character_assets, cook_lighting, meridian_glass


ROOT = Path(__file__).resolve().parents[1]


WORKER = r"""
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "render_lighting.h"
#include "render_batches.h"
#include "render_transform.h"
#include "watchman.h"

#define CHECK(c) do{if(!(c)){fprintf(stderr,"line %d: %s\n",__LINE__,#c);return 1;}}while(0)

typedef struct {
    const DlLightingNormalGroup *normal_data;
    int normal_count;
    DlRenderBatches batches;
    uint16_t *normal_groups;
    struct GlassPlan *glass;
} GpuMesh;
static DlAnimMatrix gpu_world_palette[DL_ANIMATION_MAX_BONES];
static float dot(DlVec3 a,DlVec3 b){return a.x*b.x+a.y*b.y+a.z*b.z;}
static DlVec3 mul(DlVec3 a,float f){return (DlVec3){a.x*f,a.y*f,a.z*f};}
static float clampf(float x,float lo,float hi){return x<lo?lo:x>hi?hi:x;}
#include "meridian_glass.inc"
static struct { uint32_t words[GLASS_VERTICES][2]; } gpu_colors;
#include "meridian_watch_light.inc"

/* The target reads a big-endian RGBA word. Never alias host color bytes. */
static uint32_t rgba(DlLightingColor c){
    return ((uint32_t)c.r<<24)|((uint32_t)c.g<<16)|((uint32_t)c.b<<8)|c.a;
}

int main(void){
    const DlMesh mesh={guard_vertices,GLASS_VERTICES,guard_indices,
        sizeof guard_indices/sizeof *guard_indices,guard_uvs,guard_normals,&guard,0};
    CHECK(sizeof guard_vertices/sizeof *guard_vertices==GLASS_VERTICES);
    uint16_t groups[GLASS_VERTICES],reps[GLASS_VERTICES];
    DlLightingNormalGroup normals[GLASS_VERTICES];
    GpuMesh shared={.normal_data=normals,.normal_groups=groups};
    shared.normal_count=dl_lighting_build_groups(&mesh,groups,reps,GLASS_VERTICES);
    CHECK(dl_lighting_prepare_normals(&mesh,reps,shared.normal_count,normals));
    CHECK(dl_render_batches_build(&mesh,&shared.batches));
    GlassPlan *plan=shared.glass=glass_plan(&shared);
    CHECK(plan);
    for(unsigned i=0;i<GLASS_POINTS;++i){
        unsigned j=glass_source[i];
        plan->points[i]=(GlassPoint){mesh.vertices[j],guard.vertex_bones[j],plan->end[i]};
    }
    unsigned shades=plan->end[GLASS_POINTS-1];
    CHECK(shades>GLASS_POINTS&&shades<shared.batches.vertex_count);
    bool dark=false,lit=false,mixed=false,empty=false;
    const DlVec3 unit={1,1,1};
    for(int clip=0;clip<guard.clip_count;++clip)for(int pose=0;pose<32;++pose){
        float t=pose/31.f,yaw=pose*.31f;
        DlVec3 feet={-2.1f,0,2.45f-7.7f*t};
        DlAnimMatrix skin[DL_ANIMATION_MAX_BONES],actor;
        CHECK(dl_animation_pose(&guard,clip,guard.clips[clip].duration*t,-1,0,0,
                                .6f*sinf(yaw),.2f*cosf(yaw),skin));
        dl_render_instance_matrix(&actor,feet,unit,(DlVec3){0,sinf(yaw),0},
                                  (DlVec3){1,cosf(yaw),1},false,0,0);
        for(int b=0;b<guard.bone_count;++b)
            dl_render_affine_compose(&gpu_world_palette[b],&actor,&skin[b]);

        DlLightingColor body={(uint8_t)(pose*29),(uint8_t)(255-pose*7),(uint8_t)(clip*43),255};
        DlLightingPair reference[GLASS_VERTICES];
        uint32_t words[GLASS_VERTICES][2],colors[GLASS_VERTICES],fog[GLASS_VERTICES];
        dl_lighting_night_groups(body,normals,shared.normal_count,gpu_world_palette,
                                 guard.bone_count,unit,false,reference);
        for(int i=0;i<shared.normal_count;++i)words[i][0]=rgba(reference[i].front);
        glass_active=glass_pose(&mesh,&shared,feet,gpu_world_palette);
        CHECK(glass_active);
        glass_colors(plan,words,0);
        memcpy(colors,plan->colors,shades*sizeof(*colors));
        uint32_t light[GLASS_POINTS];
        uint8_t wrap[GLASS_VERTICES];
        memcpy(light,glass_light,sizeof light);
        memcpy(wrap,glass_wrap,sizeof wrap);
        for(unsigned i=0;i<GLASS_VERTICES;++i){
            unsigned g=groups[i];
            /* Vary alpha independently to exercise the tint used with fog. */
            fog[i]=glass_tint((words[g][0]&0xffffff00u)|(i&255),i,g);
            lit|=light[glass_point[i]]&&wrap[g];
            empty|=!light[glass_point[i]]&&wrap[g];
        }
        for(unsigned i=0;i<GLASS_POINTS;++i){
            unsigned first=i?plan->end[i-1]:0;
            if(first==plan->end[i]||wrap[plan->group[first]])continue;
            mixed|=light[i]&&plan->end[i]>first+1;
            dark|=!light[i]&&plan->end[i]==first+1;
        }

        /* No result may depend on a previous pose or the reference pass. */
        memset(glass_light,0xa5,sizeof glass_light);
        memset(glass_wrap,0xa5,sizeof glass_wrap);
        memset(&gpu_colors,0xa5,sizeof gpu_colors);
        memset(plan->colors,0xa5,sizeof plan->colors);
        plan->prepared=false;
        watch_normals(&shared,guard.bone_count,feet,body);
        watch_project(plan);
        CHECK(plan->prepared);
        for(int i=0;i<shared.normal_count;++i)CHECK(gpu_colors.words[i][0]==words[i][0]);
        CHECK(!memcmp(wrap,glass_wrap,shared.normal_count));
        CHECK(!memcmp(light,glass_light,sizeof light));
        CHECK(!memcmp(colors,plan->colors,shades*sizeof(*colors)));
        for(unsigned v=0;v<shared.batches.vertex_count;++v){
            unsigned i=shared.batches.vertices[v].source_vertex,g=groups[i];
            uint32_t word=gpu_colors.words[g][0];
            CHECK(plan->colors[plan->slot[v]]==glass_highlight(word,i,g));
            CHECK(glass_tint((word&0xffffff00u)|(i&255),i,g)==fog[i]);
        }
    }
    CHECK(dark&&lit&&mixed&&empty);
    free(plan);
    dl_render_batches_free(&shared.batches);
    return 0;
}
"""


class WatchLightTests(unittest.TestCase):
    def test_fused_watchman_matches_original_groups_shading_and_fog(self):
        asset = character_assets.load_character(
            ROOT / "content/assets/guard/guard.character.json", compare_15hz=False)
        compiler, env, _ = cook_lighting.host_compiler()
        with tempfile.TemporaryDirectory(prefix="meridian-watch-light-") as tmp:
            folder = Path(tmp)
            (folder / "watchman.h").write_text(
                character_assets.emit_c(dict(asset, symbol="guard")), encoding="utf-8")
            meridian_glass.write_glass(folder / "meridian_glass_data.h")
            source, exe = folder / "check.c", folder / "check.exe"
            source.write_text(WORKER, encoding="ascii")
            src = ROOT / "src"
            cook_lighting.run([compiler, *cook_lighting.FLAGS, "-DDL_MERIDIAN_HYBRID=1",
                               "-DDL_MERIDIAN_WINDOW=1", "-I" + tmp, "-I" + str(src), source,
                               src / "render_lighting.c", src / "render_batches.c",
                               src / "render_transform.c", src / "animation.c", "-lm", "-o", exe], env)
            cook_lighting.run([exe], env)
