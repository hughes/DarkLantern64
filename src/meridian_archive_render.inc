/* Keep each palette alive until its framebuffer returns from display_get.
 * The RSP vertex fence alone cannot protect asynchronous RDP palette reads. */
#include "meridian_palette.h"
#include "meridian_sparse.h"
#include "meridian_preload.h"

static const void *archive_edits;
static unsigned edit_states[3],edit_count;
static void chamber_edit_states(const uint8_t levels[DL_CHAMBER_LAMPS]){
    edit_count=0;
    if(!archive_edits)return;
    unsigned lamps[2],n=0;
    for(unsigned i=0;i<DL_CHAMBER_LAMPS;++i){
        if(levels[i]==4)continue;
        if(n==2)return;
        lamps[n]=i;
        edit_states[n++]=4*i+levels[i];
    }
    if(n==2){
        unsigned a=lamps[0],b=lamps[1];
        unsigned pair=a*(2*DL_CHAMBER_LAMPS-1-a)/2+b-a-1;
        edit_states[n++]=4*DL_CHAMBER_LAMPS+16*pair+4*levels[a]+levels[b];
    }
    edit_count=n;
}
_Static_assert((int)CHAMBER_GROUPS==(int)DL_CHAMBER_LAMPS,"Chamber light binding mismatch");
enum { CHAMBER_SLOTS=ARCHIVE_TILES+7 };
static DlChamberPalette chamber_cache[CHAMBER_SLOTS];
static struct {
    void *buffer;
    uint32_t key[CHAMBER_SLOTS];
#ifdef DL_MERIDIAN_HYBRID
    uint8_t pins[CHAMBER_SLOTS];
    bool used;
#endif
    uint16_t palette[CHAMBER_SLOTS][256] __attribute__((aligned(16)));
} archive_buffers[GPU_FRAMES];
static unsigned archive_slot,archive_binds,archive_evals;
static uint32_t archive_ticks,archive_key;
static int archive_uniform_step;
#ifdef DL_MERIDIAN_HYBRID
#include "meridian_texture_commands.h"
static DlPaletteCommand *palette_commands;
static unsigned palette_count;
#endif
#if CHAMBER_COOKED_GRADE != DL_MERIDIAN_GRADE
#error CI8 palette grade and renderer grade disagree
#endif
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
#ifdef DL_MERIDIAN_HYBRID
    /* display_get has retired the RDP reads from this slot. */
    palette_count=0;
#endif
    archive_key=chamber_key(dl_archive.levels,DL_CHAMBER_LAMPS);
    unsigned step=dl_archive.levels[0];
    archive_uniform_step=archive_key==1+step*((CHAMBER_FULL_KEY-1)/4)?(int)step:-1;
    chamber_edit_states(dl_archive.levels);
#ifdef DL_MERIDIAN_GRADE
    shadow_strength=dl_eclipse_strength(dl_archive.levels,DL_CHAMBER_LAMPS);
#endif
    for(unsigned i=0;i<GPU_FRAMES;++i){
        if(!archive_buffers[i].buffer||archive_buffers[i].buffer==display->buffer){
            archive_buffers[i].buffer=display->buffer;
            archive_slot=i;
#ifdef DL_MERIDIAN_HYBRID
            /* A row may be shared by several outstanding displays. */
            if(archive_buffers[i].used){
                for(unsigned row=0;row<GPU_FRAMES;++row)
                    for(unsigned slot=0;slot<CHAMBER_SLOTS;++slot)
                        archive_buffers[row].pins[slot]&=~(1u<<i);
                archive_buffers[i].used=false;
            }
#endif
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

/* Uniform rows are already graded and DMA-aligned in the ROM image.
 * Piers are different: their own lamp can be off while the room stays lit. */
static inline const uint16_t *chamber_fixed(unsigned tile){
    if(archive_uniform_step==4)return archive_full[tile];
    if(archive_uniform_step<0||tile==PIER_SHADE_TILE)return NULL;
    return archive_uniform_step==0?archive_dark[tile]:archive_uniform[3*tile+archive_uniform_step-1];
}

static inline const uint16_t *chamber_display_palette(unsigned slot,unsigned tile,
        const uint8_t *levels,unsigned count,uint32_t key){
    const uint16_t *fixed=chamber_fixed(tile);
    if(fixed)return fixed;
    if(edit_count&&tile!=PIER_SHADE_TILE){
        DlChamberPalette *cache=&chamber_cache[slot];
        if(cache->solo_key!=key){
            if(!dl_sparse_apply(archive_edits,tile,edit_states,edit_count,cache->solo))
                return archive_full[tile];
            cache->solo_key=key;
        }
        return cache->solo;
    }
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

/* The chamber owns 44 permanent receivers and a fixed array of DMA
 * slots. Record the index transfer at its real address, once. The RDP
 * reads the current contents when the block runs, after page pinning. */
static rspq_block_t *chamber_upload[ARCHIVE_TILES+DL_PAGE_SLOTS];
#ifdef DL_MERIDIAN_HYBRID
static rspq_block_t *chamber_original[ARCHIVE_TILES+DL_PAGE_SLOTS];
static DlMeridianPage *upload_pages;
#endif

static void chamber_upload_prepare(DlMeridianPage *pages){
    if(chamber_upload[0])return;
#ifdef DL_MERIDIAN_HYBRID
    palette_commands=memalign(16,GPU_FRAMES*DL_PALETTE_COMMANDS*sizeof *palette_commands);
#endif
    /* Leave the optional sparse lamp-edit cache out at 480i to fit 8 MiB.
     * Fixed palettes and the full lighting evaluation remain available. */
#if !DL_DISPLAY_INTERLACED
    archive_edits=chamber_preload("/meridian.sparse",DL_SPARSE_BYTES,DL_SPARSE_CRC32);
#endif
    debugf("DL64 chamber_edits bytes=%lu\n",archive_edits?(unsigned long)DL_SPARSE_BYTES:0ul);
    const rdpq_texparms_t repeat={.s.repeats=REPEAT_INFINITE,.t.repeats=REPEAT_INFINITE};
    for(unsigned i=0;i<ARCHIVE_TILES+DL_PAGE_SLOTS;++i){
        bool resident=i<ARCHIVE_TILES;
        unsigned width=resident?archive_width[i]:64;
        const void *data=resident?archive_indices[i]:pages[i-ARCHIVE_TILES].indices;
        surface_t indices=surface_make_linear((void*)data,FMT_CI8,width,2048/width);
        rspq_block_begin();
#ifdef DL_MERIDIAN_HYBRID
        /* The palette address changes, but every chamber TLUT starts at
         * the upper half of TMEM and uses the full 256 entries. Record
         * the same tile and load as rdpq_tex_upload_tlut in the block. */
        rdpq_set_tile(RDPQ_TILE_INTERNAL,FMT_I4,0x800,256,NULL);
        rdpq_load_tlut_raw(RDPQ_TILE_INTERNAL,0,256);
#endif
        rdpq_tex_upload(TILE0,&indices,resident?&repeat:NULL);
        chamber_upload[i]=rspq_block_end();
#ifdef DL_MERIDIAN_HYBRID
        /* The original TLUT and index addresses are both fixed. A page
         * slot can change owner only after the last queued read completes. */
        upload_pages=pages;
        const uint16_t *original=resident?archive_full[i]:pages[i-ARCHIVE_TILES].palette;
        rspq_block_begin();
        rdpq_tex_upload_tlut((void*)original,0,256);
        rdpq_tex_upload(TILE0,&indices,resident?&repeat:NULL);
        chamber_original[i]=rspq_block_end();
#endif
    }
}

static inline void chamber_upload_ci8(unsigned index,const uint16_t *colors){
#ifdef DL_MERIDIAN_HYBRID
    const uint16_t *original=index<ARCHIVE_TILES?archive_full[index]:upload_pages[index-ARCHIVE_TILES].palette;
    if(colors==original){
        rspq_block_run(chamber_original[index]);
        return;
    }
    /* The following block still owns tile setup, load sync and transfer. */
    if(palette_commands&&palette_count<DL_PALETTE_COMMANDS){
        DlPaletteCommand *p=palette_commands+archive_slot*DL_PALETTE_COMMANDS+palette_count++;
        dl_palette_command(p,PhysicalAddr(colors));
        data_cache_hit_writeback(p,sizeof *p);
        rdpq_exec(p,sizeof *p);
    }else rdpq_set_texture_image_raw(0,PhysicalAddr(colors),FMT_RGBA16,256,1);
#else
    rdpq_tex_upload_tlut((void*)colors,0,256);
#endif
    rspq_block_run(chamber_upload[index]);
}

static const uint16_t *chamber_colors(unsigned tile,unsigned pier_lamp){
    ++archive_binds;
    const uint16_t *fixed=chamber_fixed(tile);
    if(fixed)return fixed;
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
    uint32_t display_key=chamber_display_key(key);
#ifdef DL_MERIDIAN_HYBRID
    archive_buffers[archive_slot].used=true;
    unsigned row=GPU_FRAMES;
    for(unsigned i=0;i<GPU_FRAMES;++i){
        if(archive_buffers[i].key[slot]==display_key){
            archive_buffers[i].pins[slot]|=1u<<archive_slot;
            return archive_buffers[i].palette[slot];
        }
        if(!archive_buffers[i].pins[slot])row=i;
    }
    assertf(row<GPU_FRAMES,"Missing free palette slot");
    uint16_t *palette=archive_buffers[row].palette[slot];
    DlProfileMark begin=dl_profile_mark();
    if(edit_count&&tile!=PIER_SHADE_TILE){
        /* Apply sparse edits directly to the final DMA address. An empty
         * edit leaves its previous contents and matching key intact. */
        if(!dl_sparse_apply(archive_edits,tile,edit_states,edit_count,palette)){
            archive_ticks+=animation_elapsed_ticks(begin);
            return archive_full[tile];
        }
    }else{
        const uint16_t *source=chamber_display_palette(slot,tile,levels,count,key);
        if(source==archive_full[tile]||source==archive_dark[tile])return source;
        memcpy(palette,source,512);
    }
    data_cache_hit_writeback(palette,512);
    archive_buffers[row].key[slot]=display_key;
    archive_buffers[row].pins[slot]=1u<<archive_slot;
    archive_ticks+=animation_elapsed_ticks(begin);
    ++archive_evals;
#else
    uint16_t *palette=archive_buffers[archive_slot].palette[slot];
    if(archive_buffers[archive_slot].key[slot]!=display_key){
        DlProfileMark begin=dl_profile_mark();
        const uint16_t *source=chamber_display_palette(slot,tile,levels,count,key);
        memcpy(palette,source,512);
        data_cache_hit_writeback(palette,512);
        archive_buffers[archive_slot].key[slot]=display_key;
        archive_ticks+=animation_elapsed_ticks(begin);
        ++archive_evals;
    }
#endif
    return palette;
}

static void chamber_tlut(unsigned tile,unsigned pier_lamp){
    rdpq_tex_upload_tlut((void*)chamber_colors(tile,pier_lamp),0,256);
}

static void archive_bind(unsigned tile){
    rdpq_mode_tlut(TLUT_RGBA16);
    chamber_upload_ci8(tile,chamber_colors(tile,pier_control[0]));
}
