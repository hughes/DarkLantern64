"""Compare both portable night grades with the original Meridian study arithmetic."""
from pathlib import Path
import tempfile
import unittest

from tools import build, cook_lighting, meridian_tour


HOST = r"""
#include "meridian_eclipse.h"
#include <stdio.h>

/* Preserve the original study's rounding order as the reference. */
static uint16_t palette(unsigned x,unsigned grade) {
    if (!grade) return (uint16_t)x;
    unsigned r=x>>11,g=(x>>6)&31,b=(x>>1)&31;
    unsigned y=(4*r+8*g+4*b+8)/16;
    unsigned u=y<=2?0:y>=10?64:(y-2)*8;
    unsigned v=u*u*(192-2*u)/4096;
    unsigned k=grade==1?36:19;
    unsigned red=k+(64-k)*v/64,green=k+6+(58-k)*v/64,blue=k+19+(45-k)*v/64;
    r=(r*red+32)>>6; g=(g*green+32)>>6; b=(b*blue+32)>>6;
    return (uint16_t)((r<<11)|(g<<6)|(b<<1)|(x&1));
}

static uint32_t trim(uint32_t x,unsigned grade) {
    if (!grade) return x;
    unsigned red=grade==1?102:43,green=grade==1?133:67,blue=grade==1?187:115;
    return ((((x>>24)*red+128)>>8)<<24)|(((((x>>16)&255)*green+128)>>8)<<16)
           |(((((x>>8)&255)*blue+128)>>8)<<8)|(x&255);
}

static uint32_t mix(uint32_t x,uint32_t y,unsigned strength,unsigned bits,unsigned alpha) {
    uint32_t result=x&((1u<<alpha)-1);
    for (unsigned channel=0;channel<3;++channel) {
        unsigned shift=alpha+bits*channel, mask=(1u<<bits)-1;
        uint32_t a=(x>>shift)&mask, b=(y>>shift)&mask;
        result|=((a*(4-strength)+b*strength+2)/4)<<shift;
    }
    return result;
}

int main(void) {
    for (unsigned grade=0;grade<=2;++grade) {
        for (unsigned x=0;x<65536;++x) {
            if (dl_eclipse_ci8(x,grade)!=palette(x,grade)) {
                fprintf(stderr,"CI8 grade %u at %04x\n",grade,x);
                return 1;
            }
            for (unsigned s=0;s<=4;++s)
                if (dl_eclipse_mix_ci8(x,grade,s)!=mix(x,palette(x,grade),s,5,1)) return 4;
        }
        /* Sweep all 32 input bits. Combining the differences over alpha
         * lets the host vectorize this inner loop. */
        for (uint32_t rgb=0;rgb<0x1000000;++rgb) {
            uint32_t diff=0;
            for (unsigned a=0;a<256;++a) {
                uint32_t x=(rgb<<8)|a;
                diff|=dl_eclipse_rgba(x,grade)^trim(x,grade);
            }
            if (diff) {
                fprintf(stderr,"RGBA grade %u at RGB %06x\n",grade,(unsigned)rgb);
                return 2;
            }
            /* Check every RGB triplet at all strengths, cycling fog alpha. */
            uint32_t x=(rgb<<8)|(rgb&255);
            for (unsigned s=0;s<=4;++s)
                if (dl_eclipse_mix_rgba(x,grade,s)!=mix(x,trim(x,grade),s,8,8)) return 5;
        }
    }
    /* Vary the brightest lamp's position, including the last slot, with
     * every possible background level and both full and partial arrays. */
    uint8_t levels[12];
    for (unsigned count=1;count<=12;++count) {
        for (unsigned base=0;base<=4;++base) {
            for (unsigned lamp=0;lamp<count;++lamp) {
                for (unsigned power=0;power<=4;++power) {
                    for (unsigned j=0;j<12;++j) levels[j]=j<count ? base : 4;
                    levels[lamp]=power;
                    unsigned peak=count==1||power>base ? power : base;
                    if (dl_eclipse_strength(levels,count)!=4-peak) return 3;
                }
            }
        }
    }
    return 0;
}
"""


class EclipseTests(unittest.TestCase):
    def test_midnight_is_the_playable_default(self):
        select = build.meridian_palette_for_build
        self.assertEqual(select(None, meridian=True, capture=False, blackout_tour=False), "midnight")
        self.assertEqual(select(None, meridian=False, capture=False, blackout_tour=False), "original")
        self.assertEqual(select(None, meridian=True, capture=True, blackout_tour=False), "original")
        for name in build.MERIDIAN_PALETTES:
            self.assertEqual(select(name, meridian=True, capture=True, blackout_tour=True), name)

    def test_grades_require_a_scripted_blackout(self):
        for palette in ("midnight", "eclipse"):
            with self.assertRaisesRegex(ValueError, "cutscene"):
                build.build_rom(Path("."), meridian=True, meridian_palette=palette)
            with self.assertRaisesRegex(ValueError, "cutscene"):
                build.build_rom(Path("."), meridian=True, capture=True, meridian_tour=1,
                                meridian_nocturne=True, meridian_trials=True, meridian_procession=True,
                                meridian_palette=palette)
        with self.assertRaisesRegex(ValueError, "palette"):
            build.build_rom(Path("."), meridian_palette="unknown")

    def test_validate_both_exposures_through_blackout_and_return(self):
        powers = [4, 3, 2, 1, 0, 1, 2, 3, 4]
        views = [dict(levels=[0]*11+[n]) for n in powers]
        lines = [f"DL64 shadows frame={i+1} palette=2 strength={4-powers[i//2]}"
                 for i in range(2*len(views))]
        meridian_tour.verify_shadows(views, lines, "eclipse", True)
        self.assertEqual([v["shadow_strength"] for v in views], [4-p for p in powers])
        for bad in (lines[:-1], lines+[lines[0]], lines[:9]+[lines[9][:-1]+"0"]+lines[10:]):
            with self.assertRaises(ValueError):
                meridian_tour.verify_shadows(views, bad, "eclipse", True)
        with self.assertRaises(ValueError):
            meridian_tour.verify_shadows(views, lines, "midnight", True)

    def test_all_palette_and_vertex_colors_and_quarter_step_strength(self):
        compiler, env, _ = cook_lighting.host_compiler()
        with tempfile.TemporaryDirectory(prefix="meridian-eclipse-") as tmp:
            source, exe = Path(tmp)/"eclipse.c", Path(tmp)/"eclipse.exe"
            source.write_text(HOST, encoding="ascii")
            cook_lighting.run([compiler, *cook_lighting.FLAGS, "-I"+str(cook_lighting.ROOT/"src"),
                               source, "-o", exe], env)
            cook_lighting.run([exe], env)
