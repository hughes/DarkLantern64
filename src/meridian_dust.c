#include "meridian_dust.h"
#include <math.h>

/* The exterior flag in tools/blender/chamber/chamber.py is at Z=-9.72.
 * Its slots use v=Y-7.59-.255*X. The ray from the moon (7.3,20.85,-29)
 * through the rose centre crosses it at v=.0090005. Project each opening
 * onto the glass, retaining a chord inside the central 1.8 m radius. */
#define SLOT(lo, hi, chord) { (((lo)+(hi))*.5f-.0090005f)*(19.82f/19.28f), \
                              ((hi)-(lo))*.5f*(19.82f/19.28f), (chord) }
const DlMoonShaft dl_meridian_shafts[DL_MERIDIAN_SHAFTS] = {
    SLOT(-1.74f, -1.55f, .195f), SLOT(-1.33f, -1.14f, .98f),
    SLOT(-.76f, -.44f, 1.38f),   SLOT(-.21f, -.085f, 1.52f),
    SLOT(.15f, .20f, 1.53f),     SLOT(.44f, .73f, 1.39f),
    SLOT(.90f, 1.02f, 1.24f),    SLOT(1.40f, 1.58f, .66f)
};
#undef SLOT

/* A pair of parabolic arcs per turn. Both slope and position match across
 * the wrap. The caller reduces time once so every phase is small and positive. */
static float wave(float turns) {
    float x = 2.0f*(turns - (int)turns) - 1.0f;
    return 4.0f*x*(1.0f-fabsf(x));
}

void dl_meridian_mote_paths(DlMotePath paths[DL_MERIDIAN_MOTES]){
    static const uint8_t slot[]={2,5,1,3,6,2,0,5,2,4,5,7,1,6,3,2};
    uint32_t seed=718;
    for(unsigned i=0;i<DL_MERIDIAN_MOTES;++i){
        const DlMoonShaft *shaft=&dl_meridian_shafts[slot[i%16]];
        DlMotePath *p=&paths[i];
        p->center=shaft->center;
        p->half_width=shaft->half_width;
        seed=seed*1664525u+1013904223u;
        p->along=((seed>>24)-127.5f)*(1.f/128.f)*shaft->chord;
        p->phase=((seed>>16)&255)*(1.f/256.f);
        p->drift_rate=8+((seed>>8)&7);
        seed=seed*1664525u+1013904223u;
        p->sway=(seed>>24)*(1.f/256.f);
        p->sway_rate=6+((seed>>5)&7);
        p->eddy=((seed>>16)&255)*(1.f/256.f);
        p->eddy_rate=5+((seed>>8)&7);
        float anchor=p->center*(1.f/1.065025f)+.255f*p->along;
        float fraction=(((i*37)&63)+.5f)*(1.f/64.f);
        p->depth=1.4f+fraction*(8.05f+2.05f*anchor);
        p->brightness=.23f+((seed>>11)&31)*.007f;
        p->flash_rate=((i+i/16)&3)==1?35+((seed>>19)&31):0;
    }
}

void dl_meridian_draw_motes(float seconds,const DlMotePath paths[DL_MERIDIAN_MOTES],
                            DlMeridianMote out[DL_MERIDIAN_MOTES]){
    float t=seconds*(1.f/256.f);
    t-=floorf(t);
    for(unsigned i=0;i<DL_MERIDIAN_MOTES;++i){
        const DlMotePath *p=&paths[i];
        float across=1.26f*wave(p->phase+t*p->drift_rate);
        float light=(1.13f-fabsf(across))*2.5f;
        if(light<0)light=0;
        if(light>1)light=1;
        light=light*light*(3.f-2.f*light);
        float brightness=p->brightness;
        if(p->flash_rate){
            float flash=wave(p->phase+t*p->flash_rate);
            if(flash>0){
                flash*=flash;
                brightness+=(1.f-brightness)*flash*flash;
            }
        }
        out[i].intensity=light*brightness;
        if(out[i].intensity<DL_MOTE_CUTOFF)continue;
        float sway=wave(p->sway+t*p->sway_rate);
        float eddy=wave(p->eddy+t*p->eddy_rate);
        float v=p->center+across*p->half_width;
        float x=p->along+.088f*sway-(.255f/1.065025f)*v;
        float y=v+.255f*x;
        float d=p->depth+.13f*eddy;
        float scale=1.f+d*(1.f/19.82f);
        out[i].position=(DlVec3){x*scale-d*(7.3f/19.82f),
                                7.28f+y*scale-d*(13.57f/19.82f),-9.18f+d};
    }
}

void dl_meridian_motes(float seconds, DlMeridianMote out[DL_MERIDIAN_MOTES]) {
    /* Weight the two broad shafts more heavily. The same tiny sequence
     * on every call keeps sampling independent of frame rate and camera. */
    static const uint8_t slot[] = {2, 5, 1, 3, 6, 2, 0, 5, 2, 4, 5, 7, 1, 6, 3, 2};
    float t = seconds * (1.0f/256.0f);
    t -= floorf(t);
    uint32_t seed = 718;
    for (unsigned i = 0; i < DL_MERIDIAN_MOTES; ++i) {
        const DlMoonShaft *shaft = &dl_meridian_shafts[slot[i % 16]];
        seed = seed * 1664525u + 1013904223u;
        float along = ((seed >> 24) - 127.5f) * (1.0f/128.0f) * shaft->chord;
        float phase = ((seed >> 16) & 255) * (1.0f/256.0f);
        float drift = wave(phase + t*(8 + ((seed >> 8) & 7)));
        float across = 1.26f * drift;

        seed = seed * 1664525u + 1013904223u;
        float sway = wave((seed >> 24)*(1.0f/256.0f) + t*(6 + ((seed >> 5) & 7)));
        float eddy = wave(((seed >> 16) & 255)*(1.0f/256.0f) + t*(5 + ((seed >> 8) & 7)));
        /* Offset perpendicular to the sloping shaft. Keep the depth anchor
         * fixed as the grain moves in and out of the illuminated strip. */
        float v = shaft->center + across * shaft->half_width;
        float x = along + .088f*sway - (.255f/1.065025f)*v;
        float y = v + .255f*x;
        float anchor = shaft->center * (1.0f/1.065025f) + .255f*along;
        float fraction = (((i*37) & 63) + .5f) * (1.0f/64.0f);
        float d = 1.4f + fraction*(8.05f + 2.05f*anchor) + .13f*eddy;
        float scale = 1.0f + d*(1.0f/19.82f);
        out[i].position = (DlVec3){x*scale - d*(7.3f/19.82f),
                                   7.28f + y*scale - d*(13.57f/19.82f),
                                   -9.18f + d};

        float light = (1.13f - fabsf(across))*2.5f;
        if (light < 0) light = 0;
        if (light > 1) light = 1;
        light = light*light*(3.0f-2.0f*light);
        float brightness = .23f + ((seed >> 11) & 31)*.007f;
        if (((i + i/16) & 3) == 1) {
            /* Only a few mica flakes turn a bright face toward the viewer. */
            float flash = wave(phase + t*(35 + ((seed >> 19) & 31)));
            if (flash > 0) {
                flash *= flash;
                brightness += (1.0f-brightness)*flash*flash;
            }
        }
        out[i].intensity = light * brightness;
    }
}
