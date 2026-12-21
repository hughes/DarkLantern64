#ifndef DARKLANTERN_GAME_H
#define DARKLANTERN_GAME_H

#include <stdbool.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/* Right handed world: metres, +Y up, yaw zero faces +Z. Positions are feet. */
typedef struct { float x, y, z; } DlVec3;
typedef struct { float u, v; } DlVec2;
typedef struct { int8_t x, y, z; } DlNormal; /* normalized XYZ quantized to -127..127 */
struct DlAnimationAsset;
struct DlStreamDefinition;
typedef struct {
    DlVec3 position;
    float radius, intensity;
    DlVec3 color; /* linear RGB; all zero preserves legacy white lights */
} DlLight;

/* Presentation only. A parallel beam ends on the horizontal plane
 * through target. Width runs across the beam, height along its footprint.
 * Optional RGBA5551 glass runs from the near edge to the far edge. */
#define DL_MAX_PROJECTORS 4
#define DL_PROJECTOR_SIZE 32
typedef struct {
    DlVec3 position, target, color;
    float width, height, intensity, shaft, dust, shadow, softness, open_intensity;
    const uint16_t *transmission;
} DlProjector;
typedef struct {
    DlVec3 center, half_size;
    float yaw; /* radians; collision proxies remain upright */
    bool door;
} DlCollider;

/* Exact bounded floor surface; support is sampled at the actor's feet center.
 * The triangle supplies no artificial solid volume below its plane. */
typedef struct { DlVec3 vertices[3]; } DlFloorTriangle;
#define DL_MAX_FLOORS 256
#define DL_QUERY_CACHE_COLLIDERS 400
#define DL_QUERY_CACHE_FLOORS 128
#define DL_QUERY_CACHE_CONTACTS (DL_QUERY_CACHE_COLLIDERS + DL_QUERY_CACHE_FLOORS)
#define DL_QUERY_CACHE_WORDS ((DL_QUERY_CACHE_CONTACTS + 31) / 32)
typedef struct {
    float cosine, sine;
    DlVec3 minimum, maximum;
    bool valid;
} DlBoxQuery;
typedef struct {
    DlVec3 origin, minimum, maximum;
    float bx, bz, cx, cz, by, cy, determinant;
    bool valid;
} DlFloorQuery;
typedef struct {
    float min_x, max_x, min_z, max_z;
    uint16_t left, right; /* high left bit identifies a leaf; right is its contact */
} DlQueryNode;
typedef struct { uint16_t first, count, node; } DlQueryBuildRange;
/* Optional constants for immutable collision arrays. Broad bounds only reject
 * separated candidates; the original narrowphase still decides every contact. */
typedef struct {
    const DlCollider *collider_source;
    const DlFloorTriangle *floor_source;
    int collider_count, floor_count;
    DlBoxQuery boxes[DL_QUERY_CACHE_COLLIDERS];
    DlFloorQuery floors[DL_QUERY_CACHE_FLOORS];
    DlQueryNode nodes[DL_QUERY_CACHE_CONTACTS * 2];
    uint32_t keys[DL_QUERY_CACHE_CONTACTS], always[DL_QUERY_CACHE_WORDS];
    uint16_t order[DL_QUERY_CACHE_CONTACTS];
    DlQueryBuildRange ranges[16];
    float min_x, max_x, min_z, max_z;
    uint16_t node_count, ordered_count, build_record;
    uint8_t build_phase, range_count;
    int indexed_colliders, indexed_floors;
    bool index_ready;
} DlQueryCache;

typedef struct {
    const DlVec3 *vertices;
    int vertex_count;
    const uint16_t *indices; /* three indices per triangle */
    int index_count;
    const DlVec2 *uvs; /* optional; one UV per vertex, including duplicated seams */
    const DlNormal *normals; /* optional authored normals; NULL retains flat faces */
    const struct DlAnimationAsset *animation; /* optional shared rigid skeleton/clips */
    uint64_t stream_key; /* stable region/material/attribute identity; zero for shared assets */
} DlMesh;

typedef enum { DL_MODEL_STATIC, DL_MODEL_GUARD, DL_MODEL_DOOR,
               DL_MODEL_CONTROL, DL_MODEL_OBJECTIVE, DL_MODEL_LOOT } DlModelRole;
typedef struct {
    const char *id;
    uint16_t mesh;
    DlVec3 position, rotation, scale; /* Euler XYZ radians; scale then Rx, Ry, Rz */
    uint8_t color[4];
    DlModelRole role;
    int16_t texture; /* -1 means untextured; ignored when level has no textures */
    uint8_t emissive[3];
    bool double_sided;
    int16_t enemy_index; /* guard role: index in DlLevel.enemies; otherwise -1 */
    bool loot_highlight; /* opt-in presentation pulse; never a light or AI signal */
    const uint8_t *baked_colors[2]; /* optional per-triangle front/back RGBA, closed/open */
} DlModelInstance;

typedef struct { const char *path; uint16_t width, height; } DlTexture;
typedef enum { DL_FINISH_MATTE, DL_FINISH_BRASS, DL_FINISH_STEEL } DlFinish;
/* Optional model-order table. Two materials can share a sprite while
 * requesting different levels of detail or different surface finishes. */
typedef struct { uint8_t finish, polish, detail; } DlSurface;
typedef struct {
    bool enabled; /* false preserves the first playable's scalar lighting */
    DlVec3 ambient, moon_direction, moon_color; /* direction points toward moon */
    float moon_intensity;
    DlVec3 fog_color;
    float fog_near, fog_far;
    DlVec3 sky_top, sky_bottom;
    float exposure; /* presentation only; never affects stealth visibility */
} DlEnvironment;

#define DL_MAX_ENEMIES 16
typedef enum {
#define DL_ENEMY_TYPE(symbol, id, label, speed, sight, hearing) DL_ENEMY_##symbol,
#include "enemy_types.def"
#undef DL_ENEMY_TYPE
} DlEnemyType;
typedef enum { DL_BEHAVIOR_PATROL, DL_BEHAVIOR_SENTRY } DlEnemyBehavior;
typedef struct {
    const char *id;
    DlEnemyType type;
    DlEnemyBehavior behavior;
    DlVec3 spawn;
    float yaw;
    const DlVec3 *patrol;
    int patrol_count;
    float speed, sight_range, hearing_range;
} DlEnemyDef;

typedef struct {
    const char *id, *label;
    DlVec3 position;
    float yaw, pitch; /* radians; source authoring uses degrees */
    bool door_open, crouched;
} DlStartPreset;

#define DL_MAX_OBJECTS 64
typedef enum { DL_OBJECT_DOOR, DL_OBJECT_CONTROL, DL_OBJECT_LOOT, DL_OBJECT_OBJECTIVE } DlObjectKind;
typedef struct {
    const char *id;
    DlObjectKind kind;
    DlVec3 position;
    uint64_t targets; /* control -> door indices in this definition array */
    uint32_t value, required_loot;
    float radius; /* interaction distance; objective zones use their radius */
    bool zone;
} DlObjectDef;
typedef struct { float stride; uint16_t phases[8]; uint8_t count; } DlFootContacts;

typedef struct {
    uint32_t version;
    const char *title;
    const DlCollider *colliders;
    int collider_count;
    const DlMesh *meshes;
    int mesh_count;
    const DlModelInstance *models;
    int model_count;
    DlVec3 spawn;
    float spawn_yaw;
    const DlEnemyDef *enemies;
    int enemy_count;
    DlVec3 control, objective;
    const DlLight *lights;
    int light_count;
    DlEnvironment environment;
    const DlTexture *textures;
    int texture_count;
    const DlStartPreset *test_starts;
    int test_start_count;
    const char *baked_lighting; /* optional rom:/lighting/lighting-<recipe SHA256>.bin */
    const DlObjectDef *objects;
    int object_count;
    const int16_t *collider_objects; /* collider -> door object index, -1 static */
    const DlFootContacts *foot_contacts; /* optional, one track per enemy */
    const struct DlStreamDefinition *stream; /* optional bounded mission package bootstrap */
    const DlFloorTriangle *floors;
    int floor_count;
    const DlQueryCache *query_cache; /* NULL retains scalar queries */
    const char *renderer_source_sha256; /* canonical authored source bound to renderer diagnostics */
    const DlSurface *surfaces; /* NULL retains the legacy material defaults */
    const DlProjector *projectors;
    int projector_count;
} DlLevel;

/* Optional scratch for one resident scene with immutable lights and collision
 * geometry. Keep separate from DlGame so snapshots contain only world state. */
typedef struct {
    uint32_t bits[DL_QUERY_CACHE_WORDS];
    bool indexed;
    int cursor;
    float x,z,radius;
} DlQueryCandidates;
typedef struct {
    const DlLevel *level;
    DlQueryCandidates player,guards[DL_MAX_ENEMIES];
    DlVec3 eye;
    uint64_t open_objects;
    float visibility;
    bool door_open,sampled;
} DlResidentQueries;

typedef enum { DL_PATROL, DL_INVESTIGATE, DL_SEARCH, DL_CHASE } DlGuardState;
typedef struct {
    DlVec3 position;
    float vertical_velocity, yaw, awareness;
    DlGuardState state;
    int patrol_index;
    DlVec3 investigate_target;
    float search_timer;
    bool sees_player, heard_sound;
    float animation_distance, animation_speed; /* actual horizontal travel; presentation only */
    float sight_signal, player_distance;
    bool in_viewcone, unoccluded;
} DlEnemy;
typedef enum { DL_EVENT_NONE, DL_EVENT_STEP, DL_EVENT_NOISE, DL_EVENT_DOOR,
               DL_EVENT_DETECTED, DL_EVENT_OBJECTIVE, DL_EVENT_GUARD_CONTACT,
               DL_EVENT_GUARD_STATE } DlEvent;
#define DL_EVENT_CAPACITY 64
typedef struct {
    DlEvent kind;
    DlVec3 position;
    float time, strength;
    int16_t actor, detail, previous;
} DlWorldEvent;

typedef struct {
    float forward, strafe, turn, look;
    bool crouch, use, noise, restart, jump;
} DlInput;

typedef struct {
    const DlLevel *level;
    DlVec3 player;
    float yaw, pitch, vertical_velocity;
    bool grounded, crouched, door_open, complete, caught;
    DlEnemy enemies[DL_MAX_ENEMIES];
    int enemy_count;
    uint16_t active_enemy_mask; /* detailed work only; inactive state remains authoritative */
    float visibility;
    DlVec3 last_sound;
    float footstep_timer, sound_age, elapsed;
    uint32_t sound_serial;
    DlEvent event;
    uint64_t open_objects, collected_objects, completed_objectives;
    uint32_t loot_value, object_revision;
    DlWorldEvent events[DL_EVENT_CAPACITY];
    uint16_t event_count;
    uint32_t event_overflow;
#ifdef DL_MERIDIAN
    DlVec3 lantern_grip;
    DlLight lantern;
#endif
} DlGame;

void dl_game_init(DlGame *game, const DlLevel *level);
/* Reset the full world at the ordinary spawn (-1) or an authored test start.
 * An invalid selection leaves the existing game untouched. */
bool dl_game_start(DlGame *game, const DlLevel *level, int preset_index);
void dl_game_update(DlGame *game, const DlInput *input, float dt);
/* Zero before first use or when replacing scene data at the same address. */
void dl_game_update_resident(DlGame *game,const DlInput *input,float dt,DlResidentQueries *queries);
/* Select detailed simulation slots without resetting mission-owned guard state.
 * Inactive guards can still hear a conservative distance-only wake signal. */
void dl_game_set_active_enemies(DlGame *game, uint16_t mask);
void dl_query_cache_box(DlBoxQuery *out, const DlCollider *box);
bool dl_query_cache_floor(DlFloorQuery *out, const DlFloorTriangle *floor);
/* Caller keeps the source arrays immutable until re-preparing this cache. */
bool dl_game_prepare_query_cache(DlQueryCache *out, const DlLevel *level);
/* Each step performs one bounded build record; queries remain scalar until ready. */
void dl_query_cache_index_begin(DlQueryCache *cache);
bool dl_query_cache_index_step(DlQueryCache *cache);
bool dl_game_query_cache_ready(const DlLevel *level);
DlVec3 dl_player_eye(const DlGame *game);
bool dl_position_clear(const DlGame *game, DlVec3 feet, float radius, float height);
bool dl_line_of_sight(const DlGame *game, DlVec3 a, DlVec3 b);
/* Optional read-only probes use the same collision narrowphase. Blockers are
 * reported in source order, giving stable IDs independently of cache traversal.
 * No probe is called by ordinary simulation. -1 denotes no collider/floor/object. */
typedef struct {
    bool valid, clear, query_cache_ready;
    int collider_index, floor_index, object_index;
    bool door, object_open;
    uint32_t ignored_colliders;
} DlGameQueryDiagnostic;
bool dl_game_diagnose_position(const DlGame *game, DlVec3 feet, float radius,
    float height, DlGameQueryDiagnostic *out);
/* ignore_object matches the interaction rule: a door ray ignores both its leaf
 * and its associated loading barrier. Pass -1 for an ordinary sight ray. */
bool dl_game_diagnose_line_of_sight(const DlGame *game, DlVec3 a, DlVec3 b,
    int ignore_object, DlGameQueryDiagnostic *out);
bool dl_game_door_occupied(const DlGame *game, int object);
float dl_visibility(const DlGame *game, DlVec3 position);
bool dl_game_object_open(const DlGame *game, int object);
bool dl_game_model_visible(const DlGame *game, const DlModelInstance *model);
bool dl_game_model_open(const DlGame *game, const DlModelInstance *model);
uint32_t dl_game_lighting_revision(const DlGame *game);
/* Linear RGB irradiance: low ambient + occluded moon/point Lambert diffuse.
 * Callers offset surface positions out of their own collision proxy. */
DlVec3 dl_surface_light(const DlGame *game, DlVec3 position, DlVec3 normal);
const char *dl_guard_state_name(DlGuardState state);
#ifdef DL_SCALE_BENCH
/* Diagnostic entry point: one existing guard substep, without player update,
 * visibility sampling, rendering, or a terminal-game early exit. */
void dl_game_benchmark_guard_step(DlGame *game, float dt);
#endif

#ifdef __cplusplus
}
#endif
#endif
