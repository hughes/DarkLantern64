"""Compare six watchman lighting treatments at identical Ares camera poses."""
import argparse
import json
import math
import os
from pathlib import Path
import tempfile

if __package__:
    from . import build, meridian_movie, meridian_tour, object_cache, prepare_ares, smoke_ares
else:
    import build, meridian_movie, meridian_tour, object_cache, prepare_ares, smoke_ares


ROOT = build.ROOT
FPS = 15
SHOT_FRAMES = 24
SHOTS = ("West aisle", "Across the floor", "Through the glass")
MODES = {
    "off": "Original lighting",
    "glass": "Stained glass",
    "limbs": "Glass + projected limbs",
    "i4": "Glass + I4 frames",
    "ci8": "Glass + CI8 palette",
    "soft": "Glass + soft projected limbs",
}


def moon_views(stride=1):
    """Track the first leg of the real patrol, advancing four 60 Hz ticks per pose."""
    if type(stride) is not int or stride < 1:
        raise ValueError("Expected a positive integer frame stride")
    views = []
    for frame in range(0,SHOT_FRAMES*len(SHOTS),stride):
        shot,i = divmod(frame,SHOT_FRAMES)
        t = i/(SHOT_FRAMES-1)
        time = (frame+1)/FPS
        z = 2.45-1.16*time
        if shot == 0:
            # Stay west of the shadow so it clears the guard's boots. See
            # the first broad stripe reach the chest, then face and helmet.
            eye = [-3.44-.20*t,1.5-.45*t,z-2.16]
            target = [-2.33,.96,z+.42]
        elif shot == 1:
            # A high crosswise view keeps the feet and the end of the long
            # shadow visible between the piers while the watchman moves.
            eye = [-5.22+.29*t,2.78+.38*t,z-.52+1.52*t]
            target = [-2.48,.58,z+1.18]
        else:
            # Reverse to the lantern side of the walk, facing the second
            # bright shaft. Frame the upper body and the light on the cloth.
            eye = [-1.10-.49*t,1.18+.18*t,z-1.36]
            target = [-2.00,1.25,z]
        x,y,dz = (a-b for a,b in zip(target,eye))
        views.append(dict(id=f"moon-{frame:04d}",shot=SHOTS[shot],animation_time=time,
                          position=[eye[0],eye[1]-1.5,eye[2]],yaw=math.degrees(math.atan2(x,dz)),
                          pitch=math.degrees(math.atan2(y,math.hypot(x,dz))),
                          levels=[0]*12,door_open=False,detail=True,probes=True,escort=None))
    return views


def verify_poses(views,poses,cues,shadows,moon):
    """Require one real patrol pose and six ordered, otherwise unchanged exposures."""
    copies = [dict(view) for view in views for _ in MODES]
    meridian_tour.verify_cues(copies,cues)
    meridian_tour.verify_shadows(copies,shadows,"midnight",False)
    for i,(view,pose) in enumerate(zip(views,poses,strict=True)):
        tick = round(60*view["animation_time"])
        if not pose.startswith(f"DL64 tour frame={i} tick={tick} guard="):
            raise ValueError(f"Unexpected watchman tick at pose {i}")
        guard = [float(x) for x in pose.split()[4][6:].split(",")]
        if len(guard)!=2 or not (abs(guard[0]+2.1)<.001 and
                                 abs(guard[1]-(2.45-1.16*tick/60))<.001):
            raise ValueError(f"Watchman left the west aisle at pose {i}")
        view.update(pose=pose,exposures={})

    for idx,(copy,line) in enumerate(zip(copies,moon,strict=True)):
        i,mode = divmod(idx,len(MODES))
        data = {k:int(v) for k,v in (item.split("=") for item in line.split()[2:])}
        if (data["frame"]!=idx+1 or data["mode"]!=mode or not 0<=data["phase"]<2048
                or not 0<=data["sector"]<8 or not 0<=data["triangles"]<=96
                or (mode<2 and data["triangles"])):
            raise ValueError(f"Unexpected moonlight at exposure {idx+1}")
        current = views[i]
        if not mode:
            current.update(palette=copy["palette"],shadow_strength=copy["shadow_strength"])
        for field in ("key","gate","reads","bytes","errors","panels","pages","lo","hi",
                      "evictions","reloads","resident","fallback"):
            if copy["palette"][field]!=current["palette"][field]:
                raise ValueError(f"Detail changed at exposure {idx+1}")
        label = tuple(MODES)[mode]
        if label in ("ci8","soft"):
            reference = current["exposures"]["i4" if label=="ci8" else "limbs"]
            if (data["sector"],data["phase"])!=(reference["sector"],reference["phase"]):
                raise ValueError(f"Shadow timing changed at pose {i}")
        current["exposures"][label] = data


def export(log,views,output):
    records = {prefix:[] for prefix in ("tour","cue","shadows","moon")}
    with log.open(encoding="ascii",errors="replace") as stream:
        for line in stream:
            if line.startswith("DL64 "):
                key = line.split(" ",2)[1]
                if key in records and line.startswith(f"DL64 {key} frame="):
                    records[key].append(line.strip())
    verify_poses(views,records["tour"],records["cue"],records["shadows"],records["moon"])
    frames = meridian_movie.decode(log,len(views)*len(MODES),output)
    for label in MODES:
        (output/label).mkdir(exist_ok=True)
    for i,view in enumerate(views):
        for mode,label in enumerate(MODES):
            dest = output/label/f"frame-{i+1:04d}.png"
            frames[len(MODES)*i+mode].replace(dest)
            view["exposures"][label]["sha256"] = object_cache.digest(dest)


def run(args):
    views = moon_views(args.stride)
    config = dict(meridian=True,capture=True,meridian_tour=args.stride,meridian_nocturne=True,
                  meridian_trials=True,meridian_procession=True,meridian_moonlab=True,
                  meridian_moon_tour=True,meridian_palette="midnight")
    rom = build.build_rom(args.sdk.resolve(),**config)
    manifest = json.loads((ROOT/"build"/rom.stem/"build.json").read_bytes())
    if (any(manifest[k]!=v for k,v in config.items()) or manifest["renderer"]!="t3d"
            or manifest["meridian_afterglow"] or manifest["meridian_resident"]
            or manifest["rom_sha256"]!=object_cache.digest(rom)):
        raise ValueError("Moonlight capture build mismatch")
    object_cache.assert_unchanged(manifest["input_hashes"])
    exe = args.ares.resolve()
    emulator_hash = object_cache.digest(exe)
    settings = ROOT/".dev/ares/settings-8mb.bml"
    if not settings.is_file():
        settings = exe.parent/"settings.bml"
    lines = settings.read_text(encoding="utf-8-sig").splitlines()
    for key in ("Video/Driver","Audio/Driver"):
        prepare_ares.set_value(lines,key,"None")
    count = len(views)*len(MODES)
    with tempfile.TemporaryDirectory(dir=ROOT/"build") as staging:
        copy = Path(staging)/"settings.bml"
        copy.write_text("\n".join(lines)+"\n",encoding="utf-8")
        result = smoke_ares.exercise(exe,copy,rom,"meridian-moon",f"DL64 capture_complete views={count}",
                                     args.timeout,manifest["rom_sha256"],provenance={"build_id":manifest["signature"]})
    if result["rom_sha256"]!=manifest["rom_sha256"] or emulator_hash!=object_cache.digest(exe):
        raise ValueError("ROM or emulator changed during capture")
    object_cache.assert_unchanged(manifest["input_hashes"])
    log = ROOT/result["log"]
    output = ROOT/"build/lantern-study/meridian"/("moon" if args.stride==1 else f"moon-boards-{args.stride}")
    export(log,views,output)
    result.update(build_id=manifest["signature"],source_sha256=manifest["source_sha256"],
                  ares_sha256=emulator_hash,log_sha256=object_cache.digest(log),views=views,
                  fps=FPS,frame_stride=args.stride,palette=manifest["meridian_palette"],
                  atlas=manifest["meridian_shadow"],glass=manifest["meridian_glass"],
                  measurement="Fixed simulation ticks, offline Ares RDP readback")
    (output/"tour.json").write_text(json.dumps(result,indent=2)+"\n",encoding="utf-8")
    (output/"review.html").write_text(review(views,args.stride),encoding="utf-8")
    print(f"Verified {count} frames in {output}")


def review(views,stride):
    data = dict(modes=MODES,shots=[v["shot"] for v in views],fps=FPS,stride=stride)
    return REVIEW.replace("{{data}}",json.dumps(data))


REVIEW = """<!doctype html>
<html lang="en">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Meridian · A moonlit patrol</title>
<style>
* {box-sizing:border-box}
body {margin:0; background:radial-gradient(ellipse at 35% 0%,#18283b,#090f19 80%);
      color:#e9ecf5; font:15px/1.45 system-ui,sans-serif; min-height:100vh}
main {max-width:1350px; padding:clamp(18px,4vw,48px) clamp(12px,3vw,32px); margin:auto}
small {text-transform:uppercase; letter-spacing:.18em; color:#e8c184; font-size:11px}
h1 {font:normal clamp(32px,4vw,50px)/1.2 Georgia,serif; margin:10px 0 6px}
p {color:#b6c5d9; margin:8px 0}
section {display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:12px; margin:24px 0 16px}
figure {margin:0; min-width:0}
figure div {overflow:hidden}
img {display:block; width:100%; height:auto; aspect-ratio:320/165; background:#060a12; image-rendering:pixelated}
section.zoom img {transform:scale(2); transform-origin:50% 100%}
section.zoom.across img {transform-origin:50% 75%}
select,button {background:#152334; border:1px solid #435775; color:#e0e9f5;
               min-height:40px; padding:6px 14px; font:inherit; cursor:pointer}
select {width:100%; color:#ffe0aa; height:44px; border-radius:3px 3px 0 0}
button {border-radius:3px}
button:hover,select:hover {background:#213852}
#play,#zoom[aria-pressed=true] {background:#ebc890; color:#141c28}
#play {width:84px}
nav,footer,#chapters {display:flex; align-items:center; gap:8px; flex-wrap:wrap}
input {flex:1; min-width:80px; accent-color:#efcb92; cursor:pointer}
footer {justify-content:space-between; font-variant-numeric:tabular-nums; margin-bottom:20px}
#chapters button {font-size:13px; background:none; border:0; border-bottom:2px solid transparent;
                  color:#adc1db; padding:5px 8px}
#chapters button[aria-current=true] {border-color:#efcb92; color:#efcb92}
output {color:#e3c799}
@media(max-width:720px) {
 section {grid-template-columns:1fr; margin-top:12px}
 body {font-size:13px} select {height:36px} #chapters {gap:2px}
}
</style>
<main>
<small>Meridian &nbsp; / &nbsp; Midnight &nbsp; / &nbsp; Ares capture</small>
<h1>A moonlit patrol</h1>
<p>The same walk through the rose window’s light, filmed six ways. Select a treatment above each view.</p>
<section>
<figure><select aria-label="Left treatment"></select><div><img alt="Left watchman comparison"></div></figure>
<figure><select aria-label="Right treatment"></select><div><img alt="Right watchman comparison"></div></figure>
</section>
<nav aria-label="Playback controls">
<button id="play">Play</button>
<button id="back" aria-label="Previous pose">←</button>
<input type="range" min="0" step="1" aria-label="Patrol pose">
<button id="next" aria-label="Next pose">→</button>
<button id="zoom" aria-pressed="false">Floor ×2</button>
</nav>
<footer><div id="chapters"></div><output></output></footer>
<p>Pause on the floor shot and compare the edges near the boots and the helmet’s shadow.
The soft version adds a blue-violet tint and widens the penumbra as each limb rises above the floor.</p>
<p>For a precomputed shadow, I4 selects a new silhouette each step.
CI8 keeps one texture per heading and animates its opacity palette.</p>
<p>Each panel shows the game’s 320 × 165 viewport. The simulation pauses for every comparison.
Playback speed is independent of gameplay performance.</p>
</main>
<script>
const data = {{data}};
const slider = document.querySelector("input"), play = document.querySelector("#play");
const menus = [...document.querySelectorAll("select")], imgs = document.querySelectorAll("img");
const panels = document.querySelector("section"), zoom = document.querySelector("#zoom");
const count = data.shots.length;
slider.max = count-1;
const frames = {};
for (const [id,label] of Object.entries(data.modes)) {
    for (const menu of menus) menu.add(new Option(label,id));
    frames[id] = Array.from({length:count}, (_,i) => {
        const image = new Image();
        image.src = id+"/frame-"+String(i+1).padStart(4,"0")+".png";
        return image;
    });
}
menus[0].value = "limbs";
menus[1].value = "soft";
zoom.onclick = () => zoom.setAttribute("aria-pressed",panels.classList.toggle("zoom"));
const chapters = [...new Set(data.shots)].map(name => {
    const button = document.createElement("button");
    button.textContent = name;
    button.onclick = () => { pause(); show(data.shots.indexOf(name)); };
    document.querySelector("#chapters").append(button);
    return button;
});
let timer;
function show(index) {
    slider.value = index;
    panels.classList.toggle("across",data.shots[index] === "Across the floor");
    menus.forEach((menu,i) => { imgs[i].src = frames[menu.value][index].src; });
    for (const chapter of chapters) {
        chapter.setAttribute("aria-current",chapter.textContent === data.shots[index]);
    }
    document.querySelector("output").textContent =
        "Pose "+(index+1)+" / "+count+"  ·  "+((index*data.stride+1)/data.fps).toFixed(2)+" s";
}
function pause() {
    clearInterval(timer);
    timer = null;
    play.textContent = "Play";
}
function step(n) { show((Number(slider.value)+count+n)%count); }
play.onclick = () => {
    if (timer) return pause();
    timer = setInterval(() => step(1),1000*data.stride/data.fps);
    play.textContent = "Pause";
};
for (const menu of menus) menu.onchange = () => show(Number(slider.value));
slider.oninput = () => { pause(); show(Number(slider.value)); };
document.querySelector("#back").onclick = () => { pause(); step(-1); };
document.querySelector("#next").onclick = () => { pause(); step(1); };
document.addEventListener("keydown", event => {
    if (event.target.matches("input,select") || !["ArrowLeft","ArrowRight"].includes(event.key)) return;
    event.preventDefault();
    pause();
    step(event.key === "ArrowRight" ? 1 : -1);
});
show(Math.floor(count/2));
</script>
</html>
"""


if __name__=="__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--sdk",type=Path,default=Path(os.environ.get("N64_INST","C:/n64-toolchain")))
    cli.add_argument("--ares",type=Path,default=Path(os.environ.get("ARES_EXE",str(
        Path(os.environ.get("LOCALAPPDATA",""))/"ares/ares.exe"))))
    cli.add_argument("--timeout",type=float,default=1200)
    cli.add_argument("--stride",type=int,choices=(1,12,24),default=1,help="12 or 24 for sparse storyboards")
    run(cli.parse_args())
