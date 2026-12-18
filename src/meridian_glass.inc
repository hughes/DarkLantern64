/* CPU lookup of the baked window. The painted guard already occupies TMEM.
 * Light is evaluated in the existing color pass, before fog and texturing. */
#include "meridian_glass_data.h"

/* Bilinear filtering with four fractional bits on each axis. Interpolate
 * two channels together. Their largest sum is 255*256 before rounding. */
static inline uint32_t glass_lanes(uint32_t a,uint32_t b,uint32_t c,uint32_t d,
                                   unsigned u,unsigned v){
    const uint32_t mask=0x00ff00ffu;
    uint32_t top=(a&mask)*(16-u)+(b&mask)*u;
    uint32_t bottom=(c&mask)*(16-u)+(d&mask)*u;
    return ((top*(16-v)+bottom*v+0x00800080u)>>8)&mask;
}

static inline uint32_t glass_sample(DlVec3 p){
    /* Intersect the line to the moon with the rose at Z=-9.18. Each
     * coordinate spans 13 texels per metre relative to the glass centre. */
    if(p.z<=-9.18f)return 0;
    float scale=(19.82f*13)/(p.z+29);
    float x=(31.5f+7.3f*13)+(p.x-7.3f)*scale;
    float y=(31.5f+13.57f*13)+(p.y-20.85f)*scale;
    if(x<0||x>=63||y<0||y>=63)return 0;
    unsigned s=(unsigned)(16*x),t=(unsigned)(16*y);
    const uint32_t *texel=&glass_field[(t>>4)*64+(s>>4)];
    uint32_t a=texel[0],b=texel[1],c=texel[64],d=texel[65];
    unsigned u=s&15,v=t&15;
    uint32_t rb=glass_lanes(a>>8,b>>8,c>>8,d>>8,u,v);
    return (rb<<8)|glass_lanes(a,b,c,d,u,v);
}

static inline float meridian_glass_strength(DlVec3 p){
    return (glass_sample(p)&255u)*(1.f/255);
}

enum { GLASS_POINTS=sizeof glass_source/sizeof *glass_source,
       GLASS_VERTICES=sizeof glass_point/sizeof *glass_point };
static uint32_t glass_light[GLASS_POINTS];
static uint8_t glass_wrap[GLASS_VERTICES];
static bool glass_active;

static bool glass_pose(const DlMesh *mesh,const GpuMesh *shared,DlVec3 feet,
                       const DlAnimMatrix *normal_palette){
    /* Meridian has one rigidly skinned watchman at unit scale. Reject
     * the east aisle and actors behind the glass before posing any points. */
    if(mesh->vertex_count!=GLASS_VERTICES||feet.z<=-8.18f)return false;
    float s=19.82f/(feet.z+29);
    float u=7.3f+(feet.x-7.3f)*s,v=13.57f+(feet.y-19.85f)*s;
    if(u*u+v*v>16.f)return false;
    for(unsigned i=0;i<GLASS_POINTS;++i){
        unsigned j=glass_source[i];
        const float *m=gpu_world_palette[mesh->animation->vertex_bones[j]].m;
        DlVec3 p=mesh->vertices[j];
        DlVec3 world={m[0]*p.x+m[1]*p.y+m[2]*p.z+m[3],
                      m[4]*p.x+m[5]*p.y+m[6]*p.z+m[7],
                      m[8]*p.x+m[9]*p.y+m[10]*p.z+m[11]};
        glass_light[i]=glass_sample(world);
    }
    /* A broad source wrap retains a glancing blue edge as the coat turns.
     * Move one light direction per bone into bind space. Opposite-facing
     * normals receive no light, even when they share a projected position. */
    DlVec3 light={7.3f-feet.x,19.85f-feet.y,-29.f-feet.z};
    float gain=188.f/sqrtf(dot(light,light));
    light=mul(light,gain);
    DlVec3 local[DL_ANIMATION_MAX_BONES];
    for(int i=0;i<mesh->animation->bone_count;++i){
        const float *m=normal_palette[i].m;
        local[i]=(DlVec3){m[0]*light.x+m[4]*light.y+m[8]*light.z,
                          m[1]*light.x+m[5]*light.y+m[9]*light.z,
                          m[2]*light.x+m[6]*light.y+m[10]*light.z};
    }
    for(int i=0;i<shared->normal_count;++i){
        const DlLightingNormalGroup *g=&shared->normal_data[i];
        float amount=92.f+dot(local[g->bone],g->unit_normal);
        glass_wrap[i]=(uint8_t)(int)clampf(amount,0,255);
    }
    return true;
}

static inline uint32_t glass_tint(uint32_t color,unsigned vertex,unsigned group){
    unsigned light=glass_light[glass_point[vertex]],f=glass_wrap[group];
    /* Only move channels toward white in proportion to the transmitted
     * channel. Preserve the source alpha for the normal and fog paths. */
    unsigned r=color>>24,g=(color>>16)&255,b=(color>>8)&255;
    r+=((255-r)*(light>>24)*f)>>16;
    g+=((255-g)*((light>>16)&255)*f)>>16;
    b+=((255-b)*((light>>8)&255)*f)>>16;
    return (r<<24)|(g<<16)|(b<<8)|(color&255);
}

/* At close range there is no fog. Reuse the otherwise constant shade
 * alpha for a narrow cool highlight after the dark cloth is multiplied. */
static inline uint32_t glass_highlight(uint32_t color,unsigned vertex,unsigned group){
    unsigned light=glass_light[glass_point[vertex]];
    unsigned strength=((light&255)+((light>>8)&255))*glass_wrap[group];
    return (glass_tint(color,vertex,group)&0xffffff00u)|(strength>>9);
}
