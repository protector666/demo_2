"""Regression tests for a changing selection set, train boundaries and paired clocks."""
from types import SimpleNamespace

import pandas as pd
import pytest

from research.refresh_data import (future_targets, insert_fresh, locked_plan, prepare_additions,
                                   seen_before, serving_view, train_model, vk)
from research.refresh_analysis import analyze, compare
from research.refresh_timing import orders, summarize


def events(rows):
    return pd.DataFrame(rows, columns=["user_id", "video_id", "week", "timespent", "like"])


def test_cold_items_are_counted_and_seen_targets_removed_before_dedup():
    frame = events([("new","q",17,9,False), ("u","seen",17,6,False), ("u","future",18,4,False),
                    ("u","future",19,0,True), ("u","bad",20,3,False)])
    targets, flow = future_targets(frame, [17,20], ["u"], {"u":{"seen"}})
    assert targets == {"u":["future"]}
    assert flow == dict(rows=5,positive=4,cold_user=1,seen=1,duplicate=1,targets=1)
    with pytest.raises(ValueError,match="目标周"):
        future_targets(frame, [18,20], ["u"], {"u":set()})
    with pytest.raises(ValueError,match="训练周"):
        seen_before(frame, 16)


def test_additions_sort_by_recent_distinct_users_and_insert_without_repeats():
    frame = events([("u","a",13,8,False),("u","a",14,8,False),("v","b",16,0,True),
                    ("u","b",15,4,False),("v","x",12,4,False),("q","old",15,4,False)])
    fresh = prepare_additions(frame, ["old"], 16)
    assert fresh == ["b","a","x"]
    old = list("0123456789")
    assert insert_fresh(old, fresh, {"b"}, [4,9],10) == list("012a3456x7")
    assert insert_fresh(old, fresh, set(fresh), [4,9],10) == old
    assert old == list("0123456789")


def test_rolling_fit_scores_identically_when_catalog_is_only_filtered():
    plan = locked_plan()
    frame = events([(str(i//2),str(i),12,6,False) for i in range(12)])
    frame["share"],frame["bookmark"] = False,False
    initial = vk.freeze_history(frame, plan)
    model = train_model(initial, 7, plan)
    catalog = tuple(v for v in model.catalog if v != "7")
    seen = {**model.seen, "0":{"0","1","5","new"}}
    original = model.rank("0",10)
    view = serving_view(model, catalog, seen)
    assert view.rank("0",10) == [v for v in original if v not in {"7","5"}]
    assert model.rank("0",10) == original


def test_end_to_end_denominator_keeps_people_with_zero_candidates():
    plan = locked_plan()
    users = ["a","b","c"]
    items = list("0123456789x")
    initial = SimpleNamespace(users=users,catalog=items)
    current = items + ["y"]
    seen = {u:set() for u in users}
    targets = {"a":["y"],"b":["0","outside"],"c":["x"]}
    lists = {str(s):{arm:{u:items[:10] for u in users} for arm in plan["arms"]} for s in plan["seeds"]}
    for arms in lists.values():
        arms["both"]["a"] = ["y"]+items[:9]
    out = analyze(initial,current,seen,targets,lists,plan)
    a,b = (out["arms"][key] for key in ("fixed","both"))
    assert (a["targets"],a["reachable"],a["no_candidate_users"]) == (4,2,1)
    assert b["users"] == 3 and b["reachable"] == 3
    assert a["recall"] == pytest.approx(1/6) and b["recall"] == pytest.approx(.5)
    assert a["conditional_ndcg"] == .5
    assert b["seeds"]["42"]["missed"] == b["seeds"]["42"]["missed_users"] == 1
    assert out["comparisons"][0]["delta"] == pytest.approx(1/3)
    assert out["comparisons"][0]["interval"] is None
    lists["7"]["fixed"]["c"] = ["y"]+items[:9]
    with pytest.raises(ValueError,match="榜单"):
        analyze(initial,current,seen,targets,lists,plan)


def test_user_is_the_resampling_unit_even_if_seed_directions_disagree():
    plan = locked_plan()
    base = {str(s):[.5]*30 for s in plan["seeds"]}
    other = dict(base)
    other.update({"7":[1.]*30, "42":[0.]*30, "2026":[.5]*15+[1.]*15})
    out = compare(base,other,plan)
    assert out["gained"] == out["tied"] == 15
    assert out["interval"][0] > 0 and out["delta"] == pytest.approx(1/12)


def test_clocks_exclude_warmup_and_check_order_bytes_and_per_path_charges():
    plan = locked_plan()
    hashes = {k:k for k in plan["arms"]}
    runs = []
    for i, order in enumerate(orders(plan)):
        ns = dict.fromkeys(order,1000000)
        ns.update(seen=1000000,additions=2000000,prepare=3000000,fit=99000000 if not i else 4000000)
        runs.append(dict(order=order,ns=ns,rankings=hashes.copy()))
    result = summarize(runs,plan,hashes,20)
    assert [result[k]["median_ms"] for k in plan["arms"]] == [2,4,9,9]
    assert result["model"]["per_user_ms"] == .45
    runs[1]["order"].reverse()
    with pytest.raises(ValueError,match="顺序"):
        summarize(runs,plan,hashes,20)
    runs[1]["order"].reverse()
    runs[0]["rankings"]["model"] = "tampered"
    with pytest.raises(ValueError,match="榜单"):
        summarize(runs,plan,hashes,20)
    with pytest.raises(ValueError,match="轮次"):
        summarize(runs[:-1],plan,hashes,20)
