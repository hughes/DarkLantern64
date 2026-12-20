/* One independent command block per packet. Callers bind the current
 * modelview and vertex segment before drawing. No model or scene pointers
 * are stored in the recorded blocks. Index storage belongs to GpuModel. */
static unsigned hybrid_record(GpuModel *model,const DlMesh *mesh,const DlRenderBatch *batch,
                              unsigned start,unsigned *cursor){
    const DlRenderBatches *data=&model->mesh->batches;
    unsigned n=model->commands_written;
    assertf(n<model->command_count,"Too many static packets");
    DlRoomPacket run=dl_room_packet(mesh,data,batch,start);
    model->packets[n]=run;
    const uint8_t *src=data->indices+batch->index_offset+start;
    unsigned bytes=dl_packet_index_bytes(run.indices);
    assertf(*cursor+bytes<=model->packet_bytes,"Static strip overflow");
    int16_t *indices=(int16_t*)((uint8_t*)model->packets+*cursor);
    *cursor+=bytes;
    for(unsigned i=0;i<run.indices;++i){
        indices[i]=src[i]-run.first;
#ifndef DL_GPU_PRELIT
        /* The standard overlay needs a strip restart for each new face. */
        if(i&&i%3==0)indices[i]|=0x8000;
#endif
    }
    bool indexed=dl_packet_fits(run.vertices,run.indices);
    if(indexed){
        t3d_indexbuffer_convert(indices,run.indices);
#ifdef DL_GPU_PRELIT
        indices[run.indices-1]&=0x3fff; /* The list ends at the byte count. */
#endif
        data_cache_hit_writeback(indices,run.indices*sizeof(*indices));
    }
    unsigned offset=(batch->vertex_offset+run.first)/2*sizeof(T3DVertPacked);
    DlPacketGap gap=dl_packet_gap(&run,src);
    rspq_block_begin();
    if(gap.first){
        /* Load in ascending order. Tiny3D stages each 16-byte input at
         * the high end of DMEM, beyond all earlier 36-byte outputs.
         * Leave the gap in the transformed cache so indices stay exact. */
        t3d_vert_load(t3d_segment_address(T3D_SEGMENT_1,(void*)offset),0,gap.first);
        offset+=gap.end/2*sizeof(T3DVertPacked);
    }
    t3d_vert_load(t3d_segment_address(T3D_SEGMENT_1,(void*)offset),gap.end,run.vertices-gap.end);
    if(indexed){
#ifdef DL_GPU_PRELIT
        t3d_tri_draw_list(indices,run.indices);
#else
        t3d_tri_draw_strip(indices,run.indices);
#endif
    }
    else{
        /* A single triangle can span the entire cache, leaving no DMA tail. */
        assertf(run.indices==3,"Unexpected full-span packet");
        t3d_tri_draw(indices[0],indices[1],indices[2]);
    }
    t3d_tri_sync();
    model->commands[model->commands_written++]=rspq_block_end();
    return run.indices;
}
