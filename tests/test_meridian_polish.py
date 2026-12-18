"""Check the armillary bevels against the compiled source vertex order."""
from collections import Counter
import json
import math
import unittest

from tools import compile_level, meridian_polish, meridian_props, meridian_scene


def dot(a,b):
    return sum(x*y for x,y in zip(a,b,strict=True))


class PolishTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = meridian_scene.CONTENT
        cls.state = compile_level.validate(json.loads((root/"meridian.json").read_bytes()),root)
        cls.offsets,cls.normals = meridian_polish.bindings(cls.state)
        cls.gold = next(i for i,m in enumerate(cls.state["models"]) if m["id"]=="body-prop-gold")

    def test_ring_profiles_and_zero_sentinels(self):
        self.assertEqual(self.normals[0],(0,0,0,0))
        counts = Counter()
        rows = {"body-prop-gold":(2,11),"body-prop-brass":(12,21),"body-prop-bronze":(22,31)}
        for offset,model in zip(self.offsets,self.state["models"],strict=True):
            self.assertEqual(bool(offset),model["id"] in rows)
            if not offset:
                continue
            points = self.state["meshes"][model["model"]]["vertices"]
            for i,point in enumerate(points):
                nx,ny,nz,row = self.normals[offset+i]
                if not row:
                    self.assertEqual((nx,ny,nz),(0,0,0))
                    continue
                self.assertIn(row,[t*32 for t in rows[model["id"]]])
                n = (nx,ny,nz)
                self.assertAlmostEqual(math.hypot(*n),1)
                # Recover the ring from its measured radius, then project
                # onto its game-space axis and local outward direction.
                delta = (point[0],point[1]-1.88,point[2]+1.2)
                axis,radius,width,sides = min(meridian_props.GIMBALS,key=lambda spec:abs(spec[1]-math.hypot(*delta)))
                x,y,z = (a/math.hypot(*axis) for a in axis)
                axis = (x,z,-y)
                depth = dot(delta,axis)
                radial = tuple(d-depth*a for d,a in zip(delta,axis))
                length = math.hypot(*radial)
                t = row//32
                crest = t in (2,12)
                side = 1 if t in (2,11,22) else -1
                self.assertAlmostEqual(depth,0 if crest else side*.39*width,delta=1e-6)
                self.assertAlmostEqual(length,radius+(.5 if crest else -.5)*width,delta=1e-6)
                outward = .55 if crest else .18 if t<22 else -math.sqrt(1-.18**2)
                self.assertAlmostEqual(dot(n,radial)/length,outward,delta=1e-6)
                self.assertAlmostEqual(dot(n,axis),side*math.sqrt(1-outward**2))
                counts[sides,t] += 1
        self.assertEqual(counts,{(s,t):s for s in (18,14,12) for t in (2,11,12,21,22,31)})

    def test_offsets_track_reordered_models_and_vertices(self):
        model = self.state["models"][self.gold]
        mesh = self.state["meshes"][model["model"]]
        n = len(mesh["vertices"])
        reordered = dict(mesh,vertices=mesh["vertices"][::-1],indices=[n-1-i for i in mesh["indices"]])
        state = dict(self.state,models=self.state["models"][::-1],
                     meshes={**self.state["meshes"],model["model"]:reordered})
        offsets,normals = meridian_polish.bindings(state)
        dst,src = offsets[-1-self.gold],self.offsets[self.gold]
        self.assertEqual(normals[dst:dst+n],self.normals[src:src+n][::-1])
        header = meridian_polish.geometry_header(state)
        self.assertIn("static const BrassNormal brass_normals[]",header)
        self.assertIn("brass_offset[] = {"+",".join(map(str,offsets))+"};",header)

    def test_stale_geometry_and_winding_are_rejected(self):
        model = self.state["models"][self.gold]
        mesh = self.state["meshes"][model["model"]]
        active = next(i for i in mesh["indices"] if self.normals[self.offsets[self.gold]+i][3])
        points, indices = list(mesh["vertices"]),list(mesh["indices"])
        points[active] = [0,0,0]
        start = indices.index(active)//3*3
        indices[start],indices[start+1] = indices[start+1],indices[start]
        for broken in (dict(mesh,vertices=points),dict(mesh,indices=indices)):
            state = dict(self.state,meshes={**self.state["meshes"],model["model"]:broken})
            with self.assertRaisesRegex(ValueError,"gimbal"):
                meridian_polish.geometry_header(state)
        with self.assertRaisesRegex(ValueError,"Missing gimbal"):
            meridian_polish.geometry_header(dict(self.state,models=[m for m in self.state["models"] if m!=model]))
