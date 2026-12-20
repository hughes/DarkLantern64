# Meridian static architecture experiment

The normal [Meridian Chamber](meridian-chamber.md) build uses Tiny3D.
The experimental build changes which pieces of the room reach Tiny3D
and how they are submitted. Both run with 8 MiB.

## Run the comparison

```powershell
python tools/build.py --meridian
python tools/build.py --meridian --hybrid
python tools/meridian_hybrid.py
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
samples fell from 28.36 to 26.50 ms, a 6.5% reduction. All 75 sampled
Vigil views matched pixel for pixel across 3,960,000 pixels. The table gives
milliseconds per frame. The last column counts frames above 33.33 ms
for Tiny3D and then the hybrid.

| View | Tiny3D mean | Hybrid mean | Tiny3D p95 | Hybrid p95 | Over budget |
| --- | ---: | ---: | ---: | ---: | ---: |
| Orbit, matte | 25.81 | 22.81 | 28.90 | 25.26 | 0 → 0 |
| Orbit, polished | 25.67 | 23.95 | 28.25 | 25.82 | 0 → 0 |
| Entrance, steady lights | 30.89 | 29.50 | 33.57 | 32.44 | 9 → 2 |
| Entrance, switching lights | 31.06 | 29.74 | 34.22 | 33.63 | 9 → 9 |

The hybrid divided 1,486 architecture triangles into 106 groups.
Across the whole scene, it submitted about 1,259 fewer triangles per
frame on the orbit and 616 fewer at the entrance. The timing ROMs used
about 38.6 KiB more sampled peak heap and 5.5 KiB less static image space.
This includes moving 16 KiB of fog scratch storage into the room arena
after the Expansion Pak check. Both variants fit the 3 MiB startup limit.

The largest improvement came from views that let us reject whole bays.
Switching lights still produced a 41.43 ms frame. The next useful test
is to isolate palette and lighting updates on the 20 change frames.
Keep the hybrid opt-in until broader walkthroughs and console measurements
show whether the savings justify the extra memory.
