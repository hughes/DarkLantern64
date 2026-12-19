# Guard animation prototype

The first animated guard proved the Blender → cooked asset → LightEngine → N64 ROM path with **20 bones, five editable Actions, a 32 × 32 texture atlas, and connected elbow and knee geometry**. Simple compression reduced its animation keys from **120,400 to 8,820 bytes** with a maximum sampled vertex error of **0.144 mm**.

## Meridian watchman

The [saved guard](../art/guard.blend) wears a fluted steel helmet, mail, a belted olive coat and leather gloves and boots. The pointed hem, jaw, brim and insteps shape the silhouette. The 64 × 64 CI4 atlas carries the steel reflections, sleeve stripes, belt, clasp and seams. The `Steel` face attribute adds specular response in Blender only. The game uses the painted highlights and its own lighting.

![Previous guard on the left and Meridian watchman on the right, rendered in Blender with their cooked CI4 textures](images/guard-watchman-comparison.png)

| Shared character | [Painted study](guard-atlas-study.md) | Meridian watchman |
| --- | ---: | ---: |
| Triangles | 535 | 330 |
| Distinct bind positions | 316 | 187 |
| Exported vertices including UV and normal splits | 738 | 368 |
| Geometry including one joint byte per vertex | 20,922 B | 10,812 B |
| Compressed animation keys | 8,820 B | 29,690 B |
| CI4 pixels and palette | 2,080 B | 2,080 B |

Run `python tools/character_assets.py content/assets/guard/guard.character.json` to recalculate these character costs. The shared pack supplies every level that uses this guard. The first five Actions use 15,140 bytes. The optional listening performance adds 14,550 bytes of shared keys and keeps the same 20 bone indices and glove socket. Earlier captures and performance measurements below refer to their original revisions.

### Patrol stride

The [Meridian watchman](meridian-moonlight.md) advances **60 cm every 64 simulation ticks**. At 0.5625 m/s that gives **56.25 steps per minute**, down from 100. The engine drives the walk, contact events and Moonlight Lab mask phase from distance along the path. Other levels retain their own speeds. In Meridian the watchman still accelerates to 1.276 m/s to investigate and 1.682 m/s in pursuit.

Scrub **Guard | walk** in Blender. The heels land at frames 1 and 33. The knees take the weight over the next four frames. The trailing toes push off at frames 9 and 41. The pelvis travels 10 cm side to side and 6.7 cm vertically. The shoulders turn against the hips. The free hand swings through 55 cm while the bent right arm carries the lantern ahead of the belt. Frame 65 closes the 1.2 m loop. The [walk tests](../tests/test_guard_walk.py) check the cooked soles between keys, including across the loop.

In the Meridian ROM a separate 13.7-second sequence lets him look up, hold a sightline, glance down and lead a turn with his head. This layer leaves the AI's eye position alone. Seeing the player or investigating a sound takes priority. The [gameplay checks](../tests/meridian_game.c) verify attention, footfall spacing, cornering and the lantern attachment through the patrol.

### Listening pose

In **Guard | watch-listen**, frames 1 and 193 match the left heel strike in the walk. The front sole rolls flat and the back heel settles. His head turns before his shoulders follow. The right elbow lifts the lantern, the wrist bends to keep the cage clear of his sleeve and his weight shifts forward as he looks into the aisle. Only the [listening take](meridian-chamber.md#moonlit-patrol) cues this stop. The steady patrol and alert behavior remain available.

The 30 Hz Blender timeline has linear keys on every other frame. The Action's `dl64_sample_step` of 2 exports 97 poses at 15 Hz over 6.4 seconds. Blender verification evaluates all 193 frames including the midpoints. The ROM interpolates the same keys for the rendered mesh, the attached light and the twelve projected shadow shapes.

This began as a correctness and budgeting experiment. The initial CPU reference renderer took about **99.64 ms per frame, roughly 10 fps**, in the measured two-guard workshop. That historical measurement establishes the asset workflow, not a production guard budget. The subsequent Tiny3D backend and its performance acceptance criteria are described in [Guard renderer architecture and performance evidence](guard-renderer-performance.md). Original N64 and M64 testing remains pending.

## Try the guard

1. Run **DarkLantern64: Launch editor** and open **Guard Animation Workshop** in **Levels**.
2. Select **animated-sentry** or **animated-patrol** in **Room Objects**. Expand **Character animation** in **Object Properties** and click **Focus guard**.
3. Choose `idle`, `walk`, `run`, `notice`, or `turn` in **Clip**. Use **Play animation**, **Pause animation**, **Reset pose time**, and **Time (seconds)** to inspect the movement. A new clip starts paused at zero.
4. Under **Blend preview**, choose **Blend toward** and adjust **Blend weight**. Both clips sample the displayed time; this is a transition experiment, not a full animation-state editor.
5. Adjust **Attention yaw** (±45°) and **Attention pitch** (±25°). These apply a bounded head rotation after the authored pose. They work with Blender's bone orientations and do not change saved behavior or AI perception.
6. Click **Play level** to save, cook, build, and launch the workshop in Ares. One guard patrols; the other holds a sentry post. The ordinary game controller blends idle and distance-driven walking. `run`, `notice`, and `turn` are available in the editor and diagnostic captures; they are not yet mapped to gameplay states.

Preview controls are temporary. They do not write animation poses into the level. The desktop uses the same cooked integer keys and portable C pose sampler as the N64; lighting still comes from LightEngine. The connected mesh preview skins vertices in place. Repeated playback and seeking reuse the instance's mesh allocation. LightEngine's fixed-topology update and orbit-focus changes are published in [PR #17](https://github.com/hughes/LightEngine/pull/17), pending review; the project pins the tested commit.

![Cooked walking pose in the LightEngine viewport](images/guard-editor-walk.png)

![Connected guard walking in the N64 renderer](images/guard-n64-walk.png)

## Edit and export in Blender

> **Before editing the guard**, check the [Meridian shadow checklist](../art/README.md#guard-model-and-animation).
> Action edits follow the live pose. The projected shadow requires the current
> 20-bone order even though the character exporter accepts up to 32 bones.
> Changes to the silhouette or rest pose may need a manual capsule adjustment.

The artist source is [art/guard.blend](../art/guard.blend). Open it directly, or run:

```powershell
python tools/guard_assets.py --open
```

The Actions are named **Guard | idle**, **Guard | walk**, **Guard | run**, **Guard | notice**, **Guard | turn** and **Guard | watch-listen**. Reveal the rig in the Outliner and enable viewport overlays to edit the bones. Use Blender's Action Editor to choose an Action, select the armature in Pose Mode, and edit its keys. The supplied source uses explicitly linear sampled channels. The tagged **GUARD | Meridian watchman** mesh is the exported character.

Keep stable bone names and the Action custom properties `dl64_clip_id`, `dl64_frame_start`, `dl64_frame_end`, `dl64_loop`, and `dl64_stride_length`. Loop ranges include a final pose matching the first. The `foot-left` and `foot-right` pose markers identify contacts. Omit a duplicate marker at the loop endpoint. Sampling defaults to every frame at the scene rate. An optional positive integer `dl64_sample_step` must divide the frame interval exactly. Markers retain their original times.

After texture painting, use **Image → Save All Images** to repack edited images, then **save the `.blend` before exporting**. The command reads the saved file in a background Blender process; it cannot read unsaved paint or pose edits in the open application. [Blender image-saving reference](https://docs.blender.org/manual/en/dev/editors/image/editing.html)

```powershell
python tools/guard_assets.py
```

This exports [guard.character.json](../content/assets/guard/guard.character.json) and [guard-atlas-painted.png](../content/assets/guard/guard-atlas-painted.png). Paint the active packed authoring image in Blender; the material's texture export-name property selects the painted filename. The original [guard-atlas.png](../content/assets/guard/guard-atlas.png) remains a historical asset. Return to the project editor and use **Save + Cook** to refresh the preview, then **Play level** to test the ROM. Every supplied level references these assets through the [shared guard pack](shared-guard-resources.md), so no new prefab import is needed.

The exporter is currently tailored to this guard's tagged mesh, rig, named hand/head sockets and first material. It requires applied mesh/armature object transforms, one full-strength bone assignment per vertex, UVs, and rigid bone transforms. Extra weights and animated scale are rejected. Constraints can help author motion, but the current exporter traverses all bones in this rig; it does not strip a separate control rig. Keep the exported rig within the 32-bone limit. General character import, retargeting, richer materials and a reusable animation-export UI remain future work.

![Editable guard source in Blender](images/guard-blender-walk.png)

## Asset contract and game binding

The version-1 character JSON uses metres, right-handed XYZ, +Y up and +Z forward. It contains parent-first local bone translations and XYZW quaternions, a model-space bind mesh, one bone index per vertex, endpoint-inclusive sampled clips, semantic events and sockets. The cooker derives inverse bind transforms. Source UV V grows upward; the cooker converts it once for the existing target texture path.

The shared guard pack declares a typed asset:

```json
{"id":"mesh-guard","type":"character","uri":"assets/guard/guard.character.json"}
```

Levels link `assets/guard/pack.json`; an entity's `model` is `mesh-guard` and its `material` selects the atlas material. Placement, enemy type and patrol references stay in the level. Animation data stays in the shared character source. The [workshop source](../content/animation_workshop.json) is the complete example. Ordinary and bundled builds emit character geometry, skeletons, clips and sockets once per content hash; guards and levels share that immutable data.

The cooker emits bind meshes, per-bone preview meshes, a complete connected preview mesh, compressed clip metadata and memory/error reports. The complete mesh is used when triangles span bones. Generated preview data lives in `build/project/editor-assets/characters/<level>/<asset-id>.json`; `build/` is disposable.

## Connected joints and the N64 vertex cache

Each vertex follows one bone, while a triangle can join vertices following different bones. The watchman uses **112 mixed-bone triangles**. Each elbow, wrist, knee and ankle has eight. Three more rings connect the pelvis, spine, chest and neck with 16 triangles apiece. This creates a continuous surface without blended vertex weights. The remaining 218 triangles each follow a single bone.

Kaze describes the applicable N64 technique at approximately 13:38–14:05: transform one vertex group with one matrix, another group with another matrix, then connect the retained results. Nintendo's `gSPVertex` reference explicitly states that cached vertices retain their transformed positions when the matrix changes, and identifies joints as a use case. [Kaze's explanation](https://www.youtube.com/watch?v=xwls5SpNn1s&t=818s), [Nintendo `gSPVertex` reference](https://ultra64.ca/files/documentation/online-manuals/man/n64man/gsp/gSPVertex.html)

Fast64 provides working exporter examples: its F3D writer groups vertices by limb, loads matrices and vertices, then emits triangles. Its SM64 seam exporter also checks connecting-vertex capacity and accounts for UV/normal/material splits. These informed the design; our Tiny3D path uses the project's own batch builder. [Pinned F3D implementation](https://github.com/Fast-64/fast64/blob/44b7bd9603382f1ac7c0d1c1c5f1b3abe3008405/fast64_internal/f3d/f3d_writer.py#L957), [pinned SM64 seam implementation](https://github.com/Fast-64/fast64/blob/44b7bd9603382f1ac7c0d1c1c5f1b3abe3008405/fast64_internal/sm64/sm64_geolayout_writer.py#L2726)

The initial CPU reference renderer performs this deformation on the CPU and sends triangles through libdragon/RDPQ. The subsequent Tiny3D backend now issues the matrix/vertex-cache sequence above on the RSP, preserving these connected triangles. Its isolated matrix/culling proof, buffering policy, SDK compatibility pin and sustained-performance criteria are documented in [the renderer evidence](guard-renderer-performance.md).

The saving is avoiding extra weighted deformation math at the connection. Matrix commands, vertex loads, cache management and triangle rasterization still have costs. Cache capacity and allowed load offsets depend on the selected microcode; an SM64 exporter's parent/child restrictions are not a universal N64 hardware rule.

The sleeve-corrected palette-atlas revision had only **316 distinct bind positions**, but normals increased the distinct attribute combinations to **669**, and UV seams raised the final vertex count to **1,009**. Each elbow/knee connection referenced 24 such vertices. Those counts matter when designing matrix groups and cache batches: a visually shared point can occupy several target vertices. The initial connected revision added 48 vertices and a net 16 triangles to the earlier model, costing **1,248 extra geometry/joint-index bytes** without increasing clip storage. The later [continuous painted unwrap](guard-atlas-study.md) reduces UV duplication without changing those triangle positions, normals or bone assignments.

The subsequent [sleeve correction](evidence/guard-armband-fix.json) replaces an intersecting armband shell with a red strip on one continuous sleeve surface. Smooth normals continue across the stripe, and there are no hidden olive faces beneath it. This adds 12 attribute vertices and four triangles (312 shared geometry/joint bytes), preserving the rig, all clips and all 48 joint triangles. Blender parity was rechecked at 425 poses, along with saved-source export, editor playback and N64 captures.

![Integrated sleeve stripe in the N64 renderer](images/guard-armband-n64.png)

## Original prototype compression measurements

The [compression report](evidence/guard-compression.json) measures all five 30 Hz clips, totaling 215 endpoint-inclusive samples. The comparison starts with dense local translation and quaternion keys for all 20 bones; it excludes mesh and metadata bytes.

| Key representation | Bytes | KiB |
| --- | ---: | ---: |
| Dense float32 translations and XYZW rotations | 120,400 | 117.58 |
| Dense int16 translations and XYZW rotations | 60,200 | 58.79 |
| Int16 with rest channels omitted and constants stored once | **8,820** | **8.61** |
| Same simple format resampled to approximately 15 Hz, comparison only | 4,560 | 4.45 |

Translation keys use 1/4096-metre units. Quaternion components use signed 16-bit values scaled by 32767. Playback interpolates translations and uses shortest-hemisphere normalized quaternion interpolation. An absent track uses the rest transform; a constant track holds one sample. No variable-rate key reduction, entropy coder, streaming decoder or sophisticated compression library is needed for these five clips yet.

| Clip | Current key bytes | 30 Hz maximum vertex error | 15 Hz maximum vertex error | 15 Hz maximum socket error |
| --- | ---: | ---: | ---: | ---: |
| idle | 992 | 0.022 mm | 0.098 mm | 0.041 mm |
| notice | 1,376 | 0.041 mm | 3.020 mm | 2.151 mm |
| run | 2,758 | 0.144 mm | **24.015 mm** | 9.463 mm |
| turn | 784 | 0.013 mm | 1.122 mm | 0.779 mm |
| walk | 2,910 | 0.114 mm | 4.367 mm | 2.697 mm |

These are model-space measurements at every source key and midpoint, not a mathematical continuous-time bound. Dropping every clip to 15 Hz saves 4,260 bytes but introduces centimetre-scale run deformation error. A later per-clip rate or error-controlled key reduction can target that tradeoff. We currently retain 30 Hz.

There are two separate correctness comparisons. [Blender parity](evidence/guard-blender-parity.json) checks **425 evaluated poses**, including keys and half frames, against the exported source deformation; the maximum difference is under **1 micrometre**, and reopening/re-exporting the saved source gives identical character data. Compression error is then measured against that source. A portable C regression additionally compares 660 sampled vertex poses from all five clips against the cooked reference within 5 micrometres per component. New art or different interpolation curves must be rechecked; these measurements apply to this saved fixture.

## Shared assets and working memory

This table records the historical 1,009-vertex guard with its 32 × 32 RGBA16 atlas and CPU deformation cache. The [painted-atlas study](guard-atlas-study.md) records the later 738-vertex revision.

| Cost | Bytes | Scope |
| --- | ---: | --- |
| Positions, normals, UVs and triangle indices | 26,417 | Once per unique character |
| One-byte bone indices | 1,009 | Once per unique character |
| Compressed keys | 8,820 | Once per unique character |
| Skeleton descriptors | 1,280 | N64 ABI estimate, shared |
| Clip/track/event, socket and asset descriptors | 624 | N64 ABI estimate, shared |
| RGBA16 atlas pixels | 2,048 | Shared; sprite headers/allocation are additional |
| Skin matrix array | 1,536 | One reusable 32-bone CPU array |
| Pose scratch arrays | 1,792 | Temporary sampler stack arrays; excludes call-frame overhead |
| Deformed normal cache | **12,108 per guard** | 1,009 float3 normals; 24,216 for two guards |
| Added motion-distance/speed fields | 8 per enemy | Additional fields, not the full enemy state |

For that revision, the shared asset rows total **40,198 bytes including atlas pixels**, before string storage, linker alignment and sprite/allocator overhead. Do not multiply them by the guard count. Conversely, the normal cache and existing renderer instance buffers do grow with placed actors. The 6,144-instanced-vertex limit leaves 2,108 vertices for scenery after four copies of the 1,009-vertex guard; eight copies exceed it. This is a historical allocation example, not a measured crowd frame rate or the current painted guard's cost.

## Initial CPU runtime measurement and next work

The initial CPU [ordinary-ROM runtime report](evidence/guard-runtime.json) covers 62 frames and 124 poses with two independently animated guards, normal audio, a stationary camera and no debug overlay. It verifies a moving patrol and a stationary sentry. Timings use the emulated N64 CPU clock; they are neither host CPU utilization nor measurements from original hardware. These historical numbers do not describe the subsequent Tiny3D renderer.

| Measured scope | Average per frame |
| --- | ---: |
| Pose sampling/hierarchy, both guards | 1.18 ms |
| Deformation, normals and instance transforms, both guards | **23.91 ms** |
| Entire transforms profiler slot | 34.30 ms |
| Lighting | 19.50 ms |
| Triangle submission, including internal stalls | 32.43 ms |
| Complete frame, including waits | **99.64 ms** |

The first two rows are nested within transforms and must not be added to that slot again. The initial result was well over a 33.33 ms frame budget. It motivated the RSP geometry path, shared normal lighting and recorded command submission described in [the renderer evidence](guard-renderer-performance.md), while preserving this mesh and clip data. Ares timing, this short workload and its profiling overhead limit the result; crowded chases and worst-case audio are unmeasured.

The runtime already advances walking from collision-resolved distance and evaluates foot-contact markers even for culled guards. Those markers currently feed the existing audible guard-step path; a shared gameplay sound-event queue, terrain-specific foot contacts and AI reactions to other guards' sounds remain future work. Head attention follows the player or investigation target when applicable, with bounded yaw/pitch, while the AI eye and sight tests retain their existing gameplay rules. Hand/head socket data is exported, but attached weapons/lights and foot IK are not implemented.

The accelerated backend's acceptance uses the same authored guard, room, camera, lighting and audio as its CPU comparison. Keep the portable sampler and connected-mesh regression as the correctness reference. After that acceptance, test 1/2/4 actors and alternative mesh/normal/UV layouts before expanding the geometry budget or adding more animation-controller features. The [architecture document](character-animation.md) retains the longer-term design.

## Verification evidence

The [live animation check](evidence/guard-editor.json) verifies visible clip and head changes, deterministic paused captures, independent instances, and re-exporting changed animation without growing the mesh arena. The [project workflow check](evidence/guard-project-editor.json) covers level creation, editing, duplication, deletion, switching and relaunch in a private copied project. Reports identify their tested executable hashes; the final texture-convention correction is covered by the animation check and a comparison with LightEngine's actual glTF loader.

The [four-level bundle check](evidence/guard-bundle.json) passed 66 launch/restart transitions across 11 default/preset starts, with stable per-start heap usage and state-preserving menu resume. The [original mission check](evidence/guard-mission.json) completed the first room without being caught. Both also verify the 4 MiB rejection path. These emulator runs closed their own processes and preserved the canonical level sources.

Developer commands remain outside the two everyday VS Code tasks:

```powershell
python tools/build.py --test
python tools/verify_character_editor.py
python tools/verify_guard_runtime.py
```

The host suite ran 152 Python tests (151 passed and one Windows symlink test skipped), plus the portable C checks. Blender source parity, N64 captures, editor tests, and emulator runs test different parts of the pipeline; none substitutes for original N64/M64 performance validation.
