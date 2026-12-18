# Lantern Lab · two lamps on carved stone

**Keep one CI8 patch as the default for this experiment.** It preserves the dark
relief around the compass and the masonry joints better than CI4. A second
CI8 palette buys a small reduction in reconstruction error at nearly twice
the palette evaluation cost. The [Meridian Chamber](meridian-chamber.md)
uses fixed CI8 bakes for its first playable art pass. The next relighting
test needs a real corner to check occlusion and seams during movement.

| Vertex · RGBA16 | CI4 · 16 entries | CI8 · 256 entries |
| --- | --- | --- |
| ![Vertex lighting](images/lantern-vertex.png) | ![CI4 wall](images/lantern-ci4.png) | ![CI8 wall](images/lantern-ci8.png) |

These are raw 320×240 Ares framebuffers before VI filtering. All three views
use identical geometry, camera, exposure and lamp intensities. Vertex shades
a 25 cm grid and modulates the albedo texture. The indexed paths store fixed
texel indices and update RGB5551 palettes. An offline height field supplies
local shadows and a sparse one-bounce approximation. The relief has no
geometric parallax and cannot respond to a new occluder.

## Reproduce the experiment

Run the commands in order. Keep Ares jobs serial. All variants use the
standalone resident [fixture](../content/lantern_lab.json) with Tiny3D.

```powershell
python tools/project_status.py
python tools/lantern_study.py
python tools/build.py --lantern-lab
python tools/capture_ares.py --lantern-lab --headless
python tools/capture_ares.py --lantern-lab --headless --per-corner
python tools/capture_ares.py --lantern-lab --headless --transitions
python tools/capture_ares.py --lantern-lab --headless --patches 2
python tools/profile_lantern.py --per-corner
python tools/profile_lantern.py
python tools/profile_lantern.py --patches 2
python tools/run_tests.py --pattern "test_lantern_*.py"
```

The interactive ROM is `build/DarkLantern64-lantern_lab-transport-t3d.z64`.
Add `--lantern-patches 2` to the build command to try the split wall.
A and B advance amber and blue independently in quarter steps. L cycles
Vertex, CI4 and CI8. R resets and Start toggles stats. Look with the stick,
move with C and crouch with Z. The ROM requires 8 MiB.

The study writes the [offline reference comparison](images/lantern-comparison.png)
and `metrics.json` to `build/lantern-study/`.
Capture manifests under `build/scenes/lantern_lab/captures-transport*.json`
point to each run's PNGs. The sweep reports in `build/lantern-study/sweep*.json`
link to raw logs, settings and the tested ROMs. The [evidence summary](evidence/lantern-lab.json)
records build IDs, ROM and debug-map hashes, image hashes and measurements
for the 2026-12-18 UTC run. The checkout included unrelated in-progress BUI edits.

## Image quality

The offline reference integrates the whole 4 × 2 m wall before dividing it
into tiles. Each response has nine unsigned Q4.12 coefficients for linear
base, amber and blue RGB. Sum first, then apply the square-root display
curve and round to five bits. RGB fitting clusters only the fully lit view.
Response fitting clusters all four on/off combinations. Both use the same
quantization, palette sizes and 25 lamp settings.

| Fit | Held-out RGB RMSE | Both on | Transition RMSE |
| --- | ---: | ---: | ---: |
| CI4, RGB | 7.78 | 8.22 | 3.85 |
| CI4, response | 7.53 | 9.23 | 3.59 |
| CI4, response, two patches | 7.29 | 9.05 | 3.55 |
| CI8, RGB | 4.26 | 3.04 | 3.20 |
| CI8, response | 3.37 | 3.80 | 2.90 |
| CI8, response, two patches | 3.02 | 3.30 | 2.90 |

The split rows use one independently fitted response palette per half.
Held-out error pools 21 settings on 0–255 display channels. Transition error
compares the changes across all 40 adjacent quarter steps. These are texel
errors before filtering. Both single-patch response fits sacrifice accuracy
with both lamps fully lit.

| Split CI4 | Split CI8 | Single CI8, oblique |
| --- | --- | --- |
| ![Split CI4](images/lantern-ci4-2.png) | ![Split CI8](images/lantern-ci8-2.png) | ![CI8 from the right](images/lantern-oblique.png) |

The two patches share the wall's visibility test and global UVs. The first
128 triangles draw the bottom half, the rest draw the top. Each half has
16 rows plus one filtering gutter. Both encode rows 15 and 16. Those copies
disagree by 9.36 RGB RMSE for CI4 and 3.02 for CI8, with peak channel
differences of 58 and 17. CI4 shows a conspicuous change in color through
the compass. CI8 looks smoother, though the close angled view still shows
the coarse texel grid. This test holds surface area and geometry fixed.
It measures two binds on one receiver, with no paging or independent culling.

The cached and per-corner ROMs produced identical PNG hashes for **all eight
views**. A separate sequence starts in Vertex at 25% amber and 75% blue,
raises both to full, switches to CI8 with both off, restores the mix in CI8
and changes only the mode back to Vertex. Both modes changed the center of
the wall. The two mixed Vertex framebuffers matched byte for byte.

| Amber only | Blue only | 25% amber, 75% blue |
| --- | --- | --- |
| ![Amber](images/lantern-warm.png) | ![Blue](images/lantern-cool.png) | ![Mixed](images/lantern-mixed.png) |

At the front camera the gameplay light meter read 68% at full power in
all three modes, 19% with both lamps off, 43% for amber alone, 44% for
blue alone and 44% for the mix. It reached 100% near the blue lamp in
the oblique view. The lit side and the cast shadow around the rim reverse
when the active lamp changes. The meter still uses the game's direct
visibility probes. The moving sweep checks camera motion and binds without
exporting frames, so the captures cannot rule out shimmer between poses.

## Why lamp changes took so long

The original ROM reproduced the handoff exactly. Its SHA-256 was
`2757eceaf5c41c595e25f40cc69653fbad95e01dcb58e525340cd63f150e2193`.
All 24 elapsed frames above 33⅓ ms landed on steps 20, 40, 60, 80, 100,
120, 140 and 160 in each mode. Even with indexed shading, 1,152 surrounding
corners still needed updates.

The renderer now evaluates each distinct light response once per lamp
setting. Vertex needs 299 responses for 1,920 corners. Indexed modes need
146 for their surroundings. Material color and emission still apply per
model. Lamp changes invalidate the wall until Vertex needs it. Startup and
return use the same quantized coefficients. CPU relighting runs between
the queue flush and display acquisition. Writes to packed vertices still
wait for the RSP fence. Each framebuffer owns a separate TLUT per patch
so later uploads cannot overwrite an in-flight palette.

Each sweep has 60 warmup frames and the same 180-frame moving camera path
per mode. The camera moves laterally and in depth while changing yaw and
pitch. Samples are buffered until the final profile window closes. The
parser matches all 540 work and elapsed tick pairs against the ordinary
profile and verifies the ordered frames, relight counts and upload sizes.
The per-corner control uses the same timing and scheduling as the cached
path. Differences from the historical ROM also include the scheduling and
logging changes.

### Time on the eight lamp changes per mode

All entries are mean milliseconds. Relight includes the CPU corner writes
and cache invalidation. Evaluation includes TLUT writeback. Upload measures
command submission, including any CPU stalls. These three exclude guest
audio callbacks. Work includes the three phases, audio, packed vertex
updates, simulation, HUD and other work. Elapsed adds the display and fence
waits. The waits can shrink when CPU work overlaps a previous frame.

| Path | Relight | Palette | Upload | Wait | Work | Elapsed |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Per-corner Vertex | 22.60 | 0 | 0.14 | 0.03 | 32.89 | 32.92 |
| Cached Vertex | 5.80 | 0 | 0.13 | 5.62 | 15.62 | 21.24 |
| Per-corner CI4 | 13.65 | 0.08 | 0.10 | 0.03 | 20.88 | 20.91 |
| Cached CI4 | 3.43 | 0.08 | 0.12 | 8.03 | 10.54 | 18.57 |
| Per-corner CI8 | 13.64 | 1.04 | 0.10 | 0.03 | 21.85 | 21.88 |
| Cached CI8 | 3.42 | 1.07 | 0.12 | 8.22 | 11.21 | 19.43 |
| Split CI4 | 3.30 | 0.15 | 0.14 | 8.15 | 10.58 | 18.73 |
| Split CI8 | 3.32 | 2.06 | 0.18 | 8.90 | 12.58 | 21.48 |

### All 180 frames per mode

| Path | Mean elapsed ms | p95 | p99 | Max | Max work ms | Over 33⅓ ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Per-corner Vertex | 16.71 | 20.94 | 35.11 | 35.13 | 35.10 | 4 |
| Per-corner CI4 | 16.71 | 20.70 | 20.90 | 23.82 | 23.78 | 0 |
| Per-corner CI8 | 16.71 | 20.88 | 21.82 | 24.73 | 24.69 | 0 |
| Cached Vertex | 16.71 | 20.64 | 24.33 | 24.36 | 17.60 | 0 |
| Cached CI4 | 16.71 | 20.53 | 21.29 | 22.77 | 14.15 | 0 |
| Cached CI8 | 16.72 | 20.62 | 20.96 | 23.68 | 14.98 | 0 |
| Split ROM, Vertex | 16.72 | 20.65 | 23.48 | 24.18 | 17.37 | 0 |
| Split CI4 | 16.71 | 20.20 | 20.96 | 21.95 | 13.22 | 0 |
| Split CI8 | 16.73 | 20.63 | 22.81 | 24.98 | 15.86 | 0 |

The control's four overruns occurred in Vertex at frames 40, 60, 120 and
140. Each whole sweep recorded 597 VI origin changes and 252 guest audio
callbacks. The control, cached and split runs had 7, 5 and 6 repeated scans,
respectively, all in the first profile window. The worst gaps were 8, 6
and 7 scans. These counts include startup and warmup. VI origin tracking
does not assign a presentation timestamp to each CPU sample.

| Wall | Binds per frame | Indices + linear tables, bytes | Logical upload per frame, bytes |
| --- | ---: | ---: | ---: |
| Vertex | 1 | — | 4,096 |
| CI4 | 1 | 1,312 | 1,056 |
| Split CI4 | 2 | 1,664 | 1,152 |
| CI8 | 1 | 6,656 | 2,560 |
| Split CI8 | 2 | 11,392 | 3,200 |

All indexed runs evaluated palettes on 27 frames per mode, once per
framebuffer slot at each of nine settings. Every bind uploads indices
and a TLUT because other materials and the HUD can replace TMEM. The ROM
contains both formats and the conventional material. The interactive ROM
is 540,672 bytes with an 877,736-byte static image. The single-patch cached
sweep sampled 955,768 bytes of peak heap use. This sample excludes static
storage and can miss short peaks.

The diagnostic disables host video and sound. It does not measure physical
bus traffic, GPU completion time, audible playback or sustained gameplay.
Check normal audio and gameplay, then repeat on an original N64 with an
Expansion Pak before making a performance claim. Keep texture paging and
streamed animated assets separate from this resident test.

## Validation scope

The 35 Lantern Lab tests, six lighting cook tests and ten capture tests
passed. The portable acceptance profile passed its capability and C checks
and retained the declared Python fixture failure. Of 750 Python tests,
747 passed. The Sponza traversal test reported
`ValueError: Level collision differs from geometry: sponza-collision-parapet-north`.
The Windows symlink privilege and local Thief Gold asset checks skipped
because the privilege and `DL_THIEF_GOLD` were unavailable. The full editor
and gameplay acceptance profile remains pending.
