/* The real page cache and CRC with a regular file in place of the PI bus. */
#include "meridian_pages.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>

static FILE *source;
static unsigned char displays[3];
static bool corrupt, truncate_read;
static const DlVec3 archive = {-4.62f, 1.5f, 1.61f}, west = {-1, 0, 0};
static const DlVec3 gallery = {5.4f, 5.1f, 0}, east = {1, 0, 0};
static const DlVec3 clock_eye = {0, 2, 9}, south = {0, 0, 1};

size_t dl_pages_test_read(uint32_t offset, void *destination, size_t bytes) {
    assert(bytes == sizeof(DlMeridianPage) && offset % bytes == 0);
    assert((uintptr_t)destination % 16 == 0);
    assert(fseek(source, offset, SEEK_SET) == 0);
    size_t count = fread(destination, 1, truncate_read ? bytes-1 : bytes, source);
    if (corrupt) ((uint8_t *)destination)[bytes-1] ^= 1;
    return count;
}

static void pump(DlVec3 eye, DlVec3 forward, int display, int frames) {
    const DlMeridianPageStats *s = dl_pages_stats();
    for (int i=0; i<frames; ++i) {
        unsigned reads = s->reads;
        dl_pages_update(eye, forward, &displays[display]);
        assert(s->reads-reads <= 2 && s->resident <= 20);
    }
}

static void bind_all(int surface) {
    assert(dl_pages_surface(surface) == surface);
    assert(!dl_pages_get(surface, -1) && !dl_pages_get(surface, 16));
    for (int p=0; p<16; ++p) {
        const DlMeridianPage *page = dl_pages_get(surface, p);
        assert(page);
        for (unsigned i=0; i<256; ++i) {
            assert(page->texel[i] < 2048);
            assert(page->palette[i] & 1);
        }
    }
}

static void residency(void) {
    const DlMeridianPageStats *s = dl_pages_stats();
    pump((DlVec3){0, 1.5f, 0}, west, 0, 2);
    pump(archive, east, 0, 2);
    assert(!s->reads && s->requested == -1);
    pump((DlVec3){-2.2f, 1.5f, 0}, west, 0, 8);
    assert(s->requested == 0 && s->ready == -1 && s->resident == 16);
    assert(s->reads == 16 && s->bytes == 16*3072 && s->misses == 72 && s->hits == 56);
    assert(!s->fallback_frames && !dl_pages_get(0, 0));
    pump(archive, west, 0, 1);
    bind_all(0);
    pump((DlVec3){-2.65f, 1.5f, 0}, west, 1, 1); /* Within the exit hysteresis. */
    assert(s->ready == 0);
    pump(archive, east, 1, 1);
    assert(s->ready == -1 && !dl_pages_get(0, 0));
    pump(archive, west, 2, 1);
    bind_all(0);
    assert(s->reads == 16 && !s->reloads);

    /* A rapid turn leaves two framebuffers reading this surface. Returning
     * just one of them must not allow any of the sixteen slots to change. */
    const DlMeridianPage *in_flight = dl_pages_get(0, 0);
    DlMeridianPage saved = *in_flight;
    pump(gallery, east, 1, 8);
    pump(gallery, east, 0, 1);
    assert(!memcmp(in_flight, &saved, sizeof saved));
    assert(s->reads == 20 && !s->evictions && s->fallback_frames == 9);
    assert(s->requested == 1 && s->ready == -1 && !dl_pages_get(1, 0));
    pump(gallery, east, 2, 6);
    bind_all(1);
    assert(dl_pages_surface(0) == -1 && s->evictions == 12 && s->reads == 32);

    /* Four pages survived. A revisit needs twelve reads instead of sixteen. */
    pump(archive, west, 2, 5);
    assert(s->ready == -1);
    pump(archive, west, 2, 1);
    bind_all(0);
    assert(s->reloads == 12 && s->reads == 44 && s->evictions == 24);
    pump(clock_eye, south, 2, 8);
    bind_all(2);
    assert(s->reads == 60 && s->resident == 20 && !s->errors);
}

static void failure(bool short_read) {
    dl_pages_reset();
    const DlMeridianPageStats *s = dl_pages_stats();
    assert(!s->reads && !s->resident && s->ready == -1);
    pump(archive, west, 0, 7);
    assert(s->ready == -1 && s->resident == 14);
    corrupt = !short_read;
    truncate_read = short_read;
    pump(archive, west, 1, 5);
    assert(s->errors == 1 && s->reads == 15 && s->fallback_frames == 12);
    assert(s->ready == -1 && !dl_pages_get(0, 0));
    corrupt = truncate_read = false;
    pump(clock_eye, south, 2, 8);
    bind_all(2);
    pump(archive, west, 0, 1);
    assert(s->errors == 1 && s->ready == -1 && s->reads == 31);
}

int main(int argc, char **argv) {
    assert(argc == 2);
    source = fopen(argv[1], "rb");
    assert(source);
    residency();
    failure(false);
    failure(true);
    assert(fclose(source) == 0);
    return 0;
}
