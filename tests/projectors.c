#include "render_projector.h"
#include <assert.h>

static void close_xyz(DlVec3 a,DlVec3 b){
    assert(fabsf(a.x-b.x)<1.e-5f&&fabsf(a.y-b.y)<1.e-5f&&fabsf(a.z-b.z)<1.e-5f);
}

static void floor_depth(void){
    const float scale=2*.12f*64/(64-.12f);
    float standing=dl_projector_depth_bias(scale,164,1.5f);
    float crouching=dl_projector_depth_bias(scale,164,.8f);
    /* At the default viewport the bias spans the same fraction of a
     * screen row at both heights, even after RSP Z quantization. */
    assert(roundf(standing*16384)==24);
    assert(roundf(crouching*16384)==45);
    assert(fabsf(standing*1.5f-crouching*.8f)<1.e-6f);
    assert(dl_projector_depth_bias(scale,328,1.5f)==standing*.5f);
    assert(dl_projector_depth_bias(scale,164,0)==crouching);
    assert(dl_projector_depth_bias(scale,164,20)==8.f/16384.f);
    assert(dl_projector_depth_bias(scale,64,.8f)==48.f/16384.f);
}

static void floor_gain(void){
    assert(dl_projector_floor_gain(0,1)==0);
    assert(dl_projector_floor_gain(1,0)==0);
    assert(dl_projector_floor_gain(1,1)==88);
    assert(dl_projector_floor_gain(.5f,1)==44);
    assert(dl_projector_floor_gain(4,.5f)==48);
    /* Even a white pane at maximum authored power must fit over a
     * 5-bit channel at 19, with no wrap in the RDP additive blender. */
    unsigned alpha=(unsigned)dl_projector_floor_gain(4,1);
    assert(alpha==96 && (19<<3)+(255*(alpha>>3)>>5)<=255);
}

int main(void){
    floor_depth();
    floor_gain();
    DlProjector p={.position={-2,5,-1},.target={1,1,3},.width=2,.height=6,.color={1,.5f,.25f}};
    DlProjectorBasis light=dl_projector_basis(&p);
    close_xyz(dl_projector_point(&light,.5f,.5f,1),p.position);
    close_xyz(dl_projector_point(&light,1,.5f,0),(DlVec3){1.8f,1,2.4f});
    close_xyz(dl_projector_point(&light,.5f,0,0),(DlVec3){-.8f,1,.6f});
    for(int i=0;i<=10;++i){
        DlVec3 sample=dl_projector_point(&light,.2f,.8f,.1f*i);
        DlVec2 uv=dl_projector_uv(&light,sample);
        assert(fabsf(uv.u-.2f)<1.e-5f&&fabsf(uv.v-.8f)<1.e-5f);
        close_xyz(dl_projector_land(&light,sample),dl_projector_point(&light,.2f,.8f,0));
    }
    assert(dl_projector_intersects(&light,dl_projector_point(&light,.5f,1.2f,.5f),1));
    assert(!dl_projector_intersects(&light,dl_projector_point(&light,.5f,1.3f,.5f),1));
    assert(!dl_projector_intersects(&light,dl_projector_point(&light,.5f,.5f,-.3f),1));
    p.position=(DlVec3){1,5,3};
    light=dl_projector_basis(&p);
    close_xyz(dl_projector_point(&light,0,0,.5f),(DlVec3){0,3,0});
    close_xyz(dl_projector_sample(&light,.5f,.5f),p.color);
    DlVec3 black={0};
    close_xyz(dl_projector_sample(&light,.1f,.1f),black);

    uint16_t tile[DL_PROJECTOR_SIZE*DL_PROJECTOR_SIZE]={0};
    p.transmission=tile;
    tile[15*32+15]=0xf801;
    tile[15*32+16]=0x07c1;
    tile[16*32+15]=0x003f;
    tile[16*32+16]=0xfffe; /* no alpha */
    close_xyz(dl_projector_sample(&light,.5f,.5f),(DlVec3){.25f,.125f,.0625f});
    tile[16*32+16]=0xffff;
    close_xyz(dl_projector_sample(&light,.5f,.5f),(DlVec3){.5f,.25f,.125f});
    for(int i=0;i<32*32;++i)tile[i]=0xffff;
    close_xyz(dl_projector_sample(&light,.5f,.5f),p.color);
    close_xyz(dl_projector_sample(&light,.0625f,.5f),(DlVec3){.5f,.25f,.125f});
    close_xyz(dl_projector_sample(&light,-1,.5f),black);
    close_xyz(dl_projector_sample(&light,.5f,1),black);

    /* One long projected limb crosses the entire pool while its midpoint
     * and both end joints lie outside. Height must interpolate too. */
    DlVec2 a={.5f,-40},b={.5f,20};
    float ha=3,hb=0;
    assert(dl_projector_clip(&a,&b,&ha,&hb,4));
    assert(fabsf(a.v)<1.e-5f&&fabsf(b.v-1)<1.e-5f);
    assert(fabsf(ha-1)<1.e-5f&&fabsf(hb-.95f)<1.e-5f);
    a=(DlVec2){-.5f,.4f};b=(DlVec2){.5f,.4f};
    ha=-1;hb=7;
    assert(dl_projector_clip(&a,&b,&ha,&hb,4));
    assert(a.u==0&&ha==3&&b.u==.125f&&hb==4);
    ha=hb=5;
    assert(!dl_projector_clip(&a,&b,&ha,&hb,4));

    const uint8_t bones[]={1,3,1,3,0};
    const DlVec3 points[]={{-.1f,0,-.1f},{1,2,3},{.1f,1,.1f},{2,2,3},{3,4,5}};
    const DlAnimationAsset rig={.bone_count=4,.vertex_bones=bones};
    const DlMesh mesh={.animation=&rig,.vertices=points,.vertex_count=5};
    DlProjectorLimb limbs[4];
    dl_projector_limbs(&mesh,limbs);
    assert(!limbs[0].radius&&!limbs[2].radius);
    assert(limbs[1].radius>.1f&&limbs[1].radius<.15f);
    close_xyz(limbs[1].a,(DlVec3){0,limbs[1].radius,0});
    close_xyz(limbs[1].b,(DlVec3){0,1-limbs[1].radius,0});
    close_xyz(limbs[3].b,(DlVec3){1.99f,2,3});
    return 0;
}
