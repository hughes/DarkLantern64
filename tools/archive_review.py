"""Make a self-contained, synchronized viewer for the paired archive captures."""
import argparse
import base64
import hashlib
from io import BytesIO
import json
import math
from pathlib import Path

from PIL import Image


BUILD = Path(__file__).resolve().parents[1] / "build"
REPORT = BUILD / "scenes/meridian/captures-archive.json"
OUTPUT = BUILD / "lantern-study/meridian/archive/index.html"


def _png(capture):
    path = Path(capture["image"])
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != capture.get("sha256"):
        raise ValueError(f"Capture SHA-256 mismatch for {path.name}")
    with Image.open(BytesIO(raw), formats=["PNG"]) as image:
        if image.size != (320, 240) or image.mode != "RGB" or image.is_animated:
            raise ValueError(f"Expected one 320×240 RGB framebuffer in {path.name}")
        image.verify()
    return "data:image/png;base64," + base64.b64encode(raw).decode("ascii")


def _frames(captures):
    if not isinstance(captures, list) or not captures or len(captures) % 2:
        raise ValueError("Expected complete pairs of archive captures")
    seen = set()
    for i in range(0, len(captures), 2):
        left, right = captures[i:i+2]
        label = f"Archive pair {i//2+1}"
        views = []
        for capture, transport in ((left, False), (right, True)):
            view = capture.get("view") if isinstance(capture, dict) else None
            if not isinstance(view, dict) or view.get("transport") is not transport:
                raise ValueError(f"{label} requires original bake followed by CI8 relighting")
            ident = view.get("id")
            if not isinstance(ident, str) or not ident.strip() or ident.casefold() in seen:
                raise ValueError(f"{label} has a missing or duplicate capture ID")
            seen.add(ident.casefold())
            if not isinstance(view.get("shot"), str) or not view["shot"].strip():
                raise ValueError(f"{label} needs a shot name")
            if type(view.get("motion", False)) is not bool:
                raise ValueError(f"{label} needs a Boolean motion flag")
            for lamp in ("desk", "pier"):
                if type(view.get(lamp)) is not int or not 0 <= view[lamp] <= 4:
                    raise ValueError(f"{label} needs an integer {lamp} level from 0 to 4")
            pos = view.get("position")
            if (not isinstance(pos, list) or len(pos) != 3
                    or any(type(v) not in (int, float) or not math.isfinite(v)
                           for v in pos + [view.get("yaw"), view.get("pitch"), view.get("animation_time")])):
                raise ValueError(f"{label} has invalid camera or animation data")
            views.append({k: v for k, v in view.items() if k not in ("id", "transport")})
        if views[0] != views[1]:
            raise ValueError(f"{label} has mismatched views")
        view = views[0]
        yield dict(shot=view["shot"], desk=view["desk"]*25, pier=view["pier"]*25,
                   motion=view.get("motion", False), original=_png(left), relit=_png(right))


def write_review(report_path: Path, output: Path) -> Path:
    """Validate every pair before replacing the review. Keep original PNG bytes."""
    raw = report_path.read_bytes()
    report = json.loads(raw)
    if report.get("passed", True) is not True or report.get("status", "complete") != "complete":
        raise ValueError("Expected a completed archive capture run")
    payload = dict(frames=list(_frames(report.get("captures"))),
                   report=hashlib.sha256(raw).hexdigest(), rom=report.get("rom_sha256"))
    # Keep arbitrary shot labels inside the JSON script element, including
    # literal closing tags. The viewer inserts text with textContent only.
    encoded = json.dumps(payload, separators=(",", ":")).replace("<", r"\u003c")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(HTML.replace("__CAPTURES__", encoded), encoding="utf-8")
    return output


HTML = """<!doctype html>
<html lang="en">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'; script-src 'unsafe-inline'">
<title>Archive lighting · Meridian Chamber</title>
<style>
*{box-sizing:border-box}
:root{color-scheme:dark;--ink:#f4ead6;--gold:#f1c47d;--quiet:#afbbc1;--rule:#354047}
body{margin:0;background:#101518;color:var(--ink);font:15px/1.45 system-ui,sans-serif;font-variant-numeric:tabular-nums}
main{width:min(1296px,96%,max(800px,171vh));margin:0 auto;padding:24px 0 40px}
header,.bar,.levels,.controls,figcaption,footer{display:flex;align-items:center;gap:12px}
header,.bar,footer{justify-content:space-between;flex-wrap:wrap}
header{padding-bottom:16px;border-bottom:1px solid var(--rule)}
h1,h2,p,figure{margin:0}
h1,h2{font:400 clamp(26px,3.2vw,40px)/1.15 Georgia,serif}
h2{font-size:23px}
small,footer,.note{color:var(--quiet);font-size:13px}
header small,figcaption span{color:var(--gold);font-size:11px;letter-spacing:.14em;text-transform:uppercase}
header p{max-width:44ch}
.bar{padding:14px 0;gap:8px}
.levels{gap:22px;color:var(--quiet)}
.levels b{display:inline-block;min-width:5ch;text-align:right;color:var(--gold)}
.pair{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px}
figcaption{background:#20292e;padding:9px 14px;border-top:2px solid #768e9f;font-weight:600}
figure+figure figcaption{border-color:var(--gold)}
img{display:block;width:100%;height:auto;image-rendering:pixelated}
.plate{background:#080a0b;aspect-ratio:4/3}
.controls{padding:14px 0;border-bottom:1px solid var(--rule);flex-wrap:wrap;gap:8px}
button{background:#222c32;color:var(--ink);font:inherit;border:1px solid #3f4a51;border-radius:6px;
       padding:8px 14px;cursor:pointer;min-height:42px}
button:hover,button[aria-current=true]{background:#3b3227;border-color:var(--gold)}
button:focus-visible,input:focus-visible{outline:2px solid var(--gold);outline-offset:3px}
button:disabled{opacity:.48;cursor:default}
#play{color:#161a1c;background:var(--gold);min-width:126px;font-weight:650}
input{flex:1;min-width:100px;accent-color:var(--gold);cursor:pointer}
output{min-width:15ch;text-align:right}
#stills{margin:20px 0}
#choices{display:grid;grid-template-columns:repeat(auto-fill,minmax(224px,1fr));gap:8px;margin-top:12px}
#choices button{display:flex;align-items:center;gap:12px;padding:6px;text-align:left}
#choices img{width:72px}
#choices small{display:block}
footer{margin-top:16px}
details{font-size:12px;color:var(--quiet);overflow-wrap:anywhere;margin-top:12px}
summary{cursor:pointer;width:fit-content}
code{display:block;padding:3px 0}
[hidden]{display:none!important}
@media(max-width:700px){
 main{padding-top:12px}.pair{gap:6px}header p{max-width:none}.levels{gap:10px;font-size:13px}
 figcaption{font-size:13px;padding:6px;gap:6px}figcaption span{display:none}
 input{order:1;flex-basis:100%}output{margin-left:auto;font-size:13px;min-width:0}
 #choices{grid-template-columns:1fr 1fr}#choices button{display:block;padding:8px}#choices img{width:100%;margin-bottom:6px}
 #choices small{font-size:11px}button{padding:6px 10px}#play{min-width:0}
}
</style>
<main>
<header>
 <div><small>✦ &nbsp; DarkLantern64 &nbsp;/&nbsp; Meridian Chamber</small><h1>Archive lighting</h1></div>
 <p class="note">Compare the receiver textures at the same camera pose. Both panels use the same lamp settings on props.</p>
</header>
<div class="bar">
 <h2 id="shot"></h2>
 <div class="levels"><span>Desk lamp <b id="desk"></b></span><span>Pier lamp <b id="pier"></b></span></div>
</div>
<div class="pair">
 <figure><figcaption><span>A</span> Original bake</figcaption><div class="plate" id="original"></div></figure>
 <figure><figcaption><span>B</span> CI8 relighting</figcaption><div class="plate" id="relit"></div></figure>
</div>
<div class="controls" role="group" aria-label="Synchronized playback">
 <button id="play">Play motion</button>
 <button id="prev" aria-label="Previous frame" title="Previous frame (←)">←</button>
 <button id="next" aria-label="Next frame" title="Next frame (→)">→</button>
 <input type="range" aria-label="Frame" id="slider" min="1" step="1">
 <output for="slider" id="counter"></output>
</div>
<section id="stills"><h2>Still frames</h2><div id="choices"></div></section>
<footer>
 <span>Ares · 320 × 240 · Raw framebuffer before VI filtering</span>
 <span id="rate">Playback at 12 fps · Use the arrow keys to step</span>
</footer>
<details><summary>Capture identity</summary><code id="rom"></code><code id="report"></code></details>
<noscript>Enable JavaScript to compare the embedded captures.</noscript>
</main>
<script type="application/json" id="captures">__CAPTURES__</script>
<script>
const el = id => document.getElementById(id);
const data = JSON.parse(el('captures').textContent);
const stills = data.frames.filter(f => !f.motion);
const motion = data.frames.filter(f => f.motion);
const slider = el('slider'), play = el('play');
let track = motion.length ? motion : stills, index = 0, timer;
function image(src, alt) {
  const img = new Image(320, 240);
  img.alt = alt;
  img.src = src;
  return img;
}
for (const f of data.frames) {
  f.left = image(f.original, f.shot + ' · Original bake');
  f.right = image(f.relit, f.shot + ' · CI8 relighting');
}
function show(i) {
  index = (i + track.length) % track.length;
  const f = track[index];
  el('original').replaceChildren(f.left);
  el('relit').replaceChildren(f.right);
  el('shot').textContent = f.shot;
  el('desk').textContent = f.desk + '%';
  el('pier').textContent = f.pier + '%';
  el('counter').textContent = (f.motion ? 'Motion ' : 'Still ') + (index+1) + ' / ' + track.length;
  slider.max = track.length;
  slider.value = index+1;
  slider.disabled = el('prev').disabled = el('next').disabled = track.length < 2;
  for (const still of stills) still.button.setAttribute('aria-current', String(f === still));
}
function pause() {
  clearInterval(timer);
  timer = null;
  play.textContent = 'Play motion';
}
function start() {
  if (!motion.length) return;
  if (track !== motion) { track = motion; show(0); }
  play.textContent = 'Pause';
  timer = setInterval(() => show(index+1), 1000/12);
}
function step(i) { pause(); show(i); }
play.onclick = () => timer ? pause() : start();
el('prev').onclick = () => step(index-1);
el('next').onclick = () => step(index+1);
slider.oninput = () => step(Number(slider.value)-1);
document.addEventListener('keydown', e => {
  if (e.altKey || e.ctrlKey || e.metaKey || e.target === slider) return;
  if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') {
    e.preventDefault();
    step(index + (e.key === 'ArrowRight' ? 1 : -1));
  }
});
document.addEventListener('visibilitychange', () => { if (document.hidden) pause(); });
stills.forEach((f,i) => {
  const button = document.createElement('button');
  const title = document.createElement('span'), levels = document.createElement('small');
  title.textContent = f.shot;
  levels.textContent = 'Desk ' + f.desk + '% · Pier ' + f.pier + '%';
  title.append(levels);
  button.append(image(f.relit, ''), title);
  button.onclick = () => { track = stills; step(i); };
  el('choices').append(button);
  f.button = button;
});
el('stills').hidden = !stills.length;
play.hidden = el('rate').hidden = !motion.length;
el('rom').textContent = data.rom ? 'ROM SHA-256 ' + data.rom : '';
el('report').textContent = 'Report SHA-256 ' + data.report;
show(0);
if (!matchMedia('(prefers-reduced-motion: reduce)').matches) start();
</script>
</html>
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path, default=REPORT)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()
    print(write_review(args.report, args.output))


if __name__ == "__main__":
    main()
