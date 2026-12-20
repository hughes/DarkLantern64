#include "meridian_dust.h"
#include <math.h>
#include <stdio.h>
#include <string.h>

#define CHECK(c) do { if (!(c)) { fprintf(stderr, "%s:%d: %s\n", __FILE__, __LINE__, #c); return 1; } } while (0)

/* Independently intersect the line back to the source with the Blender
 * shadow flag. Bright motes must project into an actual opening. */
static int slot_at(DlVec3 p) {
    static const float slots[][2] = {
        {-1.74f,-1.55f}, {-1.33f,-1.14f}, {-.76f,-.44f}, {-.21f,-.085f},
        {.15f,.20f}, {.44f,.73f}, {.9f,1.02f}, {1.40f,1.58f}
    };
    float t = (29.0f-9.72f)/(p.z+29.0f);
    float x = 7.3f + t*(p.x-7.3f);
    float y = 20.85f + t*(p.y-20.85f);
    float v = y-7.59f-.255f*x;
    for (int i = 0; i < 8; ++i)
        if (v >= slots[i][0] && v <= slots[i][1]) return i;
    return -1;
}

int main(void) {
    DlMeridianMote prev[DL_MERIDIAN_MOTES], now[DL_MERIDIAN_MOTES];
    DlMeridianMote drawn[DL_MERIDIAN_MOTES];
    DlMotePath paths[DL_MERIDIAN_MOTES];
    dl_meridian_mote_paths(paths);
    float peak[DL_MERIDIAN_MOTES] = {0};
    bool dark[DL_MERIDIAN_MOTES] = {false};
    unsigned used = 0;
    dl_meridian_motes(0, prev);
    /* Include a time wrap and check velocity and brightness at every frame. */
    for (int frame = 1; frame <= 257*30; ++frame) {
        dl_meridian_motes(frame/30.0f, now);
        dl_meridian_draw_motes(frame/30.0f, paths, drawn);
        for (int i = 0; i < DL_MERIDIAN_MOTES; ++i) {
            DlVec3 p = now[i].position, q = prev[i].position;
            CHECK(now[i].intensity == drawn[i].intensity);
            if (drawn[i].intensity >= DL_MOTE_CUTOFF) {
                DlVec3 d = drawn[i].position;
                CHECK(p.x == d.x && p.y == d.y && p.z == d.z);
            }
            float t = (29.0f-9.18f)/(p.z+29.0f);
            float x = 7.3f + t*(p.x-7.3f), y = 13.57f + t*(p.y-20.85f);
            CHECK(x*x + y*y < 1.8f*1.8f);
            CHECK(p.y > .14f && p.z > -9.18f && p.z < 4.0f);
            float dx = p.x-q.x, dy = p.y-q.y, dz = p.z-q.z;
            CHECK(dx*dx + dy*dy + dz*dz < .013f*.013f);
            float intensity = now[i].intensity;
            CHECK(intensity >= 0 && intensity <= 1);
            CHECK(fabsf(intensity-prev[i].intensity) < .18f);
            if (intensity > .3f) {
                int slot = slot_at(p);
                CHECK(slot >= 0);
                used |= 1u << slot;
            }
            if (intensity == 0) dark[i] = true;
            if (intensity > peak[i]) peak[i] = intensity;
        }
        memcpy(prev, now, sizeof prev);
    }
    CHECK(used == 0xff);
    int glints = 0;
    for (int i = 0; i < DL_MERIDIAN_MOTES; ++i) {
        CHECK(dark[i] && peak[i] > .2f);
        if (peak[i] > .85f) ++glints;
    }
    CHECK(glints >= 4 && glints <= DL_MERIDIAN_MOTES/3);
    /* Rewind from an unrelated sample, without carrying simulation state. */
    dl_meridian_motes(8.125f, prev);
    dl_meridian_motes(123.0f, now);
    dl_meridian_motes(8.125f, now);
    for (int i = 0; i < DL_MERIDIAN_MOTES; ++i) {
        DlVec3 p = now[i].position, q = prev[i].position;
        CHECK(p.x == q.x && p.y == q.y && p.z == q.z);
        CHECK(now[i].intensity == prev[i].intensity);
    }
    puts("Meridian dust passed for all eight shafts, continuous drift, glints and rewind");
    return 0;
}
