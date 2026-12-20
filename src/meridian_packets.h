#ifndef DL_MERIDIAN_PACKETS_H
#define DL_MERIDIAN_PACKETS_H

#include "render_batches.h"

/* A packet owns a contiguous run of faces inside a material. It can be
 * rejected independently, including when the preceding run was invisible.
 * Refer to the original vertex pairs so all dimmer and gate states use
 * exactly the same per-corner lighting as the stock renderer. */
enum { DL_PACKET_INDICES = 96 };
typedef struct {
    DlVec3 lo, hi;
    uint8_t first, vertices, indices;
} DlRoomPacket;

/* An indexed draw uses the tail of Tiny3D's 70 x 36-byte transformed-vertex
 * buffer. Both the vertex input and the index DMA must stay pair aligned. */
static inline bool dl_packet_fits(unsigned vertices,unsigned indices){
    return vertices*36+((indices*2+7)&~7u)<=DL_RENDER_BATCH_VERTICES*36;
}

static inline void dl_room_extend(DlVec3 *lo,DlVec3 *hi,DlVec3 p){
    if(p.x<lo->x)lo->x=p.x;
    if(p.y<lo->y)lo->y=p.y;
    if(p.z<lo->z)lo->z=p.z;
    if(p.x>hi->x)hi->x=p.x;
    if(p.y>hi->y)hi->y=p.y;
    if(p.z>hi->z)hi->z=p.z;
}

static inline DlRoomPacket dl_room_packet(const DlMesh *mesh,const DlRenderBatches *data,
                                         const DlRenderBatch *batch,unsigned start){
    const uint8_t *local=data->indices+batch->index_offset;
    DlRoomPacket packet={0};
    unsigned lo=DL_RENDER_BATCH_VERTICES,hi=0;
    for(unsigned i=start;i<batch->index_count&&i-start<DL_PACKET_INDICES;i+=3){
        unsigned first=lo,last=hi;
        DlVec3 a={0},b={0};
        for(unsigned j=i;j<i+3;++j){
            unsigned v=local[j];
            if(v<first)first=v;
            if(v>last)last=v;
            DlVec3 p=mesh->vertices[data->vertices[batch->vertex_offset+v].source_vertex];
            if(j==i)a=b=p;
            else dl_room_extend(&a,&b,p);
        }
        /* The exporter alternates left and right bays within a material.
         * Avoid spanning more than half a bay of empty space (3 m) once
         * there are at least two quads worth drawing separately. */
        if(packet.indices>=12&&
           (a.x>packet.hi.x+3||b.x<packet.lo.x-3||a.y>packet.hi.y+3||b.y<packet.lo.y-3||
            a.z>packet.hi.z+3||b.z<packet.lo.z-3))break;
        first&=~1u;
        unsigned vertices=(last|1u)+1-first;
        if(packet.indices&&!dl_packet_fits(vertices,packet.indices+3))break;
        if(packet.indices){
            dl_room_extend(&a,&b,packet.lo);
            dl_room_extend(&a,&b,packet.hi);
        }
        lo=first;hi=last;
        packet=(DlRoomPacket){a,b,first,vertices,packet.indices+3};
    }
    return packet;
}
#endif
