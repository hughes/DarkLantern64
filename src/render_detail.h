#ifndef DL_RENDER_DETAIL_H
#define DL_RENDER_DETAIL_H
#include <stdbool.h>
#include <stdint.h>

/* Pick two distinct sprites from the last frame's visible surfaces. A
 * little hysteresis keeps adjacent materials from swapping at a doorway. */
enum { DL_DETAIL_SLOTS=2, DL_DETAIL_LEVELS=16, DL_DETAIL_TEXTURES=64 };
typedef struct { int texture; unsigned weight; } DlDetailSlot;

static inline void dl_detail_select(const float scores[DL_DETAIL_TEXTURES],
                                    const DlDetailSlot slots[DL_DETAIL_SLOTS],int wanted[DL_DETAIL_SLOTS]){
    float best[DL_DETAIL_SLOTS]={0};
    for(int i=0;i<DL_DETAIL_SLOTS;++i)wanted[i]=-1;
    for(int t=0;t<DL_DETAIL_TEXTURES;++t){
        float score=scores[t];
        if(score<=0)continue;
        for(int i=0;i<DL_DETAIL_SLOTS;++i)if(slots[i].texture==t)score*=1.25f;
        for(int i=0;i<DL_DETAIL_SLOTS;++i)if(score>best[i]){
            for(int j=DL_DETAIL_SLOTS-1;j>i;--j){
                best[j]=best[j-1];wanted[j]=wanted[j-1];
            }
            best[i]=score;wanted[i]=t;
            break;
        }
    }
}

/* A departing page retains its slot until the last blend has been shown.
 * Reversing direction is a single step at the current exposure. */
static inline void dl_detail_step(DlDetailSlot *slot,bool selected){
    if(selected){
        if(slot->weight<DL_DETAIL_LEVELS)++slot->weight;
    }else{
        if(slot->weight)--slot->weight;
        if(!slot->weight)slot->texture=-1;
    }
}

/* Opaque RGBA5551. The red and blue fields are ten bits apart, so the
 * four-bit weight and rounding fit without carrying into the next lane. */
static inline uint16_t dl_detail_pixel(unsigned low,unsigned high,unsigned weight){
    const unsigned rb=0xf83e,g=0x07c0,inv=DL_DETAIL_LEVELS-weight;
    return (uint16_t)(((((low&rb)*inv+(high&rb)*weight+0x4010)>>4)&rb)|
                      ((((low&g)*inv+(high&g)*weight+0x200)>>4)&g)|1u);
}

static inline void dl_detail_row(uint16_t *output,const uint16_t *low,const uint16_t *next,const uint16_t *high,
                                 unsigned width,unsigned weight,bool double_width){
    /* Restore the resident samples at even coordinates. Odd coordinates
     * interpolate across the wrapping edge as well as inside the tile. */
    for(unsigned x=0;x<width;++x){
        unsigned index=double_width?x/2:x;
        uint16_t base=low[index];
        if(next)base=dl_detail_pixel(base,next[index],8);
        if(double_width&&(x&1))base=dl_detail_pixel(base,low[x+1==width?0:index+1],8);
        output[x]=dl_detail_pixel(base,high[x],weight);
    }
}
#endif
