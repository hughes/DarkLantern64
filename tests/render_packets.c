/* Portable checks of the general renderer's stream and visibility contract. */
#include "render_packet_view.h"
#include "animation.h"
#include <assert.h>
#include <string.h>

static void check_candidates(void){
    DlModelInstance model={.role=DL_MODEL_STATIC,.texture=2,.double_sided=true};
    DlVec2 uv={0};
    DlMesh mesh={.index_count=24,.uvs=&uv};
    assert(dl_packet_candidate(&model,&mesh));
    mesh.uvs=NULL;
    mesh.stream_key=UINT64_C(0x1234567801);
    assert(dl_packet_candidate(&model,&mesh)); /* No ID or bank address required. */
    for(int role=DL_MODEL_GUARD;role<=DL_MODEL_LOOT;++role){
        model.role=role;
        assert(!dl_packet_candidate(&model,&mesh));
    }
    model.role=DL_MODEL_STATIC;
    model.loot_highlight=true;
    assert(!dl_packet_candidate(&model,&mesh));
    model.loot_highlight=false;
    DlAnimationAsset asset={0};
    mesh.animation=&asset;
    assert(!dl_packet_candidate(&model,&mesh));
    mesh.animation=NULL;
    mesh.index_count=21;
    assert(!dl_packet_candidate(&model,&mesh));
}

static void check_plan(void){
    /* A streamed group uses unique local vertices for every corner. The
     * full batches split again to leave space for the aligned index DMA. */
    enum { N=3*117 };
    DlVec3 bank[2][N];
    uint16_t indices[N];
    for(unsigned i=0;i<N;++i){
        bank[0][i]=(DlVec3){(float)(i/48)*6,(float)(i%2),.25f*(i%3)};
        indices[i]=i;
    }
    memcpy(bank[1],bank[0],sizeof bank[1]);
    DlMesh mesh={.vertices=bank[0],.vertex_count=N,.indices=indices,.index_count=N,.stream_key=7};
    DlRenderBatches data={0};
    assert(dl_render_batches_build(&mesh,&data));
    DlPacketPlan plan={0};
    assert(!dl_packet_plan_step(&plan,&mesh,&data));
    assert(plan.count==1);
    plan=(DlPacketPlan){0}; /* Cancel the pending bank and stage another. */
    mesh.vertices=bank[1];
    unsigned steps=0;
    bool done;
    do{
        done=dl_packet_plan_step(&plan,&mesh,&data);
        ++steps;
        assert(plan.count==steps&&steps<=N/3);
    }while(!done);
    assert(plan.batch==data.batch_count&&!plan.offset&&plan.count>data.batch_count);
    assert(dl_packet_plan_step(&plan,&mesh,&data)&&plan.count==steps);
    unsigned bytes=0,count=0,total=0;
    for(unsigned i=0;i<data.batch_count;++i){
        const DlRenderBatch *batch=&data.batches[i];
        for(unsigned j=0;j<batch->index_count;){
            DlRoomPacket run=dl_room_packet(&mesh,&data,batch,j);
            assert(run.indices>0&&run.indices%3==0);
            assert(run.first+run.vertices<=batch->vertex_count);
            for(unsigned k=0;k<run.indices;++k){
                unsigned v=data.indices[batch->index_offset+j+k]+batch->vertex_offset;
                assert(data.vertices[v].source_vertex==total+k);
            }
            bytes+=dl_packet_index_bytes(run.indices);
            ++count;
            total+=run.indices;
            j+=run.indices;
        }
    }
    assert(count==plan.count&&bytes==plan.bytes&&total==N);
    assert(dl_packet_budget(plan.count,&data,96));
    assert(!dl_packet_budget(N/3,&data,96));
    dl_render_batches_free(&data);
    DlRenderBatch batch={.index_count=99};
    DlRenderBatches smooth={.batches=&batch,.batch_count=1};
    assert(dl_packet_budget(4,&smooth,96)&&!dl_packet_budget(5,&smooth,96));
}

static void check_view(void){
    DlRenderFrustum f=dl_render_frustum(.12f,64,1,.5f);
    DlPacketView view=dl_packet_view((DlVec3){1,0,0},(DlVec3){0,1,0},(DlVec3){0,0,1},&f);
    DlModelInstance model={.position={4096,2,-4096},.scale={1,1,1}};
    DlVec3 eye={4098,3,-4100};
    DlVec3 local={eye.x-model.position.x,eye.y-model.position.y,eye.z-model.position.z};
    assert(dl_packet_translation(&model,1024));
    assert(dl_packet_translation(&model,512));
    assert(!dl_packet_translation(&model,256));
    assert(dl_packet_in_range(local));
    assert(!dl_packet_in_range((DlVec3){129,0,0}));
    assert(dl_packet_same_matrix(model.position,1024,model.position,1024));
    assert(!dl_packet_same_matrix(model.position,1024,model.position,512));
    assert(!dl_packet_same_matrix(local,1024,(DlVec3){2.01f,1,-4},1024));
    assert(!dl_packet_same_matrix(local,1024,(DlVec3){2,1.01f,-4},1024));
    assert(!dl_packet_same_matrix(local,1024,(DlVec3){2,1,-4.01f},1024));
    model.rotation.z=.03f;
    assert(!dl_packet_translation(&model,1024));
    model.rotation.z=0;
    model.scale.x=-1;
    assert(!dl_packet_translation(&model,1024));

    DlRoomPacket box={.lo={1,0,-1},.hi={3,2,1}};
    assert(dl_packet_visible(&view,local,&box));
    assert(!dl_packet_visible(&view,(DlVec3){-10,1,-4},&box));
    assert(!dl_packet_visible(&view,(DlVec3){10,1,-4},&box));
    assert(!dl_packet_visible(&view,(DlVec3){2,-10,-4},&box));
    assert(!dl_packet_visible(&view,(DlVec3){2,10,-4},&box));
    assert(!dl_packet_visible(&view,(DlVec3){2,1,4},&box));
    box.lo=box.hi=(DlVec3){6.1f,1,0}; /* just outside, within quantization margin */
    assert(dl_packet_visible(&view,local,&box));
    box.lo=box.hi=(DlVec3){6.4f,1,0};
    assert(!dl_packet_visible(&view,local,&box));
    /* The nearest corner is outside. Another corner intersects the view. */
    box.hi.z=1;
    assert(dl_packet_visible(&view,local,&box));
    view=dl_packet_view((DlVec3){0,0,-1},(DlVec3){0,1,0},(DlVec3){1,0,0},&f);
    box.lo=box.hi=(DlVec3){6,1,-4};
    assert(dl_packet_visible(&view,local,&box));
    box.lo=box.hi=(DlVec3){-2,1,-4};
    assert(!dl_packet_visible(&view,local,&box));
}

int main(void){
    check_candidates();
    check_plan();
    check_view();
    return 0;
}
