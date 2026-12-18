/* One visible 4x4 page set. Keep the geometry in the fenced vertex slot
 * and each writable TLUT in the independently owned display slot. */
static struct {
    uint32_t key;
    int surface;
    uint16_t colors[DL_PAGES_PER_SURFACE][256] __attribute__((aligned(16)));
} detail_buffers[GPU_FRAMES];
static T3DVertPacked detail_vertices[GPU_FRAMES][DL_PAGES_PER_SURFACE][2] __attribute__((aligned(16)));
static unsigned detail_drawn;

static unsigned detail_channel(unsigned code,unsigned base,unsigned current){
    code&=31;base&=31;current&=31;
    return base>0?(code*current+base/2)/base:code;
}

static void detail_colors(unsigned tile,const DlMeridianPage *data,const uint16_t *lit,uint16_t *colors){
    for(unsigned i=0;i<256;++i){
        unsigned idx=archive_indices[tile][data->texel[i]];
        unsigned original=archive_full[tile][idx],now=lit[idx],code=data->palette[i];
        if(original!=now){
            unsigned r=detail_channel(code>>11,original>>11,now>>11);
            unsigned g=detail_channel(code>>6,original>>6,now>>6);
            unsigned b=detail_channel(code>>1,original>>1,now>>1);
            code=(r<<11)|(g<<6)|(b<<1)|1;
        }
        colors[i]=code;
    }
    data_cache_hit_writeback(colors,512);
}

static void detail_panel(const DlGame *g,const DlMesh *mesh,GpuModel *model,unsigned frame,int texture,int surface){
    assertf(mesh->vertex_count==4&&archive_tile[texture],"Unexpected detail mesh");
    unsigned tile=archive_tile[texture]-1;
    bool portrait=archive_width[tile]==32;
    const DlVec3 origin=mesh->vertices[0];
    DlVec3 du=sub(mesh->vertices[1],origin),dv=sub(mesh->vertices[3],origin);
    const float scale=model->mesh->packed_units;
    DlProbeMix mix;
    bool lamp=dl_meridian_probes_enabled&&probe_panel[texture]&&
        dl_probe_mix(&mix,probe_panel[texture]-1,&g->lantern,g->door_open);
    if(lamp)++lamp_tile_count;
    bool relit=dl_archive.transport&&archive_key!=CHAMBER_FULL_KEY;
    bool update=relit&&(detail_buffers[archive_slot].key!=archive_key||
                        detail_buffers[archive_slot].surface!=surface);
    const uint16_t *lit=NULL;
    if(update){
        lit=chamber_palette(&chamber_cache[tile],tile,dl_archive.levels,DL_CHAMBER_LAMPS,archive_key);
        detail_buffers[archive_slot].key=archive_key;
        detail_buffers[archive_slot].surface=surface;
    }
    rdpq_mode_tlut(TLUT_RGBA16);
    rdpq_set_prim_color(rgb(255,255,255));
    rdpq_mode_combiner(RDPQ_COMBINER1((PRIM,0,SHADE,TEX0),(0,0,0,SHADE)));
    rdpq_mode_filter(FILTER_BILINEAR);
    t3d_state_set_drawflags(T3D_FLAG_SHADED|T3D_FLAG_TEXTURED|T3D_FLAG_DEPTH|T3D_FLAG_CULL_BACK);
    t3d_matrix_set(&model->matrices[frame][0],false);
    for(int page=0;page<DL_PAGES_PER_SURFACE;++page){
        const DlMeridianPage *data=dl_pages_get(surface,page);
        assertf(data,"Partial detail receiver");
        uint16_t *colors=detail_buffers[archive_slot].colors[page];
        if(update)detail_colors(tile,data,lit,colors);
        rdpq_tex_upload_tlut((void*)(relit?colors:data->palette),0,256);
        surface_t indices=surface_make_linear((void*)data->indices,FMT_CI8,64,32);
        rdpq_tex_upload(TILE0,&indices,NULL);
        T3DVertPacked *pairs=detail_vertices[frame][page];
        for(int n=0;n<4;++n){
            int right=n==1||n==2,top=n>=2;
            int x=page%4+right,y=3-page/4+top;
            DlVec3 p=add(origin,add(mul(du,x*.25f),mul(dv,y*.25f)));
            T3DVertPacked *pair=&pairs[n/2];
            int16_t *pos=n&1?pair->posB:pair->posA,*st=n&1?pair->stB:pair->stA;
            pos[0]=roundf(p.x*scale);pos[1]=roundf(p.y*scale);pos[2]=roundf(p.z*scale);
            st[0]=32*(1+61*(portrait?!top:right));
            st[1]=32*(1+29*(portrait?right:!top));
            unsigned sample=((y*7+2)/4)*8+(x*7+2)/4;
            uint32_t rgba=lamp?dl_probe_color(&mix,sample):255u;
            if(n&1)pair->rgbaB=rgba;else pair->rgbaA=rgba;
        }
        data_cache_hit_writeback(pairs,2*sizeof *pairs);
        t3d_vert_load(pairs,0,4);
        t3d_tri_draw(0,1,2);t3d_tri_draw(0,2,3);
        t3d_tri_sync();
    }
    rdpq_mode_combiner(RDPQ_COMBINER_TEX_SHADE);
    detail_drawn+=DL_PAGES_PER_SURFACE;
    texture_uploads+=DL_PAGES_PER_SURFACE;
    submitted_triangles+=2*DL_PAGES_PER_SURFACE;
}
