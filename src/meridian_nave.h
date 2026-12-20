#ifndef DL_MERIDIAN_NAVE_H
#define DL_MERIDIAN_NAVE_H

#include <stdbool.h>
#include <stdint.h>
#include <stddef.h>

/* The other ten fixtures must stay at full power. Any other arrangement
 * uses the ordinary detail evaluator, including uniform room fades. */
static inline int dl_nave_state(unsigned surface,const uint8_t levels[12]){
    if(surface!=MERIDIAN_NAVE_SURFACE_0&&surface!=MERIDIAN_NAVE_SURFACE_1)return -1;
    for(unsigned i=0;i<12;++i)
        if(i!=5&&i!=9&&levels[i]!=4)return -1;
    return 2*(5*levels[5]+levels[9])+(surface==MERIDIAN_NAVE_SURFACE_1);
}

static inline bool dl_nave_index(const uint16_t *data,size_t bytes,const uint8_t units[2][16],
                                 const uint16_t *rows[50][16]){
    _Static_assert(MERIDIAN_NAVE_DIRECTORY_BYTES==50*4,"Unexpected nave directory");
    size_t pos=MERIDIAN_NAVE_DIRECTORY_BYTES;
    if(bytes<pos+512)return false;
    for(unsigned entry=0;entry<50;++entry){
        unsigned mask=data[2*entry];
        if(pos!=MERIDIAN_NAVE_DIRECTORY_BYTES+8u*data[2*entry+1])return false;
        for(unsigned page=0;page<16;++page){
            rows[entry][page]=NULL;
            if(!(mask&(1u<<page)))continue;
            unsigned n=units[entry&1][page];
            if(!n||n>64||pos+8*n>bytes-512)return false;
            rows[entry][page]=data+pos/2;
            pos+=8*n;
        }
    }
    /* Every TLUT transfer reads 512 bytes, including the shortest row. */
    return pos+512==bytes;
}
#endif
