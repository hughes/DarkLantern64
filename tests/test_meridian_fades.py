"""Check the packed uniform fades against the live detail palette code."""
from hashlib import sha256
from pathlib import Path
import tempfile
import unittest
from unittest import mock
from zlib import crc32

from tools import archive_transport, cook_lighting, meridian_fades, meridian_pages


HOST = r"""
#include "meridian_detail_palette.h"
#include "archive_data.h"
#include "fades.h"
#include <stdio.h>

static uint16_t word(const uint8_t *p) { return (p[0]<<8)|p[1]; }

int main(int argc,char **argv){
    /* The detail package and resident tiles have different orders. */
    static const unsigned tiles[]={1,PIER_SHADE_TILE,0};
    static uint8_t fades[MERIDIAN_FADE_BYTES];
    _Static_assert(sizeof meridian_fade_offset/sizeof *meridian_fade_offset==49,"Missing sentinel");
    if(argc!=3)return 1;
    FILE *pages=fopen(argv[1],"rb"),*file=fopen(argv[2],"rb");
    if(!pages||!file||fread(fades,sizeof fades,1,file)!=1||fgetc(file)!=EOF)return 2;
    if(meridian_fade_offset[0]||32u*meridian_fade_offset[48]+512!=sizeof fades)return 3;
    for(unsigned p=0;p<48;++p){
        uint8_t data[3072];
        if(fread(data,sizeof data,1,pages)!=1)return 4;
        unsigned tile=tiles[p/16],first=meridian_fade_offset[p],end=meridian_fade_offset[p+1];
        if(tile==PIER_SHADE_TILE){
            if(first!=end)return 5;
            continue;
        }
        unsigned used=0;
        for(int i=0;i<2048;++i)if(data[i]>=used)used=data[i]+1;
        if(end-first!=(used+3)/4)return 6;
        uint16_t colors[256],texels[256],expected[256];
        for(int i=0;i<256;++i){
            colors[i]=word(data+2048+i*2);
            texels[i]=word(data+2560+i*2);
        }
        for(unsigned step=0;step<4;++step){
            const uint16_t *lit=step?archive_uniform[3*tile+step-1]:archive_dark[tile];
            DlDetailGain gains[256];
            dl_detail_gains(gains,archive_full[tile],lit);
            dl_detail_relight(expected,colors,texels,archive_indices[tile],gains,256);
            unsigned offset=32*first+8*step*(end-first);
            if(offset%8||offset+512>sizeof fades)return 7;
            for(unsigned i=0;i<used;++i)if(word(fades+offset+2*i)!=expected[i]){
                fprintf(stderr,"page=%u level=%u color=%u\n",p,step,i);
                return 8;
            }
        }
    }
    return fclose(pages)||fclose(file);
}
"""


def fixture(folder):
    tiles = []
    for i,name in enumerate(("nave-01","archive-10","pier-shade")):
        colors = [(0,2,7),(7,2,4),(22,16,20),(13,27,9)]
        rows = [archive_transport.calibrated(c,[1]*3+[i+j]*3+[0]*33)
                for j,c in enumerate(colors)]
        indices,table = archive_transport.fit(colors,rows)
        tiles.append((name,i,indices*512,table,rows))
    with mock.patch.object(archive_transport,"patches",return_value=tiles):
        return archive_transport.write_header(folder,folder/"archive_data.h",grade=1)


class MeridianFadeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="meridian-fades-")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.pages = self.root/"meridian.pages"
        self.header = self.root/"fades.h"
        self.bin = self.root/"meridian.fades"
        self.tiles,self.uniform = fixture(self.root)
        surfaces = ("archive-10","pier-shade","nave-01")
        patch = mock.patch.object(meridian_pages,"SURFACES",surfaces)
        patch.start()
        self.addCleanup(patch.stop)
        records = bytearray()
        for page in range(48):
            # End in referenced black even at a four-word boundary.
            n = (1,2,3,4,5,8,9,73,115,127,128,129,253,254,255,256)[page%16]
            indices = bytes(range(n))+bytes(2048-n)
            colors = [((i*9174+259*page)|1)&65535 if i<n-1 else 1 for i in range(256)]
            refs = [(i+page)%2048 for i in range(256)]
            records.extend(meridian_pages.PAGE.pack(indices,*colors,*refs))
        self.pages.write_bytes(records)

    def cook(self):
        return meridian_fades.write_fades(self.tiles,self.uniform,self.pages,self.header,self.bin)

    def test_all_fades_match_runtime_and_allow_full_tlut_reads(self):
        report = self.cook()
        blob = self.bin.read_bytes()
        self.assertEqual(report["page_count"],48)
        self.assertEqual(report["bytes"],len(blob))
        self.assertEqual(report["sha256"],sha256(blob).hexdigest())
        self.assertEqual(report["crc32"],crc32(blob))
        self.assertIn(f"#define MERIDIAN_FADE_CRC32 0x{crc32(blob):08x}u",self.header.read_text())
        self.assertEqual(blob[-512:],bytes(512))
        compiler,env,_ = cook_lighting.host_compiler()
        source,exe = self.root/"check.c",self.root/"check.exe"
        source.write_text(HOST,encoding="ascii")
        cook_lighting.run([compiler,*cook_lighting.FLAGS,"-I"+str(archive_transport.ROOT/"src"),
                           source,"-o",exe],env)
        cook_lighting.run([exe,self.pages,self.bin],env)

    def test_invalid_package_does_not_publish(self):
        raw = bytearray(self.pages.read_bytes())
        self.pages.write_bytes(raw[:-1])
        with self.assertRaisesRegex(ValueError,"package size"):
            self.cook()
        raw[-meridian_pages.PAGE.size+2560] = 8  # Reference beyond the 2048-texel base.
        self.pages.write_bytes(raw)
        with self.assertRaisesRegex(ValueError,"lighting reference"):
            self.cook()
        self.assertFalse(self.bin.exists() or self.header.exists())
