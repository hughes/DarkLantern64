# Editor workspace

The Windows editor uses LightEngine's native BUI provider by default. Its GPU
widgets and scene viewports share the engine's Vulkan device and frame loop.
The default workspace has **Objects**, **Viewport**, and **Inspector**. Choose an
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
| Lighting or animation preview | Window → Environment / Animation |
| Test the current draft | Play on the menu bar |
| Pause, step, restart or stop | Menu bar during Play |
| Inspect runtime state | Inspect during Play; Window → Play Inspector |
| Build or launch the console version | Build |
| Reopen a closed panel | Window |
| Restore the three-panel workspace | Window → Restore default workspace |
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

Visibility persists in `.dev/editor/project/workspace-v2.json`; the native area
layout persists in `layout-project-v3.ini.bui-1.json` alongside it. Existing
visibility preferences are reused and earlier layout files remain untouched. Play
temporarily hides authoring panels and restores their preferences on Stop.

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
selects native BUI; `BAZEL_SH` (or `MSYS2_BASH`) selects the MSYS2 shell needed by
the CMake dependency build. Direct Bazel builds can use
`--define=gui=imgui` for the legacy provider. That provider retains its earlier
layout file and requires its own explicit build.

## Inspection and verification

`get_layout` reports the provider, panel visibility, actual native area geometry, menus and the
actual engine `viewport_selection` ID. Join that ID to `inspect_scene` source
IDs to check selection across the boundary. `set_panel` accepts
`{"name":"Play Inspector","visible":true}`; `reset_layout` restores defaults.
These commands work through the existing bounded `tools/editorctl.py` interface.
`capture` retains the scene-only image contract. Pass `{"editor":true}` to
capture the composed native editor, including controls and viewport overlays.

`python tools/verify_workspace.py` launches a private copied project and checks
defaults, every panel's visibility, selection synchronization, canonical preview
movement/undo, Play transitions and persistence through restart. It checks that
saved content is unchanged. Its transform check uses the preview command path;
it does not synthesize a mouse drag.
