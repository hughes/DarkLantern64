"""Meridian is a bounded standalone scene with paired dust comparison views."""
import json
from pathlib import Path
import unittest

from tools import build, capture_ares, meridian_scene, meridian_tour, profile_meridian


class MeridianSceneTests(unittest.TestCase):
    def test_export_reproduces_every_mesh_and_scene(self):
        content = meridian_scene.CONTENT
        data, meshes = meridian_scene.generate()
        self.assertEqual(json.loads((content/"meridian.json").read_bytes()), data)
        for uri, source in meshes.items():
            self.assertEqual((content/uri).read_text(encoding="ascii"), source, uri)
        referenced = {a["uri"] for a in data["assets"]}
        referenced.update(m["texture"]["uri"] for m in data["materials"] if "texture" in m)
        self.assertEqual({p.name for p in (content/"meridian").iterdir() if p.is_file()},
                         {Path(uri).name for uri in referenced if uri.startswith("meridian/")})

    def test_chamber_surfaces_stay_ci8_and_inside_tmem(self):
        data, _ = meridian_scene.generate()
        specs = [m["texture"] for m in data["materials"] if "texture" in m]
        self.assertGreater(len(specs), 40)
        for spec in specs:
            self.assertEqual(spec["format"], "CI8")
            self.assertLessEqual(spec["width"]*spec["height"], 2048)

    def test_tour_boards_sample_the_same_two_tick_camera_path(self):
        frames = meridian_tour.tour_views()
        self.assertEqual(len(frames), 855)
        self.assertEqual(2*meridian_tour.FPS, 60)
        self.assertEqual(meridian_tour.tour_views(12), frames[::12])
        self.assertEqual(meridian_tour.tour_views(24), frames[::24])
        for i, frame in enumerate(frames):
            self.assertEqual(round(frame["animation_time"]*60), 2*i)
            self.assertLess(abs(frame["pitch"]), 70)
            if i and frame["shot"] == frames[i-1]["shot"]:
                self.assertLess(max(abs(x-y) for x,y in zip(frame["position"],frames[i-1]["position"])), .08)

    def test_capture_controls_hold_pose_and_revisit_exact_phases(self):
        data, _ = meridian_scene.generate()
        views = capture_ares.validate_views(data)
        poses = [{k:v for k,v in view.items() if k not in ("id","animation_time")} for view in views[:3]]
        self.assertEqual(poses, [poses[0]]*3)
        self.assertEqual(views[0]["animation_time"], views[1]["animation_time"])
        self.assertNotEqual(views[1]["animation_time"], views[2]["animation_time"])
        extended = capture_ares.meridian_sequence(views)
        self.assertEqual(extended[:len(views)],views)
        frames = extended[len(views):]
        self.assertEqual(len(frames),6*capture_ares.MOTION_FPS)
        self.assertEqual(len({v["id"] for v in extended}),len(extended))
        for i,v in enumerate(frames):
            self.assertEqual(v["animation_time"],i/capture_ares.MOTION_FPS)
            self.assertEqual({k:v[k] for k in poses[0]},poses[0])
        with self.assertRaises(ValueError):
            capture_ares.meridian_sequence(views[1:])

    def test_incompatible_builds_rejected_before_cook(self):
        for kwargs in (dict(meridian=True,lantern_lab=True),dict(meridian=True,renderer="cpu"),
                       dict(meridian=True,level=Path("content/first_room.json")),
                       dict(meridian=True,meridian_motion=True),dict(meridian_sweep=True),
                       dict(meridian=True,meridian_tour=1),
                       dict(meridian=True,capture=True,meridian_tour=2),
                       dict(meridian=True,capture=True,meridian_tour=1,meridian_motion=True),
                       dict(meridian=True,meridian_sweep=True,capture=True),
                       dict(meridian=True,meridian_sweep=True,debug_overlay=True)):
            with self.subTest(kwargs=kwargs), self.assertRaisesRegex(ValueError,"[Mm]eridian"):
                build.build_rom(Path("unused"),**kwargs)

    def test_incomplete_profile_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "completion marker"):
            profile_meridian.analyze(Path(__file__))
