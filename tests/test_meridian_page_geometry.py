"""Geometric and shading seams for the actual Meridian page receivers."""
from collections import Counter
import json
import unittest

from tools import compile_level, meridian_page_geometry as geometry, meridian_pages


def faces(batches):
    for batch in batches:
        for i in range(0,len(batch.indices),3):
            yield [batch.vertices[j] for j in batch.indices[i:i+3]]


def boundary(batches, axis, end):
    edges = Counter()
    for face in faces(batches):
        for i,v in enumerate(face):
            other = face[i-1]
            if v.st[axis] == other.st[axis] == end:
                # Include the lighting interpolation as well as object-space
                # positions and the coordinate along the page border.
                edges[tuple(sorted((p.pos,p.st[1-axis],p.source,p.weight) for p in (v,other)))] += 1
    return edges


class ClippingTests(unittest.TestCase):
    def test_skewed_object_space_and_portrait_transpose(self):
        for width,height in ((64,32),(32,64)):
            u,v = 1-1/width,1-1/height
            mesh = dict(vertices=[(-2,-2,1),(2,0,1),(3,4,-1),(-1,2,-1)],
                        indices=[0,1,2,0,2,3], normals=[(0,0,1)]*4,
                        uvs=[(0,v),(u,v),(u,0),(0,0)])
            for page,batches in enumerate(geometry.clip_mesh(mesh,(width,height))):
                self.assertEqual(len(batches),1)
                self.assertEqual(len(batches[0].indices),6)
                expected = {}
                for right,down in ((0,0),(1,0),(1,1),(0,1)):
                    s,t = (down,right) if width==32 else (right,down)
                    a,b = (page%4+right)/4, 1-(page//4+down)/4
                    xyz = (-2+4*a+b,-2+2*a+4*b,1-2*b)
                    expected[32*(1+s*61),32*(1+t*29)] = tuple(int(v*1024) for v in xyz)
                self.assertEqual({v.st:v.pos for v in batches[0].vertices},expected)
                for a,b,c in faces(batches):
                    self.assertGreater(geometry._area(a.pos,b.pos,c.pos),0)

    def test_bad_uv_and_collapsed_positions_rejected(self):
        mesh = dict(vertices=[(0,0,0),(1,0,0),(0,1,0)],indices=[0,1,2])
        for uv in ([(0,0),(0,0),(0,0)],[(0,0),(1,0),(0,.5)]):
            with self.assertRaises(ValueError):
                geometry.clip_mesh(dict(mesh,uvs=uv),(64,32))
        mesh.update(vertices=[(0,0,0),(.00001,0,0),(0,1,0)],uvs=[(0,0),(.1,0),(0,.1)])
        with self.assertRaisesRegex(ValueError,"winding"):
            geometry.clip_mesh(mesh,(64,32))


class ReceiverTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        data = json.loads((geometry.CONTENT/"meridian.json").read_bytes())
        cls.state = compile_level.validate(data,geometry.CONTENT)
        cls.cuts = geometry.layouts(cls.state,meridian_pages.SURFACES)
        meshes = list(cls.state["meshes"])
        cls.pages = {meshes[i]:pages for i,pages in cls.cuts.items()}

    def test_shared_texture_and_model_mapping(self):
        gate = {"mesh-"+part+"rose-"+n for part in ("","leaf-") for n in ("00","01","10","11")}
        self.assertEqual(set(self.pages),gate|{"mesh-rose-02","mesh-rose-03","mesh-rose-12","mesh-rose-13",
                         "mesh-archive-11","mesh-archive-21","mesh-pier","mesh-pier-shade"})
        mesh_ids = list(self.state["meshes"])
        header = geometry._header(self.state,self.cuts).decode()
        mapping = header.split("detail_mesh[] = {")[1].split("};")[0]
        self.assertEqual(list(map(int,mapping.split(","))),
                         [list(self.pages).index(key)+1 if key in self.pages else 0 for key in mesh_ids])
        budget = 0
        for mesh,pages in self.pages.items():
            totals = Counter()
            for page in pages:
                for batch in page:
                    totals[batch.lamp] += len(batch.vertices)
                    self.assertLessEqual(len(batch.vertices),70)
                    self.assertEqual(len(batch.vertices)%2,0)
                    self.assertGreater(len(batch.indices),0)
                    self.assertEqual(len(batch.indices)%3,0)
                    self.assertLess(max(batch.indices),len(batch.vertices))
                    for point in batch.vertices:
                        self.assertLessEqual(sum(point.weight),255)
                        for slot in point.source:
                            self.assertLess(slot%6,3)
                            self.assertLess(slot//6,len(self.state["meshes"][mesh]["indices"])//3)
                        if mesh=="mesh-pier-shade":
                            self.assertEqual(batch.lamp,geometry._fixture(tuple(x/1024 for x in point.pos)))
            self.assertEqual(set(totals),set(range(4,12)) if mesh=="mesh-pier-shade" else {0})
            budget += max(totals.values())
        self.assertIn(f"DETAIL_VERTEX_BUDGET = {budget}",header)

    def test_adjacent_pages_match_positions_filter_samples_and_lighting(self):
        for mesh,pages in self.pages.items():
            portrait = mesh.startswith("mesh-pier")
            for i,page in enumerate(pages):
                for direction,step in enumerate((1,4)):
                    if (i//step)%4==3:
                        continue
                    # Pier facets are separate UV islands at the vertical
                    # midpoint. Some islands deliberately end here.
                    if portrait and direction==0 and i%4==1:
                        continue
                    axis = direction ^ int(portrait)
                    high = 32*(62,30)[axis]
                    with self.subTest(mesh=mesh,page=i,axis=axis):
                        self.assertEqual(boundary(page,axis,high),boundary(pages[i+step],axis,32))

    def test_absolute_coverage_after_quantization(self):
        for mesh,pages in self.pages.items():
            source = self.state["meshes"][mesh]
            uv = [source["uvs"][v] for v in source["indices"]]
            area = sum(abs(geometry._area(*uv[i:i+3])) for i in range(0,len(uv),3))
            packed = sum(abs(geometry._area(*(v.st for v in face))) for page in pages for face in faces(page))
            # Normalize both the original N-1 texel extents and the 4x4
            # packed interior intervals. Both are doubled triangle areas.
            expected = area*64*32/(63*31)
            actual = packed/(4*4*32*32*61*29)
            self.assertAlmostEqual(actual,expected,delta=expected*.001,msg=mesh)
