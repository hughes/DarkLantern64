#ifndef DL_MERIDIAN_SPARSE_H
#define DL_MERIDIAN_SPARSE_H

#include <stdbool.h>
#include <stdint.h>
#include <string.h>
#include "meridian_sparse_data.h"

/* The loader checks size and CRC before publishing this aligned DFS blob.
 * The descriptor holds a 9-bit count and a 23-bit patch index. Separate
 * arrays keep every color naturally aligned at three bytes per patch.
 * One state applies a solo. Three apply solo A, solo B and their correction. */
static inline bool dl_sparse_apply(const void *data,unsigned tile,const unsigned states[3],
                                   unsigned count,uint16_t *out){
    const uint32_t *table=data;
    uint32_t ranges[3],any=0;
    for(unsigned i=0;i<count;++i){
        ranges[i]=table[states[i]*ARCHIVE_TILES+tile];
        any|=ranges[i];
    }
    if(!any)return false;
    const uint16_t *colors=(const uint16_t *)(table+DL_SPARSE_STATES*ARCHIVE_TILES);
    const uint8_t *indices=(const uint8_t *)(colors+DL_SPARSE_PATCHES);
    memcpy(out,archive_full[tile],256*sizeof *out);
    for(unsigned i=0;i<count;++i){
        unsigned first=ranges[i]&0x7fffffu,end=first+(ranges[i]>>23);
        for(unsigned j=first;j<end;++j)out[indices[j]]=colors[j];
    }
    return true;
}

#endif
