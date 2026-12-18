/* One writable palette bank per detailed material on each display buffer.
 * A pair of gate leaves may share a bank with the stone surround. The RSP
 * fence protects geometry, display reacquisition protects palettes. */
#include "meridian_page_geometry.h"
#include "meridian_focus.h"
typedef struct {
    uint32_t key;
    int surface;
    unsigned pins;
    uint16_t colors[DL_PAGES_PER_SURFACE][256] __attribute__((aligned(16)));
} DetailBank;
enum { DETAIL_PAIRS=(DETAIL_VERTEX_BUDGET+64*DL_PAGE_ACTIVE)/2 };
typedef struct {
    DlMeridianPage records[DL_PAGE_SLOTS];
    DetailBank banks[GPU_FRAMES*DL_PAGE_ACTIVE];
    T3DVertPacked vertices[GPU_FRAMES][DETAIL_PAIRS] __attribute__((aligned(16)));
} DetailArena;
static DetailArena *detail;
static void detail_prepare(void){
    /* A fixed allocation for the standalone scene. Keep the small boot image
     * able to show the missing Expansion Pak screen on a 4 MiB console. */
    if(detail)return;
    detail=memalign(16,sizeof *detail);
    assertf(detail,"Cannot allocate chamber streaming buffers");
    memset(detail->banks,0,sizeof detail->banks);
    dl_pages_init(detail->records);
}
static unsigned detail_drawn,detail_used;
static uint64_t detail_mask;
static int detail_pier=-1;
static unsigned detail_hold[64];

static void detail_group(const int *set){
    unsigned ready=0;
    for(int i=0;i<4;++i)ready+=dl_pages_surface(set[i])>=0;
    for(int i=0;i<4;++i)detail_hold[set[i]]=ready!=4;
}

static void detail_acquire(void){
    for(int i=0;i<GPU_FRAMES*DL_PAGE_ACTIVE;++i)
        detail->banks[i].pins&=~(1u<<archive_slot);
}

static DetailBank *detail_bank(int surface,uint32_t key){
    DetailBank *bank=NULL;
    for(int i=0;i<GPU_FRAMES*DL_PAGE_ACTIVE;++i){
        DetailBank *b=&detail->banks[i];
        if(b->key==key&&b->surface==surface){bank=b;break;}
        if(!b->pins&&(!bank||!b->key))bank=b;
    }
    assertf(bank,"Too many active CI8 detail palettes");
    if(bank->surface!=surface)bank->key=0;
    bank->surface=surface;
    bank->pins|=1u<<archive_slot;
    return bank;
}

/* A Q15 factor rounded upwards preserves exact half-way cases for all
 * 5-bit colors. Divide once per changed base channel, not per page entry. */
static unsigned detail_gain(unsigned base,unsigned current){
    base&=31;current&=31;
    return base?(current*32768+base-1)/base:32768;
}

static void detail_colors(int surface,unsigned tile,const uint16_t *lit,DetailBank *bank){
    struct Gain { unsigned r,g,b,changed; } gains[256];
    for(int i=0;i<256;++i){
        unsigned old=archive_full[tile][i],now=lit[i];
        gains[i].changed=old!=now;
        if(old==now)continue;
        gains[i].r=detail_gain(old>>11,now>>11);
        gains[i].g=detail_gain(old>>6,now>>6);
        gains[i].b=detail_gain(old>>1,now>>1);
    }
    for(int page=0;page<DL_PAGES_PER_SURFACE;++page){
        const DlMeridianPage *data=dl_pages_get(surface,page);
        for(int i=0;i<256;++i){
            const struct Gain *k=&gains[archive_indices[tile][data->texel[i]]];
            unsigned code=data->palette[i];
            if(k->changed){
                unsigned r=((code>>11)*k->r+16384)>>15;
                unsigned g=(((code>>6)&31)*k->g+16384)>>15;
                unsigned b=(((code>>1)&31)*k->b+16384)>>15;
                code=(r<<11)|(g<<6)|(b<<1)|1;
            }
            bank->colors[page][i]=code;
        }
    }
    data_cache_hit_writeback(bank->colors,sizeof bank->colors);
}

static T3DVertPacked *detail_alloc(unsigned frame,unsigned vertices){
    unsigned first=detail_used;
    detail_used+=vertices/2;
    assertf(!(vertices&1)&&detail_used<=DETAIL_PAIRS,"CI8 detail vertex overflow");
    return detail->vertices[frame]+first;
}

/* Interpolate already-lit corners using the same triangle and object space
 * as the resident mesh. This preserves pier facets and gate state changes. */
static void detail_batch(unsigned frame,const DetailBatch *batch,const uint8_t *base){
    T3DVertPacked *pairs=detail_alloc(frame,batch->vertices);
    for(unsigned n=0;n<batch->vertices;++n){
        const DetailVertex *v=&detail_points[batch->vertex+n];
        T3DVertPacked *pair=&pairs[n/2];
        memcpy(n&1?pair->posB:pair->posA,v->pos,sizeof v->pos);
        memcpy(n&1?pair->stB:pair->stA,v->st,sizeof v->st);
        uint32_t color=0xffffffff;
        if(base){
            const uint8_t *a=base+4*v->source[0],*b=base+4*v->source[1],*c=base+4*v->source[2];
            unsigned u=v->weight[0],w=v->weight[1];
            color=0;
            for(int k=0;k<3;++k)
                color=(color<<8)|((a[k]*u+b[k]*w+c[k]*(255-u-w)+127)/255);
            color=(color<<8)|255;
        }
        if(n&1)pair->rgbaB=color;else pair->rgbaA=color;
    }
    data_cache_hit_writeback(pairs,batch->vertices/2*sizeof *pairs);
    t3d_vert_load(pairs,0,batch->vertices);
    const uint8_t *tri=detail_indices+batch->index;
    for(int i=0;i<batch->indices;i+=3)t3d_tri_draw(tri[i],tri[i+1],tri[i+2]);
    t3d_tri_sync();
    submitted_triangles+=batch->indices/3;
}

static void detail_quad(unsigned frame,unsigned page,bool portrait,const DlMesh *mesh,const DlProbeMix *mix){
    T3DVertPacked *pairs=detail_alloc(frame,4);
    DlVec3 origin=mesh->vertices[0],du=sub(mesh->vertices[1],origin),dv=sub(mesh->vertices[3],origin);
    for(int n=0;n<4;++n){
        int right=n==1||n==2,top=n>=2;
        int x=page%4+right,y=3-page/4+top;
        DlVec3 p=add(origin,add(mul(du,x*.25f),mul(dv,y*.25f)));
        T3DVertPacked *pair=&pairs[n/2];
        int16_t *pos=n&1?pair->posB:pair->posA,*st=n&1?pair->stB:pair->stA;
        pos[0]=roundf(p.x*1024);pos[1]=roundf(p.y*1024);pos[2]=roundf(p.z*1024);
        st[0]=32*(1+61*(portrait?!top:right));
        st[1]=32*(1+29*(portrait?right:!top));
        unsigned sample=((y*7+2)/4)*8+(x*7+2)/4;
        uint32_t rgba=mix?dl_probe_color(mix,sample):255u;
        if(n&1)pair->rgbaB=rgba;else pair->rgbaA=rgba;
    }
    data_cache_hit_writeback(pairs,2*sizeof *pairs);
    t3d_vert_load(pairs,0,4);
    t3d_tri_draw(0,1,2);t3d_tri_draw(0,2,3);
    t3d_tri_sync();
    submitted_triangles+=2;
}

static void detail_other_piers(GpuModel *model,unsigned frame){
    if(dl_archive.transport)archive_bind(PIER_SHADE_TILE);
    else rdpq_sprite_upload(TILE0,textures[FOCUS_SHADE],&(rdpq_texparms_t){
        .s.repeats=REPEAT_INFINITE,.t.repeats=REPEAT_INFINITE});
    ++texture_uploads;
    rdpq_mode_combiner(RDPQ_COMBINER_TEX_SHADE);
    rdpq_mode_filter(FILTER_BILINEAR);
    t3d_state_set_drawflags(T3D_FLAG_SHADED|T3D_FLAG_TEXTURED|T3D_FLAG_DEPTH|T3D_FLAG_CULL_BACK);
    t3d_segment_set(T3D_SEGMENT_2,model->matrices[frame]);
    t3d_segment_set(T3D_SEGMENT_1,model->vertices[frame][0]);
    unsigned last=pier_control[0];
    for(unsigned i=0;i<model->command_count;++i){
        unsigned lamp=pier_control[i];
        if((int)lamp==detail_pier)continue;
        if(dl_archive.transport&&dl_archive.levels[lamp]!=dl_archive.levels[last])
            chamber_tlut(PIER_SHADE_TILE,lamp);
        rspq_block_run(model->commands[i]);
        last=lamp;
    }
}

static void detail_panel(const DlGame *g,int index,GpuModel *model,unsigned frame,int texture,int surface){
    const DlModelInstance *instance=&g->level->models[index];
    const DlMesh *mesh=&g->level->meshes[instance->mesh];
    unsigned tile=archive_tile[texture]-1,shape=detail_mesh[instance->mesh];
    assertf((shape||mesh->vertex_count==4)&&tile<ARCHIVE_TILES&&model->mesh->packed_units==1024,
            "Unexpected detail receiver");
    const uint8_t *base=NULL,*levels=dl_archive.levels;
    unsigned slot=tile,count=DL_CHAMBER_LAMPS;
    if(tile==PIER_SHADE_TILE){
        assertf(detail_pier>=4&&detail_pier<12,"Missing pier selection");
        detail_other_piers(model,frame);
        submitted_triangles+=mesh->index_count/3-((detail_pier&3)==3||detail_pier==5?32:64);
        slot=detail_pier==4?tile:ARCHIVE_TILES+(unsigned)detail_pier-5;
        levels+=detail_pier;
        count=1;
    }
    if(texture==FOCUS_PIER||texture==FOCUS_SHADE)
        base=inline_lighting(g,index)?instance->baked_colors[g->door_open]:
             (const uint8_t*)&night_colors[g->door_open][models[index].triangle_start];
    DlProbeMix mix;
    bool lamp=dl_meridian_probes_enabled&&probe_panel[texture]&&
        dl_probe_mix(&mix,probe_panel[texture]-1,&g->lantern,g->door_open);
    if(lamp)++lamp_tile_count;
    bool relit=dl_archive.transport&&(count==1?*levels!=4:archive_key!=CHAMBER_FULL_KEY);
    uint32_t key=count==1?chamber_key(levels,count):archive_key;
    uint32_t display_key=chamber_display_key(key);
    DetailBank *bank=relit?detail_bank(surface,display_key):NULL;
    if(bank&&bank->key!=display_key){
        DlProfileMark begin=dl_profile_mark();
        const uint16_t *lit=chamber_display_palette(slot,tile,levels,count,key);
        detail_colors(surface,tile,lit,bank);
        bank->key=display_key;
        archive_ticks+=animation_elapsed_ticks(begin);
    }
    rdpq_mode_tlut(TLUT_RGBA16);
    rdpq_set_prim_color(rgb(255,255,255));
    rdpq_mode_combiner(RDPQ_COMBINER1((PRIM,0,SHADE,TEX0),(0,0,0,SHADE)));
    if(shape)rdpq_mode_combiner(RDPQ_COMBINER_TEX_SHADE);
    rdpq_mode_filter(FILTER_BILINEAR);
    t3d_state_set_drawflags(T3D_FLAG_SHADED|T3D_FLAG_TEXTURED|T3D_FLAG_DEPTH|
                            (instance->double_sided?0:T3D_FLAG_CULL_BACK));
    t3d_matrix_set(&model->matrices[frame][0],false);
    for(int page=0;page<DL_PAGES_PER_SURFACE;++page){
        DetailRange r=shape?detail_ranges[shape-1][page]:(DetailRange){0,0};
        if(shape&&!r.count)continue;
        const DlMeridianPage *data=dl_pages_get(surface,page);
        assertf(data,"Partial detail receiver");
        rdpq_tex_upload_tlut((void*)(bank?bank->colors[page]:data->palette),0,256);
        surface_t indices=surface_make_linear((void*)data->indices,FMT_CI8,64,32);
        rdpq_tex_upload(TILE0,&indices,NULL);
        ++detail_drawn;
        ++texture_uploads;
        if(!shape)detail_quad(frame,page,archive_width[tile]==32,mesh,lamp?&mix:NULL);
        for(int i=r.first;i<r.first+r.count;++i){
            const DetailBatch *b=&detail_batches[i];
            if(!b->lamp||b->lamp==detail_pier)detail_batch(frame,b,base);
        }
    }
    detail_mask|=UINT64_C(1)<<surface;
    rdpq_mode_combiner(RDPQ_COMBINER_TEX_SHADE);
}
