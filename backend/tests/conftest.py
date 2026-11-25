import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app.ingestion import import_frame
from app.main import create_app


@pytest.fixture(autouse=True)
def isolated_artifacts(tmp_path, monkeypatch):
    monkeypatch.setenv("PULSELENS_VERSION_ROOT", str(tmp_path / "versions"))
    monkeypatch.setenv("PULSELENS_EXPERIMENT_ROOT", str(tmp_path / "experiments"))
    monkeypatch.setenv("PULSELENS_STUDY_ROOT", str(tmp_path / "studies"))


@pytest.fixture
def sample():
    rows = []
    sequence = [("a", "1"), ("b", "2"), ("c", "1"), ("a", "2"), ("b", "3"), ("c", "3")] * 4
    sequence += [("a", "3"), ("b", "1"), ("c", "2")] * 2
    for i, (user, video) in enumerate(sequence):
        rows.append({"user_id": user, "video_id": video, "watch_time": [3, 9, 15][i % 3],
            "duration": 10, "liked": i % 4 == 0, "commented": False, "shared": False,
            "event_time": 1663300000 + i * 3600, "period": "2022-09-16" if i < 15 else "2022-09-17",
            "category": "科技" if int(video) % 2 else "生活", "title": "=1+1" if i == 0 else f"视频{video}"})
    return pd.DataFrame(rows)


@pytest.fixture
def client(tmp_path, sample):
    with TestClient(create_app(f"sqlite:///{tmp_path / 'test.db'}")) as client:
        import_frame(client.app.state.engine, sample, "shortvideo", "test fixture")
        yield client
