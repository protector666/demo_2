import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from sqlalchemy import update

from app import experiment_artifacts, ranking_models, storage
from research.ranking_report import bucket
from research.run_ranking_lab import calibration


def test_top_k_keeps_lexical_ties_and_excludes_seen():
    scores = np.array([.1, .7, -np.inf, .7, .9, .7])
    assert ranking_models.top_indices(scores, 3).tolist() == [4, 1, 3]
    assert ranking_models.top_indices(scores, 100).tolist() == [4, 1, 3, 5, 0]
    assert not len(ranking_models.top_indices(np.array([-np.inf]), 2))


def test_duration_boundaries_and_invalid_training_values():
    assert [bucket(v) for v in (0, None, -1, np.nan, np.inf, 15, 15.1, 60, 61)] == [
        "unknown"] * 5 + ["short", "medium", "medium", "long"]
    training = pd.DataFrame(dict(watch_time=[1, 5, 10, 4, 2, 2], duration=[10, 10, 10, 0, np.nan, -1],
        liked=[True, False, False, False, True, True],
        known_fields=[{"liked": True}] * 5 + [{"liked": False}]))
    mask = calibration(training, .75)
    assert mask.tolist() == [True, False, True, True, True, False]


def test_study_only_shown_when_source_and_snapshot_match(client, tmp_path, monkeypatch):
    assert not client.get("/api/ranking-study?dataset_id=vk_lsvd").json()["available"]
    assert not client.get("/api/ranking-study").json()["available"]
    monkeypatch.setattr(experiment_artifacts, "PROJECT", tmp_path)
    assert client.get("/api/ranking-study").status_code == 409
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs/ranking-lab.json").write_text("{}")
    assert client.get("/api/ranking-study").status_code == 409


def test_submit_rejects_stale_version(client):
    response = client.post("/api/experiment-jobs", json={"algorithm": "hybrid", "expected_version": "stale"})
    assert response.status_code == 409


@pytest.mark.parametrize("algorithm", ["hybrid", "diverse"])
def test_rankings_reproduce_and_cases_require_verified_evidence(client, algorithm):
    body = dict(algorithm=algorithm, top_k=1, seed=0)
    first = client.post("/api/experiments", json=body)
    assert first.status_code == 200, first.text
    result = first.json()
    second = client.post("/api/experiments", json=body).json()
    assert result["metrics"] == second["metrics"]
    assert result["config"]["protocol_fingerprint"] == second["config"]["protocol_fingerprint"]
    url = "/api/experiments/" + result["id"] + "/cases"
    cases = client.get(url).json()
    assert cases["hits"] + cases["misses"] == cases["total"] == result["config"]["evaluated_users"]
    for outcome in ("hit", "miss"):
        selected = client.get(url, params={"outcome": outcome}).json()
        assert selected["total"] == cases["hits" if outcome == "hit" else "misses"]
        row = selected["item"]
        if row:
            assert bool(set(row["target_ids"]) & set(row["ranking"])) == (outcome == "hit")
    assert client.get(url + "?q=absent").json()["item"] is None
    assert client.get(url + "?page=0").status_code == 422
    assert client.get(url + "?outcome=any").status_code == 422
    with client.app.state.engine.begin() as conn:
        conn.execute(update(storage.experiments).where(storage.experiments.c.id == result["id"]).values(metrics={}))
    assert client.get(url).status_code == 409


def test_lambdarank_queries_only_use_training_prefix_features():
    # Four pairs of users with disjoint warm starts. Later times supply novel labels.
    records = []
    for time in range(20):
        for i in range(8):
            base = i * 2 if time < 14 else (i * 2 + 3) % 16
            records.append((str(i), str(base + time % 2), time, 6., 10.))
    train = pd.DataFrame(records, columns=["user_id", "video_id", "event_time", "watch_time", "duration"])
    x, y, groups, cutoff = ranking_models.training_queries(train, 42, None)
    assert cutoff == 14 and len(groups) == 8 and sum(y) > 0
    train.loc[train.event_time.ge(cutoff), "duration"] = 99999
    x2, y2, groups2, _ = ranking_models.training_queries(train, 42, None)
    np.testing.assert_array_equal(x, x2)
    assert (y, groups) == (y2, groups2)
    assert all(0 < sum(chunk) < len(chunk) for chunk in np.split(y, np.cumsum(groups)[:-1]))


def test_combining_seeds_rejects_protocol_drift_and_duplicate_seeds(tmp_path):
    from research.verify_ranking_lab import combine
    report = json.loads((Path(__file__).resolve().parents[2] / "docs/ranking-lab.json").read_bytes())
    first = tmp_path / "summary.json"
    first.write_text(json.dumps(report))
    other = tmp_path / "other"
    other.mkdir()
    second = other / "summary.json"
    second.write_text(json.dumps(report))
    with pytest.raises(ValueError, match="种子重复"):
        combine(tmp_path, [other])
    report["fingerprint"] = "other"
    second.write_text(json.dumps(report))
    with pytest.raises(ValueError, match="fingerprint"):
        combine(tmp_path, [other])
