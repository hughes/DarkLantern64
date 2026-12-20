/* Fixed-size DFS records for the Meridian detail receivers.
 * The low-resolution receiver stays resident during loading and on failure. */
#include "meridian_pages.h"
#include "mission.h"
#include <string.h>
#ifdef N64
#include <libdragon.h>
#else
/* The host harness supplies the same bytes, including the on-ROM byte order. */
extern size_t dl_pages_test_read(uint32_t offset, void *destination, size_t bytes);
#endif

typedef struct {
    int texture;
    DlVec3 low, high;
} PageSurface;
#include "meridian_page_data.h"

enum { PAGE_COUNT = DL_PAGE_SURFACES * DL_PAGES_PER_SURFACE, DISPLAY_COUNT = 3, TEXTURE_COUNT = 64 };
_Static_assert(sizeof page_surfaces / sizeof page_surfaces[0] == DL_PAGE_SURFACES, "Detail surfaces");
_Static_assert(sizeof page_crc / sizeof page_crc[0] == PAGE_COUNT, "Detail checksums");
_Static_assert(sizeof(DlMeridianPage) == 3072, "Detail DFS record layout");
_Static_assert(DL_PAGE_SLOTS >= DL_PAGE_ACTIVE * DL_PAGES_PER_SURFACE, "Active set exceeds cache");
_Static_assert(DL_PAGE_SLOTS >= 2 * DL_PAGE_ACTIVE * DL_PAGES_PER_SURFACE, "Room for both doorway sets");
_Static_assert(DL_PAGE_SURFACES <= 64 && DL_PAGE_SLOTS <= UINT8_MAX, "Page directory capacity");

/* DMA never shares a cache line with our tags or pins. Each nonempty tag
 * has a matching slot number in the directory. Both use zero for absent. */
static DlMeridianPage *records;
/* Two 3 KiB pages can arrive in a single frame. Build the byte table
 * once from the mission CRC so the hot loop does one lookup per byte
 * instead of two serial nibble lookups. Check the exact on-ROM bytes. */
static uint32_t page_crc_table[256];
static uint32_t page_checksum(const DlMeridianPage *page){
    const uint8_t *p=(const uint8_t *)page;
    uint32_t crc=UINT32_MAX;
    for(unsigned i=0;i<sizeof *page;i+=4){
        crc=(crc>>8)^page_crc_table[(crc^p[i])&255];
        crc=(crc>>8)^page_crc_table[(crc^p[i+1])&255];
        crc=(crc>>8)^page_crc_table[(crc^p[i+2])&255];
        crc=(crc>>8)^page_crc_table[(crc^p[i+3])&255];
    }
    return crc^UINT32_MAX;
}
#ifdef DL_MERIDIAN_HYBRID
static const uint8_t *resident_indices[DL_PAGE_SURFACES];
void dl_pages_materials(const uint8_t tiles[64],const uint8_t indices[][2048]){
    for(unsigned i=0;i<DL_PAGE_SURFACES;++i){
        unsigned tile=tiles[page_surfaces[i].texture];
        resident_indices[i]=tile?indices[tile-1]:NULL;
    }
}
#endif
typedef struct {
    unsigned tag, pins, last_use;
} PageSlot;
typedef struct {
    float priority;
    bool active, failed;
    uint8_t entered, hold;
} Receiver;
static struct {
    PageSlot slots[DL_PAGE_SLOTS];
    Receiver receivers[DL_PAGE_SURFACES];
    uint8_t directory[PAGE_COUNT], texture_map[TEXTURE_COUNT], weight[DL_PAGE_SURFACES];
    unsigned selected[DL_PAGE_ACTIVE], selected_count;
    bool seen[PAGE_COUNT], initialized, collecting, fresh;
    uint64_t group, alternate;
    void *display[DISPLAY_COUNT];
    unsigned pin, clock, loading;
    uint32_t rom;
} cache;
static DlMeridianPageStats stats = {.requested=-1, .ready=-1};

void dl_pages_reset(void) {
    memset(&cache, 0, sizeof cache);
    stats = (DlMeridianPageStats){.requested=-1, .ready=-1};
}

void dl_pages_init(DlMeridianPage storage[DL_PAGE_SLOTS]) {
    for(unsigned i=0;i<256;++i){
        uint8_t byte=i;
        page_crc_table[i]=dl_mission_crc32_update(0,&byte,1);
    }
    records=storage;
    dl_pages_reset();
}

#ifdef DL_MERIDIAN_PROCESSION
void dl_pages_capture_complete(void) {
    /* Capture synchronously drains the RSP and RDP to read the framebuffer.
     * A camera cut can now reuse even the pages from that last view. */
    for(unsigned i=0;i<DL_PAGE_SLOTS;++i)cache.slots[i].pins=0;
}
#endif

const DlMeridianPageStats *dl_pages_stats(void) {
    return &stats;
}

static bool acquire(void *buffer) {
    if (!buffer) return false;
    for (unsigned i=0; i<DISPLAY_COUNT; ++i) {
        if (cache.display[i] && cache.display[i] != buffer) continue;
        cache.display[i] = buffer;
        cache.pin = 1u << i;
        for (unsigned j=0; j<DL_PAGE_SLOTS; ++j)
            cache.slots[j].pins &= ~cache.pin;
        return true;
    }
    return false;
}

static int lookup(int texture) {
    return (unsigned)texture < TEXTURE_COUNT ? (int)cache.texture_map[texture]-1 : -1;
}

void dl_pages_begin(void *display_buffer) {
    if (!cache.initialized) {
        cache.fresh = true;
        for (unsigned i=0; i<DL_PAGE_SURFACES; ++i) {
            int texture = page_surfaces[i].texture;
            if ((unsigned)texture < TEXTURE_COUNT) cache.texture_map[texture] = (uint8_t)(i+1);
        }
        cache.initialized = true;
    }
    stats.requested = stats.ready = -1;
    stats.ready_mask = 0;
    cache.group = cache.alternate = 0;
    cache.collecting = true;
    cache.pin = 0;
    if (!records || !acquire(display_buffer)) ++stats.errors;
    for (unsigned i=0; i<DL_PAGE_SURFACES; ++i) cache.receivers[i].priority = 0;
}

void dl_pages_request(int texture, float priority) {
    int surface = lookup(texture);
    if (cache.collecting && surface >= 0 && priority > cache.receivers[surface].priority)
        cache.receivers[surface].priority = priority;
}

static void clear_focus(void) {
    cache.fresh = true;
    cache.loading = 0;
    for (int i=0; i<DL_PAGE_SURFACES; ++i) {
        Receiver *r = &cache.receivers[i];
        r->entered = r->hold = 0;
        r->active = false;
    }
}

void dl_pages_camera_cut(void) {
    clear_focus();
    /* Release presentation ownership before priming a different view.
     * Framebuffer pins still protect any outstanding GPU reads. */
    memset(cache.weight, 0, sizeof cache.weight);
}

/* Confirm a new panel over three measurements. Allow an incumbent ten
 * weak samples below 60% of the entry threshold. A panel with
 * zero hits leaves immediately. Pre-roll updates do not age this filter. */
void dl_pages_focus(const float scores[64], float limit) {
    for (int i=0; i<DL_PAGE_SURFACES; ++i) {
        Receiver *r = &cache.receivers[i];
        int texture = page_surfaces[i].texture;
        float value = scores[texture];
        if (value >= limit) {
            if (cache.fresh || r->hold || ++r->entered >= 3) r->hold = 11;
        } else {
            r->entered = 0;
            if (value <= 0) r->hold = 0;
            else if (r->hold && value < limit*.60f) --r->hold;
            else if (r->hold) r->hold = 11;
        }
        if (r->hold) dl_pages_request(texture, value);
    }
    cache.fresh = false;
}

bool dl_pages_group_ready(const int preferred[DL_PAGE_ACTIVE]){
    if(cache.fresh)return true;
    uint64_t warm=0;
    bool ready=true;
    for(int i=0;i<DL_PAGE_ACTIVE;++i){
        int surface=lookup(preferred[i]);
        if(surface<0||cache.receivers[surface].failed)return false;
        warm|=UINT64_C(1)<<surface;
        for(int page=0;page<DL_PAGES_PER_SURFACE;++page)
            if(!cache.directory[surface*DL_PAGES_PER_SURFACE+page])ready=false;
    }
    if(!ready)cache.alternate=warm;
    return ready;
}

void dl_pages_group(const int preferred[DL_PAGE_ACTIVE], const int *alternate) {
    clear_focus();
    for (int i=0; i<DL_PAGE_ACTIVE; ++i) {
        int surface = lookup(preferred[i]);
        if (surface < 0) return;
        cache.group |= UINT64_C(1) << surface;
        dl_pages_request(preferred[i], 1);
        if (alternate) {
            int other = lookup(alternate[i]);
            if (other >= 0) cache.alternate |= UINT64_C(1) << other;
        }
    }
}

/* Keep the best four, resolving ties in cooked order. Small changes near a
 * boundary should neither displace an incumbent nor split the two reads
 * between alternate candidates every frame. A receiver out of view drops
 * immediately. Failed records never occupy a place in the active set. */
static unsigned select_surfaces(unsigned active[DL_PAGE_ACTIVE], bool *fallback) {
    unsigned count = 0;
    float scores[DL_PAGE_ACTIVE];
    float highest = 0;
    for (int i=0; i<DL_PAGE_SURFACES; ++i) {
        Receiver *r = &cache.receivers[i];
        float score = r->priority;
        if (r->active) score *= 1.10f;
        if (cache.loading == (unsigned)i+1) score *= 1.05f;
        r->active = false;
        if (score <= 0) continue;
        if (score > highest) {
            highest = score;
            stats.requested = i;
        }
        if (r->failed) {
            *fallback = true;
            continue;
        }
        unsigned rank = 0;
        while (rank<count && scores[rank]>=score) ++rank;
        if (rank == DL_PAGE_ACTIVE) continue;
        if (count < DL_PAGE_ACTIVE) ++count;
        for (unsigned j=count-1; j>rank; --j) {
            scores[j] = scores[j-1];
            active[j] = active[j-1];
        }
        scores[rank] = score;
        active[rank] = i;
    }
    /* Protect every active page before the first eviction, including pages
     * belonging to lower-ranked receivers we haven't visited yet. */
    for (unsigned i=0; i<count; ++i) cache.receivers[active[i]].active = true;
    if (cache.alternate) {
        /* A departing set and its replacement can fill the entire cache.
         * Defer speculative reads rather than blocking the replacement. */
        unsigned needed = 0;
        for (unsigned i=0; i<DL_PAGE_SURFACES; ++i)
            if (cache.receivers[i].active || cache.weight[i] || (cache.alternate & (UINT64_C(1)<<i)))
                ++needed;
        if (needed > DL_PAGE_SLOTS / DL_PAGES_PER_SURFACE) cache.alternate = 0;
        for (unsigned i=0; i<DL_PAGE_SURFACES && cache.alternate; ++i)
            if (cache.alternate & (UINT64_C(1)<<i)) cache.receivers[i].active = true;
    }
    return count;
}

static int victim(void) {
    int slot = -1;
    for (int i=0; i<DL_PAGE_SLOTS; ++i) {
        PageSlot *candidate = &cache.slots[i];
        if (!candidate->tag) return i;
        unsigned surface = (candidate->tag-1)/DL_PAGES_PER_SURFACE;
        Receiver *r = &cache.receivers[surface];
        if (candidate->pins || r->active || cache.weight[surface]) continue;
        if (r->failed) return i;
        if (slot < 0 || cache.clock-candidate->last_use > cache.clock-cache.slots[slot].last_use)
            slot = i;
    }
    return slot;
}

static bool read_page(unsigned index, DlMeridianPage *page) {
    uint32_t offset = index * sizeof *page;
#ifdef N64
    if (!cache.rom) {
        const char *path = "/meridian.pages";
        /* As in stream_rom.c, strip the SDK's KSEG1 mapping for raw PI. */
        uint32_t rom = dfs_rom_addr(path) & UINT32_C(0x1fffffff);
        if (!rom || (rom & 1) || dfs_rom_size(path) != (int)(PAGE_COUNT * sizeof *page))
            return false;
        cache.rom = rom;
    }
    data_cache_hit_invalidate(page, sizeof *page);
    dma_read_raw_async(page, cache.rom+offset, sizeof *page);
    dma_wait();
    size_t count = sizeof *page;
#else
    size_t count = dl_pages_test_read(offset, page, sizeof *page);
#endif
    ++stats.reads;
    stats.bytes += (uint32_t)count;
    if (count != sizeof *page || page_checksum(page) != page_crc[index])
        return false;
#if !defined(N64) && __BYTE_ORDER__ == __ORDER_LITTLE_ENDIAN__
    for (int i=0; i<256; ++i) {
        page->palette[i] = __builtin_bswap16(page->palette[i]);
        page->texel[i] = __builtin_bswap16(page->texel[i]);
    }
#endif
#ifdef DL_MERIDIAN_HYBRID
    const uint8_t *indices=resident_indices[index/DL_PAGES_PER_SURFACE];
    if(!indices)return false;
    dl_detail_map(&page->map,page->palette,page->texel,indices);
#endif
    return true;
}

static bool service(unsigned surface, unsigned rank, unsigned *remaining) {
    Receiver *r = &cache.receivers[surface];
    unsigned available = 0;
    for (unsigned page=0; page<DL_PAGES_PER_SURFACE; ++page) {
        unsigned index = surface*DL_PAGES_PER_SURFACE + page;
        int slot = (int)cache.directory[index]-1;
        if (slot >= 0) {
            ++stats.hits;
        } else {
            ++stats.misses;
            if (!*remaining || r->failed) continue;
#ifdef N64
            /* Let an existing PI transfer finish without stalling the frame. */
            if (*PI_STATUS & 3u) {
                *remaining = 0;
                continue;
            }
#endif
            slot = victim();
            if (slot < 0) {
                *remaining = 0;
                continue;
            }
            PageSlot *target = &cache.slots[slot];
            if (target->tag) {
                cache.directory[target->tag-1] = 0;
                target->tag = 0;
                --stats.resident;
                ++stats.evictions;
            }
            --*remaining;
            if (!read_page(index, &records[slot])) {
                /* Cartridge bytes are immutable. Quarantine this receiver
                 * until reset instead of retrying a bad record every frame. */
                r->failed = true;
                ++stats.errors;
                continue;
            }
            if (cache.seen[index]) ++stats.reloads;
            cache.seen[index] = true;
            ++stats.resident;
            target->tag = index+1;
            cache.directory[index] = (uint8_t)(slot+1);
        }
        cache.slots[slot].last_use = cache.clock-rank;
        ++available;
    }
    return available == DL_PAGES_PER_SURFACE;
}

void dl_pages_update(void) {
    bool fallback = false;
    cache.collecting = false;
    stats.requested = stats.ready = -1;
    stats.ready_mask = 0;
    cache.selected_count = select_surfaces(cache.selected, &fallback);
    cache.loading = 0;
    if (!cache.pin) {
        if (stats.requested >= 0) ++stats.fallback_frames;
        return;
    }
    /* Current surfaces get first use of the read budget. Only an approaching
     * four-panel group can use spare transfers in the background. */
    cache.clock += DL_PAGE_ACTIVE;
    unsigned remaining = DL_PAGE_READS_PER_FRAME;
    for (unsigned rank=0; rank<cache.selected_count; ++rank) {
        unsigned surface = cache.selected[rank];
        if (service(surface, rank, &remaining)) {
            if (stats.ready < 0) stats.ready = (int)surface;
            stats.ready_mask |= UINT64_C(1) << surface;
        } else {
            fallback = true;
            if (!cache.loading && !cache.receivers[surface].failed) cache.loading = surface+1;
        }
    }
    if (cache.group || cache.alternate) {
        /* Both banks stay protected from eviction. Give the requested bank
         * first use of the same two-read budget, then warm the other one. */
        uint64_t warm = 0;
        int first = -1;
        for (unsigned i=0; i<DL_PAGE_SURFACES && cache.alternate; ++i) {
            if (!(cache.alternate & (UINT64_C(1)<<i)) || cache.receivers[i].failed) continue;
            if (service(i, DL_PAGE_ACTIVE, &remaining)) {
                warm |= UINT64_C(1)<<i;
                if (first < 0) first = (int)i;
            }
        }
        if (cache.group && stats.ready_mask != cache.group) {
            stats.ready_mask = warm == cache.alternate ? warm : 0;
            stats.ready = stats.ready_mask ? first : -1;
        }
    }
    if (fallback) ++stats.fallback_frames;
}

void dl_pages_present(bool cut, int retiring_texture) {
    uint64_t target = stats.ready_mask;
    int retiring = lookup(retiring_texture);
    if (!cut && retiring >= 0) target &= ~(UINT64_C(1)<<retiring);

    /* Selection controls reads. Only presentation controls the blend, so
     * losing the last focus ray cannot remove a texture mid-transition. */
    uint64_t shown = 0;
    unsigned count = 0;
    for (int i=0; i<DL_PAGE_SURFACES; ++i) {
        if (!cache.weight[i]) continue;
        if (cut || !cache.pin || cache.receivers[i].failed) cache.weight[i] = 0;
        else if (!(target & (UINT64_C(1)<<i))) --cache.weight[i];
        if (cache.weight[i]) {
            shown |= UINT64_C(1)<<i;
            ++count;
        }
    }

    /* Only four palette banks and geometry workspaces are available.
     * Admit a gate or window as a whole, including the alternate group. */
    if (cache.group) {
        if (!shown) shown = target;
    } else {
        for (unsigned rank=0; rank<cache.selected_count && count<DL_PAGE_ACTIVE; ++rank) {
            uint64_t bit = UINT64_C(1)<<cache.selected[rank];
            if ((target & bit) && !(shown & bit)) {
                shown |= bit;
                ++count;
            }
        }
    }
    stats.ready_mask = shown;
    if (stats.ready >= 0 && !(shown & (UINT64_C(1)<<stats.ready))) stats.ready = -1;
    for (int i=0; i<DL_PAGE_SURFACES; ++i) {
        uint64_t bit = UINT64_C(1)<<i;
        if (!(shown & bit)) continue;
        if (stats.ready < 0) stats.ready = i;
        if (!(target & bit)) continue;
        if (cut) cache.weight[i] = DL_DETAIL_STEPS;
        else if (cache.weight[i] < DL_DETAIL_STEPS) ++cache.weight[i];
    }
}

unsigned dl_pages_weight(int surface) {
    if ((unsigned)surface >= DL_PAGE_SURFACES || !(stats.ready_mask & (UINT64_C(1)<<surface)))
        return 0;
    return cache.weight[surface];
}

int dl_pages_surface(int texture) {
    int surface = lookup(texture);
    return surface >= 0 && (stats.ready_mask & (UINT64_C(1) << surface)) ? surface : -1;
}

const DlMeridianPage *dl_pages_get(int surface, int page) {
    if ((unsigned)surface >= DL_PAGE_SURFACES || !(stats.ready_mask & (UINT64_C(1) << surface)) ||
        (unsigned)page >= DL_PAGES_PER_SURFACE)
        return NULL;
    int slot = (int)cache.directory[surface*DL_PAGES_PER_SURFACE+page]-1;
    if (slot < 0) return NULL;
    cache.slots[slot].pins |= cache.pin;
    return &records[slot];
}
