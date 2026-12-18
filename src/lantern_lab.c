/* Compiled only into the resident Lantern Lab ROM. */
#include "lantern_lab.h"
#include <math.h>
#include <string.h>

enum { VERTEX, CI4, CI8 };
typedef struct { unsigned mode, warm, cool; } LabSetting;
#include "lantern_data.h"

static const char *const modes[] = {"Vertex", "CI4", "CI8"};
static LabSetting setting;
static DlLevel room;
static DlLight lamps[2];
static float full[2];
static bool changed, wall_stale;
static unsigned binds, evaluations, index_bytes, palette_bytes, vertex_bytes;
static uint32_t evaluation_ticks;

/* The RDP can read palette data after the RSP has finished submitting
 * commands. Reuse a slot only when display_get returns its framebuffer.
 * The previous detach_show has completed by then. */
typedef struct {
    uint16_t tlut[256] __attribute__((aligned(16)));
    void *display;
    LabSetting key;
} PaletteSlot;
static PaletteSlot slots[3], *slot;

const DlLevel *dl_lab_start(const DlLevel *source) {
    assertf(source->light_count == 2 && source->texture_count == 1 &&
            source->textures[0].width == 64 && source->textures[0].height == 32,
            "Expected the two-lamp wall fixture");
    room = *source;
    memcpy(lamps, source->lights, sizeof lamps);
    room.lights = lamps;
    for (int i = 0; i < 2; ++i) full[i] = lamps[i].intensity;
    setting = (LabSetting){CI8, 4, 4};
    changed = wall_stale = false;
    binds = evaluations = index_bytes = palette_bytes = evaluation_ticks = vertex_bytes = 0;
    return &room;
}

static bool same(LabSetting a, LabSetting b) {
    return a.mode == b.mode && a.warm == b.warm && a.cool == b.cool;
}

static void select_setting(LabSetting next) {
    if (same(setting, next)) return;
    /* Keep the game's direct visibility probes and the surrounding geometry
     * on exactly the same lamp weights. Never feed palette RGB to the AI. */
    if (next.warm != setting.warm || next.cool != setting.cool)
        changed = wall_stale = true;
    lamps[0].intensity = full[0] * (next.warm * 0.25f);
    lamps[1].intensity = full[1] * (next.cool * 0.25f);
    setting = next;
}

void dl_lab_controls(joypad_buttons_t pressed) {
    LabSetting next = setting;
    if (pressed.a) next.warm = (next.warm + 1) % 5;
    if (pressed.b) next.cool = (next.cool + 1) % 5;
    if (pressed.l) next.mode = (next.mode + 1) % 3;
    select_setting(next);
}

#ifdef DL_CAPTURE
void dl_lab_capture(unsigned view) {
    assertf(view < sizeof lab_views / sizeof lab_views[0], "Unknown Lantern Lab view");
    select_setting(lab_views[view]);
}
#endif

void dl_lab_take_lighting_change(bool *surroundings, bool *wall) {
    *surroundings = changed;
    *wall = wall_stale && setting.mode == VERTEX;
    if (*wall) wall_stale = false;
    changed = false;
}

bool dl_lab_indexed(void) { return setting.mode != VERTEX; }

void dl_lab_target(surface_t *display) {
    for (unsigned i = 0; i < sizeof slots / sizeof slots[0]; ++i) {
        if (!slots[i].display || slots[i].display == display->buffer) {
            slot = &slots[i];
            slot->display = display->buffer;
            return;
        }
    }
    assertf(false, "Unexpected display buffer count");
}

static float linear(const uint16_t *rgb) {
    return (4 * rgb[0] + setting.warm * rgb[3] + setting.cool * rgb[6]) / 16384.0f;
}

DlVec3 dl_lab_vertex(unsigned corner) {
    assertf(corner < sizeof corner_keys / sizeof corner_keys[0], "Unexpected lab geometry");
    const uint16_t *k = vertex_response[corner_keys[corner]];
    return (DlVec3){linear(k), linear(k+1), linear(k+2)};
}

static unsigned channel(const uint16_t *rgb) {
    float light = linear(rgb);
    return light >= 1 ? 31 : (unsigned)(31.0f * sqrtf(light) + 0.5f);
}

void dl_lab_vertex_bind(void) {
    ++binds;
    vertex_bytes += 64 * 32 * 2;
}

void dl_lab_upload(void) {
    bool small = setting.mode == CI4;
    unsigned count = small ? 16 : 256;
    const uint16_t (*rows)[9] = small ? ci4_response : ci8_response;
    const uint8_t *indices = small ? ci4_indices : ci8_indices;
    if (!same(slot->key, setting)) {
        uint32_t start = TICKS_READ();
        for (unsigned i = 0; i < count; ++i) {
            const uint16_t *k = rows[i];
            slot->tlut[i] = channel(k) << 11 | channel(k+1) << 6 | channel(k+2) << 1 | 1;
        }
        data_cache_hit_writeback(slot->tlut, count * sizeof(uint16_t));
        slot->key = setting;
        evaluation_ticks += (uint32_t)(TICKS_READ() - start);
        ++evaluations;
    }
    /* The HUD and other materials can overwrite TMEM. Index data is immutable,
     * but both uploads still cost bandwidth on each wall bind. */
    surface_t tile = surface_make_linear((void *)indices, small ? FMT_CI4 : FMT_CI8, 64, 32);
    rdpq_mode_combiner(RDPQ_COMBINER_TEX);
    rdpq_mode_tlut(TLUT_RGBA16);
    rdpq_tex_upload_tlut(slot->tlut, 0, count);
    rdpq_tex_upload(TILE0, &tile, &(rdpq_texparms_t){.s.repeats=REPEAT_INFINITE,.t.repeats=REPEAT_INFINITE});
    rdpq_mode_filter(FILTER_BILINEAR);
    ++binds;
    index_bytes += small ? sizeof ci4_indices : sizeof ci8_indices;
    palette_bytes += count * sizeof(uint16_t);
}

void dl_lab_report(void) {
#ifndef DL_LANTERN_SWEEP
    debugf("DL64 lantern mode=%s amber=%u blue=%u binds=%u rgba_bytes=%u index_bytes=%u tlut_bytes=%u evaluations=%u eval_ticks=%lu ticks_per_second=%lu\n",
           modes[setting.mode], setting.warm, setting.cool, binds, vertex_bytes, index_bytes, palette_bytes,
           evaluations, (unsigned long)evaluation_ticks, (unsigned long)TICKS_PER_SECOND);
    binds = evaluations = index_bytes = palette_bytes = evaluation_ticks = vertex_bytes = 0;
#endif
}

#ifdef DL_LANTERN_SWEEP
static unsigned sweep_frame;

/* Revisit the same camera poses at each quality setting. The game still
 * advances on its normal clock. There are no freezes or framebuffer reads. */
void dl_lab_sweep(DlGame *game, unsigned frame) {
    static const unsigned ramps[][2] = {
        {4,4}, {4,2}, {4,0}, {2,0}, {0,0}, {0,2}, {0,4}, {1,3}, {4,4}
    };
    sweep_frame = frame;
    if (frame >= LAB_END) return;
    unsigned n = frame < LAB_WARMUP ? 0 : frame - LAB_WARMUP;
    unsigned step = n % LAB_FRAMES;
    const unsigned *ramp = ramps[step / 20];
    select_setting((LabSetting){n / LAB_FRAMES, ramp[0], ramp[1]});
    float phase = step * (6.2831853f / LAB_FRAMES);
    game->player.x = 1.12f * sinf(phase);
    game->player.z = 1.8f + 0.6f * cosf(phase);
    game->yaw = 3.14159265f + atan2f(game->player.x, game->player.z);
    game->pitch = 0.12f * sinf(phase * 2);
}

void dl_lab_sample(uint32_t elapsed, uint32_t work) {
    if (sweep_frame >= LAB_WARMUP && sweep_frame < LAB_END)
        debugf("DL64 lantern_sample mode=%s frame=%u work=%lu elapsed=%lu binds=%u bytes=%u eval=%lu\n",
               modes[setting.mode], (sweep_frame - LAB_WARMUP) % LAB_FRAMES,
               (unsigned long)work, (unsigned long)elapsed, binds, vertex_bytes + index_bytes + palette_bytes,
               (unsigned long)evaluation_ticks);
    binds = evaluations = index_bytes = palette_bytes = evaluation_ticks = vertex_bytes = 0;
}
#endif

void dl_lab_hud(float visibility) {
    rdpq_text_print(NULL, 1, 10, 17, "^01L A N T E R N   L A B");
    rdpq_text_printf(NULL, 1, 228, 17, "Mode  %s", modes[setting.mode]);
    rdpq_text_printf(NULL, 1, 10, 206, "A  Amber %3u%%     B  Blue %3u%%     Light %3d%%",
                     25 * setting.warm, 25 * setting.cool, (int)(visibility * 100));
    rdpq_text_print(NULL, 1, 10, 220, "L  Change mode     R  Reset     START  Stats");
    rdpq_text_print(NULL, 1, 10, 233, "^02Stick  Look     C  Move     Z  Crouch");
}
