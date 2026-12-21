#ifndef DARKLANTERN_RENDER_SHADING_H
#define DARKLANTERN_RENDER_SHADING_H

#include "game.h"
#include <math.h>

/* Normals use inverse-transpose scale, followed by the same hinge and XYZ
 * rotations as positions. Normalizing also removes signed-byte quantization's
 * small length error; the common 1/127 factor cancels out. */
static inline DlVec3 dl_render_normal_vector(DlVec3 normal,DlVec3 scale,DlVec3 sine,DlVec3 cosine,bool door_open){
    DlVec3 n={normal.x/scale.x,normal.y/scale.y,normal.z/scale.z};
    if(door_open)n=(DlVec3){n.z,n.y,-n.x};
    n=(DlVec3){n.x,cosine.x*n.y-sine.x*n.z,sine.x*n.y+cosine.x*n.z};
    n=(DlVec3){cosine.y*n.x+sine.y*n.z,n.y,-sine.y*n.x+cosine.y*n.z};
    n=(DlVec3){cosine.z*n.x-sine.z*n.y,sine.z*n.x+cosine.z*n.y,n.z};
    float length=sqrtf(n.x*n.x+n.y*n.y+n.z*n.z);
    return length>0.000001f?(DlVec3){n.x/length,n.y/length,n.z/length}:(DlVec3){0,1,0};
}
static inline DlVec3 dl_render_normal(DlNormal packed,DlVec3 scale,DlVec3 sine,DlVec3 cosine,bool door_open){
    return dl_render_normal_vector((DlVec3){packed.x,packed.y,packed.z},scale,sine,cosine,door_open);
}

/* Project the reflected eye vector as on Meridian's gimbals. Here the moon
 * and a narrow sky band provide the two lobes, leaving UVs, texture memory,
 * alpha and the lighting cache available to arbitrary authored meshes.
 * Inputs are a unit normal, a unit moon vector and lit RGB in byte units. */
static inline DlVec3 dl_metal_color(DlSurface surface,DlVec3 lit,DlVec3 n,DlVec3 to_eye,DlVec3 moon){
    if(surface.finish==DL_FINISH_MATTE)return lit;
    float polish=surface.polish*(1.f/255);
    float inverse=1.f/sqrtf(to_eye.x*to_eye.x+to_eye.y*to_eye.y+to_eye.z*to_eye.z+.000001f);
    float facing=(n.x*to_eye.x+n.y*to_eye.y+n.z*to_eye.z)*inverse;
    DlVec3 r={2*facing*n.x-to_eye.x*inverse,2*facing*n.y-to_eye.y*inverse,2*facing*n.z-to_eye.z*inverse};
    float alignment=r.x*moon.x+r.y*moon.y+r.z*moon.z;
    float spot=1-(1-alignment)*(3+9*polish);
    float band=1-fabsf(r.y-.18f)*(3+4*polish);
    float rim=1-fabsf(facing);
    float shine=(spot>0?spot*spot:0)+(band>0?.33f*band:0)+.35f*rim*rim;
    /* Modulate by local luminance so metals never glow in an unlit room. */
    float light=(lit.x+2*lit.y+lit.z)*.25f;
    float spec=(light<95?light:95)*(.42f+1.88f*polish)*shine;
    float base=.99f-.23f*polish;
    if(surface.finish==DL_FINISH_BRASS)
        return (DlVec3){lit.x*base+spec,.71f*lit.y*base+.86f*spec,.29f*lit.z*base+.53f*spec};
    return (DlVec3){.78f*lit.x*base+.79f*spec,.88f*lit.y*base+.92f*spec,lit.z*base+spec};
}

/* An opt-in presentation cue, not a world light. Uses no new geometry,
 * texture, particle state or scene illumination queries. Full effect within
 * 4m; fades completely by 8m. Each placed model receives a stable phase. */
static inline float dl_loot_highlight_lift(float seconds,float distance,float phase){
    if(distance>=8)return 0;
    float fade=distance<=4?1:(8-distance)*0.25f;
    return (0.14f+0.64f*(0.5f-0.5f*cosf(seconds*(6.283185307f/3.6f)+phase)))*fade;
}

#endif
