# Editor workspace

The Windows editor uses LightEngine's native BUI provider by default. Its GPU
widgets and scene viewports share the engine's Vulkan device and frame loop.
The main menu uses compact controls sized to their text, with **File**, **Edit**,
**Create**, **View**, **Build** and **Help** beside the Play controls. The default
workspace has **Objects**, **Viewport**, and **Inspector**. Choose an
object in the list or viewport to select its inspector and bounds. Use the **+**
control beside an object to add or remove it from the project selection;
Ctrl-click in the viewport also extends selection. The gizmo acts on the active object.
Use **Blockout & Groups** for a transform of the whole selection.

| Task | Entry point |
| --- | --- |
| Open a level; save | File |
| Create, duplicate or manage levels | File → Levels |
| Add primitives, props or gameplay objects | Create |
| Undo, redo, duplicate, delete | Edit |
| Translate, rotate or scale gizmo | View → Transform mode; Ctrl+T cycles |
| Lighting or animation preview | Area selector → Environment / Animation |
| Test the current draft | Play on the menu bar |
| Pause, step, restart or stop | Menu bar during Play |
| Inspect runtime state | Inspect during Play; area selector → Play Inspector |
| Build or launch the console version | Build |
| Change the tool shown in an area | Its top-left editor selector |
| Restore the three-panel workspace | View → Restore default workspace |
| Keyboard and camera controls | Help → Controls |

Interaction and collision fields are sections of the selected object's
Inspector. The separate Interactions panel and duplicate engine Entity List /
Selected Entity panels are removed from the project workspace. Asset import,
blockout, animation, environment, audio planning and diagnostics remain available
on demand. Collision and guard-sight overlays start off and can be enabled in View.

**Renderer resources** browses real CPU texture assets and cooked texture sources
with thumbnails, dimensions, format/color-space details and channel previews.
Zoom, normalized image centers and exposure inspect a selected source without
changing it. Preview copies are bounded to 24 thumbnails and one image up to
512 pixels per side. GPU-only intermediate render targets and async textures
without a decodable cooked source are unavailable in this browser.

## Area editors and layout

Every area, including each Viewport, has a single-choice editor dropdown at its
top left. It offers **Viewport**, **Objects**, **Inspector**, **Levels**,
**Blockout & Groups**, **Assets**, **Environment**, **Animation**, **Streaming**,
**Play Inspector**, **Build & Diagnostics**, **Project Status**, **Audio Memory**,
**Renderer resources** and **Controls**. Changing the editor keeps the area's
geometry. Several areas can display the same editor; they share the canonical
scene and selection. There is no separate Window menu or tabbed Tools container.

Hover an area's corner, then drag:

- Drag inward to split it. Horizontal movement proposes a vertical division;
  vertical movement proposes a horizontal division. The new area starts with
  the same editor, and its selector can choose another one.
- Drag outward across a shared edge into a neighboring area to preview a join.
  The preview shows the merge direction and affected area; the source editor
  fills the joined region when released.
- Press Escape or right-click before release to cancel.

Drag a divider to resize adjacent areas. Right-click a divider for vertical or
horizontal split and directional join commands. A split started from that menu
follows the pointer and commits with a click; Escape or right-click cancels it.
The workspace supports at most 32 areas and eight active Viewports. Minimum
sizes and those limits can reject a split or join before changing the layout.

The complete area graph, stable area IDs and editor assignments persist in
`.dev/editor/project/workspace-panels-v3.json`. With no saved graph, a previously
visible optional tool from `workspace-v2.json` becomes the inspector area's
editor; all other tools remain available through the selectors. Earlier layout
files are retained. **View → Restore default workspace** restores Objects,
Viewport and Inspector without changing the document.

Play uses a temporary primary Viewport layout. **Inspect** adds optional runtime
inspection, and Stop restores the complete editing graph and its assignments.
During Play, use **Help** to switch to Controls or Project Status. **Hide
inspector** closes the Play Inspector. Level confirmations also use a temporary
layout. Finish the confirmation or stop Play before rearranging or resetting
the editing workspace. Each area remembers its scroll position and expanded
sections while editing the same level. Splitting copies these preferences, then
each side scrolls independently.

## Engine and project responsibilities

LightEngine owns native areas, viewport rendering, selection/bounds/gizmos,
transform modes and the native host extension. The project supplies its retained
widgets, menus and viewport overlays through that extension.
Programmatic selection suppresses the callback echo to the host; viewport picks
still notify it. Picking is confined to the viewport and editing gizmos are
disabled in Play.

DarkLantern owns panel names/defaults, canonical source IDs, level management,
guard and interaction fields, ROM builds, audio planning and the runtime
inspector. These semantics are not introduced into LightEngine.
The canonical document, cook validation, source IDs and console capacity limits
are shared with the existing command and ROM paths.

`python tools/setup_editor.py` prepares the pinned engine and sibling BUI
checkouts from `dependencies.json`. Existing checkouts at another revision are
reported without resetting work. The ordinary editor build uses debug mode and
selects native BUI. BUI builds through native Bazel targets; `BAZEL_SH` (or
`MSYS2_BASH`) selects the MSYS2 shell still used by LightEngine's shader
genrules. Direct Bazel builds can use
`--define=gui=imgui` for the legacy provider. That provider retains its earlier
layout file and requires its own explicit build.

## Inspection and verification

`get_layout` reports the provider, menus, actual area geometry, stable `area_id`,
assigned `editor`, viewport channel and engine `viewport_selection` ID. Join
that selection ID to `inspect_scene` source IDs to check selection across the
boundary. Use an area ID returned by the current layout in these commands:

| Command | Arguments |
| --- | --- |
| `set_area_editor` | `{"area_id":"inspector","editor":"Streaming"}` |
| `split_area` | `{"area_id":"inspector","axis":"vertical","ratio":0.5}`; axis may also be `horizontal` |
| `join_areas` | `{"keep":"inspector","remove":"area/0"}`; the areas must be joinable neighbors |
| `reset_layout` | No arguments; restores the default workspace |

`set_panel` remains a compatibility command, for example
`{"name":"Play Inspector","visible":true}`. Opening a named tool selects it
in an existing area; hiding it changes matching areas to another editor rather
than deleting their geometry. These commands use the existing bounded
`tools/editorctl.py` interface.
`capture` retains the scene-only image contract. Pass `{"editor":true}` to
capture the composed native editor, including controls and viewport overlays.

From `editor/`, run the headless widget and workspace regressions:

```powershell
bazelisk test --config=dbg --test_env=BUI_GPU=0 //:native_ui_test //:native_panel_workspace_test
```

They exercise native nodes, selectors, area operations and persistence without
opening a desktop window or creating a Vulkan device.

`python tools/verify_workspace.py --require-bui` runs the native live-editor
verifier used by the host acceptance profile. It records composed frames for
the default, split and paused Play workspaces in its private project. It
launches a private copied project to exercise commands, canonical selection and
preview changes, Play transitions and restart persistence, while checking that
saved content remains unchanged. Its transform check uses the preview command
path; it does not synthesize a mouse drag. CPU results do not establish GPU
appearance or live viewport behavior, and neither check certifies ROM timing.
