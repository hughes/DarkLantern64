"""Capture a matched strafe in the two Belfry scenes, using real 320x240 ROM frames.

Run the regular captures first. They supply seven stops along the track.
New batches add four intermediate samples per interval. No interpolated frames.
"""

import argparse
import json
import shutil
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

if __package__:
    from . import capture_ares, compare_renderers, object_cache, window_study
else:
    import capture_ares
    import compare_renderers
    import object_cache
    import window_study


ROOT = window_study.ROOT
OUTPUT = ROOT / "build/window-study/motion"


def collect(scene, name, group, expected):
    """Check the ROM against its inputs before the next batch reuses the build tag."""
    build = ROOT / "build"
    report = json.loads((build / "scenes" / scene.stem / "captures-t3d.json").read_bytes())
    rom = build / Path(report["tested_rom"]).name
    manifest = json.loads((build / rom.stem / "build.json").read_bytes())
    compare_renderers.verify_build(rom, manifest, {"level": scene, "capture": True, "renderer": "t3d"})
    if (
        not report["passed"]
        or not report["cleanup_complete"]
        or report["rom_sha256"] != manifest["rom_sha256"]
        or object_cache.digest(ROOT / report["tested_rom"]) != manifest["rom_sha256"]
        or [f["view"] for f in report["captures"]] != expected
    ):
        raise ValueError(f"Mismatched captures for {name}, group {group}")
    for frame in report["captures"]:
        pos = frame["view"]["position"]
        if frame["view"]["id"] == "at-sill":
            continue
        i = round(pos[0] / 0.08) + 15
        path = Path(frame["image"])
        if not 0 <= i <= 30 or object_cache.digest(path) != frame["sha256"]:
            raise ValueError(f"Bad frame {path}")
        shutil.copyfile(path, OUTPUT / f"{name}-{i:02}.png")
    return {
        "build_id": manifest["signature"],
        "source_sha256": manifest["source_sha256"],
        "rom_sha256": manifest["rom_sha256"],
        "tested_rom": report["tested_rom"],
        "views": report["captures"],
    }


def capture():
    OUTPUT.mkdir(parents=True, exist_ok=True)
    for name in ("flat", "depth"):
        source = ROOT / f"content/window_{name}.json"
        original = source.read_bytes()
        data = json.loads(original)
        stops = [window_study.view(f"slide-{i}", round(0.4 * (i - 3), 2)) for i in range(7)]
        if data["views"][:7] != stops:
            raise ValueError("Regenerate the window study before sampling this camera path.")
        runs = [collect(source, name, 0, data["views"])]
        extra = [window_study.view(f"walk-{i:02}", round(0.08 * (i - 15), 2)) for i in range(31) if i % 5]
        # The ordinary compiler requires a scene directly inside content/.
        # An exclusive temporary file keeps the saved scenes and their reports intact.
        with tempfile.NamedTemporaryFile(
            dir=source.parent, prefix="belfry_", suffix=".json", delete=False
        ) as f:
            batch = Path(f.name)
        try:
            for i in range(0, len(extra), 8):
                data["views"] = extra[i : i + 8]
                batch.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8", newline="\n")
                if capture_ares.main(["--level", str(batch), "--headless"]):
                    raise RuntimeError(f"Capture failed for {name} at {i}")
                runs.append(collect(batch, name, len(runs), data["views"]))
                if source.read_bytes() != original:
                    raise RuntimeError("Saved level changed during the sweep.")
        finally:
            batch.unlink(missing_ok=True)
        object_cache.write_json(OUTPUT / f"{name}.json", {"level": source.name, "runs": runs})


def movie():
    """Pair raw RDP viewports, without the gameplay HUD or any motion interpolation."""
    # Presentation speed is independent of the diagnostic ROM's readback time.
    labels = ImageFont.truetype("seguisb.ttf", 25)
    small = ImageFont.truetype("segoeui.ttf", 19)
    mono = ImageFont.truetype("consola.ttf", 18)
    amber, muted = "#ffc66f", "#b6bcc9"
    panels = [Image.new("RGB", (1344, 492), "#0c1019") for _ in range(31)]
    for i, panel in enumerate(panels):
        pen = ImageDraw.Draw(panel)
        pen.text((24, 448), "THE BELFRY   /   DARKLANTERN64", fill=amber, font=mono, anchor="lm")
        pen.text((1320, 448), "ARES    /    ROM FRAMEBUFFERS", fill=muted, font=mono, anchor="rm")
        pen.line((462, 448, 882, 448), width=2, fill="#485062")
        for x in range(462, 883, 70):
            pen.line((x, 442, x, 454), width=2, fill=muted)
        x = 462 + i * 14
        pen.polygon([(x, 440), (x + 8, 448), (x, 456), (x - 8, 448)], fill=amber)

    for name, x, label in (("flat", 24, "Flat painting"), ("depth", 680, "Layered roofs")):
        runs = json.loads((OUTPUT / f"{name}.json").read_bytes())["runs"]
        level = json.loads((ROOT / "content" / f"window_{name}.json").read_bytes())
        models = [a for a in level["assets"] if not a["id"].startswith("room-")]
        triangles = sum(
            len(line.split()) - 3
            for a in models
            for line in (ROOT / "content" / a["uri"]).read_text().splitlines()
            if line.startswith("f ")
        )
        seen = set()
        for run in runs:
            for frame in run["views"]:
                if frame["view"]["id"] == "at-sill":
                    continue
                i = round(frame["view"]["position"][0] / 0.08) + 15
                path = OUTPUT / f"{name}-{i:02}.png"
                if i in seen or object_cache.digest(path) != frame["sha256"]:
                    raise ValueError(f"Bad movie input {path}")
                seen.add(i)
                with Image.open(path) as raw:
                    view = raw.crop((0, 27, 320, 192)).resize((640, 330), Image.Resampling.NEAREST)
                panels[i].paste(view, (x, 76))
                pen = ImageDraw.Draw(panels[i])
                pen.text((x, 37), label, fill="#f3eade", font=labels, anchor="lm")
                pen.text(
                    (x + 640, 38),
                    f"{triangles} exterior triangles   /   {len(models)} tiles",
                    fill=muted,
                    font=small,
                    anchor="rm",
                )
        if seen != set(range(31)):
            raise ValueError(f"Incomplete sweep for {name}")
    panels[28].save(OUTPUT.parent / "comparison.png")
    frames = [15] * 13 + list(range(14, -1, -1)) + [0] * 7 + list(range(1, 31))
    frames += [30] * 7 + list(range(29, -1, -1)) + [0] * 7 + list(range(1, 16)) + [15] * 8
    args = [
        "ffmpeg",
        "-y",
        "-v",
        "error",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-s",
        "1344x492",
        "-r",
        "15",
        "-i",
        "pipe:0",
        "-an",
        "-c:v",
        "libx264",
        "-crf",
        "13",
        "-pix_fmt",
        "yuv420p",
        "-movflags",
        "+faststart",
        str(OUTPUT.parent / "Belfry.mp4"),
    ]
    with subprocess.Popen(args, stdin=subprocess.PIPE) as proc:
        for i in frames:
            proc.stdin.write(panels[i].tobytes())
    if proc.returncode:
        raise subprocess.CalledProcessError(proc.returncode, args)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--movie", action="store_true", help="Encode existing sweep PNGs with FFmpeg on Windows"
    )
    if parser.parse_args().movie:
        movie()
    else:
        capture()
