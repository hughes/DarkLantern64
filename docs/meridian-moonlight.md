# Moonlight on the watchman

The ordinary Meridian ROM projects the rose window onto the moving
watchman and casts a soft blue-violet shadow from his posed limbs.
The [Vigil tour](meridian-chamber.md#vigil) uses the same lighting.
The separate **Moonlight Lab** ROM also includes the earlier reference
and three alternative shadow methods. Neither version changes gameplay
visibility, hearing or pathfinding.

The [remodeled watchman](guard-animation-prototype.md#meridian-watchman) uses
the same 20 bone indices. The twelve projected shapes now follow narrower
shoulders, limbs and boots. The lantern pivots at the right glove, at
`(-0.325, 0.842, 0.028)` metres in bind space. Follow the
[shadow checklist](../art/README.md#guard-model-and-animation) after editing.

| Lantern and coat | Foot contact and penumbra |
| --- | --- |
| ![Watchman passing through the rose light](images/meridian-watchman.png) | ![Projected shadow on the west aisle floor](images/meridian-watchman-floor.png) |

The two [320 × 165 Ares captures](evidence/meridian-watchman.json) show
the [careful patrol](guard-animation-prototype.md#patrol-stride) at
**56.25 steps per minute**. See the [patrol camera commands](meridian-chamber.md#moonlit-patrol)
to follow the watchman for 18 seconds or hold the camera still for 12.
Each take uses the live soft shadows. Across 128 held-out poses, the
rebuilt Moonlight Lab I4 masks averaged 86.28% silhouette overlap and
the interpolated CI8 masks averaged 90.76%.
The older six-mode comparisons and timings below cover the 535-triangle guard.

## Play the comparison

Run these commands separately from the repository root.

```powershell
python tools/build.py --meridian --moonlab
python tools/meridian_moon_tour.py
python tools/profile_meridian.py --moonlab
```

Load `build/DarkLantern64-meridian-dust-moonlab-t3d.z64` with 8 MiB.
The experiment starts in Soft. Hold Z and tap R to cycle through Off,
Glass, Limbs, I4, CI8 and Soft. The lower
right of the HUD shows the selection.
R alone still restarts the scene. Use L + C-down to extinguish the room
lamps and look west of the armillary. The carried lamp stays on.

Open `build/lantern-study/meridian/moon/review.html` after the tour to
compare any two treatments on the same frame. The cameras follow the
first 4.8 seconds of the patrol from the front, overhead and beside
the lantern. The game advances four ticks between poses. Each set of six
exposures reuses the camera, guard, lamp and texture residency. For a quick
six-pose preview use `--stride 12` and open `moon-boards-12/review.html`.

The viewer starts with Limbs on the left and Soft on the right. Select
**Across the floor**, pause at pose 48 and press **Floor ×2**. Look at
the boot contact, then trace the arm and shoulder to the right. Change
the left selector to CI8 to compare against the baked walk.

| Projected limbs | Soft projected limbs |
| --- | --- |
| ![Original limb shadows at pose 48](images/meridian-limbs.png) | ![Blue-violet penumbra at pose 48](images/meridian-penumbra.png) |

| Before | Stained glass and CI8 |
| --- | --- |
| ![Original guard at pose 51](images/meridian-glass-before.png) | ![A streak of moonlight crosses the chest at pose 51](images/meridian-glass-after.png) |
| ![Glass only at pose 35](images/meridian-shadow-before.png) | ![Shadow stretches right from the guard's feet at pose 35](images/meridian-shadow-after.png) |

The top pair isolates the change on the guard. The bottom pair keeps
his lighting fixed and adds the moving shadow. These are the game's
320 × 165 viewports from the matched Ares capture.

## What the ROM does

The [window cooker](../tools/meridian_glass.py) samples the four authored
rose panels and the screen gaps. The [renderer](../src/meridian_glass.inc)
looks up color and transmission at 187 posed points. The map and vertex
lookup tables occupy 17,494 bytes. Dark cloth absorbed the first version's
blue bands. The close view now uses spare shade alpha for a directional
highlight after texture modulation in the RDP's second cycle. The distant
fog path keeps that alpha for fog and applies just the vertex tint.

The [floor pass](../src/meridian_shadow.inc) tests depth without writing
it. All four methods project away from the moon, independently of the
camera. Both limb modes project twelve joint segments and shade them
with a 1 KiB capsule mask. I4 and CI8 use the same 10 × 6 vertex grid,
with opacity sampled from the window pattern. Their 90 triangles follow
the guard and scale with the distance to the light. The floor's existing
contact shadow remains active in all modes.

The [soft mask](../src/meridian_penumbra.h) is a single 32 × 32 IA8
texture generated at startup. Four 16 × 16 cells give the boots, legs,
coat and arms, and head increasingly soft profiles. The intensity channel
controls the blue-violet tint and alpha controls how much the mask covers
the stone. The core stays dark and the tint peaks in the fading edge.
The cell stays fixed per bone, so lifting a foot cannot switch profiles.

Each end of a projected segment retains its posed height above the
floor. Each metre of height adds 7.7 cm to the outer radius and lowers
opacity by 17% of the original value. These are artistic controls.
Soft uses one mask upload and at most 24 triangles per draw. The lab
keeps the original mask and the two baked atlases for comparison, so
the additional mask takes 1 KiB of RAM.

The [atlas](../tools/meridian_shadow_atlas.py) holds eight relative
headings and sixteen phases per heading. I4 selects the nearest 1 KiB frame.
CI8 keeps a 2 KiB index texture and 4 KiB of coefficients per heading and
interpolates 256 IA16 palette entries. The cooker groups texels by how
their coverage changes across the I4 poses. It keeps the most useful
256 rows, taking extra care with phases where coverage was lost, then
uses the median coverage of each group at each phase. The intermediate
poses are reserved for testing. Doubling the sample count raised the combined
atlas from 96 to 176 KiB in Moonlight Lab only. Ordinary Meridian still
uses the twelve live limb shapes.
Framebuffer ownership protects the three 512-byte live palettes. Only
one mask needs to be in TMEM. The I4 route transfers 1 KiB per draw,
the CI8 route 2 KiB plus 512 bytes of palette data.

| West tracking view | Presents/s | Mean ms | p95 ms | Worst ms | Over 33⅓ ms |
| --- | ---: | ---: | ---: | ---: | ---: |
| Original | 42.89 | 23.21 | 27.15 | 28.14 | 0/120 |
| Glass | 39.02 | 25.71 | 29.36 | 30.54 | 0/120 |
| Glass and limbs | 38.39 | 26.17 | 29.86 | 31.08 | 0/120 |
| Glass and soft limbs | 37.86 | 26.29 | 29.96 | 31.50 | 0/120 |
| Glass and I4 | 37.59 | 26.67 | 30.95 | 32.95 | 0/120 |
| Glass and CI8 | 37.08 | 26.94 | 31.32 | 32.37 | 0/120 |

The [six-mode Ares run](evidence/meridian-penumbra.json) starts the same
patrol for every mode with a 15-frame warmup and two simulation ticks
per rendered frame. Guest audio, streaming, brass, bloom and dust are on.
Host audio, video and framebuffer dumps are off. This short west view
does less geometry work than the entrance lamp test. The figures cannot
establish sustained performance on original hardware.

Soft averaged 0.11 ms more than Limbs on this run, using the unrounded
timings. The tour's 360 original frames matched the [five-mode
baseline](evidence/meridian-moonlab.json) byte for byte. All 72 Soft
frames differed from Limbs, with the same triangle counts at every pose.

The original six-mode test ROM occupied 5,390,336 bytes with a 3,128,136-byte
startup image. At the entrance without input, CI8 averaged 33.44 presentations/s
with 17 of 750 frames over budget. The 8 MiB boot and the expected 4 MiB
Expansion Pak warning both passed. Physical controls remain untested.
That diagnostic tour's 3,144,680-byte startup image left 1,048 bytes
under the 3 MiB build limit. Tours now load their camera data from DFS.

**Tradeoffs.** Across 64 unseen midpoint poses at the eight baked headings,
mean silhouette overlap was 86.56% for I4 and 90.57% for CI8. Both dropped
to about 69% halfway between headings at the baked walk phases. The ROM
uses limbs for visible guards moving slowly or more than 16.5° from the
nearest heading, and if atlas loading fails. Switching to limbs can still
pop. The filmed west crossing stays in one sector. It tests temporal
interpolation and does not exercise every turn. The shadow approximates
the moon fraction over the existing floor bake. It can darken some warm
light and cannot climb stairs or wrap up a wall.

## Where the light falls

In game metres, Y points up. The [moon lamp](../tools/blender/chamber/chamber.py)
is at `L = (7.3, 20.85, -29)`. The [rose](../tools/blender/chamber/rose.py)
is centred at `(0, 7.28, -9.18)`. For a world point `P = (x, y, z)` in the
room, trace the ray back to the window. The result is in metres from its
centre, positive right and up.

```text
s = 19.82 / (z + 29)
u = 7.30  + (x - 7.30)  * s
v = 13.57 + (y - 20.85) * s
slot = 0.0090005 + (v - 0.255 * u) * 19.28 / 19.82
```

Compare `slot` with the eight gaps in the exterior screen at Z = −9.72.
The [dust code](../src/meridian_dust.c) already maps those gaps onto the
glass. Its shortened chords place motes near the middle of the beams.
For the guard, use the full pane pattern and opaque tracery. The screen
transmits about 5% between gaps. A gap crossing alone cannot predict the
light through a particular pane.

The [Procession record](evidence/meridian-afterglow.json) identifies the
870-frame Ares run with build ID beginning `8aa4556c`. Its logged guard
positions put him on the west leg at X = −2.10, moving from Z = 2.45
toward −3.45. Applying the equations to the centreline within a 2.15 m
radius gives these two broad crossings, in seconds at 30 captured frames
per second. Heights approximate body landmarks and exclude limb swing.

| Sample height | Gap 0.44 to 0.73 | Gap −0.76 to −0.44 |
| --- | --- | --- |
| Chest, 1.35 m | 0.50–1.17 | 3.13–3.70 |
| Head, 1.75 m | 1.10–1.77 | 3.67–4.27 |
| Chest on the next lap | 19.33–20.00 | 21.97–22.60 |

The [Watch shot](../tools/meridian_procession.py) starts at 10 seconds on
the east leg, outside the projection.

## Options for lighting the uniform

The original lighting comparison used 20 bones, 738 attribute vertices and
535 triangles, including 48 that span joints. The [current guard](../content/assets/guard/guard.character.json)
has 368 attribute vertices and 330 triangles, including 112 that span joints.
The [renderer](../src/render_t3d.inc) shares colors by bone and normal.
Two points with the same normal can see different panes. Keep the grouped
base lighting and sample the projection separately. Use the current
`gpu_world_palette` before the next actor replaces it. Reject actors
outside the projected cone and soften the pattern to avoid flicker.
Precompute the pane tint, screen transmission and dark lead lines in
one window map. Sample in world space so a blue stripe stays in the
beam as an arm swings through it. Weight the added color by the normal
facing the source. This prevents the back of the coat lighting up.
Self-occlusion between limbs would still be approximate.

| Approach | Extra storage and work while visible | Tradeoff |
| --- | --- | --- |
| Bone samples | 8 KiB for a 64×64 RGB555 map, 20–40 samples per pose and under 0.5 KiB of sample colors | Cheap broad washes. Adjacent limbs can change color abruptly. |
| **Posed vertices** | Same map, 3,372 bytes for two 16-bit index arrays and 316 packed colors. Project 316 distinct position and bone pairs, then blend during the existing 766 padded vertex uploads. | No extra draw. Large triangles soften narrow streaks. Apply the same color in the fog path and preserve alpha. |
| Second textured pass | A 64×64 CI4 projection and palette take 2,080 bytes. Three fenced vertex copies add 36,768 bytes. Replay 535 triangles in 11 batches. | Sharper detail. Check depth equality, grazing angles and light leaking onto back faces. The [painted atlas](guard-atlas-study.md) already occupies all TMEM, so a separate upload is required. |

## Options for casting a shadow

Project each posed joint from the same source onto the floor at
`L + (P - L) * 20.85 / (20.85 - P.y)`. Keep the existing
[lantern contact shadow](../src/meridian_light.inc) separate. Depth-test
against the opaque scene, leave depth writes off and confine the effect
to the moonlit floor.

| Approach | Estimated cost | Main limitation |
| --- | --- | --- |
| Feathered limb quads | Stretch a soft capsule between each pair of projected joints. The live test uses 12 quads and 24 triangles. | Overlaps get too dark. Fade each shape by local moonlight. |
| Dynamic capsule mask | Draw projected capsules into a 32×64 I8 mask, taking the maximum coverage at each pixel. Multiply by direct moonlight in the cool pool. Three buffers use 6 KiB, one upload takes 2 KiB of TMEM. | CPU rasterization every pose. Restrict work to each capsule’s bounding box. |
| Pose-driven CI8 mask | In a camera-independent floor frame, cluster texels by their coverage over sixteen walk phases. Eight heading sectors each store 2,048 indices and 256 × 16 one-byte coefficients, 48 KiB total. Three IA16 palettes add 1,536 bytes. | Interpolate the 256 alphas within one sector. One mask and one TLUT fit in TMEM. Check heading changes and poses outside the baked walk cycle. |

The [chamber palettes](../tools/archive_transport.py) reuse indices for
distant texels and combine direct moonlight with indirect light and glass.
Changing a shared entry would darken unrelated stones. An optional second
bake could isolate direct moonlight. Keep ambient and lantern light in the
base plate, then add only the unoccluded moon contribution. Give texels
that need independent shadow values distinct CI indices, splitting the
receiver or using a separate mask when 256 entries run out.

The live test samples direct window transmission at the vertices of a
subdivided shadow patch. It multiplies the interpolated fraction by the
CI8 shadow alpha and blends a cool, dark tint. This preserves detail
and fades the shadow out between beams.
The CI8 mask occupies the 2 KiB texture half of TMEM and the TLUT uses
the other half. Draw this patch after the stone pass. Sampling a second
full-size texture in the same pass would exceed that budget.

For greater accuracy, generate two versions of the floor with identical
lamps and the window open or blocked. Their linear-light difference gives
the direct contribution. On a small receiver, bake that difference into
vertex colors and attenuate it with the inverse shadow mask. Compare an
unobstructed frame against the existing bake before enabling the walk.
Doing this across the chamber would cost extra fill, mesh detail and
blend setup. Start with one pool.

## How well the palette tracks the walk

Run `python tools/meridian_shadow_study.py` and open
`build/meridian-shadow/review.html` to play or step through the comparison.
The [study](../tools/meridian_shadow_study.py) uses the game's C animation
code to pose the guard at X = −2.1, Z = 0, facing down the west aisle. It
projects the full mesh onto the floor at 32 equally spaced phases.
The original guard's shadow spanned 3.40 m over the cycle. Each 64 × 32 mask covers 4 × 1.5 m,
with 16 × 16 subpixel samples per texel.

Treat each texel's coverage at the sixteen even phases as a vector. Cluster
these vectors into 256 groups. The 2 KiB CI8 texture stores group numbers,
and a further 4 KiB stores sixteen opacity samples for each group. Each
sample uses the group's median coverage to limit outliers at the boot
edges. At runtime the renderer blends adjacent samples per group into one
IA16 palette. The texture stays unchanged throughout the step.

The following image and table record the earlier eight-phase experiment.

![Projection, palette interpolation and absolute error for the eight unseen poses](images/meridian-shadow.png)

| Reconstruction of the eight unseen poses | Bytes per heading | Mean overlap |
| --- | ---: | ---: |
| Interpolate eight I8 masks | 16,384 | 95.07% |
| Interpolate the CI8 palette | 4,096 | 94.73% |

The [earlier measurements](evidence/meridian-shadow.json) divide summed minimum
coverage by summed maximum coverage. Blank space adds no credit. The worst
CI8 pose scored 94.04%. Most visible error occurs at the swinging feet.
Only 0.34 percentage points of mean overlap are lost to palette compression.
Try more walk phases before increasing the texture resolution.

This test covers geometry at one position and heading. A moving version
should rotate the patch away from the source and scale its length with
distance. Select a baked heading relative to that direction. Check turns
for popping and use the limb approximation for an unbaked animation.
Clip to actual floor triangles before extending the effect to the plinth
or steps. A single flat decal would slide up vertical faces.

## Further checks

In the current comparison, check the chest before the head, the knees
across seams, and a foot leaving the pool. Repeat at
10 seconds to catch unwanted changes. Compare fixed-camera and tracking
views to detect sliding. Check both resident and streamed floors.

The option tables include estimates. Repeat the timing test without
capture readback over both a crossing and a turn. Report
peak lighting and triangle costs, memory headroom and any missed presents.
Offline playback gives no hardware timing guarantee.
