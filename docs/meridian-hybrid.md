# Meridian hybrid renderer

The [Meridian Chamber](meridian-chamber.md) uses the hybrid path for play,
captures and profiling. It culls and batches static architecture on the
CPU and runs a prelit Tiny3D overlay on the RSP. Other levels keep their
existing renderer. Both Meridian variants require 8 MiB.

## Run the comparison

```powershell
python tools/build.py --meridian
python tools/build.py --meridian --no-hybrid
python tools/meridian_hybrid.py
python tools/meridian_hybrid.py --routes
python tools/meridian_hybrid.py --lamp-views
python tools/meridian_hybrid.py --compare-rsp
```

Open `build/DarkLantern64-meridian-dust-t3d.z64` in Ares to play.
The baseline file is `build/DarkLantern64-meridian-dust-baseline-t3d.z64`.
Both playable builds use normal simulation time. The explicit `--hybrid`
flag still selects the default.

The third command builds and runs six separate ROMs in sequence. It
prints the path to `report.json`. Use `--output` to choose a new directory,
or `--timing-only` or `--capture-only` to repeat one part. The directory
contains the build manifests, timing summaries and paired lossless
320Ã—165 game viewports. Compare matching frame numbers in `vigil-base`
and `vigil-static`. Each tour's `tour.json` identifies the pose and shot.

The routes command drives the normal player controls from four starting
positions. It checks the final position, gate use and uninterrupted play.
Each renderer gets a timing ROM and a separate readback ROM that captures
every fourth measured frame. All four runs must reach the same endpoints.

The lamp command runs two additional readback ROMs. It replays the
entrance benchmark's 20 lighting changes and checks each change frame
and the five frames that follow it. The tool verifies the actual lamp
settings, page reads and image checksums, then compares the decoded PNGs
in `lamps-base` and `lamps-static`. The frame numbers in these directories
start at one. The readback runs contribute no timing data.

The RSP comparison times the hybrid scene on both the normal Tiny3D
library and a [specialized prelit overlay](../tools/tiny3d/prelit/README.md).
It uses separate source stages, patch lists and library digests for the two
overlays. The tool verifies the selected patch sets and the common project
inputs and checks that each variant keeps the same library across routes.

## What changes

* Nine untextured, world-space architecture meshes share materials
  across bays. The renderer partitions each mesh into short runs of
  triangles at load time. It keeps face order, the original vertex pairs
  and both sides of the railings. Each run has a bounding box and can
  reload its own vertices if the preceding run was outside the view.
* Each run stores a tightly packed list of up to 168 indices. A draw can
  skip a gap of four or more unused vertex pairs without changing the
  addresses of the remaining vertices. The planner reserves space for
  the index DMA and the full vertex range in RSP memory. A triangle
  spanning the entire buffer keeps the ordinary draw command.
* The eight carved pillars share a texture. Each can be skipped
  independently. Palette changes follow the last pillar actually drawn.
  The detail pass rejects offscreen texture pages and can load a dense
  planar grid once for several uploads. Page selection, the two-way
  fade, hardware antialiasing and depth behavior stay in place.
* After a streamed page passes its CRC check, the hybrid replaces its
  lookup coordinates with the corresponding resident palette indices
  and a mask of the colors it uses. A lamp change only rebuilds visible
  pages that use a changed color. Pages that come into view later get
  their own update. The original 3,072-byte record size is unchanged.
* Frames that use the same palette share its memory until the last
  display buffer releases it. Trim outside the reach of a dimmed lamp
  can keep its full-power vertex colors when exposure permits. A later
  mixed-light or fog draw applies deferred updates for the current gate
  state before submitting the geometry.
* The cooker prepares all 25 combinations of two nave lamps on the two
  busiest floor sections. An aligned 129,360-byte table holds the 399
  page palettes that changed. The rest use their original colors. The live
  evaluator still handles other fixture settings or a failed size or CRC
  check. The index and palette uploads for unchanged pages are recorded
  together, as are the 92 fixed triangles of the lantern cage.
* The three brass meshes contain 742 packed vertices. Each fenced copy
  initializes its complete reflection coordinates once. Later camera
  motion updates just the 273 reflective entries. Five uniform color rows
  per distinct gate state let the renderer refresh their colors separately.
* The prelit RSP overlay skips normal processing and native fog generation
  because the CPU supplies lighting and fog alpha. A dedicated triangle
  list command consumes independent triples with no per-face restart.
  The shared perspective correction, clipping and RDP setup stay in place.
* Both Meridian renderers sample the profile clock without masking
  interrupts for every model. A sample spanning an audio interrupt retries
  against the updated call count. Audio and display waits remain in elapsed
  frame times.

## Reading the measurements

The armillary orbit tests matte and then polished metal. The entrance
strafe tests steady lamps and a sequence of 20 light changes. Each
phase warms up for 60 frames and measures 120. The camera and simulation
advance by two ticks per rendered frame in both timing ROMs. Audio mixing
continues with host output disabled. Elapsed time includes display waits.
Triangle counts include both submitted sides before clipping.

The separate Vigil run samples every twelfth frame across 11 shots.
The tool checks poses, lighting cues, gate state and streaming reads
before comparing every RGB pixel of the game viewport. This excludes
the HUD and VI filtering. It checks the sampled views only. Timing
comes from the guest clock in Ares and still needs a console check.

## Meridian results

The [Ares measurements](evidence/meridian-hybrid.json) cover 960 timed
frames per renderer. Mean elapsed time fell from 25.79 to 22.28 ms, a
13.6% reduction. Standard Tiny3D exceeded the 30 fps budget on
20 frames. The hybrid stayed within budget on every measured frame.
Its slowest frame took 33.03 ms. All times below include display waits.

| View | Tiny3D mean | Hybrid mean | Tiny3D p95 | Hybrid p95 | Over budget |
| --- | ---: | ---: | ---: | ---: | ---: |
| Orbit, matte | 25.66 | 22.50 | 28.70 | 24.91 | 0 → 0 |
| Orbit, polished | 25.47 | 22.94 | 27.35 | 25.10 | 0 → 0 |
| Entrance, steady lights | 30.75 | 26.70 | 33.46 | 30.61 | 9 → 0 |
| Entrance, switching lights | 30.86 | 27.16 | 34.90 | 29.72 | 9 → 0 |

The hybrid divided 1,486 architecture triangles into 95 groups.
Packet memory fell from 23,744 bytes in the previous hybrid to 11,704.
The entrance timing ROM used 272.8 KiB more sampled peak heap and
3.2 KiB more static image space. Both variants fit the 3 MiB startup limit.

## Gameplay routes

Across four 120-frame routes, the hybrid reduced mean frame time by
15.6%, from 23.39 ms to 19.74 ms. All 120 sampled game viewports matched
standard Tiny3D pixel for pixel. The runs also agreed on page reads,
the final positions and the gate state.

| Route | Tiny3D mean | Hybrid mean | Tiny3D max | Hybrid max |
| --- | ---: | ---: | ---: | ---: |
| Climb the east stairs and look over the gallery rail | 23.04 | 18.90 | 33.65 | 28.93 |
| Pass the west chart desk and turn toward the nave | 25.04 | 21.12 | 34.45 | 28.30 |
| Pass the plinth and turn back to the armillary | 23.53 | 19.91 | 29.85 | 26.55 |
| Open the north gate, enter the vestibule and turn back | 21.93 | 19.03 | 33.12 | 33.03 |

The default playable ROM also ran for 20.23 seconds with normal simulation
timing. The camera stayed at the entrance while the guard patrolled.
All 841 frames met the budget. The mean was 24.06 ms and the maximum
was 31.68 ms. This check does not cover every route or real hardware.

## Lighting changes

For the 20 frames where a lamp changed, the hybrid averaged
28.26 ms versus 33.52 ms on standard Tiny3D. The slowest of these
changes took 31.52 ms on the hybrid and 41.19 ms on standard Tiny3D.

## Additional comparisons

The supplementary runs used the same scene, RSP libraries and lighting data.
They preceded a buffer allocation change confined to the optional Moonlab
build and a correction to the mission version check. Their input hash and
ROM identities are recorded separately.

All 75 sampled Vigil views and all 120 lamp switching frames matched the
baseline pixel for pixel. These two checks cover 10,296,000 pixels.

With the hybrid frontend, the standard Tiny3D overlay averaged
25.33 ms per frame and the prelit overlay averaged 24.97 ms.
The difference is small compared with the gain from the architecture,
lighting and submission changes. These are whole-frame timings in Ares.
