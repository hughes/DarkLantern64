"""Compare the chamber cook with its fixed-index runtime palettes."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest import mock

from PIL import Image

from tools import archive_compare, archive_transport as transport, build, cook_textures


GROUPS = ("Sun", "Desk", "Surveyor", "Gallery", "WestEntry", "WestNave",
          "WestPier", "WestGate", "EastEntry", "EastNave", "EastPier", "EastGate")
MIXED = (0, 1, 4, 2, 3, 0, 4, 1, 3, 0, 2, 4)


class ArchiveTransportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.cooked = Path(temp.name)
        cls.manifest = json.loads((transport.SOURCE/"transport.json").read_bytes())
        cls.receivers = tuple(transport.transport_receivers())
        cls.textures = []
        for patch in cls.receivers:
            w,h = patch.size
            spec = dict(uri=f"meridian/{patch.name}.png", width=w, height=h, format="CI8")
            result, raw = cook_textures.prepare_texture(spec, transport.ROOT/"content")
            file = cls.cooked/result["png_path"]
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(raw)
            cls.textures.append(result)
        (cls.cooked/"generated").mkdir()
        (cls.cooked/"generated/texture_report.json").write_text(json.dumps(dict(textures=cls.textures)))
        # Fit once, dropping the 2048 floating-point response vectors per tile.
        cls.tiles = [(name,texture,indices,table,transport.compact(indices,table))
                     for name,texture,indices,table,_ in transport.patches(cls.cooked)]

    def test_bake_matches_editable_master_and_receivers(self):
        master = transport.ROOT/"art/meridian-chamber.blend"
        self.assertEqual(sha256(master.read_bytes()).hexdigest(), self.manifest["master_sha256"])
        self.assertEqual(tuple(self.manifest["groups"]), GROUPS)
        self.assertEqual([name for name,*_ in self.tiles], [p.name for p in self.receivers])
        self.assertEqual(Counter(p.size for p in self.receivers), {(64,32):35, (32,64):9})
        self.assertEqual((transport.SOURCE/"transport.bin").stat().st_size, 44*2048*39*2)

    def test_full_power_restores_every_cooked_pixel(self):
        for name,texture,indices,table,(remap,full,active) in self.tiles:
            self.assertEqual(self.textures[texture]["uri"], f"meridian/{name}.png")
            self.assertEqual((len(indices),len(remap)), (2048,2048))
            self.assertEqual((len(table),len(full)), (256,256))
            self.assertTrue(all(len(row)==39 for row in table), name)
            self.assertTrue(active, name)
            with Image.open(self.cooked/self.textures[texture]["png_path"]) as image:
                expected = [((r>>3)<<11)|((g>>3)<<6)|((b>>3)<<1)|(a>>7)
                            for r,g,b,a in image.convert("RGBA").getdata()]
            self.assertEqual([full[i] for i in remap], expected, name)

    def test_misbound_planes_or_stale_payload_are_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            shutil.copyfile(transport.SOURCE/"transport.bin",folder/"transport.bin")
            groups = self.manifest["groups"]
            first,*rest = self.manifest["patches"]
            cases = {
                "missing group": dict(groups={}),
                "reordered groups": dict(groups=dict(reversed(groups.items()))),
                "stale lamp": dict(groups=dict(groups,Desk=["Old desk lamp"])),
                "reordered receivers": dict(patches=self.manifest["patches"][::-1]),
                "rotated receiver": dict(patches=[dict(first,size=first["size"][::-1]),*rest]),
                "stale albedo": dict(patches=[dict(first,albedo_sha256="0"*64),*rest]),
                "stale bake": dict(transport_sha256="0"*64),
            }
            with mock.patch.object(transport,"SOURCE",folder):
                for case,changes in cases.items():
                    (folder/"transport.json").write_text(json.dumps(dict(self.manifest,**changes)))
                    with self.subTest(case=case), self.assertRaises(ValueError):
                        next(transport.patches(self.cooked))

    def test_same_full_color_can_follow_each_lamp_independently(self):
        color = (24,16,8)
        rows = []
        for i in range(len(GROUPS)):
            response = [0]*39
            response[3+3*i:6+3*i] = [1,1,1]
            rows.append(transport.calibrated(color,response))
        indices,table = transport.fit([color]*len(GROUPS),rows)
        self.assertEqual(len(set(indices)),len(GROUPS))
        for i,group in enumerate(GROUPS):
            levels = list(transport.DARK)
            levels[i] = 4
            palette = transport.palette(table,levels)
            expected = [(0,0,0)]*len(GROUPS)
            expected[i] = color
            self.assertEqual([palette[j] for j in indices],expected,group)
        palette = transport.palette(table,MIXED)
        expected = [tuple(round(v*(q/4)**.5) for v in color) for q in MIXED]
        self.assertEqual([palette[i] for i in indices],expected)

    def check_sparse(self,tile,levels):
        name,_,indices,table,(remap,full,active) = tile
        reference = transport.palette(table,levels)
        packed = full.copy()
        if levels!=transport.FULL:
            for j,(r,g,b) in enumerate(transport.palette(active,levels)):
                packed[j] = (r<<11)|(g<<6)|(b<<1)|1
        colors = [(x>>11,(x>>6)&31,(x>>1)&31) for x in packed]
        self.assertEqual([reference[i] for i in indices],[colors[i] for i in remap],(name,levels))
        return reference

    def test_real_groups_change_pixels_and_support_mixed_levels(self):
        changed = set()
        for tile in self.tiles:
            name,_,indices,table,_ = tile
            dark = self.check_sparse(tile,transport.DARK)
            self.check_sparse(tile,MIXED)
            self.check_sparse(tile,tuple(4-q for q in MIXED))
            if name=="pier-shade":
                # Each shaft reuses the first response slot for its nearest lamp.
                self.assertTrue(all(not any(row[6:]) for row in table))
                continue
            for i,group in enumerate(GROUPS):
                if group in changed:
                    continue
                levels = list(transport.DARK)
                levels[i] = 4
                isolated = self.check_sparse(tile,tuple(levels))
                if any(dark[j]!=isolated[j] for j in indices):
                    changed.add(group)
        self.assertEqual(changed,set(GROUPS))

    def test_all_25_settings_preserve_the_sparse_mapping_and_monotonicity(self):
        for tile in self.tiles:
            name,_,indices,_,_ = tile
            states = {}
            for d in range(5):
                for p in range(5):
                    levels = list(transport.FULL)
                    levels[1],levels[6] = d,p
                    reference = self.check_sparse(tile,tuple(levels))
                    for previous in ((d-1,p),(d,p-1)):
                        if previous in states:
                            self.assertTrue(all(x<=y for a,b in zip(states[previous],reference)
                                                for x,y in zip(a,b)),name)
                    states[d,p] = reference
            if name in ("archive-10","nave-02"):
                for setting in ((4,0),(0,4)):
                    changes = sum(states[4,4][i]!=states[setting][i] for i in indices)
                    self.assertGreater(changes,100,(name,setting))

    def test_out_of_bounds_power_and_invalid_response(self):
        for levels in (transport.FULL[:-1], (*transport.FULL,4)):
            with self.assertRaises(ValueError):
                transport.palette([],levels)
        for v in (-1,5,2.5,True):
            with self.assertRaises(ValueError):
                transport.palette([],(*transport.FULL[:-1],v))
        with self.assertRaises(ValueError):
            transport.calibrated((1,1,1),(1,)*9)
        for v in (-1,float("nan"),float("inf")):
            with self.assertRaises(ValueError):
                transport.calibrated((1,1,1),(v,)*39)

    def test_capture_modes_are_exclusive_and_matched(self):
        for options in ({}, dict(meridian=True), dict(meridian=True,capture=True,meridian_tour=1),
                        dict(meridian=True,capture=True,meridian_motion=True)):
            with self.assertRaisesRegex(ValueError,"dedicated Meridian"):
                build.build_rom(Path("."),archive_compare="motion",**options)
        views = archive_compare.comparison_views()
        self.assertEqual(sum(v["motion"] for v in views),2*10*archive_compare.FPS)
        for fixed,relit in zip(views[::2],views[1::2],strict=True):
            self.assertFalse(fixed["transport"])
            self.assertEqual(dict(fixed,transport=True,id=relit["id"]),relit)
