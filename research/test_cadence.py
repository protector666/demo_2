"""Checks for the same serving constraints and correct user and timing units."""
from types import SimpleNamespace

import pandas as pd
import pytest

from research.cadence_data import checkpoint, locked_plan, prepare, serve
from research.cadence_analysis import check_rankings, pool
from research.cadence_timing import evaluation, order, summarize
from research.video_competition import decompose
from research.cadence_concentration import concentration


def test_concentration_uses_delivered_positions_and_rejects_changed_lists():
    lists = {"a":["x","y"],"b":["y","z"]}
    expected = evaluation.digest(lists)
    assert concentration(lists, expected, 2, 2) == (3, .75)
    lists["a"] = ["z","y"]
    with pytest.raises(ValueError, match="指纹"):
        concentration(lists, expected, 2, 2)


def test_entry_displacement_and_retained_position_reconcile():
    before = {"u":list("abcd"), "v":list("abcd")}
    after = {"u":list("xaby"), "v":list("axbc")}
    targets = {"u":list("xac"),"v":["a"]}
    result = decompose(before,after,targets,set("abcd"),4)
    assert (result["added"],result["displaced"],result["retained"],result["lowered"]) == (1,1,2,1)
    assert result["net"] == 0 and result["users_both"] == 1 and result["discount"] > 0
    assert result["delta"] == pytest.approx(result["gain"] - result["loss"] - result["discount"])
    after["v"] = list("cxab")
    with pytest.raises(ValueError, match="顺序"):
        decompose(before,after,targets,set("abcd"),4)


def test_due_dates_never_look_forward_and_keep_identical_checkpoints():
    plan = locked_plan()
    for k, expected in dict(two=[14,16,18,20,22],four=[12,16,16,20,20],
                            eight=[12,12,12,20,20],frozen=[12]*5,recent=[None]*5).items():
        assert [checkpoint(plan,k,w[0]-1) for w in plan["windows"]] == expected


def test_fallback_and_hot_rank_only_use_available_items_and_recent_support():
    plan = locked_plan()
    old = tuple("abcdefghij")
    data = [(v,"t",0,4,False) for v in old] + [("a","v",12,9,False),("x","t",13,7,False),
            ("y","t",14,6,False),("x","u",13,8,False),("z","t",14,7,False),("j","t",14,5,False)]
    frame = pd.DataFrame(data, columns=["video_id","user_id","week","timespent","like"])
    prepared = prepare(frame,14,old)
    history = SimpleNamespace(users=["u"],catalog=old)
    row = serve(history,None,prepared,plan)["u"]
    assert row[0] == "j" and row[3] == "y" and row[8] == "z" and "x" not in row
    with pytest.raises(ValueError, match="未来"):
        prepare(frame,13,old)
    def validate(items):
        tables = {str(s):{k:{"u":items} for k in plan["policies"]} for s in plan["seeds"]}
        hashes = {s:{k:evaluation.digest(rows) for k,rows in arms.items()} for s,arms in tables.items()}
        check_rankings(history,prepared,tables,dict(weeks=[15,16],rankings=hashes),plan)
    validate(row)
    row[3],row[8] = row[8],row[3]
    with pytest.raises(ValueError,match="补位"):
        validate(row)


def test_equal_user_weight_not_person_window_weight():
    plan = locked_plan()
    def record(users):
        scores = {k:{u:[float(k=="four" and u=="a")]*3 for u in users} for k in plan["policies"]}
        return scores,scores
    result = pool([record("ab"),record("a")],plan)
    assert result["users"] == 2 and result["arms"]["four"]["ndcg"] == .5
    assert result["comparisons"][0]["delta"] == .5 and result["comparisons"][0]["interval"] is None


def test_costs_count_only_due_refits_and_sum_by_pass_before_median():
    plan = locked_plan()
    windows = []
    for i, span in enumerate(plan["windows"]):
        end = span[0]-1
        runs = []
        for r in range(4):
            extra = 100 if r==0 or (r==1 and i==0) or (r==2 and i==1) else 0
            runs.append(dict(order=order(plan,end,r),preparation_ns=10,refit_ns=50,rankings={"a":"ok"},
                             rank_ns={k:10+extra for k in plan["policies"]}))
        windows.append(dict(weeks=span,runs=runs,rankings={"42":{"a":"ok"}}))
    result = summarize(windows,plan)
    for k,n in dict(two=5,four=2,eight=1,frozen=0,recent=0).items():
        assert result[k]["median_ms"] == pytest.approx((200+50*n)/1e6)
    windows[-1]["runs"][0]["rankings"]["a"] = "bad"
    with pytest.raises(ValueError,match="榜单"):
        summarize(windows,plan)
