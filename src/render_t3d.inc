/* Private RSP backend. Scene-bank addresses are never resource identities.
 * Only current and candidate working views retain packed geometry. */
enum { GPU_FRAMES=3, GPU_PACK_VERTICES=32, GPU_COPY_BYTES=1024, GPU_COMMAND_INDICES=96 };
static const float gpu_units=64.0f;
#ifdef DL_RENDER_METALS
static inline bool gpu_metal(const DlGame *g,int i){
    return g->level->surfaces&&!g->level->stream&&g->level->surfaces[i].finish!=DL_FINISH_MATTE;
}
#else
#define gpu_metal(g,i) false
#endif
#if defined(DL_MERIDIAN_HYBRID) || defined(DL_RENDER_HYBRID)
#define DL_GPU_PACKETS
#include "render_packets.h"
#endif
#if defined(DL_MERIDIAN_PRELIT) || defined(DL_RENDER_PRELIT)
#define DL_GPU_PRELIT
#endif
#ifdef DL_RENDER_HYBRID
#include "render_packet_view.h"
#endif
typedef struct {
    uint64_t stream_key;
    const void *vertices,*indices,*uvs,*normals,*animation;
    int vertex_count,index_count;
    bool has_uvs,has_normals;
} GpuMeshKey;
typedef struct {
    GpuMeshKey mesh;
    int texture_width,texture_height;
    bool double_sided;
#ifdef DL_RENDER_HYBRID
    bool packet_draw;
#endif
} GpuKey;
typedef struct {
    DlRenderBatches batches;
    uint16_t *normal_groups,*representatives;
    DlLightingNormalGroup *normal_data;
#if defined(DL_MERIDIAN_HYBRID) && defined(DL_MERIDIAN_WINDOW)
    struct GlassPlan *glass;
#endif
    int normal_count;
    float packed_units;
    GpuMeshKey key;
    unsigned references;
    DlVec3 minimum,maximum;
    bool ready,accounted;
} GpuMesh;
typedef struct {
    GpuMesh *mesh;
    T3DVertPacked *vertices[GPU_FRAMES][2];
    T3DMat4FP *matrices[GPU_FRAMES];
    rspq_block_t **commands;
#ifdef DL_GPU_PACKETS
    DlRoomPacket *packets;
    unsigned packet_bytes;
#endif
    unsigned command_count,commands_written;
    int color_state[GPU_FRAMES];
    bool color_fog[GPU_FRAMES];
#ifdef DL_RENDER_METALS
    DlVec3 finish_eye[GPU_FRAMES];
#endif
#ifdef DL_RENDER_HYBRID
    bool packet_translation;
    bool bright[GPU_FRAMES];
#endif
#ifdef DL_MERIDIAN
    bool color_highlight[GPU_FRAMES];
    uint8_t lantern_lift[GPU_FRAMES];
    bool room_pose,permanent;
    bool metal_valid[GPU_FRAMES];
    DlVec3 metal_eye[GPU_FRAMES];
#ifdef DL_MERIDIAN_GRADE
    uint8_t trim_strength[GPU_FRAMES];
    void *uniform[2]; /* Packed trim, or CPU-only RGBA rows for moving brass. */
#endif
    uint16_t *night_slots;
#endif
    DlRenderPoseCache transform;
} GpuModel;
#ifdef DL_GPU_PACKETS
#include "render_packets.inc"
#endif
#ifdef DL_MERIDIAN_HYBRID
#include "meridian_static.inc"
#endif
typedef struct {
    GpuModel model;
    GpuKey key;
    bool allocated,ready,current,pending;
} GpuResource;
#if defined(DL_CACHED_SPRITES) && (!defined(DL_RENDER_DETAIL) || defined(DL_RENDER_AUTHORED_DETAIL))
#define DL_STATIC_RUNS
/* One list per scene. Only immutable translated packet draws participate.
 * Cut at dynamic instances, keeping all texture and draw ordering intact. */
typedef struct {float x,z;} FogPoint;
typedef struct {
    unsigned count;
    FogPoint *point;
    uint8_t *slot;
} FogMap;
static struct {
    FogMap fog[MAX_MODELS];
    size_t fog_bytes;
    unsigned end[MAX_MODELS],single_tests[GPU_FRAMES];
    int texture[MAX_MODELS];
    bool centered[MAX_MODELS];
    Camera view[GPU_FRAMES];
    bool valid[GPU_FRAMES],rotated[GPU_FRAMES][MAX_MODELS];
    uint8_t state[GPU_FRAMES][MAX_MODELS];
} gpu_fixed;
#endif
static GpuResource gpu_resources[MAX_MODELS];
static GpuModel *gpu_models[MAX_MODELS],*gpu_pending_models[MAX_MODELS];
#ifdef DL_STATIC_RUNS
static inline bool gpu_run_candidate(const DlGame *g,unsigned i){
    if(!gpu_models[i]->packet_translation||gpu_metal(g,i))return false;
#ifdef DL_RENDER_AUTHORED_DETAIL
    /* A detail surface must still rank and bind its own page. Leave that
     * draw in place without disabling static runs for the entire level. */
    if(g->level->surfaces&&g->level->surfaces[i].detail)return false;
#else
    (void)g;
#endif
    return true;
}
#endif
static unsigned gpu_model_count,gpu_pending_count;
#ifdef DL_MERIDIAN_GRADE
static void prepare_uniform_trim(const DlGame *g);
#ifdef DL_MERIDIAN_HYBRID
static void trim_patch_prepare(const DlGame *g);
static void trim_patch_dispose(void);
#endif
static void free_uniform_trim(GpuModel *model){
    if(model->uniform[1]!=model->uniform[0])free(model->uniform[1]);
    free(model->uniform[0]);
    model->uniform[0]=model->uniform[1]=NULL;
}
#endif
static const DlLevel *gpu_pending_level;
static bool gpu_preparing,gpu_initial_prepare;
static unsigned gpu_prepare_index,gpu_reused,gpu_built,gpu_step_calls;
static uint32_t gpu_step_max;
static size_t gpu_peak_bytes,gpu_staged_union_bytes,gpu_staged_view_bytes;
static T3DViewport gpu_viewports[GPU_FRAMES];
static rspq_syncpoint_t gpu_fences[GPU_FRAMES];
static unsigned gpu_frame;
#ifdef DL_MERIDIAN
/* Eight shafts share one CI8 carving. Preserve triangle order and switch
 * only the TLUT where the geometry crosses into the next bay. */
static uint8_t pier_control[64];
static unsigned pier_fixture(const DlMesh *mesh,unsigned index){
    DlVec3 p=mesh->vertices[mesh->indices[index]];
    return (p.x<0?4:8)+(p.z>6?0:p.z>0?1:p.z>-6?2:3);
}
#endif
#if DL_LANTERN_PATCHES == 2
/* The only textured mesh is a 16 x 8 grid, bottom row first. Split its
 * command stream on the horizontal seam without changing vertex indices. */
enum { LAB_HALF_INDICES = 16 * 4 * 6 };
static unsigned lab_upper_command;
#endif
#ifdef DL_RENDER_PROJECTORS
#include "render_projector.h"
#endif
static union {
    DlLightingPair pairs[MAX_MESH_VERTICES];
    uint32_t words[MAX_MESH_VERTICES][2];
#if defined(DL_RENDER_PROJECTORS) && defined(DL_RENDER_HYBRID)
    DlProjectorTap taps[MAX_MESH_VERTICES];
    _Static_assert(sizeof(DlProjectorTap)==8,"Reuse group lighting scratch for pane samples");
#endif
} gpu_colors;
#define gpu_group_colors gpu_colors.pairs
_Static_assert(sizeof(DlLightingColor)==4&&sizeof(DlLightingPair)==8,"RSP color word layout");
static DlAnimMatrix gpu_world_palette[DL_ANIMATION_MAX_BONES];
#ifdef DL_MERIDIAN_WINDOW
#include "meridian_glass.inc"
#endif
#ifdef DL_MERIDIAN_HYBRID
/* Defer scratch until the Expansion Pak check, just like the page cache. */
static float *gpu_vertex_fog;
#else
static float gpu_vertex_fog[MAX_MESH_VERTICES];
#endif
#ifdef DL_RENDER_PROJECTORS
#include "render_projectors.inc"
#endif
static uint64_t gpu_probe_ticks,gpu_normal_ticks,gpu_color_ticks;
static uint32_t gpu_lighting_frames;
#ifdef DL_RENDER_HYBRID
static uint32_t gpu_packets_tested,gpu_packets_drawn,gpu_packet_triangles;
/* A slot can outlive many invisible frames. Invalidate all of its cached
 * depths together when the world-to-view Z calculation changes. */
static struct {
    DlVec3 eye,forward;
    float near,far;
    bool valid[MAX_MODELS];
} gpu_fog_view[GPU_FRAMES];
static void gpu_begin_fog(unsigned frame,const Camera *camera,const DlEnvironment *env){
    if(!memcmp(&gpu_fog_view[frame].eye,&camera->eye,sizeof(DlVec3))&&
       !memcmp(&gpu_fog_view[frame].forward,&camera->forward,sizeof(DlVec3))&&
       gpu_fog_view[frame].near==env->fog_near&&gpu_fog_view[frame].far==env->fog_far)return;
    gpu_fog_view[frame].eye=camera->eye;
    gpu_fog_view[frame].forward=camera->forward;
    gpu_fog_view[frame].near=env->fog_near;
    gpu_fog_view[frame].far=env->fog_far;
    memset(gpu_fog_view[frame].valid,0,sizeof gpu_fog_view[frame].valid);
}
#endif
static void gpu_report(void){
#ifdef DL_RENDER_HYBRID
    debugf("DL64 hybrid_packets frames=%lu tested=%lu drawn=%lu triangles=%lu\n",
        (unsigned long)gpu_lighting_frames,(unsigned long)gpu_packets_tested,
        (unsigned long)gpu_packets_drawn,(unsigned long)gpu_packet_triangles);
    gpu_packets_tested=gpu_packets_drawn=gpu_packet_triangles=0;
#endif
    debugf("DL64 rsp_lighting frames=%lu probe_ticks=%llu normal_ticks=%llu color_upload_ticks=%llu ticks_per_second=%lu\n",
        (unsigned long)gpu_lighting_frames,(unsigned long long)gpu_probe_ticks,
        (unsigned long long)gpu_normal_ticks,(unsigned long long)gpu_color_ticks,(unsigned long)TICKS_PER_SECOND);
    gpu_probe_ticks=gpu_normal_ticks=gpu_color_ticks=0;gpu_lighting_frames=0;
}
static uint32_t gpu_color(color_t c){return (uint32_t)c.r<<24|(uint32_t)c.g<<16|(uint32_t)c.b<<8|c.a;}
static color_t gpu_native(DlLightingColor c){return (color_t){c.r,c.g,c.b,c.a};}
static void gpu_update_pose(const DlGame *g,int index,bool dynamic){
    const DlModelInstance *instance=&g->level->models[index];
    DlRenderPoseCache *transform=&gpu_models[index]->transform;
    const DlVec3 *position=&instance->position,*rotation=&instance->rotation;
    DlVec3 moving_position,moving_rotation;
    if(dynamic){model_placement(g,index,&moving_position,&moving_rotation);position=&moving_position;rotation=&moving_rotation;}
    ModelCache *cache=&models[index];
    if(dl_render_pose_cache_update(transform,dynamic,position,rotation,&instance->scale,
        dl_game_model_open(g,instance),cache->hinge_x,cache->hinge_z))
        cache->bounds_center=transform_scaled_point(cache->scaled_center,cache,&transform->pose);
}
static GpuKey gpu_key(const DlGame *g,unsigned index){
    const DlModelInstance *instance=&g->level->models[index];
    assertf(instance->mesh<g->level->mesh_count,"Invalid staged RSP mesh index");
    const DlMesh *mesh=&g->level->meshes[instance->mesh];
    assertf(mesh->vertex_count>0&&mesh->vertex_count<=MAX_MESH_VERTICES&&mesh->index_count>=0&&mesh->index_count%3==0,
        "Invalid staged RSP geometry");
    GpuKey key={.mesh={.stream_key=mesh->stream_key,.vertex_count=mesh->vertex_count,.index_count=mesh->index_count,
        .animation=mesh->animation,.has_uvs=mesh->uvs!=NULL,.has_normals=mesh->normals!=NULL},.double_sided=instance->double_sided};
    if(!mesh->stream_key){key.mesh.vertices=mesh->vertices;key.mesh.indices=mesh->indices;key.mesh.uvs=mesh->uvs;key.mesh.normals=mesh->normals;}
    if(mesh->uvs&&instance->texture>=0){
        assertf(instance->texture<g->level->texture_count,"Invalid staged RSP texture index");
        key.texture_width=g->level->textures[instance->texture].width;
        key.texture_height=g->level->textures[instance->texture].height;
    }
#ifdef DL_RENDER_HYBRID
    key.packet_draw=dl_packet_candidate(instance,mesh);
#if DL_LANTERN_PATCHES == 2
    if(key.texture_width)key.packet_draw=false; /* Preserve the lab's mid-mesh binding. */
#endif
#endif
    return key;
}
static bool gpu_mesh_key_equal(const GpuMeshKey *a,const GpuMeshKey *b){
    return a->stream_key==b->stream_key&&a->vertices==b->vertices&&a->indices==b->indices&&a->uvs==b->uvs&&
        a->normals==b->normals&&a->animation==b->animation&&a->vertex_count==b->vertex_count&&
        a->index_count==b->index_count&&a->has_uvs==b->has_uvs&&a->has_normals==b->has_normals;
}
static bool gpu_key_equal(const GpuKey *a,const GpuKey *b){
#ifdef DL_RENDER_HYBRID
    /* A static and a moving copy can share mesh data, never draw commands. */
    if(a->packet_draw!=b->packet_draw)return false;
#endif
    return gpu_mesh_key_equal(&a->mesh,&b->mesh)&&a->texture_width==b->texture_width&&
        a->texture_height==b->texture_height&&a->double_sided==b->double_sided;
}
static void gpu_free_resource(GpuResource *entry){
    GpuModel *model=&entry->model;
#ifdef DL_MERIDIAN_GRADE
    free_uniform_trim(model);
#endif
#ifdef DL_MERIDIAN
    free(model->night_slots);
#endif
    for(unsigned i=0;i<model->commands_written;++i)rspq_block_free(model->commands[i]);
    free(model->commands);
#ifdef DL_GPU_PACKETS
    free(model->packets);
#endif
    for(unsigned frame=0;frame<GPU_FRAMES;++frame){
        free(model->matrices[frame]);
        for(unsigned side=0;side<2;++side)free(model->vertices[frame][side]);
    }
    if(model->mesh&&!--model->mesh->references){
        GpuMesh *shared=model->mesh;
        dl_render_batches_free(&shared->batches);free(shared->normal_groups);free(shared->representatives);
#if defined(DL_MERIDIAN_HYBRID) && defined(DL_MERIDIAN_WINDOW)
        free(shared->glass);
#endif
        free(shared->normal_data);free(shared);
    }
    memset(entry,0,sizeof *entry);
}
/* One job owns its scratch; its candidate mesh remains immutable until commit.
 * The current scene's CPU model/lighting arrays are never touched by these jobs. */
static struct {
    unsigned stage,extent_vertex,uv_batch,allocation,pack_vertex,copy_buffer,copy_offset,command_batch,command_index;
#ifdef DL_GPU_PACKETS
    unsigned packet_cursor;
#endif
#ifdef DL_RENDER_HYBRID
    DlPacketPlan plan;
#endif
    float extent;
    int16_t *uvs;
} gpu_job;
static void gpu_cancel_pending(void){
    free(gpu_job.uvs);memset(&gpu_job,0,sizeof gpu_job);
    for(unsigned i=0;i<MAX_MODELS;++i){
        gpu_resources[i].pending=false;
        if(gpu_resources[i].allocated&&!gpu_resources[i].current)gpu_free_resource(&gpu_resources[i]);
    }
    memset(gpu_pending_models,0,sizeof gpu_pending_models);gpu_pending_count=0;gpu_pending_level=NULL;gpu_preparing=false;
}
static void gpu_wait_fences(void){
    /* RSP completion is sufficient for packed vertices, palettes and command
     * blocks. RDP texture ownership is separately handled by render.c. */
    for(unsigned frame=0;frame<GPU_FRAMES;++frame)
        if(gpu_fences[frame])rspq_syncpoint_wait(gpu_fences[frame]);
}
#ifdef DL_STATIC_RUNS
static void gpu_fog_free(void){
    for(int i=0;i<MAX_MODELS;++i){
        free(gpu_fixed.fog[i].point);
        gpu_fixed.fog[i].point=NULL;
    }
}
#endif
static void gpu_release(void){
#ifdef DL_STATIC_RUNS
    gpu_fog_free();
#endif
    gpu_wait_fences();gpu_cancel_pending();
#ifdef DL_RENDER_PROJECTORS
    projector_release();
#endif
#if defined(DL_MERIDIAN_GRADE) && defined(DL_MERIDIAN_HYBRID)
    trim_patch_dispose();
#endif
    for(unsigned i=0;i<MAX_MODELS;++i)if(gpu_resources[i].allocated)gpu_free_resource(&gpu_resources[i]);
    memset(gpu_models,0,sizeof gpu_models);gpu_model_count=0;
    memset(gpu_fences,0,sizeof gpu_fences);gpu_frame=0;gpu_peak_bytes=0;
}
static size_t gpu_data_bytes(bool pending_only){
    size_t bytes=0;
    for(unsigned i=0;i<MAX_MODELS;++i)if(gpu_resources[i].model.mesh)gpu_resources[i].model.mesh->accounted=false;
    for(unsigned i=0;i<MAX_MODELS;++i){
        const GpuResource *entry=&gpu_resources[i];if(!entry->allocated||(pending_only&&!entry->pending))continue;
        const GpuModel *model=&entry->model;GpuMesh *shared=model->mesh;
        if(shared){
            if(!shared->accounted)bytes+=sizeof *shared+shared->batches.allocated_bytes+
                (shared->representatives?entry->key.mesh.vertex_count*sizeof(uint16_t):0)+
                (shared->normal_groups?entry->key.mesh.vertex_count*sizeof(uint16_t):0)+
                shared->normal_count*sizeof(DlLightingNormalGroup);
#if defined(DL_MERIDIAN_HYBRID) && defined(DL_MERIDIAN_WINDOW)
            if(!shared->accounted&&shared->glass)bytes+=glass_plan_bytes(shared);
#endif
            shared->accounted=true;
            unsigned vertex_bytes=shared->batches.vertex_count/2*sizeof(T3DVertPacked);
            unsigned bones=entry->key.mesh.animation?((const DlAnimationAsset*)entry->key.mesh.animation)->bone_count:1;
            for(unsigned frame=0;frame<GPU_FRAMES;++frame){
                if(model->matrices[frame])bytes+=bones*sizeof(T3DMat4FP);
                for(unsigned side=0;side<2;++side)if(model->vertices[frame][side])bytes+=vertex_bytes;
            }
        }
        if(model->commands)bytes+=model->command_count*sizeof *model->commands;
#ifdef DL_GPU_PACKETS
        bytes+=model->packet_bytes;
#endif
    }
    return bytes;
}
static void gpu_prepare_begin(const DlGame *g){
    assertf(!gpu_preparing&&g->level->model_count>=0&&g->level->model_count<=MAX_MODELS,"Invalid overlapping RSP preparation");
    gpu_pending_level=g->level;gpu_pending_count=(unsigned)g->level->model_count;
    gpu_prepare_index=gpu_reused=gpu_built=gpu_step_calls=0;gpu_step_max=0;gpu_preparing=true;
    memset(&gpu_job,0,sizeof gpu_job);memset(gpu_pending_models,0,sizeof gpu_pending_models);
    for(unsigned i=0;i<MAX_MODELS;++i)gpu_resources[i].pending=false;
    for(unsigned i=0;i<gpu_pending_count;++i){
        GpuKey key=gpu_key(g,i);
        for(unsigned j=0;j<MAX_MODELS;++j)if(gpu_resources[j].allocated&&gpu_resources[j].ready&&
            !gpu_resources[j].pending&&gpu_key_equal(&key,&gpu_resources[j].key)){
            gpu_resources[j].pending=true;gpu_pending_models[i]=&gpu_resources[j].model;++gpu_reused;break;
        }
        if(gpu_pending_models[i])continue;
        GpuResource *entry=NULL;
        for(unsigned j=0;j<MAX_MODELS&&!entry;++j)if(!gpu_resources[j].allocated)entry=&gpu_resources[j];
        assertf(entry,"RSP current/candidate resource union exceeds %d models",MAX_MODELS);
        entry->allocated=entry->pending=true;entry->key=key;gpu_pending_models[i]=&entry->model;++gpu_built;
    }
    unsigned union_vertices=0;
    for(unsigned i=0;i<MAX_MODELS;++i)if(gpu_resources[i].allocated)union_vertices+=(unsigned)gpu_resources[i].key.mesh.vertex_count;
    assertf(union_vertices<=MAX_VERTICES,"RSP current/candidate vertex union exceeds %d",MAX_VERTICES);
}
static GpuResource *gpu_pending_resource(unsigned index){
    /* Every candidate points to the first member of a live pool entry. */
    _Static_assert(offsetof(GpuResource,model)==0,"GpuModel must lead its resource");
    GpuResource *entry=(GpuResource *)gpu_pending_models[index];
    assertf(entry&&entry->pending,"Invalid pending RSP resource");
    return entry;
}
static bool gpu_pending_bounds(unsigned index,DlVec3 *minimum,DlVec3 *maximum){
    if(index>=gpu_pending_count)return false;
    GpuResource *resource=gpu_pending_resource(index);
    if(!resource->ready||!resource->model.mesh||!resource->model.mesh->ready)return false;
    *minimum=resource->model.mesh->minimum;*maximum=resource->model.mesh->maximum;return true;
}
static void gpu_job_quantum(const DlGame *g,GpuResource *entry,unsigned index){
    GpuModel *model=&entry->model;
    const DlMesh *mesh=&g->level->meshes[g->level->models[index].mesh];
    if(gpu_job.stage==0){
        for(unsigned i=0;i<MAX_MODELS;++i){
            GpuMesh *shared=gpu_resources[i].model.mesh;
            if(gpu_resources[i].allocated&&shared&&shared->ready&&gpu_mesh_key_equal(&shared->key,&entry->key.mesh)){
                model->mesh=shared;++shared->references;gpu_job.stage=4;return;
            }
        }
        model->mesh=calloc(1,sizeof *model->mesh);assertf(model->mesh,"Cannot allocate staged RSP mesh");
        model->mesh->references=1;model->mesh->key=entry->key.mesh;
        assertf(dl_render_batches_build(mesh,&model->mesh->batches),"Cannot batch staged RSP mesh");
        gpu_job.stage=1;return;
    }
    GpuMesh *shared=model->mesh;const DlRenderBatches *batches=&shared->batches;
    unsigned vertex_bytes=batches->vertex_count/2*sizeof(T3DVertPacked);
    unsigned sides=entry->key.double_sided?2:1;
    if(gpu_job.stage==1){
        if(mesh->animation&&mesh->normals){
            shared->normal_groups=malloc(mesh->vertex_count*sizeof(uint16_t));
            shared->representatives=malloc(mesh->vertex_count*sizeof(uint16_t));
            assertf(shared->normal_groups&&shared->representatives,"Cannot allocate staged RSP normals");
            shared->normal_count=dl_lighting_build_groups(mesh,shared->normal_groups,shared->representatives,mesh->vertex_count);
            assertf(shared->normal_count>0,"Invalid staged RSP normal groups");
        }
#ifdef DL_RENDER_HYBRID
        /* Optional UV-seam map for spinning objectives. A shared mesh
         * prepared by another role can use the no-map path, too. */
        if(!mesh->animation&&g->level->models[index].role==DL_MODEL_OBJECTIVE&&
           g->level->environment.enabled&&!g->level->stream)
            shared->representatives=malloc(mesh->vertex_count*sizeof(uint16_t));
#endif
        gpu_job.stage=2;return;
    }
    if(gpu_job.stage==2){
        if(shared->normal_count){
            shared->normal_data=malloc(shared->normal_count*sizeof(DlLightingNormalGroup));
            assertf(shared->normal_data&&dl_lighting_prepare_normals(mesh,shared->representatives,shared->normal_count,shared->normal_data),
                "Cannot prepare staged RSP normals");
#if defined(DL_MERIDIAN_HYBRID) && defined(DL_MERIDIAN_WINDOW)
            if(mesh->vertex_count==GLASS_VERTICES){
                shared->glass=glass_plan(shared);
                if(shared->glass)for(unsigned i=0;i<GLASS_POINTS;++i){
                    unsigned j=glass_source[i];
                    shared->glass->points[i]=(GlassPoint){
                        mesh->vertices[j],mesh->animation->vertex_bones[j],shared->glass->end[i]};
                }
            }
#endif
        }
        gpu_job.stage=3;return;
    }
    if(gpu_job.stage==3){
        unsigned end=gpu_job.extent_vertex+GPU_PACK_VERTICES;
        if(end>(unsigned)mesh->vertex_count)end=(unsigned)mesh->vertex_count;
        for(;gpu_job.extent_vertex<end;++gpu_job.extent_vertex){DlVec3 p=mesh->vertices[gpu_job.extent_vertex];
            assertf(isfinite(p.x)&&isfinite(p.y)&&isfinite(p.z),"Nonfinite staged RSP position");
#ifdef DL_RENDER_HYBRID
            /* Normal preparation consumed the representatives in stage 2.
             * Reuse those words for identical skinned positions across UV
             * and normal seams. A bounded search only affects the hit rate. */
            if(shared->representatives){
                unsigned v=gpu_job.extent_vertex,first=v>32?v-32:0;
                const uint8_t *bones=mesh->animation?mesh->animation->vertex_bones:NULL;
                unsigned j=first;
                for(;j<v;++j){
                    DlVec3 q=mesh->vertices[j];
                    if(p.x==q.x&&p.y==q.y&&p.z==q.z&&(!bones||bones[v]==bones[j]))break;
                }
                shared->representatives[v]=j;
            }
#endif
            if(!gpu_job.extent_vertex)shared->minimum=shared->maximum=p;
            if(p.x<shared->minimum.x)shared->minimum.x=p.x;
            if(p.y<shared->minimum.y)shared->minimum.y=p.y;
            if(p.z<shared->minimum.z)shared->minimum.z=p.z;
            if(p.x>shared->maximum.x)shared->maximum.x=p.x;
            if(p.y>shared->maximum.y)shared->maximum.y=p.y;
            if(p.z>shared->maximum.z)shared->maximum.z=p.z;
            float x=fabsf(p.x),y=fabsf(p.y),z=fabsf(p.z);
            if(x>gpu_job.extent)gpu_job.extent=x;
            if(y>gpu_job.extent)gpu_job.extent=y;
            if(z>gpu_job.extent)gpu_job.extent=z;
        }
        if(end<(unsigned)mesh->vertex_count)return;
        assertf(isfinite(gpu_job.extent),"Nonfinite staged RSP position");
        shared->packed_units=1024;while(gpu_job.extent*shared->packed_units>32760)shared->packed_units*=.5f;
        shared->ready=true;gpu_job.stage=4;return;
    }
    if(gpu_job.stage==4){
        if(entry->key.texture_width){
            if(!gpu_job.uvs){gpu_job.uvs=malloc(batches->vertex_count*2*sizeof(int16_t));assertf(gpu_job.uvs,"Cannot allocate staged RSP UV scratch");}
            if(gpu_job.uv_batch<batches->batch_count){
                DlRenderBatch batch=batches->batches[gpu_job.uv_batch];unsigned offset=batch.vertex_offset;batch.vertex_offset=0;
                DlRenderBatches one={.batches=&batch,.vertices=batches->vertices+offset,.batch_count=1,.vertex_count=batch.vertex_count};
                DlTexturePackError error;
                bool valid=dl_render_texture_pack_ex(mesh,&one,entry->key.texture_width,entry->key.texture_height,gpu_job.uvs+offset*2,&error);
                assertf(valid,"RSP texture packing model=%u batch=%u: %s; split excessive UV spans",index,gpu_job.uv_batch,dl_render_texture_pack_status_name(error.status));
                ++gpu_job.uv_batch;return;
            }
        }
        gpu_job.stage=5;return;
    }
    if(gpu_job.stage==5){
        unsigned frame=gpu_job.allocation/(sides+1),part=gpu_job.allocation%(sides+1);
        if(!part){
            unsigned bones=mesh->animation?mesh->animation->bone_count:1;
            model->matrices[frame]=memalign(16,bones*sizeof(T3DMat4FP));assertf(model->matrices[frame],"Cannot allocate staged RSP palette");
            model->color_state[frame]=-1;
        }else{
            model->vertices[frame][part-1]=memalign(16,vertex_bytes);assertf(model->vertices[frame][part-1],"Cannot allocate staged RSP vertices");
        }
        if(++gpu_job.allocation==GPU_FRAMES*(sides+1))gpu_job.stage=6;
        return;
    }
    if(gpu_job.stage==6){
#ifdef DL_MERIDIAN
        if(!gpu_job.pack_vertex&&!mesh->animation){
            model->night_slots=malloc(batches->vertex_count*sizeof(*model->night_slots));
            assertf(model->night_slots,"Cannot allocate chamber corner map");
        }
#endif
        unsigned end=gpu_job.pack_vertex+GPU_PACK_VERTICES;if(end>batches->vertex_count)end=batches->vertex_count;
        for(;gpu_job.pack_vertex<end;++gpu_job.pack_vertex){
            unsigned v=gpu_job.pack_vertex;T3DVertPacked *pair=&model->vertices[0][0][v/2];
            if(!(v&1))memset(pair,0,sizeof *pair);
#ifdef DL_MERIDIAN
            if(model->night_slots){
                DlRenderVertexRef ref=batches->vertices[v];
                int c=0;
                while(c<2&&mesh->indices[ref.triangle_index*3+c]!=ref.source_vertex)++c;
                model->night_slots[v]=6*ref.triangle_index+c;
            }
#endif
            DlVec3 p=mesh->vertices[batches->vertices[v].source_vertex];int16_t *position=v&1?pair->posB:pair->posA;
            position[0]=(int16_t)roundf(p.x*shared->packed_units);position[1]=(int16_t)roundf(p.y*shared->packed_units);position[2]=(int16_t)roundf(p.z*shared->packed_units);
            if(gpu_job.uvs){int16_t *uv=v&1?pair->stB:pair->stA;uv[0]=gpu_job.uvs[v*2];uv[1]=gpu_job.uvs[v*2+1];}
        }
        if(end==batches->vertex_count){gpu_job.stage=7;gpu_job.copy_buffer=1;}return;
    }
    if(gpu_job.stage==7){
        if(gpu_job.copy_buffer<GPU_FRAMES*sides){
            unsigned frame=gpu_job.copy_buffer/sides,side=gpu_job.copy_buffer%sides;
            unsigned bytes=vertex_bytes-gpu_job.copy_offset;if(bytes>GPU_COPY_BYTES)bytes=GPU_COPY_BYTES;
            memcpy((uint8_t*)model->vertices[frame][side]+gpu_job.copy_offset,(uint8_t*)model->vertices[0][0]+gpu_job.copy_offset,bytes);
            gpu_job.copy_offset+=bytes;if(gpu_job.copy_offset==vertex_bytes){gpu_job.copy_offset=0;++gpu_job.copy_buffer;}return;
        }
#ifdef DL_MERIDIAN_HYBRID
        if(hybrid_eligible(&g->level->models[index],mesh)){
            gpu_job.packet_cursor=hybrid_allocate(model,mesh,batches);
        }
#elif defined(DL_RENDER_HYBRID)
        if(entry->key.packet_draw){
            DlPacketPlan *plan=&gpu_job.plan;
            if(!dl_packet_plan_step(plan,mesh,batches))return;
            unsigned headers=dl_packet_headers(plan->count);
            if(dl_packet_budget(plan->count,batches,GPU_COMMAND_INDICES))
                model->packets=memalign(16,headers+plan->bytes);
            if(model->packets){
                model->command_count=plan->count;
                model->packet_bytes=headers+plan->bytes;
                gpu_job.packet_cursor=headers;
            }
        }
#endif
#ifdef DL_GPU_PACKETS
        if(!model->packets)
#endif
            for(unsigned b=0;b<batches->batch_count;++b)model->command_count+=(batches->batches[b].index_count+GPU_COMMAND_INDICES-1)/GPU_COMMAND_INDICES;
#ifdef DL_MERIDIAN
        if(!strcmp(g->level->models[index].id,"body-pier-shade")){
            model->command_count+=7;
            assertf(model->command_count<=sizeof pier_control,"Pier command overflow");
#ifdef DL_MERIDIAN_HYBRID
            memset(hybrid_piers,0,sizeof hybrid_piers);
#endif
        }
#endif
#if DL_LANTERN_PATCHES == 2
        if(entry->key.texture_width){
            assertf(mesh->index_count==2*LAB_HALF_INDICES,"Expected Lantern Lab wall grid");
            ++model->command_count; /* At most one block straddles the seam. */
            lab_upper_command=0;
        }
#endif
        model->commands=calloc(model->command_count,sizeof *model->commands);assertf(model->commands||!model->command_count,"Cannot allocate staged RSP command table");
        gpu_job.stage=8;return;
    }
    if(gpu_job.stage==8){
        if(gpu_job.command_batch<batches->batch_count){
            const DlRenderBatch *batch=&batches->batches[gpu_job.command_batch];
#ifdef DL_GPU_PACKETS
            if(model->packets){
                gpu_job.command_index+=hybrid_record(model,mesh,batch,gpu_job.command_index,&gpu_job.packet_cursor);
                if(gpu_job.command_index==batch->index_count){gpu_job.command_index=0;++gpu_job.command_batch;}
                return;
            }
#endif
            unsigned end=gpu_job.command_index+GPU_COMMAND_INDICES;if(end>batch->index_count)end=batch->index_count;
            bool load_group=!gpu_job.command_index;
#ifdef DL_MERIDIAN
            if(!strcmp(g->level->models[index].id,"body-pier-shade")){
                unsigned lamp=pier_fixture(mesh,batch->index_offset+gpu_job.command_index);
                /* A detailed pier replaces its resident commands. The next
                 * pier must reload any batch that straddled that boundary. */
                if(!load_group&&lamp!=pier_control[model->commands_written-1])load_group=true;
                assertf(model->commands_written<model->command_count,"Unexpected pier split");
                pier_control[model->commands_written]=lamp;
                for(unsigned n=gpu_job.command_index+3;n<end;n+=3)
                    if(pier_fixture(mesh,batch->index_offset+n)!=lamp){end=n;break;}
#ifdef DL_MERIDIAN_HYBRID
                hybrid_record_pier(mesh,lamp,batch->index_offset+gpu_job.command_index,end-gpu_job.command_index);
#endif
            }
#endif
#if DL_LANTERN_PATCHES == 2
            if(entry->key.texture_width){
                unsigned first=batch->index_offset+gpu_job.command_index;
                if(first==LAB_HALF_INDICES)lab_upper_command=model->commands_written;
                if(first<LAB_HALF_INDICES&&batch->index_offset+end>LAB_HALF_INDICES)
                    end=LAB_HALF_INDICES-batch->index_offset;
            }
#endif
            rspq_block_begin();
            if(load_group)for(unsigned n=0;n<batch->group_count;++n){
                const DlRenderBatchGroup *group=&batches->groups[batch->group_offset+n];
#ifdef DL_MERIDIAN
                /* Rigid receivers share a modelview across batches and
                 * materials. Only a skinned batch changes bones here. */
                if(mesh->animation)
#endif
                    t3d_matrix_set(t3d_segment_address(T3D_SEGMENT_2,(void*)(group->bone*sizeof(T3DMat4FP))),false);
                t3d_vert_load(t3d_segment_address(T3D_SEGMENT_1,(void*)((batch->vertex_offset+group->vertex_start)/2*sizeof(T3DVertPacked))),group->vertex_start,group->vertex_count);
            }
#ifdef DL_GPU_PRELIT
            t3d_tri_draw_inline(batches->indices+batch->index_offset+gpu_job.command_index,
                                end-gpu_job.command_index);
#else
            for(unsigned n=gpu_job.command_index;n<end;n+=3){const uint8_t *idx=&batches->indices[batch->index_offset+n];t3d_tri_draw(idx[0],idx[1],idx[2]);}
#endif
            t3d_tri_sync();model->commands[model->commands_written++]=rspq_block_end();
            gpu_job.command_index=end;if(end==batch->index_count){gpu_job.command_index=0;++gpu_job.command_batch;}return;
        }
#if DL_LANTERN_PATCHES == 2
        if(entry->key.texture_width){
            assertf(lab_upper_command&&lab_upper_command<model->commands_written,"Missing wall patch");
            model->command_count=model->commands_written;
        }
#endif
#ifdef DL_MERIDIAN
        if(!strcmp(g->level->models[index].id,"body-pier-shade"))
            model->command_count=model->commands_written;
#endif
#ifdef DL_GPU_PACKETS
        assertf(gpu_job.packet_cursor==model->packet_bytes,"Incomplete static packet storage");
#endif
        free(gpu_job.uvs);memset(&gpu_job,0,sizeof gpu_job);entry->ready=true;
    }
}
static bool gpu_prepare_step(const DlGame *g,uint32_t tick_budget){
    assertf(gpu_preparing&&g->level==gpu_pending_level,"Wrong staged RSP scene");
    uint32_t start=TICKS_READ();
    do{
        while(gpu_prepare_index<gpu_pending_count&&gpu_pending_resource(gpu_prepare_index)->ready)++gpu_prepare_index;
        if(gpu_prepare_index==gpu_pending_count)break;
        /* The ordinary frame loop primes music before each bounded job.
         * Synchronous initial loading still needs its own polling. */
        if(gpu_initial_prepare)prepare_audio(g);
        gpu_job_quantum(g,gpu_pending_resource(gpu_prepare_index),gpu_prepare_index);
    }while((uint32_t)(TICKS_READ()-start)<tick_budget);
    while(gpu_prepare_index<gpu_pending_count&&gpu_pending_resource(gpu_prepare_index)->ready)++gpu_prepare_index;
    bool ready=gpu_prepare_index==gpu_pending_count;
    if(ready&&!gpu_initial_prepare){
        /* Count the union and next view while the candidate is immutable.
         * Leave a tail of the preparation slice for both scans. A cancelled
         * candidate never updates the published peak. Shared meshes are
         * counted once per view, even if their first owner is retiring. */
        if(tick_budget>=TICKS_PER_SECOND/1000&&
           (uint32_t)(TICKS_READ()-start)>tick_budget-tick_budget/4)ready=false;
        else{
            gpu_staged_union_bytes=gpu_data_bytes(false);
            gpu_staged_view_bytes=gpu_data_bytes(true);
        }
    }
    uint32_t elapsed=TICKS_READ()-start;if(elapsed>gpu_step_max)gpu_step_max=elapsed;++gpu_step_calls;
    return ready;
}
#ifdef DL_STATIC_RUNS
/* A level camera assigns exactly the same depth to all vertical edges
 * sharing XZ. Store one world pair per column and one byte per packed
 * corner. Pitched views and large meshes keep the general 3D path. */
static void gpu_fog_map(unsigned i,const DlMesh *mesh){
    unsigned n=mesh->vertex_count;
    if(n>256||mesh->stream_key)return;
    const DlRenderBatches *batches=&gpu_models[i]->mesh->batches;
    const DlVec3 *points=world_vertices+models[i].vertex_start;
    FogPoint unique[256];
    uint8_t index[256];
    unsigned count=0;
    for(unsigned v=0;v<n;++v){
        unsigned j=0;
        for(;j<count;++j)if(unique[j].x==points[v].x&&unique[j].z==points[v].z)break;
        if(j==count)unique[count++]=(FogPoint){points[v].x,points[v].z};
        index[v]=j;
    }
    FogMap *map=&gpu_fixed.fog[i];
    map->point=malloc(count*sizeof(FogPoint)+batches->vertex_count);
    if(!map->point)return;
    gpu_fixed.fog_bytes+=count*sizeof(FogPoint)+batches->vertex_count;
    map->count=count;
    memcpy(map->point,unique,count*sizeof(FogPoint));
    map->slot=(uint8_t *)(map->point+count);
    for(unsigned k=0;k<batches->vertex_count;++k)map->slot[k]=index[batches->vertices[k].source_vertex];
}
#endif
static void gpu_prepare_commit(const DlGame *g){
    assertf(gpu_preparing&&g->level==gpu_pending_level&&gpu_prepare_index==gpu_pending_count,"Incomplete staged RSP publication");
    size_t union_bytes=gpu_initial_prepare?gpu_data_bytes(false):gpu_staged_union_bytes;
    if(union_bytes>gpu_peak_bytes)gpu_peak_bytes=union_bytes;
    gpu_wait_fences();
    memcpy(gpu_models,gpu_pending_models,sizeof gpu_models);gpu_model_count=gpu_pending_count;
    unsigned retired=0,batches=0,loads=0;
    for(unsigned i=0;i<MAX_MODELS;++i){GpuResource *entry=&gpu_resources[i];
        if(entry->pending){entry->current=true;entry->pending=false;entry->model.transform.valid=false;
            for(unsigned frame=0;frame<GPU_FRAMES;++frame){entry->model.color_state[frame]=-1;entry->model.color_fog[frame]=false;}}
        else if(entry->allocated){gpu_free_resource(entry);++retired;}
    }
    for(unsigned i=0;i<gpu_model_count;++i){const DlModelInstance *instance=&g->level->models[i];const DlMesh *mesh=&g->level->meshes[instance->mesh];
        gpu_update_pose(g,(int)i,instance->role==DL_MODEL_GUARD||instance->role==DL_MODEL_OBJECTIVE||mesh->animation);
#ifdef DL_RENDER_HYBRID
        /* A reused stream resource may have a different placement this time. */
        GpuModel *packet_model=gpu_models[i];
        packet_model->packet_translation=packet_model->packets&&dl_packet_translation(instance,packet_model->mesh->packed_units);
#endif
#ifdef DL_MERIDIAN
        GpuModel *model=gpu_models[i];
        model->room_pose=instance->role==DL_MODEL_STATIC&&!mesh->animation&&model->mesh->packed_units==1024&&
            instance->position.x==0&&instance->position.y==0&&instance->position.z==0&&
            instance->rotation.x==0&&instance->rotation.y==0&&instance->rotation.z==0&&
            instance->scale.x==1&&instance->scale.y==1&&instance->scale.z==1;
        model->permanent=model->room_pose&&instance->id&&!strncmp(instance->id,"body-",5);
#endif
        batches+=gpu_models[i]->mesh->batches.batch_count;loads+=gpu_models[i]->mesh->batches.vertex_count;}
#ifdef DL_MERIDIAN_GRADE
#ifdef DL_MERIDIAN_HYBRID
    trim_patch_dispose();
#endif
    prepare_uniform_trim(g);
#ifdef DL_MERIDIAN_HYBRID
    trim_patch_prepare(g);
#endif
#endif
#ifdef DL_GPU_PACKETS
    unsigned packet_models=0,packets=0,faces=0,packet_bytes=0;
    for(unsigned i=0;i<gpu_model_count;++i){
        const GpuModel *m=gpu_models[i];
        if(!m->packets)continue;
        assertf(m->commands_written==m->command_count,"Incomplete static packet set");
#ifdef DL_MERIDIAN_HYBRID
        assertf(m->room_pose,"Invalid static packet pose");
#endif
        ++packet_models;
        packets+=m->command_count;
        packet_bytes+=m->packet_bytes;
        faces+=m->mesh->batches.index_count/3;
    }
    debugf("DL64 hybrid_ready models=%u packets=%u triangles=%u packet_bytes=%u\n",
           packet_models,packets,faces,packet_bytes);
#endif
#ifdef DL_STATIC_RUNS
    gpu_fog_free();
    memset(&gpu_fixed,0,sizeof gpu_fixed);
    if(!g->level->stream&&g->level->environment.enabled&&!multiple_doors){
        for(unsigned i=0;i<gpu_model_count;){
            if(!gpu_run_candidate(g,i)){++i;continue;}
            unsigned first=i;
            do{
                const DlModelInstance *instance=&g->level->models[i];
                gpu_fog_map(i,&g->level->meshes[instance->mesh]);
                const DlRoomPacket *box=gpu_models[i]->packets;
                DlVec3 mid=models[i].scaled_center;
                gpu_fixed.centered[i]=mid.x>=box->lo.x&&mid.x<=box->hi.x&&
                    mid.y>=box->lo.y&&mid.y<=box->hi.y&&mid.z>=box->lo.z&&mid.z<=box->hi.z;
                int t=instance->texture;
                gpu_fixed.texture[i]=g->level->meshes[instance->mesh].uvs&&t>=0&&t<g->level->texture_count?t:-1;
                ++i;
            }while(i<gpu_model_count&&i-first<16&&gpu_run_candidate(g,i));
            gpu_fixed.end[first]=i;
        }
    }
#endif
    size_t bytes=gpu_initial_prepare?gpu_data_bytes(false):gpu_staged_view_bytes;
#ifdef DL_RENDER_PROJECTORS
    bytes+=projector_prepare(g->level);
    if(bytes>gpu_peak_bytes)gpu_peak_bytes=bytes;
#endif
#ifdef DL_STATIC_RUNS
    bytes+=gpu_fixed.fog_bytes;
    if(bytes>gpu_peak_bytes)gpu_peak_bytes=bytes;
#endif
    debugf("DL64 rsp_cache reused=%u built=%u retired=%u models=%u data_bytes=%lu peak_data_bytes=%lu step_calls=%u max_step_ticks=%lu ticks_per_second=%lu scope=packed_data_excluding_rsp_blocks\n",
        gpu_reused,gpu_built,retired,gpu_model_count,(unsigned long)bytes,(unsigned long)gpu_peak_bytes,gpu_step_calls,(unsigned long)gpu_step_max,(unsigned long)TICKS_PER_SECOND);
    debugf("DL64 rsp_ready backend=tiny3d buffers=%d cache_vertices=70 batches=%u vertex_loads=%u data_bytes=%lu units_per_meter=64 pose_cache_bytes=%u\n",
        GPU_FRAMES,batches,loads,(unsigned long)bytes,(unsigned)(sizeof(DlRenderPoseCache)*MAX_MODELS));
    memset(gpu_pending_models,0,sizeof gpu_pending_models);gpu_pending_count=0;gpu_pending_level=NULL;gpu_preparing=false;
}
static void gpu_prepare(const DlGame *g){
    gpu_initial_prepare=true;
    gpu_prepare_begin(g);while(!gpu_prepare_step(g,TICKS_PER_SECOND)){}gpu_prepare_commit(g);
    gpu_initial_prepare=false;
}
#if defined(DL_MERIDIAN_HYBRID) && defined(DL_MERIDIAN_WINDOW)
#include "meridian_watch_light.inc"
#endif

static void gpu_actor_colors(const DlGame *g,int index,const ModelPose *pose){
    DlProfileMark mark=dl_profile_mark();
    const DlModelInstance *model=&g->level->models[index];
    const DlMesh *mesh=&g->level->meshes[model->mesh];
    const GpuMesh *shared=gpu_models[index]->mesh;
    DlVec3 lower=pose->position,upper=lower;lower.y+=0.65f;upper.y+=1.35f;
    DlScalarLighting scalar={0};DlLightingColor body={0};
    bool night=g->level->environment.enabled;
    if(night){
        DlVec3 light=mul(add(dl_surface_light(g,lower,(DlVec3){0,1,0}),dl_surface_light(g,upper,(DlVec3){0,1,0})),0.5f);
#ifdef DL_MERIDIAN
        /* The two sky-facing probes miss light from below the belt. */
        light=add(light,mul(g->lantern.color,.285f*g->lantern.intensity));
#endif
        color_t color=night_color(g,model,light);body=(DlLightingColor){color.r,color.g,color.b,color.a};
    }else dl_lighting_scalar_prepare(g,model,0.5f*(dl_visibility(g,lower)+dl_visibility(g,upper)),&scalar);
    gpu_probe_ticks+=animation_elapsed_ticks(mark);mark=dl_profile_mark();
    DlAnimMatrix normals[DL_ANIMATION_MAX_BONES];
    const DlAnimMatrix *normal_palette=normals;
#if defined(DL_MERIDIAN) || defined(DL_RENDER_HYBRID)
    /* Unit scale equals its inverse. The world joints
     * just composed for this model have the same 3x3 products in the
     * same order. Both normal lighting and glass ignore translation. */
    if(model->role==DL_MODEL_GUARD&&model->scale.x==1&&model->scale.y==1&&model->scale.z==1)
        normal_palette=gpu_world_palette;
    else
#endif
    {
        for(int b=0;b<mesh->animation->bone_count;++b)
            dl_render_normal_matrix(&normals[b],model->scale,pose->sine,pose->cosine,pose->door_open,&animation_skin[b]);
    }
#if defined(DL_MERIDIAN_HYBRID) && defined(DL_MERIDIAN_WINDOW)
    GlassPlan *plan=shared->glass;
    if(plan)plan->prepared=false;
    if(plan&&night&&!model->double_sided&&normal_palette==gpu_world_palette&&
       meridian_moon_mode!=0&&glass_in_range(mesh,pose->position)){
        watch_normals(shared,mesh->animation->bone_count,pose->position,body);
        watch_project(plan);
        glass_active=true;
    }else
#endif
    {
        if(night)dl_lighting_night_groups(body,shared->normal_data,shared->normal_count,normal_palette,mesh->animation->bone_count,model->scale,model->double_sided,gpu_group_colors);
        else dl_lighting_scalar_groups(&scalar,shared->normal_data,shared->normal_count,normal_palette,mesh->animation->bone_count,model->scale,model->double_sided,gpu_group_colors);
#ifdef DL_MERIDIAN_WINDOW
        glass_active=meridian_moon_mode!=0&&glass_pose(mesh,shared,pose->position,normal_palette);
#endif
    }
#ifdef DL_MERIDIAN_WINDOW
    moon_limb_pose(mesh->animation,model_enemy(g,model));
#endif
    gpu_normal_ticks+=animation_elapsed_ticks(mark);
}
#ifdef DL_MERIDIAN
#include "meridian_archive_props.inc"
#include "meridian_metal.inc"
#endif
#ifdef DL_MERIDIAN_GRADE
#include "meridian_eclipse.h"
typedef struct { uint8_t r[256],g[256],b[256]; } TrimRamp;

static const TrimRamp *gpu_trim_ramp(unsigned strength){
    /* All static trim uses the same strength in a frame. Each channel is
     * independent, so one grey ramp reproduces both rounds of the grade. */
    static TrimRamp ramps[4];
    static bool cached[4];
    TrimRamp *ramp=&ramps[strength-1];
    if(!cached[strength-1]){
        for(unsigned i=0;i<256;++i){
            uint32_t rgba=dl_eclipse_mix_rgba(i*0x01010100u,DL_MERIDIAN_GRADE,strength);
            ramp->r[i]=rgba>>24;ramp->g[i]=rgba>>16;ramp->b[i]=rgba>>8;
        }
        cached[strength-1]=true;
    }
    return ramp;
}

static inline uint32_t gpu_trim_color(const TrimRamp *ramp,const uint8_t *rgba){
    return (uint32_t)ramp->r[rgba[0]]<<24|(uint32_t)ramp->g[rgba[1]]<<16|
           (uint32_t)ramp->b[rgba[2]]<<8|rgba[3];
}
#include "meridian_trim.inc"

#include "meridian_trim_patch.inc"

#endif
#ifdef DL_RENDER_HYBRID
/* An unanimated objective uses the same up-facing probe for every corner
 * and side. Spin affects its fog depth but not the position of the probe. */
static bool gpu_flat_objective(const DlGame *g,int index){
    const DlModelInstance *model=&g->level->models[index];
    return model->role==DL_MODEL_OBJECTIVE&&g->level->environment.enabled&&!gpu_metal(g,index)&&
           !g->level->stream&&!model->loot_highlight&&!g->level->meshes[model->mesh].animation&&
           !inline_lighting(g,index);
}

static inline uint8_t gpu_fog_depth(float depth,float start,float range){
    if(depth<=start)return 255;
    float f=clampf((depth-start)/range,0,1);
    return (uint8_t)(int)(255*(1-f));
}

static inline uint8_t gpu_fog_alpha(DlVec3 p,const Camera *camera,float start,float range){
    return gpu_fog_depth(dot(sub(p,camera->eye),camera->forward),start,range);
}

/* Preserve the original matrix-point, subtract, dot evaluation order.
 * Folding eye/forward into the matrix can move a value across an alpha
 * boundary. A level camera has no Y term, so omit that row entirely. */
static inline float gpu_fog_coord(const float *row,DlVec3 p){
    return row[0]*p.x+row[1]*p.y+row[2]*p.z+row[3];
}
static void gpu_guard_alpha(uint8_t *alpha,const DlMesh *mesh,const GpuMesh *shared,
                            const Camera *camera,float start,float range){
    const uint8_t *bones=mesh->animation->vertex_bones;
    const DlVec3 eye=camera->eye,fwd=camera->forward;
    for(int v=0;v<mesh->vertex_count;++v){
        int j=shared->representatives[v];
        if(j!=v){alpha[v]=alpha[j];continue;}
        const float *m=gpu_world_palette[bones[v]].m;
        DlVec3 p=mesh->vertices[v];
        float depth=(gpu_fog_coord(m,p)-eye.x)*fwd.x;
        if(fwd.y!=0)depth+=(gpu_fog_coord(m+4,p)-eye.y)*fwd.y;
        depth+=(gpu_fog_coord(m+8,p)-eye.z)*fwd.z;
        alpha[v]=gpu_fog_depth(depth,start,range);
    }
}

/* The night combiner uses vertex alpha for fog. Quantize once per source
 * position before duplicating it over packed seams and back faces. A rigid
 * model with a valid light revision already owns the correct RGB. */
static void gpu_upload_night(const DlGame *g,int index,unsigned frame,bool grouped,
                             bool objective,bool fog,const Camera *camera){
    const DlModelInstance *instance=&g->level->models[index];
    const DlMesh *mesh=&g->level->meshes[instance->mesh];
    GpuModel *model=gpu_models[index];
    const GpuMesh *shared=model->mesh;
    const DlRenderVertexRef *refs=shared->batches.vertices;
    unsigned pairs=shared->batches.vertex_count/2;
    uint8_t *alpha=(uint8_t *)gpu_vertex_fog;
    uint32_t body=0;
    if(objective){
#ifndef DL_LANTERN_LAB
        /* build_cache evaluates both door states via light_model even for
         * objectives excluded from the bake. In an immutable room these
         * are the identical fixed-position colors. */
        if(!multiple_doors&&mesh->index_count>=3)
            body=gpu_color(night_colors[g->door_open][models[index].triangle_start].front[0]);
        else
#endif
        {
            DlVec3 light=dl_surface_light(g,instance->position,(DlVec3){0,1,0});
            body=gpu_color(night_color(g,instance,light));
        }
    }
    if(fog){
        float start=g->level->environment.fog_near,range=g->level->environment.fog_far-start;
        if(grouped){
            gpu_guard_alpha(alpha,mesh,shared,camera,start,range);
        }else if(objective){
            /* Use the same scaled Euler path as transform_model_vertices.
             * Only the fog calculation consumes these world positions. */
            for(int v=0;v<mesh->vertex_count;++v){
                int j=shared->representatives?shared->representatives[v]:v;
                if(j!=v){alpha[v]=alpha[j];continue;}
                DlVec3 p=mesh->vertices[v];
                if(mesh->stream_key)p=add(p,instance->position);
                else{
                    p.x*=instance->scale.x;p.y*=instance->scale.y;p.z*=instance->scale.z;
                    p=transform_scaled_point(p,&models[index],&model->transform.pose);
                }
                alpha[v]=gpu_fog_alpha(p,camera,start,range);
            }
        }else{
            const DlVec3 *points=world_vertices+models[index].vertex_start;
            for(int v=0;v<mesh->vertex_count;++v){
                DlVec3 p=mesh->stream_key?add(mesh->vertices[v],instance->position):points[v];
                alpha[v]=gpu_fog_alpha(p,camera,start,range);
            }
        }
    }
    for(unsigned side=0;side<1u+instance->double_sided;++side){
        T3DVertPacked *out=model->vertices[frame][side];
        if(!fog){
            for(unsigned p=0;p<pairs;++p)out[p].rgbaA=out[p].rgbaB=body;
        }else if(grouped){
            for(unsigned p=0;p<pairs;++p){
                unsigned a=refs[2*p].source_vertex,b=refs[2*p+1].source_vertex;
                out[p].rgbaA=(gpu_colors.words[shared->normal_groups[a]][side]&~255u)|alpha[a];
                out[p].rgbaB=(gpu_colors.words[shared->normal_groups[b]][side]&~255u)|alpha[b];
            }
        }else{
            for(unsigned p=0;p<pairs;++p){
                unsigned a=refs[2*p].source_vertex,b=refs[2*p+1].source_vertex;
                out[p].rgbaA=((objective?body:out[p].rgbaA)&~255u)|alpha[a];
                out[p].rgbaB=((objective?body:out[p].rgbaB)&~255u)|alpha[b];
            }
        }
        data_cache_hit_writeback(out,pairs*sizeof *out);
    }
}
#endif

#ifdef DL_RENDER_HYBRID
__attribute__((noinline))
#endif
static void gpu_update_colors(const DlGame *g,int index,unsigned frame,bool grouped,float highlight,bool fog,const Camera *camera){
    DlProfileMark mark=dl_profile_mark();
    const DlModelInstance *instance=&g->level->models[index];
    const DlMesh *mesh=&g->level->meshes[instance->mesh];
    const ModelCache *cache=&models[index];GpuModel *model=gpu_models[index];
    const DlRenderBatches *batches=&model->mesh->batches;
#ifdef DL_RENDER_HYBRID
    bool objective=gpu_flat_objective(g,index);
    bool cached_rgb=!multiple_doors&&!mesh->animation&&
                    (instance->role==DL_MODEL_STATIC||instance->role==DL_MODEL_DOOR)&&
                    model->color_state[frame]!=-1&&model->color_state[frame]==(int)dl_game_lighting_revision(g);
    if(objective||(fog&&g->level->environment.enabled&&!instance->loot_highlight&&(grouped||cached_rgb)&&!gpu_metal(g,index))){
        gpu_upload_night(g,index,frame,grouped,objective,fog,camera);
        goto colors_ready;
    }
#endif
    if(fog){
        /* Preserve scalar scenes' fog-before-texture and 80% cap. Only models
         * intersecting the fog range need this compatibility work. A future
         * RSP RGB-fog vertex effect can remove these distant depth queries. */
        for(int v=0;v<mesh->vertex_count;++v){
            DlVec3 p=grouped?dl_render_matrix_point(&gpu_world_palette[mesh->animation->vertex_bones[v]],mesh->vertices[v]):
                mesh->stream_key?add(mesh->vertices[v],instance->position):world_vertices[cache->vertex_start+v];
            float depth=dot(sub(p,camera->eye),camera->forward);
            gpu_vertex_fog[v]=g->level->environment.enabled?
                clampf((depth-g->level->environment.fog_near)/(g->level->environment.fog_far-g->level->environment.fog_near),0,1):clampf((depth-8)/42,0,0.80f);
        }
    }
    for(int side=0;side<(instance->double_sided?2:1);++side){
        T3DVertPacked *packed=model->vertices[frame][side];
#ifdef DL_MERIDIAN
        if(model->night_slots&&index!=ARCHIVE_FIRE&&highlight==0&&!model->lantern_lift[frame]&&
           !fog&&g->level->environment.enabled&&!inline_lighting(g,index)){
            /* Model-local corners are immutable. Only the source RGBA words
             * change, and the frame fence protects this DMA destination. */
            const uint8_t *base=(const uint8_t*)&night_colors[g->door_open][cache->triangle_start]+12*side;
#ifdef DL_MERIDIAN_HYBRID
            /* The night cache is malloc-aligned, with a 24-byte triangle
             * stride and four-byte corners. Keep RGBA transfers word-wide. */
            base=__builtin_assume_aligned(base,4);
#endif
#ifdef DL_MERIDIAN_GRADE
            if(model->trim_strength[frame]){
                const TrimRamp *ramp=gpu_trim_ramp(model->trim_strength[frame]);
                for(unsigned pair=0;pair<batches->vertex_count/2;++pair){
                    packed[pair].rgbaA=gpu_trim_color(ramp,base+4*model->night_slots[2*pair]);
                    packed[pair].rgbaB=gpu_trim_color(ramp,base+4*model->night_slots[2*pair+1]);
                }
            }else
#endif
            {
                for(unsigned pair=0;pair<batches->vertex_count/2;++pair){
                    memcpy(&packed[pair].rgbaA,base+4*model->night_slots[2*pair],4);
                    memcpy(&packed[pair].rgbaB,base+4*model->night_slots[2*pair+1],4);
                }
            }
            data_cache_hit_writeback(packed,batches->vertex_count/2*sizeof(T3DVertPacked));continue;
        }
#endif
        if(grouped&&highlight==0&&!fog&&!gpu_metal(g,index)){
#ifdef DL_MERIDIAN_WINDOW
            if(glass_active){
#ifdef DL_MERIDIAN_HYBRID
                GlassPlan *plan=model->mesh->glass;
                if(plan){
                    if(!plan->prepared)glass_colors(plan,gpu_colors.words,side);
                    for(unsigned pair=0;pair<batches->vertex_count/2;++pair){
                        packed[pair].rgbaA=plan->colors[plan->slot[2*pair]];
                        packed[pair].rgbaB=plan->colors[plan->slot[2*pair+1]];
                    }
                }else
#endif
                for(unsigned v=0;v<batches->vertex_count;++v){
                    unsigned src=batches->vertices[v].source_vertex,group=model->mesh->normal_groups[src];
                    uint32_t rgba=glass_highlight(gpu_colors.words[group][side],src,group);
                    if(v&1)packed[v/2].rgbaB=rgba;else packed[v/2].rgbaA=rgba;
                }
                data_cache_hit_writeback(packed,batches->vertex_count/2*sizeof(T3DVertPacked));continue;
            }
#endif
            /* Avoid unpacking/repacking channels for every UV seam. */
            for(unsigned pair=0;pair<batches->vertex_count/2;++pair){
                unsigned a=batches->vertices[pair*2].source_vertex,b=batches->vertices[pair*2+1].source_vertex;
                packed[pair].rgbaA=gpu_colors.words[model->mesh->normal_groups[a]][side];
                packed[pair].rgbaB=gpu_colors.words[model->mesh->normal_groups[b]][side];
            }
            data_cache_hit_writeback(packed,batches->vertex_count/2*sizeof(T3DVertPacked));continue;
        }
        for(unsigned v=0;v<batches->vertex_count;++v){
            DlRenderVertexRef ref=batches->vertices[v];color_t color;
#ifdef DL_MERIDIAN
            if(index==ARCHIVE_FIRE&&archive_rims[ref.source_vertex]){
                /* Scale from the original height, after the vertex-buffer fence. */
                float y=mesh->vertices[ref.source_vertex].y;
                float rim=mesh->vertices[archive_rims[ref.source_vertex]-1].y;
                unsigned level=dl_archive.levels[archive_wick_lamp[ref.source_vertex]];
                if(level<4)y=rim+(y-rim)*(.25f*level);
                int16_t *position=v&1?packed[v/2].posB:packed[v/2].posA;
                position[1]=(int16_t)roundf(y*model->mesh->packed_units);
            }
#endif
            if(grouped){
                DlLightingPair pair=gpu_group_colors[model->mesh->normal_groups[ref.source_vertex]];
                color=gpu_native(side?pair.back:pair.front);
#ifdef DL_MERIDIAN_WINDOW
                if(glass_active){
                    unsigned src=ref.source_vertex,group=model->mesh->normal_groups[src];
                    uint32_t rgba=glass_tint(gpu_color(color),src,group);
                    color=(color_t){rgba>>24,rgba>>16,rgba>>8,rgba};
                }
#endif
            }else if(g->level->environment.enabled){
                int corner=0;while(corner<2&&mesh->indices[ref.triangle_index*3+corner]!=ref.source_vertex)++corner;
                if(inline_lighting(g,index)){
                    const uint8_t *rgba=instance->baked_colors[g->door_open]+ref.triangle_index*24+side*12+corner*4;
                    color=(color_t){rgba[0],rgba[1],rgba[2],rgba[3]};
                }else{
                    const NightColors *colors=&night_colors[g->door_open][cache->triangle_start+ref.triangle_index];
                    color=side?colors->back[corner]:colors->front[corner];
                }
            }else if(mesh->normals){
                VertexColors pair=smooth_colors[cache->smooth_start+ref.source_vertex];color=side?pair.back:pair.front;
            }else{
                FaceCache face=faces[cache->triangle_start+ref.triangle_index];color=side?face.back:face.front;
            }
#ifdef DL_MERIDIAN
            if(model->lantern_lift[frame]){
                unsigned lift=model->lantern_lift[frame];
                color.r+=((255-color.r)*lift)>>8;
                color.g+=((255-color.g)*lift)>>9;
                color.b+=((255-color.b)*lift)>>11;
            }
#endif
#ifdef DL_RENDER_METALS
            if(gpu_metal(g,index)){
                const ModelPose *pose=&model->transform.pose;
                unsigned src=ref.source_vertex;
                DlVec3 point,normal;
                if(grouped){
                    unsigned bone=mesh->animation->vertex_bones[src];
                    point=dl_render_matrix_point(&gpu_world_palette[bone],mesh->vertices[src]);
                    DlNormal n=mesh->normals[src];
                    normal=dl_animation_normal(&animation_skin[bone],(DlVec3){n.x,n.y,n.z});
                    normal=dl_render_normal_vector(normal,instance->scale,pose->sine,pose->cosine,pose->door_open);
                }else{
                    point=world_vertices[cache->vertex_start+src];
                    if(!mesh->normals)normal=faces[cache->triangle_start+ref.triangle_index].normal;
                    else if(mesh->animation)normal=animation_normals[cache->animation_normal_start+src];
                    else normal=dl_render_normal(mesh->normals[src],instance->scale,pose->sine,pose->cosine,pose->door_open);
                }
                DlVec3 moon=g->level->environment.enabled?g->level->environment.moon_direction:(DlVec3){0,.6f,-.8f};
                DlVec3 result=dl_metal_color(g->level->surfaces[index],(DlVec3){color.r,color.g,color.b},
                                             normal,sub(camera->eye,point),moon);
                color.r=(uint8_t)clampf(result.x,0,255);
                color.g=(uint8_t)clampf(result.y,0,255);
                color.b=(uint8_t)clampf(result.z,0,255);
            }
#endif
            if(highlight>0){
                color.r=(uint8_t)(int)(color.r*(1-highlight)+255*highlight);
                color.g=(uint8_t)(int)(color.g*(1-highlight)+255*highlight);
                color.b=(uint8_t)(int)(color.b*(1-highlight)+255*highlight);
            }
            if(fog){
                float f=gpu_vertex_fog[ref.source_vertex];
                if(g->level->environment.enabled)color.a=(uint8_t)(int)(255*(1-f));
                else{color.r=(uint8_t)(int)(color.r*(1-f)+12*f);color.g=(uint8_t)(int)(color.g*(1-f)+15*f);color.b=(uint8_t)(int)(color.b*(1-f)+22*f);}
            }
            uint32_t rgba=gpu_color(color);
#ifdef DL_MERIDIAN_GRADE
            if(model->trim_strength[frame])
                rgba=dl_eclipse_mix_rgba(rgba,DL_MERIDIAN_GRADE,model->trim_strength[frame]);
#endif
            if(v&1)packed[v/2].rgbaB=rgba;else packed[v/2].rgbaA=rgba;
        }
        data_cache_hit_writeback(packed,batches->vertex_count/2*sizeof(T3DVertPacked));
    }
#ifdef DL_RENDER_HYBRID
colors_ready:
    gpu_fog_view[frame].valid[index]=fog;
#endif
    model->color_state[frame]=(int)dl_game_lighting_revision(g);
    model->color_fog[frame]=fog;
    gpu_color_ticks+=animation_elapsed_ticks(mark);
}
#ifdef DL_LANTERN_LAB
/* Only the CPU-side night cache and invalidation flags change here. The RSP
 * reads packed vertex buffers, which we still update only after its fence. */
static void gpu_lab_relight(const DlGame *g){
    assertf(cached_level==g->level&&night_colors[0],"Lantern Lab scene must be prepared");
    DlLabLighting lab=dl_lab_take_lighting_change();
    if(!lab.surroundings&&!lab.wall)return;
    for(int i=0;i<g->level->model_count;++i){
        const DlModelInstance *instance=&g->level->models[i];
        /* The indexed wall is fully shaded. Defer it until Vertex is selected. */
        if(!(instance->texture==0 ? lab.wall : lab.surroundings))continue;
        const DlMesh *mesh=&g->level->meshes[instance->mesh];
        unsigned first=models[i].triangle_start;
        for(int t=0;t<mesh->index_count/3;++t){
            NightColors *colors=&night_colors[0][first+t];
            for(unsigned c=0;c<3;++c){
                unsigned key=lab.keys[3*(first+t)+c];
#ifdef DL_LANTERN_PER_CORNER
                colors->front[c]=night_color(g,instance,dl_lab_response(key));
#else
                /* Irradiance is shared. RGB also depends on this model's
                 * albedo and emission, so reuse it only within the model. */
                DlLabVertex *entry=&lab.vertices[key];
                if(!entry->model)entry->light=dl_lab_response(key);
                if(entry->model!=instance){
                    entry->color=night_color(g,instance,entry->light);
                    entry->model=instance;
                }
                colors->front[c]=entry->color;
#endif
            }
        }
        for(unsigned f=0;f<GPU_FRAMES;++f)gpu_models[i]->color_state[f]=-1;
    }
}
#endif
#ifdef DL_MERIDIAN
#include "meridian_render.inc"
#include "meridian_archive_render.inc"
#ifndef DL_DISABLE_MODEL_CULL
/* Receiver spheres can reach behind the camera or over the top of a
 * gallery even when the whole textured surface is outside the frustum. */
typedef struct { DlVec3 normal; float limit; } ChamberPlane;
static void chamber_planes(ChamberPlane *planes,const Camera *camera){
    DlVec3 h=mul(camera->forward,frustum.horizontal),v=mul(camera->forward,frustum.vertical);
    planes[0].normal=add(h,camera->right);planes[1].normal=sub(h,camera->right);
    planes[2].normal=add(v,camera->up);planes[3].normal=sub(v,camera->up);
    for(int i=0;i<4;++i)planes[i].limit=dot(camera->eye,planes[i].normal)-.06f;
}
static bool chamber_visible(const ChamberPlane *planes,DlVec3 lo,DlVec3 hi){
    for(int i=0;i<4;++i){
        DlVec3 n=planes[i].normal;
        DlVec3 farthest={n.x<0?lo.x:hi.x,n.y<0?lo.y:hi.y,n.z<0?lo.z:hi.z};
        if(dot(n,farthest)<planes[i].limit)return false;
    }
    return true;
}
#endif
#ifdef DL_MERIDIAN_HYBRID
#ifndef DL_DISABLE_MODEL_CULL
static ChamberPlane hybrid_planes[4];
#endif
static bool hybrid_visible(DlVec3 lo,DlVec3 hi){
#ifdef DL_DISABLE_MODEL_CULL
    (void)lo;(void)hi;
    return true;
#else
    return chamber_visible(hybrid_planes,lo,hi);
#endif
}
static void hybrid_draw(const GpuModel *model){
    for(unsigned n=0;n<model->command_count;++n){
        const DlRoomPacket *run=&model->packets[n];
        if(!hybrid_visible(run->lo,run->hi))continue;
        rspq_block_run(model->commands[n]);
        submitted_triangles+=(int)run->indices/3;
    }
}

/* The first command of every pier reloads its batch, so we can omit all
 * commands of a culled pier. Track the TLUT of the last submitted pier. */
static void hybrid_draw_piers(const GpuModel *model,int replaced){
    unsigned last=pier_control[0];
    for(unsigned i=0,end;i<model->command_count;i=end){
        unsigned lamp=pier_control[i];
        end=i+1;
        while(end<model->command_count&&pier_control[end]==lamp)++end;
        const HybridPier *pier=&hybrid_piers[lamp];
        if((int)lamp==replaced||!hybrid_visible(pier->lo,pier->hi))continue;
        if(dl_archive.transport&&dl_archive.levels[lamp]!=dl_archive.levels[last])
            chamber_tlut(PIER_SHADE_TILE,lamp);
        for(unsigned j=i;j<end;++j)rspq_block_run(model->commands[j]);
        submitted_triangles+=pier->faces;
        last=lamp;
    }
}
#endif
#include "meridian_detail.inc"
#endif
#ifdef DL_RENDER_HYBRID
static void gpu_draw_packets(const GpuModel *model,const DlModelInstance *instance,
                             const DlPacketView *view,DlVec3 eye){
    DlVec3 local_eye=sub(eye,instance->position);
    bool cull=view&&model->packet_translation&&dl_packet_in_range(local_eye);
    gpu_packets_tested+=model->command_count;
    for(unsigned n=0;n<model->command_count;++n){
        const DlRoomPacket *run=&model->packets[n];
        if(cull&&!dl_packet_visible(view,local_eye,run))continue;
        rspq_block_run(model->commands[n]);
        ++gpu_packets_drawn;
        gpu_packet_triangles+=run->indices/3;
        submitted_triangles+=run->indices/3;
    }
}

static inline void gpu_translation(T3DMat4FP *target,const GpuModel *model,const Camera *camera,int i){
    DlVec3 offset=sub(model->transform.pose.position,camera->eye);
    float x=dot(offset,camera->right)*gpu_units,y=dot(offset,camera->up)*gpu_units;
    float z=-dot(offset,camera->forward)*gpu_units;
    assertf(x>-32768&&x<32768&&y>-32768&&y<32768&&z>-32768&&z<32768,
        "RSP translation exceeds 16.16 range (model %d)",i);
    t3d_mat4fp_set_float(target,3,0,x);
    t3d_mat4fp_set_float(target,3,1,y);
    t3d_mat4fp_set_float(target,3,2,z);
}

/* Tiny3D stores a column in one 16-byte line. The other three columns
 * remain valid until the camera rotates or the scene is republished. */
#ifdef DL_STATIC_RUNS
static inline void gpu_translate_column(GpuModel *model,const Camera *camera,unsigned frame,int i){
    T3DMat4FP *target=model->matrices[frame];
    gpu_translation(target,model,camera,i);
    data_cache_hit_writeback(&target->m[3],sizeof target->m[3]);
}
#endif
static __attribute__((noinline)) void gpu_translate(GpuModel *model,const Camera *camera,T3DMat4FP *orientation,
                                 float *orientation_units,unsigned frame,int i){
#ifdef DL_STATIC_RUNS
    if(gpu_fixed.rotated[frame][i]){
        gpu_translate_column(model,camera,frame,i);
        return;
    }
    gpu_fixed.rotated[frame][i]=true;
#endif
    float units=model->mesh->packed_units;
    if(units!=*orientation_units){
        float scale=gpu_units/units;
        T3DMat4 rotation={.m={
            {camera->right.x*scale,camera->up.x*scale,-camera->forward.x*scale,0},
            {camera->right.y*scale,camera->up.y*scale,-camera->forward.y*scale,0},
            {camera->right.z*scale,camera->up.z*scale,-camera->forward.z*scale,0},
            {0,0,0,1}}};
        t3d_mat4_to_fixed_3x4(orientation,&rotation);
        *orientation_units=units;
    }
    gpu_translation(orientation,model,camera,i);
    *model->matrices[frame]=*orientation;
    data_cache_hit_writeback(model->matrices[frame],sizeof *orientation);
}
#endif
#ifdef DL_STATIC_RUNS
#include "render_static_runs.inc"
#endif
static void geometry_gpu(const DlGame *g){
#ifdef DL_MERIDIAN_WINDOW
    glass_active=false;
#endif
    if(cached_level!=g->level){DlProfileMark mark=dl_profile_mark();build_cache(g);dl_profile_record(DL_PROFILE_CACHE,mark);}
#ifdef DL_MERIDIAN
    archive_props_update(g,&dl_archive);
#endif
    unsigned frame=gpu_frame++%GPU_FRAMES;
#ifdef DL_MERIDIAN
    lamp_tile_count=0;
    lamp_probe_prepare(g);
    detail_drawn=detail_used=0;
    detail_mask=0;
    detail_group(focus_rose);
    detail_group(focus_gate);
    T3DMat4FP *room_matrix=NULL,*bound_matrix=NULL;
#endif
    DlProfileMark mark=dl_profile_mark();
    if(gpu_fences[frame])rspq_syncpoint_wait(gpu_fences[frame]);
    dl_profile_record(DL_PROFILE_DISPLAY_WAIT,mark);
    Camera camera=make_camera(g);DlCameraBasis basis={camera.right,camera.up,camera.forward};
#ifdef DL_MERIDIAN
    bool polish=dl_brass_enabled&&brass_visible(&camera);
    brass_draws=0;
#endif
#if defined(DL_MERIDIAN) && !defined(DL_DISABLE_MODEL_CULL)
#ifdef DL_MERIDIAN_HYBRID
    ChamberPlane *planes=hybrid_planes;
#else
    ChamberPlane planes[4];
#endif
    chamber_planes(planes,&camera);
#endif
#ifdef DL_RENDER_HYBRID
    int bound_flags=-1;
    const GpuModel *bound_packet=NULL;
    /* All translated meshes at the same quantization share the same
     * rotation. Only the homogeneous translation column varies. */
    T3DMat4FP orientation;
    float orientation_units=0;
    if(g->level->environment.enabled)gpu_begin_fog(frame,&camera,&g->level->environment);
#ifdef DL_DISABLE_MODEL_CULL
    const DlPacketView *packet_view=NULL;
#else
    DlPacketView packet_planes=dl_packet_view(camera.right,camera.up,camera.forward,&frustum);
    const DlPacketView *packet_view=&packet_planes;
#endif
#endif
    uint32_t revision=dl_game_lighting_revision(g);
    bool lighting_changed=cached_door!=revision;
    ++animation_frames;visible_models=transformed_vertices=0;submitted_triangles=texture_uploads=0;
    ++gpu_lighting_frames;
    unsigned animated=0,drawn=0,full=0,overlays=0;int bound_texture=-2;
    mark=dl_profile_mark();
    t3d_frame_start();t3d_viewport_attach(&gpu_viewports[frame]);
#if defined(DL_MERIDIAN) || defined(DL_RENDER_AA)
    rdpq_mode_antialias(AA_STANDARD);
#else
    rdpq_mode_antialias(AA_NONE);
#endif
    rdpq_mode_dithering(DITHER_NONE_NONE);
    const uint8_t ambient[]={255,255,255,255};t3d_light_set_ambient(ambient);t3d_light_set_count(0);
    /* Night scenes retain fog after texture shading. Scalar scenes historically
     * fog the vertex RGB before texture modulation (see color compatibility). */
    t3d_fog_set_enabled(false);
    if(g->level->environment.enabled){
        DlVec3 fog=g->level->environment.fog_color;
        rdpq_set_fog_color(rgb((int)(fog.x*255),(int)(fog.y*255),(int)(fog.z*255)));
        rdpq_mode_fog(RDPQ_FOG_STANDARD);
    }
#ifdef DL_STATIC_RUNS
    bool same_view=gpu_fixed.valid[frame]&&!memcmp(&gpu_fixed.view[frame],&camera,sizeof camera);
    if(!same_view){
        if(!gpu_fixed.valid[frame]||memcmp(&gpu_fixed.view[frame].forward,&camera.forward,sizeof camera.forward)||
           memcmp(&gpu_fixed.view[frame].right,&camera.right,sizeof camera.right)||
           memcmp(&gpu_fixed.view[frame].up,&camera.up,sizeof camera.up))
            memset(gpu_fixed.rotated[frame],0,sizeof gpu_fixed.rotated[frame]);
        gpu_fixed.single_tests[frame]=0;
    }
    gpu_fixed.view[frame]=camera;
    gpu_fixed.valid[frame]=true;
#endif
#ifdef DL_RENDER_PROJECTORS
    projector_begin(g,&camera,frame);
#endif
    dl_profile_record(DL_PROFILE_RENDER_SETUP,mark);
    for(int i=0;i<g->level->model_count;++i){
#ifdef DL_STATIC_RUNS
        if(gpu_fixed.end[i]){
            rspq_flush();
            gpu_fixed_run(g,i,gpu_fixed.end[i],frame,&camera,packet_view,same_view,revision,
                          &orientation,&orientation_units,&bound_texture,&bound_flags);
            bound_packet=NULL;
            i=gpu_fixed.end[i]-1;
            continue;
        }
#endif
        const DlModelInstance *instance=&g->level->models[i];const DlMesh *mesh=&g->level->meshes[instance->mesh];
        ModelCache *cache=&models[i];GpuModel *model=gpu_models[i];
        bool dynamic=instance->role==DL_MODEL_GUARD||instance->role==DL_MODEL_OBJECTIVE||mesh->animation;
#ifdef DL_GPU_PACKETS
        /* Make queued work available while the CPU prepares the next
         * group of models or evaluates a pose. No wait or draw reorder. */
        if(!(i&15)||mesh->animation)rspq_flush();
#endif
        mark=dl_profile_mark();
#ifdef DL_MERIDIAN
        /* Static poses and their bounds were initialized at scene commit. */
        if(dynamic||instance->role==DL_MODEL_DOOR)
#elif defined(DL_RENDER_HYBRID)
        bool fixed=instance->role==DL_MODEL_STATIC&&!mesh->animation;
        if(!fixed)
#endif
            gpu_update_pose(g,i,dynamic);
        const ModelPose *pose=&model->transform.pose;
        DlVec3 rel=sub(cache->bounds_center,camera.eye);
        DlVec3 center={dot(rel,camera.right),dot(rel,camera.up),dot(rel,camera.forward)};
#ifdef DL_DISABLE_MODEL_CULL
        cache->visible=dl_game_model_visible(g,instance);
#else
#ifdef DL_MERIDIAN
        cache->visible=(model->permanent||dl_game_model_visible(g,instance))&&
                       dl_render_sphere_visible(&frustum,center,cache->bounds_radius);
        if(cache->visible&&model->room_pose&&mesh->uvs)
            cache->visible=chamber_visible(planes,model->mesh->minimum,model->mesh->maximum);
#elif defined(DL_RENDER_HYBRID)
        cache->visible=(fixed||dl_game_model_visible(g,instance))&&
                       dl_render_sphere_visible(&frustum,center,cache->bounds_radius);
#else
        cache->visible=dl_game_model_visible(g,instance)&&dl_render_sphere_visible(&frustum,center,cache->bounds_radius);
#endif
#endif
#ifdef DL_RENDER_HYBRID
        /* A single packet covers the entire model. Test it once, before
         * matrix packing, color uploads or texture binds for either side. */
        if(cache->visible&&model->packets&&model->command_count==1){
            gpu_packets_tested+=1+instance->double_sided;
            if(packet_view&&model->packet_translation){
                DlVec3 eye=sub(camera.eye,instance->position);
                if(dl_packet_in_range(eye))cache->visible=dl_packet_visible(packet_view,eye,model->packets);
            }
        }
        bool reuse_matrix=false;
#endif
        bool grouped=mesh->animation&&mesh->normals&&instance->role==DL_MODEL_GUARD;
        if(cache->visible){
            ++visible_models;transformed_vertices+=mesh->vertex_count;
            if(mesh->animation){
                DlProfileMark animation_mark=dl_profile_mark();sample_model_animation(g,i);
                uint32_t ticks=animation_elapsed_ticks(animation_mark);animation_sample_ticks+=ticks;
                if(ticks>animation_sample_max)animation_sample_max=ticks;
                ++animation_poses;++animated;
                const DlEnemy *enemy=model_enemy(g,instance);
                if(enemy&&(enemy->sees_player||enemy->state==DL_INVESTIGATE||enemy->state==DL_CHASE))++overlays;
            }
            const DlAnimMatrix *world=&model->transform.world;
            int count=mesh->animation?mesh->animation->bone_count:1;
#ifdef DL_MERIDIAN
            /* Exported masonry, fixtures and floor tiles share one world
             * transform and quantization. Keep actor and loot poses separate. */
            if(model->room_pose){
                if(room_matrix)count=0;
                else room_matrix=model->matrices[frame];
            }
#elif defined(DL_RENDER_HYBRID)
            /* Consecutive streamed material groups can share an origin.
             * Any draw with another transform invalidates that binding. */
            if(model->packet_translation&&bound_packet&&
               dl_packet_same_matrix(pose->position,model->mesh->packed_units,
                                     bound_packet->transform.pose.position,bound_packet->mesh->packed_units)){
                count=0;
                reuse_matrix=true;
            }else if(model->packet_translation){
                gpu_translate(model,&camera,&orientation,&orientation_units,frame,i);
                count=0;
            }
#endif
#ifdef DL_RENDER_HYBRID
#ifdef DL_STATIC_RUNS
            /* The slow path includes rotated and scaled props. A rejected
             * prop might not have been packed the last time this slot ran. */
            if(fixed&&!model->packet_translation){
                if(gpu_fixed.rotated[frame][i]){
                    if(!same_view)gpu_translate_column(model,&camera,frame,i);
                    count=0;
                }
                gpu_fixed.rotated[frame][i]=true;
            }
#endif
            if(mesh->animation&&dl_render_yaw_only(world)){
                float scale=gpu_units/model->mesh->packed_units;
                for(int b=0;b<count;++b){
                    T3DMat4 matrix;
                    bool valid=dl_render_yaw_joint(matrix.m,&gpu_world_palette[b],world,&animation_skin[b],
                                                   &basis,&camera.eye,gpu_units,scale);
                    assertf(valid,"RSP modelview exceeds 16.16 range (model %d); split oversized geometry",i);
                    t3d_mat4_to_fixed_3x4(&model->matrices[frame][b],&matrix);
                }
            }else
#endif
            for(int b=0;b<count;++b){
                DlAnimMatrix joint=*world,view;T3DMat4 matrix;
                if(mesh->animation)dl_render_affine_compose(&joint,world,&animation_skin[b]);
                gpu_world_palette[b]=joint;
                dl_render_modelview(&view,&joint,camera.eye,basis,gpu_units,model->mesh->packed_units);
                for(int component=0;component<12;++component)
                    assertf(view.m[component]>-32768&&view.m[component]<32768,
                        "RSP modelview exceeds 16.16 range (model %d); split oversized geometry",i);
                dl_render_matrix_column_major(matrix.m,&view);t3d_mat4_to_fixed(&model->matrices[frame][b],&matrix);
            }
            if(count)data_cache_hit_writeback(model->matrices[frame],count*sizeof(T3DMat4FP));
        }
        /* Small dynamic flat props retain the reference lighting path. Smooth
         * guards do no CPU vertex deformation or per-face cross products. */
        bool direct=grouped;
#ifdef DL_RENDER_HYBRID
        direct|=gpu_flat_objective(g,i);
#endif
        if(!direct&&((dynamic&&cache->visible)||(lighting_changed&&instance->role==DL_MODEL_DOOR)))
            transform_model_vertices(g,i,pose);
#ifdef DL_RENDER_PROJECTORS
        if(!cache->visible&&projector_actor(g,i,frame,false))++animated;
#endif
        dl_profile_record(DL_PROFILE_TRANSFORMS,mark);
        mark=dl_profile_mark();
        if(!direct&&((dynamic&&cache->visible)||(!dynamic&&lighting_changed
#if defined(DL_MERIDIAN) || defined(DL_RENDER_HYBRID)
            &&(!g->level->environment.enabled||multiple_doors||(instance->role==DL_MODEL_DOOR&&gpu_metal(g,i)))
#endif
        )))
            light_model(g,i,dynamic||!g->level->environment.enabled||multiple_doors);
        if(!cache->visible){dl_profile_record(DL_PROFILE_LIGHTING,mark);continue;}
        if(grouped)gpu_actor_colors(g,i,pose);
        float highlight=instance->loot_highlight?dl_loot_highlight_lift(g->elapsed,sqrtf(dot(rel,rel)),(float)i*0.73f):0;
        bool fog=center.z+cache->bounds_radius>(g->level->environment.enabled?g->level->environment.fog_near:8);
        bool update_loot=instance->loot_highlight;
#ifdef DL_RENDER_HYBRID
        /* Once a glint leaves its range, restore the base RGB once in
         * each slot. Re-entering its range still computes the full pulse. */
        if(update_loot){
            update_loot=highlight>0||model->bright[frame];
            model->bright[frame]=highlight>0;
        }
#endif
#ifdef DL_MERIDIAN
        /* Outside eight metres the lift is zero. Restore the original
         * colors once in every previously highlighted frame slot. */
        update_loot=highlight>0||model->color_highlight[frame];
        model->color_highlight[frame]=highlight>0;
        if(instance->role==DL_MODEL_LOOT){
            /* A moving reflection uses an unobstructed probe just above
             * the pickup. This never changes the player's visibility. */
            DlVec3 sample=cache->bounds_center;
            sample.y+=cache->bounds_radius*.5f;
            DlVec3 delta=sub(g->lantern.position,sample);
            float d2=dot(delta,delta);
            uint8_t lift=0;
            if(dl_meridian_probes_enabled&&d2<6.25f&&dl_line_of_sight(g,sample,g->lantern.position))
                lift=(uint8_t)clampf((1-d2/6.25f)*g->lantern.intensity*50,0,255);
            update_loot|=lift!=model->lantern_lift[frame];
            model->lantern_lift[frame]=lift;
        }
#endif
        bool refresh=dynamic||update_loot||fog||model->color_fog[frame]||
                     model->color_state[frame]!=(int)revision;
#ifdef DL_RENDER_HYBRID
        if(fog&&!multiple_doors&&(fixed||instance->role==DL_MODEL_DOOR)&&!dynamic&&!update_loot&&g->level->environment.enabled&&model->color_fog[frame]&&
           model->color_state[frame]==(int)revision&&gpu_fog_view[frame].valid[i])refresh=false;
#endif
#ifdef DL_MERIDIAN_GRADE
        int uniform_step=archive_uniform_step;
        T3DVertPacked *uniform=model->uniform[g->door_open];
#ifdef DL_MERIDIAN_HYBRID
        bool sparse_trim=trim_patch_plan&&uniform&&!fog&&uniform_step<0&&!shadow_strength&&
                         (trim_groups[i].lamps&trim_dimmed)&&trim_patch_eligible(g,i);
        if(!sparse_trim&&uniform&&(fog||uniform_step<0)){
            if(!fog&&!shadow_strength&&i!=ARCHIVE_FIRE&&!(trim_groups[i].lamps&trim_dimmed))
                uniform_step=4;
            else if(trim_groups[i].pending[g->door_open]){
                archive_sync_trim(i,g->door_open,dl_archive.levels);
                refresh=true;
            }
        }
#endif
        if(fog||uniform_step<0)uniform=NULL;
        unsigned trim=!mesh->uvs&&instance->role==DL_MODEL_STATIC?shadow_strength:0;
#ifdef DL_MERIDIAN_HYBRID
        if(sparse_trim){
            trim_patch_upload(g,i,frame,dl_archive.levels,(int)revision);
            uniform=NULL;
            refresh=false;
        }else if(uniform&&brass_offset[i]){
            /* Tag baked rows separately from live trim strengths 0..4.
             * Returning to mixed lighting must refresh even at full exposure. */
            unsigned tag=5+uniform_step;
            if(refresh||model->trim_strength[frame]!=tag){
                upload_brass_colors(model,frame,(const uint32_t *)uniform,uniform_step);
                model->color_state[frame]=revision;
                model->color_fog[frame]=false;
                model->trim_strength[frame]=tag;
            }
            uniform=NULL; /* Submit the fenced vertices with their current UVs. */
            refresh=false;
        }else
#endif
        {
            refresh|=trim!=model->trim_strength[frame];
            if(uniform)refresh=false;
        }
#endif
#ifdef DL_RENDER_METALS
        /* A fenced copy may have been culled for many frames. Its own eye
         * is the only valid comparison for static reflection colors. */
        if(gpu_metal(g,i)&&memcmp(&model->finish_eye[frame],&camera.eye,sizeof camera.eye)){
            model->finish_eye[frame]=camera.eye;
            refresh=true;
        }
#endif
        if(refresh){
#ifdef DL_MERIDIAN_GRADE
            model->trim_strength[frame]=trim;
#endif
            gpu_update_colors(g,i,frame,grouped,highlight,fog,&camera);
#ifdef DL_RENDER_PROJECTORS
            projector_actor(g,i,frame,true);
#endif
        }
        dl_profile_record(DL_PROFILE_LIGHTING,mark);
        mark=dl_profile_mark();
        int texture=mesh->uvs&&instance->texture>=0&&instance->texture<g->level->texture_count?instance->texture:-1;
        bool textured=texture>=0;
#ifdef DL_MERIDIAN
        if(mesh->animation)bound_matrix=NULL;
        else{
            T3DMat4FP *matrix=model->room_pose?room_matrix:model->matrices[frame];
            if(matrix!=bound_matrix){
                t3d_matrix_set(matrix,false);
                bound_matrix=matrix;
            }
        }
        if(polish&&brass_offset[i]){
            assertf(!instance->double_sided&&!mesh->uvs,"Expected single-sided Meridian metal");
            brass_uvs(model,mesh,i,frame,camera.eye);
            textured=true;
            if(bound_texture!=-3)brass_bind();
            texture=bound_texture=-3;
        }
        int surface=dl_pages_surface(texture);
        unsigned weight=0;
        if(surface>=0&&!detail_hold[texture]&&(dl_meridian_probes_enabled||!probe_panel[texture]))
            weight=dl_pages_weight(surface);
        bool resident=weight<DL_DETAIL_STEPS;
#else
        bool resident=true;
#endif
#ifdef DL_LANTERN_LAB
        if(texture!=bound_texture){
            if(texture==0){
                dl_lab_bind(textures[0],0);
                ++texture_uploads;
                bound_texture=texture;
            }else{
                rdpq_mode_tlut(TLUT_NONE);
            }
        }
#endif
        int binding=texture;
#ifdef DL_RENDER_DETAIL
        /* Rank visible static materials by apparent size. A sprite shared
         * across several instances occupies just one position in the cache.
         * Animated objects sharing that sprite still bind their resident tile. */
        bool detail_material=scene_detail.storage&&texture>=0&&scene_detail.page[texture]>=0&&
                             instance->role==DL_MODEL_STATIC&&!mesh->animation;
#ifdef DL_RENDER_AUTHORED_DETAIL
        detail_material=detail_material&&g->level->surfaces&&g->level->surfaces[i].detail;
#endif
        if(detail_material){
            binding+=DL_DETAIL_TEXTURES;
            float r2=cache->bounds_radius*cache->bounds_radius;
            float score=r2/(1.f+dot(rel,rel)+center.x*center.x+center.y*center.y);
            if(center.z<0)score*=.25f;
            if(score>.01f&&score>scene_detail.score[texture])scene_detail.score[texture]=score;
        }
#endif
        if(resident&&binding!=bound_texture){
#ifdef DL_MERIDIAN_HYBRID
            /* Adjacent archive receivers change the CI8 image and palette
             * only. The lantern grid restores TEX_SHADE. Detail, sheen,
             * brass and ordinary sprites end the run via bound_texture. */
            if(texture>=0&&bound_texture>=0&&dl_archive.transport&&
               archive_tile[texture]&&archive_tile[bound_texture]){
                unsigned tile=archive_tile[texture]-1;
                chamber_upload_ci8(tile,chamber_colors(tile,pier_control[0]));
                ++texture_uploads;
            }else
#endif
            {
#ifdef DL_CACHED_SPRITES
                if(bound_texture<0||texture<0)
#endif
                    rdpq_mode_combiner(texture>=0?RDPQ_COMBINER_TEX_SHADE:RDPQ_COMBINER_SHADE);
                if(texture>=0){
#ifdef DL_MERIDIAN
                    if(dl_archive.transport&&archive_tile[texture])
                        archive_bind(archive_tile[texture]-1);
                    else
#elif defined(DL_RENDER_DETAIL)
#ifdef DL_CACHED_SPRITES
                    if(detail_material&&scene_detail_bind(texture))rdpq_mode_filter(FILTER_BILINEAR);
                    else
#else
                    if(!detail_material||!scene_detail_bind(texture))
#endif
#endif
#ifdef DL_CACHED_SPRITES
                        rspq_block_run(gpu_sprites[texture]);
#else
                        rdpq_sprite_upload(TILE0,textures[texture],&(rdpq_texparms_t){.s.repeats=REPEAT_INFINITE,.t.repeats=REPEAT_INFINITE});
                    rdpq_mode_filter(FILTER_BILINEAR);
#endif
                    ++texture_uploads;
                }
            }
            bound_texture=binding;
        }
#ifdef DL_MERIDIAN
        if(resident&&!lamp_floor(g,instance,mesh,model,frame,texture))
#endif
        {
#ifdef DL_MERIDIAN
            if(mesh->animation)
#elif defined(DL_RENDER_HYBRID)
            /* Static packet blocks contain no matrix commands. Bind once,
             * even if the first packet is culled, for both winding orders. */
            bound_packet=model->packet_translation?model:NULL;
            if(model->packets){
                if(!reuse_matrix)t3d_matrix_set(model->matrices[frame],false);
            }
            else
#endif
                t3d_segment_set(T3D_SEGMENT_2,model->matrices[frame]);
#ifdef DL_MERIDIAN_WINDOW
            bool sheen=grouped&&glass_active&&!fog&&highlight==0&&textured;
            if(sheen){
                rdpq_mode_fog(0);
                rdpq_set_prim_color(rgb(79,137,191));
                rdpq_mode_combiner(RDPQ_COMBINER2((TEX0,0,SHADE,0),(0,0,0,SHADE),
                                                  (PRIM,0,COMBINED_ALPHA,COMBINED),(0,0,0,1)));
            }
#endif
            for(int side=0;side<(instance->double_sided?2:1);++side){
                int flags=T3D_FLAG_SHADED|T3D_FLAG_DEPTH|(textured?T3D_FLAG_TEXTURED:0)|(side?T3D_FLAG_CULL_FRONT:T3D_FLAG_CULL_BACK);
#ifdef DL_RENDER_HYBRID
                if(bound_flags!=flags){t3d_state_set_drawflags(flags);bound_flags=flags;}
#else
                t3d_state_set_drawflags(flags);
#endif
                T3DVertPacked *vertices=model->vertices[frame][side];
#ifdef DL_MERIDIAN_GRADE
                if(uniform)vertices=uniform+((instance->double_sided?2:1)*uniform_step+side)*
                                          (model->mesh->batches.vertex_count/2);
#endif
                t3d_segment_set(T3D_SEGMENT_1,vertices);
#ifdef DL_MERIDIAN_HYBRID
                if(model->packets){hybrid_draw(model);continue;}
                if(texture==FOCUS_SHADE){hybrid_draw_piers(model,-1);continue;}
#elif defined(DL_RENDER_HYBRID)
                if(model->packets){
                    if(model->command_count==1){
                        rspq_block_run(model->commands[0]);
                        ++gpu_packets_drawn;
                        gpu_packet_triangles+=mesh->index_count/3;
                        submitted_triangles+=mesh->index_count/3;
                    }else gpu_draw_packets(model,instance,packet_view,camera.eye);
                    continue;
                }
#endif
#if defined(DL_MERIDIAN_FIXED_TICKS) || defined(DL_GPU_PACKETS)
                /* Count the second submission too, for both sides of the study. */
                if(side)submitted_triangles+=mesh->index_count/3;
#endif
                for(unsigned command=0;command<model->command_count;++command){
#if defined(DL_MERIDIAN) && !defined(DL_MERIDIAN_HYBRID)
                    if(command&&dl_archive.transport&&texture>=0&&archive_tile[texture]==PIER_SHADE_TILE+1&&
                       dl_archive.levels[pier_control[command]]!=dl_archive.levels[pier_control[command-1]])
                        chamber_tlut(PIER_SHADE_TILE,pier_control[command]);
#endif
#if DL_LANTERN_PATCHES == 2
                    if(texture==0&&command==lab_upper_command&&dl_lab_indexed()){
                        dl_lab_bind(textures[0],1);
                        ++texture_uploads;
                    }
#endif
                    rspq_block_run(model->commands[command]);
                }
            }
#ifdef DL_MERIDIAN_WINDOW
            if(sheen){
                rdpq_mode_combiner(RDPQ_COMBINER_TEX_SHADE);
                rdpq_mode_fog(RDPQ_FOG_STANDARD);
            }
#endif
#ifdef DL_MERIDIAN_HYBRID
            if(!model->packets&&texture!=FOCUS_SHADE)
#elif defined(DL_RENDER_HYBRID)
            if(!model->packets)
#endif
                submitted_triangles+=mesh->index_count/3;
            if(mesh->animation&&instance->role==DL_MODEL_GUARD)++drawn;
        }
#ifdef DL_MERIDIAN
        if(weight){
            detail_panel(g,i,model,frame,texture,surface,weight);
            bound_texture=-2;
        }
#endif
        dl_profile_record(DL_PROFILE_TRIANGLES,mark);
    }
#ifdef DL_STATIC_RUNS
    /* Include reused visibility decisions in the submitted / tested ratio. */
    gpu_packets_tested+=gpu_fixed.single_tests[frame];
#endif
    if(lighting_changed)report_lighting_policy(g,true);
    cached_door=revision;
    mark=dl_profile_mark();
#ifdef DL_MERIDIAN
#ifdef DL_MERIDIAN_HYBRID
    rspq_flush(); /* Let the opaque draws run while building effects. */
#endif
    meridian_draw(g,&camera,frame);
#endif
#ifdef DL_RENDER_PROJECTORS
    projector_draw(&camera,g->elapsed);
#endif
    t3d_tri_sync();gpu_fences[frame]=rspq_syncpoint_new();
    rdpq_set_scissor(0,0,DL_DISPLAY_WIDTH,DL_DISPLAY_HEIGHT);rdpq_set_mode_fill(rgb(0,0,0));
    dl_profile_record(DL_PROFILE_TRIANGLES,mark);
    /* RSP submission counts are candidates, not post-clip/pixel counters.
     * Visibility is independently checked by framebuffer captures. */
    dl_profile_workload(animated,full,drawn,submitted_triangles,overlays);
}
