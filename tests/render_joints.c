/* Differential against the original key division and general world/modelview
 * path. Include the decoder here to exercise every key without a public API. */
#include <assert.h>
#include <math.h>
#include <stdint.h>
#include "animation.c"
#include "render_transform.h"

static void animated(void){
    /* Synthetic articulated mesh with both rotating and translating joints. */
    const DlAnimTransform identity={{0,0,0},{0,0,0,1}};
    const DlAnimBone bones[]={
        {"root",-1,identity,identity},
        {"child",0,{{0,1,0},{0,0,0,1}},{{0,-1,0},{0,0,0,1}}}
    };
    const int16_t turn[]={0,0,0,32767, 15000,213,1917,28451, -154,-26094,100,19818};
    const int16_t move[]={0,0,0, -343,173,257, 555,-1024,999};
    const DlAnimTrack tracks[]={{0,DL_ANIM_TRANSLATION,3,move},{1,DL_ANIM_ROTATION,3,turn}};
    const DlAnimClip clip={.id="walk",.duration=2,.loop=true,.sample_count=3,
        .translation_scale=1/4096.f,.track_count=2,.tracks=tracks};
    const uint8_t joints[]={0,1};
    const DlAnimationAsset asset={.id="test",.bones=bones,.bone_count=2,.vertex_bones=joints,
        .clips=&clip,.clip_count=1,.head_bone=1,.bounds_radius=3};
    assert(dl_animation_validate(&asset,2));
    for(int i=0;i<1024;++i){
        float t=i/127.f;
        DlVec3 eye={sinf(t)*20,2.5f,cosf(t)*21};
        DlCameraBasis basis=dl_camera_basis(t*.79f,t*.29f-1);
        DlVec3 position={cosf(t)*14,3.1f,sinf(t)*9},rotation={0,-t,0};
        DlVec3 scale={i%2?1:-1,1,i%4?1:.35f};
        DlRenderPoseCache cache={0};
        assert(dl_render_pose_cache_update(&cache,true,&position,&rotation,&scale,false,0,0));
        assert(dl_render_yaw_only(&cache.world));
        DlAnimMatrix skin[2];
        assert(dl_animation_pose(&asset,0,t,-1,0,i%3*.25f,sinf(t),cosf(t),skin));
        for(int b=0;b<2;++b){
            DlAnimMatrix reference,view,world;
            float columns[4][4],gpu=64,packed=i%3?1024:512;
            dl_render_affine_compose(&reference,&cache.world,&skin[b]);
            dl_render_modelview(&view,&reference,eye,basis,gpu,packed);
            assert(dl_render_yaw_joint(columns,&world,&cache.world,&skin[b],&basis,&eye,gpu,gpu/packed));
            for(int j=0;j<12;++j){
                float actual=columns[j%4][j/4];
                assert(world.m[j]==reference.m[j]);
                assert(actual==view.m[j]);
                assert((int32_t)(actual*65536)==(int32_t)(view.m[j]*65536));
            }
        }
    }
}

static void limits(void){
    DlAnimMatrix unit={{1,0,0,0,0,1,0,0,0,0,1,0}},joint;
    const int constrained[]={1,4,5,6,9};
    for(unsigned i=0;i<sizeof constrained/sizeof *constrained;++i){
        DlAnimMatrix non_yaw=unit;
        non_yaw.m[constrained[i]]+=.125f;
        assert(!dl_render_yaw_only(&non_yaw));
    }
    DlVec3 eye={0};
    DlCameraBasis camera=dl_camera_basis(0,0);
    float columns[4][4];
    const float positions[]={512,-512,NAN,INFINITY};
    for(int i=0;i<4;++i){
        DlAnimMatrix offset=unit;
        offset.m[3]=positions[i];
        assert(!dl_render_yaw_joint(columns,&joint,&offset,&unit,&camera,&eye,64,64.f/1024));
    }
}

int main(void){
    for(int key=INT16_MIN;key<=INT16_MAX;++key)
        assert(decode_rotation((int16_t)key)==key/32767.f);
    animated();
    limits();
    return 0;
}
