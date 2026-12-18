"""The reflection map keeps shared materials and both film exposures coherent."""
from pathlib import Path
import tempfile
import unittest

from tools import cook_lighting, meridian_finish, meridian_tour


class FinishTests(unittest.TestCase):
    def test_neutral_texel_and_light_response(self):
        for t in range(32):
            for s in range(32):
                colors=[meridian_finish.sample(s,t,q) for q in range(5)]
                if t<2:
                    self.assertEqual(colors,[0]*5)
                    continue
                for c in colors:
                    self.assertTrue(c&1 and 0<c<=65535)
                for shift in (1,6,11):
                    codes=[(c>>shift)&31 for c in colors]
                    self.assertEqual(codes,sorted(codes))
        blue=meridian_finish.sample(29,6,0)
        self.assertGreater((blue>>1)&31,blue>>11)
        self.assertGreater(meridian_finish.sample(14,6,4)>>11,meridian_finish.sample(14,6,0)>>11)

    def test_world_space_reflection_projection(self):
        cc,env,_=cook_lighting.host_compiler()
        src=Path(__file__).resolve().parents[1]/"src"
        with tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp)
            code=d/"test.c"
            code.write_text(r"""
#include "meridian_metal.h"
#include <assert.h>
int main(void){
    DlVec3 p={0,1.88f,-1.2f};
    assert(dl_brass_s(p,p,1,0,0)==496);
    for(int i=0;i<360;++i){
        float a=i*.01745329252f;
        DlVec3 eye={p.x+sinf(a),p.y,p.z+cosf(a)};
        for(int j=0;j<36;++j){
            float b=j*.1745329252f;
            float nx=cosf(b),nz=sinf(b);
            int u=dl_brass_s(eye,p,nx,0,nz);
            assert(u>=32 && u<=960);
            assert(u==dl_brass_s(eye,p,-nx,0,-nz));
            float expected=496+464*.82219f*(cosf(a)-2*nz*(sinf(a)*nx+cosf(a)*nz));
            assert(fabsf(u-expected)<.501f);
        }
    }
    return 0;
}
""",encoding="ascii")
            exe=d/"metal.exe"
            cook_lighting.run([cc,*cook_lighting.FLAGS,"-I"+str(src),code,"-lm","-o",exe],env)
            cook_lighting.run([exe],env)

    def test_brass_requires_all_three_finishes_and_identical_bloom(self):
        view=dict(shot="orbit",levels=[4]*12)
        cues=[f"DL64 cue frame={n} key=244140625 binds=2 evals=1 ticks=10 gate=0 panels=3 "
              "pages=16 reads=16 bytes=49152 errors=0 evictions=0 reloads=0 fallback=0 lo=1 hi=0 resident=16"
              for n in (1,2)]
        glows=["DL64 glow frame=1 mask=31 effects=29 sprites=30 metal=0 draws=0",
               "DL64 glow frame=2 mask=31 effects=29 sprites=30 metal=1 draws=3"]
        meridian_tour.verify_pairs([view],cues,glows,brass=True)
        for field in ("draws=3","metal=1","sprites=30","effects=29"):
            with self.assertRaises(ValueError):
                meridian_tour.verify_pairs([view],cues,[glows[0],glows[1].replace(field,field[:-1]+"2")],brass=True)
