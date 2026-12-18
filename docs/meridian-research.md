# Meridian research decision

**The [Vigil demonstrator](meridian-chamber.md#vigil) is complete.**
The project can close [issue #7](https://github.com/hughes/DarkLantern64/issues/7)
once the showcase reaches `main`. The matched full-room comparison and
original N64 measurements are deferred. No console with an Expansion Pak
was available. The performance results below cover Ares only.

The December 18 [Vigil record](evidence/meridian-vigil.json) covers the
gameplay defaults in `348dbaf`. At the entrance without input, the ROM
averaged 34.79 presentations/s for 22.33 seconds. Elapsed time averaged
28.74 ms with p95 of 31.13 ms, p99 of 32.52 ms and a worst frame of
34.46 ms. Four of 777 frames exceeded 33⅓ ms. The 900-frame movie used
fixed ticks, synchronous readback and prewarmed camera cuts.

### Deferred research

1. **Match the views and light states.** Compare the offline reference,
   conventional ROM shading and CI8 on the same moving chamber route.
   Include close relief, a moving shadow edge and independently dimmed
   lamps. The [one-wall study](lantern-lab.md#reproduce-the-experiment)
   provides the starting point.
2. **Record sustained play on the console.** Use normal audio and a
   controller. Follow the west patrol, turn rapidly, return to the archive,
   switch lamps and open the gate. Keep the ROM hash, console setup,
   recording and timing log together. Check repeated frames, audible
   interruptions, input latency and stealth readability.
3. **Account for the hardware cost.** Compare frame-time tails and
   presentation gaps with the baseline. Measure RSP audio contention,
   RDP completion stalls, texture and palette uploads, cartridge transfers
   and peak total RDRAM use. Identify any counters that remain unavailable.

The 30 fps target is a research question. A measured shortfall would
also inform the production decision. Spatial acoustics remains optional.

## Milestone evidence

| Milestone | Demonstrated | Deferred |
| --- | --- | --- |
| 0 · Reference and harness | [Editable Blender master and seven cameras](../art/README.md#the-meridian-chamber), [walkable Tiny3D room](../content/meridian.json), [repeatable patrol, loot and door tests](../tests/meridian_game.c). | Match Cycles, conventional shading and transport for the same moving route and multiple lamp states. The room's fixed-bake toggle isolates palette changes. The conventional vertex comparison covers one wall. |
| 1 · Palette transport | [Lantern Lab](evidence/lantern-lab.json) compares Vertex, CI4 and CI8. Across 21 held-out settings, response fitting reduced CI8 RGB RMSE from 4.26 to 3.37 on 0–255 channels. CI4 scored 7.53. [Archive](evidence/meridian-archive.json) matched all 27 full-power pairs pixel for pixel. Turning both lamps off changed 29,782 desk-view pixels between modes while gameplay exposure agreed. | Capture moving shadow edges against the offline reference. Split CI8 improved error to 3.02 but doubled binds and introduced disagreement along the overlap. Measure actual TLUT traffic and filtering artifacts. |
| 2 · Chamber and motion | [Twelve lamp groups](evidence/meridian-nocturne.json), [hand lantern and working door](evidence/meridian-passage.json), [44 detail surfaces](evidence/meridian-procession.json) and [six matched watchman treatments](evidence/meridian-penumbra.json). A 384 KiB cache holds 128 of 704 pages. Gameplay reads at most two 3 KiB pages per frame. | Quantify lantern leakage and shadow smearing, especially near stairs. Probes omit the upper gallery and arbitrary moving blockers. Test rapid turns, cache misses, door use, lamp changes and hearing together during sustained controller play. |
| 3 · Demonstrator and decision | Buildable 8 MiB fixture, [paired Ares captures and effect switches](meridian-chamber.md#afterglow), separate timing profiles. | Original N64 with Expansion Pak, physical controls and a repeatable hardware recording remain unverified. No M64 result is claimed. |

## Timing that drives the decision

These are separate 8 MiB Ares runs with guest audio enabled and host output
disabled. Times are elapsed milliseconds including waits. The paired movies
read back the 320 × 165 gameplay viewport offline and prewarm the detail cache
at cuts. Their playback rate cannot establish gameplay performance.

### Midnight with all effects

These entrance sweeps predate the [stained glass and soft projected
limbs](meridian-moonlight.md) now enabled in gameplay.

**Precomputing lamp changes cut switching frames over budget from 25 to
11 in the 120-frame entrance test.** The [three runs](evidence/meridian-spikes.json)
of `6d5cfbe` reproduced the same results at the precision shown. The
comparison uses the optimized ROM from the [first pass](#first-performance-pass).
Both sides include Midnight, polished brass, bloom, dust, the guard and
streamed detail. Run `python tools/profile_meridian.py --lamps` to repeat
the current sweep. Each phase starts with 60 warmup frames.

| Entrance route | Presents/s | Mean ms | p95 ms | p99 ms | Worst ms | Over 33⅓ ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Steady, first pass | 32.96 | 30.26 | 33.55 | 36.36 | 36.53 | 11/120 |
| Steady, precomputed | 33.39 | 29.99 | 33.36 | 33.99 | 35.10 | 7/120 |
| Switching, first pass | 31.63 | 31.72 | 41.72 | 44.87 | 45.99 | 25/120 |
| Switching, precomputed | 33.24 | 30.25 | 35.73 | 37.28 | 39.36 | 11/120 |

The five whole-room input frames averaged 32.39 ms, down from 40.65.
The ten alternating-lamp inputs averaged 34.43 ms, down from 39.87.
Seven of those ten, two of the five solo inputs and one whole-room input
still exceeded 33⅓ ms. The longest switching gap remained three VI scans.
Time the remaining mixed detail and trim uploads separately on hardware
before spending more memory on them.

The build packs the four below-full [detail palettes](../tools/meridian_fades.py)
for 688 pages into 623,072 bytes. Independent pier shades keep their local
response. Another 879,296 bytes hold [sparse edits](../tools/meridian_sparse.py)
for 48 one-lamp states and 1,056 pairs. A pair applies two single changes
followed by corrections for overlapping light. All 1,104 states in the
tested ROM agreed with the C evaluator across the 44 tiles, including the
pier bypass. Three or more independent dimmers still use the evaluator.
Each file loads once after the Expansion Pak check. A failed allocation
or checksum leaves the corresponding live path in place.

The renderer prepares 312,320 bytes of [uniform trim](../src/meridian_trim.inc)
at scene load. It also reuses flat page grids outside the carried light
and merges adjacent identical RGB555 sky bands. Peak sampled heap in
the sweep rose from 2,334,208 to 4,194,352 bytes (+1.77 MiB). This counter
excludes the static image and does not establish peak total RDRAM usage.
The playable ROM occupies 5,259,264 bytes with a 3,087,808-byte startup
image. At the entrance without controller input it averaged 35.67
presentations/s with three of 796 frames over budget.

The same 175 gameplay viewports described below matched the first pass
byte for byte. The visual comparison uses fixed ticks. Sweep controls
advance by frame, so exact timing and positions differ between builds.

### First performance pass

Run `python tools/profile_meridian.py --lamps`. The benchmark repeats
the entrance strafe and turn, first at full power and then with 20 lamp
changes. Both phases include the polished armillary, five bloom effects,
moonbeams, dust, animated guard, carried lantern and streamed detail.
The benchmark gives each phase 60 warmup frames. The baseline uses
`541fd22` plus the same change to enable and report brass during the test.
The [performance records](evidence/meridian-performance.json) include
three runs per ROM. Each reproduced the figures below at the precision
shown. The script advances its controls by frame, so a faster run covers
less simulation time. The two fixed-tick visual checks below control for this.

| Entrance route | Presents/s | Mean ms | p95 ms | p99 ms | Worst ms | Over 33⅓ ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Steady, before | 27.72 | 36.19 | 40.98 | 42.76 | 43.78 | 114/120 |
| Steady, after | 32.96 | 30.26 | 33.55 | 36.36 | 36.53 | 11/120 |
| Switching, before | 23.16 | 43.42 | 63.67 | 77.15 | 82.08 | 120/120 |
| Switching, after | 31.63 | 31.72 | 41.72 | 44.87 | 45.99 | 25/120 |

The worst gap during switching dropped from five to three VI scans.
Whole-room changes averaged 40.65 ms on the frames receiving
the input, and alternating individual lamps averaged 39.87 ms.

The renderer records CI8 index transfers at the persistent addresses of
the 44 resident textures and 128 streaming slots. It binds the live palette
separately and keeps page and framebuffer ownership unchanged. Uniform
lamp rows now include the shadow grade at cook time. Independently lit
piers keep their local response and receive the global grade at runtime.
Other savings come from sharing the room matrix, sampling each shared
page corner once, tinting trim during the existing vertex upload and
evaluating just the hand's bone chain for the gameplay lantern.

The sweep's peak sampled heap rose from 2,233,024 to 2,334,208 bytes.
The playable ROM occupies 3,751,936 bytes and starts with a 3,073,088-byte
image. With no controller input it averaged 34.78 presentations/s at the
entrance, with 5 of 776 frames over budget. The 8 MiB boot and the expected
4 MiB Expansion Pak warning both passed.

All 175 sampled viewports matched their pre-optimization PNGs byte for byte.
Reproduce the two sets with `python tools/meridian_tour.py --afterglow --palette midnight --stride 12`
and `python tools/meridian_tour.py --trials --palette midnight --stride 12`.
The first compares 60 poses with bloom off and on. The second covers
55 poses including the gate and archive. The exports omit the HUD.
The 142 focused Python tests and 27 portable C programs passed.

### Earlier profiles

| Run | Presents/s | Mean | p95 | p99 | Worst | Over 33⅓ ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| [Afterglow](evidence/meridian-afterglow.json) moving entrance, steady | 27.72 | 36.23 | 40.26 | 41.66 | 42.56 | 110/120 |
| Same route, 20 changes | 23.93 | 41.93 | 58.92 | 63.94 | 64.25 | 116/120 |
| [Brass](evidence/meridian-brass.json) original orbit | 34.06 | 29.30 | 32.49 | 33.63 | 34.41 | 4/120 |
| Polished orbit | 34.02 | 29.47 | 32.36 | 33.69 | 34.29 | 3/120 |
| Brass playable entrance, no input | 30.29 | 33.02 | 35.45 | 36.96 | 37.82 | 321/680 |
| [Midnight](evidence/meridian-palettes.json) playable entrance, no input | 30.29 | 33.01 | 35.74 | 37.32 | 38.43 | 312/680 |
| Midnight moving entrance, steady | 27.59 | 36.12 | 40.74 | 41.55 | 42.22 | 105/120 |
| Same route, 20 changes | 23.31 | 43.01 | 63.75 | 72.45 | 76.98 | 115/120 |

The earlier Afterglow and brass runs included local editor tool metadata
in their build signatures. The [first Midnight records](evidence/meridian-palettes.json)
come from an isolated export of commit `11b7de6`. The Midnight switching
phase averaged 42.96 ms of work excluding display and fence waits. Its
longest presentation gap was five VI scans. That earlier lamp sweep
kept bloom and dust on and omitted the polished brass pass. The playable
ROM included brass and occupied 3,751,936 bytes on cartridge with a
3,071,848-byte startup image. Peak RDRAM use, PI transfer
time, RDP completion stalls, RSP audio contention, audible underruns and
input-to-display latency still need direct measurement.

## Shadow readability

The [three palettes](meridian-chamber.md#shadow-palettes) were captured
at 60 identical camera poses with bloom off and on. All 74 exposures
at zero shadow strength matched pixel for pixel across the three builds.
The other 46 exposures produced three distinct results, including 19
poses with all fixed lights out. The guard, carried lantern, page
selection and gate state matched throughout.

Use Midnight in the walkable chamber to preserve the stairs and archive
silhouette. Reserve Eclipse for cutscenes where framing can keep the
moonlit floor and the watchman's lamp visible. The sight and hearing
calculations are independent of these display choices.

## Production recommendation

Keep [gameplay visibility and hearing](../src/game.c) authoritative. Trial
CI8 on shadow-sensitive relief with the resident bake as fallback. Consider
polished metal on individual props. Retain switches for paging, probes and
bloom until matched route profiles isolate their costs. Compare a small
set of mesh and texture budgets against multiple reference views before
automating scene selection. Door occlusion is a useful acoustic baseline.
The optional room and portal response experiment remains open.

**Validation remains partial.** The Vigil build passed 111 focused
Python tests and 27 portable C programs. Ares booted the playable ROM
with 8 MiB and showed the expected warning with 4 MiB.
The [portable record](evidence/lantern-lab.json)
retains the [declared failure](validation-pipeline.md#results-and-known-fixtures)
in `test_sponza_physics.AuthoredSponzaPhysics.test_actual_core_traverses_authored_stairs_and_respects_stacked_floors`
with `ValueError: Level collision differs from geometry: sponza-collision-parapet-north`.
Windows symlink privilege and local `DL_THIEF_GOLD` data were unavailable.
The later focused checks leave full acceptance pending.
