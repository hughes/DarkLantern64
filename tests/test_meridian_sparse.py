"""Compare the ROM sidecar with the ordinary C lighting path at every state."""
from pathlib import Path
import re
import struct
import tempfile
import unittest
from unittest import mock
from zlib import crc32

from tools import archive_transport as ci8, cook_lighting, meridian_sparse as sparse


WORKER = r"""
#include <stdio.h>
#include <stdlib.h>
#include "meridian_palette.h"
#include "meridian_sparse.h"

static bool check(const void *data,const unsigned *states,unsigned count,const uint8_t *levels){
    static DlChamberPalette cache[ARCHIVE_TILES];
    for(unsigned t=0;t<ARCHIVE_TILES;++t){
        uint16_t out[256];
        memset(out,0xa5,sizeof out);
        bool edited=dl_sparse_apply(data,t,states,count,out);
        if(!edited)for(unsigned i=0;i<256;++i)if(out[i]!=0xa5a5)return false;
        if(t==PIER_SHADE_TILE){
            if(edited)return false;
            continue;
        }
        uint32_t key=chamber_key(levels,CHAMBER_GROUPS);
        const uint16_t *expected=chamber_palette(&cache[t],t,levels,CHAMBER_GROUPS,key);
        if(memcmp(edited?out:archive_full[t],expected,sizeof out))return false;
    }
    return true;
}

int main(int argc,char **argv){
    if(argc!=2)return 1;
    FILE *file=fopen(argv[1],"rb");
    void *data=malloc(DL_SPARSE_BYTES);
    if(!data||!file||fread(data,1,DL_SPARSE_BYTES,file)!=DL_SPARSE_BYTES||fclose(file))return 2;
    uint8_t levels[CHAMBER_GROUPS];
    unsigned states[3],tested=0;
    for(unsigned a=0;a<CHAMBER_GROUPS;++a)for(unsigned x=0;x<4;++x){
        memset(levels,4,sizeof levels);
        levels[a]=x;
        states[0]=a*4+x;
        if(!check(data,states,1,levels))return 3;
        ++tested;
        for(unsigned b=a+1;b<CHAMBER_GROUPS;++b){
            unsigned pair=a*(2*CHAMBER_GROUPS-1-a)/2+b-a-1;
            for(unsigned y=0;y<4;++y){
                levels[b]=y;
                states[1]=b*4+y;
                states[2]=4*CHAMBER_GROUPS+16*pair+4*x+y;
                if(!check(data,states,3,levels))return 4;
                ++tested;
            }
            levels[b]=4;
        }
    }
    free(data);
    return tested==DL_SPARSE_STATES?0:5;
}
"""


def fixture():
    colors = [(31,i%32,i//32) for i in range(256)]
    rows = [ci8.calibrated(c,[(i*11+j*47)%31+1 for j in range(39)]) for i,c in enumerate(colors)]
    indices,mixed = ci8.fit(colors,rows)
    # All 256 indices must be writable. Lamp zero controls the whole third
    # tile, while the pier keeps its separate per-instance lighting path.
    _,solo = ci8.fit(colors,[ci8.calibrated(c,[0]*3+[1]*3+[0]*33) for c in colors])
    return [(name,i,indices*8,table,None) for i,(name,table) in enumerate((
        ("nave-01",mixed),("nave-02",mixed),("archive-10",solo),("pier-shade",solo)))]


class SparseTests(unittest.TestCase):
    def test_big_endian_layout_and_all_1104_states(self):
        tiles = fixture()
        with tempfile.TemporaryDirectory(prefix="meridian-sparse-") as tmp:
            root = Path(tmp)
            archive = root/"archive_data.h"
            header,binary = root/"meridian_sparse_data.h",root/"meridian.sparse"
            with mock.patch.object(ci8,"patches",return_value=tiles):
                ci8.write_header(root,archive)
                original = archive.read_bytes()
                self.assertFalse(binary.exists() or header.exists())
                ci8.write_header(root,archive,sparse=(header,binary))
                self.assertEqual(archive.read_bytes(),original)
            data = binary.read_bytes()
            macros = dict(re.findall(r"#define DL_SPARSE_(\w+) (\S+)",header.read_text()))
            self.assertEqual(int(macros["STATES"]),1104)
            self.assertEqual(int(macros["BYTES"]),len(data))
            self.assertEqual(macros["CRC32"],f"UINT32_C(0x{crc32(data):08x})")
            patches = int(macros["PATCHES"])
            entries = 1104*len(tiles)
            self.assertEqual(len(data),(4*entries+3*patches+15)&~15)
            desc = struct.unpack_from(f">{entries}I",data)
            self.assertEqual(desc[0::4],desc[1::4])
            self.assertEqual(desc[2]>>23,256)
            self.assertEqual(set(desc[3::4]),{0})
            for value in desc:
                self.assertLessEqual((value&0x7fffff)+(value>>23),patches)
            # Simulate the native big-endian word loads on a host of either
            # endianness. Indices and alignment padding remain single bytes.
            layout = f"{entries}I{patches}H"
            words = struct.pack("="+layout,*struct.unpack_from(">"+layout,data))
            native = root/"native.bin"
            native.write_bytes(words+data[len(words):])
            source,exe = root/"worker.c",root/"worker.exe"
            source.write_text(WORKER,encoding="ascii")
            compiler,env,_ = cook_lighting.host_compiler()
            cook_lighting.run([compiler,*cook_lighting.FLAGS,"-I"+str(root),"-I"+str(ci8.ROOT/"src"),
                               source,"-o",exe],env)
            cook_lighting.run([exe,native],env)

    def test_oversize_sidecar_is_not_published(self):
        with tempfile.TemporaryDirectory(prefix="meridian-sparse-") as tmp:
            root = Path(tmp)
            header,binary = root/"header.h",root/"patches.bin"
            with mock.patch.object(ci8,"patches",return_value=fixture()), mock.patch.object(sparse,"MAX_BYTES",1):
                with self.assertRaisesRegex(ValueError,"sparse lighting"):
                    ci8.write_header(root,root/"archive.h",sparse=(header,binary))
            self.assertFalse(header.exists() or binary.exists())
