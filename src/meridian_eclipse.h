#ifndef DL_MERIDIAN_ECLIPSE_H
#define DL_MERIDIAN_ECLIPSE_H

#include <stdint.h>

/* Night grades at blackout. Zero preserves the original exposure, one is
 * Midnight and two is Eclipse. The light controls remain independent. */
static inline uint16_t dl_eclipse_ci8(uint16_t x, unsigned grade) {
    unsigned r=x>>11, g=(x>>6)&31, b=(x>>1)&31;
    unsigned y=(r+2*g+b+2)>>2;
    if (!grade || y>=10) return x;

    /* Q6 smoothstep between luma codes 2 and 10, truncated before applying
     * the per-channel gains. Keep bright moonlight and glass unchanged. */
    unsigned t=y>2 ? y-2 : 0;
    unsigned v=t*t*(12-t)/4;
    unsigned k=grade==1 ? 36 : 19;
    r=(r*(k+(64-k)*v/64)+32)>>6;
    g=(g*(k+6+(58-k)*v/64)+32)>>6;
    b=(b*(k+19+(45-k)*v/64)+32)>>6;
    return (uint16_t)((r<<11)|(g<<6)|(b<<1)|(x&1));
}

/* Packed Tiny3D RGBA. Preserve fog alpha and apply the static trim tint
 * once to the source color so repeated frames cannot accumulate changes. */
static inline uint32_t dl_eclipse_rgba(uint32_t x, unsigned grade) {
    if (!grade) return x;
    uint32_t r=((x>>24)*(grade==1 ? 102 : 43)+128)>>8;
    uint32_t g=(((x>>16)&255)*(grade==1 ? 133 : 67)+128)>>8;
    uint32_t b=(((x>>8)&255)*(grade==1 ? 187 : 115)+128)>>8;
    return (r<<24)|(g<<16)|(b<<8)|(x&255);
}

/* Mix the quantized endpoints in quarter steps. Red and blue have enough
 * space between them for two extra bits each, including the rounding bias. */
static inline uint16_t dl_eclipse_mix_ci8(uint16_t x, unsigned grade, unsigned strength) {
    if (!strength || !grade) return x;
    uint16_t y=dl_eclipse_ci8(x,grade);
    if (strength>=4) return y;
    uint32_t rb=(x&0xf83eu)*(4-strength)+(y&0xf83eu)*strength+0x1004u;
    uint32_t g=(x&0x07c0u)*(4-strength)+(y&0x07c0u)*strength+0x0080u;
    return (uint16_t)(((rb>>2)&0xf83eu)|((g>>2)&0x07c0u)|(x&1));
}

static inline uint32_t dl_eclipse_mix_rgba(uint32_t x, unsigned grade, unsigned strength) {
    if (!strength || !grade) return x;
    uint32_t y=dl_eclipse_rgba(x,grade);
    if (strength>=4) return y;
    uint32_t rb=((x>>8)&0xff00ffu)*(4-strength)+((y>>8)&0xff00ffu)*strength+0x20002u;
    uint32_t g=((x>>16)&255)*(4-strength)+((y>>16)&255)*strength+2;
    return (((rb>>2)&0xff00ffu)<<8)|((g>>2)<<16)|(x&255);
}

/* Each lamp is in quarter steps. A single fully lit fixture suppresses
 * the grade even if all other fixtures have been extinguished. */
static inline unsigned dl_eclipse_strength(const uint8_t *levels, unsigned count) {
    unsigned brightest=0;
    for (unsigned i=0; i<count; ++i) {
        if (levels[i]>=4) return 0;
        if (levels[i]>brightest) brightest=levels[i];
    }
    return 4-brightest;
}

#endif
