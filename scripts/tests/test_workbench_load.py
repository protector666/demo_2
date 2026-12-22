"""Fast verification of both QA runners, including their on-disk isolation."""
import os
from pathlib import Path
import sys
from types import SimpleNamespace

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import benchmark_workbench
import verify_workbench_load
from app import ingestion, storage


def test_small_upload_checks_limits_concurrency_and_export(tmp_path, monkeypatch):
    for key in ["PULSELENS_VERSION_ROOT", "PULSELENS_REPORT_ROOT"]:
        monkeypatch.setenv(key, str(tmp_path / key))
    result = verify_workbench_load.run(1001, 2)
    assert result["input_rows"] == 1002
    assert result["excluded"] == 11
    assert result["published"] == result["export"]["rows"] == 990
    assert result["reads"]["requests"] == 12
    assert result["reads"]["stable_pages"] == 3
    assert result["cancel_verified"] and result["replay_rejected"]
    assert os.environ["PULSELENS_VERSION_ROOT"] == str(tmp_path / "PULSELENS_VERSION_ROOT")
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("rows,workers", [(999, 1), (200001, 1), (1000, 0), (1000, 9)])
def test_load_rejects_out_of_range_input(rows, workers):
    with pytest.raises(ValueError, match="rows"):
        verify_workbench_load.run(rows, workers)


def test_benchmark_does_not_publish_receipts_to_caller(tmp_path, monkeypatch):
    receipts = tmp_path / "user-receipts"
    monkeypatch.setenv("PULSELENS_REPORT_ROOT", str(receipts))
    monkeypatch.setenv("PULSELENS_VERSION_ROOT", str(tmp_path / "versions"))
    db = tmp_path / "original.db"
    engine = storage.make_engine("sqlite:///" + str(db))
    try:
        frame = pd.DataFrame([dict(user_id="001", video_id="123", duration=10, watch_time=7, period="2023-12-01")])
        ingestion.import_frame(engine, frame, "shortvideo", "test")
    finally:
        engine.dispose()
    original = db.read_bytes()
    result = benchmark_workbench.run(SimpleNamespace(database=db, dataset="shortvideo", export=True))
    assert result["datasets"]["shortvideo"]["csv"]["bytes"] > 0
    monkeypatch.setenv("PULSELENS_VERSION_ROOT", str(tmp_path / "wrong-root"))
    analysis = benchmark_workbench.run(SimpleNamespace(database=db, dataset="shortvideo",
                                                        export=False, analysis=True, repeat=1))
    assert analysis["datasets"]["shortvideo"]["change-analysis"]["digest"]
    assert analysis["datasets"]["shortvideo"]["behavior-insights"]["digest"]
    assert os.environ["PULSELENS_VERSION_ROOT"] == str(tmp_path / "wrong-root")
    assert db.read_bytes() == original
    assert os.environ["PULSELENS_REPORT_ROOT"] == str(receipts)
    assert not receipts.exists()
