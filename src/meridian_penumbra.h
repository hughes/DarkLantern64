#ifndef DL_MERIDIAN_PENUMBRA_H
#define DL_MERIDIAN_PENUMBRA_H

#include <math.h>
#include <stdint.h>

/* One 32x32 IA8 image. The four 16x16 cells run from contact to diffuse.
 * I controls the blue-violet edge color, A the occlusion. Transparent
 * borders keep the RDP's bilinear footprint inside each cell. */
enum { MOON_BOOT, MOON_LEG, MOON_COAT, MOON_HEAD };

static inline uint8_t moon_soft_texel(unsigned x,unsigned y){
    static const float core[]={.72f,.37f,.18f,.04f};
    unsigned band=(y>>4)*2+(x>>4);
    float u=(float)(x&15)-7.5f;
    float v=fmaxf(0.f,fabsf((float)(y&15)-7.5f)-3.75f)*2;
    float r=sqrtf(u*u+v*v)/7.5f;
    float t=fminf(1.f,fmaxf(0.f,(r-core[band])/(1.f-core[band])));
    float edge=t*t*(3.f-2.f*t);
    unsigned tint=(unsigned)(2.5f+13.f*edge);
    unsigned alpha=(unsigned)(15.5f-15.f*edge);
    return (uint8_t)((tint<<4)|alpha);
}

/* The cone widens with the actual height of each posed endpoint.
 * Retain solid contact and reduce coverage as the shadow spreads. */
static inline float moon_soft_radius(float radius,float height){
    return radius+.006f+.077f*fmaxf(0.f,height);
}
static inline unsigned moon_soft_opacity(unsigned alpha,float height){
    return (unsigned)(alpha*fmaxf(0.f,1.f-.17f*fmaxf(0.f,height)));
}
#endif
