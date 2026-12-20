"""Matched Meridian A/B study contracts without a ROM build or emulator."""
import copy
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

from tools import meridian_hybrid as study, object_cache, profile_meridian as profile


class HybridTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def test_sweeps_use_distinct_tags_and_only_timing_forces_two_ticks(self):
        args = self.root, self.root / "ares", 60, self.root / "study"
        with patch.object(profile, "run", return_value={}) as sweep, \
             patch.object(study, "check_submission", return_value=None), \
             patch.object(study.meridian_tour, "run", return_value={}) as tour, \
             patch.object(study, "evidence", side_effect=lambda *a, prelit: dict(project_inputs_sha256="p",
                          prelit=prelit, tiny3d_sha256="fast" if prelit else "t", source_sha256="s", ares_sha256="a")), \
             patch.object(study, "compare_phases", return_value={}), \
             patch.object(study, "compare_views", return_value={}):
            study.run(*args)
            with self.assertRaises(FileExistsError):
                study.run(*args)
        self.assertEqual([(c.kwargs["brass"], c.kwargs["lamps"], c.kwargs["meridian_hybrid"])
                          for c in sweep.call_args_list],
                         [(True, False, False), (True, False, True), (False, True, False), (False, True, True)])
        self.assertTrue(all(c.kwargs["meridian_fixed_ticks"] for c in sweep.call_args_list))
        self.assertEqual([c.kwargs["meridian_hybrid"] for c in tour.call_args_list], [False, True])
        self.assertTrue(all(c.args[0].vigil and c.args[0].stride == 12 for c in tour.call_args_list))
        self.assertEqual(len({c.kwargs["output_dir"] for c in tour.call_args_list}), 2)
        self.assertEqual(len({c.kwargs["build_tag"] for c in sweep.call_args_list + tour.call_args_list}), 6)

    def test_elapsed_and_submission_deltas_compare_like_phases(self):
        log = self.root / "profile.log"
        windows, lines = [], []
        for enabled in (0, 1):
            for phase, count in (("warmup", 60), ("measured", 120)):
                windows.append(dict(ticks_per_second=profile.RATE, debug=0, frames=count,
                                    samples=dict(elapsed=[20]*count, work=[15]*count)))
                lines.append(f"DL64 profile_end window={len(windows)}")
                if phase == "measured":
                    lines.append(f"DL64 hybrid_workload triangles={120*(100+enabled)}")
                lines.append(f"DL64 meridian_phase brass={enabled} phase={phase} frames={count}")
        log.write_text("\n".join(lines + [profile.END]))

        def measurement(*args, **kwargs):
            elapsed = dict(average_ms=30, p95_ms=34, p99_ms=38, max_ms=40, over_budget_frames=7)
            return dict(exact_frame_samples_available=True, audio_calls=1, selected_window_ids=[1],
                        video=dict(tracked=True, presents=120, presented_fps=33), slots={},
                        workload=dict(frames=120, geometry_modes=[1], drawn_min=1,
                                      triangles_min=90, triangles_max=110),
                        distributions=dict(elapsed=elapsed, work=elapsed.copy()))

        with patch.object(profile.profile_report, "parse_windows", return_value=(windows, False)), \
             patch.object(profile.profile_report, "make_report", side_effect=measurement):
            base = profile.analyze(log, brass=True, fixed_ticks=True)
            log.write_text(log.read_text().replace("triangles=12000", "triangles=1"))
            with self.assertRaisesRegex(ValueError, "triangle count"):
                profile.analyze(log, brass=True, fixed_ticks=True)
        base.update(source_settings_sha256="same", peak_sampled_heap_bytes=999)
        static = copy.deepcopy(base)
        static["modes"]["on"]["windows"] = [4,5,6]
        static["modes"]["on"]["elapsed"]["average_ms"] -= 2
        static["modes"]["on"]["workload"]["triangles_average"] -= 5
        static["modes"]["on"]["workload"]["triangles_total"] -= 5*120
        phases = study.compare_phases("orbit", base, static)["phases"]
        self.assertEqual(phases["matte"]["base"]["triangles_average"], 100)
        self.assertEqual(phases["polished"]["base"]["triangles_average"], 101)
        self.assertEqual(phases["polished"]["static_minus_base"]["average_ms"], -2)
        self.assertEqual(phases["polished"]["static_minus_base"]["triangles_average"], -5)
        static["modes"]["on"]["workload"]["drawn_min"] = 0
        with self.assertRaisesRegex(ValueError, "workload"):
            study.compare_phases("orbit", base, static)

    def test_rsp_comparison_keeps_both_frontends_hybrid(self):
        args = self.root, self.root/"ares", 60, self.root/"rsp"
        with self.assertRaisesRegex(ValueError, "timing ROMs"):
            study.run(*args,compare_rsp=True)
        with patch.object(profile, "run", return_value={}) as sweep, \
             patch.object(study, "check_submission", return_value=None), \
             patch.object(study, "evidence", side_effect=lambda *a, prelit: dict(project_inputs_sha256="p",
                          prelit=prelit, tiny3d_sha256="fast" if prelit else "t", source_sha256="s", ares_sha256="a")), \
             patch.object(study, "compare_phases", return_value={}):
            study.run(*args, capture=False, compare_rsp=True)
        self.assertEqual([c.kwargs["meridian_prelit"] for c in sweep.call_args_list], [False, True]*2)
        self.assertTrue(all(c.kwargs["meridian_hybrid"] for c in sweep.call_args_list))
        for call in sweep.call_args_list:
            study.build.build_tag_name(call.kwargs["build_tag"])

    def test_gameplay_replays_match_endpoints_across_all_four_roms(self):
        args = self.root, self.root/"ares", 60
        endpoints = list(profile.GAME_ROUTES)
        results = [dict(endpoints=endpoints) for _ in range(4)]
        with patch.object(profile, "run", side_effect=results) as sweep, \
             patch.object(study, "check_submission", return_value=None), \
             patch.object(study, "evidence", side_effect=lambda *a, prelit: dict(project_inputs_sha256="p",
                          prelit=prelit, tiny3d_sha256="fast" if prelit else "t", source_sha256="s", ares_sha256="a")), \
             patch.object(study, "compare_phases", return_value={}) as timing, \
             patch.object(study, "compare_lamps", return_value={}) as capture:
            study.run(*args, self.root/"good", routes=True)
            self.assertEqual([(c.kwargs["lamp_capture"], c.kwargs["meridian_hybrid"])
                              for c in sweep.call_args_list], [(False,False),(False,True),(True,False),(True,True)])
            self.assertTrue(all(c.kwargs["routes"] and c.kwargs["meridian_fixed_ticks"] for c in sweep.call_args_list))
            timing.assert_called_once()
            capture.assert_called_once()
            self.assertTrue(capture.call_args.kwargs["routes"])
            sweep.side_effect = results[:2] + [dict(endpoints=["wrong gate"])]*2
            with self.assertRaisesRegex(ValueError, "destinations"):
                study.run(*args, self.root/"bad", routes=True)

    def test_only_meridian_defaults_to_prelit_and_stock_is_available(self):
        build = study.build
        # Stop before reading the SDK. Explicit prelit requires a hybrid frontend.
        with patch.object(build.object_cache, "snapshot", side_effect=RuntimeError("snapshot")):
            with self.assertRaisesRegex(RuntimeError, "snapshot"):
                build.build_rom(None, meridian=True, meridian_prelit=True)
            with self.assertRaisesRegex(ValueError, "Prelit"):
                build.build_rom(None, meridian_prelit=True)
            with self.assertRaisesRegex(ValueError, "Prelit"):
                build.build_rom(None, meridian=True, meridian_hybrid=False, meridian_prelit=True)
            with self.assertRaisesRegex(RuntimeError, "snapshot"):
                build.build_rom(None, meridian=True, meridian_hybrid=False)
            with self.assertRaisesRegex(ValueError, "dedicated"):
                build.build_rom(None, meridian=True, meridian_routes=True, meridian_lamp_sweep=True)

    def test_hybrid_rom_must_really_submit_packets(self):
        log = self.root / "guest.log"
        log.write_text("DL64 hybrid_ready models=9 packets=63 triangles=1486 packet_bytes=14112\n")
        result = dict(log=log, log_sha256=object_cache.digest(log))
        self.assertEqual(study.check_submission(result, True)["packets"], 63)
        with self.assertRaisesRegex(ValueError, "packet setup"):
            study.check_submission(result, False)
        log.write_text("")
        with self.assertRaisesRegex(ValueError, "Changed"):
            study.check_submission(result, True)
        result["log_sha256"] = object_cache.digest(log)
        with self.assertRaisesRegex(ValueError, "packet setup"):
            study.check_submission(result, True)

    def test_lamp_views_verify_each_step_and_the_five_following_frames(self):
        keys = list(study.lamp_keys())
        self.assertEqual(len(keys), 120)
        self.assertEqual(keys[30:36], [1]*6)
        self.assertEqual(keys[66:72], [int("444440444044",5)+1]*6)
        self.assertEqual(keys[-1], 5**12)
        with self.assertRaisesRegex(ValueError, "Lamp readback"):
            study.build.build_rom(None, meridian_lamp_capture=True)
        lines = [f"DL64 lamp_view id={i} key={key} reads=64 errors=0\n"
                 for i, key in enumerate(keys, 1)]
        log = self.root / "lamps.log"
        log.write_text("".join(lines))
        result = dict(log=log, source_settings_sha256="matched")
        same, changed = self.root/"a", self.root/"b"
        same.write_bytes(b"a")
        changed.write_bytes(b"b")
        with patch.object(study.meridian_movie, "decode", side_effect=[
                [same]*120, [same]*67+[changed]+[same]*52]):
            views = study.compare_lamps(self.root, result, result)
        self.assertEqual(views["different_frames"], [68])
        self.assertEqual(views["identical_frames"], 119)
        log.write_text("".join(lines).replace("errors=0","errors=1",1))
        with self.assertRaisesRegex(ValueError, "streaming error"):
            study.compare_lamps(self.root, result, result)

    def test_provenance_binds_build_flags_and_exact_input_list(self):
        tag = "hybrid-orbit-static"
        inputs = self.root / "inputs.json"
        manifest = self.root / "build" / study.build.build_tag_name(tag) / "build.json"
        rows = [dict(path=str(self.root / "content/meridian.json"), sha256="scene")]
        object_cache.write_json(inputs, rows)
        lib=self.root/"lib.a"
        lib.write_bytes(b"stock")
        dep=dict(library=str(lib), library_sha256=object_cache.digest(lib), revision=study.build_tiny3d.REVISION,
                 patches=[dict(path=p.relative_to(study.build_tiny3d.ROOT).as_posix(),sha256=object_cache.digest(p))
                          for p in study.build_tiny3d.patch_inputs()])
        data = dict(build_tag=tag, meridian_hybrid=True, meridian_fixed_ticks=True, meridian_prelit=False, signature="build",
                    meridian_fades=dict(nave=dict(bytes=129360)),
                    rom_sha256="rom", input_manifest=str(inputs), input_manifest_sha256=object_cache.digest(inputs),
                    input_hashes=rows, renderer_dependency=dep)
        object_cache.write_json(manifest, data)
        (self.root/"log").write_text("DL64 nave_cache bytes=129360\n")
        result = dict(rom_sha256="rom", build_id="build", source_sha256="source", ares_sha256="ares",
                      tested_rom="artifact", log="log", log_sha256="digest", run_status="complete")
        with patch.object(study, "ROOT", self.root):
            proof = study.evidence(self.root, tag, result, True, True)
            self.assertEqual(proof["build_manifest_sha256"], object_cache.digest(manifest))
            self.assertEqual((self.root / proof["build_manifest"]).read_bytes(), manifest.read_bytes())
            with self.assertRaisesRegex(ValueError, "mismatched"):
                study.evidence(self.root, tag, result, False, True)
            with self.assertRaisesRegex(ValueError, "mismatched"):
                study.evidence(self.root, tag, result, True, True, prelit=True)
            lib.write_bytes(b"other")
            with self.assertRaisesRegex(ValueError, "Tiny3D"):
                study.evidence(self.root, tag, result, True, True)
            inputs.write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "mismatched"):
                study.evidence(self.root, tag, result, True, True)

    def test_vigil_uses_exact_poses_and_counts_changed_pixels_once(self):
        cue = study.meridian_vigil.vigil_views(12)[0]
        pair = []
        for name in ("base", "static"):
            path = self.root / ("vigil-" + name) / "frame-0001.png"
            path.parent.mkdir()
            image = Image.new("RGB", (320, 165))
            if name == "static":
                image.putpixel((3, 6), (8, 17, 8))
            image.save(path)
            view = dict(cue, pose="same", shadow_strength=4, window={"mode": 5},
                        palette=dict(key=1, gate=0, reads=32, errors=0), sha256=object_cache.digest(path))
            pair.append(dict(views=[view], settings_source_sha256="same"))
        with patch.object(study.meridian_vigil, "vigil_views", return_value=[cue]):
            result = study.compare_views(self.root, *pair)
            self.assertEqual(result["changed_pixels"], 1)
            self.assertEqual(result["differences"][0]["max_channel_error"], 17)
            pair[1]["views"][0]["pose"] = "different"
            with self.assertRaisesRegex(ValueError, "pose"):
                study.compare_views(self.root, *pair)
