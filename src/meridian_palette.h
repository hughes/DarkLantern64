#ifndef DL_MERIDIAN_PALETTE_H
#define DL_MERIDIAN_PALETTE_H
#include <stdint.h>
#include <stdbool.h>
#include <string.h>
#include "archive_data.h"

/* Three independent 16-bit lanes fit in one VR4300 register. Each channel
 * stays within [2,16386], including the bias for rounding to Q12, so even
 * simultaneous light changes cannot carry or borrow across lanes. */
typedef struct {
    uint64_t energy[256];
    uint16_t color[256],solo[256];
    uint8_t dim[CHAMBER_GROUPS];
    uint32_t key,solo_key;
} DlChamberPalette;

static inline uint32_t chamber_key(const uint8_t *levels,unsigned count){
    uint32_t key=0;
    for(unsigned i=0;i<count;++i)key=5*key+levels[i];
    return key+1; /* zero denotes a never-used cache */
}

static inline uint16_t chamber_rgb(uint64_t energy){
    unsigned r=archive_channel[(energy>>34)&8191];
    unsigned g=archive_channel[(energy>>18)&8191];
    unsigned b=archive_channel[(energy>>2)&8191];
    return (r<<11)|(g<<6)|(b<<1)|1;
}

static inline const uint16_t *chamber_palette(DlChamberPalette *cache,unsigned tile,
                                               const uint8_t *levels,unsigned count,uint32_t key){
    /* These endpoints never need a writable palette. Leave the intermediate
     * cache and its matching dimmer state intact for the next mixed setting. */
    if(key==1)return archive_dark[tile];
    if(key==(count==1?5u:CHAMBER_FULL_KEY))return archive_full[tile];
    if(cache->key==key)return cache->color;
    if(cache->solo_key==key)return cache->solo;
    unsigned unit=count==1?1:(CHAMBER_FULL_KEY-1)/4;
    unsigned step=levels[0];
    if(key==1+step*unit)return archive_uniform[3*tile+step-1];
    unsigned affected[2],num=0;
    for(unsigned i=0;i<count;++i)if(levels[i]!=4){
        if(num==2){++num;break;}
        affected[num++]=i;
    }
    if(num<=2){
        memcpy(cache->solo,archive_full[tile],sizeof cache->solo);
        for(unsigned s=0;s<num;++s){
            unsigned group=tile*CHAMBER_GROUPS+affected[s],dim=4-levels[affected[s]];
            unsigned end=num==1?archive_solo_end[group]:archive_pair_end[group];
            unsigned other=num==1?group:tile*CHAMBER_GROUPS+affected[1-s];
            unsigned peer=archive_offset[other];
            bool paired=num==2&&peer<archive_offset[other+1];
            for(unsigned j=archive_offset[group];j<end;++j){
                uint64_t term=archive_response[j];
                unsigned idx=term>>48;
                uint64_t q=archive_radiance[tile][idx]-term*dim;
                if(paired){
                    /* A missing term maps to ordinal zero. Check the index
                     * before using it. Both terms may cross together. */
                    unsigned index=peer+archive_ordinal[other*256+idx];
                    uint64_t other_term=archive_response[index];
                    if((other_term>>48)==idx){
                        if(s&&index<archive_pair_end[other])continue;
                        q-=other_term*(4-levels[affected[1-s]]);
                    }
                }
                cache->solo[idx]=chamber_rgb(q);
            }
        }
        cache->solo_key=key;
        return cache->solo;
    }
    if(!cache->key){
        memcpy(cache->color,archive_full[tile],sizeof cache->color);
        memcpy(cache->energy,archive_radiance[tile],sizeof cache->energy);
    }
    const uint32_t *offset=archive_offset+tile*CHAMBER_GROUPS;
    unsigned changed=0,last=0;
    for(unsigned i=0;i<count;++i)
        if(4-levels[i]!=cache->dim[i]&&offset[i]!=offset[i+1]){++changed;last=i;}
    if(changed==1){
        /* A dimmer step touches only non-zero terms of this lamp. Avoid
         * scanning all other colors and quantize while the entry is hot. */
        int delta=cache->dim[last]+levels[last]-4;
        cache->dim[last]=4-levels[last];
        for(unsigned j=offset[last];j<offset[last+1];++j){
            uint64_t term=archive_response[j];
            unsigned index=term>>48;
            uint64_t q=cache->energy[index];
            if(delta==1)q+=term;
            else if(delta==-1)q-=term;
            else q+=term*delta;
            /* The unused high lane carries the index and is never decoded. */
            cache->energy[index]=q;
            cache->color[index]=chamber_rgb(q);
        }
        cache->key=key;
        return cache->color;
    }
    for(unsigned i=0;i<count;++i){
        int dim=4-levels[i],delta=dim-cache->dim[i];
        if(!delta)continue;
        cache->dim[i]=dim;
        for(unsigned j=offset[i];j<offset[i+1];++j){
            uint64_t term=archive_response[j];
            cache->energy[term>>48]-=term*delta;
        }
    }
    if(changed)for(unsigned i=0;i<archive_active[tile];++i)
        cache->color[i]=chamber_rgb(cache->energy[i]);
    cache->key=key;
    return cache->color;
}

#endif
