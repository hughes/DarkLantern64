# Meridian hybrid renderer

The [Meridian Chamber](meridian-chamber.md) uses the hybrid path for play,
captures and profiling. It culls and batches static architecture on the
CPU and runs a prelit Tiny3D overlay on the RSP. The [shared renderer](scene-renderers.md)
uses the same packet recorder and overlay for other levels. Both Meridian
variants require 8 MiB.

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

## Check the 60 fps budget

Run the same movement and lighting sequences at one simulation tick per
rendered frame. These runs use the ordinary guest audio callback and
submit the full scene on every frame. Run them separately from captures.

```powershell
python tools/profile_meridian.py --routes --one-tick --timeout 600
python tools/profile_meridian.py --lamps --one-tick --timeout 600
python tools/profile_meridian.py --brass --one-tick --timeout 600
```

Each phase has 120 warmup frames and 240 timed frames. Inputs last twice
as many frames as in the two-tick comparison so the player covers the same
distance. The gate button fires once. The lighting test still makes 20
changes. The brass sweep includes a matte control and a polished pass.
The playable ROM keeps its normal elapsed-time simulation.

The reports in `build/lantern-study/meridian/*-60hz.json` include both
`work` and `elapsed` distributions. Use `video.presented_fps` for observed
display throughput. A fixed-tick replay takes longer in real time when
the renderer falls behind. The CPU timer for `triangles` covers command
submission, moving texture coordinates, streamed detail, effects and queue
stalls. It cannot isolate RSP execution time.

## What changes

* World-space masonry and rigid props share materials across bays.
  The renderer partitions each eligible mesh into short runs of
  triangles at load time. It keeps face order, the original vertex pairs
  and both sides of the railings. Each run has a bounding box and can
  reload its own vertices if the preceding run was outside the view.
  Within a batch the planner waits for 16 triangles before splitting at
  a spatial gap over three metres. The vertex and index limits always
  apply. The previous four-triangle threshold split too many small runs.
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
  The page reader derives a byte lookup table from the mission CRC at
  startup. Immutable clipped detail vertices and repeated index lists
  are prepared once. The carved piers keep their live corner colors.
* Consecutive archive textures reuse the same bilinear CI8 material state.
  Glow sprites reuse triangle commands and the mask upload. The guard's
  unit-scale skeleton shares joint transforms with the lighting pass.
  Lantern samples can skip color interpolation at unlit vertices after
  the cooker checks the source RGB values. Gate light remains independent.
* The guard's window lighting computes a shade once for each distinct
  point and normal group, including UV seams. The renderer skips a point
  projection only when every group there has zero wrap. It retains the
  per-vertex fallback if the optional map cannot be allocated.
* The dust pass prepares each mote's periodic motion parameters once.
  Each diamond uses five vertices. A batch of 14 fits the 70-vertex
  buffer. Shaft groups use conservative bounds that include their full
  spread. Near and far texture passes share lit grid samples during fades.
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
* The player and guards reuse nearby collision candidates during a move.
  Moving outside the expanded search box triggers another lookup. Contact
  tests still use the original radius, door state and source order. Ray
  tests compute the projection bounds once per ray. Within one update,
  a stationary player can reuse the first substep's visibility result
  until movement or the next update.
* The Meridian status log formats its two- and three-decimal fields with
  fixed precision. The heap sample, frame and enemy records still run
  once per second and count toward frame time.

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

## Avoiding unnecessary texture address lookups

In the tested libdragon build, recording a texture upload still emits a
command for the RSP to look up its address, even when the entire address
is known. Meridian alternates these uploads with Tiny3D geometry many
times per frame. The hybrid build now [intercepts that SDK helper](../src/meridian_texture_commands.h)
at link time. Only a recorded texture command with all high address bits
clear uses the ordinary static RDP writer. It preserves the original
command words and synchronization mask. The SDK handles placeholder
addresses, framebuffer targets, depth buffers and all other fixups.

Live palette addresses use a separate list containing a pipe sync and
the 256-entry RGBA16 source address. Each list occupies a whole cache
line. The display owns its lists until reacquired. Allocation failure
or exhaustion of the 160 lists per display falls back to the SDK helper.
The subsequent block keeps the original tile setup and transfer.

The linker wrapper depends on the installed SDK's helper names and
command encoding. Recheck them on SDK upgrades and repeat the capture
comparisons. The SDK installation and the ordinary renderer are unchanged.

## Focus tests, queue scheduling and the RSP experiment

The [one-tick comparison](evidence/meridian-rsp-goal.json) uses the
[effects build](evidence/meridian-effects.json) as its baseline. Both
render the same scene at 320 × 240 with AA, polished brass, dynamic
lighting, shadows, particles and two-way detail blending. The playable
ROM still uses elapsed time. No SDK installation changed.

All paired timings and captures use the same archived scene source.
The local playable ROM uses the workspace JSON with reordered keys.
The decoded scene objects compare equal. Its separate build and source
hashes are recorded under `playable`.

* In [focus_hit](../src/meridian_focus.h), GCC can specialize the nine
  fixed receiver planes. The 45 rays still visit them in the same order,
  with the same nearest-hit and doorway tests. The compiler hint leaves
  the loop bound tied to the cooked array.
* In [geometry_gpu](../src/render_t3d.inc), the hybrid path flushes the
  queue every 16 models, before posing an actor and before building the
  effects. This wakes the RSP without waiting for it. Draw order, page
  pins and frame fences are unchanged. The one-tick entrance ROM grew
  by 2,040 bytes with no change in sampled peak heap.

### Presentation in Ares

The native refresh rate observed here was 59.83 Hz. Across the seven
full-quality views, presentation rose from **56.49 to 57.33 fps**.
There were **73 repeated refreshes out of 1,748**, down from 99 out of
1,776. Counts come from VI origins. The start and end of a measurement
window can cut across queued presentations. The matte control is excluded.

| View | Previous fps | Current fps | Repeats before → after | Current p95 ms | Current peak ms |
| --- | ---: | ---: | ---: | ---: | ---: |
| Entrance, steady | 53.55 | 54.37 | 28 → 24 | 20.58 | 23.89 |
| Entrance, lamp changes | 51.99 | 53.15 | 36 → 30 | 21.41 | 25.16 |
| East stairs | 58.14 | 58.60 | 7 → 5 | 20.79 | 23.22 |
| West archive | 57.65 | 58.60 | 9 → 5 | 19.51 | 20.64 |
| Plinth | 59.33 | 59.58 | 2 → 1 | 19.04 | 22.49 |
| North gate | 57.43 | 57.90 | 10 → 8 | 20.56 | 27.60 |
| Polished orbit | 58.12 | 59.83 | 7 → 0 | 18.36 | 19.87 |

The gate has a worse single frame despite its improved p95. On the
door-use tick, measured frame 67, elapsed time rose from 22.02 to
27.60 ms. That includes 9.10 ms of display and fence waits. The following
frame fell from 17.73 to 11.28 ms. The previous gate peak was 24.52 ms
on frame 217. Across the whole study 1,212 of 1,680 elapsed times exceeded
16.67 ms. Buffering can cover individual long frames and the timer
includes display waits, so use repeated refreshes to assess continuity.

The entrance remains the main limit. All 480 entrance frames exceeded
16.67 ms even with display and fence waits removed. Under changing lamps
the CPU timers averaged 8.53 ms in draw submission, 3.52 in lighting,
2.62 in transforms and 1.73 in gameplay. These include stalls within each
section. The 20 frames with actual lamp changes averaged 20.70 ms, down
from 21.16 ms. A separate normal gameplay ROM at the stationary entrance
presented 55.29 fps over 19 reporting windows after the startup window.

Specializing the rays alone reached 56.94 fps with 85 repeated
refreshes. Its gate peak was 27.50 ms, within 0.10 ms of the combined
build. It had better entrance peaks (22.21 and 23.07 ms), but adding
the queue flushes reduced repeats in six views and tied at the plinth.
The separate 30 fps comparison completed all 960 frames with a mean
of 18.23 ms and a 26.68 ms peak, leaving 6.66 ms of margin. The previous
mean and peak were 18.75 and 28.18 ms.

The 120 walk, 120 lamp and 75 Vigil viewport captures matched the prior
RGB images byte for byte. Camera and gate endpoints and submitted
triangle totals matched across the timing runs. A second check sampled
every measured one-tick frame in separate synchronous readback ROMs.
The 64-bit rolling hash and sum of RGB555 viewport words matched on all
1,680 full-quality frames and all 240 matte control frames. These
signatures complement the decoded image comparisons. Both checks exclude
the HUD, coverage bits and VI filtering. All timing figures are emulator
observations from runs without framebuffer readback.

### What moving work to the RSP bought

The experimental prelit overlay expanded a 24-byte glow record into the
ordinary four 16-byte vertices in RSP memory. It retained every endpoint,
color, texture coordinate, projection and clipping step. This saved 62.5%
of the glow vertex transfer and 8,640 bytes of triple-buffered storage.
All 240 walk and lamp samples matched. Mean entrance times went from
18.68 to 18.81 ms steady and from 19.23 to 19.39 ms with lamp changes.
A separate trial combining joint and vertex DMA produced 18.67 and
19.22 ms. Both experiments stay outside the shipped renderer.

To check the limiting work, three diagnostic builds deliberately
bypassed rendering work on the previous build. They are excluded from
the performance and image comparisons above.

| Diagnostic at the entrance | Steady mean ms | Lamp sequence mean ms |
| --- | ---: | ---: |
| Ordinary rendering | 18.68 | 19.23 |
| Ignore RSP vertex and triangle commands, keep CPU submission | 18.59 | 19.15 |
| Freeze reflection coordinates, guard shading, shafts, glows and grains | 18.17 | 18.27 |
| Both bypasses together | 16.72 | 16.71 |

Only the combined bypass presented every refresh in this experiment.
Freezing dynamic values also changed the submitted particle counts.
The results show why removing work from either processor alone can
deliver a small end-to-end gain. The differences overlap and cannot
be interpreted as independent hardware timings.

## Lighting and effects

The [effects study](evidence/meridian-effects.json) compares the changes
below against the 108-packet renderer. Both use the same installed SDK,
compiler flags, scene and static packet layout.

* The [watchman's lighting pass](../src/meridian_watch_light.inc) computes
  key light and window exposure together for each distinct normal. It
  projects each lit point once and shades all the normals at that location.
  Fog still uses the original alpha. This path requires the single-sided,
  unit-scale watchman and an allocated glass plan. The previous path covers
  the remaining cases.
* The [dust pass](../src/meridian_render.inc) reuses a grain's projection
  for its mica halo. The two visibility margins and the depth bias stay
  independent. Five vertices occupy three packed pairs. The center and
  lateral tips share a height because the camera right vector is horizontal.
  The same property lets each glow quad reuse two height conversions.
* For mixed ungraded lighting, the [trim patch table](../src/meridian_trim_patch.inc)
  maps fixture groups to packed front and back corners. Each of the three
  frame slots records the lamp settings used for its last update. After
  the RSP fence, only corners affected by a changed lamp need new RGBA
  values. Reflections keep their current UVs. A change of door bake, fog
  or grading can require the full row again. The original CPU corner cache
  retains pending edits until a draw needs it. The table is optional.

The trim table contains 550 packed edits in 7,248 bytes. Building it
temporarily uses another 7,680 bytes. The entrance run's total sampled
peak heap increased by 10,264 bytes, including the new glass data.

The first combined build lowered lighting time but ran slower overall
at the entrance. Keeping the floor, reflection, glow and particle helpers
out of the large draw functions improved the whole-frame timings.
The experiment does not isolate instruction-cache misses. Recheck the
timings after changes to code layout or compiler flags.

### Measurements before the focus and queue changes

Across seven full-quality one-tick sequences Ares presented **56.49 fps**,
up from 55.67. Of 1,680 measured frames, 1,254 took more than the 60 fps
budget, down from 1,339. These figures exclude the matte control.

| View | Previous fps | Current fps | Previous peak ms | Current peak ms |
| --- | ---: | ---: | ---: | ---: |
| Entrance, steady | 52.18 | 53.55 | 22.93 | 24.52 |
| Entrance, lamp changes | 50.52 | 51.99 | 28.07 | 25.41 |
| East stairs | 57.90 | 58.14 | 24.04 | 25.72 |
| West archive | 56.74 | 57.65 | 22.65 | 24.00 |
| Plinth | 58.85 | 59.33 | 24.29 | 23.78 |
| North gate | 57.43 | 57.43 | 26.07 | 24.52 |
| Polished orbit | 57.19 | 58.12 | 20.22 | 20.69 |

The lamp sequence changes a fixture or the whole room on frame 1 and
every twelfth frame thereafter. Mean time for the 20 change frames
fell from 22.73 to 21.16 ms. The other 220 frames went from 19.51 to
19.05 ms. The slowest change in both builds was on frame 133. The
largest peak across the seven sequences is now on the east stairs.

The two-tick study completed all 960 frames within 33.33 ms. The mean
fell from 19.02 to 18.75 ms and the 95th percentile from 23.33 to
22.64 ms. The peak fell from 28.56 to 28.18 ms, leaving 5.15 ms.
At the fixed entrance the playable ROM remained at 55.19 fps after
the startup window. All 1,114 frames in its 20 reporting windows met
the 30 fps budget. The 120 route, 120 lamp and 75 Vigil samples matched
the reference viewports pixel for pixel. These checks exclude the HUD,
VI filtering and intermediate one-tick poses. Hardware timing is unknown.

### Where the lighting time went

Two additional ROMs measured CPU sections during the entrance strafe.
The numbers below are milliseconds per lamp-change frame, averaged over
20 events. They exclude audio callbacks but include probe overhead and
any queue stalls. Rows overlap and should not be added together.

| Section | Previous | Current |
| --- | ---: | ---: |
| Lighting on visible models | 5.71 | 4.29 |
| Static uploads and trim updates | 1.50 | 0.40 |
| Guard normals, window shading and color upload | 2.45 | 2.20 |
| Moonlight effects, including dust and shadows | 3.14 | 3.25 |
| Dust and mica within the effects pass | 1.10 | 1.22 |

The diagnostic shows a small increase inside the effects pass. To
check the effect on the whole frame, a separate timing build restored
the old dust and glow math while keeping the other changes. The steady
entrance mean rose from 18.68 to 19.12 ms and the switching mean from
19.23 to 19.43 ms. The new packing remains enabled. Across the diagnostic
builds, counts of lit grids, glow sprites, grain shapes, detail pages and
palette evaluations matched in each interval.

## Static packets and RSP queue traffic

The [packet study](evidence/meridian-dispatch.json) follows the texture
address changes below. The 17 static meshes still contain 2,535 faces.
The planner records 108 packets instead of 162 and uses 18,464 bytes for
bounds and indices, down from 19,984. Coarser culling sends about 220
extra triangles per frame at the entrance. It also reduces the number
of times the RSP has to reload vertices and synchronize triangles.
Planar detail pages now send two triangles directly in the same order,
with a sync before the next upload. This removes 16 tiny recorded blocks.
The [prelit loop](../tools/tiny3d/prelit/README.md) keeps both W values
in vector registers across the reciprocal calculation.

For the queue investigation, a private SDK build decoded ten samples of
the low-priority queue, following calls and returns from frame setup
through glow submission. The original SDK object matched the rebuilt
object after stripping debug data, before instrumentation. The counts
exclude the HUD and any high-priority work. Overlay changes count
transitions between requested overlay IDs. Actual RSP cycles were not
measured. The timing ROMs use the original installed SDK.

| Mean per sampled frame | Previous hybrid | Recorded mode changes | Current hybrid |
| --- | ---: | ---: | ---: |
| Requested overlay changes | 61.4 | 35.6 | 61.4 |
| Block calls | 399.8 | 416.2 | 304.5 |
| Vertex loads | 251.7 | 251.7 | 217.4 |
| Triangle syncs | 302.8 | 302.8 | 269.5 |

Recording additional material and effect changes nearly halved the
overlay changes, but the entrance with changing lamps still averaged
20.08 ms. A separate diagnostic timed waits for a free libdragon queue
buffer on the previous hybrid. The two 240-frame spans averaged 0.43 ms
per frame with steady lamps and 0.26 ms with changing lamps. This only
measures waits inside queue rollover. It excludes other stalls.

Two builds with 90 packets submitted identical triangle totals and
averaged 19.67 and 20.59 ms with changing lamps. A load-time planner
change moved the hot draw function by 352 bytes. The timing difference
is consistent with sensitivity to code placement, although these tests
do not establish the cause. The 108-packet runs were more consistent
at 19.71 and 19.78 ms with the original compiler flags.

### Measurements after the packet changes

Across seven full-quality sequences the display presented **55.67 fps**
in Ares, up from 54.98 fps. Of 1,680 one-tick frames, 1,339 took more
than 16.67 ms. The matte control is excluded from both figures.

| View | Previous fps | Current fps | Current mean ms |
| --- | ---: | ---: | ---: |
| Entrance, steady | 51.10 | 52.18 | 19.16 |
| Entrance, lamp changes | 50.03 | 50.52 | 19.78 |
| East stairs | 57.90 | 57.90 | 17.35 |
| West archive | 56.07 | 56.74 | 17.56 |
| Plinth | 58.36 | 58.85 | 17.01 |
| North gate | 56.53 | 57.43 | 17.44 |
| Polished orbit | 56.07 | 57.19 | 17.50 |

In the lamp test, the 20 change frames averaged 22.73 ms, up from
22.48 ms. The remaining 220 frames averaged 19.51 ms, down from 19.84.
The four slowest frames all coincided with changes. The worst took
28.07 ms on frame 133, compared with a previous peak of 26.82 ms.
Across the entire lamp test, drawing and effects averaged 8.40 ms,
lighting 4.23 ms, transforms 2.68 ms and gameplay 1.75 ms.

The playable ROM with normal simulation time averaged 18.13 ms over
1,114 frames at the fixed entrance and peaked at 26.78 ms. After the
startup window it presented 55.19 fps, up from 52.26.

All 960 frames in the separate two-tick comparison fit within 33.33 ms.
The mean fell from 19.26 to 19.02 ms and the 95th percentile from 23.85
to 23.33 ms. The peak rose from 27.54 to 28.56 ms, leaving 4.77 ms of
headroom in the worst case. The comparison includes the matte control.

The 120 route samples, 120 lamp samples and 75 Vigil shots matched the
earlier hybrid pixel for pixel across the game viewport. These comparisons
exclude HUD pixels, VI filtering and poses unique to the one-tick run.
The tests cover Ares. Console timings remain unverified.

## Measurements after the texture address changes

The [texture submission study](evidence/meridian-texture-commands.json)
compared two earlier hybrid builds in Ares. Across seven
full-quality sequences, observed throughput rose from 51.63 to 54.98 fps.
This divides total presentations by total VI time, omitting the matte
control. Each sequence has 240 measured frames at one simulation tick per
frame. None sustained 60 fps.

| View | Previous fps | Current fps |
| --- | ---: | ---: |
| Entrance, steady | 43.7 | 51.1 |
| Entrance, lamp changes | 43.0 | 50.0 |
| East stairs | 57.2 | 57.9 |
| West archive | 54.6 | 56.1 |
| Plinth | 57.4 | 58.4 |
| North gate | 54.8 | 56.5 |
| Polished orbit | 55.6 | 56.1 |

At the entrance, the combined guard, effects, detail and six-face
submission changes averaged 22.64 ms with steady lights and 22.70 ms
with changing lights. Bypassing address fixups for recorded textures
reduced those means to 20.15 and 21.20 ms. Sending the live palette
commands separately brought them to 19.59 and 20.06 ms. These results
include CPU and queue stalls. The experiment did not isolate RSP cycles.

Increasing libdragon's low-priority queue from 512 to 2,048 or 4,096
words yielded slightly better mean times on the six-face build but
increased the worst frame above 34 ms with changing lamps. The playable
build retains the installed 512-word queue. An alternative that alternated
guard lighting and reflection updates averaged 51.99 fps with changing
lamps. Its 95th percentile was higher, so it remains outside the game.

With normal simulation time, the entrance play test measured 1,054
frames in 20 reporting windows, averaging 19.14 ms and peaking at
27.04 ms. VI throughput after the startup window was 52.26 fps.
The separate two-tick comparison across eight views averaged 19.26 ms,
with a 23.85 ms 95th percentile. The slowest of its 960 frames took
27.54 ms, leaving 5.80 ms at 30 fps.

Separate captures matched all 120 gameplay, 120 lamp-switch and 75
Vigil viewports. The saved Vigil settings files differed in paths and
recent game history. All other settings and the pose and lighting cues
matched. The comparisons exclude the HUD, VI filtering and intermediate
poses unique to the one-tick test.

## Frame budget before the texture address changes

The [Ares run summary](evidence/meridian-headroom.json) uses the same
level and camera sequences as the earlier hybrid measurements. Across
960 frames at two ticks per frame, mean time fell from 22.28 to 19.94 ms.
The 95th percentile fell from 28.52 to 25.63 ms. The slowest frame took
29.92 ms, leaving 3.41 ms of the 30 fps budget. The north gate peak
fell from 33.03 to 27.07 ms. Timing depends on when page reads, status
reports, audio callbacks and lamp changes coincide.

Separate two-tick capture runs reproduced all 120 route samples and all
120 lamp-switch viewports from the earlier hybrid pixel for pixel. These
checks cover 12,672,000 RGB pixels before the HUD and VI filters. They
do not compare the additional intermediate poses of the one-tick run.

The entrance timing build now groups 2,535 triangles into 162 packets.
Packet storage takes 19,984 bytes. Compared with the earlier hybrid,
sampled peak heap increased by 88.6 KiB and the static image shrank by
37.3 KiB, partly because the moonlight buffers moved to the heap.

At one tick per frame the entrance presented 43.7 fps with steady lamps
and 43.0 fps while switching lamps. In the switching run, drawing and
effects averaged 11.63 ms, lighting 4.20 ms and transforms 2.75 ms.
Their combined time already exceeds the 16.67 ms target before simulation
and audio. The ordinary playable build at the fixed entrance camera
averaged 21.92 ms over 925 frames and peaked at 26.82 ms. After excluding
the first video window containing startup, it presented 45.6 fps.

## Earlier measurements at `6ae0c07`

These results predate the prop packets, cached detail vertices and
one-tick timing option described above.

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
