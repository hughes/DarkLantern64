"""Record a HUD-free tour of the playable Meridian scene from Ares framebuffers."""
import argparse
import json
import math
import os
from pathlib import Path
import subprocess
import tempfile

if __package__:
    from . import build, meridian_movie, meridian_nocturne, object_cache, prepare_ares, smoke_ares
else:
    import build, meridian_movie, meridian_nocturne, object_cache, prepare_ares, smoke_ares

ROOT = build.ROOT
FPS = 30
# Times are in seconds. Coordinates use the game's Y-up metre convention.
# Each shot has start/end eye positions and start/end focus positions.
SHOTS = [
    ("Procession", 5, (-.5,1.04,10.05), (.68,1.72,4.69), (0,2.6,-2.2), (-.32,3.27,-2.95)),
    ("West archive", 3, (-4.37,1.66,1.38), (-5.19,1.22,-.56), (-6.23,1.03,.21), (-6.22,1.06,-.13)),
    ("High walk", 2.5, (4.34,5.65,-6.38), (3.53,5.01,-5.61), (-.64,.42,-1.97), (.19,.66,-1.41)),
    ("Watch", 3.5, (.08,1.44,-5.64), (1.62,.94,-5.75), (-2.05,.96,-3.44), (-.57,.94,-4.48)),
    ("The sun", 3.5, (-1.39,1.36,.61), (1.08,1.9,1.01), (.0,1.83,-1.2), (-.05,1.96,-1.42)),
    ("Lunar hours", 3.5, (-2.37,1.45,-4.98), (-.83,2.08,-4.95), (.86,2.24,2.11), (.26,2.11,2.67)),
    ("Garnet", 2.5, (7.17,5.05,-5.42), (7.32,4.72,-6.72), (6.41,4.55,-6.57), (6.39,4.56,-6.38)),
    ("Star rose", 5, (2.84,2.41,-1.64), (3.06,1.11,2.32), (-.06,6.29,-8.96), (-1.39,2.83,-3.38)),
]


def mix(a,b,t):
    return [x+(y-x)*t for x,y in zip(a,b)]


def tour_views(stride=1):
    views = []
    frame = 0
    for name, seconds, start, end, look, finish in SHOTS:
        n = round(seconds*FPS)
        for i in range(n):
            if frame%stride == 0:
                t = (i+.5)/n
                # Maintain velocity while tracking the watchman's stride.
                u = t if name == "Watch" else .48*t+.52*t*t*(3-2*t)
                eye = mix(start,end,u)
                target = mix(look,finish,u)
                if name == "The sun":
                    eye[2] += .43*math.sin(math.pi*t)
                x,y,z = [a-b for a,b in zip(target,eye)]
                views.append(dict(id=f"tour-{frame:04d}", shot=name,
                                  position=[eye[0],eye[1]-1.5,eye[2]],
                                  yaw=math.degrees(math.atan2(x,z)),
                                  pitch=math.degrees(math.atan2(y,math.hypot(x,z))),
                                  animation_time=frame/FPS))
            frame += 1
    return views


def verify_cues(views,lines):
    reads=0
    previous_mask=0
    disabled_frames=0
    for i,(view,line) in enumerate(zip(views,lines,strict=True),1):
        cue = dict(t.split("=") for t in line.split()[2:])
        key = 0
        for power in view["levels"]:
            key = key*5+power
        if (int(cue["frame"])!=i or int(cue["key"])!=key+1 or
                int(cue.get("gate",0))!=view.get("door_open",False) or int(cue.get("errors",0)) or
                not 0<=int(cue["evals"])<=int(cue["binds"]) or
                (int(cue["binds"])==0 and int(cue.get("pages",0))==0)):
            raise ValueError(f"Unexpected chamber lighting at frame {i}")
        view["palette"] = {k:int(v) for k,v in cue.items()}
        if "lo" in cue:
            stats=view["palette"]
            mask=stats["lo"]+(stats["hi"]<<32)
            cut=i==1 or views[i-2]["shot"]!=view["shot"]
            # A disabled view can only finish fading previously drawn pages.
            # A cold view or scripted cut has no outgoing detail.
            disabled_frames=0 if view.get("detail",True) else disabled_frames+1
            if (mask>>44 or mask.bit_count()>4 or stats["resident"]>128 or
                    bool(mask)!=bool(stats["pages"]) or stats["bytes"]!=3072*stats["reads"] or
                    not 0<=stats["reads"]-reads<=(64 if cut else 2) or
                    (disabled_frames and (stats["reads"]!=reads or mask & ~previous_mask or
                                          (mask and (cut or disabled_frames>=12))))):
                raise ValueError(f"Unexpected chamber streaming at frame {i}")
            previous_mask=mask
            reads=stats["reads"]


def verify_pairs(views,cues,glows,brass=False):
    pairs=[dict(view) for view in views for _ in range(2)]
    verify_cues(pairs,cues)
    for i,(exposure,line) in enumerate(zip(pairs,glows,strict=True),1):
        glow={k:int(v) for k,v in (item.split("=") for item in line.split()[2:])}
        mask=31 if brass or i%2==0 else 0
        if (glow["frame"]!=i or glow["mask"]!=mask or glow["effects"]&~mask
                or not 0<=glow["sprites"]<=72 or bool(glow["sprites"])!=bool(glow["effects"])):
            raise ValueError(f"Unexpected bloom at exposure {i}")
        if brass:
            enabled=int(i%2==0)
            if glow.get("metal")!=enabled or glow.get("draws")!=3*enabled:
                raise ValueError(f"Unexpected metal at exposure {i}")
            if not enabled:
                reference=glow
            elif any(glow[k]!=reference[k] for k in ("effects","sprites","mask")):
                raise ValueError(f"Bloom changed between brass exposures at frame {i//2}")
        if i%2==0:
            on,off=exposure["palette"],pairs[i-2]["palette"]
            if any(on[k]!=off[k] for k in ("lo","hi","pages","reads","bytes","gate","key","panels","resident",
                                           "evictions","reloads","fallback","errors")):
                raise ValueError(f"Detail changed between exposures at frame {i//2}")
            views[i//2-1].update(palette=on,baseline=off,glow=glow)


def verify_shadows(views,lines,palette,paired):
    """Check both exposures against the actual lamp cues, including each fade."""
    exposures=2 if paired else 1
    expected=(view for view in views for _ in range(exposures))
    for i,(view,line) in enumerate(zip(expected,lines,strict=True),1):
        strength=4-max(view["levels"])
        if line.strip()!=f"DL64 shadows frame={i} palette={build.MERIDIAN_PALETTES[palette]} strength={strength}":
            raise ValueError(f"Unexpected shadow palette at exposure {i}")
        view["shadow_strength"]=strength


def verify_vigil(views,lines):
    for i,(view,line) in enumerate(zip(views,lines,strict=True),1):
        row={k:int(v) for k,v in (part.split("=") for part in line.split()[2:])}
        if (row["frame"]!=i or row["mode"]!=5 or row["bloom"]!=31 or
                row["dust"]!=1 or row["brass"]!=1 or row["glass"] not in (0,1) or
                not 0<=row["triangles"]<=24 or row["triangles"]%2):
            raise ValueError(f"Unexpected gameplay effects at exposure {i}")
        if view["shot"]=="Penumbra" and (not row["glass"] or not row["triangles"]):
            raise ValueError(f"Missing watchman lighting at exposure {i}")
        view["window"]=row


def verify_listen(views):
    """Check the staged stop and lantern lift against the ROM's logged poses."""
    frames = 432  # 14.4 seconds at 30 fps.
    stride = next((s for s in (1,12,24) if len(views)*s==frames),None)
    if not stride:
        raise ValueError("Incomplete listening patrol")
    # At stride 24, the last wide view is at 5.6 s and the first shoulder
    # view is at 6.4 s. A full take must cut at exactly 6 s.
    cut = math.ceil(6*FPS/stride)
    lift = math.ceil(192/stride)  # First fully raised sample at 6.4 s.
    if views[cut]["shot"]==views[cut-1]["shot"] or views[cut]["shot"]!=views[lift]["shot"]:
        raise ValueError("Missing shoulder cut during lantern lift")
    raised = []
    for i,view in enumerate(views):
        tick = 2*i*stride
        prefix = f"DL64 tour frame={i} tick={tick} "
        pose = view["pose"]
        if not pose.startswith(prefix) or not math.isclose(view["animation_time"]*60,tick):
            raise ValueError(f"Unexpected listening patrol tick at frame {i}")
        try:
            fields = dict(pair.split("=") for pair in pose[len(prefix):].split())
            x,z = map(float,fields["guard"].split(","))
            hx,hy,hz = map(float,fields["hand"].split(","))
            lx,ly,lz = map(float,fields["lamp"].split(","))
        except (KeyError,ValueError) as error:
            raise ValueError(f"Malformed listening patrol pose at frame {i}") from error
        if not all(map(math.isfinite,(x,z,hx,hy,hz,lx,ly,lz))):
            raise ValueError(f"Nonfinite listening patrol pose at frame {i}")
        if abs(hy-ly-.337)>.002 or math.hypot(hx-lx,hz-lz)>.2:
            raise ValueError(f"Lantern detached from grip at frame {i}")
        if 264<=tick<=648 and math.hypot(x+2.1,z-.05)>.002:
            raise ValueError(f"Watchman moved during the listening stop at frame {i}")
        if 384<=tick<=552:
            if hy<=1.50:
                raise ValueError(f"Lantern lift too low at frame {i}")
            raised.append(hy)
        if (tick<=240 or tick>=696) and not .75<hy<1.15:
            raise ValueError(f"Unexpected walking grip height at frame {i}")
        if i==0:
            start_z = z
    if start_z-.05<1 or .05-z<1:
        raise ValueError("Watchman must approach the stop and resume walking")
    return dict(shoulder_cut_tick=2*cut*stride,raised_samples=len(raised),
                min_raised_grip_m=min(raised),max_raised_grip_m=max(raised),
                resumed_distance_m=.05-z)


def run(args, *, meridian_hybrid=False, build_tag=None, output_dir=None):
    if args.resident and not args.procession:
        raise ValueError("--resident requires --procession")
    patrol = getattr(args,"patrol",None)
    if patrol:
        args.vigil=True
    views = meridian_nocturne.nocturne_views(args.stride) if args.nocturne else tour_views(args.stride)
    if args.vigil:
        if __package__:
            from .meridian_vigil import patrol_views, vigil_views
        else:
            from meridian_vigil import patrol_views, vigil_views
        views=patrol_views(args.stride,patrol) if patrol else vigil_views(args.stride)
        args.procession=args.trials=args.nocturne=True
        args.palette="midnight"
    elif args.afterglow:
        if __package__:
            from . import meridian_afterglow, meridian_comparison
        else:
            import meridian_afterglow, meridian_comparison
        views=meridian_afterglow.afterglow_views(args.stride)
        if args.brass:
            if __package__:
                from .meridian_brass import brass_views
            else:
                from meridian_brass import brass_views
            views=brass_views(args.stride)
        args.procession=args.trials=args.nocturne=True
    elif args.procession:
        if __package__:
            from .meridian_procession import procession_views
        else:
            from meridian_procession import procession_views
        views = procession_views(args.stride)
        if args.resident:
            for view in views:
                view["detail"]=False
        args.nocturne = args.trials = True
    elif args.trials:
        if __package__:
            from .meridian_trials import trial_views
        else:
            from meridian_trials import trial_views
        views = trial_views(args.stride)
        args.nocturne = True
    rom = build.build_rom(args.sdk.resolve(),meridian=True,capture=True,meridian_tour=args.stride,
                          meridian_nocturne=args.nocturne,meridian_trials=args.trials,
                          meridian_procession=args.procession,meridian_resident=args.resident,
                          meridian_afterglow=args.afterglow,meridian_brass=args.brass,
                          meridian_palette=args.palette,meridian_vigil=args.vigil,meridian_patrol=patrol,
                          meridian_hybrid=meridian_hybrid,build_tag=build_tag)
    manifest = json.loads((ROOT/"build"/rom.stem/"build.json").read_bytes())
    if (not manifest["capture"] or not manifest["meridian"] or manifest["meridian_tour"] != args.stride
            or manifest.get("meridian_hybrid",False)!=meridian_hybrid or manifest.get("build_tag")!=build_tag
            or manifest["meridian_nocturne"]!=args.nocturne or manifest["meridian_trials"]!=args.trials
            or manifest["meridian_procession"]!=args.procession or manifest["meridian_resident"]!=args.resident
            or manifest["meridian_afterglow"]!=args.afterglow
            or manifest["meridian_brass"]!=args.brass or manifest["meridian_vigil"]!=args.vigil
            or manifest.get("meridian_patrol")!=patrol
            or manifest["meridian_cameras"]["count"]!=len(views)
            or (args.vigil and (not manifest["meridian_glass"] or not manifest["meridian_soft_limbs"]
                                or manifest["meridian_shadow"] is not None))
            or manifest.get("meridian_palette","original")!=args.palette
            or manifest["rom_sha256"] != object_cache.digest(rom) or manifest["renderer"] != "t3d"):
        raise ValueError("Meridian tour build mismatch")
    object_cache.assert_unchanged(manifest["input_hashes"])
    settings = ROOT/".dev/ares/settings-8mb.bml"
    if not settings.is_file():
        settings = args.ares.parent/"settings.bml"
    lines = settings.read_text(encoding="utf-8-sig").splitlines()
    for key in ("Video/Driver","Audio/Driver"):
        prepare_ares.set_value(lines,key,"None")
    exe = args.ares.resolve()
    count=len(views)*(2 if args.afterglow else 1)
    emulator_hash = object_cache.digest(exe)
    with tempfile.TemporaryDirectory(dir=ROOT/"build") as staging:
        copy = Path(staging)/"settings.bml"
        copy.write_text("\n".join(lines)+"\n",encoding="utf-8")
        result = smoke_ares.exercise(exe,copy,rom,"meridian-tour",f"DL64 capture_complete views={count}",
                                     args.timeout,manifest["rom_sha256"],provenance={"build_id":manifest["signature"]})
    if result["rom_sha256"] != manifest["rom_sha256"] or emulator_hash != object_cache.digest(exe):
        raise ValueError("ROM or emulator changed during capture")
    object_cache.assert_unchanged(manifest["input_hashes"])
    log = ROOT/result["log"]
    output = ROOT/"build/lantern-study/meridian"/("tour" if args.stride==1 else f"boards-{args.stride}")
    if args.nocturne:
        output = output.with_name("nocturne" if args.stride==1 else f"nocturne-boards-{args.stride}")
    if args.trials:
        output = output.with_name("trials" if args.stride==1 else f"trials-boards-{args.stride}")
    if args.procession:
        name=(f"patrol-{patrol}" if patrol else "vigil" if args.vigil else "brass" if args.brass
              else "afterglow" if args.afterglow else "resident" if args.resident else "procession")
        output=output.with_name(name if args.stride==1 else f"{name}-boards-{args.stride}")
    if args.palette!="original":
        output=output.with_name(output.name+"-"+args.palette)
        with log.open(encoding="ascii",errors="replace") as stream:
            verify_shadows(views,(s for s in stream if s.startswith("DL64 shadows ")),args.palette,args.afterglow)
    if args.vigil:
        with log.open(encoding="ascii",errors="replace") as stream:
            verify_vigil(views,(s for s in stream if s.startswith("DL64 vigil ")))
    if output_dir is not None:
        output = Path(output_dir)
    frames = meridian_movie.decode(log,count,output)
    with log.open(encoding="utf-8",errors="replace") as stream:
        poses = [line.strip() for line in stream if line.startswith("DL64 tour frame=")]
    if args.nocturne:
        with log.open(encoding="ascii",errors="replace") as stream:
            cues=[line for line in stream if line.startswith("DL64 cue frame=")]
        if args.afterglow:
            with log.open(encoding="ascii",errors="replace") as stream:
                verify_pairs(views,cues,(line for line in stream if line.startswith("DL64 glow frame=")),args.brass)
            for label in ("off","on"):
                (output/label).mkdir(exist_ok=True)
            paired=[]
            for i,view in enumerate(views):
                for side,label in enumerate(("off","on")):
                    dest=output/label/f"frame-{i+1:04d}.png"
                    frames[2*i+side].replace(dest)
                    if side:paired.append(dest)
                    else:view["off_sha256"]=object_cache.digest(dest)
            frames=paired
        else:
            verify_cues(views,cues)
    for i,(view,pose,path) in enumerate(zip(views,poses,frames,strict=True)):
        if not pose.startswith(f"DL64 tour frame={i} tick={2*i*args.stride} "):
            raise ValueError("Unexpected tour simulation tick")
        view.update(pose=pose,sha256=object_cache.digest(path))
    if patrol=="listen":
        result["listen"] = verify_listen(views)
    if args.stride==1 and args.afterglow:
        meridian_comparison.encode(output,len(views),brass=args.brass)
        movie=output/("Armillary.mp4" if args.brass else "Afterglow.mp4")
        comparison=output/"Comparison.mp4"
        result.update(movie=str(movie),movie_sha256=object_cache.digest(movie),
                      comparison=str(comparison),comparison_sha256=object_cache.digest(comparison))
    elif args.stride==1:
        movie = output/(f"Patrol-{patrol}.mp4" if patrol else "Vigil.mp4" if args.vigil else
                        "Resident.mp4" if args.resident else "Procession.mp4" if args.procession else
                        "Passage.mp4" if args.trials else "Nocturne.mp4" if args.nocturne else "Meridian.mp4")
        # Only enlarge the actual 320x165 game viewport. No frame interpolation.
        filters = ("scale=1280:660:flags=neighbor,pad=1280:720:0:30:black,"
                   f"fade=in:0:12,fade=out:{len(frames)-20}:19")
        subprocess.run(["ffmpeg","-loglevel","error","-y","-framerate",str(FPS),"-start_number","1",
                        "-i",str(output/"frame-%04d.png"),"-frames:v",str(len(frames)),"-an",
                        "-vf",filters,"-c:v","libx264","-crf","11","-preset","fast","-pix_fmt","yuv420p",
                        "-movflags","+faststart",str(movie)],check=True)
        result.update(movie=str(movie),movie_sha256=object_cache.digest(movie))
    result.update(build_id=manifest["signature"],source_sha256=manifest["source_sha256"],
                  ares_sha256=emulator_hash,log_sha256=object_cache.digest(log),views=views,
                  frame_stride=args.stride,fps=FPS,palette=args.palette,
                  measurement="Fixed simulation ticks, offline RDP readback")
    (output/"tour.json").write_text(json.dumps(result,indent=2)+"\n",encoding="utf-8")
    print(f"Verified {count} frames in {output}")
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--sdk",type=Path,default=Path(os.environ.get("N64_INST","C:/n64-toolchain")))
    cli.add_argument("--ares",type=Path,default=Path(os.environ.get("ARES_EXE",str(
        Path(os.environ.get("LOCALAPPDATA",""))/"ares/ares.exe"))))
    cli.add_argument("--timeout",type=float,default=1200)
    modes = cli.add_mutually_exclusive_group()
    modes.add_argument("--vigil",action="store_true",help="Tour the chamber with Midnight, stained glass and soft shadows")
    modes.add_argument("--patrol",nargs="?",choices=("tracking","fixed","listen"),const="tracking",
                       help="Follow the watchman, watch from the west aisle, or film his lantern lift")
    modes.add_argument("--nocturne",action="store_true",help="Tour the chamber as all twelve lamps go out and return")
    modes.add_argument("--trials",action="store_true",help="Record lamp, texture streaming and gate trials")
    modes.add_argument("--procession",action="store_true",help="Tour all sides of the chamber with CI8 detail")
    modes.add_argument("--afterglow",action="store_true",help="Record paired bloom exposures and an illuminated tour")
    modes.add_argument("--brass",action="store_true",help="Orbit the armillary with bloom fixed and compare polished brass")
    cli.add_argument("--resident",action="store_true",help="Repeat Procession with only the resident textures")
    cli.add_argument("--palette",choices=tuple(build.MERIDIAN_PALETTES),default="original",
                     help="Shadow treatment for --nocturne, --trials or --afterglow cutscenes")
    cli.add_argument("--stride",type=int,choices=(1,12,24),default=1,help="12 or 24 for sparse storyboards")
    opts=cli.parse_args()
    if opts.palette!="original" and not (opts.nocturne or opts.trials or opts.afterglow
                                         or ((opts.vigil or opts.patrol) and opts.palette=="midnight")):
        cli.error("--palette requires --nocturne, --trials or --afterglow. Vigil and Patrol use Midnight.")
    if opts.brass:
        opts.afterglow=True
    run(opts)
