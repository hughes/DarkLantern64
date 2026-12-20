/* Verify packet boundaries with the same local indices the RSP consumes. */
#include "meridian_packets.h"
#include <assert.h>

static void check(unsigned count, unsigned width) {
    DlVec3 vertices[DL_RENDER_BATCH_VERTICES];
    DlRenderVertexRef refs[DL_RENDER_BATCH_VERTICES+2];
    uint8_t indices[3*101+3];
    for (unsigned i=0; i<DL_RENDER_BATCH_VERTICES; ++i) {
        vertices[i] = (DlVec3){(int)i-32, -(float)i, (float)(i%3)};
        refs[i+2] = (DlRenderVertexRef){DL_RENDER_BATCH_VERTICES-1-i,0};
    }
    DlMesh mesh = {.vertices=vertices,.vertex_count=DL_RENDER_BATCH_VERTICES};
    DlRenderBatches data = {.vertices=refs,.indices=indices};
    DlRenderBatch batch = {.vertex_offset=2,.index_offset=3,.index_count=3*count};
    for (unsigned i=0; i<3*count; ++i) indices[3+i] = (i+width/2)%width;
    if (width==70) {
        indices[3]=0;
        indices[4]=69;
        indices[5]=4;
    }
    unsigned offset=0;
    while (offset<batch.index_count) {
        DlRoomPacket run = dl_room_packet(&mesh,&data,&batch,offset);
        assert(run.indices && run.indices%3==0 && run.indices<=DL_PACKET_INDICES);
        assert(run.first%2==0 && run.vertices%2==0 && run.first+run.vertices<=70);
        assert(run.indices==3 || dl_packet_fits(run.vertices,run.indices));
        if (!offset && width==70) assert(run.indices==3 && !dl_packet_fits(run.vertices,3));
        for (unsigned j=0; j<run.indices; ++j) {
            unsigned v = indices[3+offset+j];
            assert(v>=run.first && v-run.first<run.vertices);
            DlVec3 p = vertices[refs[2+v].source_vertex];
            assert(p.x>=run.lo.x && p.x<=run.hi.x);
            assert(p.y>=run.lo.y && p.y<=run.hi.y);
            assert(p.z>=run.lo.z && p.z<=run.hi.z);
        }
        offset+=run.indices;
    }
    assert(offset==batch.index_count);
}

static void check_bays(void) {
    DlVec3 vertices[] = {{-7,0,0},{-6,0,0},{-6,1,0},{6,0,0},{7,0,0},{7,1,0}};
    DlRenderVertexRef refs[] = {{0,0},{1,0},{2,0},{3,0},{4,0},{5,0}};
    uint8_t indices[] = {0,1,2, 0,1,2, 0,1,2, 0,1,2, 3,4,5};
    DlMesh mesh = {.vertices=vertices,.vertex_count=6};
    DlRenderBatches data = {.vertices=refs,.indices=indices};
    DlRenderBatch batch = {.index_count=15};
    DlRoomPacket left = dl_room_packet(&mesh,&data,&batch,0);
    DlRoomPacket right = dl_room_packet(&mesh,&data,&batch,left.indices);
    assert(left.indices==12 && left.hi.x==-6);
    assert(right.indices==3 && right.lo.x==6 && right.first==2 && right.vertices==4);
}

int main(void) {
    check_bays();
    assert(dl_packet_fits(64,96));
    assert(!dl_packet_fits(66,96));
    for (unsigned width=3; width<=70; ++width) {
        check(1,width);
        check(32,width);
        check(101,width);
    }
    return 0;
}
