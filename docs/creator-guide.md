# Creator quickstart

For artists and level/game designers with the Windows environment already set up. One project editor manages all levels, including **The Lantern Store**, **Moonlit Delivery Yard**, **Enemy Patrol Workshop**, **Guard Animation Workshop**, and **Sponza After Hours**.

## 1. Open the editor

For a playable interior with a rose window, a guard patrol and polished metal, try [Vesper Hall](vesper-hall.md). Its walkthrough covers placing light from a window, changing the artwork and measuring a viewpoint that you select during Play.

Open the **DarkLantern64 repository folder** in VS Code. Choose **Terminal → Run Task → DarkLantern64: Launch editor** and wait for the editor. Choose **File → Open level** to switch directly to a level. For the full catalog with titles and source filenames, choose **File → Levels**, select a **Project level** and click **Open**. Keep one project editor open and switch levels inside it. **File → Exit** or the window close button asks how to handle unsaved changes.

The default workspace shows **Objects**, **Viewport** and **Inspector**. Use the selector at the top left of any area to change its editor. To keep a tool visible while opening another, drag inward from a corner to split that area. Choose a different editor in the new area. See [workspace controls](editor-workspace.md) for resizing and joining areas.

There are two everyday tasks:

| Task | Use it to… |
| --- | --- |
| **Launch editor** | Build and open the project editor, then choose a level. |
| **Launch game** | Build saved levels included in the game menu and open that menu in Ares; also available with **Ctrl+Shift+B**. |

PowerShell alternatives, from the repository folder: `python tools/build.py --editor --run` opens the editor; `python tools/build.py --bundle content/level_bundle.json --run` builds and launches the game menu. Tests, captures and other specialist commands live in the [developer tools guide](developer-tools.md).

Game launches from VS Code and the editor's **Build** menu use Tiny3D on the N64's RSP by default. If this checkout predates that dependency setup, run `python tools/build_tiny3d.py --fetch` once from the repository folder. It explicitly fetches and builds the pinned library. Normal game builds use the local checkout. See the [setup notes](../tools/tiny3d/README.md) if preparation fails.

### Manage levels

The **Levels** panel lists source levels in `content/`, including levels that are not yet included in the game menu. **New level** creates a bounded starter room with a player spawn, switch, door and objective, built from the shared block model. **Duplicate** creates an independent copy of the selected saved level. Enter a unique **Source name** and **Title**, then click **Create**; the new level opens for editing. Shared meshes and textures remain shared.

Edit the open level's **Level title** and use **Save + Cook** to save it. **Include in game menu** controls whether **Launch game** and **Build → Run game menu in Ares** include the level. You can still use **Build → Run level in Ares** while a level is excluded from the menu. New and duplicated levels default to inclusion. A game bundle currently holds up to eight levels. If it is full, uncheck **Include in game menu** in the creation dialog to continue creating the level.

When you switch with unsaved edits, choose **Save and continue**, **Discard and continue**, or **Cancel**. Unsaved audio planning edits are protected too. **Delete** asks for confirmation, removes the level from the project and game menu, and archives its saved source under `.dev/editor/deleted-levels/`. Shared models and textures remain in place. The editor prevents deleting the last project level, or deleting or excluding the last level in the game menu. Keep committed source files as the durable history; deletion archives are local recovery files.

## 2. Make a level edit

For blockout and gameplay work, choose **Blockout & Groups** in an area's selector to create primitives,
group objects, snap or drop selections and reuse encounters. **Inspector → Interaction & collision** edits door
links, loot, objectives and collision proxies. Use **Play** on the menu bar
to test unsaved changes with the ROM's shared simulation; pause/step to inspect
behavior and stop to return to authoring. See the [Native Play guide](native-play-implementation.md).

Open **The Lantern Store**. If **Levels** is still open in the right-hand area, switch that area back to **Inspector**. Try a small edit to a crate.

1. Select **rotated-crate** in **Objects**.
2. In **Inspector**, change the middle **rotation** value from `28` to `40`. This turns the crate around its vertical axis.
3. Choose **File → Save + Cook**. Cooking converts your content for the preview and game.
4. Wait for the saved/refreshed confirmation, then play the change using the next section.

In **Viewport**, **middle-drag** orbits, **Shift + middle-drag** pans, and the **wheel** zooms. Left-click a mesh or choose it in **Objects** to select its gizmo. Choose **View → Transform mode → Translate / Rotate / Scale**; **Ctrl+T** cycles modes. Gizmo edits save with the level. Objects and viewport selection share the same inspector, bounding box and gizmo.

Positions use metres; **Y is up**. Rotations use degrees; scale values must stay positive. Collision boxes currently support Y rotation only: tilting an object with collision around X or Z fails cooking.

**Sponza After Hours** demonstrates two connected floors. Open it in **Levels**, then choose **Build → Run level in Ares**. Its start presets jump directly to the upper gallery, either stairway, the courtyard or the unlocked vault. The upper gallery is at Y `5.3`. Its floors and stairs have separate collision-only entities in **Objects**, so move both the visible model and its proxies when changing architecture. Put guard feet and patrol waypoints at the walking-surface height. See the [Sponza guide](sponza-study.md) for the encounter route and current navigation limits.

Lights expose radius, intensity (0–16) and color. Select a control to edit **Linked doors**. In the courtyard, choose **Environment** in an area's selector to adjust ambient light, moon, sky, fog and exposure. **Material** controls color, emission and existing texture dimensions. Changes affect every object using that material. Assign a new source image through the saved JSON or API as described in the [texture guide](texture-pipeline.md). Save + Cook refreshes these changes. Check final lighting in Ares because the desktop preview uses LightEngine's renderer.

Static night lighting is baked automatically during **Save + Cook** and game builds, so opening a level in the game only loads its prepared colors. Editing geometry, materials, lights or the environment regenerates the bake. Guards retain runtime lighting, and both door states are prepared. No additional task or export step is needed; see the [loading notes](level-loading.md).

Use **File → Save + Cook** or **Ctrl+S** to save canonical level content. Create and Edit actions update that same document. Native Play tests an isolated draft snapshot. Check final game lighting and collision in Ares.

### Place enemies and author patrols

1. Choose **Create → Enemy**, then set **Enemy type** in Inspector. **Watchman** and **Scout** use the shared animated guard in every supplied level; the Scout has faster movement and longer perception ranges. Change an existing actor's **Enemy type** in Inspector.
2. Edit **position** to place its feet on a floor. New enemies start at an existing actor or waypoint, so move them apart. **Save + Cook** creates the viewport model; select it in **Objects** to use the normal transform gizmo.
3. Leave **Behavior** on **Sentry** for a stationary lookout. Set the middle **rotation** value to choose its facing: `0` faces +Z, `90` faces +X. It can investigate and chase, then returns to its post.
4. For a patrol, click **Create + append waypoint** in the enemy's properties. Click the route entry to edit that waypoint's XYZ position. Reselect the enemy and repeat. With at least two points, choose **Patrol**. The ordered route loops, including the segment from the last point back to the first.
5. Use **Up**, **Down**, **Remove**, or **Append existing waypoint** to edit the route. Save + Cook shows new waypoint markers in the viewport. Walk every segment in Ares. The current AI follows straight segments and does not find detours around walls.

**Duplicate enemy and route** copies the enemy's settings and makes independent copies of its route points. Move the new enemy and its route to the intended location. **Delete enemy** removes the instance and leaves route points available for reuse. To remove a waypoint, first detach it from every patrol, then select it and choose **Edit → Delete selection**. Shared waypoints move for every route that uses them.

The guard's model, material and animations come from [one shared resource](shared-guard-resources.md). Updating its Blender asset changes every linked level after cooking. Placement, patrols and tuning remain specific to each enemy. Shared materials identify their source and are read-only in the level inspector.

Speed, sight and hearing normally inherit the selected code-defined type. Editing a value makes an instance override; **Use type default** restores inheritance. Existing levels retain their previous explicit tuning. A level may contain zero through 16 enemies, subject to geometry and frame-time budgets. See the [enemy authoring reference](enemy-authoring.md) for the example workshop and current limits.

## 3. Build, play, repeat

Choose **Build & Diagnostics** from an area's selector. Set **Test start** to the default spawn or a named start before launching a level.

- **Build + launch level** saves and cooks the open level, then builds and launches it directly.
- **Build + launch game menu** saves and cooks the open level, then builds the saved levels included in the game menu and launches the selector.
- **Save + Cook** saves and refreshes content without launching a game. **Build ROM** saves, cooks and builds the open level without launching Ares.

The **Launch game** VS Code task also opens the selector, but reads saved files directly. **Save + Cook first** when launching from VS Code. Close the previous Ares game window before launching another, and let each build finish before starting another.

For a developer-requested comparison with the CPU reference renderer, run `python tools/build.py --bundle content/level_bundle.json --renderer cpu --run`. Ordinary launches keep the RSP renderer; the two versions use separate build outputs.

In the game menu, use arrows or the stick to choose a level; left/right chooses a test start where available. Press **A/Start** to launch. During play, **Z + Start** returns to the selector and **B** resumes the paused run. On the keyboard these are **Z + Tab** and **N**. See the [level-select guide](level-select.md) for the menu and authored test starts.

Ares launches with 8 MiB enabled and these keyboard controls:

| Action | Keys |
| --- | --- |
| Move / strafe | **W/S** / **A/D** |
| Turn / look up and down | **Left/Right** / **Up/Down** arrows |
| Crouch / jump | **Z** / **Space** |
| Interact / make a noise | **E** / **N** |
| Restart / debug overlay | **R** / **Tab** |

Click Ares for keyboard focus. Find the switch, open the gate, and take the relic. **R** restarts the loaded level; build and launch again after edits.

On an N64 controller, the **stick looks in both axes** (up looks up). **C-Up/Down move forward/backward**, and **C-Left/Right strafe**. **Z** crouches, **L** jumps, **A** interacts, **B** makes noise, **R** restarts, and **Start** toggles debug.

## 4. Add a prop or bring in a model

For Blender-made props, use the [Blender asset workflow](blender-assets.md): edit and save the `.blend`, export an asset pack, import it into the level editor, and place reusable prefab instances. The supplied loot pack shares one small atlas across five modeled props. Enemies and waypoints have the controls described above.

For animated characters, start with [the guard animation workflow](guard-animation-prototype.md). Open **Guard Animation Workshop**, select a guard in **Objects**, then choose **Animation** in an area's selector and click **Focus guard**. Choose a clip, play or scrub it, experiment with **Blend preview**, and adjust **Attention yaw/pitch**. These controls preview motion without changing saved behavior. The current game uses idle and walking, with the default RSP renderer handling the guard's skeletal deformation. Run, notice and turn remain preview clips.

Edit and save [art/guard.blend](../art/guard.blend), then run `python tools/guard_assets.py` from the repository root. Return to the editor and **Save + Cook**, then choose **Build → Run level in Ares**. The exporter reads the saved Blender file, including its five named Actions and atlas. Save your edits in Blender before exporting.

For manual source editing, use the source shown in **Levels**; [content/first_room.json](../content/first_room.json) is The Lantern Store example. **Save and close the editor first.**

Duplicate `rotated-crate` in the `entities` array, name the copy `crate-two`, and set its position to `[-5, 0.65, -2]`. Every ID must be unique. Preserve existing gameplay IDs and their links; this prototype requires exactly one player start, door, control and objective, and allows zero through 16 enemies.

For your own static prop, export a triangulated, Y-up OBJ in metres to `content/models/`. Add `{"id":"mesh-my-prop","uri":"models/my-prop.obj"}` to `assets`, then use `mesh-my-prop` in a static object's `model` field. Textured models need OBJ UV coordinates on every face. Add source images under `content/textures/` and reference them in the material's **texture** recipe, then Save + Cook; see the [texture guide](texture-pipeline.md). Animated characters use the separate typed asset described in the guard workflow. Adjust the prop's box collider (`half_size` means half width/height/depth before scaling), or omit collision for decoration.

Save the JSON, run `python tools/compile_level.py content/first_room.json --validate-only` (substitute your source), then **Launch editor** and open the level to inspect it. Author in `content/`; generated previews in `build/` and `.dev/` are refreshed from source.

## When something goes wrong

- To recover missing or misplaced panels, choose **View → Restore default workspace**.
- **Cook/build error:** expand **Last compiler log** or **Last ROM build log**, or read the task terminal. Fix the named object/file and retry. Failed builds can leave an older ROM on disk.
- If the game looks unchanged, check the active level, close the previous Ares window, then use **Build → Run level in Ares**. If launching from VS Code, confirm **Save + Cook** succeeded first.
- **Audio planning:** **Audio Memory → Apply + Recalculate** saves a separate memory plan; it does not change game audio. See the [audio planning guide](audio-memory-planning.md).

For detailed editor behavior and automation, see the [editor reference](../editor/README.md).
