/* One writable palette bank per detailed material on each display buffer.
 * A pair of gate leaves may share a bank with the stone surround. The RSP
 * fence protects geometry, display reacquisition protects palettes. */
#include "meridian_page_geometry.h"
#include "meridian_focus.h"
#include "meridian_detail_palette.h"
#include "meridian_fade_data.h"

/* One transfer at startup, after the Expansion Pak check. Loading only
 * referenced prefixes keeps the four uniform detail states compact.
 * A missing or damaged table leaves the exact live evaluator available. */
static const uint16_t *detail_fades;

static const uint16_t *detail_fade_row(unsigned surface,unsigned page,unsigned step){
    unsigned i=surface*DL_PAGES_PER_SURFACE+page;
    unsigned offset=meridian_fade_offset[i];
    unsigned stride=meridian_fade_offset[i+1]-offset;
    /* Four contiguous, eight-byte aligned prefixes. The cooker reserves
     * a final 512-byte guard for the last full TLUT read. */
    return detail_fades+16*offset+4*step*stride;
}
typedef struct {
    uint32_t key;
    int surface;
    unsigned pins;
    bool original;
#ifdef DL_MERIDIAN_HYBRID
    uint16_t ready,relit,initialized;
#else
    uint16_t prefix[DL_PAGES_PER_SURFACE];
#endif
    uint16_t colors[DL_PAGES_PER_SURFACE][256] __attribute__((aligned(16)));
} DetailBank;
enum { DETAIL_PAIRS=(DETAIL_VERTEX_BUDGET+64*DL_PAGE_ACTIVE)/2 };
typedef struct {
    DlMeridianPage records[DL_PAGE_SLOTS];
    DetailBank banks[GPU_FRAMES*DL_PAGE_ACTIVE];
    const DlMesh *flat_owner[DL_PAGE_SURFACES];
    T3DVertPacked flat[DL_PAGE_SURFACES][2*DL_PAGES_PER_SURFACE] __attribute__((aligned(16)));
    T3DVertPacked vertices[GPU_FRAMES][DETAIL_PAIRS] __attribute__((aligned(16)));
#ifdef DL_MERIDIAN_HYBRID
    float fog[MAX_MESH_VERTICES];
    const uint16_t *nave[50][DL_PAGES_PER_SURFACE];
    struct { DlVec3 lo,hi; } bounds[sizeof detail_batches/sizeof detail_batches[0]];
    struct {
        T3DVertPacked *pairs;
        rspq_block_t *triangles;
    } white[sizeof detail_batches/sizeof detail_batches[0]];
#endif
} DetailArena;
static DetailArena *detail;
#ifdef DL_MERIDIAN_HYBRID
#include "meridian_nave.h"
static const uint16_t *nave_data;
static void detail_prepare_white(void);

static void detail_prepare_nave(void){
    /* The small directory points into a single immutable DMA allocation.
     * Resolve its offsets once, including entries after invisible pages. */
    const uint16_t *data=chamber_preload("/meridian.nave",MERIDIAN_NAVE_BYTES,MERIDIAN_NAVE_CRC32);
    if(data&&!dl_nave_index(data,MERIDIAN_NAVE_BYTES,meridian_nave_units,detail->nave)){
        free((void*)data);
        data=NULL;
    }
    nave_data=data;
    debugf("DL64 nave_cache bytes=%lu\n",data?(unsigned long)MERIDIAN_NAVE_BYTES:0ul);
}
#endif
static void detail_prepare(void){
    /* A fixed allocation for the standalone scene. Keep the small boot image
     * able to show the missing Expansion Pak screen on a 4 MiB console. */
    if(detail)return;
    detail=memalign(16,sizeof *detail);
    assertf(detail,"Cannot allocate chamber streaming buffers");
    memset(detail->banks,0,sizeof detail->banks);
    memset(detail->flat_owner,0,sizeof detail->flat_owner);
    /* The stock RSP still unpacks unused normals. Give both overlays
     * deterministic input even when the arena reuses dirty heap memory. */
    memset(detail->flat,0,sizeof detail->flat);
    memset(detail->vertices,0,sizeof detail->vertices);
#ifdef DL_MERIDIAN_HYBRID
    gpu_vertex_fog=detail->fog;
    dl_pages_materials(archive_tile,archive_indices);
    detail_prepare_white();
    /* Clipped receivers have immutable packed positions. Keep the bounds
     * separate for each pier sharing a texture and page number. */
    for(unsigned i=0;i<sizeof detail_batches/sizeof detail_batches[0];++i){
        const DetailBatch *b=&detail_batches[i];
        int lo[3]={32767,32767,32767},hi[3]={-32768,-32768,-32768};
        for(unsigned j=0;j<b->vertices;++j){
            const int16_t *p=detail_points[b->vertex+j].pos;
            for(unsigned k=0;k<3;++k){
                if(p[k]<lo[k])lo[k]=p[k];
                if(p[k]>hi[k])hi[k]=p[k];
            }
        }
        detail->bounds[i].lo=(DlVec3){lo[0]/1024.f,lo[1]/1024.f,lo[2]/1024.f};
        detail->bounds[i].hi=(DlVec3){hi[0]/1024.f,hi[1]/1024.f,hi[2]/1024.f};
    }
#endif
    dl_pages_init(detail->records);
    detail_fades=chamber_preload("/meridian.fades",MERIDIAN_FADE_BYTES,MERIDIAN_FADE_CRC32);
#ifdef DL_MERIDIAN_HYBRID
    detail_prepare_nave();
#endif
    debugf("DL64 detail_fades bytes=%lu\n",detail_fades?(unsigned long)MERIDIAN_FADE_BYTES:0ul);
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
        /* Prefer empty banks, then unpinned copies of this surface so
         * their immutable black tails survive across lamp changes. */
        if(!b->pins&&(!bank||!b->key||
            (bank->key&&bank->surface!=surface&&b->surface==surface)))bank=b;
    }
    assertf(bank,"Too many active CI8 detail palettes");
    if(bank->surface!=surface){
        bank->key=0;
#ifdef DL_MERIDIAN_HYBRID
        bank->initialized=0;
#endif
    }
    bank->surface=surface;
    bank->pins|=1u<<archive_slot;
    return bank;
}

#ifdef DL_MERIDIAN_HYBRID
static void detail_colors(int surface,unsigned tile,const uint16_t *lit,DetailBank *bank,unsigned visible){
    DlDetailGain gains[256];
    uint32_t changed[8]={0};
    bank->original=lit==archive_full[tile]||!dl_detail_changes(gains,archive_full[tile],lit,changed);
    if(bank->original){bank->ready=0xffff;return;}
    /* A later view can expose more pages while the display owns earlier
     * rows. Only write newly needed, independently aligned TLUTs. */
    unsigned missing=visible&~bank->ready;
    for(unsigned page=0;page<DL_PAGES_PER_SURFACE;++page){
        unsigned bit=1u<<page;
        if(!(missing&bit))continue;
        const DlMeridianPage *data=dl_pages_get(surface,page);
        if(!dl_detail_affected(&data->map,changed))continue;
        uint16_t *out=bank->colors[page];
        unsigned count=data->map.count;
        if(!(bank->initialized&bit)){
            memcpy(out+count,data->palette+count,(256-count)*sizeof *out);
            bank->initialized|=bit;
            count=256;
        }
        dl_detail_relight(out,data->palette,NULL,data->map.index,gains,data->map.count);
        data_cache_hit_writeback(out,count*sizeof *out);
        bank->relit|=bit;
    }
    bank->ready|=missing;
}
#else
static void detail_colors(int surface,unsigned tile,const uint16_t *lit,DetailBank *bank){
    DlDetailGain gains[256];
    bool fresh=!bank->key||bank->original;
    /* A global dimmer change can leave an entire receiver unchanged.
     * Use the pinned pages' original TLUTs for this display key. */
    bank->original=!dl_detail_gains(gains,archive_full[tile],lit);
    if(bank->original)return;
    for(int page=0;page<DL_PAGES_PER_SURFACE;++page){
        const DlMeridianPage *data=dl_pages_get(surface,page);
        uint16_t *out=bank->colors[page];
        if(fresh)bank->prefix[page]=dl_detail_prefix(out,data->palette);
        dl_detail_relight(out,data->palette,data->texel,archive_indices[tile],gains,bank->prefix[page]);
    }
    data_cache_hit_writeback(bank->colors,sizeof bank->colors);
}
#endif

static T3DVertPacked *detail_alloc(unsigned frame,unsigned vertices){
    unsigned first=detail_used;
    detail_used+=vertices/2;
    assertf(!(vertices&1)&&detail_used<=DETAIL_PAIRS,"CI8 detail vertex overflow");
    return detail->vertices[frame]+first;
}

/* Interpolate already-lit corners using the same triangle and object space
 * as the resident mesh. This preserves pier facets and gate state changes. */
static inline void detail_pack(T3DVertPacked *pairs,const DetailBatch *batch,const uint8_t *base){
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
}

static inline void detail_triangles(const DetailBatch *batch){
    const uint8_t *tri=detail_indices+batch->index;
#ifdef DL_MERIDIAN_PRELIT
    t3d_tri_draw_inline(tri,batch->indices);
#else
    for(int i=0;i<batch->indices;i+=3)t3d_tri_draw(tri[i],tri[i+1],tri[i+2]);
#endif
    t3d_tri_sync();
}

#ifdef DL_MERIDIAN_HYBRID
/* Non-lamp batches are candidates for immutable white vertices. The
 * single textured pier also has lamp zero, so drawing still checks base.
 * These addresses live as long as the chamber and never need a frame fence. */
static void detail_prepare_white(void){
    const unsigned count=sizeof detail_batches/sizeof *detail_batches;
    unsigned bytes=0;
    memset(detail->white,0,sizeof detail->white);
    for(unsigned i=0;i<count;++i)
        if(!detail_batches[i].lamp)bytes+=detail_batches[i].vertices/2*sizeof(T3DVertPacked);
    if(!bytes)return;
    T3DVertPacked *storage=memalign(16,bytes);
    if(!storage)return; /* The original per-frame scratch still covers every batch. */
    memset(storage,0,bytes);
    T3DVertPacked *pairs=storage;
    for(unsigned i=0;i<count;++i){
        const DetailBatch *b=&detail_batches[i];
        if(b->lamp)continue;
        detail_pack(pairs,b,NULL);
        detail->white[i].pairs=pairs;
        pairs+=b->vertices/2;
        /* Record repeated index sequences only. Position data, the active
         * modelview and the page palette remain independent of the block. */
        for(unsigned j=0;j<i;++j){
            const DetailBatch *other=&detail_batches[j];
            if(other->lamp||other->indices!=b->indices||
               memcmp(detail_indices+other->index,detail_indices+b->index,b->indices))continue;
            if(!detail->white[j].triangles){
                rspq_block_begin();
                detail_triangles(b);
                detail->white[j].triangles=rspq_block_end();
            }
            detail->white[i].triangles=detail->white[j].triangles;
            break;
        }
    }
    data_cache_hit_writeback(storage,bytes);
}
#endif

static void detail_batch(unsigned frame,const DetailBatch *batch,const uint8_t *base){
#ifdef DL_MERIDIAN_HYBRID
    unsigned i=batch-detail_batches;
    if(!base&&detail->white[i].pairs){
        t3d_vert_load(detail->white[i].pairs,0,batch->vertices);
        if(detail->white[i].triangles)rspq_block_run(detail->white[i].triangles);
        else detail_triangles(batch);
        submitted_triangles+=batch->indices/3;
        return;
    }
#endif
    T3DVertPacked *pairs=detail_alloc(frame,batch->vertices);
    detail_pack(pairs,batch,base);
    data_cache_hit_writeback(pairs,batch->vertices/2*sizeof *pairs);
    t3d_vert_load(pairs,0,batch->vertices);
    detail_triangles(batch);
    submitted_triangles+=batch->indices/3;
}

/* The 16 quads of a planar material meet on a 5 by 5 grid. Evaluate
 * each position and lantern sample once, then fan out to the 64 page
 * corners. Only the texture coordinates jump at a page boundary. */
static T3DVertPacked *detail_grid(unsigned frame,int surface,bool portrait,const DlMesh *mesh,const DlProbeMix *mix){
    /* Flat grids outside the moving light have immutable coordinates,
     * UVs and colors. A different mesh or an active probe uses scratch. */
    if(!mix&&detail->flat_owner[surface]==mesh)return detail->flat[surface];
    T3DVertPacked *pairs;
    if(!mix&&!detail->flat_owner[surface]){
        detail->flat_owner[surface]=mesh;
        pairs=detail->flat[surface];
    }else pairs=detail_alloc(frame,4*DL_PAGES_PER_SURFACE);
    DlVec3 origin=mesh->vertices[0],du=sub(mesh->vertices[1],origin),dv=sub(mesh->vertices[3],origin);
    struct Point { int16_t pos[3]; uint32_t color; } grid[25];
    for(int y=0;y<5;++y)for(int x=0;x<5;++x){
        struct Point *v=&grid[y*5+x];
        DlVec3 p=add(origin,add(mul(du,x*.25f),mul(dv,y*.25f)));
        v->pos[0]=roundf(p.x*1024);v->pos[1]=roundf(p.y*1024);v->pos[2]=roundf(p.z*1024);
        unsigned sample=((y*7+2)/4)*8+(x*7+2)/4;
        v->color=mix?dl_probe_color(mix,sample):255u;
    }
    for(int page=0;page<DL_PAGES_PER_SURFACE;++page){
        struct Point *p=&grid[(3-page/4)*5+page%4];
        T3DVertPacked *q=pairs+2*page;
        memcpy(q[0].posA,p[0].pos,sizeof p->pos);q[0].rgbaA=p[0].color;
        memcpy(q[0].posB,p[1].pos,sizeof p->pos);q[0].rgbaB=p[1].color;
        memcpy(q[1].posA,p[6].pos,sizeof p->pos);q[1].rgbaA=p[6].color;
        memcpy(q[1].posB,p[5].pos,sizeof p->pos);q[1].rgbaB=p[5].color;
        q[0].stA[0]=portrait?1984:32;q[0].stA[1]=portrait?32:960;
        q[0].stB[0]=1984;q[0].stB[1]=960;
        q[1].stA[0]=portrait?32:1984;q[1].stA[1]=portrait?960:32;
        q[1].stB[0]=32;q[1].stB[1]=32;
    }
    data_cache_hit_writeback(pairs,2*DL_PAGES_PER_SURFACE*sizeof *pairs);
    return pairs;
}

#ifdef DL_MERIDIAN_HYBRID
/* All 16 pages share the same UVs and quantized corners across lighting
 * changes. Copy their immutable template into fenced storage and replace
 * only RGBA. During a fade the resident pass just lit the full 8x8 grid. */
static T3DVertPacked *detail_lit_grid(unsigned frame,int surface,bool portrait,const DlMesh *mesh,
                                      const DlProbeMix *mix,const T3DVertPacked *resident){
    if(detail->flat_owner[surface]&&detail->flat_owner[surface]!=mesh)
        return detail_grid(frame,surface,portrait,mesh,mix);
    const T3DVertPacked *flat=detail_grid(frame,surface,portrait,mesh,NULL);
    T3DVertPacked *pairs=detail_alloc(frame,4*DL_PAGES_PER_SURFACE);
    memcpy(pairs,flat,sizeof detail->flat[0]);
    uint32_t grid[25];
    for(unsigned y=0;y<5;++y)for(unsigned x=0;x<5;++x){
        unsigned i=((y*7+2)/4)*8+(x*7+2)/4;
        grid[5*y+x]=resident?(i&1?resident[i/2].rgbaB:resident[i/2].rgbaA):dl_probe_color(mix,i);
    }
    for(unsigned page=0;page<DL_PAGES_PER_SURFACE;++page){
        const uint32_t *c=grid+(3-page/4)*5+page%4;
        T3DVertPacked *q=pairs+2*page;
        q[0].rgbaA=c[0];q[0].rgbaB=c[1];
        q[1].rgbaA=c[6];q[1].rgbaB=c[5];
    }
    data_cache_hit_writeback(pairs,sizeof detail->flat[0]);
    return pairs;
}
#else
static void detail_quad(T3DVertPacked *pairs){
    t3d_vert_load(pairs,0,4);
    t3d_tri_draw(0,1,2);t3d_tri_draw(0,2,3);
    t3d_tri_sync();
    submitted_triangles+=2;
}
#endif

#ifdef DL_MERIDIAN_HYBRID
static unsigned detail_room_pages(const DlMesh *mesh,unsigned shape){
    unsigned mask=0;
    if(shape){
        for(int page=0;page<DL_PAGES_PER_SURFACE;++page){
            DetailRange r=detail_ranges[shape-1][page];
            for(int i=r.first;i<r.first+r.count;++i){
                unsigned lamp=detail_batches[i].lamp;
                if(lamp&&lamp!=(unsigned)detail_pier)continue;
                if(hybrid_visible(detail->bounds[i].lo,detail->bounds[i].hi)){
                    mask|=1u<<page;
                    break;
                }
            }
        }
        return mask;
    }
    /* Same affine grid as detail_grid. Each cell has the same extent.
     * The frustum padding covers rounding to 1/1024 m at its corners. */
    DlVec3 p=mesh->vertices[0],u=mul(sub(mesh->vertices[1],p),.25f),v=mul(sub(mesh->vertices[3],p),.25f);
    DlVec3 half=mul((DlVec3){fabsf(u.x)+fabsf(v.x),fabsf(u.y)+fabsf(v.y),fabsf(u.z)+fabsf(v.z)},.5f);
    DlVec3 row=add(p,add(mul(u,.5f),mul(v,3.5f)));
    for(int y=0;y<4;++y,row=sub(row,v)){
        DlVec3 center=row;
        for(int x=0;x<4;++x,center=add(center,u))
            if(hybrid_visible(sub(center,half),add(center,half)))mask|=1u<<(4*y+x);
    }
    return mask;
}
#endif

static void detail_other_piers(GpuModel *model,unsigned frame){
    if(dl_archive.transport)archive_bind(PIER_SHADE_TILE);
    else rdpq_sprite_upload(TILE0,textures[FOCUS_SHADE],&(rdpq_texparms_t){
        .s.repeats=REPEAT_INFINITE,.t.repeats=REPEAT_INFINITE});
    ++texture_uploads;
    rdpq_mode_combiner(RDPQ_COMBINER_TEX_SHADE);
    rdpq_mode_filter(FILTER_BILINEAR);
    t3d_state_set_drawflags(T3D_FLAG_SHADED|T3D_FLAG_TEXTURED|T3D_FLAG_DEPTH|T3D_FLAG_CULL_BACK);
    t3d_segment_set(T3D_SEGMENT_1,model->vertices[frame][0]);
#ifdef DL_MERIDIAN_HYBRID
    hybrid_draw_piers(model,detail_pier);
#else
    unsigned last=pier_control[0];
    for(unsigned i=0;i<model->command_count;++i){
        unsigned lamp=pier_control[i];
        if((int)lamp==detail_pier)continue;
        if(dl_archive.transport&&dl_archive.levels[lamp]!=dl_archive.levels[last])
            chamber_tlut(PIER_SHADE_TILE,lamp);
        rspq_block_run(model->commands[i]);
        last=lamp;
    }
#endif
}

static void detail_panel(const DlGame *g,int index,GpuModel *model,unsigned frame,int texture,int surface,
                         unsigned weight){
    bool blending=weight<DL_DETAIL_STEPS;
    const DlModelInstance *instance=&g->level->models[index];
    const DlMesh *mesh=&g->level->meshes[instance->mesh];
    unsigned tile=archive_tile[texture]-1,shape=detail_mesh[instance->mesh];
    assertf((shape||mesh->vertex_count==4)&&tile<ARCHIVE_TILES&&model->mesh->packed_units==1024,
            "Unexpected detail receiver");
    const uint8_t *base=NULL,*levels=dl_archive.levels;
    unsigned slot=tile,count=DL_CHAMBER_LAMPS;
    if(tile==PIER_SHADE_TILE){
        assertf(detail_pier>=4&&detail_pier<12,"Missing pier selection");
        if(!blending){
            detail_other_piers(model,frame);
#ifndef DL_MERIDIAN_HYBRID
            submitted_triangles+=mesh->index_count/3-((detail_pier&3)==3||detail_pier==5?32:64);
#endif
        }
        slot=detail_pier==4?tile:ARCHIVE_TILES+(unsigned)detail_pier-5;
        levels+=detail_pier;
        count=1;
    }
#ifdef DL_MERIDIAN_HYBRID
    /* Moving and state-dependent gate leaves retain their original path. */
    unsigned visible=model->permanent?detail_room_pages(mesh,shape):0xffffu;
    if(!visible)return;
#endif
    if(texture==FOCUS_PIER||texture==FOCUS_SHADE)
        base=inline_lighting(g,index)?instance->baked_colors[g->door_open]:
             (const uint8_t*)&night_colors[g->door_open][models[index].triangle_start];
    DlProbeMix mix;
    bool lamp=dl_meridian_probes_enabled&&probe_panel[texture]&&
        dl_probe_panel(&mix,probe_panel[texture]-1,&lamp_probe);
    if(lamp&&!blending)++lamp_tile_count;
    bool relit=dl_archive.transport&&(count==1?*levels!=4:archive_key!=CHAMBER_FULL_KEY);
    uint32_t key=count==1?chamber_key(levels,count):archive_key;
    uint32_t display_key=chamber_display_key(key);
    bool cooked=relit&&detail_fades&&archive_uniform_step>=0&&tile!=PIER_SHADE_TILE;
#ifdef DL_MERIDIAN_HYBRID
    int nave=relit&&nave_data?dl_nave_state(surface,dl_archive.levels):-1;
    DetailBank *bank=relit&&!cooked&&nave<0?detail_bank(surface,display_key):NULL;
#else
    DetailBank *bank=relit&&!cooked?detail_bank(surface,display_key):NULL;
#endif
#ifdef DL_MERIDIAN_HYBRID
    if(bank&&bank->key!=display_key)bank->ready=bank->relit=0;
    if(bank&&(visible&~bank->ready)){
#else
    if(bank&&bank->key!=display_key){
#endif
        DlProfileMark begin=dl_profile_mark();
        const uint16_t *lit=chamber_display_palette(slot,tile,levels,count,key);
#ifdef DL_MERIDIAN_HYBRID
        detail_colors(surface,tile,lit,bank,visible);
#else
        detail_colors(surface,tile,lit,bank);
#endif
        bank->key=display_key;
        archive_ticks+=animation_elapsed_ticks(begin);
    }
    if(bank&&bank->original)bank=NULL;
    rdpq_mode_tlut(TLUT_RGBA16);
    rdpq_mode_filter(FILTER_BILINEAR);
    if(blending){
        /* CI8 pages fill TMEM alongside their palette. Composite onto the
         * lit resident mesh, keeping its depth and edge coverage intact. */
        rdpq_mode_push();
        rdpq_mode_antialias(AA_NONE);
        rdpq_mode_zbuf(true,false);
        rdpq_mode_blender(RDPQ_BLENDER_MULTIPLY);
        rdpq_set_prim_color(RGBA32(255,255,255,weight*256/DL_DETAIL_STEPS));
        rdpq_mode_combiner(shape?RDPQ_COMBINER1((TEX0,0,SHADE,0),(0,0,0,PRIM)):
                                 RDPQ_COMBINER1((PRIM,0,SHADE,TEX0),(0,0,0,PRIM)));
        /* Override the blender's default coverage write after setting up
         * the mode. Decal depth accepts coplanar page subdivisions. */
        rdpq_change_other_modes_raw(SOM_ZMODE_MASK|SOM_COVERAGE_DEST_MASK,
                                    SOM_ZMODE_DECAL|SOM_COVERAGE_DEST_SAVE);
    }else{
        rdpq_set_prim_color(rgb(255,255,255));
        rdpq_mode_combiner(shape?RDPQ_COMBINER_TEX_SHADE:
                                 RDPQ_COMBINER1((PRIM,0,SHADE,TEX0),(0,0,0,SHADE)));
    }
    t3d_state_set_drawflags(T3D_FLAG_SHADED|T3D_FLAG_TEXTURED|T3D_FLAG_DEPTH|
                            (instance->double_sided?0:T3D_FLAG_CULL_BACK));
#ifdef DL_MERIDIAN_HYBRID
    T3DVertPacked *grid=NULL;
    if(!shape){
        bool portrait=archive_width[tile]==32;
        if(lamp){
            const T3DVertPacked *low=blending?lamp_buffers[frame].floor[probe_panel[texture]-1]:NULL;
            grid=detail_lit_grid(frame,surface,portrait,mesh,&mix,low);
        }else grid=detail_grid(frame,surface,portrait,mesh,NULL);
    }
    bool dense=grid&&model->permanent&&__builtin_popcount(visible)>=8;
    if(dense)t3d_vert_load(grid,0,4*DL_PAGES_PER_SURFACE);
#else
    T3DVertPacked *grid=shape?NULL:detail_grid(frame,surface,archive_width[tile]==32,mesh,lamp?&mix:NULL);
#endif
    for(int page=0;page<DL_PAGES_PER_SURFACE;++page){
#ifdef DL_MERIDIAN_HYBRID
        if(!(visible&(1u<<page)))continue;
#endif
        DetailRange r=shape?detail_ranges[shape-1][page]:(DetailRange){0,0};
        if(shape&&!r.count)continue;
        const DlMeridianPage *data=dl_pages_get(surface,page);
        assertf(data,"Partial detail receiver");
        const uint16_t *colors=cooked?detail_fade_row(surface,page,archive_uniform_step):
#ifdef DL_MERIDIAN_HYBRID
                               nave>=0&&detail->nave[nave][page]?detail->nave[nave][page]:
                               bank&&(bank->relit&(1u<<page))?bank->colors[page]:data->palette;
#else
                               bank?bank->colors[page]:data->palette;
#endif
        chamber_upload_ci8(ARCHIVE_TILES+(data-detail->records),colors);
        ++detail_drawn;
        ++texture_uploads;
#ifdef DL_MERIDIAN_HYBRID
        if(grid){
            if(!dense)t3d_vert_load(grid+2*page,0,4);
            /* A direct pair saves a queue block call and return for
             * every grid tile. Sync before the next texture transfer. */
            unsigned n=dense?4*page:0;
            t3d_tri_draw(n,n+1,n+2);
            t3d_tri_draw(n,n+2,n+3);
            t3d_tri_sync();
            submitted_triangles+=2;
        }
#else
        if(grid)detail_quad(grid+2*page);
#endif
        for(int i=r.first;i<r.first+r.count;++i){
            const DetailBatch *b=&detail_batches[i];
            if(!b->lamp||b->lamp==detail_pier)detail_batch(frame,b,base);
        }
    }
    detail_mask|=UINT64_C(1)<<surface;
    if(blending)rdpq_mode_pop();
    else rdpq_mode_combiner(RDPQ_COMBINER_TEX_SHADE);
}
