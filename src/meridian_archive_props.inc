/* Sparse extension to the ordinary lighting bake. Each group has one or two
 * local lamps. Slots index RGBA words within a model's NightColors. */
typedef struct { uint16_t slot, first_color; } ArchiveCorner;
/* Bit 0 covers the closed cache, bit 1 the open cache. Most groups cover both. */
typedef struct { uint8_t model, states, a, b; uint16_t start, count; } ArchiveGroup;
#include "archive_props.h"

static void archive_props_update(const DlGame *g,const DlArchive *state){
    /* gpu_release resets gpu_frame on every restart, even when malloc returns
     * the same night cache address. Each fresh cache starts at full power. */
    static uint8_t previous[2][DL_CHAMBER_LAMPS];
    if(!gpu_frame)memset(previous,4,sizeof previous);
    uint8_t *last=previous[g->door_open];
    const uint8_t *levels=state->levels;
    if(!memcmp(last,levels,DL_CHAMBER_LAMPS))return;
    assertf(night_colors[g->door_open],"Expected chamber lighting cache");
    for(unsigned n=0;n<sizeof archive_groups/sizeof archive_groups[0];++n){
        const ArchiveGroup *group=&archive_groups[n];
        if(!(group->states & (1u<<g->door_open)))continue;
        unsigned a=group->a,b=group->b;
        if(levels[a]==last[a]&&(b==DL_CHAMBER_LAMPS||levels[b]==last[b]))continue;
        unsigned key=b==DL_CHAMBER_LAMPS?levels[a]:5*levels[a]+levels[b];
        unsigned model=group->model;
        NightColors *cache=night_colors[g->door_open]+models[model].triangle_start;
        const color_t *colors=archive_colors+key;
        for(unsigned i=0;i<group->count;++i){
            ArchiveCorner ref=archive_corners[group->start+i];
            memcpy((uint8_t *)cache+ref.slot*sizeof(color_t),colors+ref.first_color,sizeof(color_t));
        }
        /* Only the CPU cache changes here. The regular fenced upload also
         * applies the goblet's live highlight and preserves its pickup state. */
        for(unsigned f=0;f<GPU_FRAMES;++f)gpu_models[model]->color_state[f]=-1;
    }
    memcpy(last,levels,DL_CHAMBER_LAMPS);
}
