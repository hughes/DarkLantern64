#include "room.h"
#include <math.h>
#include <string.h>

/* Capacity sweeps build a separate ARM image per pool size. */
#ifndef DL_ROOM_VOICES
#define DL_ROOM_VOICES 8
#endif
enum { VOICES = DL_ROOM_VOICES, LINES = 4, LONGEST = 1553 };

#ifdef DL_ROOM_PROFILE
unsigned dl_room_capacity(void) { return VOICES; }
#endif

typedef struct {
    uint32_t seed;
    int kind, age, duration;
    float left, right, cutoff, filtered;
    float low, body, grit;
} Voice;

typedef struct {
    Voice voices[VOICES];
    uint32_t seed;
    float delay[LINES][LONGEST], damped[LINES];
    unsigned cursor[LINES];
    float feedback, cutoff, wet;
} Room;

#ifdef DL_ROOM_PROFILE
unsigned dl_room_active(const void *state) {
    const Room *room = state;
    unsigned count = 0;
    for (int i = 0; i < VOICES; ++i)
        count += room->voices[i].age < room->voices[i].duration;
    return count;
}
#endif

size_t dl_room_size(void) { return sizeof(Room); }

void dl_room_reset(void *state, int preset) {
    Room *room = state;
    memset(room, 0, sizeof *room);
    room->seed = 0xc07392u;
    if (preset == DL_ROOM_STONE) {
        room->feedback = .78f;
        room->cutoff = .63f;
        room->wet = .30f;
    } else if (preset == DL_ROOM_FURNISHED) {
        room->feedback = .41f;
        room->cutoff = .25f;
        room->wet = .15f;
    }
}

static uint32_t next_seed(uint32_t x) {
    x ^= x << 13;
    x ^= x >> 17;
    return x ^ (x << 5);
}

void dl_room_event(void *state, int kind, float strength, float pan,
                   float distance, int obstructed) {
    static const int length_ms[] = {0, 240, 370, 550, 265};
    Room *room = state;
    if (kind < DL_ROOM_STEP || kind > DL_ROOM_GUARD || strength <= 0 ||
        !isfinite(strength) || !isfinite(pan) || !isfinite(distance)) return;
    pan = fminf(1, fmaxf(-1, pan));
    distance = fmaxf(0, distance);
    float gain = sqrtf(fminf(1, strength)) / (1 + .30f * distance);
    if (obstructed) gain *= .46f;

    /* Steal the voice nearest its end only when all slots are busy. */
    Voice *v = room->voices;
    for (int i = 1; i < VOICES; ++i) {
        Voice *other = &room->voices[i];
        if (other->duration - other->age < v->duration - v->age) v = other;
    }
    /* Seed each voice independently of the sample RNG, so consecutive
     * impacts never replay the same noise shifted by just one sample. */
    room->seed = room->seed * 1664525u + 1013904223u;
    *v = (Voice){
        .seed = room->seed | 1u, .kind = kind, .duration = length_ms[kind] * (DL_ROOM_RATE / 1000),
        .left = gain * sqrtf(.5f * (1 - pan)), .right = gain * sqrtf(.5f * (1 + pan)),
        .cutoff = obstructed ? .095f : .94f
    };
}

/* A short attack followed by a cubic falloff. All times are milliseconds. */
static float hit(float t, float onset, float length) {
    float dt = t - onset;
    if (dt <= 0 || dt >= length) return 0;
    float e = 1 - dt / length;
    return fminf(dt * .6f, 1) * e * e * e;
}

static float sample(Voice *v) {
    float t = v->age++ * (1000.f / DL_ROOM_RATE);
    v->seed = next_seed(v->seed);
    float white = (v->seed >> 8) * (1.f / 8388608.f) - 1;
    v->grit += .42f * (white - v->grit);
    v->body += .046f * (v->grit - v->body);
    v->low += .011f * (v->body - v->low);
    float thump = 5.f * (v->body - v->low);
    float scrape = v->grit - v->body, click = white - v->grit;
    float x;
    switch (v->kind) {
    case DL_ROOM_STEP: /* Heel strike, sole contact, scuff. */
        x = thump * (.70f * hit(t, 0, 138) + .36f * hit(t, 77, 145))
            + scrape * (.25f * hit(t, 3, 105) + .30f * hit(t, 52, 181));
        break;
    case DL_ROOM_CLATTER: /* A loose object hitting the floor and bouncing. */
        x = .67f * thump * hit(t, 0, 135)
            + (click + scrape) * (.69f * hit(t, 1, 55) + .50f * hit(t, 48, 46)
                + .31f * hit(t, 137, 85) + .20f * hit(t, 203, 89) + .13f * hit(t, 248, 111));
        break;
    case DL_ROOM_DOOR: /* Latch, sliding wood, frame impact. */
        x = click * (.42f * hit(t, 0, 62) + .23f * hit(t, 35, 63))
            + (.41f * thump + .19f * scrape) * hit(t, 46, 390)
            + (.93f * thump + .27f * scrape) * hit(t, 308, 231);
        break;
    default: /* Guard boot followed by a buckle rattle. */
        x = thump * (.93f * hit(t, 0, 186) + .47f * hit(t, 96, 147))
            + scrape * .44f * hit(t, 5, 135)
            + click * (.28f * hit(t, 87, 64) + .18f * hit(t, 123, 125));
        break;
    }
    v->filtered += v->cutoff * (x - v->filtered);
    return v->filtered;
}

/* Four unequal reflection delays. An orthogonal feedback matrix spreads
 * each return into all four paths without adding energy. */
static void reflections(Room *room, float *left, float *right) {
    static const unsigned length[LINES] = {827, 1039, 1301, LONGEST};
    float *d = room->damped;
    for (int i = 0; i < LINES; ++i) {
        float echo = room->delay[i][room->cursor[i]];
        d[i] += room->cutoff * (echo - d[i]);
        if (fabsf(d[i]) < 1e-10f) d[i] = 0;
    }
    float bounce[LINES] = {
        d[0] + d[1] + d[2] + d[3], d[0] - d[1] + d[2] - d[3],
        d[0] + d[1] - d[2] - d[3], d[0] - d[1] - d[2] + d[3]
    };
    for (int i = 0; i < LINES; ++i) {
        float input = i & 1 ? *right : *left;
        room->delay[i][room->cursor[i]] = input + .5f * room->feedback * bounce[i];
        if (++room->cursor[i] == length[i]) room->cursor[i] = 0;
    }
    *left += room->wet * (d[0] + d[3]);
    *right += room->wet * (d[1] + d[2]);
}

static int16_t pcm(float x) {
    /* Soft limit simultaneous close impacts. */
    return (int16_t)(32000.f * x / sqrtf(1 + x * x));
}

void dl_room_render(void *state, int16_t *out, size_t frames) {
    Room *room = state;
    for (size_t frame = 0; frame < frames; ++frame) {
        float left = 0, right = 0;
        for (int i = 0; i < VOICES; ++i) {
            Voice *v = &room->voices[i];
            if (v->age >= v->duration) continue;
            float x = sample(v);
            left += x * v->left;
            right += x * v->right;
        }
        if (room->wet) reflections(room, &left, &right);
        *out++ = pcm(left);
        *out++ = pcm(right);
    }
}
