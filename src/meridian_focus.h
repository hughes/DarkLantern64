#ifndef DL_MERIDIAN_FOCUS_H
#define DL_MERIDIAN_FOCUS_H

#include "meridian_pages.h"
#include <math.h>
#include <stddef.h>

typedef struct { float u0,u1,v0,v1; int texture; } FocusRect;
typedef struct { float offset; int axis,first,count; } FocusPlane;
#include "meridian_focus_data.h"

/* A small grid of view rays measures visible screen area, including the
 * horizontal floor and upper gallery. Cluster coplanar receivers so a ray
 * needs only one division per plane. The vestibule is seen through the
 * same aperture that opens in the render mesh. */
static inline int focus_hit(const float *eye,const float *ray,bool open){
    float nearest=30;
    int texture=-1;
    /* The cooker supplies a small, fixed list. Specialize each plane's
     * axes and rectangle span instead of looking them up for every ray. */
#if defined(DL_MERIDIAN_HYBRID) && defined(N64)
#pragma GCC unroll 9
#endif
    for(unsigned i=0;i<sizeof focus_planes/sizeof *focus_planes;++i){
        FocusPlane p=focus_planes[i];
        int a=p.axis,b=(a+1)%3,c=(a+2)%3;
        float delta=p.offset-eye[a];
        if(delta*ray[a]<=0 || fabsf(delta)>=nearest*fabsf(ray[a]))continue;
        float t=delta/ray[a];
        float u=eye[b]+ray[b]*t,v=eye[c]+ray[c]*t;
        if(open&&a==2&&p.offset==-9&&fabsf(u)<1.16f&&v>.54f&&v<3.8f-.85f*fabsf(u))continue;
        for(int j=p.first;j<p.first+p.count;++j){
            FocusRect r=focus_rects[j];
            if(u<r.u0||u>r.u1||v<r.v0||v>r.v1)continue;
            texture=r.texture;
            nearest=t;
            break;
        }
    }
    return texture;
}

/* The shaded carving is shared by eight piers. Only replace the nearest
 * prominent one, retaining the other seven sets of resident draw commands.
 * IDs follow pier_fixture() in render_t3d.inc. */
static inline int focus_requests(DlVec3 eye,DlVec3 forward,DlVec3 right,DlVec3 up,
                                 float horizontal,float vertical,bool open,int last_pier){
    float score[64]={0},origin[]={eye.x,eye.y,eye.z};
    for(int y=-2;y<=2;++y)for(int x=-4;x<=4;++x){
        float u=x*(horizontal/4.5f),v=y*(vertical/2.5f);
        float ray[]={forward.x+u*right.x+v*up.x,forward.y+u*right.y+v*up.y,
                     forward.z+u*right.z+v*up.z};
        int texture=focus_hit(origin,ray,open);
        if(texture>=0)score[texture]+=1.f+(16-x*x)*(4-y*y)*(2.f/64);
    }
    /* The tracery and paired doors span four adjacent textures. Avoid a
     * sharp/soft split through a prominent circular window or medallion. */
    float glass=0,gate=0;
    for(int i=0;i<4;++i){glass+=score[focus_rose[i]];gate+=score[focus_gate[i]];}
    /* Looking through an open doorway gradually transfers coverage from
     * the surround to the inset window. Count both during the crossing. */
    bool through=open&&forward.z<0&&eye.z>-9&&(gate>=23||(glass>0&&gate+glass>=10));
    if(glass>=13||gate>=23||through){
        const int *set=glass>=gate?focus_rose:focus_gate;
        const int *other=set==focus_rose?focus_gate:focus_rose;
        if(through||dl_pages_group_ready(set)){
            dl_pages_group(set,through?other:NULL);
            return -1;
        }
    }
    for(int i=0;i<4;++i)score[focus_rose[i]]=score[focus_gate[i]]=0;
    int choice=-1;
    for(int lamp=4;lamp<12;++lamp){
        float x=(lamp<8?-4.25f:4.25f)-eye.x,z=9.f-6*(lamp&3)-eye.z;
        float d2=x*x+z*z;
        if(d2>36)continue;
        float y=fminf(5.17f,fmaxf(0,eye.y+forward.y*sqrtf(d2)))-eye.y;
        float depth=forward.x*x+forward.y*y+forward.z*z;
        float side=fabsf(right.x*x+right.y*y+right.z*z);
        float rise=fabsf(up.x*x+up.y*y+up.z*z);
        if(depth<=.1f||side>horizontal*depth+.42f||rise>vertical*depth+.4f)continue;
        float weight=178.f/(d2+1.f+side*side*2+rise*rise);
        if(lamp==5&&eye.x>-4.25f)score[FOCUS_PIER]=weight;
        if(lamp==last_pier)weight*=1.25f;
        if(weight>score[FOCUS_SHADE]){choice=lamp;score[FOCUS_SHADE]=weight;}
    }
    /* Let small, distant panels stay on the resident mip. Two large
     * surfaces dominate most views. Give a third or fourth a slot if
     * each covers a substantial part of the screen. */
    float first=0,second=0;
    for(int i=0;i<64;++i){
        if(score[i]>first){second=first;first=score[i];}
        else if(score[i]>second)second=score[i];
    }
    float limit=fmaxf(5.f,fminf(15.f,second));
    dl_pages_focus(score,limit);
    return choice;
}
#endif
