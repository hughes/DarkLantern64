/* Meridian only. The opaque pass owns depth. Feathered streaks and grains
 * test against it, without writing depth or shading the camera overlay. */
enum { MOON_RAYS = 2*DL_MERIDIAN_SHAFTS, MOON_SCALE = 1024,
       RAY_VERTS = 12, GRAIN_VERTS = 5, GRAIN_BATCH = 14, MAX_HALOS = 16 };
typedef struct {
    T3DMat4FP matrix;
    T3DVertPacked rays[MOON_RAYS*RAY_VERTS/2];
    T3DVertPacked grains[(2*DL_MERIDIAN_MOTES+MAX_HALOS)*GRAIN_VERTS/2];
} MoonBuffer;
/* Keep the fenced DMA buffers out of the 3 MiB boot image, including
 * the patrol and shadow comparison ROMs with framebuffer readback. */
static MoonBuffer *moon_buffers;
typedef struct {
    DlVec3 glass,axis,center[4];
    float width,spread[4];
} MoonRay;
typedef struct {
    MoonRay ray[MOON_RAYS];
    DlVec3 lo[MOON_RAYS/4],hi[MOON_RAYS/4];
    DlMotePath paths[DL_MERIDIAN_MOTES];
} MoonPaths;
static MoonPaths *moon_paths;
#ifdef DL_MERIDIAN_HYBRID
static bool hybrid_visible(DlVec3 lo,DlVec3 hi);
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

/* Collect fixed topology while recording an effect block. No frame-time
 * indexing or extra DMA buffers. The last partial command precedes TriSync. */
typedef struct { uint8_t indices[24]; unsigned count; } DlEffectFaces;
static inline void effect_face(DlEffectFaces *faces,unsigned a,unsigned b,unsigned c){
#ifdef DL_MERIDIAN_PRELIT
    faces->indices[faces->count++]=a;
    faces->indices[faces->count++]=b;
    faces->indices[faces->count++]=c;
    if(faces->count==sizeof faces->indices){
        t3d_tri_draw_inline(faces->indices,faces->count);
        faces->count=0;
    }
#else
    (void)faces;
    t3d_tri_draw(a,b,c);
#endif
}
static inline void effect_sync(const DlEffectFaces *faces){
#ifdef DL_MERIDIAN_PRELIT
    if(faces->count)t3d_tri_draw_inline(faces->indices,faces->count);
#else
    (void)faces;
#endif
    t3d_tri_sync();
}

#include "meridian_light.inc"
#include "meridian_bloom.inc"
#ifdef DL_MERIDIAN_WINDOW
#include "meridian_shadow.inc"
#endif

static void moon_prepare_rays(void){
    const DlVec3 moon={7.3f,20.85f,-29};
    /* Two chords through each opening, staggered to suggest the leadwork.
     * Width is perpendicular to the sight line and the direction of light.
     * Cross-section expands from the point source, fading into the floor. */
    for(int i=0;i<MOON_RAYS;++i){
        const DlMoonShaft *shaft=&dl_meridian_shafts[i/2];
        float u=((i&1)?.52f:-.48f)*shaft->chord-.23943f*shaft->center;
        DlVec3 glass={u,7.28f+shaft->center+.255f*u,-9.18f};
        DlVec3 axis=sub(glass,moon);
        float width=(.065f+1.63f*shaft->half_width)*((i&1)?.74f:1.18f);
        MoonRay *ray=&moon_paths->ray[i];
        ray->glass=glass;ray->axis=axis;ray->width=width;
        float length=-glass.y/axis.y;
        float alpha=(.61f+shaft->half_width*3.6f)*((i&1)?46:60);
        const float along[]={.0096f,length*.24f,length*.81f,length};
        const float gain[]={.39f,1,.52f,0};
        const uint32_t blue=(i&1)?0x80bfff00:0xbadaff00;
        for(int j=0;j<4;++j){
            DlVec3 center=add(glass,mul(axis,along[j]));
            ray->center[j]=center;
            ray->spread[j]=1+along[j];
            int k=i*RAY_VERTS+j*3;
            for(int f=0;f<GPU_FRAMES;++f)
                moon_vertex(moon_buffers[f].rays,k+1,center,blue|(unsigned)(gain[j]*alpha));
#ifdef DL_MERIDIAN_HYBRID
            /* The sight-dependent side vector never exceeds width. */
            DlVec3 *lo=&moon_paths->lo[i/4],*hi=&moon_paths->hi[i/4];
            if(i%4==0&&j==0)*lo=*hi=center;
            float r=width*ray->spread[j];
            DlVec3 radius={r,r,r};
            dl_room_extend(lo,hi,sub(center,radius));
            dl_room_extend(lo,hi,add(center,radius));
#endif
        }
    }
}

__attribute__((noinline))
static unsigned moon_rays(T3DVertPacked *pairs,const Camera *camera){
    unsigned visible=0;
    for(int group=0;group<MOON_RAYS/4;++group){
#ifdef DL_MERIDIAN_HYBRID
        if(!hybrid_visible(moon_paths->lo[group],moon_paths->hi[group]))continue;
#endif
        visible|=1u<<group;
        for(int i=group*4;i<group*4+4;++i){
            const MoonRay *ray=&moon_paths->ray[i];
            DlVec3 normal=cross(ray->axis,sub(camera->eye,ray->glass));
            DlVec3 side=mul(normal,ray->width/sqrtf(.01f+dot(normal,normal)));
            uint32_t blue=(i&1)?0x80bfff00:0xbadaff00;
            for(int j=0;j<4;++j){
                DlVec3 edge=mul(side,ray->spread[j]);
                int k=i*RAY_VERTS+j*3;
                moon_vertex(pairs,k,sub(ray->center[j],edge),blue);
                moon_vertex(pairs,k+2,add(ray->center[j],edge),blue);
            }
        }
    }
    return visible;
}

/* Four feathered tips around one bright sample. Only the last batch
 * can need one unused vertex for pair-aligned DMA. */
static void moon_diamond(T3DVertPacked *pairs,unsigned index,DlVec3 p,DlVec3 dx,DlVec3 dy,
                         uint32_t center,uint32_t tint){
    /* Five consecutive vertices span exactly three pairs in either parity.
     * Select the layout once. The camera right vector is horizontal, so
     * the two lateral tips and the center share the same quantized Y. */
    T3DVertPacked *q=pairs+((index*GRAIN_VERTS)>>1);
    int16_t *c,*left,*top,*right,*bottom;
    if(index&1){
        c=q[0].posB;left=q[1].posA;top=q[1].posB;right=q[2].posA;bottom=q[2].posB;
        q[0].rgbaB=center;
        q[1].rgbaA=q[1].rgbaB=q[2].rgbaA=q[2].rgbaB=tint;
    }else{
        c=q[0].posA;left=q[0].posB;top=q[1].posA;right=q[1].posB;bottom=q[2].posA;
        q[0].rgbaA=center;
        q[0].rgbaB=q[1].rgbaA=q[1].rgbaB=q[2].rgbaA=tint;
    }
    /* Multiplication by 1024 changes only the exponent. Keep each offset
     * in float until the final conversion so subpixel motion is unchanged. */
    p=mul(p,MOON_SCALE);
    float x=dx.x*MOON_SCALE,z=dx.z*MOON_SCALE;
    dy=mul(dy,MOON_SCALE);
    c[0]=(int16_t)p.x;c[2]=(int16_t)p.z;
    c[1]=left[1]=right[1]=(int16_t)p.y;
    left[0]=(int16_t)(p.x-x);right[0]=(int16_t)(p.x+x);
    left[2]=(int16_t)(p.z-z);right[2]=(int16_t)(p.z+z);
    top[0]=(int16_t)(p.x+dy.x);bottom[0]=(int16_t)(p.x-dy.x);
    top[1]=(int16_t)(p.y+dy.y);bottom[1]=(int16_t)(p.y-dy.y);
    top[2]=(int16_t)(p.z+dy.z);bottom[2]=(int16_t)(p.z-dy.z);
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

__attribute__((noinline))
static int moon_grains(T3DVertPacked *pairs,const Camera *camera,float seconds,int count){
    DlMeridianMote motes[DL_MERIDIAN_MOTES];
    dl_meridian_draw_motes(seconds,moon_paths->paths,motes);
    for(int i=0;i<DL_MERIDIAN_MOTES;++i){
        float value=motes[i].intensity;
        if(value<DL_MOTE_CUTOFF)continue;
        DlVec3 p=motes[i].position;
        DlVec3 rel=sub(p,camera->eye);
        float depth=dot(rel,camera->forward);
        if(depth<.33f)continue;
        float x=fabsf(rel.x*camera->right.x+rel.z*camera->right.z);
        if(x>depth*1.02f)continue;
        float y=fabsf(dot(rel,camera->up));
        if(y>depth*.55f)continue;
        /* Glints add a narrow horizontal arm when the mica turns. */
        float glint=clampf((value-.49f)*2,0,1);
        if((dl_bloom.mask&DL_GLOW_MICA)&&value>.26f){
            float shimmer=clampf((value-.26f)*1.45f,0,1);
            float halo=(3.9f+glint*5.2f)*depth/focal;
            /* The halo shares the grain's projection. It has a different
             * culling margin and its own bias. At z>=.33 the .34*z bias
             * cap cannot bind. Preserve the per-layer opacity tests. */
            float opacity=shimmer*182;
            if(opacity>=1&&glow_count<GLOW_MAX&&x<=depth+halo&&y<=.51f*depth+halo){
                GlowSource s={.point=sub(p,mul(rel,.003f/sqrtf(dot(rel,rel)))),
                              .depth=depth-.003f};
                glow_layer(DL_GLOW_MICA,&s,halo,halo,i%5==0?0xffca6200:0x95dfff00,opacity);
            }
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
static rspq_block_t *moon_strip_commands,*moon_grain_commands[GRAIN_BATCH+1];
static void moon_prepare(void){
    if(moon_strip_commands)return;
    moon_buffers=memalign(16,GPU_FRAMES*sizeof *moon_buffers);
    assertf(moon_buffers,"Cannot allocate Meridian frame buffers");
    memset(moon_buffers,0,GPU_FRAMES*sizeof *moon_buffers);
    moon_paths=malloc(sizeof *moon_paths);
    assertf(moon_paths,"Cannot allocate moonlight paths");
    dl_meridian_mote_paths(moon_paths->paths);
    moon_prepare_rays();
    glow_prepare();
    lamp_grid_prepare();
    rspq_block_begin();
    DlEffectFaces shaft_faces={0};
    for(int n=0;n<4*RAY_VERTS;n+=RAY_VERTS){
        for(int r=n;r<n+9;r+=3){
            for(int j=r;j<r+2;++j){
                effect_face(&shaft_faces,j,j+1,j+3);
                effect_face(&shaft_faces,j+1,j+4,j+3);
            }
        }
    }
    effect_sync(&shaft_faces);
    moon_strip_commands=rspq_block_end();
    for(int count=1;count<=GRAIN_BATCH;++count){
        int vertices=count*GRAIN_VERTS;
        rspq_block_begin();
        DlEffectFaces grain_faces={0};
        for(int n=0;n<vertices;n+=GRAIN_VERTS){
            effect_face(&grain_faces,n,n+1,n+2);
            effect_face(&grain_faces,n,n+2,n+3);
            effect_face(&grain_faces,n,n+3,n+4);
            effect_face(&grain_faces,n,n+4,n+1);
        }
        effect_sync(&grain_faces);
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
    unsigned rays=moon_rays(buffer->rays,camera);
    glow_begin(g,camera,frame);
    int grains=lamp_halos(buffer->grains,camera,g);
    if(dl_meridian_dust_enabled)
        grains=moon_grains(buffer->grains,camera,g->elapsed,grains);
    data_cache_hit_writeback(buffer,offsetof(MoonBuffer,grains)+(grains*GRAIN_VERTS+1)/2*sizeof(T3DVertPacked));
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
        if(!(rays&(1u<<(i/4))))continue;
        t3d_vert_load(&buffer->rays[i*RAY_VERTS/2],0,4*RAY_VERTS);
        rspq_block_run(moon_strip_commands);
        submitted_triangles+=4*12;
    }
    for(int i=0;i<grains;i+=GRAIN_BATCH){
        int count=grains-i>GRAIN_BATCH?GRAIN_BATCH:grains-i;
        t3d_vert_load(&buffer->grains[i*GRAIN_VERTS/2],0,(count*GRAIN_VERTS+1)&~1);
        rspq_block_run(moon_grain_commands[count]);
    }
    submitted_triangles+=grains*4;
    glow_draw();
}
