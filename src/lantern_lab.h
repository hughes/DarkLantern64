#ifndef DL_LANTERN_LAB_H
#define DL_LANTERN_LAB_H

#include <libdragon.h>
#include "game.h"

const DlLevel *dl_lab_start(const DlLevel *source);
void dl_lab_controls(joypad_buttons_t pressed);
void dl_lab_capture(unsigned view);
void dl_lab_target(surface_t *display);
typedef struct {
    DlVec3 light;
    const DlModelInstance *model;
    color_t color;
} DlLabVertex;
typedef struct {
    bool surroundings, wall;
    const uint16_t *keys;
    DlLabVertex *vertices;
} DlLabLighting;
DlLabLighting dl_lab_take_lighting_change(void);
DlVec3 dl_lab_response(unsigned key);
void dl_lab_bind(sprite_t *albedo, unsigned patch);
void dl_lab_report(void);
#ifdef DL_LANTERN_SWEEP
enum { LAB_WARMUP = 60, LAB_FRAMES = 180, LAB_END = LAB_WARMUP + 3 * LAB_FRAMES };
void dl_lab_sweep(DlGame *game, unsigned frame);
void dl_lab_relight_ticks(uint32_t ticks);
void dl_lab_sample(uint32_t elapsed, uint32_t work, uint32_t lighting, uint32_t audio);
void dl_lab_finish(void);
#endif
bool dl_lab_indexed(void);
void dl_lab_hud(float visibility);

#endif
