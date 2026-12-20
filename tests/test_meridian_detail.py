"""Compare the detail palette evaluator with the original Q15 path."""
from pathlib import Path
import tempfile
import unittest

from tools import cook_lighting


HOST = r"""
#define DL_MERIDIAN_HYBRID 1
#include "meridian_pages.h"
#include <assert.h>
#include <stdio.h>

static void hybrid_pages(void){
    _Static_assert(sizeof(DlMeridianPage)==3072,"Hybrid map changed the ROM record size");
    DlMeridianPage page;
    uint16_t texel[256],full[256],lit[256],original[256],out[256];
    uint8_t indices[2048]={0};
    DlDetailGain gains[256],mapped[256];
    const unsigned lengths[]={256,10,1,0,255};
    const uint8_t refs[]={31,255,31,32,128,0,63,64,191,224};
    const uint8_t edits[]={31,255,32,128,217};
    for(unsigned i=0;i<256;++i){
        texel[i]=(2047+747*i)&2047;
        full[i]=0xffff;
    }
    for(unsigned p=0;p<sizeof lengths/sizeof *lengths;++p){
        unsigned n=lengths[p];
        uint32_t used[8]={0};
        for(unsigned i=0;i<256;++i){
            /* Only the black suffix references 217. Include an interior black
             * entry and duplicate references in the active prefix. */
            unsigned k=i<n?refs[i%sizeof refs]:217;
            indices[texel[i]]=k;
            page.palette[i]=i<n&&i!=2?(uint16_t)(0xffff-2*i):1;
            if(i<n)used[k/32]|=UINT32_C(1)<<(k%32);
        }
        memcpy(page.texel,texel,sizeof texel);
        dl_detail_map(&page.map,page.palette,page.texel,indices);
        assert(page.map.count==n && !memcmp(page.map.used,used,sizeof used));
        for(unsigned i=0;i<n;++i)assert(page.map.index[i]==indices[texel[i]]);

        /* Initialize one bank's black tail once, then alternate changed and
         * unaffected display keys without ever consulting stale prefix data. */
        memset(out,0xad,sizeof out);
        memcpy(out+n,page.palette+n,(256-n)*sizeof *out);
        for(unsigned mask=0;mask<(1u<<sizeof edits);++mask){
            uint32_t changed[8]={0},expected[8]={0};
            memcpy(lit,full,sizeof full);
            for(unsigned b=0;b<sizeof edits;++b)if(mask&(1u<<b)){
                unsigned k=edits[b];
                lit[k]=(uint16_t)(0x8421+2*k);
                expected[k/32]|=UINT32_C(1)<<(k%32);
            }
            assert(dl_detail_changes(mapped,full,lit,changed)==(mask!=0));
            assert(!memcmp(expected,changed,sizeof expected));
            bool affected=false;
            for(unsigned i=0;i<n;++i)if(lit[indices[texel[i]]]!=full[indices[texel[i]]])affected=true;
            assert(dl_detail_affected(&page.map,changed)==affected);
            if(affected)dl_detail_relight(out,page.palette,NULL,page.map.index,mapped,page.map.count);
            dl_detail_gains(gains,full,lit);
            dl_detail_relight(original,page.palette,texel,indices,gains,256);
            assert(!memcmp(original,affected?out:page.palette,sizeof original));
        }
    }
}

static unsigned reference(unsigned base,unsigned current,unsigned code){
    base&=31;current&=31;code&=31;
    unsigned gain=base?(current*32768+base-1)/base:32768;
    return (code*gain+16384)>>15;
}

int main(void){
    hybrid_pages();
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
