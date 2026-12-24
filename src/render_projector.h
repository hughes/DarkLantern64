#ifndef DARKLANTERN_RENDER_PROJECTOR_H
#define DARKLANTERN_RENDER_PROJECTOR_H

#include "game.h"
#include "animation.h"
#include <math.h>

/* One coordinate system for glass, dust and bone shadows. The light
 * travels in parallel from position to target. Its horizontal cross
 * section is a rectangle measured in metres at every height. */
typedef struct {
    const DlProjector *light;
    DlVec3 rise;
    float fx, fz, inv_rise, inv_width, inv_height, slope;
} DlProjectorBasis;

static inline DlProjectorBasis dl_projector_basis(const DlProjector *p){
    float x=p->target.x-p->position.x,z=p->target.z-p->position.z;
    float length=sqrtf(x*x+z*z),rise=p->position.y-p->target.y;
    DlProjectorBasis b={p,{-x,rise,-z},0,1,1/rise,1/p->width,1/p->height,length/rise};
    if(length>1.e-5f){b.fx=x/length;b.fz=z/length;}
    return b;
}

/* u goes across the footprint. v runs from near to far along the
 * horizontal projection of the beam. h is 0 at the receiver, 1 at the source. */
static inline DlVec3 dl_projector_point(const DlProjectorBasis *b,float u,float v,float h){
    DlVec3 point=b->light->target;
    float x=(u-.5f)*b->light->width,z=(v-.5f)*b->light->height;
    point.x+=b->fz*x+b->fx*z+h*b->rise.x;
    point.y+=h*b->rise.y;
    point.z+=b->fz*z-b->fx*x+h*b->rise.z;
    return point;
}

static inline DlVec3 dl_projector_land(const DlProjectorBasis *b,DlVec3 point){
    float h=(point.y-b->light->target.y)*b->inv_rise;
    point.x-=h*b->rise.x;
    point.z-=h*b->rise.z;
    point.y=b->light->target.y;
    return point;
}

/* On a horizontal receiver, reciprocal view distance changes by at most
 * 1/(eye height * focal length) per screen row. Allow 1.5 rows of depth
 * error between independently quantized triangles. Bound the bias at low
 * eye heights and retain a few depth steps when looking down from above. */
static inline float dl_projector_depth_bias(float depth_scale,float focal_pixels,float eye_height){
    float bias=1.5f*depth_scale/(focal_pixels*fmaxf(.80f,eye_height));
    return fminf(48.f/16384.f,fmaxf(8.f/16384.f,bias));
}

/* The RDP adds into the stored RGB without saturating. Budget at most
 * 12/32 of full scale per pool, leaving 20/32 for the lit surface.
 * Apply fog and feathering after the limit so bright panes still fade. */
static inline float dl_projector_floor_gain(float power,float fade){
    return fminf(96.f,88.f*power)*fade;
}

static inline DlVec2 dl_projector_uv(const DlProjectorBasis *b,DlVec3 point){
    DlVec3 q=dl_projector_land(b,point);
    float x=q.x-b->light->target.x,z=q.z-b->light->target.z;
    DlVec2 uv={.5f+(b->fz*x-b->fx*z)*b->inv_width,.5f+(b->fx*x+b->fz*z)*b->inv_height};
    return uv;
}

static inline bool dl_projector_intersects(const DlProjectorBasis *b,DlVec3 center,float radius){
    if(center.y+radius<b->light->target.y||center.y-radius>b->light->position.y)return false;
    DlVec2 uv=dl_projector_uv(b,center);
    /* Projection stretches the longitudinal axis of a bounding sphere. */
    return fabsf(uv.u-.5f)<=.5f+radius*b->inv_width&&
           fabsf(uv.v-.5f)<=.5f+radius*b->inv_height*sqrtf(1+b->slope*b->slope);
}

/* Trim a caster's centre line to the light volume before packing it. A
 * short limb can project for many metres along a grazing light, so just
 * testing its endpoints or midpoint would lose the shadow or wrap s16. */
static inline bool dl_projector_clip_axis(float a,float b,float *enter,float *leave){
    if((a<0&&b<0)||(a>1&&b>1))return false;
    if(a<0||a>1){
        float t=((a<0?0.f:1.f)-a)/(b-a);
        if(t>*enter)*enter=t;
    }
    if(b<0||b>1){
        float t=((b<0?0.f:1.f)-a)/(b-a);
        if(t<*leave)*leave=t;
    }
    return *enter<=*leave;
}

static inline bool dl_projector_clip(DlVec2 *a,DlVec2 *b,float *ha,float *hb,float rise){
    float enter=0,leave=1;
    if(!dl_projector_clip_axis(*ha/rise,*hb/rise,&enter,&leave)||
       !dl_projector_clip_axis(a->u,b->u,&enter,&leave)||
       !dl_projector_clip_axis(a->v,b->v,&enter,&leave))return false;
    if(enter>0||leave<1){
        float du=b->u-a->u,dv=b->v-a->v,dh=*hb-*ha;
        b->u=a->u+leave*du;b->v=a->v+leave*dv;*hb=*ha+leave*dh;
        a->u+=enter*du;a->v+=enter*dv;*ha+=enter*dh;
    }
    return true;
}

static inline float dl_projector_edge(const DlProjector *p,float u,float v){
    float x=fabsf(u-.5f),y=fabsf(v-.5f);
    float t=p->transmission?8*(.5f-(x>y?x:y)):2*(1-4*(x*x+y*y));
    return t<=0?0:t>=1?1:t;
}

/* Three independent lanes. Four subtexel weights sum to 16, so a
 * channel is at most 31 * 16 = 496 and fits in nine bits. */
static inline uint32_t dl_projector_lanes(uint16_t texel){
    if(!(texel&1))return 0;
    return ((uint32_t)(texel>>11)<<18)|((uint32_t)((texel>>6)&31)<<9)|((texel>>1)&31);
}

/* Hold the full interpolation result in eight bytes. A clear pane uses
 * one in each lane, so tint and edge falloff work the same in both modes. */
typedef struct { uint32_t rgb; float gain; } DlProjectorTap;
static inline DlProjectorTap dl_projector_tap(const DlProjectorBasis *b,float u,float v){
    const DlProjector *p=b->light;
    float a=dl_projector_edge(p,u,v);
    if(!(a>0))return (DlProjectorTap){0};
    if(!p->transmission)return (DlProjectorTap){(1u<<18)|(1u<<9)|1u,a};
    unsigned s=(unsigned)(u*(DL_PROJECTOR_SIZE-1)*4);
    unsigned t=(unsigned)(v*(DL_PROJECTOR_SIZE-1)*4);
    const uint16_t *q=p->transmission+(t>>2)*DL_PROJECTOR_SIZE+(s>>2);
    unsigned i=s&3,j=t&3;
    uint32_t top=dl_projector_lanes(q[0])*(4-i)+dl_projector_lanes(q[1])*i;
    uint32_t bottom=dl_projector_lanes(q[DL_PROJECTOR_SIZE])*(4-i)+dl_projector_lanes(q[DL_PROJECTOR_SIZE+1])*i;
    return (DlProjectorTap){top*(4-j)+bottom*j,a*(1.f/(31*16))};
}

static inline DlVec3 dl_projector_tint(DlVec3 color,DlProjectorTap tap){
    return (DlVec3){color.x*(tap.rgb>>18)*tap.gain,color.y*((tap.rgb>>9)&511)*tap.gain,
                    color.z*(tap.rgb&511)*tap.gain};
}

/* RGB after edge falloff and glass, before the door-controlled intensity. */
static inline DlVec3 dl_projector_sample(const DlProjectorBasis *b,float u,float v){
    return dl_projector_tint(b->light->color,dl_projector_tap(b,u,v));
}

/* Fit one capsule per rigidly skinned part, using only vertices actually
 * influenced by that bone. This covers carried geometry and alternate
 * costumes without encoding any joint names, indices or scene positions. */
typedef struct { DlVec3 a,b; float radius; } DlProjectorLimb;
static inline void dl_projector_limbs(const DlMesh *mesh,DlProjectorLimb *limbs){
    const DlAnimationAsset *rig=mesh->animation;
    for(unsigned i=0;i<rig->bone_count;++i)limbs[i].radius=0;
    for(int v=0;v<mesh->vertex_count;++v){
        DlProjectorLimb *l=&limbs[rig->vertex_bones[v]];
        DlVec3 p=mesh->vertices[v];
        if(!l->radius){l->a=l->b=p;l->radius=1;continue;}
        if(p.x<l->a.x)l->a.x=p.x;
        if(p.y<l->a.y)l->a.y=p.y;
        if(p.z<l->a.z)l->a.z=p.z;
        if(p.x>l->b.x)l->b.x=p.x;
        if(p.y>l->b.y)l->b.y=p.y;
        if(p.z>l->b.z)l->b.z=p.z;
    }
    for(unsigned i=0;i<rig->bone_count;++i){
        DlProjectorLimb *l=limbs+i;
        if(!l->radius)continue;
        float x=l->b.x-l->a.x,y=l->b.y-l->a.y,z=l->b.z-l->a.z;
        float length=fmaxf(x,fmaxf(y,z));
        if(length<.002f){l->radius=0;continue;}
        float transverse=length==x?y*y+z*z:length==y?x*x+z*z:x*x+y*y;
        l->radius=fmaxf(.01f,.42f*sqrtf(transverse));
        float span=fmaxf(0,length*.5f-l->radius);
        DlVec3 mid={(l->a.x+l->b.x)*.5f,(l->a.y+l->b.y)*.5f,(l->a.z+l->b.z)*.5f};
        l->a=l->b=mid;
        if(length==y){l->a.y-=span;l->b.y+=span;}
        else if(length==x){l->a.x-=span;l->b.x+=span;}
        else{l->a.z-=span;l->b.z+=span;}
    }
}

#endif
