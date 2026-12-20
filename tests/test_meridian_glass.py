"""Compare the live moonlight lookup with the authored west aisle crossings."""
import json
from pathlib import Path
import tempfile
import unittest

from tools import cook_lighting, meridian_glass as glass


WORKER = r"""
#include <math.h>
#include <stdlib.h>
#include "render_lighting.h"
#include "render_batches.h"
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

int main(void){
    /* Check packed bilinear interpolation against independent 8-bit lanes. */
    for(unsigned u=0;u<16;++u)for(unsigned v=0;v<16;++v){
        uint32_t a=0xff00ff00,b=0x00ff00ff,c=0xe2a39db7,d=0x1291ef7f;
        uint32_t actual=glass_lanes(a,b,c,d,u,v)|(glass_lanes(a>>8,b>>8,c>>8,d>>8,u,v)<<8);
        for(unsigned shift=0;shift<=24;shift+=8){
            unsigned x=((a>>shift)&255)*(16-u)+((b>>shift)&255)*u;
            unsigned y=((c>>shift)&255)*(16-u)+((d>>shift)&255)*u;
            if(((actual>>shift)&255)!=(x*(16-v)+y*v+128)/256)return 1;
        }
    }

    /* Two phases of the west walk. A beam crosses the chest then the head. */
    if(meridian_glass_strength((DlVec3){-2.1f,1.35f,1.29f})<.8f||
       meridian_glass_strength((DlVec3){-2.1f,1.75f,1.29f})>.45f||
       meridian_glass_strength((DlVec3){-2.1f,1.35f,.83f})>.2f||
       meridian_glass_strength((DlVec3){-2.1f,1.75f,.83f})<.7f)return 2;
    if(glass_sample((DlVec3){7.3f,20.85f,-29.f})||glass_sample((DlVec3){2.1f,0,2.45f}))return 3;

    const DlLightingNormalGroup normals[]={{{0,0,-1},0},{{0,0,1},0}};
    GpuMesh shared={.normal_data=normals,.normal_count=2};
    static DlVec3 pos[GLASS_VERTICES];
    static uint8_t bone[GLASS_VERTICES];
    const DlAnimationAsset rig={.bone_count=1,.vertex_bones=bone};
    const DlMesh mesh={.vertices=pos,.vertex_count=GLASS_VERTICES,.animation=&rig};
    gpu_world_palette[0]=(DlAnimMatrix){{1,0,0,-2.1f,0,1,0,1.35f,0,0,1,1.29f}};
    if(glass_pose(&mesh,&shared,(DlVec3){2.1f,0,2.45f},gpu_world_palette))return 4;
    glass_active=glass_pose(&mesh,&shared,(DlVec3){-2.1f,0,1.29f},gpu_world_palette);
    if(!glass_active)return 5;
    const uint32_t body=0x60606035;
    uint32_t lit=glass_tint(body,0,0);
    if((lit&255)!=(body&255)||((lit>>8)&255)<208||((lit>>8)&255)<=(lit>>24))return 6;
    if(glass_tint(body,0,1)!=body||glass_tint(0xffffff35,0,0)!=0xffffff35)return 7;
    if((glass_highlight(body,0,0)&255)<140||(glass_highlight(body,0,1)&255))return 8;
#ifdef DL_MERIDIAN_HYBRID
    /* One lit seam with opposite normals, another point entirely dark.
     * Repeat every slot to model padding and crossing batch boundaries. */
    DlRenderVertexRef refs[2*GLASS_VERTICES];
    uint16_t groups[GLASS_VERTICES];
    uint32_t colors[2][2]={{0xa3753212u,0x869432f0u},{0xca864212u,0xf1ab8fffu}};
    uint32_t expected[GLASS_VERTICES][2],fog[GLASS_VERTICES];
    unsigned seam=0;
    while(seam<GLASS_VERTICES&&glass_source[glass_point[seam]]==seam)++seam;
    if(seam==GLASS_VERTICES)return 9;
    for(unsigned i=0;i<GLASS_VERTICES;++i){
        refs[i]=refs[i+GLASS_VERTICES]=(DlRenderVertexRef){i,0};
        groups[i]=i==seam?0:1;
        for(int side=0;side<2;++side)
            expected[i][side]=glass_highlight(colors[groups[i]][side],i,groups[i]);
        fog[i]=glass_tint(colors[groups[i]][0],i,groups[i]);
    }
    shared.normal_groups=groups;
    shared.batches=(DlRenderBatches){.vertices=refs,.vertex_count=2*GLASS_VERTICES};
    GlassPlan *plan=shared.glass=glass_plan(&shared);
    if(!plan||plan->end[GLASS_POINTS-1]!=GLASS_POINTS+1)return 10;
    if(!glass_pose(&mesh,&shared,(DlVec3){-2.1f,0,1.29f},gpu_world_palette))return 11;
    for(unsigned i=0;i<GLASS_POINTS;++i)
        if((glass_light[i]!=0)!=(i==glass_point[seam]))return 12;
    for(int side=0;side<2;++side){
        glass_colors(plan,colors,side);
        for(unsigned v=0;v<shared.batches.vertex_count;++v){
            unsigned i=refs[v].source_vertex;
            if(plan->colors[plan->slot[v]]!=expected[i][side])return 13;
            if(glass_tint(colors[groups[i]][0],i,groups[i])!=fog[i])return 14;
        }
    }
    free(plan);
#endif
    return 0;
}
"""


class GlassTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mesh = json.loads((glass.ROOT/"content/assets/guard/guard.character.json").read_bytes())["mesh"]
        cls.vertex_count = len(cls.mesh["vertices"])
        cls.point_count = len({(joint,*position) for joint,position in
                               zip(cls.mesh["joints"],cls.mesh["vertices"],strict=True)})

    def test_position_indices_share_only_equal_vertex_and_bone(self):
        mesh = self.mesh
        indices,vertices = glass._groups(mesh)
        self.assertEqual(len(indices),self.vertex_count)
        self.assertEqual(len(vertices),self.point_count)
        self.assertEqual(set(indices),set(range(self.point_count)))
        for i,k in enumerate(indices):
            self.assertEqual(mesh["vertices"][i],mesh["vertices"][vertices[k]])
            self.assertEqual(mesh["joints"][i],mesh["joints"][vertices[k]])

    def test_projected_light_and_facing(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            report = glass.write_glass(folder/"meridian_glass_data.h")
            self.assertEqual(report["vertices"],self.vertex_count)
            self.assertEqual(report["positions"],self.point_count)
            self.assertEqual(report["bytes"],64*64*4+(self.vertex_count+self.point_count)*2)
            source,exe = folder/"check.c",folder/"check.exe"
            source.write_text(WORKER,encoding="ascii")
            cc,env,_ = cook_lighting.host_compiler()
            for hybrid in (False,True):
                with self.subTest(hybrid=hybrid):
                    flags = ["-DDL_MERIDIAN_HYBRID=1"] if hybrid else []
                    cook_lighting.run([cc,*cook_lighting.FLAGS,*flags,"-I"+str(folder),"-I"+str(glass.ROOT/"src"),
                                       source,"-lm","-o",exe],env)
                    cook_lighting.run([exe],env)
