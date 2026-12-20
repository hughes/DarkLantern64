"""Run the ordinary scene detail cache and its fade math on the host."""
from pathlib import Path
import tempfile
import unittest
from zlib import crc32

from tools import cook_lighting, detail_pages


class RenderDetailTests(unittest.TestCase):
    def test_selection_fades_and_renderer_fallback(self):
        compiler, env, _ = cook_lighting.host_compiler()
        src = Path(__file__).resolve().parents[1] / "src"
        # Repeated bytes give the same test texels on either host byte order.
        pages = [dict(path=path, width=w, height=h, crc32=crc32(bytes([value])*4096))
                 for path, w, h, value in (("wide", 8, 4, 255), ("tall", 4, 8, 85), ("bad", 8, 4, 51))]
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            (folder / "detail_pages.h").write_bytes(detail_pages._header(pages))
            exe = folder / "render_detail.exe"
            cook_lighting.run([compiler, *cook_lighting.FLAGS, "-I"+str(src), "-I"+str(folder),
                               Path(__file__).with_name("render_detail.c"),
                               src / "mission.c", "-lm", "-o", exe], env)
            cook_lighting.run([exe], env)
