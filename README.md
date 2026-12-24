# DarkLantern64

<!-- project-capabilities:begin -->
This section is maintained in [project_capabilities.json](tools/project_capabilities.json); run `python tools/check_project_capabilities.py` to check it.

Full authoring preview: implemented; Ordinary Native Play: limited; Streamed Native Play: limited; ROM play: limited; Streamed animated assets: unavailable; Original N64 and M64 validation: pending validation. Streamed missions use DLM1 directory version 1 and DLR1 chunks through version 4. Authoring, host simulation and ROM residency have different limits. See the [capability table and project status](docs/project-status.md).
<!-- project-capabilities:end -->

DarkLantern64 is a first-person stealth game for Nintendo 64, ModRetro M64, and compatible emulators, inspired by *Thief: The Dark Project*. The platform's limitations will guide its art, spaces, and interacting gameplay systems.

Our development approach is to extend **LightEngine** into a productive content editor, compile its authored content into compact N64 assets, and run the game on our **libdragon fork**. The creation loop is part of the product: author, build, play, inspect, revise.

**Memory baseline: 8 MiB of RDRAM.** Original N64 hardware requires an Expansion Pak. M64 includes Expansion Pak functionality; see the [accepted memory decision](docs/decisions/0001-memory-baseline.md) for sources and validation requirements.

**Full 3D:** reusable model assets, arbitrary XYZ transforms, varying heights, and freely placed geometry. See the [accepted world decision](docs/decisions/0002-full-3d-world.md).

**Creating levels?** Start with the [creator quickstart](docs/creator-guide.md). Manage levels under **File → Levels**, use **Play** to test your draft, and choose **Build → Run level in Ares** to try the ROM.

**Creating models?** The [Blender asset guide](docs/blender-assets.md) covers the editable loot set, exporter, material budget, prefab placement, and a direct launch at the courtyard's loot counter.

**Editing level geometry in Blender?** The [scene editing guide](docs/blender-scenes.md) covers Sponza's assembled scene, shared meshes, collision boxes, and safe re-import that preserves editor-authored gameplay.

**Exploring larger interiors?** [Sponza After Hours](docs/sponza-study.md) adds a courtyard, two playable floors, connected stairways and a gallery-to-vault encounter. Choose it in the existing editor or game level menu.

**Building a view through a window?** [The Belfry](docs/window-study.md) compares a painted skyline with layered roofs. [Canal Gallery](docs/gallery-bake.md) lets you walk between two windows and compare a continuous roof strip, individual buildings and Blender impostors in one ROM.

**Testing original mission scale?** The [Bafford conversion study](docs/thief-bafford-study.md) imports the first Thief campaign mission from a local installation into an editable Blender source and the DarkLantern editor. Its full architecture is a host study; a separate entry-area probe builds and boots on the N64 runtime.

The entry probe is included in the main ROM's level selector after local asset generation. The [full-mission runtime plan](docs/thief-bafford-runtime-plan.md) explains the remaining work, memory costs and verification milestones.

**Music:** Sponza now plays the original 48-second [Lanterns Below](docs/music-study.md) XM64 cue in the ROM, alongside gameplay effects. See [Music](docs/music.md) for editing, build/launch, and the remaining native editor playback work.

**Animating characters?** The [guard animation study](docs/guard-animation-prototype.md) covers the editable Blender guard, five Actions, connected joints, editor playback/head attention and measured N64 costs. Its clips compress to 8.61 KiB. The default renderer now uses Tiny3D on the RSP for model transforms and rigid skeletal deformation.

The two-guard workshop [sustains every native refresh in Ares](docs/guard-renderer-performance.md): 1,800 fresh frames over 30 seconds, with no repeats and a 15.396 ms maximum CPU work sample after the shared-resource, sleeve, depth, Sponza scaling and loading corrections. Original hardware validation remains pending.

## Build and play

**Full 3D prototype:** the model compiler, desktop editor, and both ROM variants build. The editor's XYZ/rotation save round trip and Ares startup/mission replay have passed. Original N64 and M64 validation remains pending; this is still placeholder content and a prototype rendering/audio backend.

The current development host is Windows. Install Python 3.11+ with Pillow (`python -m pip install Pillow`), the Windows libdragon SDK from our fork (default `C:\n64-toolchain`, or set `N64_INST`), and Ares. Open Ares once so it creates its settings file. MSYS2/MinGW GCC is needed for static lighting cooks and host simulation tests; see the [level loading notes](docs/level-loading.md).

Prepare the pinned Tiny3D dependency once with `python tools/build_tiny3d.py --fetch`. This explicitly fetches its source and builds the library locally; ordinary ROM builds require that checkout and never fetch it or install files into the SDK. See the [Tiny3D setup notes](tools/tiny3d/README.md) for its MSYS2 build requirements. `python tools/setup_editor.py --tiny3d` prepares both editor and renderer dependencies instead.

VS Code offers **DarkLantern64: Launch editor** and **DarkLantern64: Launch game**. The game task (also **Ctrl+Shift+B**) builds saved levels included in `content/level_bundle.json` and opens the level selector. Save editor edits first when using that task. In the editor's **Build** menu, **Run level in Ares** saves and cooks the current level before a direct launch. **Run game menu in Ares** saves it before building the bundle. These game launches use the RSP renderer by default.

```powershell
python tools/build.py --bundle content/level_bundle.json --run
```

Direct launches, Blender export, profiling, captures and verification remain available as commands in the [developer tools guide](docs/developer-tools.md).

Try the [virtual audio coprocessor](docs/audio-design.md#virtual-audio-coprocessor-in-ares) with `python tools/virtual_audio.py play`. The `demo` command renders a recorded workshop walk in three acoustic settings. Both work with stock Ares and no flashcart.

For a rendering comparison, add `--renderer cpu` to a `tools/build.py` command. The CPU reference and default `--renderer t3d` use separate ROM/build outputs.

N64 controller: the **stick looks left/right/up/down** (push up to look up); **C-Up/Down move forward/backward**, and **C-Left/Right strafe**. Z crouches, L jumps, A interacts, B makes noise, R restarts, and Start toggles debug. The D-pad also provides digital look controls.

Keyboard controls in the project-local Ares settings: W/S move, A/D strafe, arrow keys turn and look, Z crouch, Space jump, E interact, N make noise, R restart, Tab debug. Ares settings are copied to `.dev/ares`; the installed settings file is left untouched. Set `ARES_EXE` if Ares is installed somewhere other than `%LOCALAPPDATA%\ares`.

For the LightEngine editor, also install Git, Bazelisk, the Visual Studio C++ build tools, MSYS2 Bash and the Vulkan SDK (`VULKAN_SDK`) with `glslc` and shaderc headers. The first build downloads desktop dependencies and compiles the engine.

```powershell
python tools/setup_editor.py # fetch missing LightEngine and BUI checkouts
.\build.ps1 -Editor -Run
```

The Windows editor uses native BUI by default. [dependencies.json](dependencies.json) pins LightEngine in `external/LightEngine` and BUI in the sibling folder `../BUI`. Set `BUI_SOURCE_DIR` to use another local checkout at the pinned revision. Setup reports revision mismatches and leaves existing work intact. See [bootstrap](docs/bootstrap.md) for tool paths and the [editor guide](editor/README.md) for editing and automation.

## Start here

| Document | Purpose |
| --- | --- |
| [Creator quickstart](docs/creator-guide.md) | A short hands-on guide for artists and level/game designers. |
| [Developer tools](docs/developer-tools.md) | Command recipes for Blender export, direct launches, profiling, captures and verification. |
| [Project workflow verification](docs/project-workflow-verification.md) | Tested level management, editor game launches, and the horizontal camera correction. |
| [Level select and test starts](docs/level-select.md) | Bundle levels into one ROM, switch during testing, or launch directly into a named starting state. |
| [Enemy authoring](docs/enemy-authoring.md) | Place multiple enemies, choose code-defined types, and author independent patrols or sentry posts. |
| [Guard animation prototype](docs/guard-animation-prototype.md) | Edit/export the Blender guard, preview clips and head attention, and inspect measured compression and runtime costs. |
| [Shared guard resources](docs/shared-guard-resources.md) | One guard model/material/animation definition across levels, with independent placement and behavior. |
| [Gameplay display and comparisons](docs/display-modes.md) | 512×240, 16-bit color, hardware AA and VI dedithering. See the Meridian and Vesper Hall results and the [earlier interlace study](docs/video-quality-study.md). |
| [Depth precision correction](docs/depth-precision.md) | Reproduce and fix the warehouse window regression without moving its geometry. |
| [Character animation architecture](docs/character-animation.md) | Implemented foundations and proposed N64 deformation, audio events, memory and editor extensions. |
| [Vision](docs/vision.md) | Game pillars, collaboration, and scope. |
| [Architecture](docs/architecture.md) | Editor/runtime boundary, content model, and existing foundations. |
| [N64 hardware guide](docs/n64-hardware-guide.md) | Processors, memory/bandwidth, graphics features, lighting, and seamless spaces. |
| [Modern N64 graphics](docs/modern-n64-graphics.md) | Native HDR/bloom, material tricks, shadows and game evidence versus emulator enhancements. |
| [Audio design](docs/audio-design.md) | Output fidelity, acoustics, material cues, positional sound, and AI hearing. |
| [Music](docs/music.md) | N64 music capabilities, instruments, track budgets, playback choices, and a proposed composition/import workflow. |
| [Audio memory planning](docs/audio-memory-planning.md) | Scenario estimates, retained buffers, transition peaks, and budget assumptions. |
| [Game profiling](docs/profiling.md) | Record Ares subsystem timings and compare frame-budget costs. |
| [Runtime inspector](docs/runtime-inspector.md) | Inspect streaming jobs, authored gates, resource ownership and interaction blockers from an optional ROM trace. |
| [Shared streaming coordinator](docs/streaming-coordinator.md) | Streamed Native Play, bounded working sets, ownership rules and verified host/ROM replay. |
| [Mission scale](docs/scaling-guide.md) | Measured guard, room, loot and light costs; culling and larger-mission architecture. |
| [Kaze performance research](docs/kaze-performance-notes.md) | Public SM64 optimization techniques mapped to our source and compiled-code audit. |
| [Texture pipeline](docs/texture-pipeline.md) | Cook StreetLight textures from editor materials into the N64 ROM. |
| [Night contrast study](docs/night-contrast.md) | Moonlight, warm lamps and dark cover in a continuous outdoor yard. |
| [Workflow](docs/workflow.md) | Authoring, compilation, iteration, and debugging. |
| [Project status and capabilities](docs/project-status.md) | Matching/stale artifacts, environment readiness and source-checked authoring/runtime limits. |
| [Environment bootstrap](docs/bootstrap.md) | Tool discovery, clean-checkout setup and the standard workspace-temp test runner. |
| [First playable](docs/first-playable.md) | A small encounter that proves the entire pipeline, with completion criteria. |
| [Memory decision](docs/decisions/0001-memory-baseline.md) | Accepted 8 MiB requirement and its consequences. |
| [World decision](docs/decisions/0002-full-3d-world.md) | Accepted full 3D model and level requirements. |
| [Thief research](docs/research/thief-object-system.md) | Historical ideas and their proposed application. |

## Project status

Implementation remains in progress. The repository contains portable gameplay and streaming coordination, an N64 runtime, content compilers, a LightEngine project editor and build/debug/status tools. Saved mesh assets are authored in `content/`; generated outputs are kept in ignored `build/` and `.dev/` directories. The [maintained capability table](docs/project-status.md) describes current support; each [validation report](docs/validation-pipeline.md) certifies only its recorded source and tool identities.

The default 3D renderer uses Tiny3D on the RSP for model transforms, skeletal deformation and clipping, followed by RDP hardware triangles/depth. CPU code samples animation clips and calculates lighting; the CPU renderer remains available for reference comparisons. The courtyard adds colored vertex lighting, occlusion, emissive surfaces and fog, with source texture pixels cooked into the ROM. The guard workshop uses connected one-influence geometry and bounded head attention. Collision combines upright rotated box solids with walkable triangle floors, including slopes and stairs; general triangle-solid sweeps, richer navigation, and SDK provisioning remain future work. Original N64 and M64 validation is **pending**. See [First playable](docs/first-playable.md) for acceptance details.
