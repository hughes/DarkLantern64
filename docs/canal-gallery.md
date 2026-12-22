# The Canal Gallery

The ROM now opens on [Blender impostors](gallery-bake.md). The original
individual houses and continuous roof strip are still available as
options 02 and 03. The images and figures below document that earlier
two-way comparison.

Two windows seven metres apart look onto one stretch of canal. Strafe right
with D from the candle to the book. The near roof with the pennant moves
across the clock tower. At the other sill you can see the opposite wall
of the same building. The compass on the pier marks the midpoint.

![West and east windows, from the walkway and from the sill](images/canal-gallery.png)

Across the two standing views the round window moved 92 pixels left and
the moon moved 23. The **69 pixels of relative movement** come from a
longer walk and an intermediate landmark. The camera and 52 m panorama
are unchanged from [The Belfry](window-study.md). The lock house stands
12.52 m forward of the walkway, and the two outer houses are about 21 m
ahead. One 3D exterior serves both views, including the walk between them.

## Is a separate building expensive?

The control uses the previous continuous roof strip in this same room.
At the outer edges the painting cuts through the houses. In the second
version, the facades join actual roof slopes and side walls. Three
buildings share three 64 × 32 CI8 textures for gables, timber and gate
details. The stone and slate already serve the quay.

![The original strip and individually modeled buildings from each sill](images/canal-edges.png)

| Measured quantity | Continuous strip | Three buildings |
| --- | ---: | ---: |
| Roof or building triangles | 159 | 145 |
| Dedicated texture data with palettes | 12.5 KiB | 7.5 KiB |
| Total scene triangles | 2,310 | 2,296 |
| Compiled scene geometry | 58,180 B | 60,496 B |
| Scene texture data with palettes | 101 KiB | 96 KiB |
| Sampled peak heap | 1,947,992 B | 1,941,304 B |
| Texture uploads per frame, west / east | 40 / 41 | 38 / 39 |
| Mean CPU work in ms, west / east | 2.71 / 2.65 | 2.97 / 2.90 |
| 95th percentile CPU work in ms, west / east | 3.17 / 3.16 | 3.40 / 3.39 |

The textures saved 5 KiB while compiled geometry grew by 2,316 bytes.
This is a comparison of two art treatments. The buildings use simpler
outlines and lower resolution on some faces. Splitting an existing mesh
alone would not produce those savings.

In a separate check, drawing all pieces of each house consecutively
required 49 / 50 texture uploads. Grouping the same pieces by material
reduced that to 38 / 39. The renderer can still cull individual meshes.
All three buildings stay resident. No individual building needs its own
streaming region in this study.

The [measurements](evidence/canal-gallery.json) cover stationary Ares NTSC
8 MiB gameplay at both windows. Each run presented 360 frames in six
measured windows after two warm-up windows, with zero repeated refreshes.
CPU work excludes display wait. The figures do not establish moving
performance, mission load or physical hardware timing. Landmark shifts
come from matched 20 × 20 pixel patches in 320 × 240 diagnostic captures.

## Play and reproduce

The generator uses the saved Belfry assets and Blender bakes. It writes three gallery
levels and a separate bundle. The default start is the west window.
Hold Z and press Tab, choose a treatment with up/down and a start with
left/right, then press E. The standard gameplay HUD still mentions a
gate and relic. There are no objectives here.

The saved levels build directly. To regenerate everything from the art,
run the two generators in this order. The gallery reads
`content/window_depth.json` and reuses its skyline and quay.

```powershell
python tools/window_study.py
python tools/window_gallery.py
python tools/build.py --bundle content/canal_gallery.json --start-level gallery-painted --hybrid --run
```

Close the interactive ROM before running the automated checks. Run
each emulator job in turn.

```powershell
python tools/run_tests.py --pattern 'test_window*.py'
foreach ($scene in 'gallery_painted', 'gallery_houses', 'gallery_strip') {
    python tools/capture_ares.py --level "content/$scene.json" --headless
    foreach ($start in 'default', 'east') {
        python tools/benchmark_level.py --level "content/$scene.json" --preset $start --windows 6
    }
}
```
