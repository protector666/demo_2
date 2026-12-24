from collections import Counter
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from research import quota_index as qi, retrieval_data as rd
from research.quota_analysis import regressions, timing, trace
from research.retrieval_analysis import verdict


def test_compressed_order_matches_all_neighbors_after_seen_and_channel_collisions():
    heat = list(map(str,range(61)))
    rows = pd.DataFrame([(u,str(v),1) for u in range(2,61) for v in [0,1,1,u]],
                        columns=["user_id","video_id","week"])
    index = qi.PairIndex(rows,8,{"0","1"},heat)
    scratch = np.zeros(len(heat),dtype=np.int64)
    assert index.related(["0","1"],4,scratch)==heat[:4]
    assert not scratch.any() and not index.related(["2"],4,scratch)
    assert not qi.PairIndex(rows.iloc[:0],8,{"0"},heat).related(["0"],4,scratch)
    users = SimpleNamespace(users=["u"])
    seeds, seen = {"u":["0","1"]},{"u":set(heat[:30])}
    authors = {v:int(v)%4 for v in heat}
    by_author = rd.author_index(heat,authors)
    plan = qi.locked_plan()
    plan["depth"] = 15
    for k in ("balanced","early","light","more"):
        a,b = Counter(),Counter()
        full = rd.retrieve(users.users,seen,heat,authors,plan,k,seeds,by_author,
                           rd.pair_index(rows,8,{"0","1"}),a)
        assert qi.retrieve(users,seen,authors,plan,k,seeds,by_author,index,b)==full
        assert a==b and b["P"]>0 and sum(b.values())==15


def test_fallback_counts_real_sources():
    fills = Counter()
    assert rd.interleave("abcdefg","ab","abc",{"a"},"PAP",5,fills)==list("bcdef")
    assert fills=={"P":1,"H":4}
    with pytest.raises(ValueError):
        rd.interleave("a","","",{"a"},"P",1,Counter())


def test_removals_are_disjoint_and_deep_rescue_is_a_delivery():
    a,b,c = sorted("abc",key=lambda u:rd.fd.key(21063,u))
    pools = {u:[u+str(i) for i in range(200)] for u in (a,b,c)}
    pools[b][0] = pools[a][0]
    authors = {v:v for row in pools.values() for v in row}
    authors[pools[c][1]] = pools[c][0]
    lists = {a:pools[a][:9]+[pools[a][199]],b:pools[b][1:11],c:[pools[c][0]]+pools[c][2:11]}
    goals = {a:[pools[a][i] for i in (0,9,49,50,99,100,199)],b:pools[b][:1],c:pools[c][1:2]}
    r = trace(pools,lists,goals,{pools[a][49]},authors,qi.locked_plan())
    assert r["removed"]==dict(rotation=1,cap=1,author=1)
    assert [v["retrieved"] for v in r["bands"].values()]==[4,0,2,2]
    assert r["bands"]["101-200"]["hits"]==1


def test_costs_and_decision_require_equivalence_budget_and_gain():
    r = rd.fd.weekly_routes.quota_report()
    plan = qi.locked_plan()
    windows = r["windows"]
    assert timing(windows,plan,r["sample"]["warm"])==r["costs"]
    pair = r["pooled"]["comparisons"][0]
    assert verdict(pair,r["gates"],plan["minimum_gain"])==r["decision"]
    assert not verdict(pair,r["gates"],pair["ndcg"]["interval"][0])["supported"]
    for run in windows[0]["runs"]:
        run["hashes"]["legacy"] = "changed"
    with pytest.raises(ValueError):
        timing(windows,plan,r["sample"]["warm"])


def test_regressions_use_one_vote_per_person():
    def row(x,y):
        return {"author":dict(ndcg=.5,recall200=.5),"balanced":dict(ndcg=x,recall200=y)}
    records = [{"a":row(.1,.8),"b":row(.2,.2)},{"a":row(.6,.4),"b":row(.8,.2)}]
    assert regressions(records,qi.locked_plan())==dict(recall_up=1,recall_down=0,recall_same=0)
