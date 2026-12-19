"""Keep the DFS tour rows equivalent to the original six-decimal C literals."""
from hashlib import sha256
import math
from pathlib import Path
import struct
import tempfile
import unittest
from zlib import crc32

from tools import meridian_cameras, meridian_procession, meridian_scene, meridian_tour, meridian_trials


ROW = struct.Struct(">6f12B5B3x3f")


def original_float(value):
    return struct.unpack(">f",struct.pack(">f",float(f"{value:.6f}")))[0]


class CameraTableTests(unittest.TestCase):
    def cook(self,views,*,nocturne=True,trials=True,resident=False):
        with tempfile.TemporaryDirectory() as tmp:
            header,binary = Path(tmp)/"capture_views.h",Path(tmp)/"meridian.cameras"
            report = meridian_cameras.write_cameras(views,header,binary,
                    nocturne=nocturne,trials=trials,resident=resident)
            defines = header.read_text(encoding="ascii").splitlines()
            data = binary.read_bytes()
            payload = len(views)*ROW.size
            self.assertEqual(report["count"],len(views))
            self.assertEqual(report["bytes"],len(data))
            self.assertEqual(report["crc32"],crc32(data))
            self.assertEqual(report["sha256"],sha256(data).hexdigest())
            self.assertIn(f"#define DL_CAPTURE_VIEW_COUNT {len(views)}",defines)
            self.assertIn("#define DL_CAPTURE_STRIDE 1",defines)
            self.assertIn(f"#define DL_CAMERA_BYTES {len(data)}",defines)
            self.assertIn(f"#define DL_CAMERA_CRC32 UINT32_C(0x{crc32(data):08x})",defines)
            self.assertEqual(data[payload:],bytes(-payload%16))
            return list(ROW.iter_unpack(data[:payload]))

    def test_complete_procession_and_gate(self):
        views = meridian_procession.procession_views()
        rows = self.cook(views)
        self.assertEqual((len(rows),ROW.size),(870,56))
        for i,(v,row) in enumerate(zip(views,rows,strict=True)):
            camera = [*v["position"],math.radians(v["yaw"]),math.radians(v["pitch"]),v["animation_time"]]
            self.assertEqual(row[:6],tuple(map(original_float,camera)),v["id"])
            self.assertEqual(round(row[5]*60),2*i)
            self.assertEqual(row[6:18],tuple(v["levels"]))
            cut = i==0 or views[i-1]["shot"]!=v["shot"]
            self.assertEqual(row[18:23],(v["door_open"],1,1,cut,0))
            self.assertEqual(row[23:],(0,0,0))
        # A camera cut starts the gate shot. The door opens later in that shot.
        threshold = next(i for i,v in enumerate(views) if v["shot"]=="Threshold")
        self.assertEqual((rows[threshold][18],rows[threshold][21]),(0,1))
        opening = threshold+meridian_procession.OPEN_AT
        self.assertEqual((rows[opening][18],rows[opening][21]),(1,0))

    def test_resident_overrides_only_detail_and_preserves_escort(self):
        views = meridian_trials.trial_views(12)
        normal = self.cook(views)
        resident = self.cook(views,resident=True)
        self.assertTrue(any(v["escort"] for v in views))
        for v,row,fixed in zip(views,normal,resident,strict=True):
            self.assertEqual(row[19:21],(v["detail"],v["probes"]))
            self.assertEqual(fixed,row[:19]+(0,)+row[20:])
            self.assertEqual(row[22],bool(v["escort"]))
            self.assertEqual(row[23:],tuple(map(original_float,v["escort"] or (0,0,0))))

    def test_archive_pass_advances_with_the_patrol_stride(self):
        frames = [v for v in meridian_trials.trial_views() if v["escort"]]
        self.assertEqual(len(frames),120)
        for a,b in zip(frames,frames[1:]):
            # The staged position only replaces the render copy. Its feet
            # still sample the distance clock of the live patrol.
            travel = (b["animation_time"]-a["animation_time"])*meridian_scene.WATCH_SPEED
            self.assertEqual(a["escort"][:2],b["escort"][:2])
            self.assertAlmostEqual(b["escort"][2]-a["escort"][2],travel)

    def test_plain_tour_defaults_and_odd_length_dma_padding(self):
        views = meridian_tour.tour_views(24)[:3]
        rows = self.cook(views,nocturne=False,trials=False)
        for row in rows:
            self.assertEqual(row[6:18],(4,)*12)
            self.assertEqual(row[18],0)

    def test_malformed_views_do_not_pack(self):
        view = meridian_procession.procession_views()[0]
        with self.assertRaises(ValueError):
            self.cook([])
        with self.assertRaises(ValueError):
            self.cook([view],trials=True,nocturne=False)
        for change in (dict(position=[0,1]),dict(position=[0,1,math.nan]),
                       dict(yaw=math.inf),dict(pitch=False),dict(door_open=1),
                       dict(escort=[0,1]),dict(animation_time=math.nan),
                       dict(levels=[4]*11),dict(levels=[4]*11+[5]),
                       dict(levels=[False]+[4]*11)):
            with self.subTest(change=change),self.assertRaises(ValueError):
                self.cook([dict(view,**change)])
