#ifndef DL_MERIDIAN_PROBE_H
#define DL_MERIDIAN_PROBE_H
#include "game.h"
#include "lantern_data.h"
#include <math.h>

/* Four neighboring Cycles samples at the actual hand-lantern XZ, plus a
 * separate contribution from the north opening. Index zero means black. */
typedef struct {
    const uint8_t *sample[4], *gate;
    unsigned weight[4];
} DlProbeMix;

/* Position, height correction and interpolation are shared by every panel
 * in the frame. Only the sample IDs and gate response vary by receiver. */
typedef struct {
    unsigned index[4], weight[4];
    bool inside, open;
} DlProbeFrame;

static inline void dl_probe_prepare(DlProbeFrame *frame,const DlLight *lamp,bool open){
    float fx=lamp->position.x-PROBE_X,fz=lamp->position.z-PROBE_Z;
    bool inside=fx>=-1&&fx<=PROBE_W&&fz>=-1&&fz<=PROBE_H&&lamp->intensity>0;
    frame->open=open;
    frame->inside=inside;
    if(!inside)fx=fz=0;
    int x=(int)floorf(fx),z=(int)floorf(fz);
    float u=fx-x,v=fz-z;
    /* Only the ground floor and the raised north landing are sampled.
     * Fade out on the upper gallery instead of lighting the room below. */
    float rise_x=fminf(1,fmaxf(0,4-fabsf(lamp->position.x)));
    float rise_z=fminf(1,fmaxf(0,-6-lamp->position.z));
    float h=lamp->position.y-(.53f+.54f*rise_x*rise_z);
    float gain=inside?fminf(1.4f,lamp->intensity/3.8f)*fmaxf(0,1-fabsf(h)*.85f):0;
    for(unsigned k=0;k<4;++k){
        int col=x+(k&1),row=z+(k>>1);
        frame->index[k]=(unsigned)col<PROBE_W&&(unsigned)row<PROBE_H?row*PROBE_W+col:PROBE_W*PROBE_H;
        frame->weight[k]=(unsigned)(256*gain*((k&1)?u:1-u)*((k&2)?v:1-v)+.5f);
    }
}

static inline bool dl_probe_panel(DlProbeMix *mix,unsigned panel,const DlProbeFrame *frame){
    const uint16_t *table=probe_lookup[panel];
    unsigned gate=frame->open?table[PROBE_W*PROBE_H]:0;
    mix->gate=probe_rgb[gate];
    if(!frame->inside&&!gate)return false;
    bool active=gate!=0;
    for(unsigned k=0;k<4;++k){
        /* The extra table entry holds the gate, never an out-of-grid tap. */
        unsigned index=frame->index[k];
        unsigned id=index<PROBE_W*PROBE_H?table[index]:0;
        mix->sample[k]=probe_rgb[id];
        mix->weight[k]=frame->weight[k];
        active|=id&&mix->weight[k];
    }
    return active;
}

static inline bool dl_probe_mix(DlProbeMix *mix,unsigned panel,const DlLight *lamp,bool open){
    DlProbeFrame frame;
    dl_probe_prepare(&frame,lamp,open);
    return dl_probe_panel(mix,panel,&frame);
}

static inline uint32_t dl_probe_color(const DlProbeMix *m,unsigned index){
#if defined(DL_MERIDIAN_HYBRID) && DL_PROBE_BLACK_AT_ZERO_RED
    /* The cook verifies zero red implies black for all weighted taps.
     * The opening contributes its own RGB, including pure blue texels. */
    unsigned red=index*3;
    if(!(m->sample[0][red]|m->sample[1][red]|m->sample[2][red]|m->sample[3][red])){
        if(m->gate==probe_rgb[0])return 255u;
        const uint8_t *g=m->gate+red;
        return ((uint32_t)g[0]<<24)|(g[1]<<16)|(g[2]<<8)|255u;
    }
#endif
    uint32_t color=0;
    for(unsigned c=0;c<3;++c){
        unsigned p=index*3+c;
        unsigned v=(m->sample[0][p]*m->weight[0]+m->sample[1][p]*m->weight[1]+
                    m->sample[2][p]*m->weight[2]+m->sample[3][p]*m->weight[3]+128)>>8;
        v+=m->gate[p];
        color=(color<<8)|(v>255?255:v);
    }
    return (color<<8)|255;
}
#endif
