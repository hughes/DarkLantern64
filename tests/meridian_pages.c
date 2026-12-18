/* The real page cache and CRC with a regular file in place of the PI bus. */
#include "meridian_pages.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>

static FILE *source;
static unsigned char displays[3];
static int bad_page = -1;
static bool truncate_read;
static const DlMeridianPageStats *s;

static uint64_t bit(unsigned surface) {
    return UINT64_C(1) << surface;
}

size_t dl_pages_test_read(uint32_t offset, void *destination, size_t bytes) {
    assert(bytes == sizeof(DlMeridianPage) && offset % bytes == 0);
    assert((uintptr_t)destination % 16 == 0);
    assert(fseek(source, offset, SEEK_SET) == 0);
    bool bad = (int)(offset/bytes) == bad_page;
    size_t count = fread(destination, 1, bad && truncate_read ? bytes-1 : bytes, source);
    if (bad && !truncate_read) ((uint8_t *)destination)[bytes-1] ^= 1;
    return count;
}

static void advance(int frames) {
    for (int i=0; i<frames; ++i) {
        unsigned reads = s->reads;
        dl_pages_update();
        assert(s->reads-reads <= 2 && s->resident <= DL_PAGE_SLOTS);
    }
}

/* The test cook assigns texture IDs in surface order. */
static void request_range(int display, int first, int count) {
    dl_pages_begin(&displays[display]);
    assert(s->ready == -1 && !s->ready_mask);
    for (int i=0; i<count; ++i) dl_pages_request(first+i, 10-i);
}

static void bind_all(uint64_t mask) {
    assert(s->ready_mask == mask);
    assert(!dl_pages_get(-1, 0) && !dl_pages_get(64, 0) && dl_pages_surface(64) == -1);
    for (int i=0; i<DL_PAGE_SURFACES; ++i) {
        if (!(mask & bit(i))) {
            assert(dl_pages_surface(i) == -1 && !dl_pages_get(i, 0));
            continue;
        }
        assert(dl_pages_surface(i) == i);
        assert(!dl_pages_get(i, -1) && !dl_pages_get(i, 16));
        for (int p=0; p<16; ++p) {
            const DlMeridianPage *page = dl_pages_get(i, p);
            assert(page);
            for (unsigned c=0; c<256; ++c) {
                assert(page->texel[c] < 2048);
                assert(page->palette[c] & 1);
            }
        }
    }
}

static void priorities(void) {
    dl_pages_begin(&displays[0]);
    dl_pages_request(-1, 100);
    dl_pages_request(63, 100);
    dl_pages_request(5, 0);
    dl_pages_request(6, -1);
    advance(1);
    assert(s->requested == -1 && !s->reads && !s->fallback_frames);

    /* A duplicate, lower-priority instance cannot demote the main one.
     * Small camera changes should not interrupt the first load or churn
     * the fourth candidate. Pre-roll reuses the same request batch. */
    for (int f=0; f<8; ++f) {
        dl_pages_begin(&displays[f%3]);
        for (int i=0; i<44; ++i) dl_pages_request(i, 1);
        dl_pages_request(43, 100);
        dl_pages_request(43, 2);
        dl_pages_request(2, f ? 103 : 99);
        dl_pages_request(16, 40);
        dl_pages_request(22, 20);
        dl_pages_request(7, f ? 21 : 19);
        advance(1);
        assert(s->requested == 43);
        if (f<7) assert(s->ready == -1 && !dl_pages_get(43, 0));
    }
    assert(s->ready_mask == bit(43) && s->reads == 16);
    advance(24);
    uint64_t chosen = bit(43)|bit(2)|bit(16)|bit(22);
    assert(s->ready == 2 && s->ready_mask == chosen && s->fallback_frames == 31);
    assert(s->reads == 64 && s->bytes == 64*3072 && s->hits+s->misses == 32*64);
    advance(60);
    bind_all(chosen);
    assert(s->reads == 64 && !s->evictions && !s->reloads);
}

static void pins(void) {
    dl_pages_reset();
    request_range(0, 0, 4);
    advance(32);
    bind_all(15);
    request_range(1, 0, 4);
    advance(1);
    bind_all(15);
    const DlMeridianPage *in_flight = dl_pages_get(3, 0);
    DlMeridianPage saved = *in_flight;
    request_range(2, 4, 4);
    advance(32);
    bind_all(15u << 4);
    assert(s->resident == 128 && s->reads == 128);

    /* Releasing only display 0 cannot free its pages, still in use by 1.
     * The other 64 pages are pinned by display 2, even on a cut. */
    dl_pages_camera_cut();
    request_range(0, 8, 4);
    advance(8);
    assert(!s->ready_mask && !s->evictions && s->reads == 128);
    assert(!memcmp(in_flight, &saved, sizeof saved));
    request_range(1, 8, 4);
    advance(32);
    bind_all(15u << 8);
    assert(s->evictions == 64 && s->reads == 192);
    request_range(2, 4, 4);
    advance(1);
    bind_all(15u << 4);
    assert(s->reads == 192 && !s->errors);
}

static void transitions(void) {
    dl_pages_reset();
    request_range(0, 0, 4);
    advance(32);
    request_range(0, 4, 4);
    advance(32);
    /* The oldest pages are now needed at lower priority. The new top
     * candidates must evict 0 and 1 instead of disturbing 2 and 3. */
    request_range(0, 8, 2);
    dl_pages_request(3, 3);
    dl_pages_request(2, 2);
    advance(1);
    assert(s->ready == 3 && s->ready_mask == (bit(2)|bit(3)));
    advance(15);
    bind_all(bit(2)|bit(3)|bit(8)|bit(9));
    assert(s->reads == 160 && s->evictions == 32 && !s->reloads);
    request_range(0, 2, 4);
    advance(1);
    bind_all(15u << 2);
    assert(s->reads == 160);
    request_range(0, 0, 4);
    advance(16);
    bind_all(15);
    assert(s->reloads == 32 && !s->errors);
}

static void focus_sample(float second, int updates, uint64_t expected) {
    float score[64] = {20, second};
    dl_pages_begin(&displays[0]);
    dl_pages_focus(score, 10);
    advance(updates);
    bind_all(expected);
}

static void threshold_noise(void) {
    dl_pages_reset();
    focus_sample(11, 16, 3);
    for (int i=0; i<3; ++i) focus_sample(7, 1, 3);
    for (int i=0; i<6; ++i) focus_sample(9.5f, 1, 3);
    focus_sample(0, 1, 1);
    /* Repeating update on one measurement cannot confirm a new entrant. */
    focus_sample(11, 8, 1);
    focus_sample(11, 1, 1);
    focus_sample(8, 1, 1);
    focus_sample(11, 1, 1);
    focus_sample(11, 1, 1);
    focus_sample(11, 1, 3);
    for (int i=0; i<10; ++i) focus_sample(5, 1, 3);
    focus_sample(5, 1, 1);
    dl_pages_camera_cut();
    focus_sample(11, 1, 3);
    assert(s->reads == 32);
}

static void approach_quartet(void) {
    const int window[]={4,5,6,7};
    dl_pages_reset();
    focus_sample(11,16,3);
    for(int frame=0;frame<33;++frame){
        dl_pages_begin(&displays[frame%3]);
        if(dl_pages_group_ready(window)){
            assert(frame==32);
            dl_pages_group(window,NULL);
        }else{
            assert(frame<32);
            dl_pages_request(0,20);
            dl_pages_request(1,11);
        }
        advance(1);
        bind_all(frame<32?3:UINT64_C(0xf0));
    }
    assert(s->reads==96&&!s->errors);
}

static void corrupt_alternate(void) {
    const int gate[] = {0,1,2,3}, window[] = {4,5,6,7};
    dl_pages_reset();
    dl_pages_begin(&displays[0]);
    dl_pages_group(gate, NULL);
    advance(31);
    bind_all(0);
    advance(1);
    bind_all(15);
    bad_page = 127;
    dl_pages_begin(&displays[1]);
    dl_pages_group(gate, window);
    advance(32);
    bind_all(15);
    dl_pages_begin(&displays[2]);
    dl_pages_group(window, gate);
    advance(8);
    bind_all(15);
    assert(s->errors == 1 && s->reads == 128);
    bad_page = -1;
}

static void failure(bool short_read) {
    dl_pages_reset();
    request_range(0, 0, 5);
    advance(7);
    assert(s->ready == -1 && s->resident == 14);
    bad_page = 14;
    truncate_read = short_read;
    advance(1);
    assert(s->errors == 1 && !s->ready_mask && !dl_pages_get(0, 0));
    /* The fifth request replaces the quarantined receiver. No retries. */
    advance(48);
    bind_all(15u << 1);
    assert(s->ready == 1 && s->errors == 1 && s->reads == 79);
    bad_page = -1;
    request_range(0, 0, 1);
    advance(8);
    assert(!s->ready_mask && s->reads == 79 && s->fallback_frames == 64);
}

static void full_package(void) {
    dl_pages_reset();
    for (int first=0; first<44; first+=4) {
        request_range(0, first, 4);
        advance(32);
        bind_all(UINT64_C(15) << first);
    }
    assert(s->reads == 704 && s->evictions == 576 && !s->reloads && !s->errors);
}

int main(int argc, char **argv) {
    static _Alignas(16) DlMeridianPage storage[DL_PAGE_SLOTS];
    dl_pages_init(storage);
    assert(argc == 2);
    source = fopen(argv[1], "rb");
    assert(source);
    s = dl_pages_stats();
    priorities();
    pins();
    transitions();
    threshold_noise();
    approach_quartet();
    corrupt_alternate();
    failure(false);
    failure(true);
    full_package();
    assert(fclose(source) == 0);
    return 0;
}
