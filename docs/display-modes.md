# Display modes in Meridian and Vesper Hall

**Tiny3D gameplay now defaults to 512×240 with 16-bit color, hardware AA and VI dedithering.** The three color buffers and depth buffer take 960 KiB, an increase of 360 KiB. Camera framing is unchanged. The HUD scales text horizontally to preserve the original proportions on a 4∶3 display.

[Current screenshots](evidence/display-modes/default.png) · [Default build checks](evidence/display-modes/default.json)

One Ares gameplay run at each matched start measured 53.88 fps in Meridian's nave (19.61 ms P95 work) and 59.66 fps at Vesper Hall's glass (17.76 ms P95 work). Each run used six one-second windows after two warm-up windows. These checks exercised the combined settings and the revised HUD. They do not establish 60 fps throughout either scene.

The editor and command-line builds share this default. An explicit AA opt-out on an ordinary standalone level keeps 512×240 and turns off both AA and dedithering. Bundles use a single display mode with AA enabled if any playable level requests it. The CPU reference renderer, movie encoder and fixed-size raw diagnostic captures retain 320×240. Use `--capture --display-view N --display-still` to see the gameplay display settings on a held view.

## Earlier comparison

[Original screenshots and timings](evidence/display-modes/side-by-side.png) · [Measurements, frame counts and build identities](evidence/display-modes/measurements.json)

The comparison labels 320×240 as current because it was the baseline at the time. Its wider modes predate the HUD adjustment. Look at the watchman's silhouette, the thin supports around the orrery and the edges of the banners.

| Mode with AA | Meridian fps | P95 work | Vesper Hall fps | P95 work | Color + depth |
| --- | ---: | ---: | ---: | ---: | ---: |
| 320×240, original baseline | 53.38 | 20.35 ms | 59.33 | 19.07 ms | 600 KiB |
| 320×240, dedither | 53.38 | 20.35 ms | 59.33 | 19.07 ms | 600 KiB |
| 400×240 | 53.40 | 20.18 ms | 59.49 | 18.34 ms | 750 KiB |
| 512×240 | 53.40 | 20.30 ms | 59.33 | 18.73 ms | 960 KiB |
| 640×480 interlaced | 29.97 | 18.14 ms | 29.97 | 19.29 ms | 1,800 KiB |

Meridian missed 39 refreshes in each progressive run. Vesper Hall missed three at the current setting, with dedithering and at 512×240. It missed two at 400×240. A one-refresh difference over six seconds is too small to justify a speed claim. None of the progressive modes delivered a new picture every refresh throughout these samples.

Dedithering changes the shading subtly. In the gameplay area, the mean absolute channel change versus the current mode was 1.79 levels out of 255 in Meridian and 1.71 in Vesper Hall. The maximum was eight in either room. The filter adds no framebuffer storage.

480i resolved the most detail in a still. Both rooms held a new image every two fields, with zero unknown origins or incomplete pairs after warm-up. Still images cannot show interlace flicker or the reduced motion cadence. A three-color-buffer Meridian pilot ran out of memory while allocating RSP vertices. Both measured 480i builds use two color buffers and a depth buffer. Meridian also skips the optional 879,296-byte sparse lamp-edit cache. The view uses the normal fixed palettes, lighting and detail fades. Changing individual lamps can require additional work outside the measured sequence. All progressive modes use three color buffers. Buffer sizes above are calculated from 16-bit color and depth surfaces and exclude other allocations.

## Method

- Ares NTSC, 8 MiB, paraLLEl-RDP at SD, hardware antialiasing on. All twenty builds matched the same project input fingerprint. The ten timing ROMs ran three times each, reversing order on the second pass. The ten still ROMs use the corresponding camera, level and gameplay lighting. The measurement records include ROM, source, settings and log hashes.
- The player stood still at Meridian's **nave** and Vesper Hall's **glass** test starts. The clock, audio and guard AI continued to run. The first two one-second profile windows warmed up the scene. Windows 3–8 were used in every trial. The initial longer Vesper Hall runs reached the caught state at about 9.35 seconds, after the selected interval.
- Progressive fps counts changes of the framebuffer scanned by the VI per second of emulated time. A repeated scan counts as a miss. At 480i, the profiler maps each row offset to its base buffer and checks both field parities. With a verified two-field cadence, fps is half the measured field frequency. One pair can straddle an interval boundary. P95 is the nearest-rank 95th percentile of pooled per-frame work samples, excluding display wait. It is a separate measurement from presentation cadence.
- For each still, Ares captured the actual VI result after letting the selected pose settle for 44 rendered frames in Meridian or 30 in Vesper Hall. The progressive PNGs are 640×240 after VI resampling. Each row is shown twice at 640×480 in the comparison. The interlaced PNGs use field weave. All ten frames in the comparison were checked against the original captures with zero RGB error.
- The tests cover two stationary viewpoints in the emulator. They do not establish performance on a console or on moving routes.

## Repeating the comparison

From the project root, build normal gameplay with the matching test start. Omit `--display-mode` for the new default or request `512x240-dedither` explicitly. For the five earlier configurations, select `320x240`, `dedither` (320×240 with dedithering), `400x240`, `512x240` or `640x480i`.

```powershell
python tools/build.py --meridian --start-preset nave --display-mode 512x240
python tools/build.py --level content/vesper_hall.json --start-preset glass --display-mode 512x240
```

For timing, run each ROM separately in Ares with isolated input. Collect the guest debug log through `DL64 profile_end window=8`. Use `tools.benchmark_level.summarize` with six windows. At 480i, also inspect the `DL64 display_fields` records for complete pairs and unmatched fields.

Build these separate ROMs for the same camera with a held pose. In Ares use **Tools → Capture Screenshot** after `DL64 display_still_ready`. Keep VI processing on and supersampling off. The display-view index is zero-based.

```powershell
python tools/build.py --meridian --capture --display-view 3 --display-still --display-mode 512x240
python tools/build.py --level content/vesper_hall.json --capture --display-view 1 --display-still --display-mode 512x240
```
