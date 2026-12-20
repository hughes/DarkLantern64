"""Check the runtime interpolation against the stored Cycles samples."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from tools import cook_lighting, meridian_probes as bake, meridian_trials


CHECK = r"""
#include "meridian_probe.h"
#include <stdio.h>
static uint32_t reference(const DlProbeMix *mix,unsigned index){
    uint32_t rgb=0;
    for(unsigned c=0;c<3;++c){
        unsigned offset=3*index+c,value=128;
        for(unsigned k=0;k<4;++k)value+=mix->sample[k][offset]*mix->weight[k];
        value=(value>>8)+mix->gate[offset];
        rgb=(rgb<<8)|(value>255?255:value);
    }
    return (rgb<<8)|255;
}
int main(void){
    int used=0,gate=0;
    for(unsigned p=0;p<PROBE_PANELS;++p){
        for(unsigned n=0;n<PROBE_W*PROBE_H;++n){
            unsigned id=probe_lookup[p][n];
            int x=PROBE_X+(int)(n%PROBE_W),z=PROBE_Z+(int)(n/PROBE_W);
            DlLight lamp={.position={(float)x,z<=-7&&abs(x)<=3?1.07f:.53f,(float)z},.intensity=3.8f};
            DlProbeMix mix;
            if(dl_probe_mix(&mix,p,&lamp,false)!=(id!=0))return 1;
            if(id){
                ++used;
                for(unsigned i=0;i<64;++i){
                    const uint8_t *v=probe_rgb[id]+3*i;
                    uint32_t rgb=((uint32_t)v[0]<<24)|(v[1]<<16)|(v[2]<<8)|255;
                    if(rgb!=dl_probe_color(&mix,i))return 2;
                }
            }
            DlLight fractional=lamp;
            fractional.position.x+=.3125f;
            fractional.position.z+=.6875f;
            fractional.intensity=5.25f;
            if(dl_probe_mix(&mix,p,&fractional,true))
                for(unsigned i=0;i<64;++i)
                    if(dl_probe_color(&mix,i)!=reference(&mix,i))return 8;
            if(n%PROBE_W<PROBE_W-1){
                lamp.position.x+=.5f;
                if(z<=-7&&(x==3||x==-4))lamp.position.y=.80f;
                unsigned b=probe_lookup[p][n+1];
                if(dl_probe_mix(&mix,p,&lamp,false)){
                    for(unsigned i=0;i<64;++i){
                        unsigned r=(probe_rgb[id][i*3]+probe_rgb[b][i*3]+1)/2;
                        if((dl_probe_color(&mix,i)>>24)!=r)return 3;
                    }
                }
            }
        }
        DlProbeMix mix;
        DlLight off={0};
        if(dl_probe_mix(&mix,p,&off,false))return 4;
        if(dl_probe_mix(&mix,p,&off,true)){
            ++gate;
            unsigned id=probe_lookup[p][PROBE_W*PROBE_H];
            if(!id)return 5;
            for(unsigned j=0;j<64;++j)
                if(((dl_probe_color(&mix,j)>>8)&255)!=probe_rgb[id][3*j+2])return 6;
            for(unsigned k=0;k<4;++k)mix.sample[k]=probe_rgb[0];
            for(unsigned j=0;j<64;++j)
                if(dl_probe_color(&mix,j)!=reference(&mix,j))return 9;
        }
    }
    return gate==2 && used>1000?0:7;
}
"""


class ProbeTests(unittest.TestCase):
    def test_gate_color_disables_shortcut_if_reused_by_lamp(self):
        size=bake.SIZE*bake.SIZE*3
        payload=bytearray(2*size)
        payload[0:3]=bytes((1,2,3))
        payload[-1]=1
        row=[1]*bake.SAMPLES+[2]
        self.assertTrue(bake.black_at_zero_red(payload,[row]))
        row[0]=2
        self.assertFalse(bake.black_at_zero_red(payload,[row]))
        payload[-1]=0
        payload[-2]=1
        self.assertFalse(bake.black_at_zero_red(payload,[row]))

    def test_real_sample_points_midpoints_and_light_through_gate(self):
        with tempfile.TemporaryDirectory() as temp:
            d=Path(temp)
            (d/"generated").mkdir()
            textures=[dict(uri="meridian/"+p.name+".png") for p in bake.panels()]
            (d/"generated/texture_report.json").write_text(json.dumps(dict(textures=textures)))
            bake.write_header(d,d/"lantern_data.h")
            self.assertIn("#define DL_PROBE_BLACK_AT_ZERO_RED 1",(d/"lantern_data.h").read_text())
            src=d/"test.c"
            src.write_text("#include <stdlib.h>\n"+CHECK,encoding="ascii")
            compiler,env,_=cook_lighting.host_compiler()
            for hybrid in (False,True):
                with self.subTest(hybrid=hybrid):
                    exe=d/f"test-{hybrid}.exe"
                    flags=["-DDL_MERIDIAN_HYBRID=1"] if hybrid else []
                    cook_lighting.run([compiler,*cook_lighting.FLAGS,*flags,"-I"+str(d),
                                       "-I"+str(bake.ROOT/"src"),src,"-lm","-o",exe],env)
                    cook_lighting.run([exe],env)

    def test_scene_matches_sample_metadata(self):
        info=json.loads((bake.DEST/"lantern.json").read_bytes())
        master=bake.ROOT/"art/meridian-chamber.blend"
        self.assertEqual(hashlib.sha256(master.read_bytes()).hexdigest(),info["master_sha256"])
        self.assertEqual(info["layout"],bake.layout())
        self.assertEqual([p.name for p,m in zip(bake.panels(),info["maps"],strict=True) if m[-1]],
                         ["nave-13","landing"])

    def test_cinematic_route_loads_all_three_surfaces_and_operates_gate(self):
        frames=meridian_trials.trial_views()
        self.assertEqual(len(frames),660)
        self.assertEqual(meridian_trials.trial_views(12),frames[::12])
        self.assertEqual(sum(a["door_open"]!=b["door_open"] for a,b in zip(frames,frames[1:])),2)
        for shot in ("Clock","Gallery","Shelves","Return"):
            self.assertGreater(sum(v["detail"] for v in frames if v["shot"]==shot),8)
