/* Floor-only occlusion of the rose. Geometry and IA16 TLUTs have different
 * lifetimes: RSP fences release vertices, display reacquisition frees TLUTs. */
#include "meridian_shadow.h"
static void *chamber_preload(const char *path,int bytes,uint32_t checksum);
static unsigned archive_slot;
static const uint8_t *moon_atlas;
static unsigned moon_sector,moon_phase,moon_triangles;
static float moon_stride;
static uint16_t moon_alpha[GPU_FRAMES][256] __attribute__((aligned(16)));
static T3DVertPacked moon_floor[GPU_FRAMES][30] __attribute__((aligned(16)));
static uint8_t moon_capsule[32*32] __attribute__((aligned(16)));

static void moon_shadow_prepare(void){
    moon_atlas=chamber_preload("/meridian.shadow",DL_ATLAS_BYTES,DL_ATLAS_CRC32);
    debugf("DL64 moon_atlas bytes=%u\n",moon_atlas?(unsigned)DL_ATLAS_BYTES:0u);
    for(int j=0;j<32;++j)for(int i=0;i<32;++i){
        float x=i-15.5f,y=fmaxf(0,fabsf(j-15.5f)-8)*2;
        moon_capsule[32*j+i]=(uint8_t)clampf((15.5f-sqrtf(x*x+y*y))*35,0,255);
    }
    data_cache_hit_writeback(moon_capsule,sizeof moon_capsule);
}

/* Bind-space endpoints of the watchman in tools/blender/guard_character.py.
 * Use the same world skin transforms as the textured actor. */
typedef struct { uint8_t bone; DlVec3 a,b; float radius; } MoonLimb;
static const MoonLimb moon_limbs[]={
    {3,{0,.78f,0},{0,1.45f,0},.244f},
    {13,{0,1.51f,0},{0,1.79f,0},.16f},
    {5,{.25f,1.4f,0},{.36f,1.12f,0},.11f},
    {9,{-.25f,1.4f,0},{-.36f,1.12f,0},.11f},
    {6,{.36f,1.12f,0},{.39f,.85f,.02f},.087f},
    {10,{-.36f,1.12f,0},{-.39f,.85f,.02f},.087f},
    {14,{.105f,.88f,0},{.115f,.50f,.018f},.114f},
    {17,{-.105f,.88f,0},{-.115f,.50f,.018f},.114f},
    {15,{.115f,.50f,.018f},{.115f,.11f,0},.085f},
    {18,{-.115f,.50f,.018f},{-.115f,.11f,0},.085f},
    {16,{.115f,.075f,-.04f},{.115f,.065f,.19f},.086f},
    {19,{-.115f,.075f,-.04f},{-.115f,.065f,.19f},.086f}
};
enum { MOON_LIMBS_COUNT=sizeof moon_limbs/sizeof *moon_limbs };
static DlVec3 moon_poses[MOON_LIMBS_COUNT][2];
static bool moon_posed;
static DlVec3 moon_land(DlVec3 p){
    float t=20.85f/(20.85f-p.y);
    return (DlVec3){7.3f+(p.x-7.3f)*t,.009f,-29+(p.z+29)*t};
}

static void moon_limb_pose(const DlAnimationAsset *rig,const DlEnemy *guard){
    if(!guard)return;
    if(!moon_stride){
        int clip=dl_animation_find_clip(rig,"walk");
        if(clip<0||rig->bone_count!=20)return;
        moon_stride=rig->clips[clip].stride_length;
    }
    if(meridian_moon_mode<MOON_LIMBS)return;
    /* Fall back to the skeleton at rest or between headings. This also
     * avoids posing any capsule on a well-aligned atlas frame. */
    if(meridian_moon_mode!=MOON_LIMBS&&moon_atlas&&guard->animation_speed>=.4f){
        float dx=guard->position.x-7.3f,dz=guard->position.z+29;
        float angle=guard->yaw-atan2f(dx,dz)+DL_ATLAS_LIGHT_YAW-3.141592654f;
        if(fabsf(remainderf(angle,.785398163f))<.28798f)return;
    }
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

static void moon_corner(T3DVertPacked *pairs,int n,DlVec3 p,unsigned alpha,int u,int v){
    moon_vertex(pairs,n,p,0x04051500u|alpha);
    int16_t *st=n&1?pairs[n/2].stB:pairs[n/2].stA;
    st[0]=u; st[1]=v;
}

static void moon_limb_draw(T3DVertPacked *pairs){
    unsigned count=0;
    for(unsigned i=0;i<MOON_LIMBS_COUNT;++i){
        DlVec3 a=moon_poses[i][0],b=moon_poses[i][1],dir=sub(b,a);
        unsigned start=moon_opacity(a),end=moon_opacity(b);
        unsigned mid=moon_opacity(mul(add(a,b),.5f));
        if(start+end+mid<24)continue;
        float radius=moon_limbs[i].radius;
        dir=mul(dir,radius/sqrtf(.000001f+dot(dir,dir)));
        DlVec3 side={-dir.z,0,dir.x};
        a=sub(a,dir); b=add(b,dir);
        start=(start+mid)/2;end=(end+mid)/2;
        moon_corner(pairs,count++,sub(a,side),start,0,0);
        moon_corner(pairs,count++,add(a,side),start,992,0);
        moon_corner(pairs,count++,add(b,side),end,992,992);
        moon_corner(pairs,count++,sub(b,side),end,0,992);
    }
    if(!count)return;
    surface_t mask=surface_make_linear(moon_capsule,FMT_I8,32,32);
    rdpq_tex_upload(TILE0,&mask,NULL);
    data_cache_hit_writeback(pairs,count/2*sizeof *pairs);
    t3d_vert_load(pairs,0,count);
    for(unsigned i=0;i<count;i+=4){
        t3d_tri_draw(i,i+1,i+2);
        t3d_tri_draw(i,i+2,i+3);
    }
    moon_triangles=count/2;
}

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
        moon_corner(pairs,y*10+x,p,alpha,(int)(2048*u)-16,(int)(1024*v)-16);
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

static void moon_shadow(const DlGame *g,unsigned frame){
    moon_triangles=moon_phase=moon_sector=0;
    bool posed=moon_posed;
    moon_posed=false;
    if(!g->enemy_count||!moon_stride)return;
    const DlEnemy *guard=&g->enemies[0];
    DlVec3 p=guard->position;
    float dx=p.x-7.3f,dz=p.z+29;
    moon_sector=moon_heading(guard->yaw,dx,dz);
    moon_phase=moon_walk_phase(guard->animation_distance,moon_stride);
    if(meridian_moon_mode<MOON_LIMBS||fabsf(p.y)>.04f||p.z< -8||p.x>1.5f)return;
    bool limbs=posed||meridian_moon_mode==MOON_LIMBS||!moon_atlas||guard->animation_speed<.4f;
    if(limbs&&!posed)return;
    rdpq_mode_combiner(RDPQ_COMBINER1((0,0,0,SHADE),(TEX0,0,SHADE,0)));
    rdpq_mode_filter(FILTER_BILINEAR);
    t3d_state_set_drawflags(T3D_FLAG_SHADED|T3D_FLAG_TEXTURED|T3D_FLAG_DEPTH);
    if(limbs)moon_limb_draw(moon_floor[frame]);
    else moon_atlas_draw(moon_floor[frame],p,dx,dz);
    if(moon_triangles){
        t3d_tri_sync();
        submitted_triangles+=moon_triangles;
        ++texture_uploads;
    }
    rdpq_mode_tlut(TLUT_NONE);
    rdpq_mode_combiner(RDPQ_COMBINER_SHADE);
    t3d_state_set_drawflags(T3D_FLAG_SHADED|T3D_FLAG_DEPTH);
}
