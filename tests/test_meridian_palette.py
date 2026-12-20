"""Exercise the ROM's incremental fixed-point evaluator with the C host compiler."""
from itertools import combinations, groupby, product
from pathlib import Path
import struct
import tempfile
import unittest
from unittest import mock

from tools import archive_transport as ci8, cook_lighting, meridian_nocturne, meridian_tour


WORKER = r"""
#include <stdio.h>
#include "meridian_palette.h"
/* Check prefix membership against direct quantization, including weak
 * terms beyond the last cutoff and the old full/half thresholds (4/8). */
static int valid_prefixes(void){
    for(unsigned g=0;g<ARCHIVE_TILES*CHAMBER_GROUPS;++g){
        for(unsigned d=1;d<=8;++d){
            unsigned n=archive_prefix[g*8+d-1];
            if(n>archive_offset[g+1]-archive_offset[g])return 0;
            for(unsigned j=archive_offset[g];j<archive_offset[g+1];++j){
                uint64_t term=archive_response[j];
                uint64_t full=archive_radiance[g/CHAMBER_GROUPS][term>>48];
                bool changed=false;
                for(unsigned shift=0;shift<=32;shift+=16){
                    unsigned base=(full>>shift)&65535,loss=((term>>shift)&65535)*d;
                    unsigned q=base>loss?(base-loss)>>2:0;
                    if(archive_channel[q]!=archive_channel[base>>2])changed=true;
                }
                if(changed!=(j-archive_offset[g]<n))return 0;
            }
        }
    }
    return 1;
}
int main(int argc,char **argv){
    if(argc!=3)return 1;
    if(!valid_prefixes())return 4;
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

    def test_disabled_detail_only_drains_the_existing_set(self):
        views = [dict(shot="Clock",levels=list(ci8.FULL),detail=i==0) for i in range(13)]
        def cue(i,mask,reads=16):
            return (f"DL64 cue frame={i+1} key=244140625 binds=1 evals=0 lo={mask} hi=0 "
                    f"pages={16 if mask else 0} resident=16 reads={reads} bytes={3072*reads}")
        lines = [cue(i,int(i<12)) for i in range(13)]
        meridian_tour.verify_cues(views,lines)
        for i,line in [(1,cue(1,2)),(1,cue(1,1,17)),(12,cue(12,1))]:
            with self.assertRaises(ValueError):
                meridian_tour.verify_cues(views,lines[:i]+[line]+lines[i+1:])
        views[1]["shot"]="Shelves"
        with self.assertRaises(ValueError):
            meridian_tour.verify_cues(views,lines)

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
        # Exercise every pair and all combined losses from two to eight.
        for a,b in combinations(range(ci8.LIGHTS),2):
            for x,y in product(range(4),repeat=2):
                state = list(ci8.FULL)
                state[a],state[b] = x,y
                states.append(tuple(state))
        states += [tuple((i*7+j*i*i+3*j)%5 for i in range(12)) for j in range(7)]
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            with mock.patch.object(ci8,"patches",return_value=tiles):
                ci8.write_header(folder,folder/"archive_data.h")
            raw = evaluate(folder,states)
        expected = bytearray()
        compact = [ci8.compact(indices,table) for _,_,indices,table,_ in tiles]
        for state in states:
            for _,base,active in compact:
                full = base.copy()
                for j,(r,g,b) in enumerate(ci8.palette(active,state)):
                    full[j] = (r<<11)|(g<<6)|(b<<1)|1
                expected.extend(struct.pack("=256H",*full))
        self.assertEqual(len(raw),len(expected))
        self.assertTrue(raw==expected,"Cached RGB555 palettes diverged from absolute lamp evaluation")
