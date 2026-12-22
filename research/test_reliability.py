"""Fixed-cohort, paired inference and controlled benchmark invariants."""
from itertools import permutations
from types import SimpleNamespace

import pandas as pd
import pytest

from research.reliability_data import locked_plan, membership, reserve
from research.reliability_analysis import compare, summarize_differences, timing_summary
from research.run_reliability import fit, train_inputs


def test_user_draw_is_blind_order_invariant_and_keeps_complete_histories():
    pool = pd.DataFrame(dict(dataset_id="shortvideo", user_id=["old", "001", "2", "001", "3", "4"],
                             event_time=range(6), video_id="v", watch_time=0))
    sample = dict(users=3, seed=16042)
    drawn = reserve(pool, {"old"}, sample)
    other = reserve(pool.iloc[::-1].assign(watch_time=99), {"old"}, sample)
    assert membership(drawn, {"old"}, sample) == membership(other, {"old"}, sample)
    assert "old" not in set(drawn.user_id)
    assert drawn.equals(pool[pool.user_id.isin(drawn.user_id)])
    with pytest.raises(ValueError, match="不足"):
        reserve(pool, {"old"}, dict(sample, users=5))
    with pytest.raises(ValueError, match="开发用户"):
        membership(drawn, {drawn.iloc[0].user_id}, sample)


def test_aggregate_resamples_people_not_the_number_of_seeds():
    first = [0, 1] * 15
    second = [1, 0] * 15
    result = summarize_differences([first, second, [.5] * 30])
    assert result["users"] == 30 and result["delta"] == .5
    assert result["positive"] == 3 and result["interval"] is None and not result["supported"]
    assert summarize_differences([first[:-1]] * 3)["interval"] is None
    positive = summarize_differences([first, first, first])
    assert positive["supported"] and positive["interval"][0] > 0
    mixed = summarize_differences([first, first, [-.01] * 30])
    assert mixed["interval"][0] > 0 and not mixed["supported"]
    assert mixed["positive"] == 2 and mixed["negative"] == 1 and mixed["sd"] > 0
    tied = summarize_differences([first, first, [0] * 30])
    assert tied["tied"] == 1 and not tied["supported"]


def test_seed_and_user_identity_are_mandatory():
    record = dict(hit_count=1, ranking=["v"], ndcg=1., recall=1.)
    runs = {(name, seed): {"u": record} for name in ("raw", "multi") for seed in [7, 42, 2026]}
    def run(seeds):
        return compare(["u"], runs, seeds, "raw", "multi")
    assert run([7, 42, 2026])["metrics"]["precision"]["tied"] == 3
    with pytest.raises(ValueError, match="重复"):
        run([7, 7, 42])
    with pytest.raises(ValueError, match="缺少"):
        run([7, 42, 0])
    runs["multi", 7] = {"other": record}
    with pytest.raises(ValueError, match="配对"):
        run([7, 42, 2026])


def test_only_explicit_train_feedback_changes_the_model():
    train = pd.DataFrame(dict(user_id=["u","u","t","t"], video_id=["1","2","3","4"],
                              duration=10, watch_time=[4,0,4,1], event_time=range(4), commented=True,
                              known_fields=[{}, {"commented":True}, {}, {"commented":False}]))
    masks, labels = train_inputs(SimpleNamespace(train=train))
    assert masks["multi"].tolist() == [True,True,True,False]
    assert masks["raw"].tolist() == [True,False,True,False]
    assert labels["added_positive_pairs"] == 1
    params = dict(locked_plan()["bpr"], epochs=1)
    for name in ("popularity","raw","multi"):
        model = fit(train, ("1","2","3","4"), masks[name], name, 42, params)
        ranking = model.rank("u", 10)
        assert {r["video_id"] if isinstance(r, dict) else r for r in ranking} == {"3","4"}


def test_benchmark_requires_balanced_complete_repeats_and_identical_rankings():
    plan = locked_plan()
    digests = {name: name for name in plan["models"]}
    batches = [[dict(model=name, fit_ns=(i+1)*1000000, rank_ns=2000000, ranking_sha256=name)
                for name in batch] for i, batch in enumerate(permutations(plan["models"]))]
    result = timing_summary(batches, plan, digests, 10)
    assert result["multi"]["fit"] == dict(median_ms=3.5, min_ms=1, max_ms=6)
    assert result["raw"]["amortized_ms"] == .2
    for bad in (batches[:-1], batches[::-1]):
        with pytest.raises(ValueError):
            timing_summary(bad, plan, digests, 10)
    with pytest.raises(ValueError, match="榜单"):
        timing_summary(batches, plan, {**digests, "raw": "changed"}, 10)
    batches[0][0]["fit_ns"] = -1
    with pytest.raises(ValueError, match="耗时"):
        timing_summary(batches, plan, digests, 10)
