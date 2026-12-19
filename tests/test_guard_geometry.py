"""The watchman uses closed, connected limbs with painted sleeve bands."""
from collections import Counter
import json
import os
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


class GuardGeometryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        source = Path(os.environ.get('DL64_GUARD_GEOMETRY', ROOT/'content/assets/guard/guard.character.json'))
        cls.data = json.loads(source.read_bytes())
        cls.mesh = cls.data['mesh']
        cls.bones = [bone['id'] for bone in cls.data['bones']]
        indices = cls.mesh['indices']
        cls.triangles = [indices[i:i+3] for i in range(0, len(indices), 3)]

    def test_shadow_rig_and_mesh_budget(self):
        # The renderer indexes the exported world palette directly for all
        # twelve capsules. Reordering even one sibling can swap entire limbs.
        self.assertEqual(self.bones, [
            'root', 'pelvis', 'spine', 'chest',
            'clavicle_l', 'upper_arm_l', 'forearm_l', 'hand_l',
            'clavicle_r', 'upper_arm_r', 'forearm_r', 'hand_r', 'neck', 'head',
            'thigh_l', 'shin_l', 'foot_l', 'thigh_r', 'shin_r', 'foot_r'])
        self.assertLessEqual(len(self.triangles), 330)
        self.assertLessEqual(len(self.mesh['vertices']), 368)

    def test_connected_limbs_without_armband_shells_or_internal_caps(self):
        # Weld UV and normal splits, retaining the owner so that a seam
        # which opens only when the joint bends still fails the check.
        m = self.mesh
        points = [(self.bones[j], *p) for j, p in zip(m['joints'], m['vertices'], strict=True)]
        for side in ('l', 'r'):
            for chain in (('upper_arm', 'forearm', 'hand'), ('thigh', 'shin', 'foot')):
                limb = [name+'_'+side for name in chain]
                edges, bridges = Counter(), Counter()
                for triangle in self.triangles:
                    corners = [points[i] for i in triangle]
                    owners = {p[0] for p in corners}
                    if not owners.intersection(limb):
                        continue
                    self.assertTrue(owners.issubset(limb))
                    if len(owners) > 1:
                        bridges[frozenset(owners)] += 1
                    edges.update(zip(corners, corners[1:]+corners[:1]))
                # Each four-sided bridge has eight triangles, including the
                # wrist and ankle. A closed limb has one edge each way and
                # Euler characteristic two. A second sleeve shell adds two.
                self.assertEqual(bridges, {frozenset(pair): 8 for pair in zip(limb, limb[1:])})
                for (a, b), count in edges.items():
                    self.assertEqual((count, edges[b, a]), (1, 1))
                vertices = {a for a, b in edges}
                self.assertEqual(len(vertices) - len(edges)//2 + len(edges)//3, 2)

    def test_winding_agrees_with_split_normals(self):
        m = self.mesh
        for triangle in self.triangles:
            a, b, c = (m['vertices'][i] for i in triangle)
            x, y = [b[i]-a[i] for i in range(3)], [c[i]-a[i] for i in range(3)]
            cross = [x[1]*y[2]-x[2]*y[1], x[2]*y[0]-x[0]*y[2], x[0]*y[1]-x[1]*y[0]]
            for i in triangle:
                self.assertGreater(sum(x*y for x, y in zip(cross, m['normals'][i])), 0, triangle)


if __name__ == '__main__':
    unittest.main()
