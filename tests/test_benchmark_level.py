"""Resident editor benchmark, isolated from the SDK, emulator and actual user settings."""
import contextlib
import io
import json
from pathlib import Path
import unittest
from unittest.mock import patch

import test_compare_renderers as renderer_fixture
from test_sponza_performance import log
from tools import benchmark_level as bench


class EditorBenchmarkTests(unittest.TestCase):
    def sample(self, raw, windows=6):
        return bench.summarize(raw, Path("test.log"), "sponza_courtyard", "courtyard", windows)[0]

    def test_rank_by_refresh_and_keep_work_overruns_separate(self):
        ordinary = self.sample(log())
        self.assertTrue(bench.finish([ordinary])["within_budget"])
        buffered = self.sample(log(spike=True))
        buffered["start"] = "buffered"
        report = bench.finish([ordinary, buffered])
        self.assertTrue(report["all_refreshes_presented"])
        self.assertFalse(report["within_budget"])
        self.assertEqual(report["worst_start"], "buffered")
        self.assertEqual(buffered["music_underruns"], 2)
        slow = self.sample(log(fps=30))
        slow["start"] = "slow"
        report = bench.finish([ordinary, buffered, slow])
        self.assertFalse(report["all_refreshes_presented"])
        self.assertEqual(report["worst_start"], "slow")

    def test_terminal_or_missing_gameplay_is_never_a_pass(self):
        caught = self.sample(log(terminal=True), windows=30)
        self.assertEqual(caught["terminal"], "caught")
        self.assertIsNone(bench.finish([caught])["worst_start"])
        self.assertFalse(bench.finish([caught, self.sample(log())])["within_budget"])
        for raw in (log(tracked=False), log().replace(b"preset=courtyard", b"preset=other"),
                    log() + b"DL64 capture_start\n", log().split(b"DL64 profile_end window=7")[0]):
            with self.subTest(length=len(raw)), self.assertRaises(ValueError):
                self.sample(raw)

    def test_single_start_and_unsupported_source(self):
        self.assertEqual(bench.starts({"test_starts": [{"id": "roof"}]}, "roof"), ["roof"])
        self.assertEqual(bench.starts({}), ["default"])
        with self.assertRaisesRegex(ValueError, "Unknown"):
            bench.starts({}, "roof")
        for profile in ("streamed-mission", "external-scale-study"):
            with self.assertRaisesRegex(ValueError, "resident"):
                bench.starts({"authoring_profile": profile})

    def test_editor_rechecks_recorded_runtime_paths_relative_to_project(self):
        rows = [dict(path=str(bench.ROOT / name), sha256="hash") for name in
                ("tools/build.py", "src/game.c", "content/room.json", "build/cooked.h")]
        self.assertEqual(bench.runtime_inputs({"input_hashes": rows}), [
            {"uri": "code:tools/build.py", "sha256": "hash"}, {"uri": "code:src/game.c", "sha256": "hash"}])

    def run_fixture(self, mutate=False, expected=None, level="sponza_courtyard"):
        # Reuse the renderer study's synthetic build manifests and input snapshots.
        fixture = renderer_fixture.RendererStudy()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        source = fixture.root / f"content/{level}.json"
        source.write_text('{"test_starts":[{"id":"courtyard"}]}')
        commands = ["--level", str(source), "--output", str(fixture.out), "--sdk", str(fixture.sdk), "--ares", str(fixture.exe),
                    "--settings", str(fixture.settings), "--timeout", "42"]
        if expected is not None:
            commands.extend(["--expected-source", expected])

        def build(*args, **kwargs):
            rom = fixture.make_fixture(*args, **kwargs)
            record = rom.with_suffix("") / "build.json"
            meta = json.loads(record.read_bytes())
            meta.update(scene_hybrid=not kwargs["meridian"], meridian_hybrid=kwargs["meridian"], hardware_aa=True,
                        display_mode="512x240-dedither", display_width=512, display_height=240,
                        display_bpp=16, display_dedither=True,
                        scene_detail=True, scene_metals=True, scene_projectors=True, level_catalog=dict(levels=[
                            dict(id=level, content=dict(source_sha256=meta["source_sha256"], dependencies=[]))]))
            bench.object_cache.write_json(record, meta)
            return rom

        def exercise(exe, settings, rom, tag, end, timeout, digest, *, provenance):
            self.assertEqual(settings.read_text().count("Driver: None"), 2)
            self.assertEqual(end, "DL64 profile_end window=8")
            self.assertEqual(digest, bench.object_cache.digest(rom))
            self.assertEqual(provenance["build_id"], rom.stem)
            run = dict(log=str(rom.with_suffix(".log")), tested_rom=str(rom), cleanup_complete=True,
                       settings_source_sha256=bench.object_cache.digest(settings), passed=True)
            preset = fixture.build.call_args.kwargs["start_preset"] or "default"
            raw = log().replace(b"id=sponza_courtyard", b"id="+level.encode())
            Path(run["log"]).write_bytes(raw.replace(b"preset=courtyard", b"preset="+preset.encode()))
            if mutate:
                source.write_text("{}")
            return run

        fixture.build.side_effect = build
        fixture.ares.side_effect = exercise
        with patch.object(bench, "ROOT", fixture.root), contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(io.StringIO()):
            code = bench.main(commands)
        self.assertEqual(fixture.settings.read_text(), "Video\n  Driver: Original\n")
        return code, fixture

    def test_uses_ordinary_renderer_defaults_serially_and_verifies_saved_inputs(self):
        code, fixture = self.run_fixture()
        report = json.loads((fixture.out / "report.json").read_bytes())
        self.assertEqual(code, 0, report)
        self.assertEqual([row["start"] for row in report["runs"]], ["default", "courtyard"])
        self.assertEqual(report["phase"], "Complete")
        self.assertTrue(report["renderer"]["hardware_aa"])
        self.assertEqual(report["renderer"]["display_mode"], "512x240-dedither")
        self.assertTrue(report["renderer"]["display_dedither"])
        for i, call in enumerate(fixture.build.call_args_list, 1):
            self.assertEqual(set(call.kwargs), {"level", "renderer", "build_tag", "start_preset", "meridian"})
            self.assertFalse(call.kwargs["meridian"])
            self.assertTrue((fixture.out / f"{i}.timing.json").is_file())
            self.assertTrue((fixture.out / f"{i}.build.json").is_file())

    def test_meridian_uses_the_same_fixture_as_run_level(self):
        code, fixture = self.run_fixture(level="meridian")
        self.assertEqual(code, 0)
        self.assertTrue(fixture.build.call_args.kwargs["meridian"])

    def test_disk_changes_stop_the_benchmark(self):
        code, fixture = self.run_fixture(expected="0"*64)
        self.assertEqual(code, 1)
        fixture.build.assert_not_called()
        code, fixture = self.run_fixture(mutate=True)
        report = json.loads((fixture.out / "report.json").read_bytes())
        self.assertEqual(code, 1)
        self.assertEqual(report["phase"], "Failed")
        self.assertFalse(report["runs"])
        fixture.ares.assert_called_once()
