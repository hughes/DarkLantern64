"""Bake the Lantern Lab conventional renderer's per-corner light responses."""
import math
from pathlib import Path
import struct
import tempfile

if __package__:
    from .cook_lighting import FLAGS, ROOT, host_compiler, run
else:
    from cook_lighting import FLAGS, ROOT, host_compiler, run


def vertex_tables(generated_dir):
    """Return (base RGB, warm RGB, cool RGB) as nine linear floats per corner."""
    header = Path(generated_dir) / "demo_level.h"
    raw = header.read_bytes()
    compiler, env, _ = host_compiler()
    src = ROOT / "src"
    with tempfile.TemporaryDirectory(prefix="lantern-vertices-") as work:
        work = Path(work)
        (work / header.name).write_bytes(raw)
        worker, output = work / "vertices.exe", work / "vertices.bin"
        run([compiler, *FLAGS, "-I" + str(src), "-I" + str(work),
             ROOT / "tools/bake_lantern_vertices.c", src / "game.c", src / "lighting_policy.c",
             src / "static_lighting.c", "-lm", "-o", worker], env)
        run([worker, output], env)
        rows = list(struct.iter_unpack("=9f", output.read_bytes()))
    if not rows or any(not math.isfinite(v) or v < 0 for row in rows for v in row):
        raise ValueError("Invalid Lantern Lab vertex lighting responses")
    if header.read_bytes() != raw:
        raise RuntimeError("Lantern Lab level changed during vertex bake")
    return rows
