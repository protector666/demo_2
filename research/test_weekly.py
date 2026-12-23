"""Week boundaries, causal eligibility and within-person pairing in the frozen study."""
from types import SimpleNamespace

import pandas as pd
import pytest

from research.weekly_data import allocate, freeze_history, locked_plan, read_weeks, targets_for
from research.weekly_analysis import analyze, check_lists, estimate, panel
from research.replay_sparse import hit_counts
from app import evaluation


def test_prefix_sampling_is_deterministic_and_excludes_existing_users(tmp_path):
    sample = dict(users=2, seed=18051)
    users = ["17","07","7","a","b"]
    group = allocate(users, {"a","b"}, sample)
    assert group == allocate(reversed(users), {"a","b"}, sample)
    assert len(group) == 2 and group <= {"17","07","7"}
    with pytest.raises(ValueError, match="不足"):
        allocate(["17","a"], {"a"}, sample)
    with pytest.raises(ValueError, match="官方训练周"):
        read_weeks(tmp_path, [20,25])


def frame(rows):
    return pd.DataFrame(rows, columns=["user_id","video_id","week","timespent","like","share","bookmark"])


def test_feedback_eligibility_time_and_exclusion_order():
    plan = locked_plan()
    train = frame([("a","1",0,4,False,False,None),("a","2",12,3,True,False,False),
                   ("b","3",12,3,None,True,False),("b","4",11,3,False,False,True)]
                  + [("b",str(i),12,3,None,None,None) for i in range(5,13)])
    prefix = freeze_history(train, plan)
    assert prefix.users == ["a"] and prefix.mask.sum() == 4
    test = frame([(u,v,13,4,False,None,None) for u,v in
                  [("b","new"),("a","new"),("a","1"),("a","3"),("a","3")]])
    targets, flow = targets_for(prefix, test, [13,16])
    assert targets == {"a":["3"]}
    assert flow == dict(rows=5,positive=5,cold_user=1,cold_item=1,seen=1,duplicate=1,targets=1)
    with pytest.raises(ValueError, match="越界"):
        freeze_history(test, plan)
    with pytest.raises(ValueError, match="错配"):
        targets_for(prefix, test, [17,20])


def test_gap_change_pairs_users_not_window_averages():
    plan = locked_plan()
    def record(delta):
        return dict(delta=delta,base=0,trial=delta,seeds=[delta]*3,recall=0,targets=1,neither=False)
    early = {"a":record(.125),"b":record(.25),"only":record(1)}
    later = {"b":record(.5),"a":record(.375)}
    records = [early,later,later]
    p = SimpleNamespace(positives={"a":"aa","b":"b"*10})
    result = analyze(p, records, plan)
    assert result["panel"]["change"] == {"delta":.25,"interval":None}
    assert result["eligible"][0]["users"] == 3 and result["panel"]["users"] == 2
    assert [b["users"] for b in result["bands"]] == [1,1,0]
    assert result["bands"][2]["windows"][0]["delta"] is None
    with pytest.raises(ValueError,match="配对"):
        panel(records,["a","only"],plan)
    assert estimate([0]*50,plan)["interval"] is None
    assert estimate([0,1]*15,plan)["interval"] is not None


def test_invalid_frozen_lists_never_score():
    plan = locked_plan()
    p = SimpleNamespace(users=["a"],catalog=list("abcd"),seen={"a":{"a","b"}})
    lists = {k:{"a":["c","d"]} for k in ("popularity","7","42","2026")}
    receipt = dict(rankings={k:evaluation.digest(v) for k,v in lists.items()})
    check_lists(p,lists,receipt,plan)
    lists["7"]["a"][0] = "a"
    with pytest.raises(ValueError,match="指纹"):
        check_lists(p,lists,receipt,plan)
    receipt["rankings"]["7"] = evaluation.digest(lists["7"])
    with pytest.raises(ValueError,match="过滤"):
        check_lists(p,lists,receipt,plan)


def test_misses_are_distinct_from_ties_with_hits():
    def model(flags):
        return {u:{"hit_count":x} for u,x in enumerate(flags)}
    result = hit_counts(range(4), model([0,1,0,1]), {7:model([0,1,0,0]),42:model([0,1,1,0])}, [0,0,.1,-.2])
    assert result == dict(neither=1,baseline_only=1,trial_only=1,both=1,tied_with_hit=1,changed=2)
