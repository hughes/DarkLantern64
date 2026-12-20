/* CPU lookup of the baked window. The painted guard already occupies TMEM.
 * Light is evaluated in the existing color pass, before fog and texturing. */
#include "meridian_glass_data.h"

/* Bilinear filtering with four fractional bits on each axis. Interpolate
 * two channels together. Their largest sum is 255*256 before rounding. */
static inline uint32_t glass_lanes(uint32_t a,uint32_t b,uint32_t c,uint32_t d,
                                   unsigned u,unsigned v){
    const uint32_t mask=0x00ff00ffu;
    /* Unsigned wrap in the differences cancels in the sum. Both
     * weighted channels still fit 16 bits, including rounding. */
    a&=mask;b&=mask;c&=mask;d&=mask;
    uint32_t top=(a<<4)+(b-a)*u;
    uint32_t bottom=(c<<4)+(d-c)*u;
    return (((top<<4)+(bottom-top)*v+0x00800080u)>>8)&mask;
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
    if(!(a|b|c|d))return 0;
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

#ifdef DL_MERIDIAN_HYBRID
/* UV seams, pair alignment and batch boundaries can all repeat the same
 * position and normal. Index the distinct shades in point order once.
 * The colors are CPU scratch, copied into the fenced vertex buffer. */
typedef struct {
    DlVec3 position;
    uint16_t bone,end;
} GlassPoint;
typedef struct GlassPlan {
    GlassPoint points[GLASS_POINTS];
    bool prepared;
    uint32_t colors[GLASS_VERTICES];
    uint16_t end[GLASS_POINTS],group[GLASS_VERTICES],slot[];
} GlassPlan;

static size_t glass_plan_bytes(const GpuMesh *shared){
    return sizeof(GlassPlan)+shared->batches.vertex_count*sizeof(uint16_t);
}

static GlassPlan *glass_plan(const GpuMesh *shared){
    GlassPlan *plan=malloc(glass_plan_bytes(shared));
    if(!plan)return NULL;
    unsigned count=0;
    for(unsigned point=0;point<GLASS_POINTS;++point){
        unsigned first=count;
        for(unsigned v=0;v<shared->batches.vertex_count;++v){
            unsigned src=shared->batches.vertices[v].source_vertex;
            if(glass_point[src]!=point)continue;
            unsigned group=shared->normal_groups[src],i=first;
            while(i<count&&plan->group[i]!=group)++i;
            if(i==count)plan->group[count++]=group;
            plan->slot[v]=i;
        }
        plan->end[point]=count;
    }
    return plan;
}
#endif

static bool glass_in_range(const DlMesh *mesh,DlVec3 feet){
    /* Meridian has one rigidly skinned watchman at unit scale. Reject
     * the east aisle and actors behind the glass before posing any points. */
    if(mesh->vertex_count!=GLASS_VERTICES||feet.z<=-8.18f)return false;
    float s=19.82f/(feet.z+29);
    float u=7.3f+(feet.x-7.3f)*s,v=13.57f+(feet.y-19.85f)*s;
    return u*u+v*v<=16.f;
}

static bool glass_pose(const DlMesh *mesh,const GpuMesh *shared,DlVec3 feet,
                       const DlAnimMatrix *normal_palette){
    if(!glass_in_range(mesh,feet))return false;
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
    for(unsigned i=0;i<GLASS_POINTS;++i){
#ifdef DL_MERIDIAN_HYBRID
        /* A zero wrap multiplies all four highlight channels by zero.
         * Check every distinct normal before discarding a shared point. */
        const GlassPlan *plan=shared->glass;
        if(plan){
            unsigned k=i?plan->end[i-1]:0,end=plan->end[i];
            while(k<end&&!glass_wrap[plan->group[k]])++k;
            if(k==end){glass_light[i]=0;continue;}
        }
#endif
        unsigned j=glass_source[i];
        const float *m=gpu_world_palette[mesh->animation->vertex_bones[j]].m;
        DlVec3 p=mesh->vertices[j];
        DlVec3 world={m[0]*p.x+m[1]*p.y+m[2]*p.z+m[3],
                      m[4]*p.x+m[5]*p.y+m[6]*p.z+m[7],
                      m[8]*p.x+m[9]*p.y+m[10]*p.z+m[11]};
        glass_light[i]=glass_sample(world);
    }
    return true;
}

static inline uint32_t glass_mix(uint32_t color,unsigned light,unsigned f){
    /* Only move channels toward white in proportion to the transmitted
     * channel. Preserve the source alpha for the normal and fog paths. */
    unsigned r=color>>24,g=(color>>16)&255,b=(color>>8)&255;
    r+=((255-r)*(light>>24)*f)>>16;
    g+=((255-g)*((light>>16)&255)*f)>>16;
    b+=((255-b)*((light>>8)&255)*f)>>16;
    return (r<<24)|(g<<16)|(b<<8)|(color&255);
}

static inline uint32_t glass_tint(uint32_t color,unsigned vertex,unsigned group){
    return glass_mix(color,glass_light[glass_point[vertex]],glass_wrap[group]);
}

/* At close range there is no fog. Reuse the otherwise constant shade
 * alpha for a narrow cool highlight after the dark cloth is multiplied. */
static inline uint32_t glass_sheen(uint32_t color,unsigned light,unsigned wrap){
    if(!light||!wrap)return color&0xffffff00u;
    unsigned strength=((light&255)+((light>>8)&255))*wrap;
    return (glass_mix(color,light,wrap)&0xffffff00u)|(strength>>9);
}

static inline uint32_t glass_highlight(uint32_t color,unsigned vertex,unsigned group){
    return glass_sheen(color,glass_light[glass_point[vertex]],glass_wrap[group]);
}

#ifdef DL_MERIDIAN_HYBRID
static void glass_colors(GlassPlan *plan,uint32_t colors[][2],int side){
    unsigned k=0;
    for(unsigned point=0;point<GLASS_POINTS;++point){
        unsigned light=glass_light[point];
        for(;k<plan->end[point];++k){
            unsigned group=plan->group[k];
            plan->colors[k]=glass_sheen(colors[group][side],light,glass_wrap[group]);
        }
    }
}
#endif
