"""Decode the Meridian tour's lossless RGB555 viewport stream from an Ares log."""
from pathlib import Path
import tempfile

from PIL import Image


WIDTH, TOP, BOTTOM = 320, 27, 192
# Signed differences of packed pixels. See src/meridian_movie.inc.
STEPS = (1, 2, 31, 32, 33, 34, 65, 66, 991, 992, 1023, 1024, 1025, 1026,
         1055, 1056, 1057, 1058, 1089, 1090, 1091, 2047, 2048, 2049,
         2079, 2080, 2081, 2082, 2112, 2113, 2114, 3104, 3105, 3137, 3138)
DELTAS = tuple(d for step in STEPS for d in (step, -step))


def _row(data):
    if not 1 <= len(data) <= WIDTH*3:
        raise ValueError("Invalid encoded Meridian row length")
    values = []
    last = i = 0
    while i < len(data):
        code = data[i]
        i += 1
        if 33 <= code <= 48:
            values.extend([last] * (code-32))
        elif 49 <= code <= 118:
            last += DELTAS[code-49]
            if not 0 <= last < 32768:
                raise ValueError("Meridian delta exceeds RGB555 range")
            values.append(last)
        elif 119 <= code <= 126:
            if i+2 > len(data) or not (63 <= data[i] <= 126 and 63 <= data[i+1] <= 126):
                raise ValueError("Malformed Meridian RGB555 literal")
            last = ((code-119) << 12) | ((data[i]-63) << 6) | (data[i+1]-63)
            i += 2
            values.append(last)
        else:
            raise ValueError("Unknown Meridian pixel token")
    if len(values) != WIDTH:
        raise ValueError(f"Expected {WIDTH} Meridian pixels, got {len(values)}")
    return values


def decode(log: Path, count: int, output: Path, *, full_frame=False) -> list[Path]:
    """Check the entire ordered stream before publishing one PNG per frame."""
    if type(count) is not int or count <= 0:
        raise ValueError("Expected a positive Meridian frame count")
    top,bottom = (0,240) if full_frame else (TOP,BOTTOM)
    # Same full-range expansion as the still capture decoder.
    rgb = [bytes(((p >> 10) * 255 // 31, ((p >> 5) & 31) * 255 // 31, (p & 31) * 255 // 31))
           for p in range(32768)]
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    paths = []
    y = None
    with tempfile.TemporaryDirectory(dir=output) as staging, Path(log).open("rb") as stream:
        for line in stream:
            if not line.startswith(b"DL64M"):
                continue
            frame = len(paths) + 1
            if not line.endswith(b"\n") or frame > count:
                raise ValueError(f"Truncated or excess Meridian movie record at frame {frame}")
            record = line.removesuffix(b"\n").removesuffix(b"\r")
            if y is None:
                if record != f"DL64M+{frame}".encode():
                    raise ValueError(f"Expected Meridian frame {frame}")
                y, total, weighted = top, 0, 0
                pixels = bytearray()
            elif y < bottom:
                tag = f"DL64M{y:03d}:".encode()
                if not record.startswith(tag):
                    raise ValueError(f"Expected Meridian frame {frame} row {y}")
                for value in _row(record[len(tag):]):
                    total += value
                    weighted += total
                    pixels.extend(rgb[value])
                y += 1
            else:
                expected = f"DL64M-{frame} {total:08x} {weighted & 0xffffffff:08x}".encode()
                if record != expected:
                    raise ValueError(f"Invalid Meridian frame {frame} trailer or checksum")
                name = f"frame-{frame:04d}.png"
                image = Image.frombytes("RGB", (WIDTH, bottom-top), bytes(pixels))
                image.save(Path(staging) / name, compress_level=1)
                paths.append(output / name)
                y = None
        if y is not None or len(paths) != count:
            raise ValueError(f"Incomplete Meridian movie with {len(paths)}/{count} frames")
        for path in paths:
            (Path(staging) / path.name).replace(path)
    return paths
