#ifndef DL_MERIDIAN_BLOOM_H
#define DL_MERIDIAN_BLOOM_H
#include <stdbool.h>
#include <stdint.h>

enum { DL_GLOW_GLASS=1, DL_GLOW_LAMPS=2, DL_GLOW_SUN=4, DL_GLOW_GLINT=8,
       DL_GLOW_MICA=16, DL_GLOW_COUNT=5, DL_GLOW_ALL=(1<<DL_GLOW_COUNT)-1,
       DL_GLOW_SIZE=32 };
typedef struct { unsigned mask,selected; } DlBloom;

static inline void dl_bloom_adjust(DlBloom *state,bool master,bool next,bool toggle){
    if(master)state->mask=state->mask?0:DL_GLOW_ALL;
    if(next)state->selected=(state->selected+1)%DL_GLOW_COUNT;
    if(toggle)state->mask^=1u<<state->selected;
}
static inline const char *dl_bloom_label(unsigned which){
    static const char *const names[]={"Glass","Lamps","Sun","Glints","Mica"};
    return names[which%DL_GLOW_COUNT];
}

/* A single smooth I8 falloff, with a zero rim for bilinear filtering.
 * All five effects share this mask and tint it at the vertices. */
static inline uint8_t dl_bloom_texel(int x,int y){
    int u=x*2-31,v=y*2-31,r=u*u+v*v-2;
    if(r>=900)return 0;
    float t=(900-r)*(1.f/900);
    return (uint8_t)(255*t*t*t+.5f);
}
#endif
