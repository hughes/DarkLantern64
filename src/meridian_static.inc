/* Private static-architecture front end. The existing RSP overlay still
 * handles clipping, projection and triangle setup. Instead of recording one
 * RSPQ draw per face, DMA a list of local indices for each visible packet. */
static bool hybrid_eligible(const DlModelInstance *instance,const DlMesh *mesh){
    return instance->role==DL_MODEL_STATIC&&!mesh->animation&&!mesh->uvs&&
        instance->id&&(!strncmp(instance->id,"body-arch-",10)||
          (!strncmp(instance->id,"body-prop-",10)&&strcmp(instance->id,"body-prop-fire")))&&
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

static unsigned hybrid_allocate(GpuModel *model,const DlMesh *mesh,const DlRenderBatches *data){
    unsigned count=0,bytes=0;
    for(unsigned b=0;b<data->batch_count;++b){
        const DlRenderBatch *batch=&data->batches[b];
        for(unsigned i=0;i<batch->index_count;++count){
            DlRoomPacket run=dl_room_packet(mesh,data,batch,i);
            bytes+=dl_packet_index_bytes(run.indices);
            i+=run.indices;
        }
    }
    model->command_count=count;
    model->packet_bytes=dl_packet_headers(count)+bytes;
    model->packets=memalign(16,model->packet_bytes);
    assertf(model->packets,"Cannot allocate Meridian packet list");
    return dl_packet_headers(count);
}
