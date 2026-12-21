# Materials and image quality in the editor

## Give one prop a metal finish

1. Select the prop in **Objects** or the viewport. Expand **Inspector → Material**.
2. Check the material name and how many objects use it. **Make unique for this object** copies the material into the level and assigns the copy to the selection. This lets you change one object while preserving a linked asset pack or the rest of a matching set.
3. Choose **Brass** or **Steel** under **Finish**. Try a pale neutral **Surface RGBA** and **Polish** around 0.8. More polish makes the highlight brighter and narrower. A dark base texture also darkens the reflection.
4. Use **Save + Cook**. Inspect the desktop preview, then choose **Build → Run level in Ares**. Walk past the prop to check moving highlights and fog in the ROM.
5. To reuse the finish, select another prop and choose the same entry under **Use material**. Edits now affect both objects. A textured material needs UV coordinates on the receiving mesh.

The desktop preview uses PBR metalness, roughness and a tinted base color. The ordinary Tiny3D renderer uses the local lighting, surface normals and reflected viewing direction to place moon and sky highlights. This works on textured and untextured models and leaves the original UVs available. The highlights are an approximation of the surroundings. They cannot show an image of a nearby object.

Use curved forms or beveled edges to catch the light. The ROM computes colors at the mesh corners, so a large flat quad can miss a narrow highlight. Start with smaller props. Updating reflections on a large visible mesh costs CPU time as the player moves. **Matte** removes the reflection and restores the default rendering path.

## Bring out detail on nearby surfaces

Place a PNG or JPEG under `content/`. Select a mesh with UVs and choose **Choose image** or **Replace image**. The picker references that file in place. To adjust just one copy of a shared surface, make it unique first. A texture used as a projector pattern must remain assigned until the projector switches pattern.

For solid geometry, try disabling **Draw both sides (ROM)**. The renderer draws an extra set of triangles for a two-sided material. Thin sheets such as a cloth banner may need both faces. The desktop viewport shows both sides, so walk around the mesh in the ROM before keeping the change. **Build & Diagnostics** ranks the extra triangles by material.

Select a textured static object and turn on **Stream extra detail (ROM)** in its material. Try an opaque source image at least 64 × 64 with a 32 × 32 **RGBA16** resident texture. **Save + Cook** shows the eligible resolution or a reason for keeping the resident texture.

The cooker tries twice the width, then twice the height, within a 4 KiB texture page. The source must contain visible additional detail at the new resolution. An indexed format, source alpha, translucent material sharing the sprite, or lack of room in texture memory can prevent the upgrade. Animated models always use the resident sprite. Two materials can share a texture and opt in separately.

The [shared renderer](scene-renderers.md#image-options) ranks visible surfaces by projected size. It fades detail both in and out as those rankings change. The desktop preview shows the resident texture. Walk toward and away from the object in Ares to check the transitions.

## Set antialiasing

**Environment → Hardware antialiasing (ROM)** starts enabled, including for existing levels with no saved preference. Tiny3D gameplay uses a 512×240, 16-bit framebuffer with coverage AA on opaque geometry, VI antialiasing and VI dedithering. Disabling the toggle for a standalone level also disables dedithering and keeps the same resolution. Meridian's dedicated renderer always uses AA. Judge the result on the displayed image because a raw framebuffer capture precedes VI filtering.

## Source and build behavior

These options apply to ordinary playable Tiny3D levels. An existing level without settings keeps its previous defaults. Standalone Meridian and Lantern Lab have separate rendering paths. The CPU reference renderer and streamed mission packages do not implement the new per-model finishes.

| Location | Setting | Default |
| --- | --- | --- |
| Level | `render_settings.hardware_aa` | `false` |
| Local or linked material | `finish` | `"matte"`, also accepts `"brass"` and `"steel"` |
| Material | `polish` | `0.8` in the range 0 to 1 |
| Textured material | `detail` | `false` |

`python tools/build.py --level content/first_room.json` reads the saved choices. For comparison, use `--hardware-aa` or `--no-hardware-aa`. Use `--detail-pages` to try every eligible material or `--no-detail-pages` to disable streaming. A bundle uses one display mode and enables antialiasing when any included playable level requests it. The build manifest lists effective settings and the detail page decisions.

The editor command interface accepts `set_render_settings` with a `patch` containing `hardware_aa`, and `set_material` with the material `id` and a `patch` of material properties. Use `make_material_unique` with an object `id` and optional new `material` ID to create a local copy. Use `set_entity` with a `material` in its `patch` to assign an existing material.
