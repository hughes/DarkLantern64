"""Check both Meridian shadow representations and the DFS cache."""
import hashlib
import math
from pathlib import Path
import tempfile
import unittest
from unittest import mock
from zlib import crc32

from tools import cook_lighting, meridian_shadow_atlas as atlas


CHECK = r"""
#include <stdio.h>
#include "meridian_shadow.h"
int main(int argc,char **argv){
    static uint8_t data[DL_ATLAS_BYTES];
    FILE *f=argc==2?fopen(argv[1],"rb"):NULL;
    if(!f||fread(data,1,sizeof data,f)!=sizeof data||fclose(f))return 1;
    if(moon_walk_phase(3.5f,1.f)!=1024||moon_walk_phase(7.f,1.f)!=0)return 2;
    for(unsigned n=0;n<8;++n){
        float angle=3.141592654f+n*.785398163f;
        if(moon_heading(angle,-9.4f,29.f)!=n)return 3;
        if(moon_heading(angle-6.283185307f,-9.4f,29.f)!=n)return 4;
        for(unsigned t=0;t<2048;++t){
            unsigned frame=(t/128+(t%128>=64))%16;
            if(moon_sprite(data,n,t)!=data+(16*n+frame)*1024)return 5;
            uint16_t colors[256];
            const uint8_t *ids=moon_palette(data,n,t,colors);
            if(ids!=data+131072+n*6144)return 6;
            for(int i=0;i<256;++i){
                const uint8_t *row=ids+2048+i*16;
                float x=(t%128)/128.f;
                unsigned a=(unsigned)roundf(row[t/128]*(1-x)+row[(t/128+1)%16]*x);
                if(colors[i]!=0xff00u+a)return 7;
            }
        }
    }
    return 0;
}
"""


class ShadowAtlasTests(unittest.TestCase):
    def test_game_yaw_and_nibble_order(self):
        fx,fy,fz = atlas.study.FEET
        # Positive 90 degrees maps the local +Z axis to +X.
        self.assertEqual(atlas._rotate((fx,fy+2,fz+1),0,1),(fx+1,fy+2,fz))
        self.assertEqual(atlas._i4([0,255,17,34,8,9,246,247]),bytes.fromhex("0f1201ef"))

    def test_actual_guard_and_dfs_layout(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            header,binary = root/"meridian_shadow_data.h",root/"atlas.bin"
            report = atlas.write_atlas(header,binary,cache_root=root/"cache")
            blob = binary.read_bytes()
            self.assertEqual(report["bytes"],len(blob))
            self.assertEqual(report["sha256"],hashlib.sha256(blob).hexdigest())
            self.assertEqual(report["crc32"],crc32(blob))
            self.assertEqual(len(blob),180224)
            self.assertEqual(report["phases"],16)
            self.assertEqual(report["held_out_midpoints"],128)
            self.assertGreater(report["i4_nearest"]["mean_iou"],.85)
            self.assertGreater(report["ci8_interpolation"]["mean_iou"],.89)
            self.assertGreater(report["ci8_interpolation"]["worst_iou"],.8)
            self.assertGreater(report["ci8_interpolation"]["mean_iou"],report["i4_nearest"]["mean_iou"])
            text = header.read_text(encoding="ascii")
            self.assertIn(f"#define DL_ATLAS_CRC32 UINT32_C(0x{crc32(blob):08x})",text)
            self.assertIn("#define DL_ATLAS_PHASES 16u",text)
            self.assertIn("#define DL_ATLAS_CI8_OFFSET 131072u",text)
            self.assertIn("#define DL_ATLAS_BYTES 180224",text)
            self.assertIn(f"DL_ATLAS_LIGHT_YAW ({math.atan2(-9.4,29):.10f}f)",text)
            masks = set()
            for angle in range(8):
                offset = 131072+angle*6144
                ids,rows = blob[offset:offset+2048],blob[offset+2048:offset+6144]
                for phase in range(16):
                    first = (angle*16+phase)*1024
                    sprite = blob[first:first+1024]
                    masks.add(sprite)
                    direct = bytes(n*17 for b in sprite for n in (b>>4,b&15))
                    palette = bytes(rows[16*i+phase] for i in ids)
                    self.assertGreater(atlas._iou(direct,palette),.95)
            self.assertEqual(len(masks),128)
            source,exe = root/"sample.c",root/"sample.exe"
            source.write_text(CHECK,encoding="ascii")
            cc,env,_ = cook_lighting.host_compiler()
            cook_lighting.run([cc,*cook_lighting.FLAGS,"-I"+str(root),"-I"+str(atlas.study.ROOT/"src"),
                               source,"-lm","-o",exe],env)
            cook_lighting.run([exe,binary],env)

    def test_cache_reuse_corruption_and_level_change(self):
        blob = bytes(atlas.I4_BYTES+atlas.CI8_BYTES)
        report = dict(bytes=len(blob),sha256=hashlib.sha256(blob).hexdigest(),crc32=crc32(blob))
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(
                atlas,"_cook",return_value=(blob,report)) as cook:
            folder = Path(tmp)
            level = folder/"demo_level.h"
            cache = folder/"cache"
            level.write_bytes(b"first")
            self.assertEqual(atlas._atlas(level,cache),(blob,report))
            self.assertEqual(atlas._atlas(level,cache),(blob,report))
            self.assertEqual(cook.call_count,1)
            binary, = cache.glob("*.bin")
            binary.write_bytes(b"X"+blob[1:])
            self.assertEqual(atlas._atlas(level,cache),(blob,report))
            self.assertEqual(cook.call_count,2)
            level.write_bytes(b"second")
            self.assertEqual(atlas._atlas(level,cache),(blob,report))
            self.assertEqual(cook.call_count,3)
