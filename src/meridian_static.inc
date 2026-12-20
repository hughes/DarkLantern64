/* Private static-architecture front end. The existing RSP overlay still
 * handles clipping, projection and triangle setup. Instead of recording one
 * RSPQ draw per face, DMA a list of local indices for each visible packet. */
static bool hybrid_eligible(const DlModelInstance *instance,const DlMesh *mesh){
    return instance->role==DL_MODEL_STATIC&&!mesh->animation&&!mesh->uvs&&
        instance->id&&!strncmp(instance->id,"body-arch-",10)&&
        instance->position.x==0&&instance->position.y==0&&instance->position.z==0&&
        instance->rotation.x==0&&instance->rotation.y==0&&instance->rotation.z==0&&
        instance->scale.x==1&&instance->scale.y==1&&instance->scale.z==1;
}

typedef struct { DlVec3 lo,hi; unsigned faces; } HybridPier;
static HybridPier hybrid_piers[DL_CHAMBER_LAMPS];

static void hybrid_record_pier(const DlMesh *mesh,unsigned lamp,unsigned first,unsigned count){
    HybridPier *pier=&hybrid_piers[lamp];
    if(!pier->faces)pier->lo=pier->hi=mesh->vertices[mesh->indices[first]];
    for(unsigned i=first;i<first+count;++i)
        dl_room_extend(&pier->lo,&pier->hi,mesh->vertices[mesh->indices[i]]);
    pier->faces+=count/3;
}

static unsigned hybrid_packet_count(const DlMesh *mesh,const DlRenderBatches *data){
    unsigned count=0;
    for(unsigned b=0;b<data->batch_count;++b){
        const DlRenderBatch *batch=&data->batches[b];
        for(unsigned i=0;i<batch->index_count;++count)
            i+=dl_room_packet(mesh,data,batch,i).indices;
    }
    return count;
}

static unsigned hybrid_record(GpuModel *model,const DlMesh *mesh,const DlRenderBatch *batch,unsigned start){
    const DlRenderBatches *data=&model->mesh->batches;
    unsigned n=model->commands_written;
    assertf(n<model->command_count,"Too many Meridian packets");
    HybridPacket *packet=&model->packets[n];
    DlRoomPacket run=dl_room_packet(mesh,data,batch,start);
    packet->bounds=run;
    const uint8_t *src=data->indices+batch->index_offset+start;
    int16_t *indices=packet->indices;
    for(unsigned i=0;i<run.indices;++i){
        /* Strip restarts preserve both the source winding and the exact
         * provoking corner, including shared edges along the arch trim. */
        indices[i]=(src[i]-run.first)|((i&&i%3==0)?0x8000:0);
    }
    bool indexed=dl_packet_fits(run.vertices,run.indices);
    if(indexed){
        t3d_indexbuffer_convert(indices,run.indices);
        data_cache_hit_writeback(indices,run.indices*sizeof(*indices));
    }
    unsigned offset=(batch->vertex_offset+run.first)/2*sizeof(T3DVertPacked);
    rspq_block_begin();
    t3d_vert_load(t3d_segment_address(T3D_SEGMENT_1,(void*)offset),0,run.vertices);
    if(indexed)t3d_tri_draw_strip(indices,run.indices);
    else{
        /* A single triangle can span the entire cache, leaving no DMA tail. */
        assertf(run.indices==3,"Unexpected full-span packet");
        t3d_tri_draw(indices[0],indices[1],indices[2]);
    }
    t3d_tri_sync();
    model->commands[model->commands_written++]=rspq_block_end();
    return run.indices;
}
