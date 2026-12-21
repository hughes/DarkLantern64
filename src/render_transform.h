#ifndef DARKLANTERN_RENDER_TRANSFORM_H
#define DARKLANTERN_RENDER_TRANSFORM_H

#include "animation.h"
#include "render_camera.h"

typedef struct { DlVec3 position,sine,cosine; bool door_open; } DlRenderPose;
typedef struct {
    DlRenderPose pose;
    DlAnimMatrix world;
    bool valid;
} DlRenderPoseCache;

/* Immutable instances retain their exact pose/world matrix until the hinge
 * state changes. Moving instances refresh every call. Clear the cache before
 * reusing it for a different level or changing authored transforms/hinges.
 * Returns true when rebuilt. Camera-dependent transforms are never cached. */
bool dl_render_pose_cache_update(DlRenderPoseCache *cache,bool dynamic,
    const DlVec3 *position,const DlVec3 *rotation,const DlVec3 *scale,
    bool door_open,float hinge_x,float hinge_z);

/* Reuses animation's row-major 3x4 affine format. No trigonometry in these
 * helpers: compute sine/cosine once per instance. Scale must be nonzero and
 * all inputs finite. The hinge is in scaled mesh space, exactly as render.c:
 * S -> optional H about (hinge_x,hinge_z) -> Rx -> Ry -> Rz -> translation. */
void dl_render_instance_matrix(DlAnimMatrix *out,DlVec3 position,DlVec3 scale,
    DlVec3 sine,DlVec3 cosine,bool door_open,float hinge_x,float hinge_z);

/* out = left * right; either input may alias out. For animated positions use
 * instance * skin, where skin is animation's bind-to-current bone transform. */
void dl_render_affine_compose(DlAnimMatrix *out,const DlAnimMatrix *left,
    const DlAnimMatrix *right);
DlVec3 dl_render_matrix_point(const DlAnimMatrix *matrix,DlVec3 point);

/* Inverse-transpose instance scale, then hinge/Euler, applied after the
 * optional rigid bone rotation: Rz*Ry*Rx*H*S^-1*boneRotation. Translation is
 * zero. Build once per bone/instance and normalize each distinct normal. */
void dl_render_normal_matrix(DlAnimMatrix *out,DlVec3 scale,DlVec3 sine,
    DlVec3 cosine,bool door_open,const DlAnimMatrix *bone);
DlVec3 dl_render_matrix_normal(const DlAnimMatrix *matrix,DlVec3 normal);

/* Build a camera-relative modelview for integer packed mesh positions.
 * world maps original metre coordinates into world metres. Output maps
 * packed positions to GPU units using camera right/up/-forward (RH -Z).
 * Typical units: gpu_units_per_metre=64, packed_units_per_metre=1024.
 * Both scales must be positive finite values. Projection is separate.
 * Subtract the eye before camera rotation to retain local precision. */
void dl_render_modelview(DlAnimMatrix *out,const DlAnimMatrix *world,
    DlVec3 eye,DlCameraBasis camera,float gpu_units_per_metre,
    float packed_units_per_metre);

/* T3DMat4.m uses column-major [column][row]. The last row is {0,0,0,1}.
 * Passing a T3DMat4's .m requires no casts or dependency on Tiny3D here. */
void dl_render_matrix_column_major(float out[4][4],const DlAnimMatrix *matrix);

/* An upright actor has no Y coupling. Test the actual matrix once so
 * pitched/rolled assets and non-unit vertical scales use the general path. */
static inline bool dl_render_yaw_only(const DlAnimMatrix *world){
    const float *w=world->m;
    return w[1]==0&&w[4]==0&&w[5]==1&&w[6]==0&&w[9]==0;
}

/* Fuse the two transforms and transpose into Tiny3D's 3x4 input. Preserve
 * the intermediate world joint for normals and fog, and subtract the eye
 * before the camera rotation. Do not reassociate the world and camera. */
static inline bool dl_render_yaw_joint(float out[4][4],DlAnimMatrix *joint,
    const DlAnimMatrix *world,const DlAnimMatrix *skin,const DlCameraBasis *basis,
    const DlVec3 *eye,float units,float scale){
    const float *w=world->m,*s=skin->m;
    for(int c=0;c<4;++c){
        float x=w[0]*s[c]+w[2]*s[c+8],y=s[c+4],z=w[8]*s[c]+w[10]*s[c+8];
        if(c==3){x+=w[3];y+=w[7];z+=w[11];}
        joint->m[c]=x;joint->m[c+4]=y;joint->m[c+8]=z;
        if(c==3){x-=eye->x;y-=eye->y;z-=eye->z;scale=units;}
        float right=(basis->right.x*x+basis->right.y*y+basis->right.z*z)*scale;
        float up=(basis->up.x*x+basis->up.y*y+basis->up.z*z)*scale;
        float back=(-basis->forward.x*x-basis->forward.y*y-basis->forward.z*z)*scale;
        if(!(fabsf(right)<32768&&fabsf(up)<32768&&fabsf(back)<32768))return false;
        out[c][0]=right;out[c][1]=up;out[c][2]=back;
    }
    return true;
}

#endif
