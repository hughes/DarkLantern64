#ifndef DL_AUDIO_DSP_ROOM_H
#define DL_AUDIO_DSP_ROOM_H

#include <stddef.h>
#include <stdint.h>

#ifdef _WIN32
#define DL_ROOM_API __declspec(dllexport)
#else
#define DL_ROOM_API
#endif

#ifdef __cplusplus
extern "C" {
#endif

enum { DL_ROOM_RATE = 32000 };
enum { DL_ROOM_DRY, DL_ROOM_STONE, DL_ROOM_FURNISHED };
/* These IDs belong to the audio interface, independent of DlEvent. */
enum { DL_ROOM_STEP = 1, DL_ROOM_CLATTER, DL_ROOM_DOOR, DL_ROOM_GUARD };

/* Allocate this many bytes with malloc alignment. Reset before first use.
 * One caller owns each state and submits events between render calls. */
DL_ROOM_API size_t dl_room_size(void);
DL_ROOM_API void dl_room_reset(void *state, int preset);
/* Strength 0..1, pan -1 (left) to 1 (right), distance in meters. */
DL_ROOM_API void dl_room_event(void *state, int kind, float strength, float pan,
                               float distance, int obstructed);
/* Overwrite 2 * frames interleaved signed 16-bit samples, including direct sound. */
DL_ROOM_API void dl_room_render(void *state, int16_t *out, size_t frames);

#ifdef __cplusplus
}
#endif
#endif
