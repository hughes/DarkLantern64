/* Verify packet boundaries with the same local indices the RSP consumes. */
#include "meridian_packets.h"
#include <assert.h>
#define MERIDIAN_NAVE_SURFACE_0 22
#define MERIDIAN_NAVE_SURFACE_1 23
#define MERIDIAN_NAVE_DIRECTORY_BYTES 200
#include "meridian_nave.h"

static void check_nave(void) {
    uint8_t levels[12];
    for(int i=0;i<12;++i)levels[i]=4;
    for(unsigned i=0;i<25;++i){
        levels[5]=i/5;levels[9]=i%5;
        assert(dl_nave_state(22,levels)==(int)(2*i));
        assert(dl_nave_state(23,levels)==(int)(2*i+1));
        assert(dl_nave_state(24,levels)==-1);
        levels[3]=3;
        assert(dl_nave_state(22,levels)==-1);
        levels[3]=4;
    }
    const uint16_t *rows[50][16];
    uint8_t units[2][16]={{1,0,2},{64}};
    uint16_t blob[100+12+256+256]={0};
    blob[0]=5;
    blob[2]=1;blob[3]=3;
    for(unsigned i=2;i<50;++i)blob[2*i+1]=67;
    assert(dl_nave_index(blob,sizeof blob,units,rows));
    assert(rows[0][0]==blob+100 && !rows[0][1] && rows[0][2]==blob+104);
    assert(rows[1][0]==blob+112 && !rows[49][15]);
    assert(!dl_nave_index(blob,sizeof blob-2,units,rows));
    blob[3]=4;
    assert(!dl_nave_index(blob,sizeof blob,units,rows));
}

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
    unsigned offset=0,bytes=0,packets=0;
    while (offset<batch.index_count) {
        DlRoomPacket run = dl_room_packet(&mesh,&data,&batch,offset);
        assert(run.indices && run.indices%3==0 && run.indices<=DL_PACKET_INDICES);
        assert(run.first%2==0 && run.vertices%2==0 && run.first+run.vertices<=70);
        assert(run.indices==3 || dl_packet_fits(run.vertices,run.indices));
        if (!offset && width==3 && count==101) assert(run.indices==168);
        if (!offset && width==70) assert(run.indices==3 && !dl_packet_fits(run.vertices,3));
        DlPacketGap gap = dl_packet_gap(&run,indices+3+offset);
        assert(!(gap.first%2) && !(gap.end%2));
        assert((!gap.first && !gap.end) || (gap.first && gap.end>=gap.first+8 && gap.end<run.vertices));
        /* A second vertex DMA fits above the first transformed range. */
        assert(gap.first*36+(run.vertices-gap.end)*16<=70*36);
        unsigned span=dl_packet_index_bytes(run.indices);
        assert(!(bytes%8) && span>=run.indices*2u && span<run.indices*2u+8u);
        bytes+=span;
        ++packets;
        for (unsigned j=0; j<run.indices; ++j) {
            unsigned v = indices[3+offset+j];
            assert(v>=run.first && v-run.first<run.vertices);
            assert(v-run.first<gap.first || v-run.first>=gap.end);
            DlVec3 p = vertices[refs[2+v].source_vertex];
            assert(p.x>=run.lo.x && p.x<=run.hi.x);
            assert(p.y>=run.lo.y && p.y<=run.hi.y);
            assert(p.z>=run.lo.z && p.z<=run.hi.z);
        }
        offset+=run.indices;
    }
    assert(offset==batch.index_count);
    assert(!(dl_packet_headers(packets)%8) && dl_packet_headers(packets)>=packets*sizeof(DlRoomPacket));
    assert(!(bytes%8));
}

static void check_gaps(void) {
    DlRoomPacket run={.first=6,.vertices=30,.indices=6};
    uint8_t two[]={7,16,17,33,35,6};
    DlPacketGap gap=dl_packet_gap(&run,two);
    assert(gap.first==12 && gap.end==26);
    run.indices=3;
    run.vertices=12;
    uint8_t eight[]={7,16,6};
    gap=dl_packet_gap(&run,eight);
    assert(gap.first==2 && gap.end==10);
    uint8_t six[]={7,14,16};
    gap=dl_packet_gap(&run,six);
    assert(!gap.first && !gap.end);
}

static void check_bays(void) {
    DlVec3 vertices[] = {{-7,0,0},{-6,0,0},{-6,1,0},{6,0,0},{7,0,0},{7,1,0}};
    DlRenderVertexRef refs[] = {{0,0},{1,0},{2,0},{3,0},{4,0},{5,0}};
    uint8_t indices[] = {0,1,2, 0,1,2, 0,1,2, 0,1,2, 3,4,5};
    DlMesh mesh = {.vertices=vertices,.vertex_count=6};
    DlRenderBatches data = {.vertices=refs,.indices=indices};
    DlRenderBatch batch = {.index_count=15};
    DlRoomPacket both = dl_room_packet(&mesh,&data,&batch,0);
    assert(both.indices==15 && both.lo.x==-7 && both.hi.x==7);
    assert(both.first==0 && both.vertices==6);

    /* Once a run pays for a separate draw, a distant bay starts its
     * own packet. It must not expand the first packet's bounds. */
    uint8_t long_run[51];
    for(unsigned i=0;i<48;++i)long_run[i]=i%3;
    long_run[48]=3;long_run[49]=4;long_run[50]=5;
    data.indices=long_run;
    batch.index_count=51;
    DlRoomPacket left=dl_room_packet(&mesh,&data,&batch,0);
    DlRoomPacket right=dl_room_packet(&mesh,&data,&batch,left.indices);
    assert(left.indices==48 && left.hi.x==-6);
    assert(right.indices==3 && right.lo.x==6 && right.first==2 && right.vertices==4);

    /* A full-span packet has no DMA tail, regardless of run length. */
    DlRenderVertexRef wide[70]={{0}};
    wide[69].source_vertex=4;
    data.indices=indices;
    batch.index_count=15;
    data.vertices=wide;
    indices[14]=69;
    left=dl_room_packet(&mesh,&data,&batch,0);
    right=dl_room_packet(&mesh,&data,&batch,left.indices);
    assert(left.indices==12 && left.hi.x==-7);
    assert(right.indices==3 && right.hi.x==7 && right.first==2 && right.vertices==68);
}

int main(void) {
    check_nave();
    check_bays();
    check_gaps();
    assert(dl_packet_fits(60,168));
    assert(!dl_packet_fits(62,168));
    assert(dl_packet_fits(64,96));
    assert(!dl_packet_fits(66,96));
    for (unsigned width=3; width<=70; ++width) {
        check(1,width);
        check(32,width);
        check(101,width);
    }
    return 0;
}
