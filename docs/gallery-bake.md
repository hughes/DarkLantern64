# From Blender to the Canal Gallery

The first option in [the gallery](canal-gallery.md) is **01 Blender impostors**.
Strafe with **D** from the candle to the book. Watch the pennant pass the
clock tower, then approach the sill to see the stone water gate below.
Hold **Z** and press **Tab**. Up and down choose a version, left and
right choose a start, and **E** loads it. The old houses are option 02.
The continuous roof strip is option 03.

![Original houses above, Blender impostors below, at matching sills](images/painted-compare.png)

## How the buildings work

[Herbst’s thread](https://x.com/hybridherbst/status/2134813324306944376)
describes fitting boxes to complex geometry, capturing material and depth
from six directions and tracing through those depths in a shader.
[Needle's overview](https://cloud.needle.tools/articles/image-3d-previews)
explains the interactive preview. The gallery moves the depth reconstruction
offline. The N64 draws static textured triangles. They stay fixed in the
world as you walk. There is no camera-facing rotation, runtime ray march
or dynamic relighting of the buildings.

![The three buildings in the Blender source](images/canal-source.png)

1. [Canal.blend](../art/window_study/Canal.blend) has six hand-grouped
   parts. The two halves of the lock house have separate bounds so
   the wide eaves and narrow wall can each use their full texture width.
   The guildhall and the oriel house each have a lower wing. The evaluated
   meshes total 454,596 triangles, including the bevels. The
   [concept plates](../art/window_study/concepts.md) guided the designs.
   All new building images come from Blender. The original sky, canal,
   quay and gallery stay in the scene.
2. [The baker](../art/window_study/bake.py) fits a box around each evaluated
   object. It renders all 36 orthographic faces with Cycles and casts a
   matching ray through each pixel. Each PNG has a corresponding zlib
   compressed little-endian unsigned 16-bit depth plane. Zero means a
   miss. Values 1 to 65,535 span the box from the near face to the far
   face. [The manifest](../art/window_study/baked/boxes.json) records
   dimensions, bounds, scale and file hashes.
3. [The converter](../tools/window_impostors.py) samples the front depths
   along selected rows through eaves, dormers, bays and masonry. It
   simplifies the depth profiles with a 12 cm tolerance, joins adjacent
   rows and uses side captures to find the rear edges. The two lock house
   sections have distinct left and right textures. Each far section reuses
   its inward side for both ends. Fourteen of the 36 captures contribute
   to the final scene. Depth planes stay on the authoring machine.
4. Opaque geometry defines the silhouettes. The color images get filled
   margins and overlapping rows for filtering. The rose window and the
   lower lock house each get a 62 × 90 front spread over three 64 × 32
   CI8 pages. The four distant side images share one page.

The result is tuned for these two windows. The back and underside are
open, small details such as the flag are thin, and the colored light is
fixed. Large changes to the silhouettes or the positions in Blender may
require new row heights or bounds in `window_impostors.add`. A view from
a boat would need its own inspection of the lower edges and side walls.

## What survives at game resolution

![The new version from both gallery positions and both sills](images/painted-both.png)

The two walkway views are seven metres apart. The lock house rose window
moves 95 pixels left, the moon 23. That gives 72 pixels of relative motion
across the two views, compared with 69 for the original houses. These
measurements come from matching 20 × 20 patches along the same rows of
the raw 320 × 240 Ares diagnostic frames. The pictures crop the HUD
and double each pixel.

| Measurement | Individual houses | Blender impostors |
| --- | ---: | ---: |
| Standalone gameplay ROM | 704 KiB | 768 KiB |
| Building triangles | 145 | 869 |
| Building texture pages | 3 | 19 |
| Building texture bytes including palettes | 7.5 KiB | 47.5 KiB |
| Total scene triangles | 2,296 | 3,020 |
| Compiled scene geometry | 60,496 B | 75,340 B |
| Total decoded scene textures | 96 KiB | 136 KiB |
| Sampled peak heap | 1,941,304 B | 2,180,352 B |
| Texture uploads per frame, west / east | 38 / 39 | 53 / 54 |
| Mean CPU work in ms, west / east | 2.97 / 2.90 | 4.14 / 4.03 |
| 95th percentile CPU work in ms, west / east | 3.40 / 3.39 | 6.28 / 5.98 |

The [measurements and source hashes](evidence/gallery-bake.json) include
eight diagnostic views per treatment, separate 512 × 240 gameplay
runs at both windows and a boot of the actual three-level bundle.
Each stationary Ares NTSC 8 MiB run recorded 360 frames after warmup,
with no repeated refreshes. CPU work excludes display wait. Performance
while walking, in a full mission and on hardware remains unmeasured.

## Budgeting a larger waterfront

[Wick Lane](wick-lane.md) takes this technique down to street level. Walk
past thirty shopfronts, cross the market and return under a timber bridge.
The study includes a measured 67.7 m loop and five stationary Ares views.

Replacing the three simple houses added **64 KiB** to the standalone
gameplay ROM at either start. The bundle with all three treatments is
**928 KiB**. These are whole file sizes, including packaging and alignment.
The 64 KiB difference applies to this particular swap. Measure another
group by building the same scene with and without it. The project's
[initial ROM target](thief-bafford-runtime-plan.md#rom-storage-is-a-different-budget)
is 64 MiB for the whole game, including audio and code.

Both windows look at the same buildings. Adding another sightline
through the wall reuses the existing textures and meshes as long as
the new angle stays within the baked coverage. Budget extra art for
newly exposed surfaces. The Blender file and the original color and
depth captures stay out of the ROM.

At runtime the building textures cost **40 KiB more** after decoding,
and the renderer uploads 15 more textures per frame at each window.
The new scene uses **64 of 64 materials**. Reuse the same wings and
their texture pages for a longer street. Reserve unique pages for the
landmarks that move across the skyline as the player walks.

## Rebuild

The saved captures suffice for cooking. From the repository root
run the following commands.

```powershell
python tools/window_gallery.py
python tools/run_tests.py --pattern 'test_window*.py'
python tools/build.py --bundle content/canal_gallery.json --start-level gallery-painted --hybrid --run
```

To change the art, edit and save the six tagged objects in Blender
(5.3.1 for this bake), then run the baker before cooking again.

```powershell
$blender = 'C:/Program Files (x86)/Steam/steamapps/common/Blender/blender.exe'
& $blender --background art/window_study/Canal.blend --python-exit-code 1 --python art/window_study/bake.py
```

The optional command below regenerates the model from
[model.py](../art/window_study/model.py), [banks.py](../art/window_study/banks.py)
and [lock.py](../art/window_study/lock.py). It **overwrites Canal.blend**
including hand edits. Run the baker after regenerating the source.

```powershell
& $blender --background --factory-startup --python-exit-code 1 --python art/window_study/model.py
```

For repeat captures and timings, close the interactive ROM and use the
[serial Ares commands](canal-gallery.md#play-and-reproduce).
