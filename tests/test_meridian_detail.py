"""Compare the detail palette evaluator with the original Q15 path."""
from pathlib import Path
import tempfile
import unittest

from tools import cook_lighting


HOST = r"""
#include "meridian_detail_palette.h"
#include <stdio.h>

static unsigned reference(unsigned base,unsigned current,unsigned code){
    base&=31;current&=31;code&=31;
    unsigned gain=base?(current*32768+base-1)/base:32768;
    return (code*gain+16384)>>15;
}

int main(void){
    for(unsigned a=0;a<32;++a)for(unsigned b=0;b<32;++b)for(unsigned x=0;x<32;++x){
        uint16_t gain=dl_detail_gain(a,b);
        if(((x*gain+1024)>>11)!=reference(a,b,x)){
            fprintf(stderr,"base=%u current=%u page=%u\n",a,b,x);
            return 1;
        }
    }

    uint16_t full[256],lit[256],page[256],texel[256],out[256];
    uint8_t indices[2048];
    DlDetailGain gains[256];
    for(unsigned i=0;i<2048;++i)indices[i]=(i*73+255)&255;
    for(unsigned i=0;i<256;++i){
        full[i]=(i*4918+1)&65535;
        texel[i]=(i*747)&2047;
        out[i]=0xdead;
    }
    if(dl_detail_gains(gains,full,full))return 2;

    /* Reassign one bank across long, short and all-black pages. Keep
     * genuine black texels in the middle, then reuse the same suffix
     * for several changes, including unchanged base palette entries. */
    const unsigned lengths[]={256,1,255,0,83,256};
    for(unsigned p=0;p<sizeof lengths/sizeof *lengths;++p){
        unsigned n=lengths[p];
        for(unsigned i=0;i<256;++i)
            page[i]=i<n&&((i%7)||i+1==n)?((i*11320+3)&65535):1;
        if(dl_detail_prefix(out,page)!=n)return 3;
        for(unsigned step=0;step<4;++step){
            for(unsigned j=0;j<256;++j){
                unsigned x=full[j],k=(j+step)%5;
                lit[j]=(((x>>11)*k/4)<<11)|((((x>>6)&31)*k/4)<<6)|((((x>>1)&31)*k/4)<<1)|1;
            }
            if(!dl_detail_gains(gains,full,lit))return 4;
            dl_detail_relight(out,page,texel,indices,gains,n);
            for(unsigned i=0;i<256;++i){
                unsigned j=indices[texel[i]],a=full[j],b=lit[j],x=page[i];
                unsigned ref=(reference(a>>11,b>>11,x>>11)<<11)|
                             (reference(a>>6,b>>6,x>>6)<<6)|(reference(a>>1,b>>1,x>>1)<<1)|1;
                if(out[i]!=ref){
                    fprintf(stderr,"page=%u step=%u entry=%u\n",p,step,i);
                    return 5;
                }
            }
        }
    }
    return 0;
}
"""


class MeridianDetailTests(unittest.TestCase):
    def test_all_channel_levels_and_complete_reused_tluts(self):
        compiler, env, _ = cook_lighting.host_compiler()
        with tempfile.TemporaryDirectory(prefix="meridian-detail-") as tmp:
            source, exe = Path(tmp)/"detail.c", Path(tmp)/"detail.exe"
            source.write_text(HOST, encoding="ascii")
            cook_lighting.run([compiler, *cook_lighting.FLAGS, "-I"+str(cook_lighting.ROOT/"src"),
                               source, "-o", exe], env)
            cook_lighting.run([exe], env)
