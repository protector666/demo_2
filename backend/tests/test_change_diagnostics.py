from math import fsum

import pandas as pd
import pytest

from app import analytics, change_analysis, change_reports, evaluation


def compare(rows, metric="completion_rate"):
    frame = pd.DataFrame(rows, columns=["period", "category", "user_id", "watch_ratio"])
    frame["id"] = range(len(frame))
    return change_analysis.analyze(frame, {"weekly": True},
                                   dict(week=None, start=None, end=None, completion_threshold=.9),
                                   metric, "category", "halves")[0]


def test_reversal_and_standardization():
    rows = []
    for week, label, n, positive in [(0, "A", 90, 72), (1, "A", 30, 27),
                                     (0, "B", 30, 3), (1, "B", 90, 18)]:
        rows.extend((f"week_0{week}", label, i, int(i < positive)) for i in range(n))
    result = compare(rows)
    split = result["diagnostics"]["decomposition"]
    assert split["reversal"] and split["complete"] and split["sufficient"]
    assert split["fixed"] == pytest.approx([.45, .55])
    assert split["within"] == pytest.approx(.1)
    assert split["mix"] == pytest.approx(-.35)
    assert result["delta"] == pytest.approx(-.25)
    assert split["unmatched"] == 0
    for group, row in zip(result["groups"], split["rows"]):
        assert group["label"] == row["label"]
        assert fsum((row["within"], row["mix"])) == pytest.approx(group["contribution"])
    pair = result["diagnostics"]["paired"]
    assert pair["shared"] == 90
    assert pair["interval"] == compare(list(reversed(rows)))["diagnostics"]["paired"]["interval"]
    assert pair["interval"][0] <= pair["delta"] <= pair["interval"][1]


def test_single_period_support_and_unknown_group():
    rows = [("week_00", "A", 1, 1), ("week_00", "B", 2, None), ("week_00", "C", 3, 1),
            ("week_01", "B", 2, 1), ("week_01", "C", 3, 0)]
    result = compare(rows)
    split = result["diagnostics"]["decomposition"]
    assert not split["complete"] and not split["reversal"]
    assert split["fixed"] is None
    assert split["within"] + split["mix"] + split["unmatched"] == pytest.approx(result["delta"])
    assert all(r["within"] is None and r["mix"] is None for r in split["rows"] if r["label"] != "C")
    pair = result["diagnostics"]["paired"]
    assert pair["shared"] == 1 and pair["coverage"] == [.5, .5]
    assert pair["delta"] == -1 and pair["interval"] is None
    assert compare(rows, "views")["diagnostics"]["decomposition"] is None


def test_users_with_no_overlap_or_no_valid_base():
    rows = [("week_00", "A", 1, 1), ("week_01", "A", 2, 0)]
    pair = compare(rows)["diagnostics"]["paired"]
    assert pair["shared"] == 0 and pair["delta"] is None and not pair["records"]
    rows[0] = ("week_00", "A", 1, None)
    assert compare(rows)["diagnostics"] is None


def test_weight_by_user_is_separate_from_event_rate():
    rows = [("week_00", "A", 1, 1)] * 3 + [("week_00", "A", 2, 0),
            ("week_01", "A", 1, 1), ("week_01", "A", 2, 0)]
    pair = compare(rows)["diagnostics"]["paired"]
    assert pair["delta"] == 0
    assert [x["value"] for x in pair["records"]] == [.75, .5]
    counts = compare(rows, "views")["diagnostics"]["paired"]
    assert counts["delta"] == -1 and counts["means"] == [2, 1]


def test_shared_days_exclude_interior_gaps_and_recompute_denominators():
    frame = pd.DataFrame([
        ("2022-04-01", "standard", 5, 1, True), ("2022-04-01", "random", 3, None, None),
        ("2022-04-02", "random", 50, 1, True),
        ("2022-04-03", "standard", 4, 0, False), ("2022-04-03", "random", 2, 0, False),
        ("2022-04-03", "random", 4, 0, True),
    ], columns=["period", "exposure_policy", "watch_time", "watch_ratio", "liked"])
    frame["user_id"] = "A"
    frame["known_fields"] = [{"liked": True}] * 5 + [{"liked": False}]
    aligned = analytics.shared_exposures(frame, .9)
    assert aligned["excluded"] == ["2022-04-02"]
    assert aligned["periods"] == ["2022-04-01", "2022-04-03"]
    random = aligned["rows"][1]
    assert random["users"] == 1 and random["views"] == 3 and random["avg_watch_time"] == 3
    assert random["completion_denominator"] == 2 and random["completion_rate"] == 0
    assert random["like_denominator"] == 1 and random["like_rate"] == 0
    assert analytics.shared_exposures(frame.iloc[:1], .9) is None


def test_new_and_legacy_report_verification_and_paired_details(client):
    data = client.get("/api/change-analysis").json()
    scope = {"dataset_id": "shortvideo"}
    params = dict(expected=data["fingerprint"], paired=True)
    details = "/api/change-analysis/details"
    assert client.get(details, params=dict(params, group="A")).status_code == 422
    pair = data["diagnostics"]["paired"]
    if pair["shared"]:
        for index, side in enumerate(("before", "after")):
            total = client.get(details, params=dict(params, side=side)).json()["total"]
            assert total["value"] == pair["records"][index]["value"]
            assert total["denominator"] == pair["records"][index]["denominator"]
    else:
        assert client.get(details, params=params).status_code == 422
    data.pop("diagnostics")
    data.pop("fingerprint")
    data["fingerprint"] = evaluation.digest(data)
    key = change_reports.save(data, "历史", "brief")["id"]
    old = client.get(f"/api/analysis-reports/{key}/verify", params=scope).json()
    assert not old["reason"] and all(old["checks"].values()) and "diagnostics" not in old["checks"]
