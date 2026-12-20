#ifndef DL_MERIDIAN_DETAIL_PALETTE_H
#define DL_MERIDIAN_DETAIL_PALETTE_H

#include <stdbool.h>
#include <stdint.h>
#include <string.h>

typedef struct { uint16_t r,g,b,changed; } DlDetailGain;

/* Once the page CRC has been checked its lighting references can be
 * resolved in place. The compact form fits in the original texel array. */
typedef struct {
    uint8_t index[256];
    uint32_t used[8];
    unsigned count;
} DlDetailMap;

static inline void dl_detail_map(DlDetailMap *out,const uint16_t palette[256],
                                 const uint16_t texel[256],const uint8_t *indices){
    DlDetailMap map={0};
    unsigned n=256;
    while(n&&palette[n-1]==1)--n;
    map.count=n;
    for(unsigned i=0;i<n;++i){
        unsigned k=indices[texel[i]];
        map.index[i]=k;
        map.used[k>>5]|=1u<<(k&31);
    }
    *out=map;
}

static inline bool dl_detail_affected(const DlDetailMap *map,const uint32_t changed[8]){
    for(unsigned i=0;i<8;++i)if(map->used[i]&changed[i])return true;
    return false;
}

/* Return ceil(current * 2048 / base). Rounding the reciprocal down
 * loses at most 31/1024 of one Q11 unit, less than the smallest nonzero
 * remainder (1/31). The final ceiling therefore remains exact. */
static inline unsigned dl_detail_gain(unsigned base,unsigned current){
#define DL_RECIP(n) ((1u<<21)/(n))
    static const uint32_t inverse[32]={
        0,DL_RECIP(1),DL_RECIP(2),DL_RECIP(3),DL_RECIP(4),DL_RECIP(5),DL_RECIP(6),DL_RECIP(7),
        DL_RECIP(8),DL_RECIP(9),DL_RECIP(10),DL_RECIP(11),DL_RECIP(12),DL_RECIP(13),DL_RECIP(14),DL_RECIP(15),
        DL_RECIP(16),DL_RECIP(17),DL_RECIP(18),DL_RECIP(19),DL_RECIP(20),DL_RECIP(21),DL_RECIP(22),DL_RECIP(23),
        DL_RECIP(24),DL_RECIP(25),DL_RECIP(26),DL_RECIP(27),DL_RECIP(28),DL_RECIP(29),DL_RECIP(30),DL_RECIP(31)
    };
#undef DL_RECIP
    base&=31;
    return base?((current&31)*inverse[base]+1023)>>10:2048;
}

static inline bool dl_detail_changes(DlDetailGain gains[256],const uint16_t *full,const uint16_t *lit,
                                     uint32_t *mask){
    bool changed=false;
    for(unsigned i=0;i<256;++i){
        unsigned old=full[i],now=lit[i];
        gains[i].changed=old!=now;
        if(old==now)continue;
        changed=true;
        if(mask)mask[i>>5]|=1u<<(i&31);
        gains[i].r=dl_detail_gain(old>>11,now>>11);
        gains[i].g=dl_detail_gain(old>>6,now>>6);
        gains[i].b=dl_detail_gain(old>>1,now>>1);
    }
    return changed;
}

static inline bool dl_detail_gains(DlDetailGain gains[256],const uint16_t *full,const uint16_t *lit){
    return dl_detail_changes(gains,full,lit,NULL);
}

/* The page cooker pads with opaque black. Actual black entries are
 * invariant too. Initialise the whole suffix once on bank reassignment
 * so even a full 256-entry TLUT upload remains byte-for-byte identical. */
static inline unsigned dl_detail_prefix(uint16_t *out,const uint16_t *source){
    unsigned n=256;
    while(n&&source[n-1]==1)--n;
    if(n<256)memcpy(out+n,source+n,(256-n)*sizeof *out);
    return n;
}

static inline void dl_detail_relight(uint16_t *out,const uint16_t *source,const uint16_t *texel,
                                    const uint8_t *indices,const DlDetailGain *gains,unsigned n){
    for(unsigned i=0;i<n;++i){
        const DlDetailGain *k=&gains[indices[texel?texel[i]:i]];
        unsigned code=source[i];
        if(k->changed){
            /* The upward error is <31/2048 of a channel step, below
             * 1/62, the nearest any non-tie can get to a half step.
             * Exact ties still round up as they did with Q15. */
            unsigned r=((code>>11)*k->r+1024)>>11;
            unsigned g=(((code>>6)&31)*k->g+1024)>>11;
            unsigned b=(((code>>1)&31)*k->b+1024)>>11;
            code=(r<<11)|(g<<6)|(b<<1)|1;
        }
        out[i]=code;
    }
}

#endif
