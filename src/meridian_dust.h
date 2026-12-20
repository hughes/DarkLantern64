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

/* Camera-independent parameters of the fixed particle sequence. The
 * draw sampler leaves positions below the visibility cutoff untouched. */
typedef struct {
    float center,half_width,along,depth,brightness;
    float phase,drift_rate,sway,sway_rate,eddy,eddy_rate,flash_rate;
} DlMotePath;
void dl_meridian_mote_paths(DlMotePath paths[DL_MERIDIAN_MOTES]);
void dl_meridian_draw_motes(float seconds,const DlMotePath paths[DL_MERIDIAN_MOTES],
                            DlMeridianMote out[DL_MERIDIAN_MOTES]);
#define DL_MOTE_CUTOFF .048f

#endif
