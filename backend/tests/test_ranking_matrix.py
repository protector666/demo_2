"""Regression checks on disposable evidence, including sparse catalogs and partial labels."""
import json
from types import SimpleNamespace

import pandas as pd
import pytest

from app import experiment_artifacts, ranking_diagnostics as lab, ranking_matrix
from research.verify_strategy_matrix import DIRECTIONS, frontier, verify


MATRIX = "/api/experiments/matrix"
DIAGNOSIS = "/api/experiments/diagnostics"


def train(client, seed=42, k=1, algorithm="popularity"):
    response = client.post("/api/experiments", json=dict(algorithm=algorithm, seed=seed, top_k=k))
    assert response.status_code == 200
    return response.json()


def body(*rows):
    return dict(expected_version=rows[0]["config"]["dataset_version"], experiment_ids=[r["id"] for r in rows])


def test_matrix_replays_metrics_and_rejects_mixed_scopes(client):
    a, b = train(client), train(client, algorithm="itemknn")
    request = dict(**body(a, b), seed=42)
    response = client.post(MATRIX, json=request)
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["candidate_sha256"] == a["config"]["evaluation_protocol"]["candidate_sha256"]
    assert result["diversity_users"] == 0 and result["same_environment"]
    for model, row in zip([a, b], result["rows"], strict=True):
        assert row["id"] == model["id"] and row["diversity"] is None
        assert row["precision"] == row["hit_rate"]
        assert row["ndcg"] == model["metrics"]["ndcg"]
        assert row["coverage"] == model["metrics"]["coverage"]
    assert result["rows"][1]["paired"]["precision"]["interval"] is None
    for invalid in (a, train(client, seed=7), train(client, k=2)):
        assert client.post(MATRIX, json=dict(**body(a, invalid), seed=42)).status_code == 422
    assert client.post(MATRIX, json={**request, "expected_version": "old"}).status_code == 409
    assert client.post(MATRIX, json=dict(**body(a), seed=42)).json()["rows"][0]["paired"] == {}


def test_export_replay_checks_receipts_metrics_and_frontier(client):
    a, b = train(client), train(client, algorithm="itemknn")
    report = client.post(MATRIX, json=dict(**body(a, b), seed=42)).json()
    objectives = ["ndcg", "coverage"]
    report.update(schema="pulselens-matrix-v1", dataset_id="shortvideo", baseline=a["id"], comparison=b["id"],
                  directions=DIRECTIONS, objectives=objectives,
                  evidence=[dict(id=r["id"], sha256=r["config"]["artifact"]["sha256"]) for r in [a,b]],
                  frontier=frontier(report["rows"], objectives, report["same_environment"]))
    database = client.app.state.engine.url.database
    assert verify(report, database)["experiments"] == 2
    for key, field in (("rows", "ndcg"), ("evidence", "sha256"), ("rows", "seconds")):
        edited = json.loads(json.dumps(report))
        edited[key][0][field] = -1
        with pytest.raises(ValueError):
            verify(edited, database)
    report["frontier"]["front"] = 99
    with pytest.raises(ValueError, match="frontier"):
        verify(report, database)


def test_replay_rejects_conflicting_candidate_catalog_even_with_matching_outer_receipt(client):
    from sqlalchemy import update
    from app import storage
    a = train(client)
    path = experiment_artifacts.artifact_directory(a["id"]) / "artifact.json"
    package = json.loads(path.read_bytes())
    package["evaluation"]["protocol"]["candidate_sha256"] = "f" * 64
    payload = json.dumps(package).encode()
    path.write_bytes(payload)
    a["config"]["artifact"]["sha256"] = experiment_artifacts.digest(payload)
    with client.app.state.engine.begin() as conn:
        conn.execute(update(storage.experiments).where(storage.experiments.c.id == a["id"]).values(config=a["config"]))
    response = client.post(MATRIX, json=dict(**body(a), seed=42))
    assert response.status_code == 409 and "协议" in response.json()["detail"]


def test_users_reconcile_with_filtered_cases_even_if_lists_are_short(client):
    a, b = train(client, k=10), train(client, k=10, algorithm="itemknn")
    request = body(a, b)
    data = client.post(DIAGNOSIS, json=request).json()
    missed = data["failures"]
    assert missed["short_lists"] == data["overall"]["users"]
    assert sum(missed["targets"].values()) == data["overall"]["targets"]
    assert missed["capacity_loss"] == 0 and missed["ranking"][0]["gap"] == 0
    for metric, groups in missed["changes"].items():
        assert sum(g["users"] for g in groups.values()) == data["overall"]["users"]
        assert sum(g["contribution"] for g in groups.values()) == pytest.approx(data["overall"]["paired"][metric]["delta"])
        for name, group in groups.items():
            focus = dict(outcome=name, metric=metric)
            cases = client.post(DIAGNOSIS, json=dict(**request, focus=focus)).json()
            assert cases["total"] == group["users"]
    for focus in (dict(outcome="loss"), dict(outcome="gap_b"), dict(metric="other")):
        assert client.post(DIAGNOSIS, json=dict(**body(a), focus=focus)).status_code == 422


def test_position_changes_with_equal_recall_and_exclusions_do_not_count_as_misses():
    test = pd.DataFrame(dict(user_id=["new","empty","seen","u","u","u","v"],
                             video_id=["1","x","a","1","2","3","2"], watch_time=5))
    plan = SimpleNamespace(users={"test": ["u","v"]}, protocol={"top_k": 2}, test=test,
                           catalog=["1","2","3","a"], seen={"u": {"a"}, "v": {"a"}},
                           warm_users={"empty","seen","u","v"}, targets={"test":{"u":["1","2","3"],"v":["2"]}})
    a = dict(u=dict(target_count=3, ranking=["1","2"], hit_count=2, recall=2/3, ndcg=1),
             v=dict(target_count=1, ranking=["1","2"], hit_count=1, recall=1, ndcg=.63))
    b = dict(u={**a["u"], "ranking":["3","2"]}, v={**a["v"], "ranking":["2","1"], "ndcg":1})
    result = lab.failure_breakdown(SimpleNamespace(plan=plan), [a,b])
    assert result["cold_users"] == result["outside_only"] == result["seen_only"] == 1
    assert result["capacity_loss"] == 1 and result["ranking"][1] == dict(gap=0, users=0)
    assert result["targets"] == dict(both=2, lost=1, gained=1, neither=0)
    assert result["changes"]["recall"]["tie"]["users"] == 2
    assert result["changes"]["ndcg"]["gain"]["contribution"] == pytest.approx(.185)
    assert lab.ranking_gap(dict(target_count=5, ranking=["1","2"], hit_count=1)) == 1


def test_diversity_uses_common_known_users_and_clock_evidence_is_optional():
    plan = SimpleNamespace(users={"test":["a","b"]}, catalog=["x","y","z","?"],
                           protocol=dict(counts={"test":{"target_events":2}}, candidate_sha256="c",
                                         source={"snapshot_sha256":"s"}, target_user_sha256={"test":"t"}))
    ref = SimpleNamespace(plan=plan, catalog={v:dict(category=c) for v,c in zip(plan.catalog,["A","B","A",None])})
    row = dict(ranking=["x","y"], hit_count=0, ndcg=0, recall=0)
    models = [dict(a=row,b=row), dict(a={**row,"ranking":["x","z"]},b={**row,"ranking":["x","?"]})]
    def package(key, seconds):
        return dict(experiment=dict(id=key, duration_seconds=seconds, algorithm="itemknn", config={"seed":0}))
    result = ranking_matrix.matrix(ref, models, [package("a", None), package("b", -1)])
    assert [r["known_users"] for r in result["rows"]] == [2, 1]
    assert result["diversity_users"] == 1 and [r["diversity"] for r in result["rows"]] == [1,0]
    assert not result["same_environment"] and all(r["seconds"] is None for r in result["rows"])
    assert result["rows"][1]["paired"]["ndcg"] == dict(delta=0, interval=None)
