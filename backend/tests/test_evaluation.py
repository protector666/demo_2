import copy
import math

import pandas as pd
import pytest

from app import evaluation
from app.recommendation import Recommender


def events():
    rows = []
    for index in range(70):
        rows.append({"user_id": "u" if index % 2 == 0 else "v", "video_id": ["a", "c", "b", "d"][index % 4],
            "event_time": float(index), "watch_time": 5., "liked": False, "known_fields": {"liked": True},
            "category": "category", "title": "title"})
    rows[66].update(video_id="f", watch_time=0)
    rows[68].update(user_id="w", video_id="f")
    rows[69].update(user_id="w", video_id="e")
    valid = [("u", "c", 5), ("u", "d", 5), ("u", "c", 5), ("u", "f", 5), ("u", "new", 5),
        ("z", "a", 5), ("u", "a", 5), ("v", "a", 5), ("v", "b", 5), ("w", "a", 5),
        ("w", "b", 5), ("u", "e", 3), ("u", "e", 3), ("v", "a", 5), ("v", "c", 5)]
    test = [("u", "c", 5), ("u", "d", 5), ("u", "c", 5), ("u", "e", 5), ("u", "f", 5),
        ("v", "a", 5), ("v", "b", 0), ("z", "a", 5), ("u", "new", 5), ("w", "a", 5),
        ("w", "c", 5), ("v", "a", 5), ("v", "c", 5), ("v", "d", 5), ("w", "f", 5)]
    for index, (user, item, watch) in enumerate(valid + test, start=70):
        rows.append({"user_id": user, "video_id": item, "event_time": float(index), "watch_time": watch,
            "liked": index in {81, 82}, "known_fields": {"liked": index != 81}, "category": "category", "title": "title"})
    return pd.DataFrame(rows)


def source():
    return {"id": "shortvideo", "version": "immutable", "snapshot_sha256": "a" * 64,
        "quality": {"source_quality": {"status": "reconstructed", "upstream_verified": False}}}


class FixedRanker:
    def rank(self, user_id, top_k):
        return {"u": ["c", "d"], "v": ["b", "a"], "w": ["a", "b"]}[user_id][:top_k]


def test_chronological_ties_never_cross_splits_and_train_catalog_only():
    frame = events()
    frame.event_time = frame.event_time // 3
    plan = evaluation.prepare_protocol(frame, source(), top_k=2)
    assert plan.train.event_time.max() < plan.valid.event_time.min()
    assert plan.valid.event_time.max() < plan.test.event_time.min()
    assert "new" not in plan.catalog
    assert not any(set(plan.train.event_time) & set(part.event_time) for part in (plan.valid, plan.test))


def test_all_distinct_targets_and_train_exposures_mask_with_explicit_exclusions():
    plan = evaluation.prepare_protocol(events(), source(), top_k=2)
    assert plan.targets["valid"]["u"] == ("c", "d", "e")
    assert plan.targets["test"]["u"] == ("c", "d", "e")
    assert "f" in plan.seen["u"]  # Ineffective training exposure is still seen.
    assert plan.target_times["valid"]["u"]["c"] == 70
    counts = plan.protocol["counts"]["valid"]
    assert counts["cold_user_events"] == counts["new_user_events"] == 1
    assert counts["cold_item_events"] == 1
    assert counts["seen_target_events"] == 3
    assert counts["duplicate_target_events"] == 2
    assert counts["target_events"] == 7 and counts["evaluated_users"] == 3
    assert counts["positive_events"] == (counts["cold_user_events"] + counts["cold_item_events"] +
        counts["seen_target_events"] + counts["duplicate_target_events"] + counts["target_events"])


def test_unknown_like_is_not_positive_and_three_seconds_is_not_effective():
    frame = events().iloc[[81, 82]].copy()
    assert evaluation.relevant(frame).tolist() == [False, True]
    frame["known_fields"] = ["{\"liked\":false}", "{\"liked\":true}"]
    assert evaluation.relevant(frame).tolist() == [False, True]


def test_multitarget_macro_recall_and_binary_ndcg_have_independent_expected_values():
    plan = evaluation.prepare_protocol(events(), source(), top_k=2)
    result = evaluation.evaluate_rankings(plan, FixedRanker(), bootstrap_samples=100)
    assert result["metrics"]["recall"] == pytest.approx((2 / 3 + 1 + .5) / 3)
    expected = (1 + 1 / math.log2(3) + 1 / (1 + 1 / math.log2(3))) / 3
    assert result["metrics"]["ndcg"] == pytest.approx(expected)
    assert result["metrics"]["coverage"] == 4 / 6
    assert len(result["per_user"]) == 3
    assert result["per_user"][0]["target_count"] == 3
    assert result["metrics"]["ci95"]["recall"][0] <= result["metrics"]["recall"] <= result["metrics"]["ci95"]["recall"][1]


def test_training_seed_does_not_change_protocol_but_source_targets_k_do():
    frame = events()
    one = evaluation.prepare_protocol(frame, source(), top_k=2, seed=1)
    assert one.fingerprint == evaluation.prepare_protocol(frame.sample(frac=1, random_state=4), source(), top_k=2, seed=9).fingerprint
    assert one.fingerprint != evaluation.prepare_protocol(frame, source(), top_k=3).fingerprint
    changed = copy.deepcopy(source())
    changed["snapshot_sha256"] = "b" * 64
    assert one.fingerprint != evaluation.prepare_protocol(frame, changed, top_k=2).fingerprint
    frame.loc[85, "watch_time"] = 0
    assert one.fingerprint != evaluation.prepare_protocol(frame, source(), top_k=2).fingerprint
    with pytest.raises(ValueError, match="SHA256"):
        evaluation.prepare_protocol(frame, {"id": "shortvideo", "version": "unknown"})


def test_heldout_feedback_never_changes_train_model_or_seen_masks():
    original = evaluation.prepare_protocol(events(), source(), top_k=2)
    changed_frame = events()
    changed_frame.loc[changed_frame.event_time.ge(70), "watch_time"] = 999
    changed = evaluation.prepare_protocol(changed_frame, source(), top_k=2)
    assert original.train.equals(changed.train)
    assert original.seen == changed.seen
    assert original.targets["test"]["u"] == ("c", "d", "e")  # Valid targets remain possible test targets.
    for algorithm in ("popularity", "itemknn"):
        before, after = Recommender(original.train, algorithm), Recommender(changed.train, algorithm)
        assert before.rank("u", 2) == after.rank("u", 2)


@pytest.mark.parametrize("ranking", [["c", "c"], ["a", "c"], ["new", "c"], ["c"]])
def test_invalid_or_short_model_rankings_are_rejected(ranking):
    plan = evaluation.prepare_protocol(events(), source(), top_k=2)
    class InvalidRanker(FixedRanker):
        def rank(self, user, top_k):
            return ranking if user == "u" else super().rank(user, top_k)
    with pytest.raises(ValueError):
        evaluation.evaluate_rankings(plan, InvalidRanker(), bootstrap_samples=100)


def test_paired_bootstrap_uses_same_users_targets_and_rejects_incompatible_runs():
    plan = evaluation.prepare_protocol(events(), source(), top_k=2)
    one = evaluation.evaluate_rankings(plan, FixedRanker(), bootstrap_samples=100)
    same = evaluation.paired_comparison(one, copy.deepcopy(one), bootstrap_samples=100)
    assert same["paired_users"] == 3
    assert same["metrics"]["recall"] == {"difference": 0., "ci_lower": 0., "ci_upper": 0., "interval_excludes_zero": False}
    assert same["seed"] == evaluation.BOOTSTRAP_SEED
    for field in ("protocol_fingerprint", "split", "top_k"):
        other = copy.deepcopy(one)
        other[field] = "different"
        with pytest.raises(ValueError):
            evaluation.paired_comparison(one, other)
    other = copy.deepcopy(one)
    other["per_user"].pop()
    with pytest.raises(ValueError, match="用户"):
        evaluation.paired_comparison(one, other)
    other = copy.deepcopy(one)
    other["per_user"][0]["target_times"]["c"] += 1
    with pytest.raises(ValueError, match="目标"):
        evaluation.paired_comparison(one, other)


def test_skip_tuning_ci_and_cancel_before_scoring():
    plan = evaluation.prepare_protocol(events(), source(), top_k=2)
    result = evaluation.evaluate_rankings(plan, FixedRanker(), bootstrap_samples=0)
    assert result["metrics"]["ci95"] == {"recall": None, "ndcg": None}
    def cancel():
        raise InterruptedError("cancelled")
    with pytest.raises(InterruptedError):
        evaluation.evaluate_rankings(plan, FixedRanker(), cancel_check=cancel)
