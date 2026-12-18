# Meridian research decision

**Keep [issue #7](https://github.com/hughes/DarkLantern64/issues/7) open.**
The strongest candidate for a production trial is fixed-index CI8 relighting
on a small number of static surfaces. Keep Meridian as a selectable research
fixture. The moving entrance test fell short of the 320 × 240 target of
sustained 30 fps even with steady lamps.

This local assessment covers the December 18, 2026 records through the
Midnight gameplay build. [Build and play the chamber](meridian-chamber.md#play-and-capture)
or [reproduce the isolated wall study](lantern-lab.md#reproduce-the-experiment).

## Milestone evidence

| Milestone | Demonstrated | Still open |
| --- | --- | --- |
| 0 · Reference and harness | [Editable Blender master and seven cameras](../art/README.md#the-meridian-chamber), [walkable Tiny3D room](../content/meridian.json), [repeatable patrol, loot and door tests](../tests/meridian_game.c). | Match Cycles, conventional shading and transport for the same moving route and multiple lamp states. The room's fixed-bake toggle isolates palette changes. The conventional vertex comparison covers one wall. |
| 1 · Palette transport | [Lantern Lab](evidence/lantern-lab.json) compares Vertex, CI4 and CI8. Across 21 held-out settings, response fitting reduced CI8 RGB RMSE from 4.26 to 3.37 on 0–255 channels. CI4 scored 7.53. [Archive](evidence/meridian-archive.json) matched all 27 full-power pairs pixel for pixel. Turning both lamps off changed 29,782 desk-view pixels between modes while gameplay exposure agreed. | Capture moving shadow edges against the offline reference. Split CI8 improved error to 3.02 but doubled binds and introduced disagreement along the overlap. Measure actual TLUT traffic and filtering artifacts. |
| 2 · Chamber and motion | [Twelve lamp groups](evidence/meridian-nocturne.json), [hand lantern, contact shadow and working door](evidence/meridian-passage.json), [44 detail surfaces](evidence/meridian-procession.json). A 384 KiB cache holds 128 of 704 pages. Gameplay reads at most two 3 KiB pages per frame. | Quantify lantern leakage and shadow smearing, especially near stairs. Probes omit the upper gallery and arbitrary moving blockers. Test rapid turns, cache misses, door use, lamp changes and hearing together during sustained controller play. |
| 3 · Demonstrator and decision | Buildable 8 MiB fixture, [paired Ares captures and effect switches](meridian-chamber.md#afterglow), separate timing profiles. | Original N64 with Expansion Pak, physical controls and a repeatable hardware recording remain unverified. No M64 result is claimed. |

## Timing that drives the decision

These are separate 8 MiB Ares runs with guest audio enabled and host output
disabled. Times are elapsed milliseconds including waits. The paired movies
read back the 320 × 165 gameplay viewport offline and prewarm the detail cache
at cuts. Their playback rate cannot establish gameplay performance.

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
in their build signatures. The [latest records](evidence/meridian-palettes.json)
come from an isolated export of commit `11b7de6`. The Midnight switching
phase averaged 42.96 ms of work excluding display and fence waits. Its
longest presentation gap was five VI scans. Run
`python tools/profile_meridian.py --lamps` to repeat it. The lamp sweep
keeps bloom and dust on and omits the polished brass pass. The playable
ROM includes brass and occupied 3,751,936 bytes on cartridge with a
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

**Validation remains partial.** The Midnight build passed 140 focused
Python tests and 27 portable C programs. Ares booted the playable ROM
with 8 MiB and showed the expected warning with 4 MiB.
The [portable record](evidence/lantern-lab.json)
retains the [declared failure](validation-pipeline.md#results-and-known-fixtures)
in `test_sponza_physics.AuthoredSponzaPhysics.test_actual_core_traverses_authored_stairs_and_respects_stacked_floors`
with `ValueError: Level collision differs from geometry: sponza-collision-parapet-north`.
Windows symlink privilege and local `DL_THIEF_GOLD` data were unavailable.
The later focused checks leave full acceptance pending.
