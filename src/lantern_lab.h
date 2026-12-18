#ifndef DL_LANTERN_LAB_H
#define DL_LANTERN_LAB_H

#include <libdragon.h>
#include "game.h"

const DlLevel *dl_lab_start(const DlLevel *source);
void dl_lab_controls(joypad_buttons_t pressed);
void dl_lab_capture(unsigned view);
void dl_lab_target(surface_t *display);
void dl_lab_take_lighting_change(bool *surroundings, bool *wall);
DlVec3 dl_lab_vertex(unsigned corner);
void dl_lab_vertex_bind(void);
void dl_lab_report(void);
#ifdef DL_LANTERN_SWEEP
enum { LAB_WARMUP = 60, LAB_FRAMES = 180, LAB_END = LAB_WARMUP + 3 * LAB_FRAMES };
void dl_lab_sweep(DlGame *game, unsigned frame);
void dl_lab_sample(uint32_t elapsed, uint32_t work);
#endif
bool dl_lab_indexed(void);
void dl_lab_upload(void);
void dl_lab_hud(float visibility);

#endif
