/* Compiled only into the resident Lantern Lab ROM. */
#include "lantern_lab.h"
#include "dl_profile.h"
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
static uint32_t evaluation_ticks, upload_ticks, relight_ticks, responses;

#ifndef DL_LANTERN_PER_CORNER
static DlLabVertex vertices[sizeof vertex_response / sizeof vertex_response[0]];
#endif

static void reset_counters(void) {
    binds = evaluations = index_bytes = palette_bytes = vertex_bytes = 0;
    evaluation_ticks = upload_ticks = relight_ticks = responses = 0;
}

static uint32_t exclusive_ticks(DlProfileMark start) {
    DlProfileMark end = dl_profile_mark();
    return (end.ticks - start.ticks) - (end.audio_ticks - start.audio_ticks);
}

/* The RDP can read palette data after the RSP has finished submitting
 * commands. Reuse a slot only when display_get returns its framebuffer.
 * The previous detach_show has completed by then. */
typedef struct {
    uint16_t tlut[DL_LANTERN_PATCHES][256] __attribute__((aligned(16)));
    void *display;
    LabSetting key[DL_LANTERN_PATCHES];
} PaletteSlot;
static PaletteSlot slots[3], *slot;

const DlLevel *dl_lab_start(const DlLevel *source) {
    assertf(source->light_count == 2 && source->texture_count == 1 &&
            source->textures[0].width == 64 && source->textures[0].height == 32,
            "Expected the two-lamp wall fixture");
    room = *source;
    unsigned corners = 0;
    for (int i = 0; i < room.model_count; ++i)
        corners += room.meshes[room.models[i].mesh].index_count;
    assertf(corners == sizeof corner_keys / sizeof corner_keys[0], "Unexpected lab geometry");
    memcpy(lamps, source->lights, sizeof lamps);
    room.lights = lamps;
    for (int i = 0; i < 2; ++i) full[i] = lamps[i].intensity;
    setting = (LabSetting){CI8, 4, 4};
    /* First display and return to full power must both use Q4.12. */
    changed = wall_stale = true;
    reset_counters();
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

DlLabLighting dl_lab_take_lighting_change(void) {
    DlLabLighting update = {.surroundings=changed, .wall=wall_stale && setting.mode == VERTEX,
                            .keys=corner_keys};
#ifndef DL_LANTERN_PER_CORNER
    if (changed) memset(vertices, 0, sizeof vertices);
    update.vertices = vertices;
#endif
    if (update.wall) wall_stale = false;
    changed = false;
    return update;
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

DlVec3 dl_lab_response(unsigned key) {
    const uint16_t *k = vertex_response[key];
    ++responses;
    return (DlVec3){linear(k), linear(k+1), linear(k+2)};
}

static unsigned channel(const uint16_t *rgb) {
    float light = linear(rgb);
    return light >= 1 ? 31 : (unsigned)(31.0f * sqrtf(light) + 0.5f);
}

void dl_lab_bind(sprite_t *albedo, unsigned patch) {
    assertf(patch < DL_LANTERN_PATCHES, "Invalid lab patch");
    ++binds;
    /* Clamp the outer vertical edges consistently with the split tiles. */
    rdpq_texparms_t params = {.s.repeats=REPEAT_INFINITE, .t.repeats=1};
    if (setting.mode == VERTEX) {
        DlProfileMark start = dl_profile_mark();
        rdpq_mode_tlut(TLUT_NONE);
        rdpq_mode_combiner(RDPQ_COMBINER_TEX_SHADE);
        rdpq_sprite_upload(TILE0, albedo, &params);
        rdpq_mode_filter(FILTER_BILINEAR);
        upload_ticks += exclusive_ticks(start);
        vertex_bytes += 64 * 32 * 2;
        return;
    }
    bool small = setting.mode == CI4;
    unsigned count = small ? 16 : 256;
    const uint16_t (*rows)[9] = small ? ci4_response[patch] : ci8_response[patch];
    const uint8_t *indices = small ? ci4_indices[patch] : ci8_indices[patch];
    uint16_t *tlut = slot->tlut[patch];
    if (!same(slot->key[patch], setting)) {
        DlProfileMark start = dl_profile_mark();
        for (unsigned i = 0; i < count; ++i) {
            const uint16_t *k = rows[i];
            tlut[i] = channel(k) << 11 | channel(k+1) << 6 | channel(k+2) << 1 | 1;
        }
        data_cache_hit_writeback(tlut, count * sizeof(uint16_t));
        slot->key[patch] = setting;
        evaluation_ticks += exclusive_ticks(start);
        ++evaluations;
    }
    /* The HUD and other materials can overwrite TMEM. Index data is immutable,
     * but both uploads still cost bandwidth on each wall bind. */
    DlProfileMark start = dl_profile_mark();
#if DL_LANTERN_PATCHES == 2
    /* Wall UVs stay global. Both halves include rows 15 and 16 for filtering. */
    params.t.translate = patch == 0 ? 15 : 0;
#endif
    surface_t tile = surface_make_linear((void *)indices, small ? FMT_CI4 : FMT_CI8,
                                         64, sizeof ci8_indices[patch] / 64);
    rdpq_mode_combiner(RDPQ_COMBINER_TEX);
    rdpq_mode_tlut(TLUT_RGBA16);
    rdpq_tex_upload_tlut(tlut, 0, count);
    rdpq_tex_upload(TILE0, &tile, &params);
    rdpq_mode_filter(FILTER_BILINEAR);
    upload_ticks += exclusive_ticks(start);
    index_bytes += small ? sizeof ci4_indices[patch] : sizeof ci8_indices[patch];
    palette_bytes += count * sizeof(uint16_t);
}

void dl_lab_report(void) {
#ifndef DL_LANTERN_SWEEP
    debugf("DL64 lantern mode=%s amber=%u blue=%u binds=%u rgba_bytes=%u index_bytes=%u tlut_bytes=%u evaluations=%u eval_ticks=%lu ticks_per_second=%lu\n",
           modes[setting.mode], setting.warm, setting.cool, binds, vertex_bytes, index_bytes, palette_bytes,
           evaluations, (unsigned long)evaluation_ticks, (unsigned long)TICKS_PER_SECOND);
    reset_counters();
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

void dl_lab_relight_ticks(uint32_t ticks) {
    if (responses) relight_ticks = ticks;
}

/* Flush only once all profile windows have closed. Per-frame printf would
 * charge the next frame for formatting the previous sample. */
typedef struct {
    unsigned mode, work, elapsed, binds, bytes, eval, upload, relight, responses, lighting, audio;
} LabSample;
static LabSample samples[LAB_END - LAB_WARMUP];

void dl_lab_sample(uint32_t elapsed, uint32_t work, uint32_t lighting, uint32_t audio) {
    if (sweep_frame >= LAB_WARMUP && sweep_frame < LAB_END)
        samples[sweep_frame - LAB_WARMUP] = (LabSample){
            setting.mode, work, elapsed, binds, vertex_bytes + index_bytes + palette_bytes,
            evaluation_ticks, upload_ticks, relight_ticks, responses, lighting, audio
        };
    reset_counters();
}

void dl_lab_finish(void) {
    for (unsigned i = 0; i < LAB_END - LAB_WARMUP; ++i) {
        const LabSample *s = &samples[i];
        debugf("DL64 lantern_sample mode=%s frame=%u work=%u elapsed=%u binds=%u bytes=%u eval=%u "
               "upload=%u relight=%u responses=%u lighting=%u audio=%u\n",
               modes[s->mode], i % LAB_FRAMES, s->work, s->elapsed, s->binds, s->bytes,
               s->eval, s->upload, s->relight, s->responses, s->lighting, s->audio);
    }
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
