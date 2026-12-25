import json

import pytest

from scripts import verify_candidate as candidate


def test_lock_binds_base_and_retains_data(tmp_path):
    base = tmp_path / "baseline.json"
    base.write_text(json.dumps({"files":[{"path":"backend/data/example"}, {"path":"frontend/dist/assets/old"}]}))
    lock = dict(version=candidate.workbench.VERSION, purpose="test", candidate_date="test",
                candidate_of_sha256=candidate.checks.sha256(base),
                retired=["frontend/dist/assets/old"], changes={"new":[10,"digest"]})
    assert candidate.inventory(base, lock)["files"] == [
        {"path":"backend/data/example"}, {"path":"new","bytes":10,"sha256":"digest"}]
    with pytest.raises(ValueError, match="retirement"):
        candidate.inventory(base, dict(lock, retired=["backend/data/example"]))
    with pytest.raises(ValueError, match="pinned data"):
        candidate.inventory(base, dict(lock, changes={"backend/data/example":[0,""]}))
    base.write_text("{}")
    with pytest.raises(ValueError, match="baseline differs"):
        candidate.inventory(base, lock)


def test_stage_reads_only_selected_inputs(tmp_path):
    root, data, ui, target = [tmp_path / name for name in ("root","data","ui","target")]
    for folder in root, data, ui:
        folder.mkdir()
        (folder / "file").write_text(folder.name)
    names = ["file", "backend/data/file", "frontend/dist/file"]
    candidate.stage(root, data, ui, target, {"files":[{"path":name} for name in names]})
    assert [(target / name).read_text() for name in names] == ["root","data","ui"]
    for path in ["../file","frontend/dist/../file","backend/data/../file"]:
        with pytest.raises(ValueError):
            candidate.stage(root, data, ui, target, {"files":[{"path":path}]})
