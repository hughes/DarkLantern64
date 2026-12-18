"""Compare cooked Meridian shadow palettes with the runtime grade."""
from array import array
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from tools import archive_transport as transport, cook_lighting


HOST = r"""
#include <stdio.h>
#include "meridian_eclipse.h"
#include "archive_data.h"

_Static_assert(CHAMBER_COOKED_GRADE == EXPECTED_GRADE, "Wrong cooked grade");
_Static_assert(ARCHIVE_TILES == 2 && PIER_SHADE_TILE == 1, "Unexpected test tiles");

#define WRITE(a) do { if(fwrite((a),sizeof(a),1,out)!=1)return 3; } while(0)

int main(int argc,char **argv){
    if(argc!=2 || ((uintptr_t)archive_uniform & 15))return 1;
    FILE *out=fopen(argv[1],"wb");
    if(!out)return 2;
    for(unsigned level=0;level<=4;++level){
        static uint16_t expected[65536];
        for(unsigned x=0;x<65536;++x)
            expected[x]=dl_eclipse_mix_ci8(x,CHAMBER_COOKED_GRADE,4-level);
        WRITE(expected);
        for(unsigned i=0;i<ARCHIVE_TILES;++i){
            if(level==4)WRITE(archive_full[i]);
            else if(!level)WRITE(archive_dark[i]);
            else WRITE(archive_uniform[3*i+level-1]);
        }
    }
    WRITE(archive_indices);
    WRITE(archive_radiance);
    WRITE(archive_response);
    WRITE(archive_ordinal);
    WRITE(archive_offset);
    WRITE(archive_prefix);
    return fclose(out)!=0;
}
"""


class UniformTests(unittest.TestCase):
    def test_all_rgb5551_values_and_emitted_rows(self):
        # Identical tiles isolate the shared pier exception. The second
        # color receives no lamp contribution but still needs exposure.
        colors = [(9,6,3),(7,1,1)]
        rows = [transport.calibrated(c,[1]*3+[lamp]*3+[0]*33)
                for c,lamp in zip(colors,(1,0))]
        indices,table = transport.fit(colors,rows)
        tiles = [(name,i,indices*1024,table,rows) for i,name in enumerate(("nave-01","pier-shade"))]
        compiler,env,_ = cook_lighting.host_compiler()
        with tempfile.TemporaryDirectory(prefix="meridian-uniform-") as tmp:
            folder = Path(tmp)
            source,exe = folder/"check.c",folder/"check.exe"
            header,result = folder/"archive_data.h",folder/"colors.bin"
            source.write_text(HOST,encoding="ascii")
            original = []
            for grade in (0,1,2):
                with mock.patch.object(transport,"patches",return_value=tiles):
                    transport.write_header(folder,header,grade=grade)
                cook_lighting.run([compiler,*cook_lighting.FLAGS,"-I"+str(transport.ROOT/"src"),
                                   f"-DEXPECTED_GRADE={grade}",source,"-o",exe],env)
                cook_lighting.run([exe,result],env)
                with result.open("rb") as stream:
                    for level in range(5):
                        lookup,normal,pier = array("H"),array("H"),array("H")
                        lookup.fromfile(stream,65536)
                        normal.fromfile(stream,256)
                        pier.fromfile(stream,256)
                        if grade==0:
                            original.append(normal)
                        with self.subTest(grade=grade,level=level):
                            cooked = array("H",(transport.eclipse_mix_ci8(x,grade,4-level)
                                                for x in range(65536)))
                            self.assertEqual(cooked,lookup)
                            self.assertEqual(pier,original[level])
                            self.assertEqual(normal,array("H",(lookup[x] for x in original[level])))
                    if grade==0:
                        raw = stream.read()
                    else:
                        self.assertEqual(stream.read(),raw)
