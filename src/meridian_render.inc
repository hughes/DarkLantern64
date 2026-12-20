/* Meridian only. The opaque pass owns depth. Feathered streaks and grains
 * test against it, without writing depth or shading the camera overlay. */
enum { MOON_RAYS = 2*DL_MERIDIAN_SHAFTS, MOON_SCALE = 1024,
       RAY_VERTS = 12, GRAIN_VERTS = 6, MAX_HALOS = 16 };
typedef struct {
    T3DMat4FP matrix;
    T3DVertPacked rays[MOON_RAYS*RAY_VERTS/2];
    T3DVertPacked grains[(2*DL_MERIDIAN_MOTES+MAX_HALOS)*GRAIN_VERTS/2];
} MoonBuffer;
#ifdef DL_MERIDIAN_MOONLAB
/* The six shadow modes and readback code need room in the 3 MiB boot
 * image. Allocate the same fenced buffers after the Expansion Pak check. */
static MoonBuffer *moon_buffers;
#else
static MoonBuffer moon_buffers[GPU_FRAMES] __attribute__((aligned(16)));
#endif

static void moon_vertex(T3DVertPacked *pairs,int index,DlVec3 p,uint32_t color){
    T3DVertPacked *pair=&pairs[index/2];
    int16_t *v=(index&1)?pair->posB:pair->posA;
    v[0]=(int16_t)(p.x*MOON_SCALE);
    v[1]=(int16_t)(p.y*MOON_SCALE);
    v[2]=(int16_t)(p.z*MOON_SCALE);
    if(index&1)pair->rgbaB=color;
    else pair->rgbaA=color;
}

#include "meridian_light.inc"
#include "meridian_bloom.inc"
#ifdef DL_MERIDIAN_WINDOW
#include "meridian_shadow.inc"
#endif

static void moon_rays(T3DVertPacked *pairs,const Camera *camera){
    const DlVec3 moon={7.3f,20.85f,-29};
    /* Two chords through each opening, staggered to suggest the leadwork.
     * Width is perpendicular to the sight line and the direction of light.
     * Cross-section expands from the point source, fading into the floor. */
    for(int i=0;i<MOON_RAYS;++i){
        const DlMoonShaft *shaft=&dl_meridian_shafts[i/2];
        float u=((i&1)?.52f:-.48f)*shaft->chord-.23943f*shaft->center;
        DlVec3 glass={u,7.28f+shaft->center+.255f*u,-9.18f};
        DlVec3 axis=sub(glass,moon);
        DlVec3 normal=cross(axis,sub(camera->eye,glass));
        float width=(.065f+1.63f*shaft->half_width)*((i&1)?.74f:1.18f);
        DlVec3 side=mul(normal,width/sqrtf(.01f+dot(normal,normal)));
        float length=-glass.y/axis.y;
        float alpha=(.61f+shaft->half_width*3.6f)*((i&1)?46:60);
        const float along[]={.0096f,length*.24f,length*.81f,length};
        const float gain[]={.39f,1,.52f,0};
        const uint32_t blue=(i&1)?0x80bfff00:0xbadaff00;
        for(int j=0;j<4;++j){
            DlVec3 center=add(glass,mul(axis,along[j]));
            DlVec3 edge=mul(side,1+along[j]);
            int k=i*RAY_VERTS+j*3;
            moon_vertex(pairs,k,sub(center,edge),blue);
            moon_vertex(pairs,k+1,center,blue|(unsigned)(gain[j]*alpha));
            moon_vertex(pairs,k+2,add(center,edge),blue);
        }
    }
}

/* Four feathered tips around one bright sample, plus one unused vertex for
 * pair-aligned DMA. All offsets are in world metres, including for glints. */
static void moon_diamond(T3DVertPacked *pairs,int index,DlVec3 p,DlVec3 dx,DlVec3 dy,
                         uint32_t center,uint32_t tint){
    int n=index*GRAIN_VERTS;
    moon_vertex(pairs,n,p,center);
    moon_vertex(pairs,n+1,sub(p,dx),tint);
    moon_vertex(pairs,n+2,add(p,dy),tint);
    moon_vertex(pairs,n+3,add(p,dx),tint);
    moon_vertex(pairs,n+4,sub(p,dy),tint);
}

static int lamp_halos(T3DVertPacked *pairs,const Camera *camera,const DlGame *g){
    const DlLevel *level=g->level;
    int count=0;
    for(int i=0;i<=level->light_count&&count<MAX_HALOS;++i){
        bool carried=i==level->light_count;
        if(dl_bloom.mask&(i==0?DL_GLOW_SUN:DL_GLOW_LAMPS))continue;
        const DlLight *lamp=carried?&g->lantern:&level->lights[i];
        if(lamp->intensity<=0||lamp->color.x<=lamp->color.z)continue;
        DlVec3 rel=sub(lamp->position,camera->eye);
        float depth=dot(rel,camera->forward);
        if(depth<.6f||fabsf(dot(rel,camera->right))>depth+.7f||
           fabsf(dot(rel,camera->up))>depth*.51f+.7f)continue;
        DlVec3 p=sub(lamp->position,mul(rel,.25f/sqrtf(dot(rel,rel))));
        unsigned alpha=(unsigned)((carried?42*lamp->intensity:100)*clampf(depth-.6f,0,1));
        if(!carried&&i<DL_CHAMBER_LAMPS)alpha=alpha*dl_archive.levels[i]/4;
        moon_diamond(pairs,count++,p,mul(camera->right,.58f),mul(camera->up,.73f),
                     0xffb33200|alpha,0xff560000);
    }
    return count;
}

static int moon_grains(T3DVertPacked *pairs,const Camera *camera,float seconds){
    DlMeridianMote motes[DL_MERIDIAN_MOTES];
    dl_meridian_motes(seconds,motes);
    int count=0;
    for(int i=0;i<DL_MERIDIAN_MOTES;++i){
        DlVec3 p=motes[i].position;
        float value=motes[i].intensity;
        if(value<.048f)continue;
        DlVec3 rel=sub(p,camera->eye);
        float depth=dot(rel,camera->forward);
        if(depth<.33f||fabsf(dot(rel,camera->right))>depth*1.02f||
           fabsf(dot(rel,camera->up))>depth*.55f)continue;
        /* Glints add a narrow horizontal arm when the mica turns. */
        float glint=clampf((value-.49f)*2,0,1);
        if((dl_bloom.mask&DL_GLOW_MICA)&&value>.26f){
            float shimmer=clampf((value-.26f)*1.45f,0,1);
            float halo=(3.9f+glint*5.2f)*depth/focal;
            glow_sprite(DL_GLOW_MICA,p,halo,halo,.003f,i%5==0?0xffca6200:0x95dfff00,
                        shimmer*182);
        }
        float radius=.013f+depth*(1.29f/focal);
        DlVec3 dx=mul(camera->right,radius),dy=mul(camera->up,radius);
        uint32_t tint=(i%5==0)?0xffe2a300:0xd5f2ff00;
        unsigned a=(unsigned)(clampf(value*1.93f,0,1)*255);
        moon_diamond(pairs,count++,p,dx,mul(dy,1+2*glint),0xfffcf000|a,tint);
        if(glint>.04f)
            moon_diamond(pairs,count++,p,mul(dx,1+1.4f*glint),mul(dy,.72f),
                         0xfffff000|(unsigned)(glint*240),tint);
    }
    return count;
}

/* The triangle lists never change. Keep only vertex loads and block
 * references in the live RSP queue, including for the partial final batch. */
static rspq_block_t *moon_strip_commands,*moon_grain_commands[11];
static void moon_prepare(void){
    if(moon_strip_commands)return;
#ifdef DL_MERIDIAN_MOONLAB
    moon_buffers=memalign(16,GPU_FRAMES*sizeof *moon_buffers);
    assertf(moon_buffers,"Cannot allocate Moonlab frame buffers");
    memset(moon_buffers,0,GPU_FRAMES*sizeof *moon_buffers);
#endif
    glow_prepare();
    lamp_grid_prepare();
    rspq_block_begin();
    for(int n=0;n<4*RAY_VERTS;n+=RAY_VERTS){
        for(int r=n;r<n+9;r+=3){
            for(int j=r;j<r+2;++j){
                t3d_tri_draw(j,j+1,j+3);
                t3d_tri_draw(j+1,j+4,j+3);
            }
        }
    }
    t3d_tri_sync();
    moon_strip_commands=rspq_block_end();
    for(int count=1;count<=10;++count){
        int vertices=count*GRAIN_VERTS;
        rspq_block_begin();
        for(int n=0;n<vertices;n+=GRAIN_VERTS){
            t3d_tri_draw(n,n+1,n+2);
            t3d_tri_draw(n,n+2,n+3);
            t3d_tri_draw(n,n+3,n+4);
            t3d_tri_draw(n,n+4,n+1);
        }
        t3d_tri_sync();
        moon_grain_commands[count]=rspq_block_end();
    }
}

static void meridian_draw(const DlGame *g,const Camera *camera,unsigned frame){
    MoonBuffer *buffer=&moon_buffers[frame];
    const DlAnimMatrix world={.m={1,0,0,0,0,1,0,0,0,0,1,0}};
    DlCameraBasis basis={camera->right,camera->up,camera->forward};
    DlAnimMatrix view;
    T3DMat4 matrix;
    dl_render_modelview(&view,&world,camera->eye,basis,gpu_units,MOON_SCALE);
    dl_render_matrix_column_major(matrix.m,&view);
    t3d_mat4_to_fixed(&buffer->matrix,&matrix);
    moon_rays(buffer->rays,camera);
    glow_begin(g,camera,frame);
    int grains=lamp_halos(buffer->grains,camera,g);
    if(dl_meridian_dust_enabled)
        grains+=moon_grains(buffer->grains+grains*GRAIN_VERTS/2,camera,g->elapsed);
    data_cache_hit_writeback(buffer,offsetof(MoonBuffer,grains)+grains*GRAIN_VERTS/2*sizeof(T3DVertPacked));
    rdpq_mode_fog(0);
    rdpq_mode_tlut(TLUT_NONE);
    rdpq_mode_combiner(RDPQ_COMBINER_SHADE);
    t3d_state_set_drawflags(T3D_FLAG_SHADED|T3D_FLAG_DEPTH);
    t3d_matrix_set(&buffer->matrix,false);
    lamp_cage(g,frame);
    /* Keep coverage AA on the opaque scene only. */
    rdpq_mode_antialias(AA_NONE);
    rdpq_mode_zbuf(true,false);
    rdpq_mode_blender(RDPQ_BLENDER_MULTIPLY);
    lamp_shadow(g,frame);
#ifdef DL_MERIDIAN_WINDOW
    moon_shadow(g,frame);
#endif
    for(int i=0;i<MOON_RAYS;i+=4){
        t3d_vert_load(&buffer->rays[i*RAY_VERTS/2],0,4*RAY_VERTS);
        rspq_block_run(moon_strip_commands);
    }
    for(int i=0;i<grains;i+=10){
        int count=grains-i>10?10:grains-i;
        t3d_vert_load(&buffer->grains[i*GRAIN_VERTS/2],0,count*GRAIN_VERTS);
        rspq_block_run(moon_grain_commands[count]);
    }
    submitted_triangles+=MOON_RAYS*12+grains*4;
    glow_draw();
}
