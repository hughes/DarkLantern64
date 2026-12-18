#ifndef DARKLANTERN_MERIDIAN_DUST_H
#define DARKLANTERN_MERIDIAN_DUST_H

#include "game.h"

enum { DL_MERIDIAN_MOTES = 64, DL_MERIDIAN_SHAFTS = 8 };

typedef struct {
    float center, half_width, chord;
} DlMoonShaft;
extern const DlMoonShaft dl_meridian_shafts[DL_MERIDIAN_SHAFTS];

typedef struct {
    DlVec3 position;
    float intensity;
} DlMeridianMote;

/* World-space grains in a stable order. Sample with elapsed scene time.
 * Intensities run from zero in shadow to one at the peak of a glint. */
void dl_meridian_motes(float seconds, DlMeridianMote out[DL_MERIDIAN_MOTES]);

#endif
