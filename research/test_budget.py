from collections import Counter
from types import SimpleNamespace

import pytest

from research import measure_budget as mb
from research.miss_attribution import classify, summarize
from research.run_budget import decision, timing


def test_losses_partition_goals_without_charging_lower_ranks_to_allocation():
    result = classify("abcdefg",set("bcdefg"),"cdef","efg","defg","eg",2)
    assert result == dict(outside=1,retrieval=1,fusion=1,rank=1,displaced=1,hit=2,rescued=1)
    rows = dict(one=result,two={"outside":1,"fusion":1})
    grouped = summarize({k:Counter(v) for k,v in rows.items()},rows)
    assert grouped["users"] == 2 and grouped["events"] == 9
    assert grouped["deepest"]["hit"] == grouped["deepest"]["fusion"] == 1
    with pytest.raises(ValueError):
        classify("a",set("a"),"a","","a","b",1)


def test_frozen_retrieval_filters_new_seen_and_backfills():
    model = SimpleNamespace(seen={"u":{"old"}},rank=lambda u,k:list("abcd")[:k])
    assert mb.retrieve(model,"u",{"old","b"},2) == ["a","c"]
    with pytest.raises(ValueError):
        mb.retrieve(model,"u",{"old","b"},4)


def test_selective_serving_skips_short_history_but_allocates_together(monkeypatch):
    plan = dict(depth=2,offset=20,heat_weight=.6,minimum_history=10)
    first = SimpleNamespace(users=["u","v"],positives={"u":range(9),"v":range(10)})
    heat = {"u":["a","b"],"v":["a","b"]}
    called = []
    def rank(model,u,seen,k):
        called.append(u)
        return ["b","d"]
    monkeypatch.setattr(mb,"retrieve",rank)
    monkeypatch.setattr(mb.fd,"allocate",lambda pool,*args:pool)
    out,n = mb.serve("select_once",first,heat,object(),dict(u=set(),v=set()),{},plan)
    assert called == ["v"] and n == 1
    assert out["u"] == heat["u"] and out["v"][0] == "b"


def test_budget_charges_only_due_fits_and_rejects_forged_calls():
    report = mb.fd.weekly_routes.budget_report()
    plan,windows = report["plan"],report["windows"]
    calls = windows[0]["runs"][0]["calls"].copy()
    assert timing(windows,plan,calls) == report["costs"]
    for w in windows:
        for i,r in enumerate(w["runs"]):
            r["ns"] = dict.fromkeys(r["ns"],1000000 if i else 10**9)
    costs = timing(windows,plan,calls)
    assert [costs[k]["median_ms"] for k in plan["policies"]] == [9,10,10,12,12]
    windows[-1]["runs"][1]["calls"]["select_once"] += 1
    with pytest.raises(ValueError):
        timing(windows,plan,calls)


def test_primary_requires_strict_lower_bound_and_both_gates():
    gates = {k:dict(eligible=True) for k in "ab"}
    pair = dict(left="a",right="b",interval=[.0011,.003])
    assert decision(pair,gates,.001) == "supported"
    for ci in (None,[.001,.002],[-.01,.01]):
        assert decision(dict(pair,interval=ci),gates,.001) == "insufficient"
    gates["a"]["eligible"] = False
    assert decision(pair,gates,.001) == "ineligible"
