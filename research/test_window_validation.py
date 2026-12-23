"""Boundaries that would change the locked offline decision."""
from copy import deepcopy
from math import nan

import pandas as pd
import pytest

from research.window_data import assign, locked_plan
from research.window_analysis import (compare_rows, decide, distribution, make_protocol, midnight,
                                      orders, summarize_timing)
from research.run_reliability import train_inputs


def test_exclude_before_cut_round_robin_disjoint_and_stable():
    plan = locked_plan()
    plan["sample"]["per_window"] = 2
    users = [str(i) for i in range(8)]
    result = assign(users, {"0", "1"}, plan)
    assert result == assign(users[::-1], {"0", "1"}, plan)
    assert set.union(*result.values()) == set(users[2:])
    assert all(len(u) == 2 for u in result.values())
    with pytest.raises(ValueError, match="不足"):
        assign(users, {"0", "1", "2"}, plan)


def test_midnight_filter_buffer_feedback_catalog_and_target_identity():
    plan = locked_plan()
    day = plan["dates"][0]
    t = midnight(day)
    def row(user, item, offset):
        return dict(user_id=user, video_id=item, event_time=t+offset, duration=10, watch_time="5",
                    liked="True", shared="True", known_fields='{"liked":true,"shared":true}')
    rows = [row("a","1",-80000),row("a","2",-21601),row("b","1",-70000),
            row("b","3",-21600),row("a","4",-1),row("a","3",0),row("a","3",300),
            row("a","4",1),row("a","cold",3),row("b","2",4),row("a","x",86399), row("a","2",86400)]
    p = make_protocol(pd.DataFrame(rows[::-1]), day, "a"*64, plan)
    assert p.catalog == ("1","2","3","4") and p.seen["a"] == {"1","2","4"}
    assert p.warm_users == {"a"} and len(p.test) == 6
    assert p.target_times["test"] == {"a":{"3":t}}
    assert p.protocol["split"]["buffered_rows"] == 2
    masks, _ = train_inputs(p)
    assert masks["multi"].tolist() == [True, True, True, False, False]
    rows[5]["watch_time"] = "0"
    rows[5]["liked"] = "False"
    changed = make_protocol(pd.DataFrame(rows), day, "a"*64, plan)
    assert changed.target_times["test"] == {"a":{"3":t+300}}
    assert p.fingerprint != changed.fingerprint
    assert p.train.equals(changed.train)


def test_stratified_mean_weights_dates_equally_and_rejects_degenerate_data():
    spec = locked_plan()["interval"]
    a, b = [0,2]*15, [2,4]*75
    result = distribution([a,b], spec)
    assert result["delta"] == 2 and result["interval"][0] < 2 < result["interval"][1]
    assert result == distribution([a,b], spec)
    assert distribution([a,[1]*90], spec)["interval"] is None
    assert distribution([a,b[:29]], spec)["interval"] is None
    with pytest.raises(ValueError):
        distribution([[nan]], spec)


def test_users_are_paired_before_seed_averaging():
    plan = locked_plan()
    def row(x):
        return dict(ndcg=x, recall=x, hit_count=x, ranking=["a"])
    users = list(range(30))
    base = {u:row(0) for u in users}
    trials = {s:{u:row(int(u % 3 == i)) for u in users} for i,s in enumerate(plan["seeds"])}
    stats, vectors = compare_rows(users, base, trials, plan)
    assert vectors["ndcg"] == [1/3]*30
    assert stats["ndcg"]["interval"] is None
    trials[7][77] = row(1)
    with pytest.raises(ValueError, match="配对"):
        compare_rows(users, base, trials, plan)


def test_timing_verifies_warmup_order_digests_and_excludes_warmup():
    plan = locked_plan()
    hashes = {n:n for n in plan["models"]}
    def batch(order, scale=1):
        return [dict(model=m, fit_ns=1000000*scale, rank_ns=4000000*scale, ranking_sha256=m) for m in order]
    timing = dict(warmup=batch(plan["models"], 99), rounds=[batch(o) for o in orders(plan)])
    assert summarize_timing(timing, plan, hashes, 4)["multi"]["amortized_ms"] == 1
    for key in ("fit_ns","ranking_sha256"):
        bad = deepcopy(timing)
        bad["warmup"][0][key] = 0
        with pytest.raises(ValueError):
            summarize_timing(bad, plan, hashes, 4)
    timing["rounds"][0].reverse()
    with pytest.raises(ValueError):
        summarize_timing(timing, plan, hashes, 4)


def test_decision_inclusive_caps_strict_direction_missing_or_small_windows():
    plan = locked_plan()
    ndcg = dict(seeds=[dict(seed=s, delta=.001) for s in plan["seeds"]], interval=[0,.002])
    costs = dict(fit=dict(median_ms=6000), rank=dict(median_ms=1000), amortized_ms=1.2)
    windows = [dict(date=d, users=300, metrics=dict(ndcg=deepcopy(ndcg)),
                    timing=dict(summary=dict(multi=deepcopy(costs)))) for d in plan["dates"]]
    pooled = dict(ndcg=dict(interval=[.001,.003]))
    assert decide(windows, pooled, plan)["review"]
    assert not decide(windows, {"ndcg":{"interval":[.00099999,.003]}}, plan)["review"]
    windows[0]["timing"]["summary"]["multi"]["amortized_ms"] += 1e-10
    assert decide(windows, pooled, plan)["within_budget"] == 8
    assert not decide(windows, pooled, plan)["review"]
    windows[1]["metrics"]["ndcg"]["seeds"][1]["delta"] = 0
    assert not decide(windows, pooled, plan)["consistent"]
    windows[2]["users"] = 299
    assert not decide(windows, pooled, plan)["adequate"]
    with pytest.raises(ValueError):
        decide(windows[:-1], pooled, plan)
