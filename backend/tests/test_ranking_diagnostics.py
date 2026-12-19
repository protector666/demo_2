"""Cross-check the interactive diagnosis against persisted experiment evidence."""
import json

import pandas as pd
import pytest
from sqlalchemy import update

from app import experiment_artifacts, pipeline, ranking_diagnostics as lab, storage

URL = "/api/experiments/diagnostics"


def train(client, algorithm="popularity", k=1):
    response = client.post("/api/experiments", json={"algorithm": algorithm, "top_k": k})
    assert response.status_code == 200, response.text
    return response.json()


def query(*experiments, **options):
    return dict(experiment_ids=[e["id"] for e in experiments],
                expected_version=experiments[0]["config"]["dataset_version"], **options)


def test_diagnostic_accounts_for_all_targets_and_users(client):
    a, b = train(client), train(client, "itemknn")
    response = client.post(URL, json=query(a, b))
    assert response.status_code == 200, response.text
    data = response.json()
    counts = data["counts"]
    assert counts == a["config"]["evaluation_protocol"]["counts"]["test"]
    total = data["overall"]
    assert total["targets"] == counts["target_events"] > 0
    assert total["users"] == counts["evaluated_users"]
    for metric, experiment in zip(total["metrics"], [a, b], strict=True):
        for key in ("coverage", "ndcg", "recall"):
            assert metric[key] == pytest.approx(experiment["metrics"][key])
    for axis, groups in data["groups"].items():
        assert sum(row["users"] for row in groups) == total["users"]
        assert sum(row["targets"] for row in groups) == total["targets"]
        for row in groups:
            if not row["users"]:
                assert row["metrics"][0]["hit_rate"] is None
                continue
            assert row["paired"]["recall"]["interval"] is None
            focus = dict(axis=axis, group=row["index"])
            detail = client.post(URL, json=query(a, b, focus=focus)).json()
            assert detail["total"] == row["users"]
            assert detail["item"]["profile"]["groups"][axis] == row["index"]


def test_case_lists_are_saved_rankings_and_scope_filters_apply(client):
    a, b = train(client), train(client, "itemknn")
    body = query(a, b, focus={})
    case = client.post(URL, json=body).json()["item"]
    targets = {t["video_id"] for t in case["targets"]}
    for i, model in enumerate([a, b]):
        saved = client.get("/api/experiments/" + model["id"] + "/cases").json()["item"]
        entries = case["lists"][i]["entries"]
        assert saved["user_id"] == case["user_id"]
        assert targets == set(saved["target_ids"])
        assert [r["video_id"] for r in entries] == saved["ranking"]
        others = [r["video_id"] for r in case["lists"][1 - i]["entries"]]
        for entry in entries:
            assert entry["hit"] == (entry["video_id"] in targets)
            assert entry["other_rank"] == (others.index(entry["video_id"]) + 1 if entry["video_id"] in others else None)
            assert entry["reason"]["method"] in {"popularity", "popularity_fallback", "item_similarity"}
    for focus in [{"q": "nobody"}, {"page": 20000}]:
        assert client.post(URL, json=query(a, focus=focus)).json()["item"] is None
    for focus in [{"axis": "interest"}, {"group": 1}, {"axis": "history", "group": 3}, {"outcome": "different"}]:
        assert client.post(URL, json=query(a, focus=focus)).status_code == 422
    assert client.post(URL, json=query(a)).json()["overall"]["paired"] == {}


def test_refuse_incompatible_versions_or_k_and_tampering_even_with_cached_reference(client):
    a, b = train(client), train(client, k=2)
    body = query(a)
    assert client.post(URL, json=query(a, b)).status_code == 422
    assert client.post(URL, json=query(a, a)).status_code == 422
    assert client.post(URL, json={**body, "expected_version": "stale"}).status_code == 409
    assert client.post(URL, json=body).status_code == 200
    snapshot = pipeline.snapshot_directory("shortvideo", body["expected_version"]) / "data.csv"
    original = snapshot.read_bytes()
    snapshot.write_bytes(original + b"\n")
    assert client.post(URL, json=body).status_code == 409
    snapshot.write_bytes(original)
    path = experiment_artifacts.artifact_directory(a["id"]) / "artifact.json"
    package = json.loads(path.read_bytes())
    package["evaluation"]["test"]["per_user"][0]["target_times"] = {}
    payload = json.dumps(package).encode()
    path.write_bytes(payload)
    assert client.post(URL, json=body).status_code == 409
    # Even a matching outer digest cannot legitimize an incorrect holdout.
    config = a["config"]
    config["artifact"]["sha256"] = experiment_artifacts.digest(payload)
    with client.app.state.engine.begin() as conn:
        conn.execute(update(storage.experiments).where(storage.experiments.c.id == a["id"]).values(config=config))
    assert client.post(URL, json=body).status_code == 409


def test_training_features_are_train_only_and_unknown_is_distinct():
    rows = [dict(event_time=1700000000 + i * 86400, user_id="001", video_id=str(i), duration=8,
                 watch_time=5, category="音乐" if i < 6 else "运动") for i in range(10)]
    features, catalog = lab.train_facts(pd.DataFrame(rows))
    assert features["001"]["share"] == .6
    assert features["001"]["groups"] == {"activity": 2, "history": 0, "interest": 2}
    assert len(features["001"]["recent"]) == 5 and len(catalog) == 10
    missing, _ = lab.train_facts(pd.DataFrame(rows).assign(category="未分类"))
    assert missing["001"]["groups"]["interest"] == 3
    assert missing["001"]["share"] is None


def test_paired_intervals_are_directional_and_small_or_constant_samples_are_flagged():
    users = list(range(30))
    base = dict(hit_count=0, target_count=1, ranking=["a"], recall=0., ndcg=0.)
    a = {u: base for u in users}
    b = {u: dict(base, hit_count=1, recall=1., ndcg=1.) if u % 2 else base for u in users}
    ab = lab.summarize(users, [a, b], 10)
    assert ab["paired"]["recall"]["delta"] == .5
    assert ab["paired"]["hit_rate"]["interval"][0] > 0
    assert lab.summarize(users, [b, a], 10)["paired"]["ndcg"]["delta"] == -.5
    assert lab.summarize(users[:29], [a, b], 10)["paired"]["recall"]["interval"] is None
    assert lab.summarize(users, [a, a], 10)["paired"]["recall"]["interval"] is None


def test_verified_bpr_scores_require_matching_rank_order(tmp_path, monkeypatch):
    from types import SimpleNamespace
    import numpy as np

    monkeypatch.setenv("PULSELENS_EXPERIMENT_ROOT", str(tmp_path))
    identity = "b" * 32
    folder = experiment_artifacts.artifact_directory(identity)
    folder.mkdir()
    path = folder / "model.npz"
    np.savez(path, items=["a", "b", "c"], users=["007"],
             user_factors=[[1., 2.]], item_factors=[[9., 7.], [1., 1.], [2., 2.]],
             item_bias=[0., 1., -3.])
    proof = {"name": path.name, "sha256": experiment_artifacts.digest(path.read_bytes())}
    package = {"experiment": {"id": identity}, "files": [proof]}
    plan = SimpleNamespace(catalog=("a", "b", "c"), seen={"007": {"a"}})
    result = lab.bpr_reasons(package, "007", ["b", "c"], plan)
    assert result["b"] == {"method": "bpr_score", "score": 4., "bias": 1., "affinity": 3.}
    assert lab.bpr_reasons(package, "007", ["c", "b"], plan) == {}
    proof["sha256"] = "0" * 64
    with pytest.raises(ValueError, match="指纹"):
        lab.bpr_reasons(package, "007", ["b", "c"], plan)


def test_empty_and_duplicate_user_lists_are_rejected(client):
    model = train(client)
    path = experiment_artifacts.artifact_directory(model["id"]) / "artifact.json"
    package = json.loads(path.read_bytes())
    saved = package["evaluation"]["test"]["per_user"]
    snapshot = storage.get_dataset(client.app.state.engine, "shortvideo")
    snapshot["snapshot_sha256"] = model["config"]["snapshot_sha256"]
    ref = lab.SnapshotReader().load(snapshot, model["config"])
    for bad in [[], saved + [saved[0]]]:
        package["evaluation"]["test"]["per_user"] = bad
        with pytest.raises(ValueError, match="用户"):
            lab.verified_rows(ref.plan, package)


def test_saved_cohort_is_rebuilt_before_intersection_with_test(client):
    experiment = train(client)
    version = experiment["config"]["dataset_version"]
    base = dict(v=1, name="三人", dataset_id="shortvideo", version=version,
                completion_threshold=.9, segment="all", min_views=10)

    def analyze(**updates):
        raw = json.dumps({**base, **updates})
        return client.post(URL, json=query(experiment, training_cohort=raw))

    # All three users have 10 rows across the whole observation period, but
    # only seven each before the validation boundary.
    assert client.get("/api/users", params={"cohort":json.dumps(base)}).json()["total"] == 3
    result = analyze().json()
    assert result["training_cohort"]["training_users"] == 0
    assert result["training_cohort"]["metrics"][0]["ndcg"] is None
    assert result["overall"]["users"] > 0
    all_train = analyze(min_views=7).json()
    assert all_train["training_cohort"]["training_users"] == 3
    assert all_train["training_cohort"]["metrics"] == result["overall"]["metrics"]
    assert all_train["overall"] == result["overall"]
    assert analyze(min_views=1, start="2099-01-01").json()["training_cohort"]["users"] == 0
    assert analyze(version="old").status_code == 409
    assert analyze(dataset_id="vk_lsvd").status_code == 422
    assert analyze(user_ids=["a"]).status_code == 422
