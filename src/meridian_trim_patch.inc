#if defined(DL_MERIDIAN_HYBRID)
/* Full-room rows are immutable. For mixed states without the dark grade,
 * map a group to the packed corners it actually owns (including duplicate
 * vertices introduced by bone/packet splits). Each GPU slot tracks its own
 * previous lamp levels. Only the current RSP-fenced slot is ever patched. */
enum { TRIM_PATCH_TAG=10, TRIM_PATCH_GROUPS=sizeof archive_groups/sizeof *archive_groups };
typedef struct { uint16_t vertex,first; } TrimPatchEdit;
typedef struct {
    unsigned offset[TRIM_PATCH_GROUPS+1];
    uint8_t levels[MAX_MODELS][GPU_FRAMES][DL_CHAMBER_LAMPS];
    TrimPatchEdit edits[];
} TrimPatchPlan;
static TrimPatchPlan *trim_patch_plan;
static void trim_patch_dispose(void){
    free(trim_patch_plan);
    trim_patch_plan=NULL;
}

static bool trim_patch_eligible(const DlGame *g,unsigned i){
    const GpuModel *model=gpu_models[i];
    const DlModelInstance *instance=&g->level->models[i];
    return i!=ARCHIVE_FIRE&&model->uniform[0]&&model->uniform[1]&&model->room_pose&&
           !instance->loot_highlight&&trim_groups[i].lamps&&model->mesh->batches.vertex_count<0x8000;
}

/* The cooker emits independent groups in application order. Walk every
 * packed side for a group, counting first so optional heap use stays small. */
static unsigned trim_patch_index(const DlGame *g,uint32_t *lookup,TrimPatchPlan *plan){
    unsigned count=0;
    for(unsigned n=0;n<TRIM_PATCH_GROUPS;++n){
        if(plan)plan->offset[n]=count;
        const ArchiveGroup *group=archive_groups+n;
        unsigned i=group->model;
        if(!trim_patch_eligible(g,i))continue;
        const DlModelInstance *instance=&g->level->models[i];
        const GpuModel *model=gpu_models[i];
        for(unsigned k=group->start;k<(unsigned)group->start+group->count;++k){
            ArchiveCorner ref=archive_corners[k];
            lookup[ref.slot]=(uint32_t)ref.first_color+1;
        }
        for(unsigned side=0;side<1u+instance->double_sided;++side){
            for(unsigned v=0;v<model->mesh->batches.vertex_count;++v){
                unsigned entry=lookup[model->night_slots[v]+3*side];
                if(!entry)continue;
                if(plan)plan->edits[count]=(TrimPatchEdit){v|(side<<15),entry-1};
                ++count;
            }
        }
        for(unsigned k=group->start;k<(unsigned)group->start+group->count;++k)
            lookup[archive_corners[k].slot]=0;
    }
    if(plan)plan->offset[TRIM_PATCH_GROUPS]=count;
    return count;
}

/* Rebase a slot only when changing door bake or returning from a different
 * dynamic draw path. Never copy static UVs over a brass reflection. */
static void trim_patch_rebase(const DlGame *g,unsigned i,unsigned frame){
    GpuModel *model=gpu_models[i];
    unsigned pairs=model->mesh->batches.vertex_count/2;
    const void *full=model->uniform[g->door_open];
    if(brass_offset[i]){
        upload_brass_colors(model,frame,(const uint32_t*)full,4);
    }else{
        unsigned sides=1u+g->level->models[i].double_sided;
        for(unsigned side=0;side<sides;++side){
            T3DVertPacked *dst=model->vertices[frame][side];
            memcpy(dst,(const T3DVertPacked *)full+(4*sides+side)*pairs,pairs*sizeof *dst);
            data_cache_hit_writeback(dst,pairs*sizeof *dst);
        }
    }
    memset(trim_patch_plan->levels[i][frame],4,DL_CHAMBER_LAMPS);
    model->color_state[frame]=(int)dl_game_lighting_revision(g);
    model->trim_strength[frame]=TRIM_PATCH_TAG;
    model->color_fog[frame]=false;
}

/* Called on publication, after gpu_wait_fences and the uniform bake.
 * Failing either allocation leaves the original CPU path in service. */
static void trim_patch_prepare(const DlGame *g){
    unsigned slots=0;
    for(unsigned i=0;i<gpu_model_count;++i)if(trim_patch_eligible(g,i)){
        const DlMesh *mesh=&g->level->meshes[g->level->models[i].mesh];
        unsigned words=2u*mesh->index_count;
        if(words>slots)slots=words;
    }
    if(!slots)return;
    uint32_t *lookup=calloc(slots,sizeof *lookup);
    if(!lookup)return;
    unsigned count=trim_patch_index(g,lookup,NULL);
    unsigned bytes=sizeof(TrimPatchPlan)+count*sizeof(TrimPatchEdit);
    trim_patch_plan=malloc(bytes);
    if(!trim_patch_plan){free(lookup);return;}
    trim_patch_index(g,lookup,trim_patch_plan);
    free(lookup);
    for(unsigned i=0;i<gpu_model_count;++i)if(trim_patch_eligible(g,i)){
        for(unsigned f=0;f<GPU_FRAMES;++f)trim_patch_rebase(g,i,f);
    }
    debugf("DL64 trim_patches edits=%u bytes=%u scratch=%u\n",count,bytes,(unsigned)(slots*sizeof *lookup));
}

/* Tag 9 is the ordinary full-power brass row. Tag 10 is our own fenced
 * image. Every other writer sets a different tag or invalidates color_state.
 * Leave trim_pending intact for the first later fog/graded CPU evaluation. */
static __attribute__((noinline)) void trim_patch_upload(const DlGame *g,unsigned i,unsigned frame,
                                                  const uint8_t *levels,int revision){
    GpuModel *model=gpu_models[i];
    uint8_t *last=trim_patch_plan->levels[i][frame];
    unsigned tag=model->trim_strength[frame];
    if(model->color_state[frame]!=revision||model->color_fog[frame]||(tag!=TRIM_PATCH_TAG&&tag!=9)){
        trim_patch_rebase(g,i,frame);
    }else if(tag==9){
        memset(last,4,DL_CHAMBER_LAMPS);
        model->trim_strength[frame]=TRIM_PATCH_TAG;
    }
    if(!memcmp(last,levels,DL_CHAMBER_LAMPS))return;
    unsigned first[2]={UINT16_MAX,UINT16_MAX},end[2]={0};
    for(unsigned n=trim_groups[i].first;n<trim_groups[i].end;++n){
        const ArchiveGroup *group=archive_groups+n;
        if(group->model!=i||!(group->states&(1u<<g->door_open)))continue;
        unsigned a=group->a,b=group->b;
        if(levels[a]==last[a]&&(b==DL_CHAMBER_LAMPS||levels[b]==last[b]))continue;
        unsigned key=b==DL_CHAMBER_LAMPS?levels[a]:5*levels[a]+levels[b];
        const color_t *colors=__builtin_assume_aligned(archive_colors+key,4);
        for(unsigned j=trim_patch_plan->offset[n];j<trim_patch_plan->offset[n+1];++j){
            TrimPatchEdit edit=trim_patch_plan->edits[j];
            unsigned side=edit.vertex>>15,pair=(edit.vertex&0x7fff)>>1;
            T3DVertPacked *dst=model->vertices[frame][side]+pair;
            memcpy(edit.vertex&1?&dst->rgbaB:&dst->rgbaA,colors+edit.first,4);
            if(pair<first[side])first[side]=pair;
            if(pair>=end[side])end[side]=pair+1;
        }
    }
    for(unsigned side=0;side<2;++side)if(end[side]){
        data_cache_hit_writeback(model->vertices[frame][side]+first[side],
                                 (end[side]-first[side])*sizeof(T3DVertPacked));
    }
    memcpy(last,levels,DL_CHAMBER_LAMPS);
}
#endif
