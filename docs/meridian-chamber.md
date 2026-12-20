# Meridian Chamber

This standalone Tiny3D scene brings the [Blender reference](../art/README.md)
into a walkable room. Watch the guard from the south porch. His lamp swings
with his right hand as he makes an eight-point circuit around the armillary.
You can hide behind the plinth or draw him away with a noise.

| The watchman | The rose window |
| --- | --- |
| ![The watchman and his lantern](images/meridian-watchman.png) | ![Mica above the armillary](images/meridian-rays.png) |

## Play and capture

Run from the repository root with the [project toolchain](bootstrap.md).
Meridian uses the [hybrid renderer](meridian-hybrid.md) by default.
The editor's **Play Level** and ROM build actions for `content/meridian.json`
also select this dedicated chamber build. Native Play remains a host preview.
For the standard Tiny3D comparison, run `python tools/build.py --meridian --no-hybrid`.

```powershell
python tools/build.py --meridian
python tools/build.py --meridian --start-preset threshold
python tools/meridian_tour.py --vigil
python tools/meridian_tour.py --brass
python tools/profile_meridian.py --brass
python tools/meridian_tour.py --afterglow
python tools/profile_meridian.py --bloom
python tools/meridian_tour.py --procession
python tools/meridian_tour.py --procession --resident --stride 12
python tools/meridian_tour.py --trials
python tools/profile_meridian.py --lamps
python tools/meridian_shadow_study.py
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
stays open after all three pickups. Stand facing the great doors beneath
the rose and press A to enter the vestibule. The default
game bundle and its jump controls are unchanged. Use the dedicated ROM
for the lantern, dust and stealth lighting.

Meridian uses standard RDP edge antialiasing on opaque geometry and the
VI antialiasing filter at 320×240. The lantern cage is the last opaque
draw. Shadows, dust and glow use the existing transparent pass. Check
silhouettes in the emulator window or on a console. The tour records the
framebuffer before VI filtering.

**The watchman now catches colored light from the rose and casts soft
blue-violet shadows across the floor.** The standard ROM and gameplay
timing sweeps use this treatment with Midnight. No controller chord is
needed. The [earlier Midnight measurements](meridian-research.md#midnight-with-all-effects)
predate this change.

Build the [moonlight experiment](meridian-moonlight.md) with
`python tools/build.py --meridian --moonlab`. In this ROM, hold Z and
tap R to cycle six treatments starting from Soft. The normal chamber
omits the comparison controls and the 176 KiB baked walk atlas.
The offline shadow study command above generates
`build/meridian-shadow/review.html` with the original one-heading experiment.

## Moonlit patrol

Run `python tools/meridian_tour.py --patrol` for an 18-second continuous
tracking shot. The camera glides past the armillary as the watchman leaves
the beam and rounds the corner. Use `--patrol fixed` for a 12-second
locked view across the aisle. Both take the same route at 56.25 steps
per minute, with the room lamps out and the hand lantern burning.

Run `python tools/meridian_tour.py --patrol listen` to capture the
[listening take](evidence/meridian-listen.json). The watchman brakes into
a left heel strike at 4.4 seconds. At six seconds the camera cuts from
his face to his shoulder as he raises the lantern. He leans into the dark,
checks the aisle again and resumes walking at 10.8 seconds. This cue belongs
to the capture ROM. Ordinary gameplay keeps its usual patrol and hearing
logic. The silent 14.4-second movie is
`build/lantern-study/meridian/patrol-listen-midnight/Patrol-listen.mp4`.

For the version with footsteps, the distant clatter and the lantern bail,
run `python tools/meridian_foley.py` after capturing the listening take.
This optional step uses NumPy, SciPy and FFmpeg. It writes a stereo WAV
and `build/listen/Meridian-Listening.mp4` while preserving the captured
video stream. The [capture record](evidence/meridian-listen.json) identifies
the source files used on the development branch before integration into main.

| Hearing the sound | Looking into the aisle |
| --- | --- |
| ![Watchman turning to listen](images/meridian-listen-front.png) | ![Raised lantern seen over his shoulder](images/meridian-listen-shoulder.png) |

The two continuous takes are `patrol-tracking-midnight/Patrol-tracking.mp4` and
`patrol-fixed-midnight/Patrol-fixed.mp4` under `build/lantern-study/meridian/`.
Each uses the same 30 fps offline readback as Vigil. Add `--stride 12`
to either command to check framing before a full capture.

## Vigil

Run `python tools/meridian_tour.py --vigil` for a 30-second silent tour
using the gameplay lighting. The output is
`build/lantern-study/meridian/vigil-midnight/Vigil.mp4`. The camera follows
the western patrol through the beam, pulls back as lamps illuminate the
nave, circles the armillary and visits the archive and gallery. The room
goes dark at the rose, then relights before the gate opens. The 11 shots
share one continuous 60 Hz simulation clock. The capture advances two
ticks per frame and prewarms detail pages at cuts. Playback is fixed
at 30 fps and cannot establish real-time performance.

Use `--stride 12` for a 75-frame storyboard. [Vigil's camera track](../tools/meridian_vigil.py)
and the [other tours](../tools/meridian_cameras.py) load their cues once
from a checksummed DFS file after the memory check. The established
comparison tours retain their original lighting settings. See the
[capture and boot records](evidence/meridian-vigil.json).

## Shadow palettes

**Midnight is the gameplay default.** Hold L and press C-down once
from full power. All twelve fixed lights go out, leaving the rose,
the watchman's lantern and the reflections on the brass. Hold L and
tap C-down four more times to bring the fixtures back in quarter steps.
L + D-pad down restores full power immediately.

**Eclipse is reserved for cutscenes.** It gives the moonbeams more
contrast at the cost of detail on stairs and around the archive.
Midnight keeps those silhouettes easier to follow. The palette affects
rendering only. The guard still senses the player through the ordinary
lighting, occlusion and hearing calculations.

![Original, Midnight and Eclipse with the guard under the rose and beside the armillary](images/meridian-eclipse.png)

Generate the three sets of matching frames from the repository root,
then open the [local comparison](meridian-palettes.html). Use the arrow
keys to browse and 1, 2 or 3 to select a palette. All three views include
bloom and polished brass.

```powershell
python tools/meridian_tour.py --afterglow --stride 12
python tools/meridian_tour.py --afterglow --stride 12 --palette midnight
python tools/meridian_tour.py --afterglow --stride 12 --palette eclipse
```

Omit `--stride 12` to make a movie. The exporter also accepts these
palettes with `--nocturne` and `--trials`. It uses the original shadow
response unless a palette is requested. Each named treatment has its
own build and output directory, such as
`build/lantern-study/meridian/afterglow-eclipse/`.

The brightest fixed lamp determines how far the shadows deepen.
A single lamp at full power keeps the original colors. The last four
steps down progressively tint the low end of the CI8 palette and the
static trim. The bright end of the palette, direct light from the hand
lantern, moonbeams and specular map keep their original settings.
Each update starts from the transport result or baked vertex colors.
The grade travels with the palette cache key, including when a distant
light changes while a pier's own lamp stays off.

See the [capture and timing results](evidence/meridian-palettes.json)
and [research assessment for issue #7](meridian-research.md).

## Polished armillary

[Compare the two finishes](../build/lantern-study/meridian/brass/Comparison.mp4)
or [watch the orbit](../build/lantern-study/meridian/brass/Armillary.mp4).
Hold **L** and tap **Start** to switch between the original and polished
rings in the playable ROM. The polished finish starts enabled. Bloom
stays on both sides of the comparison and has its own **L + A** control.

![The original armillary on the left and the polished brass on the right](images/meridian-brass.png)

Watch the gold highlight travel across the tilted ring as the camera
rises. On the reverse pass the sun goes out from 7.2 to 8.4 seconds.
The broad blue reflection on the outer ring comes from the rose window.
The final pass brings back the amber glints in four steps.

The renderer approximates the room with a 32 × 32 RGBA16 reflection map.
The reflected view direction toward the rose selects a column. Each row
describes a point across a gold, brass or bronze bevel. The renderer
updates texture coordinates for 264 ring vertices as the eye moves.
Transparent texels preserve the other objects in the same material
batches. The rings use their existing triangles and depth tests.

Nine maps occupy 18 KiB. The visible instrument uses one 2 KiB map
at a time. The sun selects one of four lit states. With the sun out,
the average level of the eleven remaining lamps selects one of five
twilight states. This models the two dominant light colors without
capturing a live image of the chamber.

The [Ares records](evidence/meridian-brass.json) cover 312 pairs of
320 × 165 frames. Each pair shares a simulation instant, bloom settings,
lamp levels and texture pages. Every pair changed inside the projected
armillary bounds, with no changed pixels outside. The silent movies
play at 30 fps. The separate timing run omits framebuffer readback.

The `--brass` profile repeats a 2.3 m camera arc with bloom and dust
enabled. Each phase has 60 warmup frames and 120 measured frames.
The 0.17 ms difference in mean elapsed time includes waits and normal
variation between runs. These are short Ares measurements with host
output disabled. Physical hardware and sustained play remain unverified.

| Orbit | Presentations/s | Mean elapsed | 95th percentile | Over 33⅓ ms |
| --- | ---: | ---: | ---: | ---: |
| Original | 34.06 | 29.30 ms | 32.49 ms | 4 / 120 |
| Polished | 34.02 | 29.47 ms | 32.36 ms | 3 / 120 |

The playable ROM booted with 8 MiB and showed the Expansion Pak warning
with 4 MiB. Its startup image uses 3,066,840 bytes. The unattended
entrance view averaged 30.29 presentations per second over 680 frames.
All 136 focused Python tests and 27 portable C programs passed. Physical
controller input and the full acceptance suite were outside this run.
The earlier Sponza failure and missing local checks are recorded below.

## Afterglow

[Watch the comparison](../build/lantern-study/meridian/afterglow/Comparison.mp4)
or [play the illuminated tour](../build/lantern-study/meridian/afterglow/Afterglow.mp4).
The [interactive viewer](meridian-review.html) uses the original paired PNGs.
Run `python tools/meridian_tour.py --afterglow` to generate the movies and
both frame directories. Open the viewer locally, pause, then drag across
the image to compare the same instant. The thumbnails jump to each shot.

![The original solar core at left and the same frame with bloom at right](images/meridian-afterglow.png)

The 24-second tour starts with the solar core, catches the watchman's
swinging lamp, then visits the archive. Watch the eastern lip of the cup
as the view swings past it. All twelve warm fixtures go out. The camera
follows the light shafts to the rose before the armillary and candles
rekindle. The guard stays on his usual patrol throughout.

### Light controls

All five effects start enabled in the playable ROM. Hold L and press A
for the original look. Press L + A again to restore all five. With L
held, Z selects an effect and R toggles the selected effect. The status
appears below the viewport. These controls leave the physical lights,
the watchman's perception and player visibility unchanged.

| Effect | Where to look |
| --- | --- |
| Glass | Blue and violet spill around the eight petals and the central star |
| Lamps | Warm cores at the wicks, hanging sconces and carried lantern |
| Sun | A slowly pulsing amber corona around the armillary |
| Glints | Slim flashes across the sun, swinging lantern, north candles and cup rim |
| Mica | Glows around the brightest moving flakes in moonlight |

The renderer draws small translucent quads at the emitters. They share one
32 × 32 intensity mask (1 KiB), use a single texture upload per active
frame and test the scene depth without writing it. The window glow lies
on the glass plane. Moving lights face the viewer and shrink near the
lens to bound their screen area. Bright mica follows the existing dust
simulation and disappears when dust is off. The original diamonds remain
available with the lamp or sun effect off. This simulates bloom without
a full-screen blur or reading back the gameplay framebuffer.

Each camera pose generates a pair of Ares readbacks. The game and cache
advance only between pairs. The exporter checks both effect masks and
requires the same page reads, submitted detail, lamp levels and gate state.
The left column shows the original treatment and the right uses all five
effects. Each side uses the same 320 × 165 viewport enlarged to 960 × 495.
The separate full tour uses a fourfold enlargement and fades at its ends.
Both films are silent. For a sparse preview add `--stride 12`. The
original tours retain the earlier halo treatment so that Procession can
also serve as a texture stability check without a lighting change.

### Texture stability

The old selector could discard a fully loaded panel for one frame when a
single camera ray changed its vote. Near the west pier, for example, the
bookcase score dipped from 15.94 to 14.94 and back across a threshold of
15. The cartridge read count stayed at 234 throughout.

New candidates need three successive observations. A selected panel can
remain at 60% of its entry score and can survive ten weaker samples while
still in view. An unseen panel stops requesting pages immediately. A cut
clears the history.
Normal panels can stay visible while a four-panel set loads. As the doors
open, the renderer can keep the entire gate and the window beyond it in
memory together. Spare transfers load the next view before switching.

Once all 16 pages are ready, a surface blends from the lit resident texture
to full detail over 12 rendered frames. Losing focus, being displaced by
another surface or turning detail off fades it back over the same interval.
If the surface is selected again mid-fade, it reverses from its current
weight. Only intermediate frames draw both versions.

The cache keeps outgoing pages until their weight reaches zero. They use
no additional reads. A replacement can load in the meantime and begins
blending when a draw slot is free. The gate and rose each need all four
slots, so one set fades out before the next fades in. A shared carving
keeps its original pier and lighting until the handoff. Preloaded cuts
start at full detail, and paired exposures share a single blend step.
Gameplay still reads at most two pages per frame.

The historical [quarter-speed replay](../build/lantern-study/meridian/afterglow/Stability.mp4)
compares four excerpts from Procession at identical poses. Look at the
left bookcase on frame 263 and the floor tiles behind the guard
on frame 333. A texture can still sharpen as it arrives. The selector
now resists an immediate switch back to the base image. The local clip
requires the pre-change captures and is separate from the Afterglow export.

| Same 870 Procession frames in Ares | Before | After |
| --- | ---: | ---: |
| Detail set changes within shots | 35 | 17 |
| Returns to the previous set within three frames | 5 | 0 |
| Frames drawing only resident textures | 33 | 0 |
| Page reads | 614 | 512 |
| Reloads | 138 | 48 |

In that historical recording the gate stays detailed through frame 817 and switches directly to the
vestibule window on frame 818. The preceding rose close-up had already
loaded the window. A separate cold-cache test opens the doors with only
the gate loaded. It checks that the original group stays available for
the 32 updates needed to load all 64 new pages at two reads per update.
Neither the 870-frame replay nor the 720 Afterglow pairs contained an
individual panel switching back within five frames of a change. These
counts exclude camera cuts and describe only the two tested routes.

### Afterglow verification before polished brass

The [capture and timing records](evidence/meridian-afterglow.json) include
the scene, ROM and movie hashes. All 720 pairs matched in lamp settings,
gate state, detail selection and page activity. The tour completed 508
page reads without errors. The largest bloom pass submitted 65 quads.

The dedicated `--bloom` sweep renders a fixed view toward the sun and
window with dust enabled. Each phase uses 60 warmup frames and 120
measured frames. Ares ran with 8 MiB, guest audio enabled and host sound
and video disabled. The mean elapsed difference was 2.98 ms per frame.
These measurements include display waits. They describe two successive
intervals and do not isolate RDP execution time.

| Fixed view | Presentations/s | Mean elapsed | 95th percentile | Slowest frame | Over 33⅓ ms |
| --- | ---: | ---: | ---: | ---: | ---: |
| Bloom off | 38.69 | 25.82 ms | 29.24 ms | 30.25 ms | 0 / 120 |
| Bloom on | 34.85 | 28.81 ms | 30.96 ms | 32.36 ms | 0 / 120 |

The moving entrance route keeps all five bloom options enabled. It
averaged 27.72 presentations per second with steady lighting and 23.93
with 20 lamp changes. Respectively 110 and 116 of 120 frames exceeded
33⅓ ms. The fixed view is a less expensive scene. The moving test
still falls short of sustained 30 fps.

The interactive ROM booted in 8 MiB Ares and displayed the Expansion
Pak diagnostic with 4 MiB. Without controller input at the entrance it
averaged 30.25 presentations per second over 22.48 seconds. All 127
focused Python tests and 27 portable C programs passed. Physical
controls and original hardware remain unverified. The full acceptance
suite was not rerun. The earlier Sponza failure and the two unavailable
checks remain listed in the run records and below.

## Procession

The [29-second tour](../build/lantern-study/meridian/procession/Procession.mp4)
starts at the lunar clock. The camera crosses the nave, looks down through
the armillary at the compass floor, then passes the moonlit pier and follows
the watchman's patrol. A draught dims the candles beside the goblet. The
last shots rise to the gallery and the stained glass before the doors open.

Use `python tools/meridian_tour.py --procession` for the full 870 frames.
Add `--stride 12` for a storyboard, or `--resident` for the same camera
and lighting with streaming disabled. The tour records actual Tiny3D
framebuffers from Ares. It advances two simulation ticks per image and
primes the detail cache at the ten cuts. Priming uses additional cache
updates before the first image of each shot, with the game clock held.
The silent 30 fps presentation is an offline capture.

![The same views of the rose and doors with resident textures on the left and streaming on the right](images/meridian-procession.png)

In the comparison above the left column uses the resident textures.
The right column uses the streamed layers. Each pair has the same camera,
lamp levels, guard pose and simulation time. Hold L and tap C-up to make
the comparison in the playable room.

### Coverage and memory

All 44 architectural textures have a higher resolution CI8 layer. This
includes the floor, landing, walls, gate, both pier carvings, clock and rose.
The vestibule window and recesses reuse the same glass and wall textures.
The guard, loot, colored masonry and particle effects keep their existing
materials.

At each frame, 45 rays through the camera view estimate the screen area
of each panel. The renderer ranks central and large panels first. Up to
four complete surfaces can appear together. The rose and the gate each
use four coordinated panels, so only a complete set replaces the base
image. When multiple shafts share a carving, the most prominent shaft
receives the new detail and the others keep their local light palettes.

Each surface has 16 overlapping pages. The 704 pages occupy 2,162,688
bytes on the cartridge. Each page has 2 KiB of indices, a 512-byte
palette and 512 bytes of references to the base lighting. Each transfer
is checked against its CRC. A failed surface falls back to its resident
texture. A 128-slot cache holds 384 KiB of page data. Gameplay issues
up to two synchronous reads per frame. The renderer keeps submitted
pages and relit palettes pinned until the display buffer returns.

Ordinary walls and floors use a grid of quads. For irregular models,
the cook cuts each original triangle along page boundaries in texture
space, preserving object-space coordinates, winding and corner lighting.
This lets the doors hinge without separating their decoration from the
wood. The moving lantern adds its light at the vertices.

The project caps the startup image at 3 MiB so the program can still
display its Expansion Pak diagnostic on a console with 4 MiB. The
standalone game requires 8 MiB. It reserves page storage, palette banks
and vertex buffers together during renderer initialization, after that
memory check.

### Procession verification before Afterglow

The [run records at eaf27e5](evidence/meridian-procession.json) bind the ROMs, page
file, geometry, light data and video to the inputs that produced them.
The playable ROM is 3,719,168 bytes on the cartridge. Its startup image
uses 3,008,352 bytes of RAM. The cartridge file size and the startup
footprint measure different things. The same ROM booted into the room
with 8 MiB in Ares and reported the expected Expansion Pak requirement
with 4 MiB. With no input the entrance averaged 33.19 presentations per
second over 22 measured windows after two warmup windows.

The 870-image tour submitted 29 distinct detailed materials over ten
shots. It completed 614 page reads including 138 reloads, with 518
evictions and no read or checksum errors. The four window panels stayed
detailed throughout the 96-frame close-up. During the move through the
doors, the renderer spent 33 frames on resident textures alone while
the next set loaded. Thin dark lines can appear briefly at the sides
of the gate surround during the approach.

A separate diagnostic aimed one camera at each material. The ROM
submitted the requested detail in all 44 views and read all 704 distinct
pages without errors. The submission mask records which geometry the
renderer sent to the RSP. Some high wall targets are dark or partly hidden
by the vault. The 73-frame resident storyboard matched the full tour's
camera, simulation time, guard pose and lamp settings at every sample.

Use `python tools/profile_meridian.py --lamps` to repeat the entrance
test in 8 MiB Ares. The camera moves under normal game timing with
guest audio and dust enabled. Each phase has 60 warmup frames.

| Entrance route | Presentations/s | 95th percentile | Slowest frame | Over 33⅓ ms |
| --- | ---: | ---: | ---: | ---: |
| Steady lights | 31.91 | 35.75 ms | 36.78 ms | 29 / 120 |
| 20 changes | 27.81 | 47.73 ms | 52.57 ms | 82 / 120 |

Rapid changes still exceed the 30 fps budget. The figures apply to
these two short emulator runs. All 120 focused Python tests and 27
portable C programs passed. Physical input and original N64 hardware
remain unverified. The full acceptance suite was not rerun. The
previously recorded failure and missing local checks appear below.

## Passage

The silent 22-second [Passage walkthrough](../build/lantern-study/meridian/trials/Passage.mp4)
comes from `python tools/meridian_tour.py --trials`. The first 105 frames
repeat the final Nocturne cameras and lamp settings. Watch the clock at
five seconds and the shelves at nine seconds. Each close-up briefly returns
to its resident texture. At 11 seconds all fixtures go out. The watchman
takes a scripted route past the books so you can follow his hand lamp.
The final camera passes through the north gate. The capture uses the
game's use action to open and close it. The camera and archive walk are
staged for the capture. The normal patrol still circles the armillary.

![Resident textures on the left and streamed detail on the right for the clock and archive](images/meridian-passage.png)

### The north gate

For a short walk, load `build/DarkLantern64-meridian-preset-threshold-dust-t3d.z64`.
Stand within 1.55 m of the handles on either side. The leaves turn 90°
in one step. They stay open while the doorway is occupied. Opening them
admits light from a crystal in the vestibule. It also opens the sight line
to the watchman. Closing them blocks his view and reduces the distance at
which he hears a noise. R closes the gate and resets the room.

### Earlier Passage verification

The Passage build at `74f5c7c` streamed one of three panels at a time.
Its 20-slot cache held 60 KiB of the 144 KiB package. The following
measurements refer to that earlier build.

The [measurements](evidence/meridian-passage.json) identify the builds,
scene, light data and captures. The 8 MiB Ares runs used guest audio
with host sound and video disabled. Both playable builds booted. Over
22 measured windows without input the entrance averaged 37.53 presentations
per second and the threshold averaged 59.83.

Run `python tools/profile_meridian.py --lamps` for the moving test. Each
phase starts with 60 warmup frames. The player strafes and turns with dust
enabled. The second phase changes a lamp setting every sixth frame.

| Entrance route | Presentations/s | 95th percentile | Slowest frame | Over 33⅓ ms |
| --- | ---: | ---: | ---: | ---: |
| Steady lights | 37.87 | 30.02 ms | 32.87 ms | 0 / 120 |
| 20 changes | 34.68 | 34.80 ms | 42.54 ms | 13 / 120 |

An earlier development build missed 28 of 120 frames on the switching
route. In Passage all five single-lamp changes met budget.
Three of five whole-room changes and eight of ten alternating changes
ran long. Two additional frames ran long between changes. This leaves
frame pacing during rapid changes open.

In the offline capture the west nave lamp's 25% to 50% step took
9.19 ms of palette work against 19.42 ms in Nocturne. The camera and
lamp levels match. The guard's timing, geometry and culling differ.
These are palette timings only. The full capture had 64 page reads,
16 reloads, 44 evictions and no read or checksum errors. The base
texture covered 28 frames during loads. All three detailed panels
appeared, each with a complete set of 16 pages.

The host C palette evaluator matched direct calculation for 19,757,056
entries. The sequence includes the previous 104 settings and every pair
of fixtures at all 25 combinations, with the others fully lit. All 110
focused Python tests and 27 portable C programs passed. Physical controls,
extended play and original hardware remain unverified. The full acceptance
suite was not rerun. The existing Sponza failure and missing local checks
are recorded at the end of this page.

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
| C-up | Toggle streamed detail throughout the chamber |
| B | Compare the sampled lantern with the earlier floor-only light |
| A | Turn off bloom or restore all five effects |
| Start | Toggle the polished finish on the armillary |
| Z | Select the next bloom effect |
| R | Toggle the selected bloom effect |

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
All five uniform settings are precomputed. Single and paired dimmers
skip entries that cannot change at RGB555 precision. More complex
combinations use all relevant light terms. The renderer
keeps a separate copy per framebuffer until the RDP has finished reading it.
Eight shafts reuse one shaded carving, with its warm contribution controlled
by the lamp in the corresponding bay. The moonlit carving has its own bake.

Static geometry and loot use separate vertex color caches for the open
and closed gate. The build tabulates local lamp combinations using the
game's direct lighting calculation. The armillary, lantern glass,
twelve candle tips and halos follow their assigned fixtures. The watchman's
lantern moves independently.

Gameplay uses the twelve point lights and collision checks for visibility
in both texture modes. A lamp can stand in for several nearby sconces and
votives in the Blender scene. The desk proxy sits about 12 cm from the
Cycles source. Bounced light affects artwork only.

### Earlier Nocturne verification before Passage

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

The room contains 73 model instances, 5,188 vertices, 4,092 triangles,
73 collision boxes and 14 fixed lights. It uses all 64 material slots. The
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
and contact shadow. Blender samples the room at 15 × 19 lamp positions.
The game interpolates the four nearest samples on affected wall and floor
panels. Each of the 24 receivers has an 8 × 8 grid. The light follows
the hand, with height correction on the north steps. Samples include static
occlusion and bounce. They cover the ground floor and north landing, with
no upper gallery samples or shadows from arbitrary moving objects.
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
& $blender --background --factory-startup art/meridian-chamber.blend --python-exit-code 1 --python tools/blender/chamber/lantern_bake.py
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
