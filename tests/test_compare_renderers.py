"""Exercise the study CLI and retained evidence without an SDK, ROM build or Ares process."""
import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from tools import compare_renderers as study


class RendererStudy(unittest.TestCase):
    def setUp(self):
        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        self.root = Path(stack.enter_context(tempfile.TemporaryDirectory())).resolve()
        stack.enter_context(patch.object(study, "ROOT", self.root))
        self.build = stack.enter_context(patch.object(study.build, "build_rom", side_effect=self.make_fixture))
        self.ares = stack.enter_context(patch.object(study.smoke_ares, "exercise", side_effect=self.exercise))
        self.out = self.root / "out"
        self.sdk = self.root / "sdk"
        self.exe = self.root / "ares.exe"
        self.exe.write_bytes(b"emulator")
        self.settings = self.root / "input.bml"
        self.settings.write_text("Video\n  Driver: Original\n")
        (self.root / "content").mkdir()
        for level in [v[0] for v in study.SCENES.values()] + ["level_bundle"]:
            (self.root / "content" / (level + ".json")).write_text('{"views":[{}]}')

    def make_fixture(self, sdk, **options):
        self.assertEqual(sdk, self.sdk)
        name = study.build.build_tag_name(options["build_tag"])
        folder = self.root / "build" / name
        folder.mkdir(parents=True)
        rom = folder.with_suffix(".z64")
        rom.write_bytes(name.encode())
        source = options.get("level") or options["bundle"]
        inputs = study.object_cache.snapshot([source])
        record = folder / "inputs.json"
        study.object_cache.write_json(record, dict(recipe_signature=name, inputs=inputs))
        manifest = {key: str(v.relative_to(self.root)) if isinstance(v, Path) else v for key, v in options.items()}
        manifest.update(signature=name, sdk=str(sdk), rom=str(rom.relative_to(self.root)), rom_sha256=study.object_cache.digest(rom),
                        source_sha256="source", input_hashes=inputs, input_manifest=str(record),
                        input_manifest_sha256=study.object_cache.digest(record), static_image_bytes=1,
                        renderer_dependency={"library_sha256": "tiny3d"},
                        level_catalog={"levels": [{"id": "bafford-district", "content": {"id": "district"}}]})
        study.object_cache.write_json(folder / "build.json", manifest)
        return rom

    def exercise(self, exe, settings, rom, name, end, timeout, digest, *, provenance):
        self.assertEqual(exe, self.exe)
        self.assertEqual(timeout, 42)
        self.assertEqual(study.object_cache.digest(rom), digest)
        self.assertEqual(provenance["build_id"], rom.stem)
        self.assertEqual(settings.read_text().count("Driver: None"), 2)
        options = self.build.call_args.kwargs
        log = rom.with_suffix(".log")
        lines = ["DL64 hybrid_ready models=2 packets=3 triangles=4 packet_bytes=5"] if options["scene_hybrid"] else []
        if "level" in options:
            lines.append(f"DL64 level_start id={options['level'].stem} preset={options['start_preset'] or 'default'} heap=1/2")
        log.write_text("\n".join([*lines, end]) + "\n")
        return dict(passed=True, log=str(log), tested_rom=str(rom),
                    settings_source_sha256=study.object_cache.digest(settings))

    def invoke(self, *args, status=0):
        cli = [*args, "--output", str(self.out), "--sdk", str(self.sdk), "--ares", str(self.exe),
               "--settings", str(self.settings), "--timeout", "42"]
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()) as errors:
            code = study.main(cli)
        self.assertEqual(code, status, errors.getvalue())
        report = json.loads((self.out / "report.json").read_bytes())
        self.assertEqual(report["passed"], status == 0)
        self.assertEqual(self.settings.read_text(), "Video\n  Driver: Original\n")
        return report

    def test_registry_and_route_modes(self):
        for variant in study.VARIANTS:
            for scene in (*study.SCENES, "district"):
                for capture in (False, True):
                    _, options, _, _, _ = study.plan(scene, variant, capture)
                    study.build.build_tag_name(options["build_tag"])
                    self.assertEqual(options["scene_hybrid"], variant not in ("stock", "aa"))
                    self.assertEqual(options["hardware_aa"], variant in ("aa", "both", "full"))
                    self.assertEqual(options["scene_detail"], variant in ("detail", "full"))
        self.assertEqual(study.plan("upper", "stock", False)[1]["start_preset"], "upper-gallery")
        self.assertIsNone(study.plan("upper", "hybrid", True)[1]["start_preset"])
        self.assertEqual(study.plan("court", "stock", False)[2:], ("DL64 profile_end window=33", None, (3, 30)))
        self.assertTrue(study.plan("lab", "stock", False)[1]["lantern_lab"])
        self.assertEqual(study.plan("lab", "stock", False)[1]["start_preset"], "wide")
        self.assertEqual(study.plan("guards", "hybrid", False)[1]["start_preset"], "two-guards")

    def test_matching_capture_and_optional_visual_changes(self):
        def frame(value):
            return {1: (320, 240, bytes([value]) * (320*240*3))}
        with patch.object(study.capture_ares, "decode_captures", side_effect=map(frame, (1, 1, 2, 2, 3, 4))):
            report = self.invoke("entry", "--capture-only", "--variants", *study.VARIANTS)
        parity = [row["variants"] for row in report["comparisons"] if row["comparison"] == "equivalent"]
        self.assertEqual(parity, [["stock", "hybrid"], ["aa", "both"]])
        self.assertEqual(report["comparisons"][1]["viewport_changed_views"], [1])
        self.assertTrue((self.out / "hybrid/entry-cap.build.json").exists())
        self.assertEqual((self.out / "stock/entry-cap-1.rgb").stat().st_size, 320*240*3)

    def test_even_hud_only_rgb_difference_fails_parity(self):
        pixels = bytes(320*240*3)
        with patch.object(study.capture_ares, "decode_captures", side_effect=[
                {1: (320, 240, pixels)}, {1: (320, 240, b"x" + pixels[1:])}]):
            report = self.invoke("room", "--capture-only", status=1)
        self.assertEqual(report["comparisons"][0]["rgb_changed_views"], [1])
        self.assertEqual(report["comparisons"][0]["viewport_changed_views"], [])

    def test_missing_timing_evidence_retains_other_run(self):
        timing = dict(exact_frame_samples_available=True, audio_calls=1, complete_windows=8, frames=480,
                      video=dict(tracked=True, presented_fps=60, repeats=0), distributions=dict(work=dict(average_ms=9)))
        with patch.object(study.profile_report, "make_report", side_effect=[dict(timing, audio_calls=0), timing]) as parse:
            report = self.invoke("lab", "--timing-only", status=1)
        self.assertEqual(parse.call_args.kwargs, dict(target_fps=60, skip_windows=2, max_windows=8))
        self.assertIn("stock/lab", report["failures"][0])
        self.assertEqual(report["runs"]["hybrid/lab"]["work_ms"], 9)

    def test_district_performance_rejection_is_preserved(self):
        with patch.object(study.district, "decode_log", return_value=dict(functional_passed=True)) as decode, \
                patch.object(study.performance, "decode_performance", return_value=dict(accepted=False, failures=["stall"])), \
                patch.object(study.capture_ares, "decode_captures", return_value={}) as captures:
            report = self.invoke("district", "--variants", "stock", status=1)
        self.assertEqual([call.kwargs["wall_time"] for call in decode.call_args_list], [True, False])
        self.assertTrue(self.build.call_args_list[0].kwargs["bafford_district_performance_test"])
        self.assertTrue(self.build.call_args_list[1].kwargs["bafford_district_test_capture"])
        self.assertEqual(captures.call_args.args[1:], (3, (320, 240)))
        self.assertEqual(report["runs"]["stock/district"]["failures"], ["stall"])

    def test_changed_rom_fails_before_ares(self):
        def stale(*args, **kwargs):
            rom = self.make_fixture(*args, **kwargs)
            rom.write_bytes(b"stale")
            return rom
        self.build.side_effect = stale
        report = self.invoke("patrol", "--variants", "stock", "--timing-only", status=1)
        self.ares.assert_not_called()
        self.assertIn("ROM differs", report["failures"][0])

    def test_changed_source_during_emulation_fails(self):
        def stale(*args, **kwargs):
            result = self.exercise(*args, **kwargs)
            self.build.call_args.kwargs["level"].write_bytes(b"changed")
            return result
        self.ares.side_effect = stale
        report = self.invoke("moon", "--capture-only", "--variants", "hybrid", status=1)
        self.assertIn("Build input changed", report["failures"][0])

    def test_source_and_environment_are_required_for_visual_comparisons(self):
        row = dict(name="moon-cap", source="level", project="snapshot", ares="exe", settings="profile", variant="stock")
        for field in ("source", "project", "ares", "settings"):
            with self.assertRaisesRegex(ValueError, "Unmatched " + field):
                study.compare(row, dict(row, variant="full", **{field: "other"}))
