from collections import Counter
from itertools import combinations

import pandas as pd
import pytest

from research import retrieval_data as rd
from research.retrieval_analysis import partition, summarize, timing, verdict


def test_history_anchors_and_distinct_co_user_counts():
    rows = pd.DataFrame([(2,"x","10"),(1,"x","2"),(2,"x","2"),(0,"x","8"),
                         (2,"y","10"),(2,"y","2"),(2,"z","9")],
                        columns=["week","user_id","video_id"])
    assert rd.latest(rows,2).video_id.tolist() == ["10","2","10","2","9"]
    index = rd.pair_index(rows,2,{"10","2","9"})
    assert index == {"10":{"2":2},"2":{"10":2}}
    assert rd.pair_index(rows,2,{"2"}) == {"2":{"10":2}}
    assert not rd.pair_index(rows.iloc[:0],2,{"2"})
    assert rd.popularity(rows,["10","2","9","3"]) == ["10","2","9","3"]


def test_packed_pairs_match_set_intersections_with_large_ids():
    users = [["0","4294967295","2"],["4294967295","2","2"],["1","3","0","2"]]
    frame = pd.DataFrame([(u,v,2) for u,vs in enumerate(users) for v in vs],
                         columns=["user_id","video_id","week"])
    expected = Counter(pair for vs in users for pair in combinations(sorted(set(vs)),2))
    index = rd.pair_index(frame,8,set(frame.video_id))
    assert sum(map(len,index.values())) == len(expected)*2
    for (a,b),n in expected.items():
        assert index[a][b] == index[b][a] == n


def test_seen_and_duplicate_channels_fall_back_to_heat():
    assert rd.interleave("abcdefghi","axe","xec",{"a","x"},"HAHPH",7)==list("becdfgh")
    with pytest.raises(ValueError):
        rd.interleave("aaa","","",set(),"H",2)
    assert partition(set("abc"),{"a"},{"a","b"}) == dict(local=1,expanded=1,unseen=1)


def test_two_windows_one_person_has_equal_weight_to_one_window_person():
    plan = rd.locked_plan()
    def row(v):
        return {k:dict(reach=1,recall200=v,ndcg=v,recall=v) for k in plan["policies"]}
    result = summarize([{"u":row(1),"v":row(0)},{"u":row(1)}],plan)
    assert result["users"] == 2 and result["arms"]["wide"]["ndcg"] == .5
    assert result["comparisons"][0]["recall200"]["interval"] is None


def test_cost_path_includes_both_indices_and_rejects_drift():
    r = rd.fd.weekly_routes.retrieval_report()
    windows,plan = r["windows"],r["plan"]
    assert timing(windows,plan)==r["costs"]
    for w in windows:
        for i,run in enumerate(w["runs"]):
            run["ns"] = dict.fromkeys(run["ns"],1000000 if i else 10**9)
    costs = timing(windows,plan)
    assert [costs[k]["median_ms"] for k in plan["policies"]] == [12,21,18,24,24,27]
    windows[1]["runs"][1]["hashes"]["mixed"] = "bad"
    with pytest.raises(ValueError):
        timing(windows,plan)


def test_decision_separates_candidate_recall_and_delivered_quality():
    pair = dict(left="wide",right="mixed",recall200=dict(interval=[.01,.04]),ndcg=dict(interval=[.002,.004]))
    gates = {k:dict(eligible=True) for k in ("wide","mixed")}
    assert verdict(pair,gates,.001)["supported"]
    assert not verdict(pair,gates,.002)["supported"]
    gates["wide"]["eligible"] = False
    assert verdict(pair,gates,.001)==dict(retrieval_gain=True,both_eligible=False,supported=False)
    pair["recall200"]["interval"] = None
    assert not verdict(pair,gates,.001)["retrieval_gain"]
