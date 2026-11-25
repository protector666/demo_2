import csv
import hashlib
import io
import json
import math
import zipfile

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app import kuairand_benchmark as benchmark, kuairand_comparison, kuairand_history, kuairand_ingestion as kuai, pipeline, storage
from app.main import create_app
from app import kuairand_shuffle


def observations():
    events = []

    def add(user, item, offset, policy, watch, category="运动"):
        timestamp = benchmark.CUTOFF_MS + offset
        filename = next(name for name, value in kuai.LOGS.items() if value == policy)
        events.append({"dataset_id": kuai.DATASET_ID, "user_id": user, "video_id": item, "category": category,
            "watch_time": watch, "duration": 10, "watch_ratio": watch / 10, "period": "2022-04-22",
            "event_time": timestamp / 1000, "title": "", "tags": "",
            "liked": False, "commented": False, "shared": False, "source_row_ids": [{
                "dataset": kuai.DATASET_ID, "file": kuai.DATA_PREFIX + filename, "row": len(events),
                "context": {"time_ms": timestamp, "exposure_policy": policy}}]})

    add("1", "1", -2000, "standard", 4)
    add("1", "2", -1000, "standard", 1, "游戏")
    add("2", "3", -1000, "standard", 9)
    add("1", "3", 0, "standard", 9)
    add("1", "1", 1000, "random", 9)
    add("1", "4", -1000, "random", 9)
    for i in range(3, 16):
        add("1", str(i), 0, "random", 5 if i == 3 else 3)
    add("1", "4", 1000, "random", 9)
    add("2", "99", 1000, "random", 4)
    return pd.DataFrame(events)


def test_cutoff_first_random_exposure_and_train_seen_exclusion():
    frame = observations()
    train, candidates, counts = benchmark.prepare(frame)
    assert len(train) == 3 and train.time_ms.max() < benchmark.CUTOFF_MS
    assert set(candidates) == {"1"}
    assert {row["video_id"] for row in candidates["1"]} == {str(i) for i in range(3, 16)}
    assert [row["video_id"] for row in candidates["1"] if row["positive"]] == ["3"]
    assert counts["ignored_rows"] == 2 and counts["train_seen_candidates"] == 1
    assert counts["duplicate_random_rows"] == 1 and counts["excluded_history_users"] == 1

    ranking = benchmark.rank(train, candidates, "fixture")
    for row in candidates["1"]:
        row["positive"] = not row["positive"]
    changed = benchmark.rank(train, candidates, "fixture")
    for name in ranking:
        assert ranking[name]["per_user"][0]["ranking"] == changed[name]["per_user"][0]["ranking"]
        assert len(ranking[name]["per_user"][0]["ranking"]) == 10


def test_benchmark_is_bound_to_registered_snapshot_and_verified_zip(tmp_path, monkeypatch):
    monkeypatch.setenv("PULSELENS_KUAIRAND_BENCHMARK_ROOT", str(tmp_path / "benchmarks"))
    app = create_app(f"sqlite:///{tmp_path / 'test.sqlite'}")
    with TestClient(app) as client:
        engine = app.state.engine
        data = pipeline.publish_frame(engine, observations(), kuai.DATASET_ID, "benchmark fixture",
            {"source_quality": {"status": "official_files_verified"}}, kuai.CAPABILITIES)
        with engine.connect() as conn:
            dataset = conn.execute(select(storage.versions.c.manifest)).scalar_one()
        snapshot = pipeline.snapshot_directory(kuai.DATASET_ID, data["version"]) / "data.csv"
        report = benchmark.execute(dataset, snapshot)
        assert benchmark.execute(dataset, snapshot) == report
        status = client.get("/api/research/kuairand").json()
        assert status["available"] and status["summary"]["counts"]["evaluated_users"] == 1
        url = f"/api/research/kuairand/{report['version']}/bundle"
        response = client.get(url)
        assert response.status_code == 200
        with zipfile.ZipFile(io.BytesIO(response.content)) as bundle:
            manifest = json.loads(bundle.read("manifest.json"))
            for member in manifest["files"]:
                assert hashlib.sha256(bundle.read(member["name"])).hexdigest() == member["sha256"]
        root = f"/api/research/kuairand/{report['version']}"
        assert client.get(root + "/profile-shuffle").json() == {"available": False}
        cutoffs = client.get(root + "/ndcg-cutoffs").json()
        assert cutoffs["users"] == 1 and cutoffs["version"] == report["version"]
        assert [row["k"] for row in cutoffs["rows"]] == [3, 5, 10]
        assert all(row["ci_lower"] == row["ci_upper"] == row["difference"] == 0 for row in cutoffs["rows"])
        assert cutoffs["rows"][-1]["item_rate"] == report["models"][0]["ndcg"]
        assert [group["users"] for group in cutoffs["candidate_groups"]] == [1, 0, 0]
        assert cutoffs["candidate_groups"][-1]["ndcg"] is None
        contrasts = cutoffs["candidate_contrasts"]
        assert contrasts["bootstrap_samples"] == 0 and len(contrasts["rows"]) == 3
        assert all(r["ci_lower"] is None and r["difference"] is None for r in contrasts["rows"])
        groups = client.get(root + "/ranking-users").json()
        assert groups == {"improved": [], "declined": [], "tied": ["1"]}
        detail = client.get(root + "/ranking-users/1").json()
        assert detail["candidate_count"] == 13 and detail["target_count"] == 1
        assert detail["hit_ids"] == ["3"] and detail["item_rate"] == detail["category_affinity"]
        assert len(detail["item_rate"]["ranking"]) == 10
        assert detail["ranking_change"] == "unchanged"
        assert detail["entry_components"] is None
        assert client.get(root + "/ranking-users/2").status_code == 404
        summary = client.get(root + "/history").json()
        assert summary["source"]["snapshot_sha256"] == report["snapshot_sha256"]
        assert [row["users"] for row in summary["groups"]] == [1, 0, 0]
        assert summary["groups"][1]["metrics"] == {}
        assert [g["users"] for g in summary["ranking_changes"]] == [1, 0, 0, 1]
        assert summary["ranking_changes"][1]["mean_difference"] is None
        components = summary["entry_components"]
        assert components["group_users"] == 0 and components["cohort_users"] == 1
        assert len(components["rows"]) == 4
        assert all(r["group_mean"] is None and r["cohort_contribution"] == 0 for r in components["rows"])
        export = client.get(root + "/history.csv")
        assert export.status_code == 200
        row, = csv.DictReader(io.StringIO(export.content.decode("utf-8-sig")))
        assert row["training_videos"] == "2" and row["targets"] == "1" and row["history_group"] == "2-9"
        assert row["benchmark_version"] == report["version"]
        assert row["ranking_change"] == "unchanged"
        assert all(row[k] == "" for k in kuairand_comparison.ENTRY_TERMS)
        preview = client.get(root + "/report")
        assert preview.status_code == 200 and "text/html" in preview.headers["Content-Type"]
        assert "default-src 'none'" in preview.headers["Content-Security-Policy"]
        assert "训练历史分组诊断" in preview.text and report["snapshot_sha256"] in preview.text
        assert 'id="ndcg-cutoffs"' in preview.text and 'id="ndcg-rank-bands"' in preview.text
        assert "第 4–5 名" in preview.text and "NDCG@10 合计" in preview.text
        download = client.get(root + "/report", params={"download": True})
        assert download.content == preview.content and download.headers["Content-Disposition"].startswith("attachment")
        package = client.get(root + "/report.zip")
        assert package.status_code == 200
        with zipfile.ZipFile(io.BytesIO(package.content)) as archive:
            index = json.loads(archive.read("checksums.json"))
            assert index["source"]["protocol_fingerprint"] == report["fingerprint"]
            assert set(index["files"]) == {"report.html", "overall.csv", "history-groups.csv", "history-users.csv",
                                           "ndcg-cutoffs.csv", "ndcg-rank-bands.csv", "benchmark-evidence.zip",
                                           "ndcg-candidate-groups.csv", "ndcg-candidate-contrasts.csv", "ranking-changes.csv",
                                           "entry-components.csv", "entry-contrast.csv"}
            exported, = csv.DictReader(io.StringIO(archive.read("entry-contrast.csv").decode("utf-8-sig")))
            assert exported["difference"] == exported["ci_lower"] == exported["ci_upper"] == ""
            assert exported["group_users"] == exported["bootstrap_samples"] == "0"
            assert 'id="entry-contrast"' in preview.text
            parts = list(csv.DictReader(io.StringIO(archive.read("entry-components.csv").decode("utf-8-sig"))))
            assert 'id="entry-components"' in preview.text and len(parts) == 4
            assert all(r["group_mean"] == "" and r["group_users"] == "0" and r["cohort_users"] == "1" for r in parts)
            changes = list(csv.DictReader(io.StringIO(archive.read("ranking-changes.csv").decode("utf-8-sig"))))
            assert changes[1]["mean_difference"] == "" and float(changes[1]["net_contribution"]) == 0
            assert 'id="ranking-changes"' in preview.text
            contrasts = list(csv.DictReader(io.StringIO(archive.read("ndcg-candidate-contrasts.csv").decode("utf-8-sig"))))
            assert len(contrasts) == 3 and all(row["ci_upper"] == "" and row["family_size"] == "3" for row in contrasts)
            assert 'id="candidate-contrasts"' in preview.text
            pools = list(csv.DictReader(io.StringIO(archive.read("ndcg-candidate-groups.csv").decode("utf-8-sig"))))
            assert pools[0]["users"] == "1" and pools[-1]["ci_lower"] == pools[-1]["max_candidates"] == ""
            assert 'id="candidate-groups"' in preview.text
            assert archive.read("report.html") == preview.content and archive.read("history-users.csv") == export.content
            for name, entry in index["files"].items():
                data = archive.read(name)
                assert (entry["bytes"], entry["sha256"]) == (len(data), hashlib.sha256(data).hexdigest())
            groups = list(csv.DictReader(io.StringIO(archive.read("history-groups.csv").decode("utf-8-sig"))))
            assert len(groups) == 6 and groups[0]["users"] == "1" and groups[-1]["ci_lower"] == ""
            lengths = list(csv.DictReader(io.StringIO(archive.read("ndcg-cutoffs.csv").decode("utf-8-sig"))))
            bands = list(csv.DictReader(io.StringIO(archive.read("ndcg-rank-bands.csv").decode("utf-8-sig"))))
            assert [int(row["k"]) for row in lengths] == [3, 5, 10]
            assert [(row["row_type"], int(row["first_rank"]), int(row["last_rank"])) for row in bands] == [
                ("band", 1, 3), ("band", 4, 5), ("band", 6, 10), ("total", 1, 10)]
            expected = [*cutoffs["rows"], *cutoffs["segments"], cutoffs["rows"][-1]]
            for row, reference in zip(lengths + bands, expected, strict=True):
                assert all(row[key] == str(value) for key, value in index["source"].items())
                assert all(float(row[key]) == reference[key] for key in
                           ("item_rate", "category_affinity", "difference", "ci_lower", "ci_upper"))
            assert archive.read("benchmark-evidence.zip") == response.content
        with snapshot.open("ab") as stream:
            stream.write(b"changed")
        assert client.get(root + "/history").status_code == 409
        assert client.get(root + "/report").status_code == 409
        assert client.get(root + "/report.zip").status_code == 409
        (benchmark.root() / report["version"] / "candidates.json").write_text("{}", encoding="utf-8")
        assert not client.get("/api/research/kuairand").json()["available"]
        assert client.get(url).status_code == 409
        assert client.get(root + "/ranking-users").status_code == 409
        assert client.get(root + "/ranking-users/1").status_code == 409
        assert client.get(root + "/ndcg-cutoffs").status_code == 409


def test_cutoffs_normalize_each_user_at_each_depth_and_keep_zero_hits():
    items = list("ABCDEFGHIJ")
    weights = [1 / math.log2(i + 2) for i in range(10)]
    # First user has four relevant candidates, only one of which is in the top ten.
    base = {"user_id": "z", "candidate_count": 14, "target_ids": ["A", "X", "Y", "Z"],
            "ranking": items, "ndcg": 1 / sum(weights[:4])}
    moved = {**base, "ranking": items[1:5] + ["A"] + items[5:], "ndcg": weights[4] / sum(weights[:4])}
    missed = {"user_id": "a", "candidate_count": 12, "target_ids": ["X"], "ranking": items, "ndcg": 0}
    rankings = {"item_rate": {"per_user": [base, missed]}, "category_affinity": {"per_user": [moved, missed]}}
    manifest = {"version": "fixture", "dataset_version": "data", "snapshot_sha256": "sha",
                "counts": {"evaluated_users": 2}, "recipe": {"bootstrap_samples": 1000, "bootstrap_seed": 1729}}
    values = kuairand_comparison.ndcg_at_cutoffs(manifest, rankings)
    assert values["users"] == 2
    for row in values["rows"]:
        k = row["k"]
        denominator = sum(weights[:min(4, k)])
        left, right = 1 / denominator, (weights[4] if k >= 5 else 0) / denominator
        assert row["item_rate"] == pytest.approx(left / 2)
        assert row["category_affinity"] == pytest.approx(right / 2)
        assert row["difference"] == pytest.approx((right - left) / 2)
        assert [row["ci_lower"], row["ci_upper"]] == pytest.approx([right - left, 0.0])
    moved["ndcg"] = 0.99
    with pytest.raises(ValueError, match="NDCG@10"):
        kuairand_comparison.ndcg_at_cutoffs(manifest, rankings)


def test_ndcg_rank_bands_preserve_full_depth_denominator_and_absolute_positions():
    # Put the same six targets on opposite sides of the 3/4 and 5/6 boundaries.
    items = list("ABCDEFGHIJ")
    targets = list("ACDFJX")
    weights = [1 / math.log2(i + 2) for i in range(10)]
    ideal = sum(weights[:len(targets)])
    left_hits, right_hits = ([1, 3, 4, 6, 10], [1, 5, 7, 8, 10])
    def record(ranking, hits):
        return {"user_id": "a", "candidate_count": 12, "target_ids": targets, "ranking": ranking,
                "ndcg": sum(weights[i - 1] for i in hits) / ideal}
    # Both models also have a paired user with zero hits.
    missed = {"user_id": "b", "candidate_count": 12, "target_ids": ["Z"], "ranking": items, "ndcg": 0.}
    rankings = {"item_rate": {"per_user": [record(items, left_hits), missed]},
                "category_affinity": {"per_user": [record(list("ABEGCHDFIJ"), right_hits), missed]}}
    manifest = {"version": "fixture", "dataset_version": "data", "snapshot_sha256": "sha",
                "counts": {"evaluated_users": 2}, "recipe": {"bootstrap_samples": 1000, "bootstrap_seed": 1729}}
    result = kuairand_comparison.ndcg_at_cutoffs(manifest, rankings)
    segments = result["segments"]
    assert [(row["first_rank"], row["last_rank"]) for row in segments] == [(1, 3), (4, 5), (6, 10)]
    for row in segments:
        left, right = [sum(weights[i - 1] for i in hits if row["first_rank"] <= i <= row["last_rank"]) / ideal
                       for hits in (left_hits, right_hits)]
        delta = right - left
        assert [row["item_rate"], row["category_affinity"], row["difference"]] == pytest.approx([left/2, right/2, delta/2])
        assert [row["ci_lower"], row["ci_upper"]] == pytest.approx(sorted((delta, 0.)))
    for key in ("item_rate", "category_affinity", "difference"):
        assert sum(row[key] for row in segments) == pytest.approx(result["rows"][-1][key])


def test_shuffled_profiles_score_recipient_targets_and_keep_baseline():
    items = [str(i) for i in range(12)]
    training = []
    for i, item in enumerate(items):
        category = "A" if i < 6 else "B"
        for positive in (False, True):
            training.append(("neutral", item, category, positive))
    for user, preferred in (("a", "A"), ("b", "B")):
        for category in ("A", "B"):
            training.append((user, user + category, category, category == preferred))
    train = pd.DataFrame(training, columns=["user_id", "video_id", "category", "positive"])
    candidates = {u: [{"video_id": item, "positive": (int(item) < 6) == (u == "a")} for item in items]
                  for u in ("a", "b")}
    blocks = kuairand_shuffle.matched_blocks(candidates, {"a": 2, "b": 2})
    originals = benchmark.rank(train, candidates, "test")
    kuairand_shuffle.score_blocks(train, candidates, {"fingerprint": "test"}, originals, blocks)
    matrix = np.asarray(blocks[0]["ndcg"])
    assert np.allclose(matrix.diagonal(), 1.) and matrix[0, 1] < 1 and matrix[1, 0] < 1
    summary, draws = kuairand_shuffle.summarize(blocks)
    assert summary["difference"] > 0 and np.allclose(draws, (matrix[0, 1] + matrix[1, 0]) / 2)
    assert summary["ci_lower"] is None and summary["ci_upper"] is None
    with pytest.raises(ValueError, match="两位"):
        kuairand_shuffle.matched_blocks(["a"], {"a": 2})
    originals["category_affinity"]["per_user"][0]["ranking"].reverse()
    with pytest.raises(ValueError, match="冻结榜单"):
        kuairand_shuffle.score_blocks(train, candidates, {"fingerprint": "test"}, originals, blocks)


def test_candidate_group_boundaries_keep_each_user_and_zero_hits():
    sizes = [11, 19, 20, 39, 40, 762]
    pairs = [({"candidate_count": size, "target_ids": ["X"]}, {}) for size in sizes]
    scores = np.array([[0., 0.], [.5, 1.], [1., .5], [1., .5], [0., 0.], [.5, .5]])
    groups, contrasts = kuairand_comparison.analyze_candidate_groups(pairs, scores, 1000, 1729)
    assert [(g["users"], g["candidates"], g["targets"]) for g in groups] == [(2, 30, 2), (2, 59, 2), (2, 802, 2)]
    assert [g["ndcg"]["difference"] for g in groups] == [.25, -.5, 0.]
    assert groups[0]["ndcg"]["ci_lower"] == 0 and groups[0]["ndcg"]["ci_upper"] == .5
    rows = contrasts["rows"]
    assert [r["difference"] for r in rows] == [-.75, -.25, .5]
    # Only the first group's mean varies in this fixture. Its maximum error is 0.25.
    assert [r["ci_lower"] for r in rows] == [-1., -.5, .25]
    assert [r["ci_upper"] for r in rows] == [-.5, 0., .75]
    _, sparse = kuairand_comparison.analyze_candidate_groups(pairs[:-1], scores[:-1], 1000, 1729)
    assert sparse["bootstrap_samples"] == 0 and sparse["rows"][0]["difference"] == -.75
    assert all(r["ci_lower"] is None for r in sparse["rows"])
    pairs[0][0]["candidate_count"] = 10
    with pytest.raises(ValueError, match="纳入条件"):
        kuairand_comparison.analyze_candidate_groups(pairs, scores, 1000, 1729)


def test_rank_groups_use_unrounded_paired_scores():
    scores = {"a": (0.5, 0.500000001), "b": (0.500000001, 0.5), "c": (0., 0.)}
    users = {user: ({"ndcg": before}, {"ndcg": after}) for user, (before, after) in scores.items()}
    assert kuairand_comparison.group_users(users) == {"improved": ["a"], "declined": ["b"], "tied": ["c"]}


def test_history_buckets_keep_boundaries_and_compare_same_users():
    counts = [2, 9, 10, 29, 30, 100]
    history = dict(zip(map(str, range(len(counts))), counts))
    video = [{"user_id": user, "target_ids": ["1"], "candidate_count": 13, "ranking": list("0123456789"),
              "recall": .4, "ndcg": .5} for user in history]
    category = [{**row, "ranking": row["ranking"][::-1], "ndcg": .4 if i < 2 else .6} for i, row in enumerate(video)]
    meta = {"top_k": 10, "split": "random_test", "protocol_fingerprint": "fixture"}
    rankings = {"item_rate": {**meta, "per_user": video}, "category_affinity": {**meta, "per_user": category}}
    manifest = {"counts": {"evaluated_users": 6, "candidates": 78, "targets": 6}, "recipe": {"bootstrap_samples": 100}}
    groups, rows = kuairand_history.summarize(manifest, rankings, history)
    assert [(row["id"], row["users"], row["candidates"]) for row in groups] == [("2-9", 2, 26), ("10-29", 2, 26), ("30+", 2, 26)]
    assert [row["history_group"] for row in rows] == ["2-9", "2-9", "10-29", "10-29", "30+", "30+"]
    assert groups[0]["metrics"]["ndcg"]["difference"] < 0 < groups[1]["metrics"]["ndcg"]["difference"]
    category[0]["target_ids"] = ["2"]
    with pytest.raises(ValueError, match="候选口径"):
        kuairand_history.summarize(manifest, rankings, history)


def test_ranking_changes_distinguish_structural_ties_and_use_cohort_denominator():
    before = {"ranking": list("ABCDEFGHIJ"), "ndcg": .5}
    cases = [("ABCDEFGHIJ", .5), ("BACDEFGHIJ", .75), ("JBCDEFGHIA", .5),
             ("ABCDEFGHIQ", .25), ("QBCDEFGHIJ", .5)]
    records = []
    for items, score in cases:
        kind = kuairand_comparison.ranking_change(before, {"ranking": list(items), "ndcg": score})
        records.append({"ranking_change": kind, "delta_ndcg": score - before["ndcg"]})
    rows = kuairand_comparison.summarize_ranking_changes(records)
    assert [(r["change_type"], r["improved"], r["declined"], r["tied"]) for r in rows] == [
        ("unchanged", 0, 0, 1), ("reordered", 1, 0, 1), ("new_entries", 0, 1, 1), ("total", 1, 1, 3)]
    assert [r["mean_difference"] for r in rows] == pytest.approx([0, .125, -.125, 0])
    assert [r["net_contribution"] for r in rows] == pytest.approx([0, .05, -.05, 0])
    assert rows[-1]["positive_contribution"] == -rows[-1]["negative_contribution"] == .05
    with pytest.raises(ValueError, match="Top 10"):
        kuairand_comparison.ranking_change(before, {"ranking": list("ABCDEFGHIH"), "ndcg": .5})
    with pytest.raises(ValueError, match="NDCG@10"):
        kuairand_comparison.ranking_change(before, {**before, "ndcg": .6})


def test_entry_components_preserve_absolute_rank_and_full_user_ideal():
    weights = [1 / math.log2(rank + 1) for rank in range(1, 11)]
    ideal = sum(weights)  # Twelve targets in the candidate pool, including targets outside both lists.
    targets = list("AEJKMNOPQRST")
    before = {"ranking": list("ABCDEFGHIJ"), "target_ids": targets, "ndcg": (1 + weights[4] + weights[9]) / ideal}
    after = {"ranking": list("KBCDAFGHIL"), "target_ids": targets, "ndcg": (1 + weights[4]) / ideal}
    expected = {"entered_ndcg": 1 / ideal, "exited_ndcg": -(weights[4] + weights[9]) / ideal,
                "retained_ndcg": (weights[4] - 1) / ideal}
    parts = kuairand_comparison.entry_components(before, after)
    assert parts == pytest.approx(expected)
    reverse = kuairand_comparison.entry_components(after, before)
    assert reverse["retained_ndcg"] == pytest.approx(-expected["retained_ndcg"])
    rows = [{"user_id": "a", "ranking_change": "new_entries", **parts, "delta_ndcg": after["ndcg"] - before["ndcg"]},
            {"ranking_change": "unchanged", "delta_ndcg": 0.}]
    report = kuairand_comparison.summarize_entry_components(rows, 100, 1729)
    assert report["paired_contrast"]["ci_lower"] is None and report["paired_contrast"]["difference"] is not None
    assert (report["group_users"], report["cohort_users"]) == (1, 2)
    for row in report["rows"]:
        value = expected.get(row["component"], after["ndcg"] - before["ndcg"])
        assert row["group_mean"] == pytest.approx(value)
        assert row["cohort_contribution"] == pytest.approx(value / 2)
    with pytest.raises(ValueError, match="NDCG@10"):
        kuairand_comparison.entry_components(before, {**after, "ndcg": after["ndcg"] + .001})


def test_entry_components_keep_hit_replacements_with_zero_net_gain():
    before = {"ranking": list("ABCDEFGHIJ"), "target_ids": ["A", "K"], "ndcg": 1 / (1 + 1 / math.log2(3))}
    after = {**before, "ranking": list("KBCDEFGHIJ")}
    assert kuairand_comparison.entry_components(before, after) == pytest.approx({
        "entered_ndcg": before["ndcg"], "exited_ndcg": -before["ndcg"], "retained_ndcg": 0.})


def test_entry_contrast_resamples_users_with_their_correlated_components():
    # For both users the retained term exactly equals net replacement plus 1/8.
    rows = [{"user_id": user, "ranking_change": "new_entries", "entered_ndcg": entered, "exited_ndcg": -.25,
             "retained_ndcg": entered - .125, "delta_ndcg": 2 * entered - .375}
            for user, entered in (("2", .5), ("10", .125))]
    report = kuairand_comparison.summarize_entry_components(rows, 1000, 1729)["paired_contrast"]
    assert report["difference"] == report["ci_lower"] == report["ci_upper"] == .125
    rows[0]["retained_ndcg"] -= .5
    rows[0]["delta_ndcg"] -= .5
    compare = kuairand_comparison.summarize_entry_components
    assert compare(rows, 100, 23) == compare(rows[::-1], 100, 23)
