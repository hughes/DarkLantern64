/* Optional texture cache for ordinary Tiny3D scenes. The packed UVs and
 * lighting stay at their resident scale. An RDP tile shift supplies the
 * extra samples, without a second geometry pass or changes to the blend mode. */
#include "detail_pages.h"
#include "render_detail.h"
#include "mission.h"

enum { DETAIL_DISPLAYS=3, DETAIL_TEXELS=DL_DETAIL_PAGE_BYTES/2 };
typedef struct {
    uint16_t original[DL_DETAIL_SLOTS][DETAIL_TEXELS];
    uint16_t display[DETAIL_DISPLAYS][DL_DETAIL_SLOTS][DETAIL_TEXELS];
} DetailStorage;

static struct {
    DetailStorage *storage;
    const void *buffers[DETAIL_DISPLAYS];
    DlDetailSlot slots[DL_DETAIL_SLOTS];
    uint8_t ready[DETAIL_DISPLAYS][DL_DETAIL_SLOTS];
    int page[DL_DETAIL_TEXTURES];
    float score[DL_DETAIL_TEXTURES];
    uint32_t rom;
    unsigned frame,reads,errors,blended,full;
} scene_detail;

/* Both callers have drained the RDP before retiring resident sprites. */
static void scene_detail_release(void){
    free(scene_detail.storage);
    memset(&scene_detail,0,sizeof scene_detail);
}

static void scene_detail_prepare(const DlLevel *level){
    bool used=false;
    for(unsigned i=0;i<DL_DETAIL_SLOTS;++i)scene_detail.slots[i].texture=-1;
    for(int t=0;t<level->texture_count;++t){
        const DlTexture *base=&level->textures[t];
        scene_detail.page[t]=-1;
        for(unsigned n=0;n<DL_DETAIL_PAGE_COUNT;++n){
            const DlDetailPage *p=dl_detail_pages+n;
            if(strcmp(p->path,base->path))continue;
            if(sprite_get_format(textures[t])==FMT_RGBA16&&textures[t]->width==base->width&&
               textures[t]->height==base->height&&p->width*p->height<=DETAIL_TEXELS&&
               ((p->width==2*base->width&&p->height==base->height)||
                (p->height==2*base->height&&p->width==base->width))){
                scene_detail.page[t]=n;
                used=true;
            }
            break;
        }
    }
    if(!used)return;
    scene_detail.rom=dfs_rom_addr(DL_DETAIL_PAGE_PATH)&0x1fffffff;
    if(!scene_detail.rom||(scene_detail.rom&1)||
       dfs_rom_size(DL_DETAIL_PAGE_PATH)!=DL_DETAIL_PAGE_COUNT*DL_DETAIL_PAGE_BYTES){
        ++scene_detail.errors;
        return;
    }
    scene_detail.storage=memalign(16,sizeof(DetailStorage));
    if(!scene_detail.storage)++scene_detail.errors;
}

/* The source record is CPU-only. Its old version may be replaced even
 * if a previous display is still using a copy of its blended texels. */
static void scene_detail_fetch(unsigned slot,int texture){
    const unsigned page=scene_detail.page[texture];
    void *dst=scene_detail.storage->original[slot];
    data_cache_hit_invalidate(dst,DL_DETAIL_PAGE_BYTES);
    dma_read_raw_async(dst,scene_detail.rom+page*DL_DETAIL_PAGE_BYTES,DL_DETAIL_PAGE_BYTES);
    dma_wait();
    ++scene_detail.reads;
    if((dl_mission_crc32_update(UINT32_MAX,dst,DL_DETAIL_PAGE_BYTES)^UINT32_MAX)!=dl_detail_pages[page].crc32){
        scene_detail.page[texture]=-1;
        ++scene_detail.errors;
        return;
    }
    scene_detail.slots[slot]=(DlDetailSlot){texture,1};
    for(int i=0;i<DETAIL_DISPLAYS;++i)scene_detail.ready[i][slot]=0;
}

static void scene_detail_begin(const void *buffer){
    if(!scene_detail.storage)return;
    /* Only display_get retires all RDP reads. RSP fences alone are
     * insufficient because texture DMA can still be in flight. */
    unsigned f=0;
    while(f<DETAIL_DISPLAYS&&scene_detail.buffers[f]&&scene_detail.buffers[f]!=buffer)++f;
    scene_detail.frame=f;
    if(f==DETAIL_DISPLAYS){++scene_detail.errors;return;}
    scene_detail.buffers[f]=buffer;
    int wanted[DL_DETAIL_SLOTS];
    dl_detail_select(scene_detail.score,scene_detail.slots,wanted);
    memset(scene_detail.score,0,sizeof scene_detail.score);
    int vacant=-1;
    for(int i=0;i<DL_DETAIL_SLOTS;++i){
        DlDetailSlot *slot=scene_detail.slots+i;
        bool active=false;
        for(int j=0;j<DL_DETAIL_SLOTS;++j)if(slot->texture>=0&&slot->texture==wanted[j]){
            active=true;
            wanted[j]=-1;
        }
        dl_detail_step(slot,active);
        if(slot->texture<0)vacant=i;
    }
    /* At most one 4 KiB read per frame. A busy PI defers the request. */
    if(vacant>=0)for(int j=0;j<DL_DETAIL_SLOTS;++j)if(wanted[j]>=0){
        if(!(*PI_STATUS&3u))scene_detail_fetch(vacant,wanted[j]);
        break;
    }
}

static bool scene_detail_bind(int t){
    unsigned f=scene_detail.frame;
    if(!scene_detail.storage||f>=DETAIL_DISPLAYS)return false;
    unsigned i=0;
    while(i<DL_DETAIL_SLOTS&&scene_detail.slots[i].texture!=t)++i;
    if(i==DL_DETAIL_SLOTS)return false;
    const DlDetailPage *p=dl_detail_pages+scene_detail.page[t];
    bool wide=p->width>textures[t]->width;
    unsigned weight=scene_detail.slots[i].weight;
    uint16_t *out=scene_detail.storage->display[f][i];
    if(scene_detail.ready[f][i]!=weight){
        const uint16_t *high=scene_detail.storage->original[i];
        unsigned bytes=p->width*p->height*sizeof(*high);
        if(weight==DL_DETAIL_LEVELS)memcpy(out,high,bytes);
        else{
            surface_t low=sprite_get_pixels(textures[t]);
            for(unsigned y=0;y<p->height;++y){
                unsigned row=wide?y:y/2;
                const uint8_t *base=low.buffer;
                const uint16_t *a=(const uint16_t *)(base+row*low.stride);
                const uint16_t *b=(!wide&&(y&1))?
                    (const uint16_t *)(base+(row+1==low.height?0:row+1)*low.stride):NULL;
                dl_detail_row(out+y*p->width,a,b,high+y*p->width,p->width,weight,wide);
            }
        }
        data_cache_hit_writeback(out,bytes);
        scene_detail.ready[f][i]=weight;
    }
    if(weight==DL_DETAIL_LEVELS)++scene_detail.full;
    else ++scene_detail.blended;
    surface_t tile=surface_make_linear(out,FMT_RGBA16,p->width,p->height);
    rdpq_mode_tlut(TLUT_NONE);
    rdpq_tex_upload(TILE0,&tile,&(rdpq_texparms_t){
        .s={.repeats=REPEAT_INFINITE,.scale_log=wide?-1:0},
        .t={.repeats=REPEAT_INFINITE,.scale_log=wide?0:-1}});
    return true;
}

static void scene_detail_report(void){
    debugf("DL64 scene_detail pages=%u bytes=%u reads=%u errors=%u blended=%u full=%u\n",
           DL_DETAIL_PAGE_COUNT,scene_detail.storage?(unsigned)sizeof(DetailStorage):0,
           scene_detail.reads,scene_detail.errors,scene_detail.blended,scene_detail.full);
}
