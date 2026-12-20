/* Only the front of a unit-scale actor is read. These are the original
 * single-precision products and byte truncations, packed for the N64. */
static inline uint32_t watch_color(float red,float green,float blue,float shape){
    return ((uint32_t)(uint8_t)(int)(red*shape)<<24)|((uint32_t)(uint8_t)(int)(green*shape)<<16)|
           ((uint32_t)(uint8_t)(int)(blue*shape)<<8)|255u;
}

static void watch_normals(const GpuMesh *shared,unsigned bones,DlVec3 feet,DlLightingColor body){
    DlVec3 light={7.3f-feet.x,19.85f-feet.y,-29.f-feet.z};
    light=mul(light,188.f/sqrtf(dot(light,light)));
    /* Rotate both lighting directions into bind space while the same
     * world joint is hot. Neither direction includes translation. */
    struct { DlVec3 key,window; } local[DL_ANIMATION_MAX_BONES];
    for(unsigned i=0;i<bones;++i){
        const float *m=gpu_world_palette[i].m;
        local[i].key=(DlVec3){m[0]*.30f+m[4]*.81f+m[8]*-.50f,
                              m[1]*.30f+m[5]*.81f+m[9]*-.50f,
                              m[2]*.30f+m[6]*.81f+m[10]*-.50f};
        local[i].window=(DlVec3){m[0]*light.x+m[4]*light.y+m[8]*light.z,
                                 m[1]*light.x+m[5]*light.y+m[9]*light.z,
                                 m[2]*light.x+m[6]*light.y+m[10]*light.z};
    }
    float red=body.r,green=body.g,blue=body.b;
    uint32_t base=watch_color(red,green,blue,.70f);
    for(int i=0;i<shared->normal_count;++i){
        const DlLightingNormalGroup *g=&shared->normal_data[i];
        float d=dot(g->unit_normal,local[g->bone].key);
        float amount=92.f+dot(local[g->bone].window,g->unit_normal);
        glass_wrap[i]=(uint8_t)(int)clampf(amount,0,255);
        gpu_colors.words[i][0]=d>0?watch_color(red,green,blue,.70f+.30f*d):base;
    }
}

static void watch_project(GlassPlan *plan){
    /* One sample per live point, one tint per distinct normal on it.
     * Keep glass_light for the ordinary fog and loot-highlight path. */
    unsigned k=0;
    for(unsigned i=0;i<GLASS_POINTS;++i){
        const GlassPoint *point=&plan->points[i];
        unsigned end=point->end;
        while(k<end){
            unsigned group=plan->group[k];
            if(glass_wrap[group])break;
            plan->colors[k++]=gpu_colors.words[group][0]&0xffffff00u;
        }
        if(k==end){glass_light[i]=0;continue;}
        const float *m=gpu_world_palette[point->bone].m;
        DlVec3 p=point->position;
        DlVec3 world={m[0]*p.x+m[1]*p.y+m[2]*p.z+m[3],
                      m[4]*p.x+m[5]*p.y+m[6]*p.z+m[7],
                      m[8]*p.x+m[9]*p.y+m[10]*p.z+m[11]};
        unsigned light=glass_sample(world);
        glass_light[i]=light;
        do{
            unsigned group=plan->group[k];
            plan->colors[k++]=glass_sheen(gpu_colors.words[group][0],light,glass_wrap[group]);
        }while(k<end);
    }
    plan->prepared=true;
}
