"""Resolve native editor inputs without fetching, building or changing checkouts."""
from __future__ import annotations

import json
import os
from pathlib import Path


# The native Bazel kit consumes these source trees and its own build rules.
# Root CMake metadata and language-binding versions do not configure this build.
BUI_SOURCE_DIRECTORIES = ("core", "types", "gpu", "compat", "ui", "kit", "api", "bazel")
BUI_SOURCE_FILES = ("BUILD.bazel", "MODULE.bazel", "WORKSPACE.bazel", ".bazelversion")


def dependency_document(root):
    path = Path(root) / "dependencies.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}


def bui_source(root, environ=None):
    """An explicit environment override wins; the tracked local path is the default."""
    root = Path(root).resolve()
    environ = os.environ if environ is None else environ
    dependency = dependency_document(root).get("bui")
    if dependency is not None and not isinstance(dependency, dict):
        raise ValueError("BUI dependency metadata must be an object")
    raw = environ.get("BUI_SOURCE_DIR") or (dependency or {}).get("path")
    if raw is None:
        return None
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError("BUI source path must be a nonempty string")
    source = Path(raw)
    return (source if source.is_absolute() else root / source).resolve()


def editor_environment(root, environ=None):
    """Keep caller overrides and supply the configured sibling source and MSYS2 shell."""
    root = Path(root).resolve()
    result = dict(os.environ if environ is None else environ)
    source = bui_source(root, result)
    if source is not None:
        result["BUI_SOURCE_DIR"] = str(source)
    if os.name == "nt" and not result.get("BAZEL_SH"):
        shell = result.get("MSYS2_BASH") or "C:/msys64/usr/bin/bash.exe"
        shell = Path(shell)
        result["BAZEL_SH"] = str((shell if shell.is_absolute() else root / shell).resolve())
    return result


def git_head_inputs(checkout):
    """Watch HEAD and its referenced ref, including a linked worktree's common refs."""
    checkout = Path(checkout)
    marker = checkout / ".git"
    paths = [marker] if not marker.is_dir() else []
    git_dir = marker
    if marker.is_file():
        text = marker.read_text(encoding="utf-8").strip()
        if not text.startswith("gitdir:"):
            raise ValueError(f"Unsupported Git directory marker: {marker}")
        raw = Path(text.split(":", 1)[1].strip())
        git_dir = (raw if raw.is_absolute() else checkout / raw).resolve()
    head = git_dir / "HEAD"
    paths.append(head)
    common = git_dir
    common_marker = git_dir / "commondir"
    if common_marker.is_file():
        paths.append(common_marker)
        raw = Path(common_marker.read_text(encoding="utf-8").strip())
        common = (raw if raw.is_absolute() else git_dir / raw).resolve()
    paths.append(common / "packed-refs")
    if head.is_file():
        value = head.read_text(encoding="utf-8").strip()
        if value.startswith("ref: "):
            ref = Path(value[5:])
            if ref.is_absolute() or ".." in ref.parts:
                raise ValueError(f"Invalid Git HEAD reference: {head}")
            paths.append(common / ref)
    return paths


def editor_input_dependencies(root, environ=None):
    """Only consumed BUI trees enter the audit; root build/site caches stay outside it.

    Directories, rather than a one-time file list, ensure additions and removals
    invalidate the external inventory during a frozen validation run.
    """
    root = Path(root).resolve()
    environ = os.environ if environ is None else environ
    paths = []
    source = bui_source(root, environ)
    if source is not None:
        paths += [source / name for name in (*BUI_SOURCE_DIRECTORIES, *BUI_SOURCE_FILES)]
        paths += git_head_inputs(source)
    sdk = environ.get("VULKAN_SDK")
    if sdk:
        sdk = Path(sdk).resolve()
        paths += [sdk / "Include", sdk / "Bin/glslc.exe", sdk / "Bin/glslangValidator.exe",
                  sdk / "Lib/vulkan-1.lib", sdk / "Bin/shaderc_shared.dll"]
    shell = environ.get("BAZEL_SH")
    if shell:
        shell = Path(shell).resolve()
        paths.append(shell)
        if shell.parent.is_dir():
            paths += sorted(shell.parent.glob("*.dll"))
    for key in ("VK_LAYER_PATH", "VK_ADD_LAYER_PATH"):
        for value in environ.get(key, "").split(os.pathsep):
            if value:
                paths.append(Path(value).resolve())
    settings = environ.get("VK_LAYER_SETTINGS_PATH")
    if settings:
        settings = Path(settings).resolve()
        paths.append(settings if settings.is_file() else settings / "vk_layer_settings.txt")
    return list(dict.fromkeys(paths))
