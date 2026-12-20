import tempfile
import unittest
from pathlib import Path

from tools import build, cook_lighting


class StaticPacketTests(unittest.TestCase):
    def test_pair_aligned_packet_ranges_and_index_dma_budget(self):
        compiler, env, _ = cook_lighting.host_compiler()
        with tempfile.TemporaryDirectory() as temp:
            exe = Path(temp) / "packets.exe"
            cook_lighting.run([compiler, *cook_lighting.FLAGS, "-I"+str(build.ROOT/"src"),
                               Path(__file__).with_name("meridian_packets.c"), "-o", exe], env)
            cook_lighting.run([exe], env)

    def test_static_and_fixed_timing_paths_require_their_own_build_modes(self):
        with self.assertRaisesRegex(ValueError, "--hybrid requires"):
            build.build_rom(None, meridian_hybrid=True)
        with self.assertRaisesRegex(ValueError, "Fixed ticks"):
            build.build_rom(None, meridian=True, meridian_fixed_ticks=True)
