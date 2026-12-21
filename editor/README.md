# Project Editor

For a first editing session, follow the [creator quickstart](../docs/creator-guide.md). This page is the more detailed editor reference.

Level opening and automatic draft refresh now prepare in the background and
reuse unchanged cooked assets. Same-level refresh preserves the camera. See
[iteration performance and picking](../docs/editor-iteration.md) for measured
timings, cache invalidation, front-face selection and inspection commands.

Run **DarkLantern64: Launch editor** in VS Code, or `python tools/build.py --editor --run`. One project session manages all canonical levels and remembers the last opened level. Its queue, logs, and layout live in `.dev/editor/project/`. The desktop C++23 application uses the pinned LightEngine checkout in `external/LightEngine`.

The Windows build defaults to the native BUI provider and debug compilation.
Run `python tools/setup_editor.py` to prepare both pinned editor dependencies;
the BUI checkout defaults to the sibling path declared in `dependencies.json`.
An existing checkout at another HEAD is reported without resetting its work.
Matching checkouts may contain local source edits, which validation fingerprints.
The build helper forwards that local path as `BUI_SOURCE_DIR`. BUI compiles
through native Bazel targets. `BAZEL_SH`, `MSYS2_BASH`, or
`C:/msys64/usr/bin/bash.exe` selects the shell still needed by LightEngine's
shader genrules. Vulkan SDK must include `glslc` and shaderc headers.

For direct Bazel commands, set `BUI_SOURCE_DIR` to the desired checkout and
`BAZEL_SH` to the MSYS2 Bash executable. From `editor/`,
`bazelisk build //:darklantern64_project_editor --config=dbg` uses native BUI.
Add `--define=gui=imgui` to explicitly build the legacy provider. The native
workspace stores the complete split/join graph and editor assignments in
`.dev/editor/project/workspace-panels-v3.json`; older layout files are preserved.

**Levels** and **File > Open level** list every discovered version-2 level directly inside `content/`. **New level** creates a playable starter room with a switch, door, objective, and spawn; **Duplicate** copies a saved level. Open a level to edit its title, objects, patrols, materials, and lighting. **Include in game menu** controls membership in `content/level_bundle.json`; the browser also lists levels outside that bundle.

**Delete** asks for confirmation, removes the source and menu entry, and retains a recovery copy under `.dev/editor/deleted-levels/`. Shared assets remain available. Keep at least one project level and one bundled level. Switching or closing with unsaved changes offers **Save and continue**, **Discard and continue**, and **Cancel**, including audio planning changes.

**File → Save + Cook** and **Ctrl+S** save canonical content. **Build → Run level in Ares** saves and launches the current level at the selected **Test start**. **Build → Run game menu in Ares** saves the current level and launches the saved bundle. **Build → Build ROM** saves and builds without launching. The separate **Launch game** task builds the saved bundle without requiring the editor.

## Checking performance while you build

In a resident level, open **Build → Build diagnostics**. **Performance** counts placements against the compiler limits, including repeated meshes. Geometry estimates use the last cooked mesh sizes. Refresh draft diagnostics after a mesh import. Select one of the five largest placements to frame it and inspect its properties.

Walk to a costly view in Native Play, pause and use **Keep test start + stop**. This records the grounded player position, facing, crouch and door state. It returns to editing with a new start selected. Guard AI and time restart on the next run. Save to keep the new start. **Remove selected test start** and Undo let you manage the list. Resident levels support up to 16 starts in addition to the default spawn.

Choose **Test start → View from test start** to move the editing camera to the player's eye height and facing. The two **View** overlays follow that camera as you move through the level.

- **View → Geometry heatmap** counts triangle centres in each screen tile before occlusion. The legend names the object with the most centres in view. If one large object spans several rooms, splitting it along walls may help the renderer skip hidden sections.
- **View → Light overlap** samples the nearest preview surface in each tile. It counts point light radii and projected light volumes before shadows, masking and falloff. Look for lights spilling into neighbouring rooms. The colours show estimated coverage, independent of whether the runtime can bake the lighting.

Use **Build → Benchmark level in Ares** to save any edits and measure the default spawn and each authored **Test start** in turn. To iterate faster, choose a start and click **Test this start** in the diagnostics panel. The editor builds the same level configuration as **Run level in Ares**. Ares uses a private NTSC 8 MiB session with no host input or sound. Guest audio and simulation continue running.

Each sample skips two warm-up windows and measures six more. The worst live start ranks by repeated refreshes, then 95th percentile work time and peak work time. A frame above 16.67 ms can still present on time. Check both repeats and work time. The editor excludes caught or completed starts from the ranking and flags results when the saved level, draft, assets or recorded project sources change.

Choose **Inspect worst start in paused Play** to look around from the measured spawn. This opens the beginning of the scenario. The peak work frame may occur later as guards move. Results apply only to the sampled stationary viewpoints. Test moving routes separately and remeasure after SDK or emulator changes. Ares timing does not establish console performance.

Build manifests and profiles are retained under `build/level-benchmarks/`. The matching command line is `python tools/benchmark_level.py --level content/first_room.json`. Add `--preset default` or another test start ID to sample a single viewpoint. For a streaming mission use the [working-set and traversal tools](../docs/streaming-editor.md).

## Project files

Generated previews use real level names and distinct asset paths under `build/project/editor-assets/`. Texture paths include pixel hashes so edited images refresh. Runtime outputs retain `build/` for Lantern Store and `build/scenes/<stem>/` for other levels. Shared source models and images stay under `content/`.

`MODULE.bazel` and the pinned engine revision define dependencies. The generated `MODULE.bazel.lock` stays local because LightEngine's module extension caches absolute Vulkan SDK and Bazel checkout paths.

For isolated developer checks, the executable also accepts an absolute source path after its repository argument. Those sessions retain the old per-level queues: `.dev/editor/` for first_room, `.dev/editor/scenes/<stem>/` otherwise. Everyday editing uses the project session. Do not edit one source from two sessions.

## 3D content

Open **Vesper Hall** from Levels for a [walkthrough of window lighting and material authoring](../docs/vesper-hall.md). Try **Environment / Projected lights** to move the rose window beam. The wall decoration and its projection share a texture. **Inspector / Material / Replace image** can change both with one edit.

Use **Inspector → Material** for [brass, steel and near texture detail](../docs/editor-materials.md). **Make unique for this object** creates a level-local copy. Set ROM antialiasing under **Environment**.

**Objects** and **Inspector** edit the selected canonical version-2 level. The project restores the last opened level on launch. Models are freely positioned in XYZ metres, with Euler XYZ rotation in degrees and positive XYZ scale. The Y axis points up. There is no authoritative tile grid or map brush.

The **Viewport** displays meshes cooked from the same OBJ source geometry used by the N64 content header. Selecting an object in **Objects** or the viewport activates its Inspector, bounding box and gizmo. Use the **+** control beside an object, or Ctrl-click in the viewport, to extend the selection. Viewport transforms synchronize back to the canonical object by stable identity. Choose **View → Transform mode** for Translate, Rotate or Scale.

Every native area has a top-left editor selector, including Viewports. Change
any area to a project tool, split it inward from a corner, join it outward into
a neighbor, or drag a divider to resize it. Several areas can show the same
tool. The main menu uses content-sized **File**, **Edit**, **Create**, **View**,
**Build** and **Help** controls. See [the workspace guide](../docs/editor-workspace.md)
for selectors, split/join previews, divider context commands and cancellation.

## Enemies and patrol routes

Use **Create → Enemy / Waypoint** to add canonical objects. **Edit** provides duplicate and delete for the selected objects. Structural changes refresh through staged cooking; **File → Save + Cook** saves the validated document.

**Add enemy** starts a sentry at the selected enemy, waypoint, or player-spawn position; otherwise it uses an existing enemy or player spawn. Set its XYZ position in **Inspector** before playing. It reuses an existing guard's model/material/scale and clears numeric overrides so the selected code-defined type supplies the tuning. If there are no guards, the level must retain the `mesh-guard` and `mat-guard` assets. **Duplicate enemy** copies tuning and clones each distinct route waypoint once, preserving route order and repeated references. The initial copy overlaps its source until moved. Moving its spawn later does not move its route points; the command API can translate both during duplication.

Choose **Enemy type** in Inspector. Watchman and Scout currently share the placeholder 3D model, with separate movement, sight and hearing defaults defined in `src/enemy_types.def`. Changing type preserves explicit per-instance overrides. Each tuning control offers **Use type default**, which removes the override. Adding a type requires a code/catalog update and editor restart to load its fresh catalog.

Choose **Sentry** to face the authored Y rotation and return to that post after investigating. Choose **Patrol** to loop an ordered route. Both can hear, investigate, search and chase. To build a route:

1. Select an enemy and leave it in Sentry while placing points.
2. Use **Create + append waypoint** or **Append existing waypoint**. New points start at the last route point, or at the enemy when the route is empty.
3. Select the point's name in the route list and edit XYZ. After Save + Cook, use its viewport gizmo in the viewport.
4. Select the enemy again. Use **Up**, **Down**, and **Remove from route** to order the points. Enable Patrol after at least two points exist.

Removing enough points to leave fewer than two automatically switches the enemy to Sentry. Route removal keeps the waypoint object; deleting a waypoint still referenced by any enemy is refused. Existing waypoints may be shared: moving one affects every route that uses it. Deleting an enemy leaves its waypoints available for reuse or explicit deletion.

The current source/runtime capacity is 16 enemies and 32 points per route. This is an authoring bound, not a performance target. Patrol follows straight segments, without a navigation mesh or crowd avoidance; keep routes clear of walls and check encounters in the game. Sentries may retain 0–32 dormant route points while a designer prepares a patrol.

**Save + Cook** validates the staged document against assets in `content/`, saves canonical content, and reloads the preview. Invalid content preserves the last valid source and generated artifacts. The current collision cook accepts upright boxes following translation, yaw and scale; tilted models need separate upright collision proxies. **Build ROM** also invokes the root build. Desktop authoring checks do not establish that the evolving 3D runtime is playable on hardware.

## Audio Memory

This panel is a **planning tool**, not a measurement of the running game. It reads `build/generated/audio_memory_report.json`, produced from `content/audio_budget.json`. The example assets and encounter scenarios are hypothetical. The initial 256 KiB envelope is illustrative and has not been approved as a project allocation.

Choose a context or transition to inspect its RAM components, active channels, retained pools, overlap, allowances and unknown costs. ROM payload and container storage appear separately. Positive allowance remaining does not establish a verified fit.

**Adjust planning assumptions** exposes output rate, frames and count, retained pool provisioning, the optional RAM envelope, runtime/allocator allowances and reserve. With fixed frame counts, output rate changes buffer duration rather than byte allocation. Apply + Recalculate validates and saves the plan; Discard draft restores saved assumptions. Recalculate saved plan is disabled while a draft is unapplied. These actions do not alter the ROM or allocate game audio memory. Asset, voice, effect and scenario definitions are edited in the JSON manifest.

## Native Play and authoring

For streamed scenes, choose **Streaming** in an area's editor selector for region create, rename,
duplicate and delete, explicit home reassignment, atomic bidirectional gates,
and viewport minimum/maximum/center bounds handles. **Cook runtime preview**
shows the shared coordinator's complete published geometry while the full
authoring view remains available. Draft edits mark the cooked snapshot stale;
recook to update it. The Inspector and Objects list mark missing homes.
See the [streaming editor contract](../docs/streaming-editor.md) for identity,
capacity witnesses, camera controls and delayed-load inspection.

**Play** on the menu bar runs the same C physics, guard AI, interactions and
animation decisions as the ROM, from the active unsaved document. Pause, step,
restart and stop preserve authoring state. Choose **Blockout & Groups** in an area's editor selector for blockout primitives,
group transforms, snapping, drop-to-surface, undo/redo and encounter templates;
**Inspector → Interaction & collision** edits linked doors, loot, objectives and collision proxies.

See [Native Play and command reference](../docs/native-play-implementation.md)
for controls, automation arguments, replay verification and platform limits.
Use **Build → Run level in Ares** to save, build and launch the N64 ROM.

## Local command interface

`tools/editorctl.py` sends bounded JSON requests through `.dev/editor/project/requests` and waits for atomic responses. Use `--args-file` to avoid shell quoting. IDs and expiry times bound requests; inspect a timed-out response before retrying. No operation evaluates scripts or arbitrary commands.

`capture` saves the scene-only viewport. Use `capture --args '{"editor":true}'`
to save the composed native editor for visual checks of controls and overlays. Host captures do not
certify console timing or original hardware behavior.

The default queue stays fixed across level switches. Use `list_levels`, then `open_level` with `{"file":"moonlit_courtyard.json"}`. `inspect` reports source, preview path, catalog, dirty state, pending action, and canonical document. `--root` selects a project; `--level` addresses an isolated diagnostic session only.

`create_level` takes `name`, `title`, and optional `in_bundle`; `duplicate_level` also takes saved source `file`. `update_level` takes `file` with `title` and/or `in_bundle`. `delete_level` requires `file` and `confirmed:true`. Command switching refuses unsaved edits; save/apply them first. `play_level` accepts optional `start_preset`; `play_menu` opens the bundled selector. Both save current content.

Content operations include `import_asset_pack`, `add_prop`, `set_entity`, `add_enemy`, `duplicate_enemy`, `add_waypoint`, `delete_entity`, `set_environment`, `set_render_settings`, `set_material`, `make_material_unique`, `set_preview_transform`, `save`, `build`, `capture`, `get_layout`, `set_area_editor`, `split_area`, `join_areas`, `reset_layout`, `reload`, `get_audio_memory`, `set_audio_config`, `recalculate_audio`, and `quit`.

`inspect` also includes code-owned `enemy_types` and `preview_refresh_pending`. `report.enemy_instances` describes the last cook; recook after edits before treating it as current.

Enemy mutation arguments (all coordinates are XYZ metres):

```json
{"id":"yard-watch","enemy_type":"watchman","position":[3,0,-4]}
```

Pass this to `add_enemy`. All fields are optional; `id` is generated when omitted, `enemy_type` defaults to `watchman`, and only `behavior:"sentry"` is accepted at creation. Optional `template_id` chooses the existing guard whose visual model/material/transform is reused. `position` defaults as described above. The response contains `entity`, `dirty`, and `preview_refresh_pending`.

```json
{"id":"store-guard","new_id":"second-watch","position":[4,0,-4]}
```

Pass this to `duplicate_enemy`. `id` is required. `new_id` is generated when omitted; `position` defaults to the source spawn. Supplying a new position translates every cloned waypoint by the same offset. The response also contains `created_waypoints`. No waypoint is shared with the original route.

```json
{"id":"yard-corner","position":[6.5,0,-3]}
```

Pass this to `add_waypoint`. Both fields are optional, using a generated ID and the same placement fallback as Add enemy. It creates an unlinked waypoint; append its returned ID with `set_entity`.

```json
{"id":"yard-watch","patch":{"enemy_type":"scout","behavior":"patrol","patrol":["yard-corner","patrol-ne"],"speed":null}}
```

This `set_entity` patch atomically selects a type, assigns an ordered route, enables patrol, and removes the speed override. `speed`, `sight_range`, and `hearing_range` accept `null` to restore type defaults. Unknown types, broken waypoint references, and fewer than two points with Patrol are refused without modifying the document. An intermediate one-point route is valid for Sentry.

`delete_entity` accepts `{"id":"yard-watch"}`. It supports enemies and unused waypoints only. Referenced waypoints must first be removed from every route. Stable IDs use an ASCII letter followed by up to 63 ASCII letters, digits, `_`, or `-`, and must be unique across assets, materials and entities. Collision, support, and aggregate geometry budgets are checked by Save + Cook; invalid staged content preserves the saved source.

Example `set_entity` arguments:

```json
{"id":"tilted-rafter","patch":{"transform":{"position":[-4,3.3,-2],"rotation":[12,25,8],"scale":[6,0.28,0.3]}}}
```

Existing supported properties may be patched, and enemy type/behavior/route/tuning fields may be added. Scale belongs inside `transform` as an XYZ array.

Example `set_audio_config` arguments:

```json
{"scenario_id":"door-crossfade","patch":{"budget":{"ram_bytes":262144},"output":{"buffer_count":3}}}
```

The audio patch accepts numeric fields in `output`, `budget`, `buffer_pool`, and `allowances`; `{"budget":null}` clears the optional envelope. An unapplied UI draft blocks config patches. Apply also refuses to overwrite an externally changed manifest: discard the draft and recalculate the saved plan before editing again. `set_preview_transform` takes an object ID and a `transform` patch, exercising the same canonical synchronization used by viewport gizmos. `capture` produces a viewport PNG; pass `{"editor":true}` for the composed native editor. `quit` refuses unsaved scene changes, unapplied audio changes or an active build.

## Layout and verification

Routine `inspect` replies summarize each catalog entry's streaming metadata,
support status and counts. The complete catalog remains available through
`list_levels`; use the streaming and render diagnostic commands for detailed
working sets and cook witnesses.

First launch shows Objects, Viewport and Inspector. Each area's selector offers
all 15 project editors, including the Viewport. Corner drags split or join areas;
dividers resize them and offer split/join commands on right-click. Escape or
right-click cancels a pending operation. The limits are 32 areas and eight
active Viewports. **View → Restore default workspace** recovers the three-area
default.

The graph, stable area IDs and editor assignments persist in
`.dev/editor/project/workspace-panels-v3.json`. Old visibility preferences can
migrate one optional tool into the inspector area; remaining tools are available
through the selectors. Play and level confirmations use temporary layouts;
Stop restores the edit graph, and **Inspect** offers runtime inspection during
Play.

`get_layout` exposes each area's `area_id`, `editor`, geometry and viewport
channel, plus the engine viewport selection. `set_area_editor` accepts
`{"area_id":"inspector","editor":"Streaming"}`. `split_area` accepts
`{"area_id":"inspector","axis":"vertical","ratio":0.5}` or a `horizontal`
axis. `join_areas` accepts neighboring IDs as `{"keep":"inspector","remove":"area/0"}`.
The compatibility `set_panel` command selects a named tool in an existing area;
hiding it replaces matching editors while preserving geometry.

From `editor/`, run the CPU workspace checks without launching an editor:

```powershell
bazelisk test --config=dbg --test_env=BUI_GPU=0 //:native_ui_test //:native_panel_workspace_test
```

These tests cover retained widget and workspace behavior; they do not certify
GPU appearance or live viewport interaction. `python tools/verify_workspace.py --require-bui`
launches an isolated native editor for workspace and selection regression
checks and captures its default, split and paused layouts. Omit `--require-bui`
to allow the legacy provider's visibility checks.

Compiler tests cover version-2 validation, enemy type defaults, multiple actors and route references, collision placement, asset boundaries, dependency hashing, staged asset resolution, incremental cooking and XYZ changes reaching both targets. Run `python tools/verify_enemy_editor.py` after building the scene editor to create a private three-enemy test fixture, exercise the real file-command interface, then archive its JSON under the session queue’s evidence/ directory and remove the owned source, including on failure. The optional `--level content/<unused-name>.json` chooses a new filename; the verifier refuses to overwrite existing content and closes only its own editor process. Earlier live checks also cover transform synchronization, audio assumptions and preservation of invalid or externally changed plans. Workspace restart checks are separate from native N64/M64 runtime validation.

Run `python tools/verify_project_editor.py` after building to exercise level management, unsaved edits, source conflicts, and previews in a private copied project. See the [developer tools](../docs/developer-tools.md) for specialist checks.
