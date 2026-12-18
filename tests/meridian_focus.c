#include "meridian_focus.h"
#include <assert.h>
#include <stdio.h>

static FILE *source;
static unsigned char displays[3];

size_t dl_pages_test_read(uint32_t offset,void *destination,size_t bytes) {
    assert(fseek(source,offset,SEEK_SET)==0);
    return fread(destination,1,bytes,source);
}

static void doorway(void) {
    const DlVec3 north={0,0,-1},right={1,0,0},up={0,1,0};
    const DlMeridianPageStats *s=dl_pages_stats();
    dl_pages_reset();
    /* Arrive with no pages at all. Once the gate is sharp, open the door.
     * Move close enough to fill the view with the window before it arrives. */
    for(int frame=0;frame<65;++frame){
        DlVec3 eye={0,2.25f,frame<34?-5.5f:-8.f};
        dl_pages_begin(&displays[frame%3]);
        focus_requests(eye,north,right,up,.97f,.50f,frame>=32,-1);
        dl_pages_update();
        assert(s->reads==(frame<64?2u*(frame+1):128u));
        if(frame<31){
            assert(!s->ready_mask);
            continue;
        }
        const int *set=frame<63?focus_gate:focus_rose;
        uint64_t mask=0;
        for(int i=0;i<4;++i){
            int surface=dl_pages_surface(set[i]);
            assert(surface>=0);
            mask|=UINT64_C(1)<<surface;
            for(int j=0;j<16;++j)assert(dl_pages_get(surface,j));
        }
        assert(s->ready_mask==mask);
    }
    assert(!s->errors && !s->evictions);
}

int main(int argc,char **argv) {
    static _Alignas(16) DlMeridianPage storage[DL_PAGE_SLOTS];
    assert(argc==2);
    source=fopen(argv[1],"rb");
    assert(source);
    dl_pages_init(storage);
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
    dl_pages_begin(&displays[0]);
    int lamp=focus_requests((DlVec3){-2.5f,1.5f,3},west,right,up,.9f,.5f,false,-1);
    for(int i=0;i<32;++i)dl_pages_update();
    assert(lamp==5 && dl_pages_surface(FOCUS_PIER)>=0 && dl_pages_surface(FOCUS_SHADE)>=0);
    seen[FOCUS_PIER]=seen[FOCUS_SHADE]=true;
    for(unsigned i=0;i<DL_PAGE_SURFACES;++i)assert(seen[i]);
    doorway();
    assert(fclose(source)==0);
    return 0;
}
