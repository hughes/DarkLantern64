#include "meridian_focus.h"
#include <assert.h>

static float scores[64];
void dl_pages_request(int texture,float priority) {
    assert((unsigned)texture < DL_PAGE_SURFACES && priority>0);
    scores[texture]=priority;
}

int main(void) {
    /* Probe both sides of every axis-aligned surface, including the six
     * additional targets in the vestibule. Fixture texture IDs equal their
     * streaming IDs, but the order differs from the plane order. */
    bool seen[DL_PAGE_SURFACES]={false};
    for(unsigned i=0;i<sizeof focus_planes/sizeof *focus_planes;++i){
        FocusPlane p=focus_planes[i];
        for(int j=p.first;j<p.first+p.count;++j){
            FocusRect r=focus_rects[j];
            float eye[3],ray[3]={0};
            eye[(p.axis+1)%3]=(r.u0+r.u1)*.5f;
            eye[(p.axis+2)%3]=(r.v0+r.v1)*.5f;
            for(int side=-1;side<=1;side+=2){
                eye[p.axis]=p.offset-side*.05f;
                ray[p.axis]=(float)side;
                assert(focus_hit(eye,ray,false)==r.texture);
            }
            seen[r.texture]=true;
        }
    }
    const float eye[]={.25f,2,-7},north[]={0,0,-1};
    int closed=focus_hit(eye,north,false),open=focus_hit(eye,north,true);
    assert(closed>=0&&open>=0&&closed!=open);
    const DlVec3 up={0,1,0},right={0,0,-1},west={-1,0,0};
    int lamp=focus_requests((DlVec3){-2.5f,1.5f,3},west,right,up,.9f,.5f,false,-1);
    assert(lamp==5 && scores[FOCUS_PIER]>0 && scores[FOCUS_SHADE]>0);
    seen[FOCUS_PIER]=seen[FOCUS_SHADE]=true;
    for(unsigned i=0;i<DL_PAGE_SURFACES;++i)assert(seen[i]);
    return 0;
}
