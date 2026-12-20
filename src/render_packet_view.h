#ifndef DL_RENDER_PACKET_VIEW_H
#define DL_RENDER_PACKET_VIEW_H

#include "render_packets.h"
#include "render_visibility.h"

/* Use the same role assigned by the level compiler and the stream publisher.
 * Tiny props have little to cull and already fit a single command block. */
static inline bool dl_packet_candidate(const DlModelInstance *instance,const DlMesh *mesh){
    return instance->role==DL_MODEL_STATIC&&!mesh->animation&&!instance->loot_highlight&&
           mesh->index_count>=8*3;
}

/* The candidate bank is prepared incrementally. A sizing step is bounded by
 * one packet, including the extra face inspected at a split. No scene-bank
 * pointers survive a step, so cancellation only has to clear the counters. */
typedef struct { unsigned batch,offset,count,bytes; } DlPacketPlan;

/* Full-span triangles may consume the entire transformed vertex cache and
 * force an inline command per face. Each recorded block also owns an RSPQ
 * allocation. Fall back before allocating a pathological number of blocks. */
static inline bool dl_packet_budget(unsigned packets,const DlRenderBatches *data,unsigned per_command){
    unsigned blocks=0;
    for(unsigned b=0;b<data->batch_count;++b)
        blocks+=(data->batches[b].index_count+per_command-1)/per_command;
    return packets>0&&packets<=2*blocks;
}

static inline bool dl_packet_plan_step(DlPacketPlan *plan,const DlMesh *mesh,const DlRenderBatches *data){
    if(plan->batch==data->batch_count)return true;
    const DlRenderBatch *batch=&data->batches[plan->batch];
    DlRoomPacket run=dl_room_packet(mesh,data,batch,plan->offset);
    ++plan->count;
    plan->bytes+=dl_packet_index_bytes(run.indices);
    plan->offset+=run.indices;
    if(plan->offset==batch->index_count){
        plan->offset=0;
        ++plan->batch;
    }
    return plan->batch==data->batch_count;
}

/* Packet bounds are in source mesh coordinates. For translations the only
 * change of reference is eye - position, including a streamed group's origin.
 * More general transforms still use packets but let Tiny3D clip all of them. */
typedef struct { DlVec3 normal[4]; } DlPacketView;

static inline DlPacketView dl_packet_view(DlVec3 right,DlVec3 up,DlVec3 forward,
                                          const DlRenderFrustum *frustum){
    DlPacketView view;
    for(int i=0;i<4;++i){
        DlVec3 axis=i<2?right:up;
        float sign=(i&1)?-1.f:1.f;
        /* Expand outward by roughly 2.5 pixels at the game's focal length. */
        float slope=(i<2?frustum->horizontal:frustum->vertical)+1.f/64;
        view.normal[i]=(DlVec3){forward.x*slope+sign*axis.x,forward.y*slope+sign*axis.y,
                               forward.z*slope+sign*axis.z};
    }
    return view;
}

static inline bool dl_packet_translation(const DlModelInstance *instance,float packed_units){
    return instance->rotation.x==0&&instance->rotation.y==0&&instance->rotation.z==0&&
        instance->scale.x==1&&instance->scale.y==1&&instance->scale.z==1&&packed_units>=512;
}

static inline bool dl_packet_in_range(DlVec3 local_eye){
    return fabsf(local_eye.x)<=128&&fabsf(local_eye.y)<=128&&fabsf(local_eye.z)<=128;
}

/* Only valid for two dl_packet_translation placements in the same view. */
static inline bool dl_packet_same_matrix(DlVec3 a,float units_a,DlVec3 b,float units_b){
    return units_a==units_b&&a.x==b.x&&a.y==b.y&&a.z==b.z;
}

static inline bool dl_packet_visible(const DlPacketView *view,DlVec3 local_eye,const DlRoomPacket *run){
    /* Only reject if even the farthest corner is beyond a side plane.
     * At >=512 units/metre vertex rounding is <=1 mm per axis. A 16.16
     * coefficient error per axis at maximum packed extent contributes
     * <=3*32768/(65536*64) metres per component. Leave additional space
     * for projection quantization, and leave near/far clipping to the RSP. */
    for(int i=0;i<4;++i){
        DlVec3 n=view->normal[i];
        float x=(n.x<0?run->lo.x:run->hi.x)-local_eye.x;
        float y=(n.y<0?run->lo.y:run->hi.y)-local_eye.y;
        float z=(n.z<0?run->lo.z:run->hi.z)-local_eye.z;
        if(n.x*x+n.y*y+n.z*z<-.1875f)return false;
    }
    return true;
}
#endif
