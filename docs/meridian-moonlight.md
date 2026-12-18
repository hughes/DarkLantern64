# Moonlight on the watchman

**Pair a stained-glass projection on the uniform with a separate CI8 shadow
on the floor.** The window stays fixed in the world as the guard moves.
The palette animates his silhouette while a floor patch follows his feet.
The [offline test](#how-well-the-palette-tracks-the-walk) uses the actual
guard and walk cycle. Neither effect is enabled in the playable ROM.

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

## Lighting the uniform

The [guard](../content/assets/guard/guard.character.json) has 20 bones,
738 attribute vertices and 535 triangles, including 48 that span joints.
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

## Casting a shadow

Project each posed joint from the same source onto the floor at
`L + (P - L) * 20.85 / (20.85 - P.y)`. Keep the existing
[lantern contact shadow](../src/meridian_light.inc) separate. Depth-test
against the opaque scene, leave depth writes off and confine the effect
to the moonlit floor.

| Approach | Estimated cost | Main limitation |
| --- | --- | --- |
| Eight feathered limb quads | Reuse the [1 KiB glow mask](../src/meridian_bloom.h), stretch each quad between projected joints and draw 16 triangles. | Overlaps get too dark. Fade each shape by local moonlight. |
| Dynamic capsule mask | Draw projected capsules into a 32×64 I8 mask, taking the maximum coverage at each pixel. Multiply by direct moonlight in the cool pool. Three buffers use 6 KiB, one upload takes 2 KiB of TMEM. | CPU rasterization every pose. Restrict work to each capsule’s bounding box. |
| Pose-driven CI8 mask | In a camera-independent floor frame, cluster texels by their coverage over eight walk phases. Eight heading sectors each store 2,048 indices and 256 × 8 one-byte coefficients, 32 KiB total. Three IA16 palettes add 1,536 bytes. | Interpolate the 256 alphas within one sector. One mask and one TLUT fit in TMEM. Check heading changes and poses outside the baked walk cycle. |

The [chamber palettes](../tools/archive_transport.py) reuse indices for
distant texels and combine direct moonlight with indirect light and glass.
Changing a shared entry would darken unrelated stones. An optional second
bake could isolate direct moonlight. Keep ambient and lantern light in the
base plate, then add only the unoccluded moon contribution. Give texels
that need independent shadow values distinct CI indices, splitting the
receiver or using a separate mask when 256 entries run out.

For a first real-time test, bake a coarse grid of the direct moon fraction
over the west floor. Sample it at the vertices of a subdivided shadow
patch. Multiply the interpolated fraction by the CI8 shadow alpha and
blend a cool, dark tint. This preserves detail and fades the shadow out
between beams, though lantern light inside the patch can darken too.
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
projects all 535 triangles onto the floor at 16 equally spaced phases.
The shadow spans 3.40 m over the cycle. Each 64 × 32 mask covers 4 × 1.5 m,
with 16 × 16 subpixel samples per texel.

Treat each texel's coverage at the eight even phases as a vector. Cluster
these vectors into 256 groups. The 2 KiB CI8 texture stores group numbers,
and a second 2 KiB stores eight opacity samples for each group. At runtime
the renderer would blend two adjacent samples per group into one IA16
palette. The texture can stay unchanged throughout the step.

![Projection, palette interpolation and absolute error for the eight unseen poses](images/meridian-shadow.png)

| Reconstruction of the eight unseen poses | Bytes per heading | Mean overlap |
| --- | ---: | ---: |
| Interpolate eight I8 masks | 16,384 | 95.07% |
| Interpolate the CI8 palette | 4,096 | 94.73% |

The [measurements](evidence/meridian-shadow.json) divide summed minimum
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

## First in-game comparison

Track the west leg from 0.4 to 5.2 seconds. Capture identical poses with
the effect off, light only, then light and shadow. Check the chest before
the head, the knees across seams, and a foot leaving the pool. Repeat at
10 seconds to catch unwanted changes. Compare fixed-camera and tracking
views to detect sliding. Check both resident and streamed floors.

The budgets above are counts and estimates. Measure frame times separately
without capture readback, including the first crossing and a turn. Report
peak lighting and triangle costs, memory headroom and any missed presents.
Offline playback gives no hardware timing guarantee.
