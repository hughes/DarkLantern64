#ifndef DARKLANTERN_MERIDIAN_ARCHIVE_H
#define DARKLANTERN_MERIDIAN_ARCHIVE_H

#include "game.h"

enum { DL_ARCHIVE_DESK = 1, DL_ARCHIVE_PIER = 6, DL_CHAMBER_LAMPS = 12, DL_ARCHIVE_CAPACITY = 16 };
enum { DL_ARCHIVE_LEFT=1, DL_ARCHIVE_RIGHT=2, DL_ARCHIVE_UP=4, DL_ARCHIVE_DOWN=8 };

typedef struct DlArchive {
    DlLight lights[DL_ARCHIVE_CAPACITY];
    float full[DL_CHAMBER_LAMPS];
    uint8_t levels[DL_CHAMBER_LAMPS];
    unsigned selected;
    unsigned desk, pier; /* Mirrors of levels for the original archive comparison. */
    bool transport;
    int light_count;
    unsigned held;
    bool modifier, chord;
} DlArchive;

#ifdef DL_MERIDIAN
extern DlArchive dl_archive;
#endif

/* The level borrows the copied lights for the life of the scene. Initializing
 * the same pair again restores every authored power and the desk selection. */
bool dl_archive_init(DlArchive *state, DlLevel *level);

/* All twelve absolute quarter-steps must be in 0..4. Both display modes
 * supply the same direct lights to gameplay. The two-lamp setter preserves
 * the other ten fixtures, the rose light and the watchman's own lantern. */
bool dl_chamber_set(DlArchive *state, const uint8_t *levels, bool transport);
bool dl_archive_set(DlArchive *state, unsigned desk, unsigned pier, bool transport);

/* Pass held D-pad bits and pressed C-button events (left, right, down).
 * Return true while the D-pad belongs to the lamp controls, including when
 * L is released first. A tap of L alone toggles the dust. */
bool dl_chamber_controls(DlArchive *state, bool modifier, unsigned dpad, bool *dust,
                         bool prev, bool next, bool all);
bool dl_archive_controls(DlArchive *state, bool modifier, unsigned dpad, bool *dust);
const char *dl_chamber_label(const DlArchive *state);

#endif
