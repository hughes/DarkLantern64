/* Sparse extension to the ordinary lighting bake. Each group has one or two
 * local lamps. Slots index RGBA words within a model's NightColors. */
typedef struct { uint16_t slot, first_color; } ArchiveCorner;
/* Bit 0 covers the closed cache, bit 1 the open cache. Most groups cover both. */
typedef struct { uint8_t model, states, a, b; uint16_t start, count; } ArchiveGroup;
#include "archive_props.h"

#if defined(DL_MERIDIAN_HYBRID) && defined(DL_MERIDIAN_GRADE)
static struct {
    uint16_t lamps,first,end;
    bool pending[2];
} trim_groups[MAX_MODELS];
/* One bit per door state. A lamp can touch only a few corners in a prop
 * whose other groups contain hundreds of unchanged entries. */
static uint8_t trim_pending[sizeof archive_groups/sizeof *archive_groups];
static unsigned trim_dimmed;
#endif

static void archive_apply_group(const ArchiveGroup *group,unsigned opened,const uint8_t *levels){
    unsigned a=group->a,b=group->b;
    unsigned key=b==DL_CHAMBER_LAMPS?levels[a]:5*levels[a]+levels[b];
    unsigned model=group->model;
    NightColors *cache=night_colors[opened]+models[model].triangle_start;
    const color_t *colors=archive_colors+key;
#ifdef DL_MERIDIAN_HYBRID
    /* archive_colors is word-aligned by the cooker. Both tables have
     * four-byte RGBA entries even though color_t has byte alignment. */
    _Static_assert(__alignof__(archive_colors)>=4&&sizeof(color_t)==4,"Archive color layout");
    cache=__builtin_assume_aligned(cache,4);
    colors=__builtin_assume_aligned(colors,4);
#endif
    for(unsigned i=0;i<group->count;++i){
        ArchiveCorner ref=archive_corners[group->start+i];
        memcpy((uint8_t *)cache+ref.slot*sizeof(color_t),colors+ref.first_color,sizeof(color_t));
    }
    /* Only the CPU cache changes here. The regular fenced upload also
     * applies the goblet's live highlight and preserves its pickup state. */
    for(unsigned f=0;f<GPU_FRAMES;++f)gpu_models[model]->color_state[f]=-1;
}

#if defined(DL_MERIDIAN_HYBRID) && defined(DL_MERIDIAN_GRADE)
/* Keep the light-change path out of the draw loop. The common case is a
 * previously visited lamp setting with ready packed colors. */
static __attribute__((noinline)) void archive_sync_trim(unsigned i,unsigned opened,const uint8_t *levels){
    for(unsigned n=trim_groups[i].first;n<trim_groups[i].end;++n){
        const ArchiveGroup *group=&archive_groups[n];
        if(group->model!=i||!(trim_pending[n]&(1u<<opened)))continue;
        archive_apply_group(group,opened,levels);
        trim_pending[n]&=~(1u<<opened);
    }
    trim_groups[i].pending[opened]=false;
}
__attribute__((noinline))
#endif
static void archive_props_update(const DlGame *g,const DlArchive *state){
    /* gpu_release resets gpu_frame on every restart, even when malloc returns
     * the same night cache address. Each fresh cache starts at full power. */
    static uint8_t previous[2][DL_CHAMBER_LAMPS];
    if(!gpu_frame)memset(previous,4,sizeof previous);
    uint8_t *last=previous[g->door_open];
    const uint8_t *levels=state->levels;
#if defined(DL_MERIDIAN_HYBRID) && defined(DL_MERIDIAN_GRADE)
    trim_dimmed=0;
    for(unsigned i=0;i<DL_CHAMBER_LAMPS;++i)if(levels[i]!=4)trim_dimmed|=1u<<i;
#endif
    if(!memcmp(last,levels,DL_CHAMBER_LAMPS))return;
    assertf(night_colors[g->door_open],"Expected chamber lighting cache");
    for(unsigned n=0;n<sizeof archive_groups/sizeof archive_groups[0];++n){
        const ArchiveGroup *group=&archive_groups[n];
        if(!(group->states & (1u<<g->door_open)))continue;
        unsigned a=group->a,b=group->b;
        if(levels[a]==last[a]&&(b==DL_CHAMBER_LAMPS||levels[b]==last[b]))continue;
#if defined(DL_MERIDIAN_HYBRID) && defined(DL_MERIDIAN_GRADE)
        /* Immutable trim draws never read the CPU corner cache. Catch it
         * up if a later mixed setting or fog needs the fenced upload. */
        if(group->model!=ARCHIVE_FIRE&&gpu_models[group->model]->uniform[g->door_open]){
            trim_groups[group->model].pending[g->door_open]=true;
            trim_pending[n]|=1u<<g->door_open;
            continue;
        }
#endif
        archive_apply_group(group,g->door_open,levels);
    }
    memcpy(last,levels,DL_CHAMBER_LAMPS);
}
