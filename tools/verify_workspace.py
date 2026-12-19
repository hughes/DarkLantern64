"""Verify native panel families, split/join, persistence and Play in a private editor.

This is a live Vulkan editor check, separate from the headless workspace suites.
It owns only the copied project and the editor process it launches. Corner-drag
previews and visual appearance still require manual inspection; topology changes
here use the same workspace operations through the bounded command interface.
"""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import time
import traceback
import uuid

from verify_project_editor import EditorClient, capture, hash_file, tree_hashes

ROOT = Path(__file__).resolve().parents[1]
PANEL_TYPES = {
    "Viewport", "Objects", "Inspector", "Levels", "Blockout & Groups", "Assets",
    "Environment", "Animation", "Streaming", "Play Inspector", "Build & Diagnostics",
    "Project Status", "Audio Memory", "Renderer resources", "Controls",
}
NATIVE_MENUS = ["File", "Edit", "Create", "View", "Build", "Help"]


def active(layout):
    return {window["name"] for window in layout["windows"] if window["active"]}


def areas(layout):
    result = {window["area_id"]: window for window in layout["windows"]}
    assert len(result) == len(layout["windows"]), "Area IDs are not unique"
    return result


def geometry(window):
    return tuple(window["position"] + window["size"])


def fingerprint(layout):
    """Ignore node addresses, which legitimately change when a tree rebuilds."""
    return {
        ident: (window["editor"], window["viewport_id"], geometry(window))
        for ident, window in areas(layout).items()
    }


def wait_layout(client, predicate, *, timeout=30):
    deadline = time.monotonic() + timeout
    last = None
    while time.monotonic() < deadline:
        last = client.request("get_layout")
        if predicate(last):
            return last
        time.sleep(.05)
    raise AssertionError(f"Workspace did not settle into the expected state: {last}")


def assert_viewports(layout):
    views = [window for window in layout["windows"] if window["editor"] == "Viewport"]
    channels = [window["viewport_id"] for window in views]
    assert all(channel is not None for channel in channels), views
    assert len(channels) == len(set(channels)) <= 8, channels
    assert all(window["viewport_id"] is None for window in layout["windows"]
               if window["editor"] != "Viewport"), layout
    assert all(window["active"] for window in layout["windows"]), layout


def native_conventions(client, layout, report):
    assert layout["menus"] == NATIVE_MENUS, layout["menus"]
    assert set(layout["panel_types"]) == PANEL_TYPES, layout["panel_types"]
    assert Path(layout["settings"]).name == "workspace-panels-v3.json", layout["settings"]
    defaults = fingerprint(layout)
    assert set(defaults) == {"objects", "viewport", "inspector"}, defaults
    assert_viewports(layout)
    inspector_rect = geometry(areas(layout)["inspector"])

    for family in layout["panel_types"]:
        client.request("set_area_editor", {"area_id": "inspector", "editor": family})
        changed = wait_layout(client, lambda state: areas(state).get("inspector", {}).get("editor") == family)
        assert set(areas(changed)) == set(defaults), changed
        assert_viewports(changed)
        current_rect = geometry(areas(changed)["inspector"])
        if family == "Viewport":
            # Viewport geometry describes its render surface below the area
            # header; other editors report the complete area rectangle.
            x, y, width, height = current_rect
            before_x, before_y, before_width, before_height = inspector_rect
            assert (x, width) == (before_x, before_width), (current_rect, inspector_rect)
            assert y >= before_y and 0 < height <= before_height, (current_rect, inspector_rect)
            assert y + height <= before_y + before_height, (current_rect, inspector_rect)
        else:
            assert current_rect == inspector_rect, (family, current_rect, inspector_rect)
    client.request("set_area_editor", {"area_id": "inspector", "editor": "Inspector"})
    layout = wait_layout(client, lambda state: fingerprint(state) == defaults)
    report["checks"].append("Six main-menu entries; every family replaces one stable area without changing its geometry")

    invalid = [
        ("set_area_editor", {"area_id": "missing", "editor": "Assets"}),
        ("set_area_editor", {"area_id": "inspector", "editor": "missing"}),
        ("split_area", {"area_id": "inspector", "axis": "diagonal", "ratio": .5}),
        ("split_area", {"area_id": "inspector", "axis": "vertical", "ratio": 0}),
        ("split_area", {"area_id": "missing", "axis": "horizontal", "ratio": .5}),
        ("join_areas", {"keep": "inspector", "remove": "inspector"}),
        ("join_areas", {"keep": "inspector", "remove": "missing"}),
    ]
    for operation, arguments in invalid:
        before = fingerprint(client.request("get_layout"))
        client.request(operation, arguments, expect_ok=False)
        assert fingerprint(client.request("get_layout")) == before, (operation, arguments)
    report["checks"].append("Invalid editor, area, split and join requests preserve the workspace")

    result = client.request("split_area", {"area_id": "viewport", "axis": "vertical", "ratio": .5})
    clone = result["area_id"]
    split = wait_layout(client, lambda state: clone in areas(state))
    assert areas(split)[clone]["editor"] == "Viewport", split
    assert_viewports(split)
    assert len([window for window in split["windows"] if window["editor"] == "Viewport"]) == 2
    client.request("join_areas", {"keep": "viewport", "remove": clone})
    joined = wait_layout(client, lambda state: fingerprint(state) == defaults)
    assert_viewports(joined)
    report["checks"].append("Viewport splitting leases a separate render channel; joining retires it and restores the original area")

    result = client.request("split_area", {"area_id": "inspector", "axis": "vertical", "ratio": .5})
    vertical = result["area_id"]
    split = wait_layout(client, lambda state: vertical in areas(state))
    assert set(areas(split)) == set(defaults) | {vertical}, split
    assert areas(split)[vertical]["editor"] == "Inspector", split
    assert areas(split)["inspector"]["editor"] == "Inspector", split
    for ident in ("inspector", vertical):
        assert 0 < areas(split)[ident]["size"][0] < inspector_rect[2], split
    client.request("set_area_editor", {"area_id": vertical, "editor": "Assets"})
    wait_layout(client, lambda state: areas(state).get(vertical, {}).get("editor") == "Assets")
    result = client.request("split_area", {"area_id": vertical, "axis": "horizontal", "ratio": .5})
    horizontal = result["area_id"]
    split = wait_layout(client, lambda state: horizontal in areas(state))
    assert areas(split)[vertical]["editor"] == areas(split)[horizontal]["editor"] == "Assets", split
    client.request("join_areas", {"keep": vertical, "remove": horizontal})
    wait_layout(client, lambda state: set(areas(state)) == set(defaults) | {vertical})
    # Leave a non-default graph with both split axes and distinct assignments
    # for the Play/Stop and restart checks below.
    result = client.request("split_area", {"area_id": vertical, "axis": "horizontal", "ratio": .5})
    horizontal = result["area_id"]
    wait_layout(client, lambda state: horizontal in areas(state))
    client.request("set_area_editor", {"area_id": horizontal, "editor": "Animation"})
    layout = wait_layout(client, lambda state: areas(state).get(horizontal, {}).get("editor") == "Animation")
    assert_viewports(layout)
    report["custom_layout"] = layout
    report["checks"].append("Vertical/horizontal splits clone editor families with independent stable IDs; joins preserve the surviving editor")
    return fingerprint(layout)


def legacy_conventions(client, layout, report):
    """Keep the legacy provider's visibility contract available explicitly."""
    for name in layout["panels"]:
        client.request("set_panel", {"name": name, "visible": True})
        opened = client.request("get_layout")
        if name != "Renderer resources":
            assert name in active(opened), (name, active(opened))
        client.request("set_panel", {"name": name, "visible": False})
        assert name not in active(client.request("get_layout")), name
    client.request("set_panel", {"name": "missing"}, expect_ok=False)
    client.request("reset_layout")
    wait_layout(client, lambda state: active(state) == {"Objects", "Inspector", "Viewport"})
    report["checks"].append("Legacy provider panel visibility and default restoration")


def selection_round_trip(client, report):
    client.request("select_entities", {"ids": ["rotated-crate"]})
    scene = client.request("inspect_scene")
    selected = next(entity for entity in scene["entities"] if entity["source_id"] == "rotated-crate")
    assert client.request("get_layout")["viewport_selection"] == selected["entity_id"]
    initial = client.request("inspect")["document"]
    entity = next(entity for entity in initial["entities"] if entity["id"] == "rotated-crate")
    position = list(entity["transform"]["position"])
    position[0] += .125
    client.request("set_preview_transform", {"id": "rotated-crate", "transform": {"position": position}})
    edited = client.request("inspect")["document"]
    actual = next(entity for entity in edited["entities"] if entity["id"] == "rotated-crate")["transform"]["position"]
    assert all(abs(one - two) < 1e-6 for one, two in zip(actual, position)), (actual, position)
    client.request("undo")
    assert client.request("inspect")["document"] == initial
    report["checks"].append("Selection reaches the engine; preview transforms synchronize canonically and undo")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--editor", type=Path, default=ROOT / "editor/bazel-bin/darklantern64_project_editor.exe")
    parser.add_argument("--keep-open", action="store_true", help="Leave the owned test window open for visual inspection")
    parser.add_argument("--require-bui", action="store_true", help="Reject a legacy or unidentified editor provider")
    args = parser.parse_args()
    private = ROOT / ".dev/workspace-verification" / uuid.uuid4().hex
    private.mkdir(parents=True)
    for folder in ("content", "src", "tools"):
        shutil.copytree(ROOT / folder, private / folder, ignore=shutil.ignore_patterns("__pycache__"))
    original = tree_hashes(private / "content")
    queue = private / ".dev/editor/project"
    queue.mkdir(parents=True)
    report = {"root": str(private), "passed": False, "checks": [],
              "evidence_class": "live-editor-command-workspace", "manual_pointer_previews": "not exercised"}
    process = None
    with (private / "editor.log").open("w", encoding="utf-8") as log:
        def launch():
            nonlocal process
            startup = subprocess.STARTUPINFO() if os.name == "nt" else None
            if startup:
                startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
                startup.wShowWindow = subprocess.SW_HIDE
            process = subprocess.Popen([str(args.editor.resolve()), str(private)], cwd=private,
                                       stdout=log, stderr=log, startupinfo=startup)
            client = EditorClient(queue, process)
            client.wait_session()
            return client

        try:
            report["editor"] = {"path": str(args.editor.resolve()), "sha256": hash_file(args.editor)}
            client = launch()
            layout = wait_layout(client, lambda state: active(state) == {"Objects", "Inspector", "Viewport"})
            report["provider"] = layout.get("provider", "imgui")
            report["default_layout"] = layout
            report["checks"].append("Three-panel default without duplicate engine panels")
            native = layout.get("provider") == "bui"
            if args.require_bui and not native:
                raise AssertionError(f"Expected the native BUI editor, got {layout.get('provider')!r}")
            if native:
                report["captures"] = [capture(client, private, "default", editor=True)]
                saved = native_conventions(client, layout, report)
                report["captures"].append(capture(client, private, "split", editor=True))
            else:
                legacy_conventions(client, layout, report)
                saved = None
            selection_round_trip(client, report)
            if native:
                assert fingerprint(client.request("get_layout")) == saved
            client.request("start_play", {"paused": True})
            play = wait_layout(client, lambda state: "Objects" not in active(state) and "Inspector" not in active(state))
            if native:
                before = fingerprint(play)
                assert active(play) == {"Viewport"}, play
                for operation, arguments in [
                    ("split_area", {"area_id": "runtime/viewport", "axis": "vertical", "ratio": .5}),
                    ("set_area_editor", {"area_id": "inspector", "editor": "Assets"}),
                    ("join_areas", {"keep": "viewport", "remove": "objects"}),
                    ("set_panel", {"name": "Assets", "visible": True}),
                    ("reset_layout", {}),
                ]:
                    client.request(operation, arguments, expect_ok=False)
                    assert fingerprint(client.request("get_layout")) == before, (operation, arguments)
                client.request("set_panel", {"name": "Controls", "visible": True})
                controls = wait_layout(client, lambda state: active(state) == {"Viewport", "Controls"})
                client.request("set_panel", {"name": "Play Inspector", "visible": False})
                assert fingerprint(client.request("get_layout")) == fingerprint(controls)
                client.request("set_panel", {"name": "Controls", "visible": False})
                wait_layout(client, lambda state: fingerprint(state) == before)
                report["checks"].append("Play rejects edit-layout changes and hides only the requested runtime panel")
            client.request("set_panel", {"name": "Play Inspector", "visible": True})
            wait_layout(client, lambda state: "Play Inspector" in active(state))
            if native:
                report["captures"].append(capture(client, private, "paused-play", editor=True))
            assert client.request("step_play", {"ticks": 1})["tick"] == 1
            client.request("stop_play")
            if native:
                wait_layout(client, lambda state: fingerprint(state) == saved)
            else:
                client.request("reset_layout")
                wait_layout(client, lambda state: active(state) == {"Objects", "Inspector", "Viewport"})
                client.request("set_panel", {"name": "Assets", "visible": True})
                wait_layout(client, lambda state: "Assets" in active(state))
            report["checks"].append("Paused Play offers optional inspection; Stop restores the editing workspace")
            client.request("quit")
            process.wait(timeout=20)
            if native:
                settings = queue / "workspace-panels-v3.json"
                assert settings.is_file(), settings
                report["saved_workspace"] = {"path": str(settings), "sha256": hash_file(settings)}
            client = launch()
            if native:
                reopened = wait_layout(client, lambda state: fingerprint(state) == saved)
                report["reopened_layout"] = reopened
            else:
                wait_layout(client, lambda state: state["panels"]["Assets"] is True)
            client.request("reset_layout")
            wait_layout(client, lambda state: active(state) == {"Objects", "Inspector", "Viewport"})
            assert tree_hashes(private / "content") == original
            report["checks"].append("Workspace persists through restart and resets without changing source content")
            report.update(passed=True, pid=process.pid, queue=str(queue))
        except BaseException as error:
            report["error"] = str(error)
            report["traceback"] = traceback.format_exc()
            raise
        finally:
            if process and process.poll() is None and not (args.keep_open and report["passed"]):
                process.terminate()
                process.wait(timeout=15)
            (private / "result.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
            (ROOT / ".dev/workspace-verification/latest.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
