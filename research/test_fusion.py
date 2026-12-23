"""Checks on ranking, exposure denominators and the common budget decision."""
from collections import Counter
from copy import deepcopy
from itertools import combinations
from types import SimpleNamespace

import pandas as pd
import pytest

from research.fusion_analysis import exposure, groups, limits, timing, verdict
from research.fusion_data import allocate, fuse, heat_lists, locked_plan, weekly_routes


def test_heat_deduplicates_users_and_excludes_past_future_and_seen():
    frame = pd.DataFrame([
        (0,"a","x",7), (1,"a","y",6), (1,"a","y",6), (2,"b","x",3),
        (2,"a","z",5), (2,"b","z",5), (3,"b","x",5)
    ], columns=["week","user_id","video_id","timespent"])
    frame["like"] = False
    assert heat_lists(frame,2,{"a":{"z"},"b":set()},["z","y","x"],["a","b"],2) == {
        "a":["y","x"], "b":["z","y"]}
    assert fuse(["x","y"],["y","a"],.6,20,3) == ["y","x","a"]
    assert fuse(["x"],["a"],.5,20,1) == ["a"]


def test_caps_are_joint_and_never_relaxed():
    plan = dict(cap=.5, depth=10, top_k=2)
    rows = {u:list("abcdefghij") for u in "1234"}
    authors = {v:i//2 for i,v in enumerate("abcdefghij")}
    ranked = allocate(rows,authors,plan)
    assert ranked == allocate(dict(reversed(rows.items())),authors,plan)
    assert max(Counter(v for vs in ranked.values() for v in vs).values()) == 2
    seen = {u:set() for u in rows}
    result = exposure(ranked,rows,seen,authors,2,.5)
    assert result["author_ratio"] == 1
    overlap = sum(len(set(a)&set(b)) for a,b in combinations(ranked.values(),2))
    assert result["diversity"] == pytest.approx(1-overlap/12)
    assert result["coverage"] == result["distinct"]/10
    with pytest.raises(ValueError):
        allocate(rows,dict.fromkeys(authors,1),plan)
    with pytest.raises(ValueError):
        exposure(dict.fromkeys(rows,["a","c"]),rows,seen,authors,2,.5)
    seen["1"].add(ranked["1"][0])
    with pytest.raises(ValueError):
        exposure(ranked,rows,seen,authors,2)


def test_history_bands_and_equal_user_weight():
    plan = locked_plan()
    initial = SimpleNamespace(users=["a","b","c"], positives={"a":range(9),"b":range(10),"c":range(29)})
    def record(values):
        scores = {k:{u:[n]*3 for u,n in values.items()} for k in plan["policies"]}
        return scores,scores
    first,second,last = groups(initial,[record(dict(b=1,c=0)),record(dict(b=1))],plan)
    assert first["warm"] == 1 and first["users"] == last["users"] == 0
    assert second["users"] == 2 and second["arms"]["heat"]["ndcg"] == .5
    assert second["comparisons"][0]["interval"] is None
    assert second["comparisons"][0]["tied"] == 2
    assert second["comparisons"][0]["both_missed"] == 1


def test_timing_charges_whole_path_excludes_warmup_and_rejects_changed_output():
    report = weekly_routes.fusion_report()
    windows,plan = report["windows"], report["plan"]
    assert timing(windows,plan) == report["costs"]
    for w in windows:
        for i,r in enumerate(w["runs"]):
            r["ns"] = dict.fromkeys(r["ns"],1000000 if i else 1000000000)
    totals = timing(windows,plan)
    assert [totals[k]["median_ms"] for k in plan["policies"]] == [9,12,18,9,18]
    windows[0]["runs"][1]["rankings"]["heat"] = "bad"
    with pytest.raises(ValueError):
        timing(windows,plan)


def test_single_failed_seed_or_budget_blocks_the_primary_conclusion():
    report = weekly_routes.fusion_report()
    windows,costs,plan = report["windows"],report["costs"],report["plan"]
    p = report["pooled"]["comparisons"][0]
    assert verdict(p,report["gates"]) == "safe_blend"
    for ci in (None,[0,.1],[-.2,0]):
        assert verdict(dict(p,interval=ci),report["gates"]) == "uncertain"
    changed = deepcopy(windows)
    changed[-1]["exposure"]["7"]["safe_heat"]["coverage"] = .0049999
    assert verdict(p,limits(changed,costs,plan)) == "ineligible"
    costs["safe_blend"]["median_ms"] = plan["limits"]["budget_ms"]+.001
    assert verdict(p,limits(windows,costs,plan)) == "ineligible"
