/* Floor-only occlusion of the rose. Geometry and IA16 TLUTs have different
 * lifetimes: RSP fences release vertices, display reacquisition frees TLUTs. */
#include "meridian_penumbra.h"
#ifdef DL_MERIDIAN_MOONLAB
#include "meridian_shadow.h"
static void *chamber_preload(const char *path,int bytes,uint32_t checksum);
static unsigned archive_slot;
static const uint8_t *moon_atlas;
static unsigned moon_sector,moon_phase;
static float moon_stride;
static uint16_t moon_alpha[GPU_FRAMES][256] __attribute__((aligned(16)));
static uint8_t moon_capsule[32*32] __attribute__((aligned(16)));
#endif
static unsigned moon_triangles;
static uint8_t moon_soft_mask[32*32] __attribute__((aligned(16)));

static void moon_shadow_prepare(void){
#ifdef DL_MERIDIAN_MOONLAB
    moon_atlas=chamber_preload("/meridian.shadow",DL_ATLAS_BYTES,DL_ATLAS_CRC32);
    debugf("DL64 moon_atlas bytes=%u\n",moon_atlas?(unsigned)DL_ATLAS_BYTES:0u);
    for(int j=0;j<32;++j)for(int i=0;i<32;++i){
        float x=i-15.5f,y=fmaxf(0,fabsf(j-15.5f)-8)*2;
        moon_capsule[32*j+i]=(uint8_t)clampf((15.5f-sqrtf(x*x+y*y))*35,0,255);
    }
    data_cache_hit_writeback(moon_capsule,sizeof moon_capsule);
#endif
    for(unsigned j=0;j<32;++j)for(unsigned i=0;i<32;++i)
        moon_soft_mask[32*j+i]=moon_soft_texel(i,j);
    data_cache_hit_writeback(moon_soft_mask,sizeof moon_soft_mask);
}

/* Bind-space axes of the watchman in art/guard.blend, in game metres.
 * Radii cover the opaque body under the height-dependent penumbra.
 * Bone numbers follow the parent-first guard export (see art/README.md). */
typedef struct { uint8_t bone,band; DlVec3 a,b; float radius; } MoonLimb;
static const MoonLimb moon_limbs[]={
    {3, MOON_COAT,{0,.84f,0},{0,1.42f,0},.18f},
    {13,MOON_HEAD,{0,1.51f,.02f},{0,1.77f,.01f},.128f},
    {5, MOON_COAT,{.185f,1.41f,0},{.295f,1.12f,0},.075f},
    {9, MOON_COAT,{-.185f,1.41f,0},{-.295f,1.12f,0},.075f},
    {6, MOON_COAT,{.295f,1.12f,0},{.325f,.83f,.028f},.049f},
    {10,MOON_COAT,{-.295f,1.12f,0},{-.325f,.83f,.028f},.049f},
    {14,MOON_LEG,{.081f,.88f,0},{.115f,.50f,.018f},.072f},
    {17,MOON_LEG,{-.081f,.88f,0},{-.115f,.50f,.018f},.072f},
    {15,MOON_LEG,{.115f,.50f,.018f},{.115f,.12f,0},.056f},
    {18,MOON_LEG,{-.115f,.50f,.018f},{-.115f,.12f,0},.056f},
    {16,MOON_BOOT,{.11f,.05f,-.038f},{.132f,.032f,.16f},.060f},
    {19,MOON_BOOT,{-.11f,.05f,-.038f},{-.132f,.032f,.16f},.060f}
};
enum { MOON_LIMBS_COUNT=sizeof moon_limbs/sizeof *moon_limbs };
#ifdef DL_MERIDIAN_MOONLAB
enum { MOON_FLOOR_PAIRS=30 }; /* 10 x 6 vertices for the two atlas modes */
#else
enum { MOON_FLOOR_PAIRS=2*MOON_LIMBS_COUNT };
#endif
static T3DVertPacked moon_floor[GPU_FRAMES][MOON_FLOOR_PAIRS] __attribute__((aligned(16)));
static DlVec3 moon_poses[MOON_LIMBS_COUNT][2];
static bool moon_posed;
static DlVec3 moon_land(DlVec3 p){
    float t=20.85f/(20.85f-p.y);
    /* Project XZ now and keep the caster height until we expand the quad. */
    return (DlVec3){7.3f+(p.x-7.3f)*t,p.y,-29+(p.z+29)*t};
}

static void moon_limb_pose(const DlAnimationAsset *rig,const DlEnemy *guard){
    if(!guard||rig->bone_count!=20||meridian_moon_mode<MOON_LIMBS)return;
#ifdef DL_MERIDIAN_MOONLAB
    if(!moon_stride){
        int clip=dl_animation_find_clip(rig,"walk");
        if(clip<0)return;
        moon_stride=rig->clips[clip].stride_length;
    }
    /* Fall back to the skeleton at rest or between headings. This also
     * avoids posing any capsule on a well-aligned atlas frame. */
    if((meridian_moon_mode==MOON_I4||meridian_moon_mode==MOON_CI8)&&
       moon_atlas&&guard->animation_speed>=.4f){
        float dx=guard->position.x-7.3f,dz=guard->position.z+29;
        float angle=guard->yaw-atan2f(dx,dz)+DL_ATLAS_LIGHT_YAW-3.141592654f;
        if(fabsf(remainderf(angle,.785398163f))<.28798f)return;
    }
#endif
    for(unsigned i=0;i<MOON_LIMBS_COUNT;++i){
        const MoonLimb *l=&moon_limbs[i];
        const DlAnimMatrix *m=&gpu_world_palette[l->bone];
        moon_poses[i][0]=moon_land(dl_render_matrix_point(m,l->a));
        moon_poses[i][1]=moon_land(dl_render_matrix_point(m,l->b));
    }
    moon_posed=true;
}

static unsigned moon_opacity(DlVec3 p){
    /* Suppress the tint between shafts, fade before the stairs. The direct
     * light fraction is an approximation on the existing combined bake. */
    float edge=clampf((p.z+5.6f)*3,0,1);
    return (unsigned)(218*edge*meridian_glass_strength(p));
}

static void moon_corner(T3DVertPacked *pairs,int n,DlVec3 p,uint32_t color,int u,int v){
    moon_vertex(pairs,n,p,color);
    int16_t *st=n&1?pairs[n/2].stB:pairs[n/2].stA;
    st[0]=u; st[1]=v;
}

static void moon_limb_draw(T3DVertPacked *pairs,bool soft){
    unsigned count=0;
    for(unsigned i=0;i<MOON_LIMBS_COUNT;++i){
        DlVec3 a=moon_poses[i][0],b=moon_poses[i][1];
        float h0=a.y,h1=b.y;
        a.y=b.y=.009f;
        DlVec3 dir=sub(b,a);
        unsigned start=moon_opacity(a),end=moon_opacity(b);
        unsigned mid=moon_opacity(mul(add(a,b),.5f));
        if(start+end+mid<24)continue;
        start=(start+mid)/2;end=(end+mid)/2;
        float r0=moon_limbs[i].radius,r1=r0;
        int u=0,v=0,size=31*32;
        uint32_t tint=0x04051500u;
        if(soft){
            /* Fixed cell per bone avoids popping between profiles. The
             * two ends widen and fade independently as the joint rotates. */
            unsigned band=moon_limbs[i].band;
            u=(band&1)*16*32;v=(band>>1)*16*32;size=15*32;
            tint=0x493a9900u;
            r0=moon_soft_radius(r0,h0);r1=moon_soft_radius(r1,h1);
            start=moon_soft_opacity(start,h0);end=moon_soft_opacity(end,h1);
        }
        float length=sqrtf(.000001f+dot(dir,dir));
        DlVec3 d0=mul(dir,r0/length),d1=mul(dir,r1/length);
        DlVec3 s0={-d0.z,0,d0.x},s1={-d1.z,0,d1.x};
        a=sub(a,d0);b=add(b,d1);
        moon_corner(pairs,count++,sub(a,s0),tint|start,u,v);
        moon_corner(pairs,count++,add(a,s0),tint|start,u+size,v);
        moon_corner(pairs,count++,add(b,s1),tint|end,u+size,v+size);
        moon_corner(pairs,count++,sub(b,s1),tint|end,u,v+size);
    }
    if(!count)return;
    surface_t mask=surface_make_linear(moon_soft_mask,FMT_IA8,32,32);
#ifdef DL_MERIDIAN_MOONLAB
    if(!soft)mask=surface_make_linear(moon_capsule,FMT_I8,32,32);
#endif
    rdpq_tex_upload(TILE0,&mask,NULL);
    data_cache_hit_writeback(pairs,count/2*sizeof *pairs);
    t3d_vert_load(pairs,0,count);
    for(unsigned i=0;i<count;i+=4){
        t3d_tri_draw(i,i+1,i+2);
        t3d_tri_draw(i,i+2,i+3);
    }
    moon_triangles=count/2;
}

#ifdef DL_MERIDIAN_MOONLAB
static void moon_atlas_draw(T3DVertPacked *pairs,DlVec3 feet,float dx,float dz){
    /* One patch in light space. Only the long axis stretches as the
     * distance to the moon changes. Per-vertex opacity follows the pool. */
    float distance=sqrtf(dx*dx+dz*dz);
    dx/=distance;dz/=distance;
    unsigned peak=0;
    for(unsigned y=0;y<6;++y)for(unsigned x=0;x<10;++x){
        float u=x*(1.f/9),v=y*.2f;
        float s=DL_ATLAS_S0+u*(DL_ATLAS_S1-DL_ATLAS_S0);
        if(s>0)s*=distance/DL_ATLAS_LIGHT_DIST;
        float t=DL_ATLAS_T0+v*(DL_ATLAS_T1-DL_ATLAS_T0);
        DlVec3 p={feet.x+s*dx-t*dz,.009f,feet.z+s*dz+t*dx};
        unsigned alpha=moon_opacity(p);
        if(alpha>peak)peak=alpha;
        moon_corner(pairs,y*10+x,p,0x04051500u|alpha,(int)(2048*u)-16,(int)(1024*v)-16);
    }
    if(peak<12)return;
    bool ci8=meridian_moon_mode==MOON_CI8;
    const uint8_t *texels;
    if(ci8){
        uint16_t *colors=moon_alpha[archive_slot];
        texels=moon_palette(moon_atlas,moon_sector,moon_phase,colors);
        data_cache_hit_writeback(colors,512);
        rdpq_mode_tlut(TLUT_IA16);
        rdpq_tex_upload_tlut(colors,0,256);
    }else texels=moon_sprite(moon_atlas,moon_sector,moon_phase);
    surface_t mask=surface_make_linear((void*)texels,ci8?FMT_CI8:FMT_I4,64,32);
    rdpq_tex_upload(TILE0,&mask,NULL);
    data_cache_hit_writeback(pairs,30*sizeof *pairs);
    t3d_vert_load(pairs,0,60);
    for(int j=0;j<50;j+=10)for(int i=j;i<j+9;++i){
        t3d_tri_draw(i,i+1,i+11);
        t3d_tri_draw(i,i+11,i+10);
    }
    moon_triangles=90;
}
#endif

static void moon_shadow(const DlGame *g,unsigned frame){
    moon_triangles=0;
    bool posed=moon_posed;
    moon_posed=false;
    if(!g->enemy_count)return;
    const DlEnemy *guard=&g->enemies[0];
    DlVec3 p=guard->position;
#ifdef DL_MERIDIAN_MOONLAB
    moon_phase=moon_sector=0;
    if(!moon_stride)return;
    float dx=p.x-7.3f,dz=p.z+29;
    moon_sector=moon_heading(guard->yaw,dx,dz);
    moon_phase=moon_walk_phase(guard->animation_distance,moon_stride);
#endif
    if(meridian_moon_mode<MOON_LIMBS||fabsf(p.y)>.04f||p.z< -8||p.x>1.5f)return;
    bool soft=meridian_moon_mode==MOON_SOFT;
#ifdef DL_MERIDIAN_MOONLAB
    bool atlas=!posed&&(meridian_moon_mode==MOON_I4||meridian_moon_mode==MOON_CI8)&&
               moon_atlas&&guard->animation_speed>=.4f;
    if(!posed&&!atlas)return;
#else
    if(!posed)return;
#endif
    if(soft)rdpq_mode_combiner(RDPQ_COMBINER_TEX_SHADE);
    else rdpq_mode_combiner(RDPQ_COMBINER1((0,0,0,SHADE),(TEX0,0,SHADE,0)));
    rdpq_mode_filter(FILTER_BILINEAR);
    t3d_state_set_drawflags(T3D_FLAG_SHADED|T3D_FLAG_TEXTURED|T3D_FLAG_DEPTH);
#ifdef DL_MERIDIAN_MOONLAB
    if(atlas)moon_atlas_draw(moon_floor[frame],p,dx,dz);
    else
#endif
        moon_limb_draw(moon_floor[frame],soft);
    if(moon_triangles){
        t3d_tri_sync();
        submitted_triangles+=moon_triangles;
        ++texture_uploads;
    }
    rdpq_mode_tlut(TLUT_NONE);
    rdpq_mode_combiner(RDPQ_COMBINER_SHADE);
    t3d_state_set_drawflags(T3D_FLAG_SHADED|T3D_FLAG_DEPTH);
}
