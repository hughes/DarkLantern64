# Editable art sources

## Canal Gallery

Open [Canal.blend](window_study/Canal.blend) to edit the six architectural
parts of the waterfront. Keep each object's `capture_box` tag. The
[bake guide](../docs/gallery-bake.md#rebuild) explains how to turn the
edited scene into color and depth captures, then rebuild the ROM.
The separate [Belfry study](../docs/window-study.md) uses two painted
plates in the same directory.

## Guard model and animation

Open [guard.blend](guard.blend) and follow the [Blender export guide](../docs/guard-animation-prototype.md#edit-and-export-in-blender).
The [Meridian watchman](../docs/guard-animation-prototype.md#meridian-watchman)
uses the packed `Watchman | PAINT | midnight livery · CI4` image. The rig
starts hidden. Reveal it in the Outliner and enable overlays to pose it.

**Before changing the rig, preserve the order of all 20 exported bones.**
Meridian projects 12 rounded shapes (capsules) from the guard's current
pose onto the floor. Each capsule follows a bone by number. Changing the
bone count disables the projected shadow. Reordering bones can attach
the shadow of one limb to another.

| What you're editing | What to check |
| --- | --- |
| Action keys or timing on the same rig | The shadow follows the pose automatically. No shadow rebake is needed. Check planted feet and the raised boot during a stride. |
| Paint, UVs or mesh detail within the same silhouette | Keep the existing capsules. The build regenerates the stained-glass lighting lookup from the exported mesh. |
| Proportions, rest pose or rig | Review the [capsule endpoints, radii and bone numbers](../src/meridian_shadow.inc) with the renderer maintainer. If the grip moves, check the [lantern attachment](../src/meridian_lantern.c) too. |
| A cape, shield or other silhouette change | New geometry casts no extra shadow on its own. Decide which shapes need a new or resized capsule. |

**Check a fresh export in Meridian.** Save the Blender file, then run
`python tools/guard_assets.py` and `python tools/meridian_tour.py --vigil --stride 12`
from the repository root. Open the images in
`build/lantern-study/meridian/vigil-boards-12-midnight/`. The opening
shots show the patrol crossing the beam. Look for tight boot contact,
softer edges toward the helmet and colored light moving across the coat.
The [baked walk masks](../docs/meridian-moonlight.md) are comparison
options in Moonlight Lab only.

**Proposed Blender workflow.** The capsules are currently defined in C.
A future exporter could fit them to the vertices assigned to each bone,
let artists adjust endpoints, radius, opacity, softness and whether each
shape casts a shadow, then resolve bone names to indices during export.
This would let other characters reuse the same runtime effect.

## Loot

`loot.blend` contains five original Blender meshes for DarkLantern64: coins, a goblet, a cut garnet, a drawstring purse, and a scepter. Their shared 32×32 atlas was generated inside Blender; no downloaded artwork is used.

The active **DarkLantern64 Loot** scene contains an **EXPORT** collection with the five tagged mesh objects. Its separate **PRESENTATION** collection contains the studio floor, camera, and lights. Those presentation objects are excluded from game exports.

Save edits here, then run `python tools/blender_assets.py` from the repository root. The saved source exports into `content/assets/loot/`. The command does not overwrite the source or edit level placements.

`tools/blender/create_loot.py` is the reproducible starting-point generator. Running `--make-demo` overwrites the selected source and exports, so use ordinary export for artist-modified models. Blender backup files (`.blend1`, etc.) are ignored by Git.

See [the creator workflow](../docs/blender-assets.md) for installation, materials, placement, budgets, and launching the game.

## The Meridian Chamber

Open [meridian-chamber.blend](meridian-chamber.blend) in Blender 5.3.1.
Frames 1–7 are still camera cuts. Use the arrow keys over the viewport
to change views, then F12 for the Cycles lighting. The saved viewport uses
solid shading for editing. The scene has no external assets.

| Frame | Camera | Subject |
| --- | --- | --- |
| 1 | Rays | Moon shafts through the rose and the armillary |
| 2 | Nave | View from the south, showing the three vaults |
| 3 | Gate | Stained glass, guild standards and north doors |
| 4 | Atlas | East stairs and chart relief |
| 5 | Gallery | Light on the compass floor and west archive |
| 6 | Return | South lunar clock and the back of the armillary |
| 7 | West | The chart-maker’s desk |

The 15 collections separate the architectural and lighting elements. The
**Winter moon and haze** collection holds the exterior moon, the slotted
light screen, atmospheric volume and dust. The **Star rose** collection
holds the colored panes and opaque leadwork that filter the moon. The
**Lanterns and votives** collection includes a separate surveyor's lamp
with a child light that follows it when moved.

Run these commands from the repository root to render the saved scene with
any artist edits. Output goes to `build/lantern-study/meridian/`.

```powershell
$blender = python -c "from tools.blender_assets import find_blender; print(find_blender())"
& $blender --background --factory-startup art/meridian-chamber.blend --python-exit-code 1 --python tools/blender/chamber/chamber.py -- --views Rays Nave Gate Atlas Gallery Return West
```

To rebuild the original design, omit the input blend file and pass
`--save build/meridian-study.blend` after the separator in place of
`--views ...`. The generator refuses to overwrite an existing source.
The [playable Meridian Chamber](../docs/meridian-chamber.md) uses the master
for its CI8 surface bakes. The [resident wall fixture](../docs/lantern-lab.md)
remains the separate two-lamp relighting experiment for issue #7.
