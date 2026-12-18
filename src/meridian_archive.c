#include "meridian_archive.h"
#include <math.h>
#include <string.h>

/* DlLevel omits light IDs. Check the positions in the order exported by
 * meridian_scene.py before binding gameplay controls to numbered fixtures. */
static const struct {
    DlVec3 position;
    char label[14];
} fixtures[DL_CHAMBER_LAMPS] = {
    {{     0, 1.88f, -1.20f}, "Armillary"},
    {{-6.27f, 1.35f,  -.74f}, "Desk candles"},
    {{ 5.47f,  .38f,  6.68f}, "Stair lamp"},
    {{ 7.32f, 5.12f, -7.97f}, "Gallery"},
    {{-3.14f, 2.84f,  9.00f}, "West entry"},
    {{-3.14f, 2.62f,  3.00f}, "West nave"},
    {{-4.25f, 2.68f, -1.90f}, "West pier"},
    {{-2.39f, 2.50f, -7.44f}, "West gate"},
    {{ 3.14f, 2.84f,  9.00f}, "East entry"},
    {{ 3.14f, 2.62f,  3.00f}, "East nave"},
    {{ 4.25f, 2.68f, -1.90f}, "East pier"},
    {{ 2.39f, 2.50f, -7.44f}, "East gate"},
};

const char *dl_chamber_label(const DlArchive *state) {
    return state && state->selected < DL_CHAMBER_LAMPS ? fixtures[state->selected].label : "Unknown";
}

static bool ready(const DlArchive *state) {
    return state && state->light_count >= DL_CHAMBER_LAMPS && state->light_count <= DL_ARCHIVE_CAPACITY;
}

bool dl_chamber_set(DlArchive *state, const uint8_t *levels, bool transport) {
    if (!ready(state) || !levels) return false;
    for (unsigned i = 0; i < DL_CHAMBER_LAMPS; ++i)
        if (levels[i] > 4) return false;

    /* Publish only after validating the entire set, including the last lamp. */
    memmove(state->levels, levels, sizeof state->levels);
    for (unsigned i = 0; i < DL_CHAMBER_LAMPS; ++i)
        state->lights[i].intensity = state->full[i] * (.25f * state->levels[i]);
    state->desk = state->levels[DL_ARCHIVE_DESK];
    state->pier = state->levels[DL_ARCHIVE_PIER];
    state->transport = transport;
    return true;
}

static void restore(DlArchive *state) {
    uint8_t levels[DL_CHAMBER_LAMPS];
    memset(levels, 4, sizeof levels);
    dl_chamber_set(state, levels, true);
    state->selected = DL_ARCHIVE_DESK;
}

bool dl_archive_init(DlArchive *state, DlLevel *level) {
    if (!state || !level || !level->lights || level->light_count < DL_CHAMBER_LAMPS ||
        level->light_count > DL_ARCHIVE_CAPACITY) return false;
    for (unsigned i = 0; i < DL_CHAMBER_LAMPS; ++i) {
        const DlLight *light = level->lights + i;
        DlVec3 p = light->position, q = fixtures[i].position;
        if (!(fabsf(p.x-q.x) < .001f && fabsf(p.y-q.y) < .001f && fabsf(p.z-q.z) < .001f) ||
            !isfinite(light->intensity) || light->intensity < 0) return false;
    }
    if (level->lights != state->lights) {
        for (unsigned i = 0; i < DL_CHAMBER_LAMPS; ++i)
            state->full[i] = level->lights[i].intensity;
        state->light_count = level->light_count;
        memcpy(state->lights, level->lights, level->light_count * sizeof(DlLight));
        level->lights = state->lights;
    } else if (level->light_count != state->light_count) {
        return false;
    }
    state->held = 0;
    state->modifier = state->chord = false;
    restore(state);
    return true;
}

bool dl_archive_set(DlArchive *state, unsigned desk, unsigned pier, bool transport) {
    if (!ready(state) || desk > 4 || pier > 4) return false;
    uint8_t levels[DL_CHAMBER_LAMPS];
    memcpy(levels, state->levels, sizeof levels);
    levels[DL_ARCHIVE_DESK] = desk;
    levels[DL_ARCHIVE_PIER] = pier;
    return dl_chamber_set(state, levels, transport);
}

static void adjust(DlArchive *state, unsigned pressed, bool all) {
    uint8_t levels[DL_CHAMBER_LAMPS];
    memcpy(levels, state->levels, sizeof levels);
    if (all) {
        /* One press extinguishes any mixed arrangement. Subsequent presses
         * bring every lamp up by the same quarter-step. */
        unsigned step = (levels[0]+1) % 5;
        for (unsigned i = 1; i < DL_CHAMBER_LAMPS; ++i)
            if (levels[i] != levels[0]) step = 0;
        memset(levels, step, sizeof levels);
    } else {
        if (pressed & DL_ARCHIVE_LEFT) levels[state->selected] = (state->levels[state->selected]+1) % 5;
        if (pressed & DL_ARCHIVE_RIGHT) levels[DL_ARCHIVE_PIER] = (state->pier+1) % 5;
    }
    dl_chamber_set(state, levels, state->transport != !!(pressed & DL_ARCHIVE_UP));
}

bool dl_chamber_controls(DlArchive *state, bool modifier, unsigned dpad, bool *dust,
                         bool prev, bool next, bool all) {
    if (!ready(state) || state->selected >= DL_CHAMBER_LAMPS) return false;
    unsigned pressed = dpad & ~state->held;
    state->held = dpad;
    if (modifier) {
        if (dpad || prev || next || all) state->chord = true;
        if (pressed & DL_ARCHIVE_DOWN) restore(state);
        else {
            if (prev != next) {
                unsigned offset = next ? 1 : DL_CHAMBER_LAMPS-1;
                state->selected = (state->selected + offset) % DL_CHAMBER_LAMPS;
            }
            if (pressed || all) adjust(state, pressed, all);
        }
    } else {
        if (state->modifier && !state->chord && dust) *dust = !*dust;
        if (!dpad) state->chord = false;
    }
    state->modifier = modifier;
    return modifier || state->chord;
}

bool dl_archive_controls(DlArchive *state, bool modifier, unsigned dpad, bool *dust) {
    return dl_chamber_controls(state, modifier, dpad, dust, false, false, false);
}
