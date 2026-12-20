/* Pack the authored trim response for all five whole-room dimmer steps
 * while the lighting bake and the RSP corner maps are both available.
 * The RSP can read immutable trim buffers across frames. Hybrid brass keeps
 * only color rows here because its packed UVs change with the camera. */
static void prepare_uniform_trim(const DlGame *g){
    unsigned bytes=0;
#ifdef DL_MERIDIAN_HYBRID
    memset(trim_groups,0,sizeof trim_groups);
    memset(trim_pending,0,sizeof trim_pending);
    for(unsigned n=0;n<sizeof archive_groups/sizeof *archive_groups;++n){
        const ArchiveGroup *group=&archive_groups[n];
        unsigned i=group->model;
        if(!trim_groups[i].end)trim_groups[i].first=n;
        trim_groups[i].end=n+1;
        /* A union of both door states conservatively covers either bake. */
        trim_groups[i].lamps|=1u<<group->a;
        if(group->b!=DL_CHAMBER_LAMPS)trim_groups[i].lamps|=1u<<group->b;
    }
#endif
    for(unsigned i=0;i<gpu_model_count;++i){
        GpuModel *model=gpu_models[i];
        free_uniform_trim(model);
        const DlModelInstance *instance=&g->level->models[i];
        const DlMesh *mesh=&g->level->meshes[instance->mesh];
        bool brass=brass_offset[i]!=0;
#ifndef DL_MERIDIAN_HYBRID
        if(brass)continue;
#endif
        if(!model->room_pose||!model->night_slots||mesh->uvs||(brass&&instance->double_sided)||
           inline_lighting(g,i)||!night_colors[0]||!night_colors[1])continue;
        const DlRenderBatches *batches=&model->mesh->batches;
        unsigned sides=instance->double_sided?2:1;
        unsigned pairs=batches->vertex_count/2;
        unsigned length=5*sides*pairs*(brass?2*sizeof(uint32_t):sizeof(T3DVertPacked));
        unsigned span=mesh->index_count/3*sizeof(NightColors);
        uint8_t *corners=malloc(span);
        if(!corners)continue;
        unsigned first=models[i].triangle_start;
        bool shared=!memcmp(night_colors[0]+first,night_colors[1]+first,span);
        for(unsigned n=0;n<sizeof archive_groups/sizeof *archive_groups;++n)
            if(archive_groups[n].model==i&&archive_groups[n].states!=3)shared=false;
        for(unsigned opened=0;opened<2;++opened){
            if(opened&&shared){model->uniform[1]=model->uniform[0];break;}
            void *out=memalign(16,length);
            if(!out)break;
            memcpy(corners,night_colors[opened]+first,span);
            for(unsigned step=0;step<=4;++step){
                for(unsigned n=0;n<sizeof archive_groups/sizeof *archive_groups;++n){
                    const ArchiveGroup *group=&archive_groups[n];
                    if(group->model!=i||!(group->states&(1u<<opened)))continue;
                    unsigned key=group->b==DL_CHAMBER_LAMPS?step:6*step;
                    for(unsigned j=0;j<group->count;++j){
                        ArchiveCorner ref=archive_corners[group->start+j];
                        memcpy(corners+4*ref.slot,archive_colors+ref.first_color+key,4);
                    }
                }
                const TrimRamp *ramp=step<4?gpu_trim_ramp(4-step):NULL;
                for(unsigned side=0;side<sides;++side){
                    T3DVertPacked *row=NULL;
                    if(!brass){
                        row=(T3DVertPacked *)out+(step*sides+side)*pairs;
                        memcpy(row,model->vertices[0][side],pairs*sizeof *row);
                    }
                    for(unsigned v=0;v<2*pairs;++v){
                        const uint8_t *c=corners+12*side+4*model->night_slots[v];
                        uint32_t rgba;
                        if(ramp)rgba=gpu_trim_color(ramp,c);
                        else memcpy(&rgba,c,4);
                        if(brass){
                            ((uint32_t *)out)[step*2*pairs+v]=rgba;
                            continue;
                        }
                        T3DVertPacked *pair=row+v/2;
                        if(v&1)pair->rgbaB=rgba;else pair->rgbaA=rgba;
                        if(i==ARCHIVE_FIRE){
                            unsigned src=batches->vertices[v].source_vertex;
                            if(!archive_rims[src])continue;
                            float rim=mesh->vertices[archive_rims[src]-1].y;
                            float y=mesh->vertices[src].y;
                            if(step<4)y=rim+(y-rim)*(.25f*step);
                            (v&1?pair->posB:pair->posA)[1]=(int16_t)roundf(y*model->mesh->packed_units);
                        }
                    }
                }
            }
            if(!brass)data_cache_hit_writeback(out,length);
            model->uniform[opened]=out;
            bytes+=length;
        }
        free(corners);
    }
    debugf("DL64 trim_cache bytes=%u\n",bytes);
}

#ifdef DL_MERIDIAN_HYBRID
static void upload_brass_colors(GpuModel *model,unsigned frame,const uint32_t *rows,unsigned step){
    unsigned count=model->mesh->batches.vertex_count;
    T3DVertPacked *out=model->vertices[frame][0];
    const uint32_t *in=rows+step*count;
    for(unsigned v=0;v<count;v+=2){
        out[v/2].rgbaA=in[v];
        out[v/2].rgbaB=in[v+1];
    }
    data_cache_hit_writeback(out,count/2*sizeof *out);
}
#endif
