"""Guard the independent study against leakage, denominator drift and stale results."""
from collections import Counter
from datetime import datetime
import json
import math

import pandas as pd
import pytest

from app import exploration as lab, exploration_metrics as measures, pipeline, storage
from app.ingestion import import_frame


START = int(datetime(2022, 9, 21, tzinfo=lab.ZONE).timestamp())
CUT = START - 21600


def event(user, video, when, watch=5, liked=False, known=True, category="A"):
    return dict(dataset_id="shortvideo", event_time=when, user_id=user, video_id=video, duration=30,
                watch_time=watch, liked=liked, known_fields=json.dumps({"liked": known}), category=category)


def window():
    rows = [event(f"u{i}", f"v{i}", CUT - 200 + i) for i in range(30)]
    rows += [event("warm", "v0", CUT-70), event("warm", "v1", CUT-69), event("zero", "v2", CUT-3),
             event("warm", "fresh", CUT), event("buffer", "fresh", START-1),
             event("new", "fresh", START), event("new", "fresh", START+1), event("warm", "fresh", START+2),
             event("warm", "v6", START+3), event("zero", "v4", START+4, 1, True),
             event("u4", "v0", START+4), event("u4", "future", START+4),
             event("new", "v1", START+5, 2, True, False), event("new", "later", START+lab.DAY)]
    return lab.prepare(pd.DataFrame(rows))


def test_half_open_cutoffs_exclusion_order_and_distinct_history():
    df = window()
    w = lab.run_window(df, START)
    assert w["flow"] == {"positive":7, "seen":1, "unavailable":1, "duplicate":1, "eligible":4}
    assert w["users"] == 4 and w["buffer_rows"] == 2 and w["test_rows"] == 8
    assert w["catalog"] == {"head":30, "tail":0, "fresh":1}  # boundary ties stay together
    assert all(g["users"] == 1 for g in w["cells"][0]["groups"].values())
    assert w["cells"][0]["models"]["balanced"]["bands"]["fresh"]["hits"] == 1
    assert w["cells"][0]["models"]["balanced"]["bands"]["tail"]["recall"] is None
    assert w["cells"][0]["groups"]["warm"]["models"]["wide"]["paired"]["ndcg"]["ci95"] is None


def test_buffer_feedback_unverified_attributes_and_future_exposures_cannot_change_rankings():
    before = window()
    after = before.copy()
    after.loc[after.event_time.between(CUT, START-1), "watch_time"] = 0
    after.loc[after.event_time < START, "liked"] = True
    after["category"] = "different"
    after["author_fans_count"] = 123456
    after.loc[after.event_time >= START + lab.DAY, "video_id"] = "another"
    a, b = (lab.run_window(df, START) for df in (before, after))
    assert a["catalog_sha256"] == b["catalog_sha256"] and a["targets_sha256"] == b["targets_sha256"]
    for left, right in zip(a["cells"], b["cells"], strict=True):
        for model in lab.POLICIES:
            assert left["models"][model]["ranking_sha256"] == right["models"][model]["ranking_sha256"]


def test_full_sample_fixed_baseline_and_seeded_exploration_have_a_common_target_panel():
    w = lab.run_window(window(), START)
    full = [cell for cell in w["cells"] if cell["budget"] == 100]
    assert len(w["cells"]) == 9
    for key in ("popular", "recent"):
        assert len({c["models"][key]["ranking_sha256"] for c in full}) == 1
    assert len({c["sample_sha256"] for c in full}) == 1
    for cell in w["cells"]:
        assert sum(group["targets"] for group in cell["groups"].values()) == w["flow"]["eligible"]
        for m in cell["models"].values():
            assert m["users"] == w["users"] and m["targets"] == 4
            assert sum(b["slots"] for b in m["bands"].values()) == 40
            assert sum(b["hits"] for b in m["bands"].values()) == m["hits"]


def test_unseen_draw_respects_history_and_does_not_fill_with_duplicates():
    pool = [str(i) for i in range(50)]
    sample = lab.draw(pool, set(pool[:-2]), 4, "seed")
    assert sorted(sample) == pool[-2:]
    assert lab.draw(pool, set(), 0, "x") == []
    assert lab.draw(pool, set(), 4, "x") == lab.draw(pool, set(), 4, "x")
    assert lab.draw(pool, set(), 4, "x") != lab.draw(pool, set(), 4, "y")


def test_macro_rates_pooled_targets_and_missing_categories():
    bands = {"a":"head","b":"tail","c":"fresh"}
    args = ({"u":{"a","c"},"v":{"c"}}, bands, Counter(a=5,b=1), {"a":"A","b":"B"}, {"v":{"a"}}, 2)
    values, array = measures.evaluate(["u","v"], {"u":["a","b"],"v":["b","c"]}, *args)
    assert values["head_gap"] == pytest.approx(1/4 - 1/3)
    assert values["coverage"] == 1 and values["recall"] == .75
    assert values["ndcg"] == pytest.approx((1 / (1+1/math.log2(3)) + 1/math.log2(3)) / 2)
    assert values["diversity"] == 1 and values["diversity_users"] == 1
    assert values["bands"]["fresh"]["recall"] == .5
    assert measures.paired(array,array)["ndcg"]["ci95"] == [0,0]
    assert measures.paired(array,array)["diversity"]["ci95"] is None
    for row in [["a"], ["c","c"], ["b","a"], ["d","c"]]:
        with pytest.raises(ValueError):
            measures.evaluate(["v"], {"v":row}, *args)


def test_no_eligible_target_has_no_synthetic_zero():
    df = window()
    result = lab.run_window(df[df.event_time < START], START)
    for row in result["cells"][0]["models"].values():
        assert row["coverage"] is row["recall"] is row["ndcg"] is None
    json.dumps(result, allow_nan=False)


def test_version_bound_endpoint_validates_snapshot_before_cache_hit(client, sample, monkeypatch):
    engine = client.app.state.engine
    assert client.get("/api/exploration-study?dataset_id=vk_lsvd").status_code == 422
    assert client.get("/api/exploration-study?dataset_id=kuairand_pure").status_code == 422
    assert client.get("/api/exploration-study?expected_version=old").status_code == 409
    assert client.get("/api/exploration-study").json()["available"] is False
    sample["event_time"] = [START - lab.DAY*5 + i*5*3600 for i in range(len(sample))]
    sample["period"] = [datetime.fromtimestamp(t,lab.ZONE).date().isoformat() for t in sample.event_time]
    import_frame(engine, sample, "shortvideo", "several days")
    resp = client.get("/api/exploration-study")
    report = resp.json()
    assert resp.status_code == 200 and report["available"] and len(report["windows"]) == 3
    assert report["rules"]["schema"] != lab.evaluation.SCHEMA
    assert "user_id" not in resp.text and "video_id" not in resp.text
    monkeypatch.setattr(lab,"study",lambda *args: pytest.fail("cache was missed"))
    assert client.get("/api/exploration-study").json() == report
    version = storage.get_dataset(engine,"shortvideo")["version"]
    path = pipeline.snapshot_directory("shortvideo",version) / "data.csv"
    with path.open("ab") as out:
        out.write(b"\n")
    assert client.get("/api/exploration-study").status_code == 409


def test_distinct_bands_and_seeded_tail_slots_on_a_nontrivial_catalog():
    rows = [event(f"u{i}", str(i), CUT - 100 + i) for i in range(20)]
    rows += [event("extra", str(i), CUT - 80 + i) for i in range(4)]
    rows += [event("buffer", str(i), START - 40 + i) for i in range(20, 25)]
    rows += [event("new", "21", START + 5), event("new", "5", START + 6)]
    w = lab.run_window(lab.prepare(pd.DataFrame(rows)), START)
    assert w["catalog"] == {"head":4, "tail":16, "fresh":5}
    assert len({cell["models"]["wide"]["ranking_sha256"] for cell in w["cells"]
                if cell["budget"] == 100}) > 1
    for cell in w["cells"]:
        bands = cell["models"]["wide"]["bands"]
        assert bands["tail"]["slots"] >= 4 and bands["fresh"]["slots"] >= 2
        assert bands["tail"]["targets"] == bands["fresh"]["targets"] == 1
    assert lab.recent_plans(lab.freeze(lab.prepare(pd.DataFrame(rows[:-2])), CUT), ["new"])["new"] == [
        ["19", "18"], ["24"]]


def test_training_votes_ignore_ambiguous_timestamps_and_future_likes():
    rows = [event("a", "1", CUT-4), event("b", "2", CUT-3), event("c", "3", CUT-1, 1, True),
            event("d", "4", CUT), event("e", "5", START-1)]
    frozen = lab.freeze(lab.prepare(pd.DataFrame(rows)), CUT)
    assert frozen.votes == {"a":["1"], "b":[], "c":[]}
    assert frozen.bands["4"] == frozen.bands["5"] == "fresh"
    assert frozen.groups["d"] == "no_positive"
