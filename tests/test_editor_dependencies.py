"""Editor checkout and source-identity contracts; no build, GUI or network work."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from tools import build, editor_dependencies as dependencies, setup_editor, validate_project as pipeline
from tools.source_snapshot import digest_inventory, external_inventory, SourceChanged

ROOT = Path(__file__).resolve().parents[1]


class EditorDependencyTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="editor-dependencies-", dir=ROOT / "build")
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name).resolve()
        self.root = self.base / "project"
        self.root.mkdir()
        self.engine = self.root / "external/LightEngine"
        self.engine.mkdir(parents=True)
        self.bui = self.base / "BUI"
        self.document = {"lightengine": {"repository": "fixture:engine", "path": "external/LightEngine", "commit": "a" * 40},
                         "bui": {"repository": "fixture:bui", "path": "../BUI", "commit": "b" * 40}}
        self.save()

    def save(self):
        (self.root / "dependencies.json").write_text(json.dumps(self.document), encoding="utf-8")

    def bui_file(self, name, text="fixture\n"):
        path = self.bui / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def test_local_config_and_explicit_override_resolve_without_mutating_environment(self):
        self.assertEqual(dependencies.bui_source(self.root, {}), self.bui)
        override = {"BUI_SOURCE_DIR": "../another BUI", "PATH": "fixture"}
        original = dict(override)
        expected = self.base / "another BUI"
        self.assertEqual(dependencies.bui_source(self.root, override), expected)
        self.assertEqual(dependencies.editor_environment(self.root, override)["BUI_SOURCE_DIR"], str(expected))
        self.assertEqual(override, original)

    def test_old_portable_fixture_without_bui_config_remains_supported(self):
        self.document.pop("bui")
        self.save()
        self.assertIsNone(dependencies.bui_source(self.root, {}))
        self.assertNotIn("BUI_SOURCE_DIR", dependencies.editor_environment(self.root, {}))
        self.assertEqual(dependencies.editor_input_dependencies(self.root, {}), [])
        with patch.object(setup_editor, "ROOT", self.root), patch.dict(os.environ, {}, clear=True), \
                patch.object(setup_editor.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, "a" * 40 + "\n", "")) as git:
            self.assertEqual(setup_editor.setup(), self.engine)
        self.assertEqual(git.call_count, 1)

    def test_editor_shell_preserves_explicit_selection_and_uses_msys_fallback(self):
        result = dependencies.editor_environment(self.root, {"BAZEL_SH": "explicit-shell", "MSYS2_BASH": "other-shell"})
        self.assertEqual(result["BAZEL_SH"], "explicit-shell")
        result = dependencies.editor_environment(self.root, {"MSYS2_BASH": "local tools/bash.exe"})
        if os.name == "nt":
            self.assertEqual(result["BAZEL_SH"], str(self.root / "local tools/bash.exe"))
        else:
            self.assertNotIn("BAZEL_SH", result)

    def test_setup_keeps_dirty_matching_checkouts_and_never_rewrites_them(self):
        changed = self.bui_file("gpu/local.c", "uncommitted local work\n")
        def git(argv, **kwargs):
            self.assertEqual(argv, ["git", "rev-parse", "HEAD"])
            commit = "a" if kwargs["cwd"] == self.engine else "b"
            return subprocess.CompletedProcess(argv, 0, commit * 40 + "\n", "")
        with patch.object(setup_editor, "ROOT", self.root), patch.dict(os.environ, {}, clear=True), \
                patch.object(setup_editor.subprocess, "run", side_effect=git) as run:
            setup_editor.setup()
        self.assertEqual(run.call_count, 2)
        self.assertEqual(changed.read_text(), "uncommitted local work\n")

    def test_setup_wrong_bui_head_stops_without_checkout_reset_or_fetch(self):
        changed = self.bui_file("gpu/local.c", "preserve this draft\n")
        def git(argv, **kwargs):
            self.assertEqual(argv, ["git", "rev-parse", "HEAD"])
            commit = "a" if kwargs["cwd"] == self.engine else "c"
            return subprocess.CompletedProcess(argv, 0, commit * 40 + "\n", "")
        with patch.object(setup_editor, "ROOT", self.root), patch.dict(os.environ, {}, clear=True), \
                patch.object(setup_editor.subprocess, "run", side_effect=git):
            with self.assertRaisesRegex(ValueError, "Existing work was left untouched"):
                setup_editor.setup()
        self.assertEqual(changed.read_text(), "preserve this draft\n")

    def test_missing_bui_checkout_clones_only_during_explicit_setup(self):
        calls = []
        def git(argv, **kwargs):
            calls.append(argv)
            if argv[:3] == ["git", "clone", "--no-checkout"]:
                self.assertEqual(argv[3], "fixture:bui")
                Path(argv[4]).mkdir()
            commit = "a" if kwargs.get("cwd") == self.engine else "b"
            return subprocess.CompletedProcess(argv, 0, commit * 40 + "\n", "")
        with patch.object(setup_editor, "ROOT", self.root), patch.dict(os.environ, {}, clear=True), \
                patch.object(setup_editor.subprocess, "run", side_effect=git):
            setup_editor.setup()
        self.assertEqual(calls[1], ["git", "clone", "--no-checkout", "fixture:bui", str(self.bui)])
        self.assertEqual(calls[2], ["git", "checkout", "--detach", "b" * 40])

    def test_bui_identity_tracks_source_additions_and_head_but_excludes_root_caches(self):
        source = self.bui_file("gpu/backend.c")
        head = self.bui_file(".git/HEAD", "ref: refs/heads/vulkan\n")
        ref = self.bui_file(".git/refs/heads/vulkan", "b" * 40 + "\n")
        self.bui_file("build/local.obj", "generated cache\n")
        self.bui_file("website/node_modules/local.js", "site cache\n")
        paths = dependencies.editor_input_dependencies(self.root, {})
        before = external_inventory(paths)
        self.assertIn(str(source), before)
        self.assertIn(str(head), before)
        self.assertIn(str(ref), before)
        self.assertFalse(any("local.obj" in name or "local.js" in name for name in before))
        added = self.bui_file("gpu/new_backend.h", "new consumed source\n")
        after = external_inventory(paths)
        self.assertIn(str(added), after)
        self.assertNotEqual(before, after)
        ref.write_text("c" * 40 + "\n")
        self.assertNotEqual(after, external_inventory(paths))

    def test_linked_worktree_head_tracks_common_branch_ref(self):
        self.bui.mkdir()
        git_dir = self.base / "common.git/worktrees/bui"
        git_dir.mkdir(parents=True)
        marker = self.bui / ".git"
        marker.write_text("gitdir: " + str(git_dir) + "\n")
        (git_dir / "HEAD").write_text("ref: refs/heads/vulkan\n")
        (git_dir / "commondir").write_text("../..\n")
        common = git_dir.parent.parent
        (common / "refs/heads").mkdir(parents=True)
        reference = common / "refs/heads/vulkan"
        reference.write_text("b" * 40 + "\n")
        paths = dependencies.git_head_inputs(self.bui)
        self.assertIn(marker, paths)
        self.assertIn(git_dir / "HEAD", paths)
        self.assertIn(reference, paths)
        self.assertNotIn(common / "objects", paths)

    def test_native_bazel_rule_and_source_changes_invalidate_the_bui_identity(self):
        files = [self.bui_file("BUILD.bazel", 'load("//bazel:kit.bzl", "bui_kit")\n'),
                 self.bui_file("MODULE.bazel", 'module(name = "bui")\n'),
                 self.bui_file("WORKSPACE.bazel", 'workspace(name = "bui")\n'),
                 self.bui_file(".bazelversion", "7.4.1\n"),
                 self.bui_file("bazel/kit.bzl", "def bui_kit():\n    pass\n"),
                 self.bui_file("gpu/intern/gpu_vulkan.c", "/* native backend */\n")]
        paths = dependencies.editor_input_dependencies(self.root, {})
        before = external_inventory(paths)
        identity = digest_inventory(before)
        for path in files:
            with self.subTest(path=path.relative_to(self.bui).as_posix()):
                self.assertIn(str(path), before)
                original = path.read_text(encoding="utf-8")
                path.write_text(original + "/* edited input */\n", encoding="utf-8")
                self.assertNotEqual(identity, digest_inventory(external_inventory(paths)))
                path.write_text(original, encoding="utf-8")
                self.assertEqual(identity, digest_inventory(external_inventory(paths)))
        added = self.bui_file("bazel/shaders.bzl", "# a newly consumed rule\n")
        with_added = external_inventory(paths)
        self.assertIn(str(added), with_added)
        self.assertNotEqual(identity, digest_inventory(with_added))
        added.unlink()
        self.assertEqual(identity, digest_inventory(external_inventory(paths)))
        files[3].unlink()
        self.assertNotEqual(identity, digest_inventory(external_inventory(paths)))

    def test_unused_cmake_and_binding_version_metadata_do_not_enter_the_native_audit(self):
        self.bui_file("BUILD.bazel", "# native build\n")
        unused = [self.bui_file("CMakeLists.txt"), self.bui_file("features.cmake"),
                  self.bui_file("features.json"), self.bui_file("bindings/python/bui/_version.py")]
        paths = dependencies.editor_input_dependencies(self.root, {})
        before = external_inventory(paths)
        for path in unused:
            with self.subTest(path=path.relative_to(self.bui).as_posix()):
                self.assertNotIn(path, paths)
                self.assertNotIn(str(path), before)
                path.write_text("unused metadata changed\n", encoding="utf-8")
                self.assertEqual(before, external_inventory(paths))

    def test_sdk_shell_and_validation_settings_join_the_external_inventory(self):
        sdk, shell, settings = self.base / "sdk", self.base / "msys/bash.exe", self.base / "validation"
        settings.mkdir()
        paths = dependencies.editor_input_dependencies(self.root, {"VULKAN_SDK": str(sdk),
            "BAZEL_SH": str(shell), "VK_LAYER_SETTINGS_PATH": str(settings)})
        for path in (sdk / "Include", sdk / "Bin/glslc.exe", sdk / "Bin/glslangValidator.exe", shell, settings / "vk_layer_settings.txt"):
            self.assertIn(path, paths)

    def test_validation_environment_changes_cannot_keep_prior_acceptance(self):
        for key in ("BUI_SOURCE_DIR", "VULKAN_SDK", "BAZEL_SH", "VK_LAYER_SETTINGS_PATH", "VK_INSTANCE_LAYERS"):
            with self.subTest(key=key), patch.dict(os.environ, {key: "initial"}):
                frozen = pipeline.execution_environment()
                os.environ[key] = "changed"
                with self.assertRaisesRegex(SourceChanged, "execution environment changed"):
                    pipeline.assert_execution_inputs(frozen)

    def test_editor_build_forwards_source_shell_and_debug_without_running_tools(self):
        environment = {"BUI_SOURCE_DIR": str(self.bui), "BAZEL_SH": "fixture-shell"}
        with patch.object(build, "ROOT", self.root), patch.object(build, "BUILD", self.root / "build"), \
                patch.object(setup_editor, "setup"), patch.object(dependencies, "editor_environment", return_value=environment), \
                patch.object(build.shutil, "which", return_value="fixture-bazel"), patch.object(build, "run") as run:
            build.build_editor(False)
        args, kwargs = run.call_args
        self.assertEqual(args[0], ["fixture-bazel", "build", "--config=dbg", "//:darklantern64_project_editor"])
        self.assertEqual(kwargs["env"], environment)
        self.assertEqual(kwargs["cwd"], self.root / "editor")


if __name__ == "__main__":
    unittest.main()
