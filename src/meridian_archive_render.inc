/* Keep each palette alive until its framebuffer returns from display_get.
 * The RSP vertex fence alone cannot protect asynchronous RDP palette reads. */
#include "meridian_palette.h"
_Static_assert((int)CHAMBER_GROUPS==(int)DL_CHAMBER_LAMPS,"Chamber light binding mismatch");
enum { CHAMBER_SLOTS=ARCHIVE_TILES+7 };
static DlChamberPalette chamber_cache[CHAMBER_SLOTS];
static struct {
    void *buffer;
    uint32_t key[CHAMBER_SLOTS];
    uint16_t palette[CHAMBER_SLOTS][256] __attribute__((aligned(16)));
} archive_buffers[GPU_FRAMES];
static unsigned archive_slot,archive_binds,archive_evals;
static uint32_t archive_ticks,archive_key;
#ifdef DL_MERIDIAN_GRADE
#if DL_MERIDIAN_GRADE==2 && (!defined(DL_MERIDIAN_NOCTURNE) || !defined(DL_CAPTURE) || !defined(DL_MERIDIAN_TOUR))
#error Eclipse requires a scripted lighting capture
#endif
#include "meridian_eclipse.h"
static unsigned shadow_strength;
#endif
#ifdef DL_MERIDIAN_COMPARE
static float archive_visibility;
#endif

static void archive_target(const surface_t *display){
    archive_binds=archive_evals=archive_ticks=0;
    archive_key=chamber_key(dl_archive.levels,DL_CHAMBER_LAMPS);
#ifdef DL_MERIDIAN_GRADE
    shadow_strength=dl_eclipse_strength(dl_archive.levels,DL_CHAMBER_LAMPS);
#endif
    for(unsigned i=0;i<GPU_FRAMES;++i){
        if(!archive_buffers[i].buffer||archive_buffers[i].buffer==display->buffer){
            archive_buffers[i].buffer=display->buffer;
            archive_slot=i;
            return;
        }
    }
    assertf(false,"Unexpected chamber framebuffer");
}

/* Piers share a one-lamp transport key. A different fixture can still
 * change their exposure. Keep the raw transport cache independent. */
static inline uint32_t chamber_display_key(uint32_t key){
#ifdef DL_MERIDIAN_GRADE
    _Static_assert(CHAMBER_FULL_KEY<(1u<<28),"No room for exposure bits");
    return key|(shadow_strength<<28);
#else
    return key;
#endif
}

static inline const uint16_t *chamber_display_palette(unsigned slot,unsigned tile,
        const uint8_t *levels,unsigned count,uint32_t key){
    const uint16_t *source=chamber_palette(&chamber_cache[slot],tile,levels,count,key);
#ifdef DL_MERIDIAN_GRADE
    /* Both consumers copy synchronously to framebuffer-owned storage
     * before any upload. Never grade a cached palette in place. */
    if(shadow_strength){
        static uint16_t shaded[256];
        for(unsigned i=0;i<256;++i)
            shaded[i]=dl_eclipse_mix_ci8(source[i],DL_MERIDIAN_GRADE,shadow_strength);
        return shaded;
    }
#endif
    return source;
}

static void chamber_tlut(unsigned tile,unsigned pier_lamp){
    const uint8_t *levels=dl_archive.levels;
    uint32_t key=archive_key;
    unsigned slot=tile,count=DL_CHAMBER_LAMPS;
    if(tile==PIER_SHADE_TILE){
        assertf(pier_lamp>=4&&pier_lamp<12,"Invalid pier lamp");
        slot=pier_lamp==4?tile:ARCHIVE_TILES+pier_lamp-5;
        levels+=pier_lamp;
        count=1;
        key=chamber_key(levels,count);
    }
    uint16_t *palette=archive_buffers[archive_slot].palette[slot];
    uint32_t display_key=chamber_display_key(key);
    if(archive_buffers[archive_slot].key[slot]!=display_key){
        DlProfileMark begin=dl_profile_mark();
        const uint16_t *source=chamber_display_palette(slot,tile,levels,count,key);
        memcpy(palette,source,512);
        data_cache_hit_writeback(palette,512);
        archive_buffers[archive_slot].key[slot]=display_key;
        archive_ticks+=animation_elapsed_ticks(begin);
        ++archive_evals;
    }
    rdpq_tex_upload_tlut(palette,0,256);
    ++archive_binds;
}

static void archive_bind(unsigned tile){
    unsigned width=archive_width[tile];
    surface_t indices=surface_make_linear((void*)archive_indices[tile],FMT_CI8,width,2048/width);
    rdpq_mode_tlut(TLUT_RGBA16);
    chamber_tlut(tile,pier_control[0]);
    rdpq_tex_upload(TILE0,&indices,&(rdpq_texparms_t){.s.repeats=REPEAT_INFINITE,.t.repeats=REPEAT_INFINITE});
}
