/* Fixed-size DFS records for the three opt-in Meridian detail receivers.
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

enum { PAGE_COUNT = DL_PAGE_SURFACES * DL_PAGES_PER_SURFACE, DISPLAY_COUNT = 3 };
_Static_assert(sizeof page_surfaces / sizeof page_surfaces[0] == DL_PAGE_SURFACES, "Detail surfaces");
_Static_assert(sizeof page_crc / sizeof page_crc[0] == PAGE_COUNT, "Detail checksums");
_Static_assert(sizeof(DlMeridianPage) == 3072, "Detail DFS record layout");
_Static_assert(DL_PAGE_SLOTS >= DL_PAGES_PER_SURFACE, "Need room for a complete receiver");

/* DMA never shares a cache line with our tags or pins. Each nonempty tag
 * has a matching slot number in the directory. Both use zero for absent. */
static DlMeridianPage records[DL_PAGE_SLOTS] __attribute__((aligned(16)));
typedef struct {
    unsigned tag, pins, last_use;
} PageSlot;
static struct {
    PageSlot slots[DL_PAGE_SLOTS];
    uint8_t directory[PAGE_COUNT];
    bool seen[PAGE_COUNT], failed[DL_PAGE_SURFACES];
    void *display[DISPLAY_COUNT];
    unsigned pin, clock;
    uint32_t rom;
} cache;
static DlMeridianPageStats stats = {.requested=-1, .ready=-1};

void dl_pages_reset(void) {
    memset(&cache, 0, sizeof cache);
    stats = (DlMeridianPageStats){.requested=-1, .ready=-1};
}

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

static float nearest(float eye, float low, float high) {
    return eye < low ? low-eye : eye > high ? high-eye : 0;
}

/* Distance to the nearest point on the actual wall rectangle. Begin reading
 * at six metres and delay switching back to the coarse mip near the threshold. */
static int select_surface(DlVec3 eye, DlVec3 forward, bool *draw) {
    int choice = -1;
    float best = 6*6;
    for (int i=0; i<DL_PAGE_SURFACES; ++i) {
        const PageSurface *s = &page_surfaces[i];
        float x = nearest(eye.x, s->low.x, s->high.x);
        float y = nearest(eye.y, s->low.y, s->high.y);
        float z = nearest(eye.z, s->low.z, s->high.z);
        float approach = s->low.x == s->high.x ? x*forward.x : z*forward.z;
        float distance = x*x+y*y+z*z;
        if (approach > 0 && x*forward.x+y*forward.y+z*forward.z > 0 && distance < best) {
            choice = i;
            best = distance;
        }
    }
    float limit = stats.ready == choice ? 5.4f : 5.0f;
    *draw = choice >= 0 && best <= limit*limit;
    return choice;
}

static int victim(unsigned surface) {
    int slot = -1;
    for (int i=0; i<DL_PAGE_SLOTS; ++i) {
        PageSlot *candidate = &cache.slots[i];
        if (!candidate->tag) return i;
        if (candidate->pins || (candidate->tag-1)/DL_PAGES_PER_SURFACE == surface) continue;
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
    if (count != sizeof *page ||
        (dl_mission_crc32_update(UINT32_MAX, page, count) ^ UINT32_MAX) != page_crc[index])
        return false;
#if !defined(N64) && __BYTE_ORDER__ == __ORDER_LITTLE_ENDIAN__
    for (int i=0; i<256; ++i) {
        page->palette[i] = __builtin_bswap16(page->palette[i]);
        page->texel[i] = __builtin_bswap16(page->texel[i]);
    }
#endif
    return true;
}

void dl_pages_update(DlVec3 eye, DlVec3 forward, void *display_buffer) {
    bool draw;
    int surface = select_surface(eye, forward, &draw);
    stats.requested = surface;
    stats.ready = -1;
    if (!acquire(display_buffer)) {
        ++stats.errors;
        if (draw) ++stats.fallback_frames;
        return;
    }
    if (surface < 0) return;
    unsigned remaining = DL_PAGE_READS_PER_FRAME;
    unsigned available = 0;
    for (unsigned page=0; page<DL_PAGES_PER_SURFACE; ++page) {
        unsigned index = surface*DL_PAGES_PER_SURFACE + page;
        int slot = (int)cache.directory[index]-1;
        if (slot >= 0) {
            ++stats.hits;
        } else {
            ++stats.misses;
            if (!remaining || cache.failed[surface]) continue;
#ifdef N64
            /* Let an existing PI transfer finish without stalling the frame. */
            if (*PI_STATUS & 3u) continue;
#endif
            slot = victim(surface);
            if (slot < 0) continue;
            PageSlot *target = &cache.slots[slot];
            if (target->tag) {
                cache.directory[target->tag-1] = 0;
                target->tag = 0;
                --stats.resident;
                ++stats.evictions;
            }
            --remaining;
            if (!read_page(index, &records[slot])) {
                /* Cartridge bytes are immutable. Quarantine this receiver
                 * until reset instead of retrying a bad record every frame. */
                cache.failed[surface] = true;
                ++stats.errors;
                continue;
            }
            if (cache.seen[index]) ++stats.reloads;
            cache.seen[index] = true;
            ++stats.resident;
            target->tag = index+1;
            cache.directory[index] = (uint8_t)(slot+1);
        }
        cache.slots[slot].last_use = ++cache.clock;
        ++available;
    }
    if (draw) {
        if (available == DL_PAGES_PER_SURFACE) stats.ready = surface;
        else ++stats.fallback_frames;
    }
}

int dl_pages_surface(int texture) {
    return stats.ready >= 0 && page_surfaces[stats.ready].texture == texture ? stats.ready : -1;
}

const DlMeridianPage *dl_pages_get(int surface, int page) {
    if (surface < 0 || surface != stats.ready || page < 0 || page >= DL_PAGES_PER_SURFACE)
        return NULL;
    int slot = (int)cache.directory[surface*DL_PAGES_PER_SURFACE+page]-1;
    if (slot < 0) return NULL;
    cache.slots[slot].pins |= cache.pin;
    return &records[slot];
}
