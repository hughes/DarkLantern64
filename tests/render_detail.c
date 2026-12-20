/* Portable detail renderer checks. Only the device-facing operations are mocked. */
#include <assert.h>
#include <stdlib.h>
#include <string.h>
#include "game.h"
#include "render_detail.h"

static uint16_t scalar(uint16_t a,uint16_t b,unsigned weight){
    unsigned out=1;
    for(unsigned shift=1;shift<=11;shift+=5){
        unsigned low=(a>>shift)&31,high=(b>>shift)&31;
        out|=((low*(16-weight)+high*weight+8)/16)<<shift;
    }
    return (uint16_t)out;
}

static void check_pixels(void){
    /* Cover every low/high pair on each channel, including opposite
     * slopes in adjacent lanes and round-half-up at each fade step. */
    for(unsigned a=0;a<32;++a)for(unsigned b=0;b<32;++b){
        uint16_t low=(a<<11)|((31-a)<<6)|(b<<1)|1;
        uint16_t high=(b<<11)|((31-b)<<6)|(a<<1)|1;
        for(unsigned w=0;w<=DL_DETAIL_LEVELS;++w){
            uint16_t expected=scalar(low,high,w);
            assert(dl_detail_pixel(low,high,w)==expected);
            assert(dl_detail_pixel(high,low,16-w)==expected);
        }
    }
}

static void check_selection(void){
    DlDetailSlot slots[]={{-1,0},{-1,0}};
    int wanted[DL_DETAIL_SLOTS];
    float score[DL_DETAIL_TEXTURES]={0};
    score[1]=-1;
    dl_detail_select(score,slots,wanted);
    assert(wanted[0]==-1 && wanted[1]==-1);
    score[63]=4;
    dl_detail_select(score,slots,wanted);
    assert(wanted[0]==63 && wanted[1]==-1);
    score[0]=score[17]=4;
    dl_detail_select(score,slots,wanted);
    assert(wanted[0]==0 && wanted[1]==17);
    slots[0]=(DlDetailSlot){63,8};
    slots[1]=(DlDetailSlot){17,1};
    score[0]=4.99f;
    dl_detail_select(score,slots,wanted);
    assert(wanted[0]==17 && wanted[1]==63);
    score[0]=5.01f;
    dl_detail_select(score,slots,wanted);
    assert(wanted[0]==0 && wanted[1]==17);
    score[17]=0;
    dl_detail_select(score,slots,wanted);
    assert(wanted[0]==0 && wanted[1]==63);

    DlDetailSlot slot={7,0};
    for(unsigned w=1;w<=16;++w){
        dl_detail_step(&slot,true);
        assert(slot.texture==7 && slot.weight==w);
    }
    dl_detail_step(&slot,true);
    assert(slot.weight==16);
    for(int i=0;i<9;++i)dl_detail_step(&slot,false);
    dl_detail_step(&slot,true);
    assert(slot.texture==7 && slot.weight==8);
    for(int i=7;i>=0;--i){
        dl_detail_step(&slot,false);
        assert(slot.weight==(unsigned)i && slot.texture==(i?7:-1));
    }
    dl_detail_step(&slot,false);
    assert(!slot.weight && slot.texture==-1);
}

enum { FMT_RGBA16=1, TLUT_NONE=0, TILE0=0, REPEAT_INFINITE=-1, ROM_BASE=4096 };
typedef struct { void *buffer; unsigned width,height,stride,format; } surface_t;
typedef struct { struct { int repeats,scale_log; } s,t; } rdpq_texparms_t;
static uint16_t pixels[4][6]; /* Padded rows expose incorrect stride assumptions. */
static surface_t low={pixels,4,4,sizeof pixels[0],FMT_RGBA16};
static surface_t *textures[]={&low,&low,&low,&low};
static surface_t uploaded;
static rdpq_texparms_t params;
static unsigned busy,rom_bytes=3*4096,writebacks;
static bool no_memory;
#define PI_STATUS (&busy)
#define memalign(a,n) (no_memory?NULL:malloc(n))
#define sprite_get_format(s) ((s)->format)
#define sprite_get_pixels(s) (*(s))
#define dfs_rom_addr(path) ROM_BASE
#define dfs_rom_size(path) rom_bytes
#define data_cache_hit_invalidate(p,n) ((void)0)
#define data_cache_hit_writeback(p,n) (++writebacks)
#define dma_wait() ((void)0)
#define rdpq_mode_tlut(t) assert((t)==TLUT_NONE)
#define debugf(...) ((void)0)

static void dma_read_raw_async(void *dst,unsigned addr,size_t size){
    assert(!busy && size==4096 && addr%4096==0 && addr>=ROM_BASE && addr<ROM_BASE+rom_bytes);
    unsigned page=(addr-ROM_BASE)/4096;
    memset(dst,page==0?255:page==1?85:51,size);
    if(page==2)((uint8_t *)dst)[size-1]^=1; /* Corruption even outside the visible texels. */
}
static surface_t surface_make_linear(void *ptr,unsigned format,unsigned w,unsigned h){
    return (surface_t){ptr,w,h,2*w,format};
}
static void rdpq_tex_upload(int tile,const surface_t *surface,const rdpq_texparms_t *options){
    assert(tile==TILE0 && surface->format==FMT_RGBA16);
    uploaded=*surface;
    params=*options;
}
#include "render_detail.inc"

static void check_bind(int texture,unsigned weight){
    assert(scene_detail_bind(texture));
    bool wide=texture==0;
    assert(uploaded.width==(wide?8u:4u) && uploaded.height==(wide?4u:8u));
    assert(params.s.scale_log==(wide?-1:0) && params.t.scale_log==(wide?0:-1));
    assert(params.s.repeats==REPEAT_INFINITE && params.t.repeats==REPEAT_INFINITE);
    const uint16_t *out=uploaded.buffer;
    for(unsigned y=0;y<uploaded.height;++y)for(unsigned x=0;x<uploaded.width;++x){
        unsigned u=wide?x/2:x,v=wide?y:y/2;
        uint16_t base=pixels[v][u];
        if(wide && (x&1))base=scalar(base,pixels[v][(u+1)%4],8);
        if(!wide && (y&1))base=scalar(base,pixels[(v+1)%4][u],8);
        assert(out[y*uploaded.width+x]==scalar(base,wide?0xffff:0x5555,weight));
    }
}

static void check_cache(void){
    const DlTexture tiles[]={{"wide",4,4},{"tall",4,4},{"bad",4,4},{"absent",4,4}};
    DlLevel level={.textures=tiles,.texture_count=4};
    int displays[4]={0};
    for(unsigned i=0;i<4;++i)for(unsigned j=0;j<6;++j)pixels[i][j]=(i*6+j)*2346+1;
    low.format=0;
    scene_detail_prepare(&level);
    assert(!scene_detail.storage && !scene_detail_bind(0));
    scene_detail_release();
    low.format=FMT_RGBA16;
    --rom_bytes;
    scene_detail_prepare(&level);
    assert(scene_detail.errors && !scene_detail_bind(0));
    scene_detail_release();
    ++rom_bytes;
    no_memory=true;
    scene_detail_prepare(&level);
    assert(scene_detail.errors && !scene_detail_bind(0));
    scene_detail_release();
    no_memory=false;
    scene_detail_prepare(&level);
    assert(scene_detail.storage && scene_detail.page[3]<0 && !scene_detail_bind(3));
    busy=1;
    scene_detail.score[0]=4;
    scene_detail_begin(displays);
    assert(!scene_detail.reads && !scene_detail_bind(0));
    busy=0;
    for(unsigned f=0;f<=17;++f){
        scene_detail.score[0]=4;
        scene_detail.score[1]=2;
        scene_detail_begin(displays+f%3);
        assert(scene_detail.reads==(f?2u:1u));
        check_bind(0,f>=16?16:f+1);
        unsigned before=writebacks;
        assert(scene_detail_bind(0) && writebacks==before);
        if(f)check_bind(1,f>=16?16:f);
        else assert(!scene_detail_bind(1));
    }
    /* Release the wide slot only at zero. A corrupt replacement must
     * leave its resident fallback intact while the tall page stays live. */
    for(unsigned f=1;f<=16;++f){
        scene_detail.score[1]=2;
        scene_detail.score[2]=4;
        scene_detail_begin(displays+f%3);
        check_bind(1,16);
        if(f<16)check_bind(0,16-f);
        else assert(!scene_detail_bind(0));
        assert(!scene_detail_bind(2));
    }
    assert(scene_detail.reads==3 && scene_detail.errors==1 && scene_detail.page[2]<0);
    scene_detail_begin(displays+3);
    assert(!scene_detail_bind(1) && scene_detail.errors==2);
    scene_detail_report();
    scene_detail_release();
}

int main(void){
    check_pixels();
    check_selection();
    check_cache();
    return 0;
}
