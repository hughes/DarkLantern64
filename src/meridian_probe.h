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

static inline bool dl_probe_mix(DlProbeMix *mix,unsigned panel,const DlLight *lamp,bool open){
    float fx=lamp->position.x-PROBE_X,fz=lamp->position.z-PROBE_Z;
    const uint16_t *table=probe_lookup[panel];
    unsigned gate=open?table[PROBE_W*PROBE_H]:0;
    mix->gate=probe_rgb[gate];
    bool inside=fx>=-1&&fx<=PROBE_W&&fz>=-1&&fz<=PROBE_H&&lamp->intensity>0;
    if(!inside&&!gate)return false;
    if(!inside)fx=fz=0;
    int x=(int)floorf(fx),z=(int)floorf(fz);
    float u=fx-x,v=fz-z;
    /* Only the ground floor and the raised north landing are sampled.
     * Fade out on the upper gallery instead of lighting the room below. */
    float rise_x=fminf(1,fmaxf(0,4-fabsf(lamp->position.x)));
    float rise_z=fminf(1,fmaxf(0,-6-lamp->position.z));
    float h=lamp->position.y-(.53f+.54f*rise_x*rise_z);
    float gain=inside?fminf(1.4f,lamp->intensity/3.8f)*fmaxf(0,1-fabsf(h)*.85f):0;
    bool active=gate!=0;
    for(unsigned k=0;k<4;++k){
        int col=x+(k&1),row=z+(k>>1);
        unsigned id=(unsigned)col<PROBE_W&&(unsigned)row<PROBE_H?table[row*PROBE_W+col]:0;
        mix->sample[k]=probe_rgb[id];
        mix->weight[k]=(unsigned)(256*gain*((k&1)?u:1-u)*((k&2)?v:1-v)+.5f);
        active|=id&&mix->weight[k];
    }
    return active;
}

static inline uint32_t dl_probe_color(const DlProbeMix *m,unsigned index){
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
