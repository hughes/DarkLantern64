"""Exercise the ROM's incremental fixed-point evaluator with the C host compiler."""
from itertools import groupby
from pathlib import Path
import struct
import tempfile
import unittest
from unittest import mock

from tools import archive_transport as ci8, cook_lighting, meridian_nocturne, meridian_tour


WORKER = r"""
#include <stdio.h>
#include "meridian_palette.h"
int main(int argc,char **argv){
    if(argc!=3)return 1;
    FILE *input=fopen(argv[1],"rb"),*output=fopen(argv[2],"wb");
    if(!input||!output)return 2;
    static DlChamberPalette cache[ARCHIVE_TILES];
    uint8_t levels[CHAMBER_GROUPS];
    while(fread(levels,1,sizeof levels,input)==sizeof levels){
        for(unsigned t=0;t<ARCHIVE_TILES;++t){
            unsigned count=t==PIER_SHADE_TILE?1:CHAMBER_GROUPS;
            uint32_t key=chamber_key(levels,count);
            const uint16_t *palette=chamber_palette(&cache[t],t,levels,count,key);
            if(fwrite(palette,2,256,output)!=256)return 3;
        }
    }
    return fclose(input)||fclose(output);
}
"""


def evaluate(folder,states):
    compiler,env,_ = cook_lighting.host_compiler()
    source,exe = folder/"evaluate.c",folder/"evaluate.exe"
    source.write_text(WORKER,encoding="ascii")
    inputs,output = folder/"inputs.bin",folder/"colors.bin"
    inputs.write_bytes(b"".join(bytes(s) for s in states))
    cook_lighting.run([compiler,*cook_lighting.FLAGS,"-I"+str(folder),"-I"+str(ci8.ROOT/"src"),
                       source,"-o",exe],env)
    cook_lighting.run([exe,inputs,output],env)
    return output.read_bytes()


class MeridianPaletteTests(unittest.TestCase):
    def test_cue_verification_rejects_wrong_frame_state_or_missing_texture(self):
        view = dict(levels=list(ci8.FULL))
        sample = "DL64 cue frame=1 key=244140625 binds=9 evals=3 ticks=100"
        meridian_tour.verify_cues([view],[sample])
        for token in ("frame=1","key=244140625","binds=9"):
            with self.assertRaises(ValueError):
                meridian_tour.verify_cues([view],[sample.replace(token,token.split("=")[0]+"=0")])
        with self.assertRaises(ValueError):
            meridian_tour.verify_cues([view],[])

    def test_history_independence_including_blackout_and_shared_pier(self):
        colors = [(31,31,31),(2,1,0),(17,3,14),(31,31,31)]
        tiles = []
        for i,name in enumerate(("nave-01","pier-shade")):
            rows = []
            for n,color in enumerate(colors):
                weights = tuple((j+n*5)%11 if not i or j<6 else 0 for j in range(39))
                rows.append(ci8.calibrated(color,weights))
            indices,table = ci8.fit(colors,rows)
            tiles.append((name,i,indices*512,table,rows))
        states = [s for s,_ in groupby(tuple(v["levels"]) for v in meridian_nocturne.nocturne_views())]
        # Simulate tiles skipped by culling, endpoint shortcuts and repeated draws.
        states += [ci8.DARK,states[23],ci8.FULL,states[23],states[23],states[9],states[-3]]
        states += [(q,)*12 for q in range(5)]
        states += [tuple(q if i==lamp else 4 for i in range(12)) for lamp in range(12) for q in range(4)]
        states += [tuple((i*7+j*i*i+3*j)%5 for i in range(12)) for j in range(7)]
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            with mock.patch.object(ci8,"patches",return_value=tiles):
                ci8.write_header(folder,folder/"archive_data.h")
            raw = evaluate(folder,states)
        expected = bytearray()
        for state in states:
            for _,_,indices,table,_ in tiles:
                _,full,active = ci8.compact(indices,table)
                for j,(r,g,b) in enumerate(ci8.palette(active,state)):
                    full[j] = (r<<11)|(g<<6)|(b<<1)|1
                expected.extend(struct.pack("=256H",*full))
        self.assertEqual(len(raw),len(expected))
        self.assertTrue(raw==expected,"Cached RGB555 palettes diverged from absolute lamp evaluation")
