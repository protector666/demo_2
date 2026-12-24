from copy import deepcopy

import pytest

from research.measure_rerank import locked_plan, promoted_index, rd, rerank
from research.rerank_analysis import attach, decision, paired_hits, promotions, timing


def test_prefer_anchor_author_only_within_band_and_skip_local():
    row = list(range(200))
    authors = {v:v for v in row}
    authors.update({9:1,49:1,50:1})
    assert promoted_index(row,set(),authors,[1])==49
    assert promoted_index(row,{49},authors,[1])==10
    assert promoted_index(row,set(row[10:50]),authors,[1]) is None
    local = set(row[10:49])
    assert rerank({"u":row},local,authors,{"u":[1]})["u"]==row[:2]+[49]+row[2:49]+row[50:]
    assert row==list(range(200))


def test_moves_do_not_double_count_already_delivered_or_out_of_scope():
    row = list(range(200))
    authors = {v:v for v in row}
    base = dict(pools={"u":row},lists={"u":row[:9]+[10]})
    seeds = {"u":[1]}
    moved = rerank(base["pools"],set(),authors,seeds)
    trial = dict(pools=moved,lists={"u":moved["u"][:10]})
    counts = promotions(base,trial,{"u":[9,10,49,50]},set(),authors,seeds)
    assert counts==dict(moved=1,available=2,selected=1,delivered=1,already=1)
    moved["u"][3] = 201
    with pytest.raises(ValueError):
        promotions(base,trial,{},set(),authors,seeds)


def test_overlap_and_displacement_match_within_people_only():
    result = paired_hits({"a":{1,2},"b":{3}},{"a":{1,3},"b":{4}},{1,3})
    assert result==dict(local=dict(kept=1,gained=1,lost=1),new=dict(kept=0,gained=1,lost=1))


def test_multiwindow_regression_is_one_user_even_if_hit_count_recovers():
    scope = dict(comparisons=[dict(left="a",right="b",ndcg={"lost":1})])
    record = {"u":{"a":dict(ndcg=.6),"b":dict(ndcg=.5)}}
    attach(scope,[record,record],[{"u":{"a":1,"b":0}},{"u":{"a":1,"b":2}}])
    assert scope["comparisons"][0]["regressions"]==dict(same=1,more=0,fewer=0)


def test_costs_charge_parent_path_and_reject_drift():
    report = rd.fd.weekly_routes.rerank_report()
    plan = locked_plan()
    warm = report["sample"]["warm"]
    windows = report["windows"]
    assert timing(windows,plan,warm)==report["costs"]
    for w in windows:
        for run in w["runs"]:
            run["ns"] = dict.fromkeys(run["ns"],1000000)
            run["ns"]["retrieve_early"] = 3000000
    costs = timing(windows,plan,warm)
    assert [costs[k]["median_ms"] for k in plan["policies"]]==[27,33,27,30,36]
    windows[1]["runs"][1]["hashes"]["joint"] = "changed"
    with pytest.raises(ValueError):
        timing(windows,plan,warm)


def test_window_floor_independent_of_pooled_gate():
    r = deepcopy(rd.fd.weekly_routes.rerank_report())
    args = (r["pooled"],r["windows"],r["gates"],.001)
    assert decision(*args)==r["decision"]
    for ci in (None,[-.001,.01]):
        r["windows"][0]["comparisons"][0]["ndcg"]["interval"] = ci
        assert decision(*args)["supported"] and not decision(*args)["stable"]
    r["gates"]["early"]["eligible"] = False
    assert not decision(*args)["supported"]
