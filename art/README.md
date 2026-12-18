# Editable art sources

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
