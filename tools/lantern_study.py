"""Compare offline wall reconstructions on a common grid of lamp intensities."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import struct

from PIL import Image, ImageDraw, ImageFont

if __package__:
    from . import lantern_palette, lantern_transport, lantern_wall_reference
else:
    import lantern_palette, lantern_transport, lantern_wall_reference


ROOT = Path(__file__).resolve().parents[1]
SIZE = 64, 32
STATES = [(left, right) for left in range(5) for right in range(5)]
CORNERS = [(0, 0), (4, 0), (0, 4), (4, 4)]
VIEWS = list(zip(CORNERS + [(1, 3)], ("Both off", "Warm only", "Cool only", "Both on", "Mixed")))
METHODS = [
    ("ci4_rgb", "CI4   /   RGB", 16, lantern_palette.fit_rgb),
    ("ci4_response", "CI4   /   Response", 16, lantern_palette.fit),
    ("ci8_rgb", "CI8   /   RGB", 256, lantern_palette.fit_rgb),
    ("ci8_response", "CI8   /   Response", 256, lantern_palette.fit),
]


def reference_frame(layers, left, right):
    """Linear blend first, then the same display curve at higher precision."""
    return bytes(int(255 * math.sqrt(min(1, base + (left * a + right * b) / 4)) + 0.5)
                 for pixel in zip(*layers) for base, a, b in zip(*pixel))


def indexed_frame(indices, table, left, right):
    rgb5 = lantern_transport.palette(table, left, right)
    rgb8 = [bytes((v << 3) | (v >> 2) for v in color) for color in rgb5]
    return b"".join(rgb8[i] for i in indices)


def metrics(reference, frames):
    """Measure displayed RGB error and its change along each dimming ramp."""
    errors = {}
    for state in STATES:
        errors[state] = [actual - target for actual, target in zip(frames[state], reference[state], strict=True)]
    samples = len(errors[0, 0])
    squares = {state: sum(e * e for e in row) for state, row in errors.items()}

    def rmse(states):
        mean_square = sum(squares[s] for s in states) / (len(states) * samples)
        return round(math.sqrt(mean_square), 5)

    # Each edge appears once. This removes the intended brightness change,
    # leaving only error in the transition between adjacent lamp settings.
    changes = steps = 0
    for (left, right), row in errors.items():
        for other in ((left + 1, right), (left, right + 1)):
            if other in errors:
                changes += sum((a - b)**2 for a, b in zip(row, errors[other]))
                steps += 1
    worst = max(STATES, key=squares.get)
    return dict(rmse=rmse(STATES), train_rmse=rmse(CORNERS),
                held_out_rmse=rmse([s for s in STATES if s not in CORNERS]),
                view_rmse={label: rmse([s]) for s, label in VIEWS},
                worst_state=dict(weights=worst, rmse=rmse([worst])),
                worst_channel_error=max(abs(e) for row in errors.values() for e in row),
                temporal_rmse=round(math.sqrt(changes / (steps * samples)), 5))


def join_halves(bottom, top):
    """Use 16 rows per half and compare both copies of source rows 15 and 16."""
    stride = 3 * SIZE[0]
    frames = {s: top[s][:-stride] + bottom[s][stride:] for s in STATES}
    differences = [abs(a - b) for s in STATES
                   for a, b in zip(top[s][-2*stride:], bottom[s][:2*stride], strict=True)]
    return frames, dict(overlap_rmse=round(math.sqrt(sum(d*d for d in differences) / len(differences)), 5),
                        overlap_worst_channel_error=max(differences))


def measure(layers, reference, count, train, patches):
    tiles, images, tables = [], [], []
    used = 0
    for indices, table in lantern_transport.fit_patches(layers, count, patches, train):
        tiles.append({state: indexed_frame(indices, table, *state) for state in STATES})
        images.append(lantern_transport.pack_indices(indices, count, len(indices) // SIZE[0]))
        tables.append(b"".join(struct.pack(">9H", *row) for row in table))
        used += len(set(indices))
    frames, overlap = (tiles[0], {}) if patches == 1 else join_halves(*tiles)
    packed, table_bytes = b"".join(images), b"".join(tables)
    return frames, dict(
        **metrics(reference, frames), **overlap, entries=count * patches, used_entries=used,
        bytes=dict(packed_indices=len(packed), q12_table=len(table_bytes),
                   static_payload=len(packed) + len(table_bytes), rgba16_palette=2 * count * patches,
                   tmem_with_tlut_reservation=len(images[0]) + 2048),
        packed_indices_sha256=hashlib.sha256(packed).hexdigest(),
        q12_table_be_sha256=hashlib.sha256(table_bytes).hexdigest())


def comparison(frames, results):
    """Nearest-neighbour enlargement keeps each cooked texel inspectable."""
    base, dim, bright = "#10151C", "#ADBBC9", "#F0F3F5"
    warm, cool = "#FFBA73", "#82CAF9"
    canvas = Image.new("RGB", (1936, 1194), base)
    pen = ImageDraw.Draw(canvas)

    def text(x, y, label, size, color=bright):
        pen.text((x, y), label, fill=color, font=ImageFont.load_default(size=size))

    text(40, 27, "Lantern light on carved stone", 44)
    text(1545, 46, "DARKLANTERN64    /    LIGHTING STUDY", 19, warm)
    text(42, 90, "64 x 32 texels at 5x scale     /     Fixed indices, changing palettes     /     Offline reconstruction before filtering", 22, dim)
    pen.line((40, 141, 1896, 141), "#334150", 2)
    text(40, 164, "Lamps", 25)
    text(40, 201, "Warm", 19, warm)
    text(113, 201, "Cool", 19, cool)

    for column, (key, title) in enumerate([("reference", "Reference")] + [(k, t) for k, t, _, _ in METHODS]):
        x = 224 + column * 338
        text(x, 164, title, 25)
        detail = ("8-bit display of linear bake" if key == "reference"
                  else f"Held-out RMSE   {results[key]['held_out_rmse']:.2f}")
        text(x, 201, detail, 19, dim)
        for row, (state, label) in enumerate(VIEWS):
            y = 242 + row * 174
            if column == 0:
                text(40, y + 41, label, 25)
                for lamp, (weight, color) in enumerate(zip(state, (warm, cool))):
                    text(40 + lamp * 73, y + 83, f"{25 * weight}%", 20, color if weight else dim)
            image = Image.frombytes("RGB", SIZE, frames[key][state])
            canvas.paste(image.resize((320, 160), Image.Resampling.NEAREST), (x, y))

    text(40, 1131, "RGB fits both lamps at full power. Response fits all four on/off combinations. Lower RMSE means less error on 21 unseen settings (0-255 RGB).", 21, dim)
    return canvas


def run(output_dir):
    sources = [Path(module.__file__) for module in (lantern_wall_reference, lantern_palette, lantern_transport)]
    hashes = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sources + [Path(__file__)]}
    layers = lantern_wall_reference.bake(*SIZE)
    reference = {state: reference_frame(layers, *state) for state in STATES}
    frames = {"reference": reference}
    results, split = {}, {}
    for key, _, count, train in METHODS:
        frames[key], results[key] = measure(layers, reference, count, train, 1)
        _, split[key] = measure(layers, reference, count, train, 2)

    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    image_path = output_dir / "comparison.png"
    comparison(frames, results).save(image_path)
    report = dict(
        schema_version=1, width=SIZE[0], height=SIZE[1], source_sha256=hashes,
        scope="Offline texel reconstruction only. Payload sizes exclude headers and alignment. No RDP, VI or timing measurements.",
        weights="Warm and cool in quarters from 0 to 4. Response fits all four corners. RGB fits only (4,4).",
        grid_states=len(STATES), train_states=CORNERS, held_out_states=len(STATES) - len(CORNERS),
        error="Pooled RGB RMSE on 0-255 channels after RGB5 bit replication vs 8-bit reference. Training RMSE uses the same four corner states for both methods.",
        temporal="RMSE of differences between predicted and reference changes over all 40 single-lamp quarter steps.",
        reference_rgb8_sha256=hashlib.sha256(b"".join(reference.values())).hexdigest(),
        comparison_sha256=hashlib.sha256(image_path.read_bytes()).hexdigest(), results=results,
        split_scope="Two independently fitted 64x17 patches in bottom-first draw order. Each contributes "
                    "16 rows. Overlap compares both RGB8 copies of rows 15 and 16 across all 25 states "
                    "before filtering. Payloads and palettes are totals, TMEM is per bind.",
        two_patches=split)
    (output_dir / "metrics.json").write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=ROOT / "build/lantern-study")
    args = parser.parse_args()
    report = run(args.output_dir)
    for key, result in report["results"].items():
        print(f"{key:14s}  held-out RMSE {result['held_out_rmse']:6.2f}   temporal RMSE {result['temporal_rmse']:6.2f}")
        split = report["two_patches"][key]
        print(f"  two patches   held-out RMSE {split['held_out_rmse']:6.2f}   temporal RMSE {split['temporal_rmse']:6.2f}"
              f"   overlap RMSE {split['overlap_rmse']:6.2f}   max channel difference {split['overlap_worst_channel_error']}")
    print(args.output_dir / "comparison.png")
    print(args.output_dir / "metrics.json")


if __name__ == "__main__":
    main()
