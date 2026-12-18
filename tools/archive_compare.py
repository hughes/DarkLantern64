"""Capture matched fixed-bake and CI8 archive views and verify the emulated ROM."""
import argparse
import json
import math
import os
from pathlib import Path
import subprocess
import tempfile

from PIL import Image

if __package__:
    from . import archive_review, build, meridian_movie, object_cache, prepare_ares, smoke_ares
else:
    import archive_review, build, meridian_movie, object_cache, prepare_ares, smoke_ares


ROOT = build.ROOT
FPS = 12
OUT = archive_review.OUTPUT.parent


def comparison_views(motion=True):
    views = []
    def pair(shot,pose,desk,pier,seconds=0,moving=False):
        x,y,z,yaw,pitch = pose
        num = len(views)//2
        for enabled in (False,True):
            views.append(dict(id=f"archive-{num:03d}-"+("ci8" if enabled else "fixed"),
                              shot=shot,position=[x,y,z],yaw=yaw,pitch=pitch,animation_time=seconds,
                              desk=desk,pier=pier,transport=enabled,motion=moving))
    desk = (-4.62,0,1.61,223,-9)
    wall = (-4.56,.18,-.16,271,-4)
    aisle = (-3.34,.05,1.47,228,-1)
    wide = (-2.24,.07,.23,274,3)
    pair("Previous camera",desk,4,4)
    pair("Both lit",wall,4,4)
    pair("Desk only",wall,4,0)
    pair("Pier only",wall,0,4)
    pair("Mixed light",wall,1,2)
    pair("Both out",wall,0,0)
    pair("Aisle lit",aisle,4,4)
    pair("Aisle dark",aisle,0,0)
    pair("Floor",(-4.62,0,1.61,202,-27),4,0)
    pair("Moonlight",wide,0,0)
    pair("Oblique",(-5.04,.12,-2.05,300,-6),0,1)
    pair("Relit",wall,4,4)
    if motion:
        # Let the camera settle for the lighting changes at each end.
        keys = [(0,4,4),(9,4,4),(21,0,4),(34,0,4),(46,0,0),(61,0,0),
                (73,4,0),(86,4,0),(99,1,2),(109,4,4),(120,4,4)]
        for f in range(120):
            (a,d0,p0),(b,d1,p1) = next((l,r) for l,r in zip(keys,keys[1:]) if l[0]<=f<r[0])
            t = (f-a)/(b-a)
            u = .5-.5*math.cos(math.pi*min(1,max(0,(min(f,120-f)-6)/42)))
            pose = tuple(a+(b-a)*u for a,b in zip(aisle,wall))
            pair("West archive",pose,round(d0+(d1-d0)*t),round(p0+(p1-p0)*t),f/FPS,True)
    return views


def compare_pixels(left,right):
    with Image.open(left) as a, Image.open(right) as b:
        # Exclude the labels, lamp readouts and everything outside the viewport.
        rect = (0,27,320,192)
        x,y = a.crop(rect).tobytes(),b.crop(rect).tobytes()
    diffs = [abs(l-r) for l,r in zip(x,y)]
    return dict(changed_pixels=sum(any(diffs[i:i+3]) for i in range(0,len(x),3)),
                max_rgb_delta=max(diffs),rgb_rmse=math.sqrt(sum(d*d for d in diffs)/len(diffs)))


def export(report):
    captures = report["captures"]
    OUT.mkdir(exist_ok=True,parents=True)
    pairs = list(zip(captures[::2],captures[1::2],strict=True))
    motion = [a for a,b in pairs if a["view"]["motion"]]
    ff = ["ffmpeg","-loglevel","error","-y"]
    for a,b in pairs:
        if a["view"]["motion"]:
            continue
        name = a["view"]["shot"].lower().replace(" ","-")
        subprocess.run([*ff,"-i",a["image"],"-i",b["image"],"-filter_complex",
                        "hstack,scale=1280:480:flags=neighbor","-frames:v","1",str(OUT/f"{name}.png")],check=True)
    if motion:
        first = Path(motion[0]["image"])
        subprocess.run([*ff,"-framerate",str(2*FPS),"-start_number",str(int(first.stem.split("-")[1])),
                        "-i",str(first.parent/"frame-%04d.png"),"-filter_complex",
                        f"split[a][b];[a]select='not(mod(n,2))',setpts=N/({FPS}*TB)[l];"
                        f"[b]select='mod(n,2)',setpts=N/({FPS}*TB)[r];"
                        "[l][r]hstack=shortest=1,scale=1920:720:flags=neighbor",
                        "-frames:v",str(len(motion)),"-r",str(FPS),"-an","-c:v","libx264","-crf","10",
                        "-pix_fmt","yuv420p","-movflags","+faststart",str(OUT/"Archive.mp4")],check=True)


def run(args):
    motion = not args.stills
    views = comparison_views(motion)
    mode = "motion" if motion else "stills"
    rom = build.build_rom(args.sdk.resolve(),meridian=True,capture=True,archive_compare=mode)
    manifest = json.loads((ROOT/"build"/rom.stem/"build.json").read_bytes())
    if (not manifest["capture"] or not manifest["meridian"] or manifest["archive_compare"]!=mode
            or manifest["rom_sha256"]!=object_cache.digest(rom) or manifest["renderer"]!="t3d"):
        raise ValueError("Archive capture build mismatch")
    object_cache.assert_unchanged(manifest["input_hashes"])
    settings = ROOT/".dev/ares/settings-8mb.bml"
    if not settings.is_file():
        settings = args.ares.parent/"settings.bml"
    lines = settings.read_text(encoding="utf-8-sig").splitlines()
    for key in ("Video/Driver","Audio/Driver"):
        prepare_ares.set_value(lines,key,"None")
    exe = args.ares.resolve()
    emulator_hash = object_cache.digest(exe)
    with tempfile.TemporaryDirectory(dir=ROOT/"build") as staging:
        copy = Path(staging)/"settings.bml"
        copy.write_text("\n".join(lines)+"\n",encoding="utf-8")
        report = smoke_ares.exercise(exe,copy,rom,"meridian-archive",f"DL64 capture_complete views={len(views)}",
                                     args.timeout,manifest["rom_sha256"],provenance={"build_id":manifest["signature"]})
    if report["rom_sha256"]!=manifest["rom_sha256"] or emulator_hash!=object_cache.digest(exe):
        raise ValueError("ROM or emulator changed during capture")
    object_cache.assert_unchanged(manifest["input_hashes"])
    log = ROOT/report["log"]
    frames = meridian_movie.decode(log,len(views),log.parent,full_frame=True)
    with log.open(encoding="ascii",errors="replace") as stream:
        samples = [dict(s.split("=") for s in line.split()[2:]) for line in stream if line.startswith("DL64 archive frame=")]
    captures = []
    comparisons = []
    for i,(view,sample,path) in enumerate(zip(views,samples,frames,strict=True),1):
        if (int(sample["frame"])!=i or any(int(sample[k])!=view[k] for k in ("desk","pier","transport"))
                or bool(int(sample["binds"]))!=view["transport"]):
            raise ValueError(f"Unmatched archive sample {i}")
        captures.append(dict(view=view,image=str(path),sha256=object_cache.digest(path),sample=sample))
        if i%2==0:
            if sample["visibility"]!=samples[i-2]["visibility"]:
                raise ValueError("Transport changed gameplay visibility")
            metrics = compare_pixels(frames[i-2],path)
            if view["desk"]==view["pier"]==4 and metrics["changed_pixels"]:
                raise ValueError(f"Full-power images diverged at frame {i}: {metrics}")
            comparisons.append(metrics)
    if not comparisons[5]["changed_pixels"]:
        raise ValueError("Both archive lamps off had no visible effect")
    report.update(build_id=manifest["signature"],source_sha256=manifest["source_sha256"],ares_sha256=emulator_hash,
                  log_sha256=object_cache.digest(log),captures=captures,comparisons=comparisons,
                  motion_fps=FPS,measurement="Paired RDP framebuffers before VI filtering. Capture timings excluded.")
    archive_review.REPORT.write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8")
    archive_review.write_review(archive_review.REPORT,archive_review.OUTPUT)
    export(report)
    print(f"Captured {len(comparisons)} paired views in {OUT}")


if __name__=="__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--sdk",type=Path,default=Path(os.environ.get("N64_INST","C:/n64-toolchain")))
    cli.add_argument("--ares",type=Path,default=Path(os.environ.get("ARES_EXE",str(
        Path(os.environ.get("LOCALAPPDATA",""))/"ares/ares.exe"))))
    cli.add_argument("--timeout",type=float,default=420)
    cli.add_argument("--stills",action="store_true",help="Capture just the paired diagnostic views")
    run(cli.parse_args())
