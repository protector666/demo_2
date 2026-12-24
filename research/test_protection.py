from types import SimpleNamespace

import numpy as np
import pytest

from research.protection import locked_plan, promote, proposal, supported, trace
from research.protection_analysis import new_evidence, protection, scope_summary
from research.protection_probe import strict_pool
from research.measure_rerank import rd
from research.rerank_analysis import timing


def index():
    return SimpleNamespace(rank={i:i for i in range(51)},items=np.array([10,49,10]),
                           offset=np.array([0,2,3,3]))


def test_interest_counts_distinct_anchors_not_popularity():
    assert not supported(10,[0,0],index(),2)
    assert supported(10,[0,1],index(),2)
    assert not supported(11,[0,1],index(),1)
    assert not supported(49,[0,1],index(),2)
    row = list(range(51))
    authors = {i:i for i in row}
    assert proposal(row,set(),authors,[0,1],index(),2)==(10,"co")
    authors[49] = 1
    assert proposal(row,set(),authors,[1],index(),2)==(49,"author")
    assert proposal(row,set(row[:50]),authors,[1],index(),2)==(None,"absent")
    assert strict_pool(row,set(),authors,[1],index())==row
    assert strict_pool(row,set(),authors,[0,1],index())[8]==49


def test_position_arms_share_proposal_and_keep_prefix():
    plan = locked_plan()
    row = list(range(51))
    authors = {i:i for i in row}
    for key,dest in plan["positions"].items():
        args = ({"u":row},set(),authors)
        out = promote(*args,{"u":[0,1]},index(),plan,key)["u"]
        assert out[dest-1]==10 and out[:dest-1]==row[:dest-1]
        assert sorted(out)==row and row[10]==10
        weak = promote(*args,{"u":[0]},index(),plan,key)["u"]
        assert (weak==row)==(key!="fixed")


def test_trace_checks_fallback_and_tracks_indirect_changes():
    row = list(range(51))
    base = dict(pools={"u":row},lists={"u":row[:10]})
    trial = dict(pools={"u":row},lists={"u":row[:9]+[11]})
    args = ("ninth",base,trial,{},set(),{i:i for i in row},{"u":[0]},index(),locked_plan())
    counts = trace(*args)
    assert counts["moved"]==0 and counts["weak"]==counts["indirect"]==1
    trial["pools"] = {"u":row[::-1]}
    with pytest.raises(ValueError):
        trace(*args)


def test_gross_loss_does_not_credit_replacements_or_round_up():
    assert protection(dict(kept=99,lost=1,gained=0),1)["passed"]
    assert not protection(dict(kept=98,lost=1,gained=20),1)["passed"]
    assert protection(dict(kept=0,lost=0,gained=2),1)["passed"] is None
    w = dict(losses=dict(pairs=[dict(local=dict(kept=90,gained=11,lost=10),
                                     new=dict(kept=0,gained=3,lost=0))]))
    s = scope_summary([w],0,locked_plan())
    assert s["total"]==4 and not s["loss"]["passed"]


def test_evidence_counts_people_after_cancellation_and_includes_ties():
    plan = locked_plan()
    rows = [{"k":{i:int(i<10) for i in range(40)}}]
    assert new_evidence(rows,"k",plan)["interval"]
    rows.append({"k":{0:-1,1:1}})
    assert new_evidence(rows,"k",plan)==dict(changed=9,users=40,net=10,delta=.25,interval=None)


def test_report_paths_and_independent_windows():
    r = rd.fd.weekly_routes.protection_report()
    assert timing(r["windows"],locked_plan(),r["sample"]["warm"])==r["costs"]
    for w in [r["pooled"],*r["windows"]]:
        for p in w["comparisons"]:
            assert p["recall200"]["delta"]==0
            assert p["balance"]["total"]==p["balance"]["local"]["net"]+p["balance"]["new"]["net"]
    assert not r["decision"]["supported"] and r["decision"]["primary"]=="ninth"
