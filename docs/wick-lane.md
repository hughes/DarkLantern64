# Wick Lane

A 67.7 m walking loop passes thirty shopfronts, two fruit stalls and an overhead passage. I took the overhanging floors around [Little Shambles in York](https://www.yorkconservationtrust.org/our-buildings/4-jubbergate) as a starting point. The street plan and shops are original.

![Wick Lane from the starting position](evidence/wick-lane/lane.png) ![The market and clock tower](evidence/wick-lane/market.png)

## Explore

Open **File → Levels → Wick Lane** in the editor. To play the standalone ROM, run this from the repository root.

```powershell
python tools/build.py --level content/wick_lane.json --run
```

Follow the hanging signs toward the rose window. Walk between the stalls and use **A** (**E** on the keyboard) beside the silver crystal to the right of the tower. Continue past the second stall and turn right into the narrow lane. Walk under the covered bridge. At the far end, turn left through the gold-trimmed doorway and use the gold relic. To keep exploring, turn right at the doorway and follow the light back to the bakery instead.

![The bakery](evidence/wick-lane/baker.png) ![The crossing](evidence/wick-lane/crossing.png)
![A fruit stall](evidence/wick-lane/fruit.png) ![The lane under the bridge](evidence/wick-lane/return.png)
![The treasury gate](evidence/wick-lane/treasury.png) ![Looking back from the market](evidence/wick-lane/reverse.png)

These are unmodified 320 × 240 diagnostic framebuffers before the VI filter. The gameplay measurements below used the [default display](display-modes.md) at 512 × 240, 16-bit color, hardware antialiasing and VI dedithering.

## Window light at street level

| Previous artwork | Softer window light and simpler trim |
| --- | --- |
| ![Sharp bakery lattice](evidence/wick-lane/spill-bakery-before.png) | ![Amber light spreads across the paving](evidence/wick-lane/spill-bakery-after.png) |
| ![Tracery on the square](evidence/wick-lane/spill-square-before.png) | ![Soft patches of color under the rose window](evidence/wick-lane/spill-square-after.png) |
| ![Lattice and repeating gold under the bridge](evidence/wick-lane/spill-bridge-before.png) | ![Window light and dark timber below the passage](evidence/wick-lane/spill-bridge-after.png) |
| ![Filigree across the treasury beam](evidence/wick-lane/spill-gate-before.png) | ![One brass diamond above the relic](evidence/wick-lane/spill-gate-after.png) |
| ![Gold lines seen edge-on](evidence/wick-lane/spill-angle-before.png) | ![Plain timber on the underside](evidence/wick-lane/spill-angle-after.png) |

At walking height the whole footprint of a window can shrink to a few rows of pixels. The [street generator](../tools/wick_lane.py) now bakes the light reaching the cobbles into two 32 × 32 transmission maps. The bakery and bridge share an amber wash that widens as it fades away from the glass. In the square, soft areas of colored light overlap around a warm center. The rose window keeps its tracery on the tower.

The [matched captures](evidence/wick-lane/soft-light.json) use the same cameras, animation times and 512 × 165 viewport in both builds. Adjacent texels on the old masks could jump from 0 to 31 on a single color channel. The largest step on either new map is 6. The renderer still adds the light and uses the same depth adjustment. Sharing the lantern and painted wood materials kept the street within 64 slots.

The 81-pose check with the new artwork compared the original floor, the lit floor and the isolated light over black while keeping the scene depth and antialiasing coverage intact. All 6,842,880 pixel samples matched the sum of the floor and light channel values. The light brightened 462,442 samples and lowered no channel. Both wall views remained fully blocked.

The treasury and bridge used to repeat a small filigree tile across every face of the beam, even the underside. Their new 64 × 32 page puts one brass lozenge across each long face. The short ends and post cuffs take a plain slice of the bevel. The undersides sample one timber color. The shared Canal Gallery artwork is unchanged.

## Lantern light

| Original street | Relit street |
| --- | --- |
| ![Original entry](evidence/wick-lane/original/lane.png) | ![Warm pool at the crossing](evidence/wick-lane/lane.png) |
| ![Original bakery](evidence/wick-lane/original/baker.png) | ![Light from the bakery falls off at the jamb](evidence/wick-lane/baker.png) |
| ![Original back lane](evidence/wick-lane/original/return.png) | ![Dark passage and light from the nearby window](evidence/wick-lane/return.png) |
| ![Original treasury](evidence/wick-lane/original/treasury.png) | ![Reflected light on the oak door](evidence/wick-lane/treasury.png) |

The [first build](evidence/wick-lane/original/builds.json) had 56 materials with no diffuse response. A timber door stayed the same brightness as the light next to it changed. The new bake lets 50 of 64 materials respond to the street lights. The sky, lantern glass, stall trim and luminous tower pages keep their own color. Recessed doors sit inside the collision walls, so the shop texture bake supplies a narrow reflection from the neighboring glass.

The three overhead lanterns and the two outside the treasury place their light at the center of the case. Seven window lights, one shared source at each stall, the silver switch and the relic bring the total to sixteen. The engine bakes falloff, orientation and occlusion into the mesh colors. The door has extra samples inside the frame to pick up the two pools of warm light. The standard bake stores both door positions. Individual lanterns stay lit during play.

The [shadow baker](../tools/wick_shadows.py) traces nine rays per texel from four patches of cobbles toward their fixtures, using the crates' collision boxes. A soft contact shadow anchors each crate. The resulting CI8 pages replace part of the repeating paving without adding a transparent pass. These shadows are fixed. Moving a crate or lamp in the generator calls for a fresh bake.

At the bakery, the 10th percentile of viewport luma fell from 19 to 8 on a 0–255 scale while the 99th percentile went from 158 to 156. The comparison uses the same camera for both captures, converts RGB to Pillow L and excludes the HUD by measuring rows 27 through 191.

### Isolating one lantern

| Only the south lamp casts light | Both lamps cast light |
| --- | --- |
| ![Left side of the gate in shadow](evidence/wick-lane/treasury-one-light.png) | ![Light on both sides of the gate](evidence/wick-lane/lanterns/treasury.png) |

For this [separate diagnostic ROM](evidence/wick-lane/one-light.json), I changed only `lamp-gate-north` intensity from 7.5 to zero and rebaked. Both lantern cases remain luminous so that the difference shows the light reaching nearby surfaces. The oak, metal trim and cobbles darken on the left. The treasury view changes at 14,296 of 52,800 viewport pixels. The entrance, market, fruit stall, bakery and reverse views stay pixel-identical.

### How the additive blend was checked

The following comparisons use the [earlier street artwork](evidence/wick-lane/additive/builds.json) to isolate changes to the renderer.

| Projection off | Previous blend | Additive light |
| --- | --- | --- |
| ![Bakery cobbles](evidence/wick-lane/pool-bakery-off.png) | ![Orange tint over the cobbles](evidence/wick-lane/pool-bakery-before.png) | ![Warm light on the same stones](evidence/wick-lane/pool-bakery-after.png) |
| ![Market paving](evidence/wick-lane/pool-rose-off.png) | ![Rose window with alpha blending](evidence/wick-lane/pool-rose-before.png) | ![Rose window with additive light](evidence/wick-lane/pool-rose-after.png) |
| ![Paving near the bridge](evidence/wick-lane/pool-bridge-off.png) | ![Bridge lattice with alpha blending](evidence/wick-lane/pool-bridge-before.png) | ![Bridge lattice with additive light](evidence/wick-lane/pool-bridge-after.png) |

The previous blend replaced a fraction of the floor color with the window color. That could darken an already lit stone. The [projector pass](../src/render_projectors.inc) now adds the light to the color in the framebuffer. The black lead between panes already blocks transmission in the filtered texture, so the pass applies the mask once. Guard shadows, shafts and dust retain their own blending.

In the [81-pose Ares comparison](evidence/wick-lane/gel-blend.json), the old blend lowered brightness in 130,172 of 445,411 changed pixel samples. The new blend raised 415,177 samples and lowered **zero** individual color channels. The comparison isolates one gel, excludes dust and shafts, and counts even a single step in a 5-bit channel. The two wall views stayed fully blocked. Disabling the crate draw accounted for all remaining gaps.

To check the sum directly, a diagnostic ROM clears the floor color to black while preserving depth and antialiasing coverage. All three repetitions of each pose agreed. Across 6,842,880 viewport pixels, adding the isolated light to the original surface reproduced every channel exactly. For example, at (202, 110) in the bakery view, the paving is (18, 11, 8) and the [light alone](evidence/wick-lane/pool-bakery-light.png) is (5, 1, 1). The new result is (23, 12, 9). The previous blend gave (16, 8, 6). The report also records the five crate-edge differences in an initial test that reset coverage.

The N64 can wrap a color channel back to black if the sum is too high. Simply switching blend modes with the old gain lowered a channel in 583 samples across ten trial poses. The [new gain](../src/render_projector.h) limits each pool to 12 of 32 blender steps. This leaves room for an underlying color up to 19 out of 31. Check brighter surfaces and overlapping pools separately. This is additive in the console’s stored color values, without a linear-light conversion or a second sample of the paving material.

### Keeping the gel on the floor

These earlier captures isolate the depth fix with the [previous blend](evidence/wick-lane/depth/builds.json).

| Before | After |
| --- | --- |
| ![Most of the bakery lattice is missing](evidence/wick-lane/gel-bakery-before.png) | ![The bakery lattice reaches across the cobbles](evidence/wick-lane/gel-bakery-after.png) |
| ![Broken patches under the bridge](evidence/wick-lane/gel-bridge-before.png) | ![The complete lattice under the bridge](evidence/wick-lane/gel-bridge-after.png) |

The old renderer lifted the gel 9 mm above the paving. At shallow angles the depth buffer could lose that separation, so parts of the pattern vanished as the player moved. The [projector pass](../src/render_projectors.inc) now places the pattern and its shadows directly on the floor. It adjusts only the depth used for the comparison, with a little more separation when crouching. The opaque surfaces keep their original depth. Dust and shafts use the normal camera projection.

The [Ares comparison](evidence/wick-lane/gel-depth.json) isolates one gel at a time in the 512 × 165 gameplay viewport before VI filtering. At each pose, the floor without the gel and the full pattern with depth testing disabled give two reference images. Across 31 clear views, the original draw lost 10,193 of 158,749 measured pixels. The new draw lost zero of 158,870. Removing the 9 mm lift shifts the footprint slightly.

The other 50 poses cover 12 distant views, 36 walking and crouching samples and two views through solid walls. In the first two groups, 100 pixels were hidden across 12 poses. All reappeared when the crate draw was disabled. Both walls still hid the entire pattern, with or without crates.

## What the ROM draws

- **At arm’s length** the [four Blender shop bays](../art/wick_lane/Shops.blend) have 57,376 evaluated triangles in total. The [baker](../art/wick_lane/bake.py) captures each elevation in Cycles and measures the depth of the doors, displays and upper floors. The street keeps the 33 cm step out to the display and varies the upper overhang around the measured 55 cm. Door pulls, glass, carved wood and window light stay in the color. The recessed fronts have real side faces and soffits so the player can look along them.
- **At the market** the [Blender fruit stall](../art/wick_lane/stall/Fruit.blend) starts with 39,064 evaluated triangles. Both instances use the same four meshes and four CI8 pages. A top-down bake supplies the inclined fruit display. The canopy, posts and lanterns keep their own silhouettes.
- **Above the street** the Canal Gallery’s [lock house and crown](gallery-bake.md) sit against the north boundary, hiding their open backs. The sky reuses the Belfry painting. Fixed, two-sided signs turn edge-on as you pass. The bakery’s dust motes are camera-facing billboards. Three projectors cast soft window light at the bakery, in the square and just before the bridge.

The [level](../content/wick_lane.json) uses 68 model instances, 3,430 vertices, 2,086 source triangles, 31 collision boxes and all 64 materials. The 60 unique textures use 147.5 KiB including palettes. Compiled geometry takes 77,060 bytes and the two lighting states take 41,260 bytes. The standalone gameplay ROM is 800 KiB. The shop interiors are painted and the roofs are scenery. The treasury is accessible. There are no guards or streaming transitions.

## Where the frame time went

The [moving replay](evidence/wick-lane/walk.json) sends ordinary movement and turn inputs, checks every corner and returns to the starting pose. It runs one simulation tick per rendered frame with per-tick logging. The measurement includes all 37 complete profiler windows overlapping the walk, including a few idle frames at either end. The switch and relic interaction checks run afterwards, outside that interval.

| Street iteration | Replay fps | Slowest window | Repeated refreshes |
| --- | ---: | ---: | ---: |
| First furnished street, fog begins at 13 m | 54.68 | 36.29 | 207 |
| Same layout, fog begins at 58 m | 57.15 | 43.87 | 105 |
| Batched materials, coarser paving and simpler props and projections | 59.30 | 53.84 | 20 |
| [Original shop pages, simplified canvas and rose projection](evidence/wick-lane/original/walk.json) | 59.83 | 59.77 | 0 |
| [Relit street, four baked shadows and an extra lattice projection](evidence/wick-lane/lanterns/walk.json) | 59.83 | 59.82 | 0 |
| [Same street with corrected projector depth](evidence/wick-lane/depth/walk.json) | 59.80 | 58.83 | 1 |
| [Additive floor projections](evidence/wick-lane/additive/walk.json) | 59.80 | 58.83 | 1 |
| [Softer window light and simplified gate and bridge trim](evidence/wick-lane/walk.json) | 59.83 | 59.82 | 0 |

The [earlier runs](evidence/wick-lane/iterations.json) are historical measurements of separate builds. The fog comparison isolates the effect of moving the fade beyond the walkable street. The remaining rows combine several changes. Nearby fog required updating vertex colors as the camera moved. Once that cost fell, triangle submission down the long lane mattered most.

Splitting every elevation into four rectangles used to put seams across the doorway and the angled reveal. The final layout gives each door one portrait strip and the glass three strips. Each strip is stored sideways for a 64 × 32 CI8 upload. That takes the ground floor from 16 to 10 triangles per bay and preserves a moving edge at the jamb. The [street generator](../tools/wick_lane.py) batches those faces across all thirty bays by material and draws the sky last.

## Measurements in Ares

The NTSC 8 MiB [stationary benchmark](evidence/wick-lane/report.json) runs normal gameplay with audio. Each start has two warm-up windows and six measurement windows. The [build and capture identities](evidence/wick-lane/builds.json) tie the images, standalone ROM and timing runs to the same cooked level.

| Start | Presented frames | fps | Repeats | P95 work |
| --- | ---: | ---: | ---: | ---: |
| Lane entrance | 360 | 59.83 | 0 | 15.95 ms |
| Crossing | 362 | 59.83 | 0 | 14.97 ms |
| Market | 360 | 59.83 | 0 | 6.89 ms |
| Back lane | 363 | 59.83 | 0 | 12.42 ms |
| Southward | 361 | 59.83 | 0 | 12.64 ms |

The five runs peaked at 2,014,168 bytes of sampled heap. The entrance leaves the least room for more work. Seven frames at the entrance and three at the crossing exceeded the CPU budget, so the benchmark reports `within_budget: false` even though every refresh received a frame.

On the loop, the ROM presented 2,223 new frames over 2,223 refreshes. The 95th percentile CPU work was 16.34 ms. **93 frames exceeded 16.67 ms** with a maximum of 19.36 ms. Work excludes display wait. The profiler counted up to 2,499 submitted triangles before clipping, including reverse faces and effects. Use these results for this route and these framings. Additional guards, different camera paths and physical N64 or M64 hardware need separate measurements.

## Reproduce

The saved level builds directly. To regenerate the assets from the [saved bakes](../art/wick_lane/README.md), run the commands below in order. The generator replaces the generated street and its meshes and textures. Duplicate the scene first if you want to keep local design changes. Run one Ares job at a time.

```powershell
python tools/wick_lane.py
python tools/run_tests.py --pattern 'test_w*.py'
python tools/run_tests.py --pattern test_projectors.py
python tools/build.py --level content/wick_lane.json
python tools/wick_walk.py
python tools/benchmark_level.py --level content/wick_lane.json --windows 6
python tools/capture_ares.py --level content/wick_lane.json --headless
```
