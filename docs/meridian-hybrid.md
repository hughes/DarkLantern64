# Meridian static architecture experiment

The normal [Meridian Chamber](meridian-chamber.md) build uses Tiny3D.
The experimental build changes which pieces of the room reach Tiny3D
and how they are submitted. Both run with 8 MiB.

## Run the comparison

```powershell
python tools/build.py --meridian
python tools/build.py --meridian --hybrid
python tools/meridian_hybrid.py
python tools/meridian_hybrid.py --lamp-views
```

Open `build/DarkLantern64-meridian-dust-hybrid-t3d.z64` in Ares to play
the prototype. The baseline file is `build/DarkLantern64-meridian-dust-t3d.z64`.
The playable builds use normal simulation time.

The third command builds and runs six separate ROMs in sequence. It
prints the path to `report.json`. Use `--output` to choose a new directory,
or `--timing-only` or `--capture-only` to repeat one part. The directory
contains the build manifests, timing summaries and paired lossless
320×165 game viewports. Compare matching frame numbers in `vigil-base`
and `vigil-static`. Each tour's `tour.json` identifies the pose and shot.

The last command runs two additional readback ROMs. It replays the
entrance benchmark's 20 lighting changes and checks each change frame
and the five frames that follow it. The tool verifies the actual lamp
settings, page reads and image checksums, then compares the decoded PNGs
in `lamps-base` and `lamps-static`. The frame numbers in these directories
start at one. The readback runs contribute no timing data.

## What changes

* Nine untextured, world-space architecture meshes share materials
  across bays. The prototype partitions each mesh into short runs of
  triangles at load time. It keeps face order, the original vertex pairs
  and both sides of the railings. Each run has a bounding box and can
  reload its own vertices if the preceding run was outside the view.
* A visible run transfers its indices together, using Tiny3D strip
  restarts to preserve triangle winding. The planner budgets the index
  transfer against the same RSP memory as the transformed vertices. A
  triangle spanning the entire buffer keeps the ordinary draw command.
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
* Both paths use the same Tiny3D microcode for transformation, clipping
  and triangle setup. The moving guard, doors, lantern, shadows and
  polished armillary retain their existing rendering paths.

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

The [Ares measurements](evidence/meridian-hybrid.json) cover 480 timed
frames per renderer. Mean elapsed time across the four equally sized
samples fell from 28.38 to 26.69 ms, a 5.9% reduction. The table gives
milliseconds per frame. The last column counts frames above 33.33 ms
for Tiny3D and then the hybrid.

| View | Tiny3D mean | Hybrid mean | Tiny3D p95 | Hybrid p95 | Over budget |
| --- | ---: | ---: | ---: | ---: | ---: |
| Orbit, matte | 25.78 | 23.00 | 28.98 | 25.54 | 0 → 0 |
| Orbit, polished | 25.67 | 24.12 | 27.57 | 26.14 | 0 → 0 |
| Entrance, steady lights | 30.92 | 29.91 | 33.58 | 32.89 | 10 → 3 |
| Entrance, switching lights | 31.14 | 29.74 | 35.18 | 32.37 | 11 → 5 |

All 75 sampled Vigil views and all 120 switching frames matched the
baseline pixel for pixel. The two readback sets cover 10,296,000 pixels.

The hybrid divided 1,486 architecture triangles into 106 groups.
Across the whole scene, it submitted about 1,259 fewer triangles per
frame on the orbit and 616 fewer at the entrance. The timing ROMs used
about 38.5 KiB more sampled peak heap and 1.6 KiB less static image space.
This includes moving 16 KiB of fog scratch storage into the room arena
after the Expansion Pak check. Both variants fit the 3 MiB startup limit.

## Lighting changes

For the 20 frames where a lamp actually changed, the current hybrid
averaged 31.52 ms versus 33.75 ms on the matched Tiny3D run. Across
the full switching sequence, time beyond the 30 fps budget totaled
11.78 ms versus 31.88 ms. The slowest hybrid frame was 39.60 ms when the
second nave lamp went dark. Five changes still exceeded the budget.

The first hybrid at `677b6e8` had nine misses in the switching sequence
and a 41.43 ms maximum. Its switching mean also rounded to 29.74 ms.
The new version reduces those spikes at a cost of 0.16–0.19 ms on the
orbit and 0.41 ms with steady entrance lighting in these runs. The
steady entrance missed three frames compared with two originally.
Keep the hybrid opt-in until broader walkthroughs and console measurements
show whether the savings justify the extra memory.
