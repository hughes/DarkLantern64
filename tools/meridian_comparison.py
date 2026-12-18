"""Package matching 30 fps Afterglow captures without changing the viewport pixels."""
from pathlib import Path
import subprocess
import tempfile

from PIL import Image, ImageDraw, ImageFont


FPS = 30
VIEW = (320, 165)
PANEL = (960, 495)
WIDTH, TOP, BOTTOM = 1920, 76, 29
INK, BRASS, GOLD = "#0a0d13", "#786044", "#e6bb7b"


def _bands(brass=False):
    """Only the typography and ornament are antialiased. The game stays pixel sharp."""
    scale = 4
    title = Image.new("RGB", (WIDTH*scale, TOP*scale), INK)
    foot = Image.new("RGB", (WIDTH*scale, BOTTOM*scale), INK)

    def text(center, label, size, tracking, color):
        # Pillow's bundled typeface gives the same metrics without system fonts.
        font = ImageFont.load_default(size=size*scale)
        draw = ImageDraw.Draw(title)
        advances = [font.getlength(c)+tracking*scale for c in label]
        x = center*scale-(sum(advances)-tracking*scale)/2
        for char, advance in zip(label, advances):
            draw.text((round(x), 39*scale), char, color, font=font, anchor="lm")
            x += advance

    def diamond(draw, x, y, r, fill):
        corners = [(x*scale+dx*r*scale,y*scale+dy*r*scale) for dx,dy in ((0,-1),(1,0),(0,1),(-1,0))]
        draw.polygon(corners, fill=fill, outline=GOLD, width=scale)

    text(960, "ARMILLARY" if brass else "AFTERGLOW", 26, 7, GOLD)
    draw = ImageDraw.Draw(title)
    labels=("ORIGINAL","POLISHED") if brass else ("BLOOM OFF","BLOOM ON")
    for center, label, lit in ((480,labels[0],False),(1440,labels[1],True)):
        text(center+13, label, 20, 4, "#efe4cc")
        diamond(draw, center-86, 39, 6, GOLD if lit else None)
    for side in (-1,1):
        draw.line(((960+side*145)*scale,39*scale,(960+side*270)*scale,39*scale),BRASS,scale)
    draw = ImageDraw.Draw(foot)
    diamond(draw,960,14,4,GOLD)
    for side in (-1,1):
        draw.line(((960+side*12)*scale,14*scale,(960+side*72)*scale,14*scale),BRASS,scale)
    return (title.resize((WIDTH,TOP), Image.Resampling.LANCZOS),
            foot.resize((WIDTH,BOTTOM), Image.Resampling.LANCZOS))


def _pair(root, frame):
    if type(frame) is not int or frame < 1:
        raise ValueError("Afterglow frame numbers start at one")
    paths = [Path(root)/mode/f"frame-{frame:04d}.png" for mode in ("off","on")]
    for path in paths:
        with Image.open(path) as image:
            if image.format!="PNG" or image.mode!="RGB" or image.size!=VIEW:
                raise ValueError(f"Expected a 320x165 RGB capture at {path}")
    return paths


def still(root: Path, frame: int, output: Path, *, brass=False) -> None:
    """Write a lossless review plate with the same arrangement as Comparison.mp4."""
    title, foot = _bands(brass)
    plate = Image.new("RGB", (WIDTH, TOP+PANEL[1]+BOTTOM))
    plate.paste(title)
    plate.paste(foot, (0,TOP+PANEL[1]))
    for side, path in enumerate(_pair(root,frame)):
        with Image.open(path) as image:
            plate.paste(image.resize(PANEL,Image.Resampling.NEAREST), (side*PANEL[0],TOP))
    Path(output).parent.mkdir(parents=True,exist_ok=True)
    plate.save(output,format="PNG")


def encode(root: Path, count: int, *, brass=False) -> None:
    """Encode two silent movies from the same numbered, synchronized captures."""
    root = Path(root).resolve()
    if type(count) is not int or count < 1:
        raise ValueError("Expected a positive Afterglow frame count")
    # FFmpeg's image sequence reader would silently stop at a missing frame.
    for frame in range(1,count+1):
        _pair(root,frame)
    fade = ""
    if count>=3:
        fade_in = min(12,(count-1)//2)
        fade_out = min(19,count-1-fade_in)
        fade = f",fade=in:0:{fade_in},fade=out:{count-1-fade_out}:{fade_out}"
    # Keep the odd-height panels in RGB through the stack. Convert the whole
    # 1920x600 composition to playback YUV only after both bands are in place.
    graph = ("[1:v]split[hero][right];"
             f"[hero]scale=1280:660:flags=neighbor,pad=1280:720:0:30:black{fade}[tour];"
             "[0:v][right]hstack=shortest=1,scale=1920:495:flags=neighbor,format=rgb24[pair];"
             "[2:v][pair][3:v]vstack=inputs=3,format=rgb24[review]")
    flags = ["-frames:v",str(count),"-an","-c:v","libx264","-crf","11","-preset","fast",
             "-pix_fmt","yuv420p","-movflags","+faststart"]
    with tempfile.TemporaryDirectory(prefix="afterglow-",dir=root) as staging:
        work = Path(staging)
        command = ["ffmpeg","-nostdin","-loglevel","error","-xerror","-y"]
        for mode in ("off","on"):
            command.extend(["-framerate",str(FPS),"-start_number","1","-i",f"{mode}/frame-%04d.png"])
        for name,band in zip(("title.png","foot.png"),_bands(brass),strict=True):
            band.save(work/name)
            command.extend(["-framerate",str(FPS),"-i",str(work/name)])
        command.extend(["-filter_complex",graph])
        movies = {"tour":"Armillary.mp4" if brass else "Afterglow.mp4","review":"Comparison.mp4"}
        for stream,name in movies.items():
            command.extend(["-map",f"[{stream}]",*flags,str(work/name)])
        subprocess.run(command,cwd=root,check=True)
        for name in movies.values():
            (work/name).replace(root/name)
