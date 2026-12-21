# Rendering a new level

The ordinary single-level Tiny3D build selects the shared hybrid renderer,
including when the editor launches a level ROM. The editor's native preview
has a separate renderer. Bundles and Lantern Lab retain their existing
defaults. [Meridian](meridian-hybrid.md) retains its own room, prop, lighting
and camera controls.

| Launch | What the build selects |
| --- | --- |
| `python tools/build.py --level content/sponza_courtyard.json --run` | Shared hybrid path |
| `python tools/build.py --level content/sponza_courtyard.json --no-hybrid --run` | Original Tiny3D path for comparison |
| `python tools/build.py --level content/moonlit_courtyard.json --hardware-aa --detail-pages --run` | Shared hybrid path with both image options |
| `python tools/build.py --bundle content/level_bundle.json --start-level bafford-district --hybrid --run` | Streamed scene with packet rendering |

## Authoring and fallback

No per-level list of model names is required. The normal compiler and stream
publisher already identify static instances, materials and baked lighting.
At level preparation the renderer splits eligible meshes into bounded runs
of faces in their original order. Building the runs here also covers material
groups that only exist after streaming. Candidates need at least eight
triangles and must be static, unanimated and free of loot highlighting.
Doors, guards and small props continue through the ordinary command path.
The prelit RSP overlay consumes the colors supplied by the engine, including
dynamic lighting, fog and changes to the baked door state.

Each run keeps its own bounds and a DMA-aligned list of triangle indices.
The renderer can skip offscreen runs for unrotated, unit-scale instances
with enough packing precision. It leaves other transforms to Tiny3D's clipper.
If a mesh needs more than twice the ordinary command count or the packet
allocation fails, the renderer records ordinary commands for that mesh.
Queue flushes allow the RSP to start while the CPU prepares later objects.
Model order, framebuffer ownership and retirement fences are preserved.

## Image options

* Tiny3D gameplay defaults to [512×240, 16-bit color](display-modes.md)
  with RDP coverage AA, VI antialiasing and VI dedithering. The camera
  keeps its original framing. A framebuffer readback precedes VI filtering.
  Use `--display-mode 320x240` to try the original size or
  `--display-mode 512x240` for the new size without dedithering.
* `--detail-pages` checks the source images for extra opaque RGBA16 detail.
  The cooker may double one dimension within a 4 KiB tile. Indexed sprites,
  transparency, unchanged texels and unsuitable sizes keep their existing
  sprites. The build manifest records the decision for each texture, the
  source hashes, the material bindings and the lighting metadata.
* Two cached materials share a 32 KiB allocation including three display
  copies. Selection uses projected size and favors the current material
  near ties. A free PI can supply one 4 KiB page per frame. Each page
  fades in and out over 16 steps and can reverse mid-fade. Missing storage
  or invalid page data leaves the resident sprite available.

The ordinary build reads [material and image settings](editor-materials.md)
from the level. Unspecified AA defaults to on. Detail pages remain opt-in.
Use `--no-hardware-aa` to turn off AA and the associated dedither filter
in ordinary levels, or `--no-detail-pages` to turn off detail streaming.
Meridian retains its dedicated texture, metal and lighting passes. Lantern
Lab owns its texture bindings.

## Reproducing a comparison

```powershell
python tools/compare_renderers.py court upper entry moon guards patrol room lab
python tools/compare_renderers.py district
python tools/compare_renderers.py moon entry --variants stock hybrid aa both detail full
```

The default variants are `stock` and `hybrid`. Use `--capture-only` or
`--timing-only` to separate the passes. Each run retains its build manifest,
ROM identity, emulator evidence and results under a new directory in
`build/scene-study`. The tool prints the report path. A mismatch in any
320 × 240 RGB capture with equivalent image settings fails the comparison.
The district uses its own continuous route, movement, frame, service, heap
and audio checks. A completed route can still fail the timing check.
No emulator result certifies original hardware.

## Initial renderer comparison

The [subsequent Sponza study](sponza-study.md#resident-hybrid-performance)
measured the faster resident path, including a complete mission route. The
table below preserves the first comparison that led to that work.

The [recorded comparisons](evidence/scene-renderers.json) include ROM, build,
source and log hashes. Each timing pair used the same authored content,
camera, Ares executable, settings, SDK inputs and Tiny3D revision. Guest
audio ran with host audio and video drivers disabled. Work time is measured
by the guest CPU clock with display wait removed. The video interface
provides the separate presentation rate. Its measured ceiling was 59.83 Hz.

| View | Stock fps | Hybrid fps | Mean work, stock → hybrid | Hybrid p95 |
| --- | ---: | ---: | ---: | ---: |
| Sponza courtyard | 33.83 | 39.20 | 29.51 → 25.50 ms | 31.52 ms |
| Sponza upper gallery | 59.69 | 59.83 | 14.57 → 12.86 ms | 17.61 ms |
| Bafford Entry | 59.83 | 59.83 | 10.60 → 9.43 ms | 9.80 ms |
| Moonlit Courtyard | 59.83 | 59.83 | 14.68 → 13.76 ms | 15.60 ms |
| Animation Workshop | 59.83 | 59.83 | 9.66 → 8.77 ms | 10.64 ms |
| Enemy Patrols | 58.58 | 58.70 | 16.06 → 15.61 ms | 20.49 ms |
| First Room | 59.83 | 59.83 | 10.08 → 10.04 ms | 14.36 ms |
| Lantern Lab | 59.83 | 59.83 | 5.30 → 4.62 ms | 7.74 ms |

Sponza used 30 profiling windows after three warmup windows. The remaining
fixed viewpoints used eight after two. Frame counts vary with playback rate
and actors keep moving. Small differences can reflect sampling or code
layout. These stationary runs cannot establish a sustained rate on every
route. Sponza's courtyard still spent 6.84 ms on transforms, 5.74 ms on
gameplay and 4.73 ms on lighting. Enemy Patrols repeated nine refreshes
with the hybrid renderer.

The district route covers 41 checkpoints, visits nine regions and restarts
the mission. Before moving memory accounting into preparation, two stock
and six hybrid service calls exceeded 8 ms. Both paths subsequently passed
the strict test. Peak service fell from 8.10 to 7.26 ms for stock and
from 8.44 to 7.24 ms for hybrid. Both had zero dropped ticks, blocked
movement ticks, loading waits and ordinary playback underruns. Average
frame times were 16.31 and 16.33 ms respectively. Keep the original
bundle default given the similar timing and extra packet storage.

All 43 non-Meridian framebuffer pairs matched, including the district,
expanded street, streaming probe and Lantern Lab. All eight Meridian views
matched the previously pushed build. With AA enabled on both sides all
24 additional pairs matched. These counts exclude the intentional detail
upgrade. Moonlit Courtyard changed in seven of seven views and the district
changed in three of three. District page streaming was checked in the capture
pass only. Frame export disturbed music playback on both renderers, so the
strict audio result above uses the separate ordinary runs. Bafford Entry
offered 19 pages and read two in live play, but its single authored capture
was unchanged. In Sponza no source supported a finer tile under these rules.

The study preserves earlier runs as well as the follow-up comparisons
after changing publication. The district, Sponza, Enemy Patrols and Meridian
were rechecked after that change. Other scenes retain their earlier
measurements. Only shipped bundle entries and playable fixtures were
evaluated. The full Bafford authoring document and superseded street
subset are outside this comparison.
