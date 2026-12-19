#ifndef DL_MERIDIAN_SHADOW_H
#define DL_MERIDIAN_SHADOW_H
#include <math.h>
#include <stdint.h>
#include "meridian_shadow_data.h"

/* Sector zero faces down the west aisle at the atlas calibration point.
 * Camera rotation is deliberately absent. An angle tracks the *light*. */
static inline unsigned moon_heading(float yaw,float dx,float dz){
    float relative=yaw-atan2f(dx,dz)+DL_ATLAS_LIGHT_YAW-3.141592654f;
    return (unsigned)(int)roundf(relative*1.273239545f)&7u;
}

static inline unsigned moon_walk_phase(float distance,float stride){
    float cycle=distance/stride;
    return (unsigned)((cycle-floorf(cycle))*2048)&2047u;
}

static inline const uint8_t *moon_sprite(const uint8_t *data,unsigned sector,unsigned phase){
    unsigned nearest=((phase*DL_ATLAS_PHASES+1024)>>11)%DL_ATLAS_PHASES;
    return data+(DL_ATLAS_PHASES*sector+nearest)*1024;
}

static inline const uint8_t *moon_palette(const uint8_t *data,unsigned sector,unsigned phase,uint16_t *out){
    const uint8_t *ids=data+DL_ATLAS_CI8_OFFSET+sector*(2048+256*DL_ATLAS_PHASES);
    /* 2048 ticks per cycle, independent of the number of baked samples. */
    unsigned scaled=phase*DL_ATLAS_PHASES;
    unsigned a=scaled>>11,b=(a+1)%DL_ATLAS_PHASES,w=scaled&2047;
    const uint8_t *rows=ids+2048;
    for(int i=0;i<256;++i,rows+=DL_ATLAS_PHASES){
        unsigned alpha=(rows[a]*(2048-w)+rows[b]*w+1024)>>11;
        out[i]=(uint16_t)(0xff00|alpha); /* IA16, intensity unused */
    }
    return ids;
}
#endif
