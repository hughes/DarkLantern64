# The Belfry

## Choosing a technique for a window

Start with the furthest point the player can reach and the widest angle
they can see. Both studies use fixed, depth-tested geometry. The camera
moves past the scenery, so a nearby roof can hide a distant tower without
turning to face the player.

| View from the room | Technique to try | What to watch for |
| --- | --- | --- |
| A narrow opening seen from one spot | [Flat painting](#how-the-view-works) on the curved skyline | The roof and clock move together. |
| A short walk past one window | [Layered roofs](#how-much-movement-reads-as-distance) with a traced silhouette and a few depth samples | A nearby layer can make the city look miniature. A distant one barely shifts. |
| A long wall with several openings | [Individual buildings](canal-gallery.md) with shared facade textures | Roof edges can end naturally and side walls become visible. Repeating a single gable is easy to spot. |
| A landmark seen from both sides | [Blender impostors](gallery-bake.md) with depth sampled from the model | Give the silhouette and projecting bays geometry. Bake the masonry, tracery and light. |

Use **The Belfry** to isolate the effect of changing depth in one room.
Use **[Canal Gallery](canal-gallery.md#play-and-reproduce)** to compare
the roof strip, building kit and Blender bake from the same two windows.
The rooms have different walking distances, so compare the pixel shifts
within each room.

The images and measurements below and in the gallery guides document
the successive experiments. A [separate check of both finished bundles](evidence/window-bundles.json)
used the same source snapshot for both builds. Each booted into its
default scene in 8 MiB Ares and ran stationary for six measured windows
with no repeated refreshes. These runs cover the two starting views only.

## Looking below the sill

Walk up to the desk and look down. Beyond the book you can see the lit
arcade across the canal. Jump onto the desk to see the landing and boat
directly below the window.

![Matched ROM views before and after extending the city below the sill.](images/window-sill.png)

The first experiment stretched a single dark row of pixels below the
houses. Jumping onto the desk exposed the bottom of those polygons.
The closest gable also stood only 5.8 metres from the starting camera.
Walking two metres toward it increased its apparent size by over half.
At the revised distance of 21 metres, the same walk increases it by
about 11%. The two versions keep the same field of view.

## How much movement reads as distance?

Watch the gap between the left gable and the clock while strafing right.
Both current levels have the same canal. Only the upper roofs change.

![Matched Ares captures after moving right. The flat view is on the left, the layered view on the right.](images/window-study.png)

These are leftward shifts in a 320-pixel ROM capture after a 1.2 m
strafe from the starting position. Measurements use a 15 × 15 pixel
patch of each landmark at the same screen height.

| Treatment | Left gable | Clock | Relative motion |
| --- | ---: | ---: | ---: |
| Original layered roofs | 31 px | 11 px | 20 px |
| Revised flat painting | 4 px | 4 px | 0 px |
| Revised layered roofs | 9 px | 4 px | 5 px |

## Play

From the repository root, with the usual [build dependencies](bootstrap.md),
run these commands in order. The generator writes the two resident scenes,
their shared assets and a separate bundle. It replaces previous generated
copies, so duplicate a scene before making your own edits.

```powershell
python tools/window_study.py
python tools/build.py --bundle content/window_study.json --start-level window-depth --hybrid --run
```

Use C-Left/Right (A/D) to strafe and Z to crouch. Hold Z and press Start
(Z + Tab) to open the level selector. Choose **Flat painting** or **Layered
roofs** with up/down. Use left/right to choose **At the sill** for a
downward view, then press A (E). R restarts at that position. The standard HUD
mentions a gate and relic. This room has no objective or guards.

## How the view works

[The cooker](../tools/window_study.py) projects both layers from the
standing spawn, with the same 164-pixel focal length as the game.
The [skyline](../art/window_study/belfry.png) and
[gables](../art/window_study/gables.png) were generated for this
experiment with ImageGen. The foreground is transparent only at
authoring time. The cooker fits the upper outline of the roofs and
assigns a hand-authored depth profile ranging from 21 to 29 metres
from the camera along the forward axis. The clock tower and moon sit on
a faceted panorama with a 52 m radius. Curving the panorama keeps its
corners inside the 64 m far plane as the player turns. The ends fold
back to cover side views, and a star field closes the top.

The [quay](../tools/window_quay.py) uses 480 triangles and ten opaque
texture pages in both scenes. Its awning overlaps the lower edge of
the roofs. The water surface is 7.65 m below the room floor. The boats,
lamps and landing give the eye familiar objects at different distances.
The reflections are painted into the water tiles. Their repetition is
most visible when looking almost straight down.

For the control, the cooker composites the roofs onto the distant panorama.
The two treatments share [room geometry](../tools/window_room.py),
lighting, collision, camera positions and display settings. They differ
slightly at rest because each treatment is filtered and quantized separately.
One-texel gutters on the distant 64 × 32 CI8 tiles keep the RDP from
sampling the opposite edge of the image at page boundaries.

The ROM draws ordinary opaque, depth-tested Tiny3D triangles. This is a
limited-view adaptation of [Needle's capture technique](https://github.com/needle-tools/image-3d/blob/main/docs/format.md).
It needs no per-pixel depth search. The exterior has baked colors and
no physical interaction, dynamic lighting or traversable streets.

## Reproduce the comparison

Run each Ares job after the previous one finishes. The movie command needs
FFmpeg with libx264 and the Windows Segoe UI and Consolas fonts.

```powershell
python tools/run_tests.py --pattern test_window_study.py
python tools/capture_ares.py --level content/window_flat.json --headless
python tools/capture_ares.py --level content/window_depth.json --headless
python tools/window_motion.py
python tools/window_motion.py --movie
python tools/benchmark_level.py --level content/window_flat.json --preset default --windows 6
python tools/benchmark_level.py --level content/window_depth.json --preset default --windows 6
```

The movie uses 31 matched positions from −1.2 to +1.2 metres in steps
of 8 cm. The capture tool accepts eight views per ROM, so the sweep uses
additional temporary scene copies that differ only in camera lists.
The authoring cameras include a separate close view at the sill looking
16° down. The additional diagnostic positions for the before/after
comparison are in the [evidence file](evidence/window-study.json)
under `sill_comparison`. Use the same position, yaw and pitch values
in a temporary scene's `views` array to check those poses.
The comparison crops the 320 × 165 play viewport from the diagnostic
framebuffers, enlarges pixels 2× and plays the samples in both directions.
The playback rate is for inspection. Timing comes from separate gameplay
runs at 512 × 240 with hardware AA, after two warm-up windows.
Find the comparison at `build/window-study/Belfry.mp4`. Keep Python test
runs separate from the sweep, since the temporary camera files change
the project's input inventory.

## What it costs

| Measure | Flat painting | Layered roofs |
| --- | ---: | ---: |
| Exterior triangles | 651 | 810 |
| Exterior CI8 tiles | 31 | 36 |
| Exterior indices and palettes | 77.5 KiB | 90 KiB |
| Exterior sprite assets including headers | 83,576 B | 97,056 B |
| Total room and exterior triangles | 1,683 | 1,842 |
| Submitted at spawn, before clipping | 1,401 | 1,560 |
| Sampled peak heap | 1,774,752 B | 1,833,840 B |
| Mean CPU work per frame | 2.70 ms | 2.98 ms |
| 95th percentile CPU work | 3.00 ms | 4.60 ms |
| Frames presented / repeated refreshes | 360 / 0 | 360 / 0 |

The [Ares evidence](evidence/window-study.json) covers a single stationary
run per scene and a separate boot of the playable bundle. The 59,088-byte
heap difference includes geometry and renderer allocations. The texture
payload alone increased by 12,800 bytes. Compared with the **original**
layered build, the revised layered build uses 170,504 more bytes of peak
heap and 529 more exterior triangles. CPU work excludes display waits
and does not measure GPU completion. Both scenes
ran in an otherwise quiet room with no guard or streaming workload.
An occupied mission and original N64 or M64 hardware remain untested.

For a window players can approach, build the space visible below the
horizon first. Reserve separate roof geometry for a view where two
recognizable landmarks overlap as the player moves. A high slit at the
end of a corridor can often use the panorama alone.
