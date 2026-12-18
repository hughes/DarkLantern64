#ifndef DL_MERIDIAN_METAL_H
#define DL_MERIDIAN_METAL_H

#include "game.h"
#include <math.h>

/* Project the reflected eye vector onto the direction from the armillary
 * to the rose (0, 5.4, -7.8). A cosine coordinate is continuous across
 * every facet, including the seam at the end of a ring. */
static inline int16_t dl_brass_s(DlVec3 eye,DlVec3 p,float nx,float ny,float nz){
    float x=eye.x-p.x,y=eye.y-p.y,z=eye.z-p.z;
    float scale=2*(nx*x+ny*y+nz*z);
    float ry=scale*ny-y,rz=scale*nz-z;
    float cosine=(.56921f*ry-.82219f*rz)/sqrtf(x*x+y*y+z*z+.000001f);
    return (int16_t)(496.5f+464.f*cosine);
}
#endif
