"""Compare Tiny3D and hybrid static submission on matched Meridian ROMs in Ares."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import uuid

from PIL import Image, ImageChops

if __package__:
    from . import build, build_tiny3d, meridian_movie, meridian_tour, meridian_vigil, object_cache, profile_meridian
else:
    import build, build_tiny3d, meridian_movie, meridian_tour, meridian_vigil, object_cache, profile_meridian


ROOT = build.ROOT
STRIDE = 12
VARIANTS = {"base": False, "static": True}
ROUTES = {"orbit": ("matte", "polished"), "entrance": ("steady", "switching")}


def check_submission(result, hybrid):
    raw = (ROOT / result["log"]).read_bytes()
    if hashlib.sha256(raw).hexdigest() != result["log_sha256"]:
        raise ValueError("Changed Meridian runtime log")
    records = [line for line in raw.splitlines() if line.startswith(b"DL64 hybrid_ready ")]
    if not hybrid and not records:
        return None
    match = re.fullmatch(rb"DL64 hybrid_ready models=(\d+) packets=(\d+) triangles=(\d+) packet_bytes=(\d+)",
                         records[0]) if len(records) == 1 else None
    if not hybrid or not match or not all(map(int, match.groups())):
        raise ValueError("Unexpected static packet setup at runtime")
    return dict(zip(("models", "packets", "triangles", "packet_bytes"), map(int, match.groups())))


def evidence(output, tag, result, hybrid, fixed, *, prelit=False):
    """Keep the exact manifest even after a subsequent build reuses the study tag."""
    raw = (ROOT / "build" / build.build_tag_name(tag) / "build.json").read_bytes()
    manifest = json.loads(raw)
    if (manifest["build_tag"] != tag or manifest["meridian_hybrid"] is not hybrid
            or manifest["meridian_prelit"] is not prelit
            or manifest["meridian_fixed_ticks"] is not fixed
            or manifest["signature"] != result["build_id"] or manifest["rom_sha256"] != result["rom_sha256"]
            or object_cache.digest(manifest["input_manifest"]) != manifest["input_manifest_sha256"]):
        raise ValueError(f"Changed or mismatched study build for {tag}")
    dep = manifest["renderer_dependency"]
    patches = [dict(path=p.relative_to(build_tiny3d.ROOT).as_posix(), sha256=object_cache.digest(p))
               for p in build_tiny3d.patch_inputs(prelit=prelit)]
    if (dep["revision"] != build_tiny3d.REVISION or dep["patches"] != patches
            or object_cache.digest(Path(dep["library"])) != dep["library_sha256"]):
        raise ValueError(f"Unexpected Tiny3D build or patch set for {tag}")
    if hybrid:
        size = manifest["meridian_fades"]["nave"]["bytes"]
        if not size or f"DL64 nave_cache bytes={size}".encode() not in (ROOT / result["log"]).read_bytes().splitlines():
            raise ValueError("Missing precomputed nave palettes")
    # Generated paths and the embedded build ID intentionally differ across tags.
    inputs = {}
    for item in manifest["input_hashes"]:
        path = Path(item["path"])
        if path.is_relative_to(ROOT):
            relative = path.relative_to(ROOT)
            if relative.parts[0] in ("src", "tools", "content") and relative.parts[:3] != ("tools","tiny3d","prelit"):
                inputs[relative.as_posix()] = item["sha256"]
    if "content/meridian.json" not in inputs:
        raise ValueError("Missing Meridian source identity")
    path = output / (tag + ".build.json")
    path.write_bytes(raw)
    return dict(build_manifest=path.name, build_manifest_sha256=hashlib.sha256(raw).hexdigest(),
                input_manifest=manifest["input_manifest"], input_manifest_sha256=manifest["input_manifest_sha256"],
                project_inputs_sha256=hashlib.sha256(object_cache.canonical(inputs)).hexdigest(),
                tiny3d_sha256=dep["library_sha256"], prelit=prelit, patches=patches,
                **{key: result[key] for key in ("rom_sha256", "build_id", "source_sha256", "ares_sha256",
                                                "tested_rom", "log", "log_sha256", "run_status")})


def compare_phases(route, base, static):
    for field in ("camera", "warmup_frames_per_mode", "ticks_per_second", "comparison_budget_fps",
                  "source_settings_sha256"):
        if base[field] != static[field]:
            raise ValueError(f"Mismatched {route} {field}")
    phases = {}
    labels = profile_meridian.GAME_ROUTES if route=="routes" else ROUTES[route]
    for key, label in zip(labels if route=="routes" else ("off", "on"), labels, strict=True):
        a, b = base["modes"][key], static["modes"][key]
        for field in a["workload"]:
            if not field.startswith("triangles_") and a["workload"][field] != b["workload"][field]:
                raise ValueError(f"Mismatched {route} {label} workload for {field}")
        def summary(mode):
            return dict(frames=mode["frames"], work_ms=mode["work"]["average_ms"],
                        wait_ms=mode["display_wait"]["average_ms"], presented_fps=mode["video"]["presented_fps"],
                        **{k: mode["elapsed"][k] for k in ("average_ms", "p95_ms", "max_ms", "over_budget_frames")},
                        **{k: v for k, v in mode["workload"].items() if k.startswith("triangles_")})
        left, right = summary(a), summary(b)
        phases[label] = dict(base=left, static=right,
                             static_minus_base={k: right[k]-v for k, v in left.items() if k != "frames"})
    return dict(phases=phases, peak_sampled_heap_bytes=dict(base=base["peak_sampled_heap_bytes"],
                                                           static=static["peak_sampled_heap_bytes"]))


def compare_views(output, base, static):
    """Compare all RGB pixels after independently checking authored and logged cues."""
    if base["settings_source_sha256"] != static["settings_source_sha256"]:
        raise ValueError("Different capture settings")
    expected = meridian_vigil.vigil_views(STRIDE)
    differences = []
    for index, (cue, a, b) in enumerate(zip(expected, base["views"], static["views"], strict=True), 1):
        if (any(a[k] != v or b[k] != v for k, v in cue.items())
                or any(a[k] != b[k] for k in ("pose", "shadow_strength", "window"))
                or any(a["palette"][k] != b["palette"][k] for k in ("key", "gate", "reads", "errors"))):
            raise ValueError(f"Mismatched Vigil view or pose at {cue['id']}")
        paths = [output / ("vigil-" + variant) / f"frame-{index:04d}.png" for variant in VARIANTS]
        if any(object_cache.digest(p) != view["sha256"] for p, view in zip(paths, (a,b), strict=True)):
            raise ValueError(f"Changed Vigil image at {cue['id']}")
        with Image.open(paths[0]) as left, Image.open(paths[1]) as right:
            if any(image.size != (320,165) or image.mode != "RGB" for image in (left,right)):
                raise ValueError("Expected 320x165 RGB game viewports")
            r, g, blue = ImageChops.difference(left, right).split()
            error = ImageChops.lighter(ImageChops.lighter(r, g), blue)
            changed = 320*165 - error.histogram()[0]
            if changed:
                differences.append(dict(frame=index, view=cue["id"], shot=cue["shot"], changed_pixels=changed,
                                        max_channel_error=error.getextrema()[1], bbox=error.getbbox()))
    return dict(frames=len(expected), stride=STRIDE, identical_frames=len(expected)-len(differences),
                changed_pixels=sum(row["changed_pixels"] for row in differences), differences=differences,
                measurement="Lossless 320x165 RDP viewports before VI filtering, excluding the HUD.")


def lamp_keys():
    """Match the entrance control sequence, including the intervening frames."""
    levels = [4]*12
    for step in range(20):
        if 5 <= step < 10:
            levels = [step-5]*12
        else:
            lamp = 5 if step < 5 or step % 2 == 0 else 9
            levels[lamp] = (levels[lamp]+1) % 5
        key = int("".join(map(str, levels)), 5)+1
        yield from [key]*6


def compare_lamps(output, base, static, *, routes=False):
    if base["source_settings_sha256"] != static["source_settings_sha256"]:
        raise ValueError("Different lamp readback settings")
    name = "walk" if routes else "lamps"
    keys = [5**12]*(len(profile_meridian.GAME_ROUTES)*profile_meridian.FRAMES//4) if routes else list(lamp_keys())
    images, reads = {}, {}
    for variant, result in (("base", base), ("static", static)):
        log = ROOT / result["log"]
        with log.open("rb") as stream:
            cues = [line.strip() for line in stream if line.startswith(b"DL64 lamp_view ")]
        reads[variant] = []
        for i, (line, key) in enumerate(zip(cues, keys, strict=True), 1):
            match = re.fullmatch(rb"DL64 lamp_view id=(\d+) key=(\d+) reads=(\d+) errors=0", line)
            if not match or tuple(map(int, match.groups()[:2])) != (i, key):
                raise ValueError(f"Unexpected lighting or streaming error in {variant} view {i}")
            reads[variant].append(int(match[3]))
        paths = meridian_movie.decode(log, len(keys), output / (name + "-" + variant))
        images[variant] = [object_cache.digest(path) for path in paths]
    if reads["base"] != reads["static"]:
        raise ValueError("Streaming reads changed during lamp sweep")
    different = [i for i, (a,b) in enumerate(zip(images["base"], images["static"], strict=True), 1) if a != b]
    return dict(frames=len(keys), identical_frames=len(keys)-len(different), different_frames=different,
                frame_list_sha256={k: hashlib.sha256("".join(v).encode()).hexdigest() for k,v in images.items()},
                measurement=("Every fourth gameplay frame across the four routes." if routes else
                             "20 light changes over 120 RDP viewports, including five follow-up frames per change."))


def run(sdk, ares, timeout, output, *, timing=True, capture=True, lamps=False, compare_rsp=False, routes=False):
    if compare_rsp and (capture or lamps or routes or not timing):
        raise ValueError("The RSP-only comparison uses timing ROMs")
    output.mkdir(parents=True, exist_ok=False)
    print(f"Study directory {output}", flush=True)
    report = dict(schema_version=2, builds={}, timing={}, compare_rsp=compare_rsp,
                  scope="Guest elapsed time in Ares, two simulation ticks per rendered timing frame. "
                        "30 fps budget. Heap samples cover each whole sweep. Captures are separate from timing.")
    studies = [*(ROUTES if timing else ()), *(("vigil",) if capture else ()), *(("lamps",) if lamps else ())]
    if routes:
        studies = ["routes","walk"]
    for route in studies:
        pair = {}
        for variant, prelit in VARIANTS.items():
            hybrid = prelit or compare_rsp
            tag = f"hybrid-{route}-{variant}" if not compare_rsp or prelit else f"hybrid-{route}-rsp"
            print(f"Measuring {tag}", flush=True)
            # Each call takes and releases the existing Ares lease, including cleanup.
            if route == "vigil":
                args = argparse.Namespace(sdk=sdk, ares=ares, timeout=timeout, stride=STRIDE, vigil=True,
                                          resident=False, procession=False, trials=False, nocturne=False,
                                          afterglow=False, brass=False, palette="midnight")
                result = meridian_tour.run(args, meridian_hybrid=hybrid, build_tag=tag,
                                           output_dir=output / ("vigil-" + variant))
            else:
                result = profile_meridian.run(sdk, ares, timeout, lamps=route in ("entrance","lamps"), brass=route=="orbit",
                                              lamp_capture=route in ("lamps","walk"), routes=routes,
                                              meridian_prelit=prelit,
                                              meridian_hybrid=hybrid, meridian_fixed_ticks=True, build_tag=tag)
                object_cache.write_json(output / (tag + ".json"), result)
            current = evidence(output, tag, result, hybrid, route != "vigil", prelit=prelit)
            current["static_submission"] = check_submission(result, hybrid)
            first = next(iter(report["builds"].values()), current)
            for key in ("project_inputs_sha256", "source_sha256", "ares_sha256"):
                if current[key] != first[key]:
                    raise ValueError(f"Study inputs changed during comparison: {key}")
            for prior in report["builds"].values():
                if prior["prelit"] == prelit and prior["tiny3d_sha256"] != current["tiny3d_sha256"]:
                    raise ValueError("RSP library changed within a variant")
            report["builds"][tag] = current
            pair[variant] = result
        if route == "vigil":
            summary = report["vigil"] = compare_views(output, **pair)
        elif route == "lamps":
            summary = report["lamps"] = compare_lamps(output, **pair)
        elif routes:
            endpoints = report.setdefault("endpoints", pair["base"]["endpoints"])
            if any(result["endpoints"] != endpoints for result in pair.values()):
                raise ValueError("Gameplay routes reached different destinations")
            if route == "walk":
                summary = report["walk"] = compare_lamps(output, **pair, routes=True)
            else:
                summary = report["timing"][route] = compare_phases(route, **pair)
        else:
            summary = report["timing"][route] = compare_phases(route, **pair)
        object_cache.write_json(output / "report.json", report)
        print(json.dumps({route: summary}, indent=2), flush=True)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sdk", type=Path, default=Path(os.environ.get("N64_INST", "C:/n64-toolchain")))
    parser.add_argument("--ares", type=Path, default=Path(os.environ.get("ARES_EXE", str(
        Path(os.environ.get("LOCALAPPDATA", "")) / "ares/ares.exe"))))
    parser.add_argument("--timeout", type=float, default=600, help="Ares timeout per run in seconds")
    parser.add_argument("--output", type=Path, help="New directory for the study and matched Vigil images")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--timing-only", action="store_true")
    modes.add_argument("--capture-only", action="store_true")
    modes.add_argument("--lamp-views", action="store_true", help="Only compare the 120 entrance lamp readbacks")
    modes.add_argument("--compare-rsp", action="store_true", help="Time both RSP overlays using the same hybrid frontend")
    modes.add_argument("--routes", action="store_true", help="Compare gameplay timing and images on four movement routes")
    args = parser.parse_args()
    output = args.output or ROOT / "build/lantern-study/meridian/hybrid" / uuid.uuid4().hex[:12]
    run(args.sdk.resolve(), args.ares.resolve(), args.timeout, output.resolve(),
        timing=not (args.capture_only or args.lamp_views), capture=not (args.timing_only or args.lamp_views or args.compare_rsp),
        lamps=args.lamp_views, compare_rsp=args.compare_rsp, routes=args.routes)
    print(output / "report.json")


if __name__ == "__main__":
    main()
