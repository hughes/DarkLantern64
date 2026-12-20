/* Walk the actual room and exercise the watchman's patrol and perception. */
#include "demo_level.h"
#include "meridian_archive.h"
#include "meridian_lantern.h"
#include "render_transform.h"
#include "tick.h"
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static DlGame game;

#define CHECK(test) do { if (!(test)) { \
    fprintf(stderr, "Meridian line %d failed %s at (%.3f, %.3f, %.3f), loot %u\n", \
            __LINE__, #test, game.player.x, game.player.y, game.player.z, (unsigned)game.loot_value); \
    exit(1); \
} } while (0)

static void update(DlInput input) {
    dl_game_update(&game, &input, DL_TICK_SECONDS);
    CHECK(!game.caught && !game.complete && game.enemies[0].state != DL_CHASE);
    CHECK(dl_position_clear(&game, game.player, .18f, game.crouched ? .95f : 1.65f));
    CHECK(dl_position_clear(&game, game.enemies[0].position, .2f, 1.65f));
}

static void lantern_shadow(void) {
    /* Two crouched eye positions inside the light's radius on opposite sides
     * of the armillary plinth. Keep the pose and every static light identical. */
    DlVec3 near = {-1.45f,.8f,-1.2f}, hidden = {.96f,.8f,-1.2f};
    DlVec3 lamp = game.lantern.position;
    CHECK(hypotf(hypotf(hidden.x-lamp.x, hidden.z-lamp.z), hidden.y-lamp.y) < game.lantern.radius);
    CHECK(dl_line_of_sight(&game, near, lamp));
    CHECK(!dl_line_of_sight(&game, hidden, lamp));
    DlGame unlit = game;
    unlit.lantern.intensity = 0;
    CHECK(dl_visibility(&game, near) > dl_visibility(&unlit, near) + .10f);
    CHECK(fabsf(dl_visibility(&game, hidden) - dl_visibility(&unlit, hidden)) < .001f);
}

/* Compare the gameplay socket with the renderer over idle, mixed and
 * walking poses, including active head tracking and wrapped clip times. */
static void attachment_poses(void) {
    const DlAnimationAsset *rig = NULL;
    for (int i=0; i<game.level->model_count; ++i) {
        const DlModelInstance *m = &game.level->models[i];
        if (m->role == DL_MODEL_GUARD) rig = game.level->meshes[m->mesh].animation;
    }
    CHECK(rig && rig->socket_count);
    DlGame sample = game;
    DlEnemy *guard = sample.enemies;
    /* The head can scan in either direction at the same planted pose.
     * A visible target overrides the glance even before awareness rises. */
    guard->animation_speed = .5625f;
    DlVec3 forward = {guard->position.x, guard->position.y+1.6f, guard->position.z-2};
    DlAnimationDecision up = dl_animation_decide(rig,guard,forward,2);
    DlAnimationDecision down = dl_animation_decide(rig,guard,forward,6);
    CHECK(up.head_yaw > .5f && up.head_pitch < -.1f);
    CHECK(down.head_yaw < -.5f && down.head_pitch > .1f);
    CHECK(up.second_time == down.second_time);
    guard->sees_player = true;
    DlAnimationDecision alert = dl_animation_decide(rig,guard,forward,2);
    CHECK(fabsf(alert.head_yaw) < .001f && fabsf(alert.head_pitch) < .001f);
    for (int state=DL_PATROL; state<=DL_CHASE; ++state) for (int i=0; i<33; ++i) {
        guard->state = (DlGuardState)state;
        guard->sees_player = state == DL_CHASE;
        guard->investigate_target = (DlVec3){3,1,2};
        guard->animation_speed = (i%5)*.1f;
        guard->animation_distance = i*.21f;
        guard->yaw = .37f*i;
        sample.elapsed = i*.18f;
        DlAnimationDecision d = dl_animation_decide(rig,guard,dl_player_eye(&sample),sample.elapsed);
        DlAnimMatrix full[DL_ANIMATION_MAX_BONES], single;
        CHECK(dl_animation_pose(rig,d.first,d.first_time,d.second,d.second_time,d.blend,
                                d.head_yaw,d.head_pitch,full));
        for (int b=0; b<rig->bone_count; ++b) {
            CHECK(dl_animation_bone_pose(rig,&d,b,&single));
            CHECK(!memcmp(&single,&full[b],sizeof single));
        }
        dl_meridian_lantern_update(&sample);
        CHECK(sample.lantern.intensity > 0);
        for (int j=0; j<rig->socket_count; ++j) if (!strcmp(rig->sockets[j].id,"hand_r")) {
            DlVec3 hand = dl_animation_point(&full[rig->sockets[j].bone],(DlVec3){-.325f,.842f,.028f});
            float s = sinf(guard->yaw), c = cosf(guard->yaw);
            CHECK(sample.lantern_grip.x == guard->position.x + c*hand.x + s*hand.z);
            CHECK(sample.lantern_grip.y == guard->position.y + hand.y);
            CHECK(sample.lantern_grip.z == guard->position.z - s*hand.x + c*hand.z);
        }
    }
}

static void patrol(void) {
    CHECK(dl_game_start(&game, &dl_demo_level, -1) && game.enemy_count == 1);
    attachment_poses();
    const DlEnemyDef *watch = game.level->enemies;
    const DlEnemy *guard = game.enemies;
    CHECK(watch->behavior == DL_BEHAVIOR_PATROL && watch->patrol_count == 8);
    int visited = 0;
    bool checked_shadow = false, footfall = false;
    float low = INFINITY, high = -INFINITY, back = INFINITY, front = -INFINITY;
    float length = 0;
    for (int i = 0; i < watch->patrol_count; ++i) {
        DlVec3 a = watch->patrol[i], b = watch->patrol[(i+1)%watch->patrol_count];
        length += hypotf(a.x-b.x, a.z-b.z);
    }
    CHECK(watch->speed > 0);
    int deadline = (int)ceilf(length / watch->speed + 1) * DL_TICK_RATE;
    int last_contact = 0;
    for (int i = 0; i < deadline && visited < watch->patrol_count; ++i) {
        int target = guard->patrol_index;
        CHECK(target >= 0 && target < watch->patrol_count);
        float yaw = guard->yaw;
        update((DlInput){0});
        CHECK(fabsf(remainderf(guard->yaw-yaw, 6.283185307f)) < .1f);
        CHECK(guard->state == DL_PATROL && !guard->sees_player && guard->awareness == 0);
        if (guard->patrol_index != target) {
            DlVec3 p = watch->patrol[target];
            CHECK(guard->patrol_index == (target+1) % watch->patrol_count);
            CHECK(hypotf(p.x-guard->position.x, p.z-guard->position.z) < .16f);
            ++visited;
        }
        for (int j = 0; j < game.event_count; ++j) {
            if (game.events[j].kind != DL_EVENT_GUARD_CONTACT) continue;
            CHECK(abs(i+1-last_contact-64) <= 1);
            last_contact = i+1;
            footfall = true;
        }
        DlVec3 grip = game.lantern_grip;
        float reach = (grip.x-guard->position.x)*sinf(guard->yaw) +
                      (grip.z-guard->position.z)*cosf(guard->yaw);
        CHECK(hypotf(grip.x-guard->position.x, grip.z-guard->position.z) < .9f);
        CHECK(hypotf(grip.x-game.lantern.position.x, grip.z-game.lantern.position.z) < .2f);
        CHECK(game.lantern.position.y > 0 && game.lantern.position.y < grip.y);
        CHECK(isfinite(game.lantern.intensity) && game.lantern.intensity > 0);
        back = fminf(back, reach);
        front = fmaxf(front, reach);
        low = fminf(low, game.lantern.intensity);
        high = fmaxf(high, game.lantern.intensity);
        if (!checked_shadow && guard->position.z < -1.2f) {
            lantern_shadow();
            checked_shadow = true;
        }
    }
    CHECK(visited == watch->patrol_count && footfall && checked_shadow);
    CHECK(high > low && front-back > .05f);
}

#ifdef DL_MERIDIAN_LISTEN
static void listening_take(void) {
    CHECK(dl_game_start(&game,&dl_demo_level,-1) && game.enemy_count==1);
    const DlEnemy *guard = game.enemies;
    float distance = 0;
    for (int tick = 1; tick <= 864; ++tick) {
        DlVec3 before = game.lantern_grip;
        update((DlInput){0});
        CHECK(guard->state==DL_PATROL && !guard->heard_sound && !guard->sees_player);
        DlVec3 grip = game.lantern_grip;
        if (tick > 30) {
            CHECK(hypotf(hypotf(grip.x-before.x,grip.z-before.z),grip.y-before.y)<.035f);
        }
        if (tick==264) distance=guard->animation_distance;
        if (tick>=264 && tick<=648) {
            CHECK(fabsf(guard->position.z-.05f)<.001f && guard->animation_distance==distance);
            CHECK(hypotf(grip.x-game.lantern.position.x,grip.z-game.lantern.position.z)<.001f);
            if (tick>264) for (int i=0; i<game.event_count; ++i)
                CHECK(game.events[i].kind!=DL_EVENT_GUARD_CONTACT);
        }
        if (tick>=384 && tick<=552) CHECK(grip.y>1.50f && game.lantern.position.y>1.16f);
        if (tick>=696) CHECK(grip.y<1.15f);
    }
    CHECK(guard->position.z < -1.8f);
}
#endif

static int start_index(const char *name) {
    for (int i = 0; i < dl_demo_level.test_start_count; ++i)
        if (!strcmp(dl_demo_level.test_starts[i].id, name)) return i;
    CHECK(false);
    return -1;
}

static void archive_lights(void) {
    DlLevel level = dl_demo_level;
    DlArchive state = {0};
    CHECK(!dl_archive_set(&state, 4, 4, true));
    CHECK(dl_archive_init(&state, &level));
    CHECK(level.lights == state.lights && level.lights != dl_demo_level.lights);
    CHECK(state.desk == 4 && state.pier == 4 && state.transport);
    size_t bytes = level.light_count * sizeof(DlLight);
    CHECK(!memcmp(level.lights, dl_demo_level.lights, bytes));
    CHECK(dl_game_start(&game, &level, start_index("archive")));

    /* Hold the camera, watchman and all other lights fixed. Both candles
     * reach the aisle. The desk and the pier each occlude a second probe. */
    DlVec3 aisle = {-5.45f,1.5f,.35f};
    const int lamps[] = {DL_ARCHIVE_DESK, DL_ARCHIVE_PIER};
    const DlVec3 shade[] = {{-5.67f,.22f,-.74f}, {-4.25f,1.5f,-4.15f}};
    CHECK(dl_archive_set(&state, 0, 0, true));
    float base = dl_visibility(&game, aisle), gain[2];
    for (int i = 0; i < 2; ++i) {
        const DlLight *lamp = &level.lights[lamps[i]];
        DlVec3 p = lamp->position, q = shade[i];
        CHECK(hypotf(hypotf(p.x-q.x,p.z-q.z),p.y-q.y) < lamp->radius);
        CHECK(dl_line_of_sight(&game, aisle, p) && !dl_line_of_sight(&game, q, p));
        float shadow = dl_visibility(&game, q);
        CHECK(dl_archive_set(&state, i == 0 ? 4 : 0, i == 1 ? 4 : 0, true));
        gain[i] = dl_visibility(&game, aisle) - base;
        CHECK(gain[i] > .01f && fabsf(dl_visibility(&game, q) - shadow) < .0001f);
        CHECK(dl_archive_set(&state, 0, 0, true));
    }
    for (unsigned desk = 0; desk <= 4; ++desk) for (unsigned pier = 0; pier <= 4; ++pier) {
        float expected = fminf(1, base + .25f*(desk*gain[0] + pier*gain[1]));
        for (int mode = 0; mode < 2; ++mode) {
            CHECK(dl_archive_set(&state, desk, pier, mode));
            CHECK(state.desk == desk && state.pier == pier && state.transport == mode);
            CHECK(fabsf(dl_visibility(&game, aisle) - expected) < .0001f);
        }
    }
    CHECK(dl_archive_set(&state, 0, 2, false));
    CHECK(!dl_archive_set(&state, 5, 1, true) && !dl_archive_set(&state, 1, 5, true));
    CHECK(!state.desk && state.pier == 2 && !state.transport);
    CHECK(level.lights[DL_ARCHIVE_DESK].intensity == 0);
    CHECK(level.lights[DL_ARCHIVE_PIER].intensity == .5f*dl_demo_level.lights[DL_ARCHIVE_PIER].intensity);
    CHECK(dl_archive_init(&state, &level) && state.desk == 4 && state.pier == 4 && state.transport);
    CHECK(!memcmp(level.lights, dl_demo_level.lights, bytes));

    bool dust = true;
    CHECK(dl_archive_controls(&state, true, DL_ARCHIVE_LEFT, &dust));
    CHECK(dl_archive_controls(&state, true, DL_ARCHIVE_LEFT, &dust));
    CHECK(state.desk == 0 && state.pier == 4);
    CHECK(dl_archive_controls(&state, false, DL_ARCHIVE_LEFT, &dust));
    CHECK(!dl_archive_controls(&state, false, 0, &dust) && dust);
    CHECK(dl_archive_controls(&state, true, DL_ARCHIVE_RIGHT, &dust));
    CHECK(state.desk == 0 && state.pier == 0);
    CHECK(dl_archive_controls(&state, true, DL_ARCHIVE_UP, &dust));
    CHECK(!state.transport && !state.desk && !state.pier);
    CHECK(dl_archive_controls(&state, true, DL_ARCHIVE_DOWN, &dust));
    CHECK(state.transport && state.desk == 4 && state.pier == 4);
    CHECK(dl_archive_controls(&state, true, 0, &dust));
    CHECK(!dl_archive_controls(&state, false, 0, &dust) && dust);
    CHECK(dl_archive_controls(&state, true, 0, &dust));
    CHECK(!dl_archive_controls(&state, false, 0, &dust) && !dust);

    DlLight wrong[DL_ARCHIVE_CAPACITY];
    memcpy(wrong, dl_demo_level.lights, bytes);
    level.lights = wrong;
    wrong[DL_ARCHIVE_DESK] = wrong[DL_ARCHIVE_PIER];
    CHECK(!dl_archive_init(&state, &level) && level.lights == wrong);
    level = dl_demo_level;
    level.light_count = DL_ARCHIVE_CAPACITY + 1;
    CHECK(!dl_archive_init(&state, &level));
    level.light_count = DL_ARCHIVE_PIER;
    CHECK(!dl_archive_init(&state, &level));
}

static void archive_perception(void) {
    DlLevel level = dl_demo_level;
    DlArchive state;
    CHECK(dl_archive_init(&state, &level));
    float signals[3];
    /* Replay the first investigation tick from the same preset. Freezing the
     * displayed wall must preserve the watchman's actual view of the player. */
    for (int pass = 0; pass < 3; ++pass) {
        CHECK(dl_archive_set(&state, pass == 0 ? 0 : 4, 0, pass != 2));
        CHECK(dl_game_start(&game, &level, start_index("archive")) && game.enemy_count == 1);
        update((DlInput){.noise=true});
        CHECK(game.enemies[0].heard_sound && game.enemies[0].state == DL_INVESTIGATE);
        signals[pass] = game.enemies[0].sight_signal;
    }
    CHECK(signals[1] > signals[0] && signals[1] == signals[2]);
}

static void chamber_lights(void) {
    DlLevel level = dl_demo_level;
    DlArchive state = {0};
    uint8_t levels[DL_CHAMBER_LAMPS] = {0};
    CHECK(!dl_chamber_set(&state, levels, true));
    CHECK(dl_archive_init(&state, &level) && level.light_count > DL_CHAMBER_LAMPS);
    CHECK(dl_game_start(&game, &level, -1));
    CHECK(game.lantern.intensity > 0);
    DlLight carried = game.lantern;

    /* Probe each emitter with the player and watchman held at spawn. The
     * moving lantern and cool rose light remain live throughout the sweep. */
    for (unsigned i = 0; i < DL_CHAMBER_LAMPS; ++i) {
        CHECK(dl_chamber_set(&state, levels, true));
        DlVec3 probe = level.lights[i].position;
        float dark = dl_visibility(&game, probe);
        for (unsigned step = 1; step <= 4; ++step) {
            levels[i] = step;
            CHECK(dl_chamber_set(&state, levels, false));
            CHECK(level.lights[i].intensity == dl_demo_level.lights[i].intensity * (.25f*step));
            CHECK(state.desk == levels[DL_ARCHIVE_DESK] && state.pier == levels[DL_ARCHIVE_PIER]);
            float lit = dl_visibility(&game, probe);
            CHECK(lit > dark && !state.transport);
            CHECK(dl_chamber_set(&state, state.levels, true));
            CHECK(state.transport && dl_visibility(&game, probe) == lit);
        }
        levels[i] = 0;
    }
    CHECK(!memcmp(&game.lantern, &carried, sizeof carried));
    for (int i = DL_CHAMBER_LAMPS; i < level.light_count; ++i)
        CHECK(!memcmp(level.lights+i, dl_demo_level.lights+i, sizeof(DlLight)));

    for (unsigned i = 0; i < DL_CHAMBER_LAMPS; ++i) levels[i] = i % 5;
    CHECK(dl_chamber_set(&state, levels, true));
    CHECK(dl_archive_set(&state, 3, 0, false));
    levels[DL_ARCHIVE_DESK] = 3;
    levels[DL_ARCHIVE_PIER] = 0;
    CHECK(!memcmp(state.levels, levels, sizeof levels));
    /* A malformed final entry must not partially apply earlier changes. */
    memset(levels, 4, sizeof levels);
    levels[DL_CHAMBER_LAMPS-1] = 5;
    CHECK(!dl_chamber_set(&state, levels, true) && !dl_chamber_set(&state, NULL, true));
    CHECK(!state.transport && state.desk == 3 && state.pier == 0);
    CHECK(state.levels[0] == 0 && level.lights[0].intensity == 0);
    CHECK(dl_archive_init(&state, &level));
    CHECK(!memcmp(level.lights, dl_demo_level.lights, level.light_count*sizeof(DlLight)));
    level.light_count = DL_CHAMBER_LAMPS - 1;
    CHECK(!dl_archive_init(&state, &level));
}

static void chamber_controls(void) {
    DlLevel level = dl_demo_level;
    DlArchive state;
    bool dust = true;
    CHECK(dl_archive_init(&state, &level) && state.selected == DL_ARCHIVE_DESK);
    CHECK(!dl_chamber_controls(&state, false, 0, &dust, true, false, false));
    CHECK(state.selected == DL_ARCHIVE_DESK);
    CHECK(dl_chamber_controls(&state, true, 0, &dust, true, false, false));
    CHECK(state.selected == 0);
    CHECK(dl_chamber_controls(&state, true, 0, &dust, true, false, false));
    CHECK(state.selected == DL_CHAMBER_LAMPS-1);
    CHECK(!dl_archive_controls(&state, false, 0, &dust) && dust);

    const char *labels[DL_CHAMBER_LAMPS];
    for (unsigned i = 0; i < DL_CHAMBER_LAMPS; ++i) {
        CHECK(dl_chamber_controls(&state, true, 0, &dust, false, true, false));
        CHECK(state.selected == i);
        labels[i] = dl_chamber_label(&state);
        CHECK(*labels[i] && strlen(labels[i]) <= 13);
        for (unsigned j = 0; j < i; ++j) CHECK(strcmp(labels[i], labels[j]));
        CHECK(dl_archive_controls(&state, true, DL_ARCHIVE_LEFT, &dust));
        CHECK(dl_archive_controls(&state, true, DL_ARCHIVE_LEFT, &dust));
        CHECK(state.levels[i] == 0);
    }
    CHECK(dl_archive_controls(&state, true, DL_ARCHIVE_RIGHT, &dust));
    CHECK(state.pier == 1 && state.desk == 0 && state.levels[state.selected] == 0);
    CHECK(dl_archive_controls(&state, true, DL_ARCHIVE_UP, &dust) && !state.transport);
    for (unsigned step = 0; step < 5; ++step) {
        CHECK(dl_chamber_controls(&state, true, 0, &dust, false, false, true));
        CHECK(!state.transport);
        for (unsigned i = 0; i < DL_CHAMBER_LAMPS; ++i) CHECK(state.levels[i] == step);
    }
    CHECK(dl_chamber_controls(&state, true, 0, &dust, false, false, true));
    CHECK(!state.desk && !state.pier);
    CHECK(dl_archive_controls(&state, true, DL_ARCHIVE_DOWN, &dust));
    CHECK(state.selected == DL_ARCHIVE_DESK && state.transport);
    for (unsigned i = 0; i < DL_CHAMBER_LAMPS; ++i) CHECK(state.levels[i] == 4);
    CHECK(!dl_archive_controls(&state, false, 0, &dust) && dust);
}

static void exposure(void) {
    int start = start_index("archive");
    float crouched_light = 0, crouched_awareness = 0;
    for (int pass = 0; pass < 2; ++pass) {
        CHECK(dl_game_start(&game, &dl_demo_level, start) && game.enemy_count == 1);
        DlVec3 eye = game.enemies[0].position;
        eye.y += 1.5f;
        CHECK(dl_line_of_sight(&game, eye, dl_player_eye(&game)));
        CHECK(!dl_line_of_sight(&game, eye, (DlVec3){-5.5f,1.5f,2.45f})); /* West pier. */
        /* From the same archive spot, draw his attention with the same noise. */
        bool crouch = pass == 0;
        update((DlInput){.noise=true, .crouch=crouch});
        CHECK(game.enemies[0].heard_sound && game.enemies[0].state == DL_INVESTIGATE);
        for (int tick = 1; tick < DL_TICK_RATE/2; ++tick) update((DlInput){.crouch=crouch});
        if (crouch) {
            crouched_light = game.visibility;
            crouched_awareness = game.enemies[0].awareness;
        } else {
            CHECK(game.enemies[0].sees_player && game.visibility > crouched_light);
            CHECK(game.enemies[0].awareness > crouched_awareness);
        }
    }
    bool detected = false;
    for (int i = 0; i < 6 * DL_TICK_RATE && !game.caught; ++i) {
        dl_game_update(&game, &(DlInput){0}, DL_TICK_SECONDS);
        if (game.event == DL_EVENT_DETECTED && game.enemies[0].state == DL_CHASE) detected = true;
    }
    CHECK(detected && game.caught);
    update((DlInput){.restart=true});
    CHECK(game.enemies[0].state == DL_PATROL && game.enemies[0].awareness == 0);
}

static float turn_to(float dx, float dz) {
    float error = remainderf(game.yaw - atan2f(dx, dz), 6.283185307f);
    return fminf(1, fmaxf(-1, error / (2.3f * DL_TICK_SECONDS)));
}

static void walk(float x, float y, float z) {
    for (int i = 0; i < 12 * DL_TICK_RATE; ++i) {
        float dx = x - game.player.x, dz = z - game.player.z;
        if (hypotf(dx, dz) < .042f) {
            if (game.grounded && fabsf(y - game.player.y) < .005f) return;
            update((DlInput){0});
        } else {
            float turn = turn_to(dx, dz);
            update((DlInput){.turn = turn, .forward = fabsf(turn) < .5f});
        }
    }
    fprintf(stderr, "Blocked walking to (%.3f, %.3f, %.3f)\n", x, y, z);
    CHECK(false);
}

static void gate_panels(void) {
    /* Use the renderer's actual hinge and world transforms, then project the
     * leaves back to the wall to check the four original texture mappings. */
    unsigned visible = 0;
    for (int i = 0; i < game.level->model_count; ++i) {
        const DlModelInstance *model = &game.level->models[i];
        if (strcmp(model->id,"north-gate") && strncmp(model->id,"gate-",5)) continue;
        if (!dl_game_model_visible(&game,model)) continue;
        const DlMesh *mesh = &game.level->meshes[model->mesh];
        CHECK(mesh->uvs && model->double_sided);
        int tile = model->texture;
        CHECK(tile == 0 || tile == 1 || tile == 5 || tile == 6);
        CHECK(!(visible & (1u<<tile)));
        visible |= 1u<<tile;
        float hinge = INFINITY;
        for (int j = 0; j < mesh->vertex_count; ++j) hinge = fminf(hinge,mesh->vertices[j].x);
        DlRenderPoseCache pose = {0};
        CHECK(dl_render_pose_cache_update(&pose,false,&model->position,&model->rotation,&model->scale,
                                          dl_game_model_open(&game,model),hinge,0));
        for (int j = 0; j < mesh->vertex_count; ++j) {
            DlVec3 p = dl_render_matrix_point(&pose.world,mesh->vertices[j]);
            float sign = tile < 5 ? -1 : 1;
            if (game.door_open) CHECK(fabsf(p.x-sign*1.17f) < .001f);
            else CHECK(fabsf(p.z+9) < .001f);
            float x = game.door_open ? sign*(p.z+10.17f) : p.x;
            float u = (x/3.12f + (tile < 5)) * (63.f/64);
            float v = tile%5 ? (p.y-2.22f)/2.30f : p.y/2.22f;
            CHECK(fabsf(mesh->uvs[j].u-u) < .001f);
            CHECK(fabsf(mesh->uvs[j].v-31*(1-v)/32) < .001f);
        }
    }
    CHECK(visible == ((1u<<0)|(1u<<1)|(1u<<5)|(1u<<6)));
}

static void gate_hearing(void) {
    /* Revisit the same watchman and listener poses across the threshold.
     * world_sound samples guard contacts ten centimetres above his feet. */
    DlGame saved = game;
    game.enemies[0].position = (DlVec3){0,.54f,-7.55f};
    game.enemies[0].yaw = 3.14159265f;
    DlVec3 source = game.enemies[0].position;
    source.y += .1f;
    CHECK(dl_line_of_sight(&game,dl_player_eye(&game),source) == game.door_open);
    update((DlInput){.noise = true});
    CHECK(game.enemies[0].heard_sound == game.door_open);
    CHECK(game.enemies[0].sees_player == game.door_open);
    game = saved;
}

static void gate(void) {
    CHECK(dl_game_start(&game,&dl_demo_level,start_index("threshold")));
    CHECK(game.grounded && !game.door_open && game.level->light_count == 14);
    gate_panels();
    DlVec3 sill = {0,.54f,-9}, eye = dl_player_eye(&game);
    DlVec3 lamp = game.level->lights[13].position;
    DlGameQueryDiagnostic query;
    CHECK(dl_game_diagnose_position(&game,sill,.18f,1.65f,&query));
    CHECK(!query.clear && query.door && query.object_index >= 0);
    CHECK(!dl_line_of_sight(&game,eye,lamp));
    float closed = dl_visibility(&game,eye);
    for (int i = 0; i < DL_TICK_RATE; ++i) update((DlInput){.forward = 1});
    CHECK(game.player.z > -8.76f && game.player.z < -8.70f);
    update((DlInput){.use = true});
    CHECK(game.door_open && game.event == DL_EVENT_DOOR && !game.collected_objects);
    CHECK(dl_game_object_open(&game,query.object_index) && game.object_revision == 1);
    gate_panels();
    CHECK(dl_position_clear(&game,sill,.18f,1.65f));
    CHECK(dl_line_of_sight(&game,eye,lamp) && dl_visibility(&game,eye) > closed + .2f);
    walk(0,.54f,-9);
    CHECK(dl_game_door_occupied(&game,query.object_index));
    update((DlInput){.use = true});
    CHECK(game.door_open && game.object_revision == 1);
    walk(0,.54f,-12.10f);
    CHECK(!dl_position_clear(&game,(DlVec3){0,.54f,-12.65f},.18f,1.65f));
    walk(0,.54f,-9.95f);
    gate_hearing();
    update((DlInput){.use = true});
    CHECK(!game.door_open && game.event == DL_EVENT_DOOR && game.object_revision == 2);
    gate_panels();
    gate_hearing();
    CHECK(!dl_position_clear(&game,sill,.18f,1.65f));
    CHECK(!dl_line_of_sight(&game,eye,lamp) && fabsf(dl_visibility(&game,eye)-closed) < .001f);
    update((DlInput){.use = true});
    CHECK(game.door_open);
    walk(0,.54f,-7.55f);
    update((DlInput){.restart = true});
    CHECK(!game.door_open && !game.open_objects && !game.object_revision);
    gate_panels();
}

static void pickup(unsigned value, bool crouch) {
    const DlModelInstance *model = NULL;
    int object = -1;
    for (int i = 0; i < game.level->object_count; ++i) {
        const DlObjectDef *item = &game.level->objects[i];
        if (item->kind == DL_OBJECT_LOOT && item->value == value) object = i;
    }
    CHECK(object >= 0);
    const DlObjectDef *item = &game.level->objects[object];
    for (int i = 0; i < game.level->model_count; ++i) {
        const DlModelInstance *candidate = &game.level->models[i];
        if (!strcmp(candidate->id, item->id)) model = candidate;
    }
    CHECK(model && model->role == DL_MODEL_LOOT && dl_game_model_visible(&game, model));
    float dx = item->position.x - game.player.x, dz = item->position.z - game.player.z;
    for (int i = 0; i < 2 * DL_TICK_RATE && fabsf(turn_to(dx, dz)) > .01f; ++i)
        update((DlInput){.turn = turn_to(dx, dz), .crouch = crouch});
    CHECK(fabsf(turn_to(dx, dz)) <= .01f);
    unsigned before = game.loot_value;
    uint64_t collected = game.collected_objects | (UINT64_C(1) << object);
    update((DlInput){.use = true, .crouch = crouch});
    CHECK(game.event == DL_EVENT_OBJECTIVE && game.loot_value == before + value);
    CHECK(game.collected_objects == collected && !dl_game_model_visible(&game, model));
    update((DlInput){.crouch = crouch});
    update((DlInput){.use = true, .crouch = crouch});
    CHECK(game.loot_value == before + value && game.collected_objects == collected);
}

static void loot(void) {
    CHECK(dl_game_start(&game, &dl_demo_level, -1));
    CHECK(game.grounded && game.level->object_count == 4 && game.enemy_count == 1);
    update((DlInput){.use = true});
    CHECK(!game.collected_objects && game.loot_value == 0);

    /* Pass between the first piers and the foot of the stair. Each destination
     * is just inside the tread, before the player radius reaches the next one. */
    walk(0, 0, 7.55f);
    walk(6.46f, 0, 7.55f);
    for (int i = 0; i < 20; ++i) walk(6.46f, .18f * (i+1), 6.81f - .32f*i);
    walk(6.46f, 3.60f, -5.71f);
    pickup(125, false); /* Jewel on the gallery plinth. */

    walk(6.46f, 0, 7.55f);
    walk(-5.50f, 0, 7.55f);
    walk(-5.50f, 0, 0);
    pickup(50, false); /* Goblet on the writing desk. */

    walk(1.18f, 0, 0);
    walk(1.18f, .54f, -7.29f);
    pickup(25, true); /* Purse at ankle height by the gate. */
    CHECK(game.loot_value == 200 && game.collected_objects == 7 && !game.door_open);
    update((DlInput){.restart = true});
    CHECK(!game.loot_value && !game.collected_objects && game.grounded);
    CHECK(game.enemies[0].state == DL_PATROL && game.enemies[0].animation_distance == 0);
}

static void indexed_routes(void) {
    /* The ROM prepares this index before play. Compare with scalar contacts
     * through idle turns, the gallery steps and both sides of the moving gate. */
    DlQueryCache cache;
    DlLevel level=dl_demo_level;
    CHECK(!level.floor_count && dl_game_prepare_query_cache(&cache,&level));
    level.query_cache=&cache;
    for(int gate_route=0;gate_route<2;++gate_route){
        CHECK(dl_game_start(&game,&level,-1));
        game.player=gate_route?(DlVec3){0,0,-5.9f}:(DlVec3){6.4f,0,7.35f};
        DlGame scalar=game;
        scalar.level=&dl_demo_level;
        for(int i=-60;i<120;++i)for(int tick=0;tick<2;++tick){
            DlInput input={0};
            if(i>=0)input=gate_route?
                (DlInput){.forward=i<64||i>=105,.use=i==33&&!tick,.turn=i>=64&&i<105}:
                (DlInput){.forward=i<103,.turn=i>=98?-1:0,.look=i>=98?-.51f:0};
            DlLight lamp=scalar.lantern;
            dl_game_update(&game,&input,DL_TICK_SECONDS);
            dl_game_update(&scalar,&input,DL_TICK_SECONDS);
            CHECK(!game.caught && !game.complete && game.door_open==scalar.door_open);
            CHECK(!memcmp(&game.player,&scalar.player,sizeof game.player));
            CHECK(game.grounded==scalar.grounded && game.vertical_velocity==scalar.vertical_velocity);
            CHECK(!memcmp(&game.enemies[0].position,&scalar.enemies[0].position,sizeof game.player));
            CHECK(game.visibility==scalar.visibility && game.enemies[0].sees_player==scalar.enemies[0].sees_player);
            /* Visibility samples the previous lamp pose until the tick ends. */
            DlLight next=scalar.lantern;
            scalar.lantern=lamp;
            CHECK(game.visibility==dl_visibility(&scalar,dl_player_eye(&scalar)));
            scalar.lantern=next;
        }
        CHECK(gate_route?(game.door_open&&game.player.z<-9):game.player.y>3.59f);
    }
}

int main(int argc, char **argv) {
    CHECK(argc == 2);
    if (!strcmp(argv[1],"patrol")) patrol();
#ifdef DL_MERIDIAN_LISTEN
    else if (!strcmp(argv[1],"listen")) listening_take();
#endif
    else if (!strcmp(argv[1],"exposure")) exposure();
    else if (!strcmp(argv[1],"archive")) archive_lights();
    else if (!strcmp(argv[1],"archive-perception")) archive_perception();
    else if (!strcmp(argv[1],"chamber-lights")) chamber_lights();
    else if (!strcmp(argv[1],"chamber-controls")) chamber_controls();
    else if (!strcmp(argv[1],"gate")) gate();
    else if (!strcmp(argv[1],"loot")) loot();
    else if (!strcmp(argv[1],"indexed")) indexed_routes();
    else return 2;
    return 0;
}
