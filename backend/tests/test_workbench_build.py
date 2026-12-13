import json

from app import workbench


def test_workbench_reuse_checks_backend_source_and_built_bytes(tmp_path, monkeypatch):
    root = tmp_path
    ui = root / "frontend"
    (ui / "node_modules/vite").mkdir(parents=True)
    (ui / "src").mkdir()
    api = root / "backend/app/main.py"
    api.parent.mkdir(parents=True)
    (ui / "src/App.vue").write_text("initial")
    builds = []

    def compile_assets(args, **kwargs):
        from pathlib import Path
        dist = Path(args[-1])
        builds.append(dist)
        (dist / "index.html").write_text("page")
        (dist / "script.js").write_text("script")

    monkeypatch.setattr(workbench.shutil, "which", lambda _: "npm")
    monkeypatch.setattr(workbench.subprocess, "run", compile_assets)
    dist, first = workbench.identify(root, ensure=True)
    assert (dist, first) == workbench.identify(root, ensure=True)
    api.write_text("changed")
    assert workbench.identify(root)[1]["build_id"] != first["build_id"]
    assert len(builds) == 1
    old_mount = workbench.identify(root)[1]
    (dist / "script.js").write_text("bad")
    assert not workbench.identify(root)[1]["ui_ready"]
    new, new_mount = workbench.identify(root, ensure=True)
    assert old_mount["build_id"] != new_mount["build_id"]
    assert dist != new and (new / "script.js").read_text() == "script"
    (ui / "src/App.vue").write_text("new")
    assert not workbench.identify(root)[1]["ui_ready"]
    assert workbench.identify(root, ensure=True)[0] != new
    assert len(builds) == 3


def test_broken_pointer_does_not_fall_back_to_archive(tmp_path):
    cache = tmp_path / ".runtime/ui"
    cache.mkdir(parents=True)
    archive = tmp_path / "frontend/dist"
    archive.mkdir(parents=True)
    (archive / "index.html").write_text("archived")
    for pointer in ("bad", json.dumps({"directory": "../../frontend/dist", "source": "x"})):
        (cache / "current.json").write_text(pointer)
        assert workbench.active(tmp_path, "x") == (None, "")
