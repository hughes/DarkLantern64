# Wick Lane sources

The [street generator](../../tools/wick_lane.py) reads four saved shop elevations, the stall bake and the existing Canal Gallery relief. See [Wick Lane](../../docs/wick-lane.md) for build and playback.

## Blender

[Shops.blend](Shops.blend) contains one of each shop in the row. The painted plate is packed. A local 4.8 m bay faces Blender −Y, with the street at Z = 0, the jetty at 2.8 m and the eaves at 4.9 m. The bevels, sills, jambs, corbels and casements catch light in Cycles. [bake.py](bake.py) renders a 384 × 392 plate per bay and traces median first hits through the evaluated mesh. [row.json](baked/row.json) contains the depth profiles, triangle counts and source hashes. The sampler assumes the two left-door and two right-door compositions. Move its probes if you redesign the shop openings.

[Fruit.blend](stall/Fruit.blend) has the market counter, fruit, cloth, lamps and timber supports. [market.py](stall/market.py) renders isolated orthographic views while retaining light from the surrounding objects. The [stall converter](../../tools/wick_stall.py) packs the six captures into four pages shared by both instances.

To rebake saved edits from the repository root, use the following commands. The saved bakes used Blender 5.3.1 and CPU Cycles.

```powershell
$blender = 'C:/Program Files (x86)/Steam/steamapps/common/Blender/blender.exe'
& $blender --background art/wick_lane/Shops.blend --python-exit-code 1 --python art/wick_lane/bake.py
& $blender --background art/wick_lane/stall/Fruit.blend --python-exit-code 1 --python art/wick_lane/stall/market.py
python tools/wick_lane.py
```

To recreate the models from code, [shops.py](shops.py) and [market.py](stall/market.py) each run with `--background --factory-startup --python-exit-code 1 --python <script>`. This replaces the corresponding Blender file, including hand edits. Run the bake commands afterwards. The shop builder reuses the [Canal Gallery mesh helpers](../window_study/model.py).

## Source paintings

The built-in ImageGen tool produced two original opaque source plates. These prompts are recorded for provenance. The saved plates are the reproducible inputs to the build.

[shops.png](shops.png) provides the texture for the Blender joinery.

> A square texture atlas for an original handcrafted nocturnal medieval stealth game. Flat, perfectly straight on orthographic front elevations of four different Tudor timber-framed shop buildings like the Shambles in York, tightly packed 2-by-2 grid, edge to edge with absolutely no space between. Each quadrant is exactly square showing exactly two storeys of one building, facade fills the entire square. No roofs, sky, or road visible. The upper half of each square is an upstairs row of small irregular leaded casement windows set in cool moonlit pale whitewashed plaster with massive dark oak vertical and diagonal half timbering, different on every house, some lit, some dark. A thick horizontal beam divides the floors exactly halfway. Bottom half of each square is a SINGLE ground floor shopfront with a tall door on one side, and large, warm glowing shop window on other side. Windows with amber golden buttery light shining through diamond panes, individual wares clearly silhouetted. Top left a deep teal old apothecary with bottles and herbs, door on LEFT; top right an oxblood bakery with loaves, door on RIGHT; bottom left a cool blue closed bookshop with shutters and very dim light, door on RIGHT; bottom right a honey oak lantern maker with several glowing lanterns, door on LEFT. Doors sit directly on bottom edge of each quadrant, dark stone footings. Absolutely no text, letters, writing, no signage, no people, no ground or pavement, no background or frames. Dark, atmospheric, high contrast, muted indigo moonlight and very warm candlelight. Beautiful painterly gouache fantasy game art with stylized chunky weathered detailing and deep rich colors, highly legible when downsized, strong large shapes, bold silhouettes. No perspective. Orthographic UV game textures.

[signs.png](signs.png) supplies the four emblems for the projecting signs.

> Square atlas of FOUR beautiful English medieval trade sign emblems, equal 2x2 grid of four edge-to-edge SQUARE game textures. Each fills a quarter of this image. Perfect flat orthographic, front facing. Simple bold gold silhouettes on colorful painted dark oak with gold trim and a tiny corner detail. Evocative of traditional pub signs in the Shambles, York. Night scene, softly lit by warm candlelight. Hand painted, carved gold leaf, elegant and aged, very distinct symbols, just enough ornament. Top left: golden round-bellied apothecary potion flask with a stopper and a sprig of green leaves on dark teal. Top right: a golden crossed pair of wheat ears and a golden loaf on wine-red. Bottom left: golden crescent moon with three small stars on midnight blue. Bottom right: large glowing golden lantern on dark green. Clear chunky shapes that take up the full space and read well at only 32 pixels across. All icons centered. Fine gold border inset from each edge of each square, no other margins. No words, absolutely no text, no letters or numbers. No chains, hooks, backgrounds outside the signs, no perspective, no gaps.
