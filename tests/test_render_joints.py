"""Check guard animation and joint packing without Blender, installed art or a ROM."""
from pathlib import Path
import tempfile
import unittest

from tools import cook_lighting


class RenderJointTests(unittest.TestCase):
    def test_key_decode_world_and_fixed_modelview_parity(self):
        compiler, env, _ = cook_lighting.host_compiler()
        src = Path(__file__).resolve().parents[1] / "src"
        with tempfile.TemporaryDirectory() as temp:
            exe = Path(temp) / "render_joints.exe"
            cook_lighting.run([compiler, *cook_lighting.FLAGS, "-I" + str(src),
                               Path(__file__).with_name("render_joints.c"),
                               src / "render_transform.c", "-lm", "-o", exe], env)
            cook_lighting.run([exe], env)
