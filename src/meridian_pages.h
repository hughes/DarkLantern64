#ifndef DL_MERIDIAN_PAGES_H
#define DL_MERIDIAN_PAGES_H

#include "game.h"

enum {
    DL_PAGE_SURFACES = 3, DL_PAGES_PER_SURFACE = 16,
    DL_PAGE_SLOTS = 20, DL_PAGE_READS_PER_FRAME = 2
};

/* One packed, big-endian DFS record. All three arrays are DMA-aligned.
 * texel maps a palette entry back to the resident receiver's CI8 texel
 * (row * original width + column), including the portrait clock. */
typedef struct {
    uint8_t indices[2048];
    uint16_t palette[256];
    uint16_t texel[256];
} DlMeridianPage;

typedef struct {
    uint32_t reads, bytes, hits, misses, evictions, fallback_frames, errors, resident, reloads;
    int requested, ready; /* Zero-based surface, or -1. A preload may be requested but not drawn. */
} DlMeridianPageStats;

/* Once after display_get, before any page binds. Pass display->buffer.
 * A frame can select at most one complete 4 by 4 detail surface. */
void dl_pages_update(DlVec3 eye, DlVec3 forward, void *display_buffer);
int dl_pages_surface(int texture); /* -1 keeps the resident low-resolution material. */

/* Top-down row-major. Local ST endpoints (1,1) to (62,30). The 32x64
 * clock receiver swaps S and T axes within each page. Each returned
 * pointer stays pinned until this same framebuffer is acquired again. */
const DlMeridianPage *dl_pages_get(int surface, int page);
const DlMeridianPageStats *dl_pages_stats(void);
void dl_pages_reset(void); /* Only after draining outstanding RDP work. */

#endif
