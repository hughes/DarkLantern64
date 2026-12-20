/* Late, local illumination of the CI8 flagstones. Reuse the resident tile
 * and its mapping. Only the lit quads need a denser interpolation grid. */
#include "meridian_probe.h"
enum { LAMP_GRID = PROBE_SIDE, LAMP_TILES = PROBE_PANELS, CAGE_SIDES = 6, CAGE_RINGS = 7 };
typedef struct {
    T3DVertPacked floor[LAMP_TILES][LAMP_GRID*LAMP_GRID/2];
    T3DVertPacked cage[32], shadow[5];
} LampBuffer;
/* Align every DMA source, including the second and third frame slots. */
_Static_assert(sizeof(LampBuffer)%16==0,"Meridian vertex buffer stride");
static int lamp_tile_count;
static bool lamp_grid_ready[GPU_FRAMES][LAMP_TILES];
static LampBuffer lamp_buffers[GPU_FRAMES] __attribute__((aligned(16)));
static rspq_block_t *lamp_grid_commands;
static DlProbeFrame lamp_probe;

static void lamp_probe_prepare(const DlGame *g){
    if(dl_meridian_probes_enabled)dl_probe_prepare(&lamp_probe,&g->lantern,g->door_open);
}

static void lamp_grid_prepare(void){
    if(lamp_grid_commands)return;
    rspq_block_begin();
    DlEffectFaces grid_faces={0};
    for(int y=0;y<LAMP_GRID-1;++y)for(int x=0;x<LAMP_GRID-1;++x){
        int a=y*LAMP_GRID+x;
        effect_face(&grid_faces,a,a+1,a+LAMP_GRID+1);
        effect_face(&grid_faces,a,a+LAMP_GRID+1,a+LAMP_GRID);
    }
    effect_sync(&grid_faces);
    lamp_grid_commands=rspq_block_end();
}

__attribute__((noinline))
static bool lamp_floor_legacy(const DlGame *g,const DlModelInstance *instance,const DlMesh *mesh,
                       GpuModel *model,unsigned frame){
    const DlLight *light=&g->lantern;
    if(light->intensity<=0 || mesh->vertex_count!=4 || !mesh->uvs ||
       strncmp(instance->id,"body-nave-",10))return false;
    const DlVec3 a=mesh->vertices[0],b=mesh->vertices[2],p=light->position;
    float dx=clampf(p.x,a.x,b.x)-p.x,dz=clampf(p.z,b.z,a.z)-p.z;
    const float radius2=2.35f*2.35f;
    if(dx*dx+dz*dz+p.y*p.y>=radius2)return false;
    LampBuffer *buffer=&lamp_buffers[frame];
    assertf(lamp_tile_count<LAMP_TILES,"Meridian floor grid over capacity");
    lamp_grid_ready[frame][lamp_tile_count]=false;
    T3DVertPacked *pairs=buffer->floor[lamp_tile_count++];
    float units=model->mesh->packed_units;
    for(int j=0;j<LAMP_GRID;++j)for(int i=0;i<LAMP_GRID;++i){
        int v=j*LAMP_GRID+i;
        const float u=i*(1.f/(LAMP_GRID-1)),t=j*(1.f/(LAMP_GRID-1));
        float x=a.x+(b.x-a.x)*u,z=a.z+(b.z-a.z)*t;
        float d2=(x-p.x)*(x-p.x)+(z-p.z)*(z-p.z)+p.y*p.y;
        float w=clampf(1-d2/radius2,0,1);
        /* Approximate shadow of the opaque armillary foot on the flat
         * receiver. Guard sight uses full LOS against the level colliders. */
        float along=clampf((-p.x*(x-p.x)+(-1.2f-p.z)*(z-p.z))/(d2-p.y*p.y+.0001f),0,1);
        float mx=p.x+along*(x-p.x),mz=p.z+1.2f+along*(z-p.z);
        if(mx*mx+mz*mz<.49f)w=0;
        unsigned strength=(unsigned)clampf(72*light->intensity*w*w/(1+.58f*d2),0,255);
        uint32_t color=0x01010100u*strength+255;
        T3DVertPacked *pair=&pairs[v/2];
        int16_t *pos=(v&1)?pair->posB:pair->posA,*st=(v&1)?pair->stB:pair->stA;
        pos[0]=(int16_t)roundf(x*units);pos[1]=0;pos[2]=(int16_t)roundf(z*units);
        st[0]=(int16_t)roundf(63*32*u);st[1]=(int16_t)roundf(31*32*(1-t));
        if(v&1)pair->rgbaB=color;else pair->rgbaA=color;
    }
    data_cache_hit_writeback(pairs,sizeof buffer->floor[0]);
    rdpq_set_prim_color(rgb(169,78,18));
    rdpq_mode_combiner(RDPQ_COMBINER1((PRIM,0,SHADE,TEX0),(0,0,0,SHADE)));
    t3d_state_set_drawflags(T3D_FLAG_SHADED|T3D_FLAG_TEXTURED|T3D_FLAG_DEPTH|T3D_FLAG_CULL_BACK);
    t3d_vert_load(pairs,0,LAMP_GRID*LAMP_GRID);
    rspq_block_run(lamp_grid_commands);
    rdpq_mode_combiner(RDPQ_COMBINER_TEX_SHADE);
    submitted_triangles+=2*(LAMP_GRID-1)*(LAMP_GRID-1);
    return true;
}

__attribute__((noinline))
static bool lamp_floor(const DlGame *g,const DlModelInstance *instance,const DlMesh *mesh,
                       GpuModel *model,unsigned frame,int texture){
    if(!dl_meridian_probes_enabled)
        return lamp_floor_legacy(g,instance,mesh,model,frame);
    if(texture<0||!probe_panel[texture]||mesh->vertex_count!=4)return false;
    unsigned panel=probe_panel[texture]-1;
    DlProbeMix mix;
    if(!dl_probe_panel(&mix,panel,&lamp_probe))return false;
    ++lamp_tile_count;
    T3DVertPacked *pairs=lamp_buffers[frame].floor[panel];
    if(!lamp_grid_ready[frame][panel]){
        const DlVec3 origin=mesh->vertices[0];
        DlVec3 du=sub(mesh->vertices[1],origin),dv=sub(mesh->vertices[3],origin);
        const float units=model->mesh->packed_units;
        for(int j=0;j<LAMP_GRID;++j)for(int i=0;i<LAMP_GRID;++i){
            int n=j*LAMP_GRID+i;
            float u=i*(1.f/(LAMP_GRID-1)),v=j*(1.f/(LAMP_GRID-1));
            DlVec3 p=add(origin,add(mul(du,u),mul(dv,v)));
            T3DVertPacked *pair=&pairs[n/2];
            int16_t *pos=n&1?pair->posB:pair->posA,*st=n&1?pair->stB:pair->stA;
            pos[0]=roundf(p.x*units);pos[1]=roundf(p.y*units);pos[2]=roundf(p.z*units);
            st[0]=roundf((g->level->textures[texture].width-1)*32*u);
            st[1]=roundf((g->level->textures[texture].height-1)*32*(1-v));
        }
        lamp_grid_ready[frame][panel]=true;
    }
    for(unsigned i=0;i<LAMP_GRID*LAMP_GRID/2;++i){
        pairs[i].rgbaA=dl_probe_color(&mix,2*i);
        pairs[i].rgbaB=dl_probe_color(&mix,2*i+1);
    }
    data_cache_hit_writeback(pairs,sizeof lamp_buffers[frame].floor[panel]);
    rdpq_set_prim_color(rgb(255,255,255));
    rdpq_mode_combiner(RDPQ_COMBINER1((PRIM,0,SHADE,TEX0),(0,0,0,SHADE)));
    t3d_state_set_drawflags(T3D_FLAG_SHADED|T3D_FLAG_TEXTURED|T3D_FLAG_DEPTH|T3D_FLAG_CULL_BACK);
    t3d_vert_load(pairs,0,LAMP_GRID*LAMP_GRID);
    rspq_block_run(lamp_grid_commands);
    rdpq_mode_combiner(RDPQ_COMBINER_TEX_SHADE);
    submitted_triangles+=2*(LAMP_GRID-1)*(LAMP_GRID-1);
    return true;
}

/* The bail joins the glove to the free-hanging hexagonal brass cage. */
static void lamp_cage(const DlGame *g,unsigned frame){
    if(g->lantern.intensity<=0)return;
    LampBuffer *buffer=&lamp_buffers[frame];
    T3DVertPacked *pairs=buffer->cage;
    DlVec3 center=g->lantern.position,grip=g->lantern_grip;
    static const float x[]={1,.5f,-.5f,-1,-.5f,.5f},z[]={0,.866f,.866f,0,-.866f,-.866f};
    static const float height[]={-.189f,-.15f,-.115f,.088f,.117f,.146f,.207f};
    static const float radius[]={.035f,.141f,.11f,.104f,.137f,.107f,.037f};
    static const uint32_t colors[]={0x31150aff,0xbc7123ff,0xff880aff,0xfff5aaff,0x683112ff,0xe39a35ff,0x562812ff};
    for(int r=0;r<CAGE_RINGS;++r)for(int i=0;i<CAGE_SIDES;++i){
        DlVec3 q={center.x+radius[r]*x[i],center.y+height[r],center.z+radius[r]*z[i]};
        moon_vertex(pairs,r*CAGE_SIDES+i,q,colors[r]);
    }
    int count=CAGE_RINGS*CAGE_SIDES;
    for(int k=0;k<4;++k){
        int i=k==3?5:k*2;
        DlVec3 d={x[i],0,z[i]},t={z[i]*.014f,0,-x[i]*.014f};
        DlVec3 a=add(center,mul(d,.122f)),b=a;
        a.y-=.136f;b.y+=.122f;
        if(k==3){
            t=(DlVec3){.023f,0,0};
            a=center;a.y+=.175f;b=grip;
        }
        moon_vertex(pairs,count++,sub(a,t),0x4a1c08ff);
        moon_vertex(pairs,count++,add(a,t),0x7a3d13ff);
        moon_vertex(pairs,count++,add(b,t),0xb2742aff);
        moon_vertex(pairs,count++,sub(b,t),0x672e0aff);
    }
    moon_vertex(pairs,count++,add(center,(DlVec3){0,-.2f,0}),0x431906ff);
    moon_vertex(pairs,count++,add(center,(DlVec3){0,.211f,0}),0xdfaa48ff);
    data_cache_hit_writeback(pairs,sizeof buffer->cage);
    t3d_vert_load(pairs,0,count);
#ifdef DL_MERIDIAN_HYBRID
    /* Positions follow the wrist. The 92 face indices never change. */
    static rspq_block_t *cage_commands;
    if(!cage_commands){
        rspq_block_begin();
#endif
    DlEffectFaces cage_faces={0};
    for(int i=0;i<CAGE_SIDES;++i){
        int j=(i+1)%CAGE_SIDES;
        effect_face(&cage_faces,count-2,j,i);
        effect_face(&cage_faces,count-1,36+i,36+j);
        for(int k=0;k<36;k+=6){
            effect_face(&cage_faces,k+i,k+j,k+i+6);
            effect_face(&cage_faces,k+j,k+j+6,k+i+6);
        }
    }
    for(int i=42;i<count-2;i+=4){
        effect_face(&cage_faces,i,i+1,i+2);
        effect_face(&cage_faces,i,i+2,i+3);
    }
    effect_sync(&cage_faces);
#ifdef DL_MERIDIAN_HYBRID
        cage_commands=rspq_block_end();
    }
    rspq_block_run(cage_commands);
#endif
    submitted_triangles+=92;
}

/* A feathered contact shadow under the watchman, biased away from the flame. */
static void lamp_shadow(const DlGame *g,unsigned frame){
    if(g->lantern.intensity<=0)return;
    DlVec3 feet=g->enemies[0].position;
    feet.y+=.012f;
    DlVec3 away=sub(feet,g->lantern.position);away.y=0;
    DlVec3 p=add(feet,mul(away,.34f));
    T3DVertPacked *pairs=lamp_buffers[frame].shadow;
    moon_vertex(pairs,0,p,0x0e0808d8);
    for(int i=0;i<8;++i){
        float a=i*.78539816f;
        DlVec3 dir={cosf(a),0,sinf(a)};
        DlVec3 edge=add(mul(dir,.43f),mul(away,1.66f*dot(dir,away)));
        moon_vertex(pairs,i+1,add(p,edge),0x10080500);
    }
    data_cache_hit_writeback(pairs,sizeof lamp_buffers[frame].shadow);
    t3d_vert_load(pairs,0,10);
    for(int i=1;i<=8;++i)t3d_tri_draw(0,i,i==8?1:i+1);
    t3d_tri_sync();
    submitted_triangles+=8;
}
