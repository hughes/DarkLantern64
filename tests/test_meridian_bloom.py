"""Verify the five independent light controls and the paired Ares capture contract."""
from pathlib import Path
import tempfile
import unittest

from tools import cook_lighting, meridian_tour


class BloomTests(unittest.TestCase):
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
