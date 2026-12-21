"""Exercise level artist controls and Native Play in an isolated project editor."""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import time
import uuid

ROOT = Path(__file__).resolve().parents[1]
if __package__:
    from .verify_project_editor import EditorClient, capture, hash_file, require, write_json
else:
    from verify_project_editor import EditorClient, capture, hash_file, require, write_json

LEVEL = "vesper_hall.json"


def verify(root=ROOT):
    exe = root / "editor/bazel-bin/darklantern64_project_editor.exe"
    require(exe.is_file(), "Build the project editor first")
    private = root / ".dev/editor/lookdev-verification" / uuid.uuid4().hex
    print("Testing in", private, flush=True)
    private.mkdir(parents=True)
    require(private.resolve() == private, "Private fixture escaped its directory")
    for folder in ("src", "tools"):
        shutil.copytree(root / folder, private / folder, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    content = private / "content"
    for folder in ("assets/guard", "models", "textures", "vesper"):
        shutil.copytree(root / "content" / folder, content / folder)
    for item in (root / "content").glob("*.json"):
        if "entities" not in json.loads(item.read_bytes()):
            shutil.copyfile(item, content / item.name)
    original = json.loads((root / "content" / LEVEL).read_bytes())
    seed = json.loads(json.dumps(original))
    light, = seed.pop("projectors")
    render = seed.pop("render_settings")
    properties = {}
    for m in seed["materials"]:
        props = {k: m.pop(k) for k in ("finish", "polish", "detail") if k in m}
        if props:
            properties[m["id"]] = props
    write_json(content / LEVEL, seed)
    write_json(content / "level_bundle.json", {
        "version": 1, "title": "Private lighting check", "levels": [{"id": "vesper", "source": LEVEL}]})
    queue = private / ".dev/editor/project"
    write_json(queue / "project-state.json", {"last_level": LEVEL})
    startup = None
    if os.name == "nt":
        startup = subprocess.STARTUPINFO()
        startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        startup.wShowWindow = subprocess.SW_HIDE

    with (private / "project-editor.log").open("wb") as log:
        process = subprocess.Popen([str(exe), str(private)], cwd=private, stdout=log, stderr=log, startupinfo=startup)
        try:
            client = EditorClient(queue, process)
            session = client.wait_session()
            require(Path(session["root"]).resolve() == private, "Wrong project root")

            def call(op, args=None, **kwargs):
                print(op, flush=True)
                return client.request(op, args, **kwargs)

            def state():
                for _ in range(120):
                    s = client.request("inspect")
                    require(Path(s["source"]).resolve() == content / LEVEL, "Wrong source")
                    if not s["busy"]:
                        return s
                    time.sleep(.15)
                raise TimeoutError("Editor still busy")

            def settle():
                time.sleep(.6)
                return state()

            captures = []
            def shot(name):
                time.sleep(.65)
                c = capture(client, private, name, editor=True)
                captures.append(c)
                shutil.copyfile(c["path"], private / (name + ".png"))

            require(state()["document"] == seed, "Wrong seed")
            call("set_area_editor", {"area_id": "inspector", "editor": "Environment"})
            call("set_render_settings", {"patch": render})
            for key, patch in properties.items():
                call("set_material", {"id": key, "patch": patch})
                settle()
            ident = light.pop("id")
            call("add_projector", {"id": ident, "patch": light})
            require(settle()["document"] == original, "Artist controls failed to recreate the scene")
            call("select_projector", {"id": ident, "handle": "position"})
            call("select_projector", {"id": ident, "handle": "target"})
            require(state()["dirty"], "Editing failed to mark the level dirty")
            for invalid in ({"position": [0, 0, 0]}, {"shadow": 9}, {"texture": "missing"}):
                call("set_projector", {"id": ident, "patch": invalid}, expect_ok=False)
                require(state()["document"] == original, "Rejected edit changed source")
            call("set_projector", {"id": ident, "patch": {"shaft": .05, "open_intensity": None}})
            changed = state()["document"]["projectors"][0]
            require("open_intensity" not in changed and changed["shaft"] == .05, "Failed to link brightness")
            call("undo")
            require(settle()["document"] == original, "Projector undo failed")
            call("redo")
            require(settle()["document"]["projectors"][0] == changed, "Projector redo failed")
            call("undo")
            settle()
            extra = call("add_projector", {"patch": {"pattern": "lattice"}})["id"]
            settle()
            call("delete_projector", {"id": extra})
            settle()
            call("make_material_unique", {"id": "dial-rim", "material": "private-brass"})
            settle()
            call("set_material", {"id": "private-brass", "patch": {"finish": "steel"}})
            changed = settle()["document"]
            require(next(m for m in changed["materials"] if m["id"] == "mat-orichalcum")["finish"] == "brass",
                    "Local edit changed all instances")
            for _ in range(2):
                call("undo")
                settle()
            require(state()["document"] == original, "Undo failed to restore shared material")
            call("save")
            require(not settle()["dirty"] and json.loads((content / LEVEL).read_bytes()) == original, "Save mismatch")
            call("reload")
            current = settle()
            require(current["document"] == original, "Reopen mismatch")
            scene = json.loads((private / "build/project/editor-assets" / current["scene_path"]).read_bytes())
            spot = next(e for e in scene["entities"] if e.get("name") == "Projector " + ident)
            uri = spot["light"]["gelTextureUri"]
            require((private / "build/project/editor-assets" / uri.removeprefix("file://")).is_file(), "Missing glass")
            call("set_area_editor", {"area_id": "inspector", "editor": "Environment"})
            call("select_projector", {"id": ident, "handle": "target"})
            shot("environment")
            call("set_area_editor", {"area_id": "inspector", "editor": "Build & Diagnostics"})
            for mode in ("geometry", "lights", "off"):
                result = call("set_performance_overlay", {"mode": mode})
                require(result["overlay"] == mode, "Overlay did not change")
                if mode != "off":
                    shot(mode)
            require(result["draft"]["backface_triangles"] > 0, "Omitted two-sided dial surfaces")
            call("start_play")
            time.sleep(.7)
            call("inspect_play")
            shot("play")
            kept = call("keep_test_start", {"id": "gallery-test"})
            require(kept["start"]["id"] == "gallery-test", "Wrong start")
            require(settle()["document"]["test_starts"][-1] == kept["start"], "Lost new test start")
            call("delete_test_start", {"id": "gallery-test"})
            require(settle()["document"] == original, "Removing an extra start changed the level")
            call("quit")
            require(process.wait(timeout=25) == 0, "Nonzero editor exit")
            return dict(passed=True, source=hash_file(root / "content" / LEVEL), editor=hash_file(exe),
                        private=str(private), captures=captures)
        finally:
            if process.poll() is None:
                process.terminate()
                process.wait(timeout=15)


if __name__ == "__main__":
    result = verify()
    write_json(ROOT / "build/authoring/verified-editor.json", result)
    print("Editor round trip passed.")
