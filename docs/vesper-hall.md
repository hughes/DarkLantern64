# Vesper Hall

A playable room for learning the editor’s lighting, material and performance controls. Open **File → Levels → Vesper Hall**. Use **Duplicate** to make a working copy. Leave **Include in game menu** off while experimenting. The level uses the ordinary resident Tiny3D build. It has no dedicated camera script, renderer or launch flag.

![Vesper Hall from the entrance, captured in Ares](evidence/vesper-hall/entrance.png) ![The brass dial and steel switch, captured in Ares](evidence/vesper-hall/dial.png)

These are 320 × 240 ROM framebuffers before the final display filter. In Play, follow the right side of the aisle. Stand near the silver centre of the brass dial and press **E**. The vault opens and the projected light dims. Pass through the doorway and use the floating gold relic to finish. **Escape** pauses and **Stop** returns to the editor.

## Move a pool of stained glass

1. Change the right-hand area from **Inspector** to **Environment**. Expand **Projected lights**. In another level, first click **Add night environment** if needed, then **Add light**.
2. Choose **vesper-rose**. Click **View from player spawn** to look down the aisle. Click **Move target** and drag the translation gizmo across the floor. For a numerical adjustment, expand **Floor target (m)**. Set Y to the height of the floor. In this hall it is 0.
3. **Move source** changes the incoming direction. Place the light just inside the window. The source must be more than 0.25 m above the receiving plane. **Show footprint guides** outlines the parallel projection used by the ROM. Width runs across the beam and length runs along its horizontal direction. Keep the whole footprint on a flat floor.
4. Try **Rose window**, **Lattice** or **Soft pool**. For custom glass, choose a textured material under **Pattern**. The cooker samples a 32 × 32 transmission map from the same PNG or JPEG. Transparent and black areas block the light. Changing the pattern refreshes the preview.
5. Adjust **Glass tint** and **Intensity**. **Change when door opens** gives the same projector a second intensity. **Preview door open** auditions the lighting change in Edit mode. It does not move any geometry. Uncheck **Change when door opens** to restore a single brightness.
6. Use **ROM atmosphere and shadows** to adjust the shaft, dust, guard shadow and softness. Set an effect to zero to turn it off. Use **Save + Cook** and **Build → Run level in Ares** for the final appearance. Leave **Hardware antialiasing (ROM)** on for this room.

The default editor camera in rooms with projected lights starts at the player’s eye. Edits preserve the working camera. The desktop spotlight approximates the glass and direction. The ROM draws the pool, shafts, moving dust, light on the posed guard and soft shadows from the guard’s animated body parts. Check both views when positioning a light.

## Change the materials

Select **rose** in **Objects**, then open **Inspector → Material**. **Replace image** selects a PNG or JPEG already inside the project’s `content/` folder. The pane and the projector reference **mat-sunburst**, so both use the replacement. Making the object’s material unique breaks that link. To reconnect it, choose the new material in the projector’s **Pattern** list.

Select **dial-rim**. Its brass finish is shared with two smaller rings. Try **Make unique for this object**, then **Steel** and a lower **Polish**. Walk around the dial in the ROM to judge the highlights. For additional controls see [Materials and image quality](editor-materials.md).

## Find the cost of an edit

- In **Build & Diagnostics**, compare scene triangles with estimated submissions. A thin ring can need both sides. A closed column generally needs one. Click a row under **Extra triangles by two-sided material** to find a placement. Change **Draw both sides (ROM)** in the material inspector. Check the back of the object in the ROM for missing faces.
- Use **View → Geometry heatmap** to find dense placements and **View → Light overlap** to check the reach of lights. Both overlays are estimates. They cannot measure frame time.
- Walk to a viewpoint in Native Play and pause on solid ground. **Keep test start + stop** preserves position, yaw, pitch, crouch and door state. It selects the new start for you. Time, patrols and other simulation state restart on each run. Undo or **Remove selected test start** removes it.
- Use **View from test start** to frame the editor camera. **Test this start** runs one saved viewpoint. **Build → Benchmark level in Ares** tests the default spawn and all authored starts. A dirty level is saved before measuring. The editor marks the report stale if the draft, saved input or tracked dependencies change.
- Read repeated refreshes alongside work time. **Inspect worst start in paused Play** opens the initial view of the slowest live sample. A patrol may have moved into view later in the run. Keep measuring the same starts when comparing changes.

## A measured example

The [Ares report](evidence/vesper-hall/report.json) covers the saved room with hardware AA, five streamed detail pages, metal highlights and one projector. Each start ran two warm-up windows and six measured windows with the guard moving and the player stationary. The capture ROM and gameplay ROMs share the same content hash.

| Test start | Presented fps | Repeated refreshes | 95th percentile work |
| --- | ---: | ---: | ---: |
| Default spawn | 56.20 | 22 | 20.27 ms |
| Glass | 59.49 | 2 | 18.97 ms |
| Sun dial | 59.83 | 0 | 14.98 ms |
| Eclipse | 59.83 | 0 | 17.55 ms |

The entrance is the most useful stress test. Its two largest measured categories were triangle submission at 6.42 ms and lighting at 6.06 ms per frame on average. Try duplicating the level, changing one material, and measuring that same start again. The sample uses 2,902 authored triangles. Only the thin dial rings need a second pass, adding 96 triangles before culling. Staying below the 4,096 source triangle limit alone cannot guarantee a frame rate.

## Scope and repeatability

A resident level can have four projected lights and 16 additional test starts. The door response follows the first door’s open state. Place the beam inside one room. The effect depth-tests against visible geometry but does not trace through intervening walls or project around steps. Projectors change the appearance of the room. Use gameplay lights and moonlight to change how easily a guard can see the player.

The [level file](../content/vesper_hall.json) stores ordinary mesh placements, lights, a guard patrol, the control and door, the objective and test starts. The [modular assets](../content/vesper/) can be reused. Duplicated levels still reference their source image and mesh files. Make a separate image and use **Replace image** if another level must keep the original artwork.

To repeat the checks from the repository root, run one command at a time.

```powershell
python tools/build.py --editor
python tools/verify_lookdev_editor.py
python tools/build.py --level content/vesper_hall.json
python tools/benchmark_level.py --level content/vesper_hall.json
```

The editor verifier rebuilds the look of the room from a plain copy in a private project. It exercises material assignment, projected lights, undo, redo, saving, reopening, both heatmaps and keeping a test start from paused Play. The benchmark runs the ordinary ROM in Ares with live simulation at stationary viewpoints. Moving routes and console timing require separate checks.

The editor command interface also supports `add_projector`, `set_projector`, `select_projector`, `delete_projector`, `keep_test_start` and `delete_test_start`. A projector edit takes an `id` and `patch`. Select a handle with `"handle": "position"` or `"handle": "target"`. Set `open_intensity` to `null` to follow normal intensity again.
