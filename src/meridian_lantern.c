#include "meridian_lantern.h"
#include "animation.h"
#include <math.h>
#include <string.h>

void dl_meridian_lantern_update(DlGame *g) {
    g->lantern = (DlLight){0};
    if (!g->enemy_count) return;
    const DlEnemy *guard = &g->enemies[0];
    const DlAnimationAsset *rig = NULL;
    for (int i = 0; i < g->level->model_count; ++i) {
        const DlModelInstance *m = &g->level->models[i];
        if (m->role == DL_MODEL_GUARD && m->enemy_index == 0) {
            rig = g->level->meshes[m->mesh].animation;
            break;
        }
    }
    if (!rig) return;
    int bone = -1;
    for (int i = 0; i < rig->socket_count; ++i)
        if (!strcmp(rig->sockets[i].id, "hand_r")) bone = rig->sockets[i].bone;
    if (bone < 0 || bone >= rig->bone_count) return;
    DlAnimationDecision d = dl_animation_decide(rig, guard, dl_player_eye(g), g->elapsed);
    DlAnimMatrix skin[DL_ANIMATION_MAX_BONES];
    if (!dl_animation_pose(rig, d.first, d.first_time, d.second, d.second_time, d.blend,
                           d.head_yaw, d.head_pitch, skin)) return;
    /* Centre of the glove in the watchman's bind pose (guard_character.py).
     * The bail pivots freely. Keep the burner below the hand while the
     * forearm swings, with a small trailing displacement along the stride. */
    DlVec3 hand = dl_animation_point(&skin[bone], (DlVec3){-.39f,.847f,.028f});
    float s = sinf(guard->yaw), c = cosf(guard->yaw);
    g->lantern_grip = (DlVec3){guard->position.x + c*hand.x + s*hand.z,
                               guard->position.y + hand.y,
                               guard->position.z - s*hand.x + c*hand.z};
    float sway = -.16f * hand.z;
    float flame = 1 + .047f*sinf(9.3f*g->elapsed) + .024f*sinf(17.5f*g->elapsed);
    g->lantern = (DlLight){
        .position = {g->lantern_grip.x + s*sway, g->lantern_grip.y - .337f, g->lantern_grip.z + c*sway},
        .radius = 3.18f, .intensity = 3.8f*flame, .color = {1,.435f,.108f}
    };
}
