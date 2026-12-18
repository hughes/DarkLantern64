#ifndef DL_MERIDIAN_PALETTE_H
#define DL_MERIDIAN_PALETTE_H
#include <stdint.h>
#include <string.h>
#include "archive_data.h"

/* The sum of the missing energy is at most 4 * 4096. Integer deltas
 * remain exact across arbitrary switches, even after a tile was culled. */
typedef struct {
    uint16_t loss[256][3], color[256];
    uint8_t dim[CHAMBER_GROUPS];
    uint32_t key;
} DlChamberPalette;

static inline uint32_t chamber_key(const uint8_t *levels,unsigned count){
    uint32_t key=0;
    for(unsigned i=0;i<count;++i)key=5*key+levels[i];
    return key+1; /* zero denotes a never-used cache */
}

static inline uint16_t chamber_component(unsigned code,unsigned loss){
    return archive_channel[(4*archive_energy[code&31]-loss+2)>>2];
}

static inline const uint16_t *chamber_palette(DlChamberPalette *cache,unsigned tile,
                                               const uint8_t *levels,unsigned count,uint32_t key){
    /* These endpoints never need a writable palette. Leave the intermediate
     * cache and its matching dimmer state intact for the next mixed setting. */
    if(key==1)return archive_dark[tile];
    if(key==(count==1?5u:CHAMBER_FULL_KEY))return archive_full[tile];
    if(cache->key==key)return cache->color;
    if(!cache->key)memcpy(cache->color,archive_full[tile],sizeof cache->color);
    const uint32_t *offset=archive_offset+tile*CHAMBER_GROUPS;
    for(unsigned i=0;i<count;++i){
        int dim=4-levels[i],delta=dim-cache->dim[i];
        if(!delta)continue;
        cache->dim[i]=dim;
        for(unsigned j=offset[i];j<offset[i+1];++j){
            const uint16_t *term=archive_response[j];
            uint16_t *loss=cache->loss[term[0]];
            loss[0]+=delta*term[1];
            loss[1]+=delta*term[2];
            loss[2]+=delta*term[3];
        }
    }
    for(unsigned i=0;i<archive_active[tile];++i){
        const uint16_t *loss=cache->loss[i];
        unsigned full=archive_full[tile][i];
        unsigned r=chamber_component(full>>11,loss[0]);
        unsigned g=chamber_component(full>>6,loss[1]);
        unsigned b=chamber_component(full>>1,loss[2]);
        cache->color[i]=(r<<11)|(g<<6)|(b<<1)|1;
    }
    cache->key=key;
    return cache->color;
}

#endif
