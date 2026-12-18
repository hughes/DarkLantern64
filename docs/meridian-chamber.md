# Meridian Chamber

This standalone Tiny3D scene brings the [Blender reference](../art/README.md)
into a walkable room. Watch the guard from the south porch. His lamp swings
with his right hand as he makes an eight-point circuit around the armillary.
You can hide behind the plinth or draw him away with a noise.

| The watchman | The rose window |
| --- | --- |
| ![The watchman and his lantern](images/meridian-watch.png) | ![Mica above the armillary](images/meridian-rays.png) |

## Play and capture

Run from the repository root with the [project toolchain](bootstrap.md).

```powershell
python tools/build.py --meridian
python tools/meridian_tour.py --nocturne
python tools/meridian_tour.py
python tools/capture_ares.py --meridian --headless --motion
python tools/profile_meridian.py
```

Load `build/DarkLantern64-meridian-dust-t3d.z64` with 8 MiB of memory.
Use C to move, the stick or D-pad to look, Z to crouch, A to take loot,
B to make a noise, R to restart and Start for the profiling overlay.
Tap L to toggle dust independently of the shafts and halos. Hold L for
the [chamber lights](#chamber-lights). The alert bar
shows the watchman's awareness. The east gallery jewel
is worth 125, the west desk goblet 50 and the gate purse 25. The room
stays open after all three pickups. The gate is scenery. The default
game bundle and its jump controls are unchanged. Use the dedicated ROM
for the lantern, dust and stealth lighting.

## Chamber lights

![The guard crosses the chamber after all twelve fixtures go out](images/meridian-nocturne.png)

The twelve warm lights start at full power. Hold L and tap the buttons
below. The desk candles start selected. Your position and the watchman's
line of sight still matter when adjusting the lights.

| With L held | Action |
| --- | --- |
| C-left or C-right | Select the previous or next fixture |
| D-pad left | Cycle the selected fixture through off, 25%, 50%, 75% and 100% |
| D-pad right | Cycle the west pier lantern and the votives at its foot |
| C-down | Cycle all twelve fixtures together, starting at off if levels differ |
| D-pad up | Compare the CI8 palettes with the original baked textures |
| D-pad down | Restore full power, CI8 relighting and the desk selection |

### Nocturne

`python tools/meridian_tour.py --nocturne` records a silent 34-second
movie from the Tiny3D ROM in Ares. Open
`build/lantern-study/meridian/nocturne/Nocturne.mp4`. Add `--stride 12`
to capture an 85-frame storyboard in a separate folder.

The entrance sconces go dark first. The camera follows the stair lamp,
the two aisles and the gate before the armillary goes out in front of
the watchman. For 6.1 seconds the rose window, moonbeams and his moving
lantern carry the scene. The solar core rekindles first.

The game advances at 60 Hz with a stationary player at the entrance.
Each image records two ticks of patrol motion after the opening frame.
The 1,020 frames in `tour.json` include the camera, lamp levels, guard
pose, palette activity and individual PNG hashes. The exporter checks
the ROM's lamp settings and the simulation tick on every frame. The
30 fps movie uses offline readback and cannot establish hardware speed.

### How the lighting works

The [two-lamp study](lantern-lab.md) established the CI8 approach.
Blender records the light reaching each texel from the twelve fixture
groups separately, including indirect paths. The residual contains the
blue skylight and stained glass. The 44 architectural tiles include
35 landscape and nine portrait textures of 2,048 texels each. The
separate loot atlas retains its highlight.

The build anchors the sum of contributions to each original RGB555
color. It uses spare palette entries to separate texels that match at
full power but respond differently to individual lamps. This preserves
the original look at full power. Intermediate levels approximate the
relative linear contributions without repeating Blender's display transform.

The indices stay fixed. For mixed settings the ROM accumulates changes
in light energy using integer arithmetic before converting back to RGB555.
The fully lit and fully extinguished palettes are precomputed. The renderer
keeps a separate copy per framebuffer until the RDP has finished reading it.
Eight shafts reuse one shaded carving, with its warm contribution controlled
by the lamp in the corresponding bay. The moonlit carving has its own bake.

Static geometry and loot use 2,260 changing vertex corners. Each depends on
at most two local lights, so the build can tabulate their power combinations
using the game's direct lighting calculation. The armillary, lantern glass,
twelve candle tips and halos follow their assigned fixtures. The watchman's
lantern moves independently.

Gameplay uses the twelve point lights and collision checks for visibility
in both texture modes. A lamp can stand in for several nearby sconces and
votives in the Blender scene. The desk proxy sits about 12 cm from the
Cycles source. Bounced light affects artwork only.

### Verification

The [Nocturne measurements](evidence/meridian-nocturne.json) identify
the ROMs, light data and movie. With every lamp on, 36 sampled views of
the original tour matched the previous PNGs byte for byte. With every
lamp off, 61,907 of 90,112 architectural texels change. The host build
of the ROM evaluator matched direct calculation for 1,171,456 palette
entries across the 97 sequential cue states and seven further settings.

The playable ROM booted in 8 MiB Ares. At the entrance with all lamps on,
896 frames over 22.35 seconds averaged 40.09 presentations per second
after two warmup windows. The heaviest palette update during the separate
offline tour took 19.42 ms of emulated time, including framebuffer palette
copies. Repeated switches during play, physical controller input and
original N64 hardware remain unverified. The focused run passed 100 Python
tests and 27 portable C checks. The full acceptance suite was not rerun.
The earlier fixture failure and unavailable checks are listed below.

## Western archive

![The original wall and floor bake on the left and CI8 relighting on the right, with both lamps off](images/meridian-archive.png)

Look behind the candles and at the foot of the pier. The original textures
keep two pools of amber light after both fixtures go dark. The CI8 palettes
remove those pools while preserving the blue light from the rose window.

```powershell
python tools/build.py --meridian --start-preset archive
python tools/archive_compare.py
python tools/run_tests.py --pattern 'test_archive*.py'
```

Load `build/DarkLantern64-meridian-preset-archive-dust-t3d.z64` with 8 MiB.
The guard can catch you here. R returns to the same start with full power.
The original L and D-pad controls still work from the default selection.

The comparison command runs a dedicated capture ROM in Ares. It writes
`index.html`, twelve still pairs and a silent ten-second `Archive.mp4`
to `build/lantern-study/meridian/archive/`. Use `--stills` for just the
diagnostic views. The HTML file embeds the full 320 × 240 frames.
The movie plays 120 pairs at 12 fps. Each pair uses the same camera,
clock, guard position, physical lights and prop colors. The only change
inside the viewport is which wall and floor palettes the RDP reads.
The guard stays at his starting position during this comparison.

### Historical archive verification before chamber-wide lighting

The [archive measurements](evidence/meridian-archive.json) cover 132 pairs.
All 27 full-power pairs matched pixel for pixel across the 320 × 165
viewport. The original archive camera also matched the previous capture
ROM. At the desk, switching both lamps off changed 29,782 pixels between
display modes. Player exposure fell from 1.000 to 0.618 at that location
and agreed between modes in every pair.

Both interactive builds booted in Ares with 8 MiB. The guard caught
the stationary archive player after 20.28 seconds. The entrance run
recorded 866 frames in 22.30 seconds after two warmup windows with both
lights on. These runs leave frame pacing during repeated lamp changes,
physical controls and original hardware unverified.

## The original cutscene

`tools/meridian_tour.py` records a silent 28.5-second tour at 30 fps.
It needs the N64 build tools, Ares, Pillow and FFmpeg with libx264 on
the path. The full run writes `build/lantern-study/meridian/tour/Meridian.mp4`,
the 855 source PNGs and a `tour.json` manifest with the camera path,
guard positions, lamp poses, timestamps and file hashes. Use `--stride 12`
or `--stride 24` for a sparse storyboard in a separate directory.

The camera travels down the nave, passes the goblet and looks down from
the gallery. It follows the approaching watchman before circling the
armillary, looking back to the lunar clock and cutting to the garnet
and the rose window. The player stays at the entrance. Two game ticks
separate consecutive frames. Only the renderer receives the camera pose,
so the camera cannot attract the guard. Each frame preserves all RGB555
values in the 320 × 165 viewport. The encoder enlarges the pixels fourfold,
adds black bars and fades at the ends, then compresses to H.264 at 1280 × 720.
Export time and playback rate say nothing about hardware frame rate.

The capture report at `build/scenes/meridian/captures-meridian.json`
locates eight raw 320 × 240 framebuffers. The first two hold the pose
and clock fixed at two seconds. The third advances to four seconds.
The optional motion sequence adds 72 samples at 12 Hz from that camera.
The still controls hold the guard in place for comparison. Capture waits
for readback and is unsuitable for timing.

## Art and runtime

The room contains 66 model instances, 4,994 vertices, 3,970 triangles,
59 collision boxes and 13 fixed lights. It uses all 64 material slots. The
45 CI8 textures include wall relief, stained glass, stonework, the
compass floor and the existing loot atlas. The guard retains his painted
CI4 atlas. Sprites occupy 122,512 bytes
in the packaged scene. Each tile fits the RDP's lower 2 KiB of texture
memory with room for its palette above. The transport data is linked into
the standalone Meridian ROM separately from the sprite package.

The watchman's right-hand socket selects the glove bone in the skinned pose.
The game updates the lamp once per tick even when the guard is off camera.
It affects player exposure through the same line-of-sight checks as fixed
lights. The renderer adds warm bounce to the guard, draws the cage, halo
and contact shadow and shades the affected CI8 floor tiles on an 8 × 8 grid.
The pool uses a circular approximation of the armillary foot for shadowing.
It does not cast general moving shadows or relight the walls or ceiling.
The generated geometry counts exclude these runtime effects.

The renderer draws 16 feathered strips from the eight openings in the
Blender light screen. It projects 64 deterministic world-space grains
through the same openings. Sixteen can develop brief cross-shaped glints.
Opaque depth hides the effect behind props and architecture. Transparent
vertices use the same fenced frame slots as the room. The effect has no
per-frame allocation or particle history. It can be sampled at any time.

To rebake surfaces, use Blender 5.3 with Cycles. This rewrites the source
PNGs in `content/meridian/`. The scene exporter then regenerates the
bounded OBJ meshes and level JSON. The Blender master stays untouched.

```powershell
$blender = python -c "from tools.blender_assets import find_blender; print(find_blender())"
& $blender --background --factory-startup art/meridian-chamber.blend --python-exit-code 1 --python tools/blender/chamber/receivers.py
& $blender --background --factory-startup art/meridian-chamber.blend --python-exit-code 1 --python tools/blender/chamber/archive_bake.py
python tools/meridian_scene.py
python tools/run_tests.py --pattern 'test_meridian*.py'
python tools/run_tests.py --pattern 'test_archive*.py'
python -c "from tools.build import run_portable_tests; run_portable_tests()"
```

The portable game test walks from spawn up all 20 steps, takes the jewel,
descends for the goblet, and climbs the north steps for the purse. It checks
one-time collection, hidden models, the 200 total and restart without a chase.
Separate checks exercise patrol, visibility on both sides of the plinth,
noise, investigation, detection, chase, capture and restart. The C effect
test checks continuity over a 256-second wrap and independently projects
lit grains back onto the eight openings.

## Ares diagnostics before archive relighting

The [local evidence](evidence/meridian.json) records the scene and ROM
identities. The 8 MiB interactive ROM was tested at the entrance with
the watchman on patrol, dust enabled and no controller input. Guest audio
callbacks ran with host video and sound disabled. The 22 complete windows
after two startup windows contained 837 frames over 22.35 seconds. Ares
presented 37.45 frames per second on average. Four frames exceeded the
33⅓ ms target. The 95th percentile was 31.88 ms and the maximum was
34.38 ms including waits. The worst gap was two VI scans.

The chamber uses the existing collision query cache and shares one
camera matrix among static meshes with identical transforms and packing.
Loot outside highlight range restores its original color once per frame
slot. The HUD replays fixed glyphs from command blocks.

The separate Rays diagnostic resets the patrol for each dust mode and
uses a render-only camera. Each phase has 60 warmup and 120 measured
frames. Compare the two runs as successive intervals with independent
wall clocks.

| Rays view | Mean elapsed | 95th percentile | Maximum | Frames over 33⅓ ms |
| --- | ---: | ---: | ---: | ---: |
| Dust off | 22.79 ms | 25.90 ms | 26.62 ms | 0 / 120 |
| Dust on | 23.42 ms | 25.98 ms | 26.25 ms | 0 / 120 |

These measurements leave moving-player performance, longer
runs and original N64 hardware unverified.

All 129 focused Python tests and the portable C checks passed. The
first version of the lantern hit an RSP queue timeout on the second
frame. Each rotating vertex buffer now has a 16-byte-aligned stride.
The completed movie and all 855 source frames matched before and after
the performance optimizations. The wider acceptance suite was not rerun for
this change. The earlier portable run still has the declared Sponza
collision fixture failure for `sponza-collision-parapet-north` and
the two skips for Windows symlink privilege and unavailable local
`DL_THIEF_GOLD` data.
