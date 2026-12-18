"""Exercise the moon shadow IA8 atlas and posed endpoints in portable C."""
from pathlib import Path
import tempfile
import unittest

from tools import cook_lighting


HOST = r"""
#include "meridian_penumbra.h"
#include <stdio.h>

_Static_assert(MOON_BOOT==0 && MOON_LEG==1 && MOON_COAT==2 && MOON_HEAD==3,
               "Unexpected cell order");
int main(void){
    for(unsigned y=0;y<32;++y)
        for(unsigned x=0;x<32;++x)
            printf("%02x",(unsigned)moon_soft_texel(x,y));
    puts("");
    for(int cm=-10;cm<=600;cm+=10){
        float h=.01f*cm;
        printf("%d %.8f %.8f %u %u %u\n",cm,
               moon_soft_radius(.06f,h),moon_soft_radius(.21f,h),
               moon_soft_opacity(0,h),moon_soft_opacity(128,h),moon_soft_opacity(255,h));
    }
    return 0;
}
"""


class MeridianPenumbraTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        compiler,env,_ = cook_lighting.host_compiler()
        with tempfile.TemporaryDirectory(prefix="meridian-penumbra-") as tmp:
            source,exe = Path(tmp)/"soft.c",Path(tmp)/"soft.exe"
            source.write_text(HOST,encoding="ascii")
            cook_lighting.run([compiler,*cook_lighting.FLAGS,"-I"+str(cook_lighting.ROOT/"src"),
                               source,"-lm","-o",exe],env)
            texture,*rows = cook_lighting.run([exe],env).stdout.splitlines()
        cls.texture = bytes.fromhex(texture)
        cls.poses = {int(cm):tuple(map(float,values)) for cm,*values in (r.split() for r in rows)}

    def cell(self, band, x, y):
        pixel = self.texture[(16*(band//2)+y)*32+16*(band%2)+x]
        return pixel>>4,pixel&15

    def test_centered_masks_with_matching_transparent_edges(self):
        self.assertEqual(len(self.texture),1024)
        for band in range(4):
            self.assertEqual(self.cell(band,7,7),(2,15))
            for y in range(16):
                for x in range(16):
                    pixel = self.cell(band,x,y)
                    self.assertEqual(pixel,self.cell(band,15-x,y))
                    self.assertEqual(pixel,self.cell(band,x,15-y))
                    if x in (0,15) or y in (0,15):
                        # Both sides of every filtering seam carry identical IA.
                        self.assertEqual(pixel,(15,0))

    def test_tint_rises_as_alpha_falls_and_penumbra_widens(self):
        previous = 0
        for band in range(4):
            pixels = [self.cell(band,x,y) for y in range(16) for x in range(16)]
            partial = sum(0<a<15 for _,a in pixels)
            self.assertGreater(partial,previous)
            previous = partial
            self.assertGreaterEqual(len({i for i,_ in pixels}),6)
            self.assertGreaterEqual(len({a for _,a in pixels}),6)
            for x in range(7,16):
                for y in range(7,16):
                    tint,alpha = self.cell(band,x,y)
                    for neighbor in ((band,x+1,y),(band,x,y+1),(band+1,x,y)):
                        b,u,v = neighbor
                        if b<4 and u<16 and v<16:
                            i,a = self.cell(b,u,v)
                            self.assertGreaterEqual(i,tint)
                            self.assertLessEqual(a,alpha)

    def test_posed_endpoints_preserve_contact_and_fade_with_height(self):
        self.assertEqual(self.poses[-10],self.poses[0])
        contact = self.poses[0]
        self.assertTrue(.06<=contact[0]<.07)
        self.assertEqual(contact[2:],(0,128,255))
        for cm in range(10,601,10):
            small,large,clear,half,opaque = self.poses[cm]
            self.assertAlmostEqual(large-small,.15,places=6)
            self.assertGreater(small,self.poses[cm-10][0])
            self.assertEqual(clear,0)
            self.assertTrue(0<=half<=opaque<=self.poses[cm-10][-1])
            self.assertAlmostEqual(half,opaque*128/255,delta=1)
        # A raised foot has a tighter, darker shadow than the head.
        self.assertGreater(self.poses[180][0],self.poses[10][0]+.1)
        self.assertTrue(0<self.poses[180][-1]<self.poses[10][-1]<255)
        self.assertEqual(self.poses[600][-1],0)
