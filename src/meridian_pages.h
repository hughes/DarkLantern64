#ifndef DL_MERIDIAN_PAGES_H
#define DL_MERIDIAN_PAGES_H

#include "game.h"
#ifdef DL_MERIDIAN_HYBRID
#include "meridian_detail_palette.h"
#endif

enum {
    DL_PAGE_SURFACES = 44, DL_PAGES_PER_SURFACE = 16,
    DL_PAGE_ACTIVE = 4, DL_PAGE_SLOTS = 128, DL_PAGE_READS_PER_FRAME = 2,
    DL_DETAIL_STEPS = 12
};

/* One packed, big-endian DFS record. All three arrays are DMA-aligned.
 * texel maps a palette entry back to the resident receiver's CI8 texel
 * (row * original width + column), including the portrait clock. */
typedef struct {
    uint8_t indices[2048];
    uint16_t palette[256];
    union {
        uint16_t texel[256];
#ifdef DL_MERIDIAN_HYBRID
        DlDetailMap map;
#endif
    };
} DlMeridianPage;

#ifdef DL_MERIDIAN_HYBRID
/* Resolve the read-only archive index table before the first page load. */
void dl_pages_materials(const uint8_t tiles[64],const uint8_t indices[][2048]);
#endif

typedef struct {
    uint32_t reads, bytes, hits, misses, evictions, fallback_frames, errors, resident, reloads;
    int requested, ready; /* Highest priority request and first complete surface, or -1. */
    uint64_t ready_mask; /* Complete targets after update, draw set after present. */
} DlMeridianPageStats;

/* Begin once with display->buffer, request visible receivers, then update
 * before binding. Repeated requests keep the highest positive priority.
 * Up to four complete 4 by 4 sets can be drawn in the same frame. For
 * capture pre-roll only, repeat update before drawing to advance the
 * same request set by one more frame of reads. */
void dl_pages_begin(void *display_buffer);
void dl_pages_request(int texture, float priority);
void dl_pages_camera_cut(void); /* Clear view history, preserving resident pages and pins. */
void dl_pages_focus(const float scores[64], float limit);
/* Publish a complete quartet. When provided, stream the alternate with
 * unused reads and keep it visible until the preferred quartet is ready. */
void dl_pages_group(const int preferred[DL_PAGE_ACTIVE], const int *alternate);
/* Keep drawing ordinary panels until a newly prominent group is complete. */
bool dl_pages_group_ready(const int preferred[DL_PAGE_ACTIVE]);
void dl_pages_update(void);
/* Advance once per view after the last update. Departing surfaces stay
 * drawable until their fade completes. Pass -1 or the texture of a shared
 * receiver whose old instance must fade out before it can be reassigned. */
void dl_pages_present(bool cut, int retiring_texture);
unsigned dl_pages_weight(int surface); /* 0 for resident only, up to DL_DETAIL_STEPS. */
int dl_pages_surface(int texture); /* -1 keeps the resident low-resolution material. */

/* Top-down row-major. Local ST endpoints (1,1) to (62,30). The 32x64
 * portrait receivers swap S and T axes within each page. Each returned
 * pointer stays pinned until this same framebuffer is acquired again. */
const DlMeridianPage *dl_pages_get(int surface, int page);
const DlMeridianPageStats *dl_pages_stats(void);
/* Permanent, 16-byte-aligned storage supplied after the Expansion Pak check. */
void dl_pages_init(DlMeridianPage storage[DL_PAGE_SLOTS]);
void dl_pages_reset(void); /* Only after draining outstanding RDP work. */
#ifdef DL_MERIDIAN_PROCESSION
void dl_pages_capture_complete(void); /* Only after synchronous readback. */
#endif

#endif
