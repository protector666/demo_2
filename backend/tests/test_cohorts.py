"""The saved population is independent of the observation slice and the holdout."""
import csv
import io
import json

from openpyxl import load_workbook
import pandas as pd
import pytest

from app import cohorts, ingestion, pipeline, storage


def rule(client, **options):
    dataset = storage.get_dataset(client.app.state.engine, "shortvideo")
    base = dict(v=1, name="测试群体", dataset_id=dataset["id"], version=dataset["version"],
                completion_threshold=.9, min_views=1, segment="all")
    return json.dumps({**base, **options}, ensure_ascii=False)


def test_cohort_precedes_period_search_paging_and_export(client):
    # The fixture has three users with ten observations each. Each period alone
    # is smaller than the membership threshold.
    raw = rule(client, min_views=10, max_views=10)
    scope = dict(cohort=raw, start="2022-09-17")
    users = client.get("/api/users", params=scope).json()
    # Imported dates are derived from the epoch at UTC+8.
    full = storage.read_behaviors(client.app.state.engine, "shortvideo")
    window = full[full.period >= scope["start"]]
    expected = int((window.user_id == "a").sum())
    assert 2 < expected < 10
    assert users["matched_rows"] == len(window) and users["total"] == 3
    params = {**scope, "q": "a", "page_size": 2}
    data = client.get("/api/behaviors", params=params).json()
    assert data["total"] == expected and len(data["items"]) == 2
    assert {r["user_id"] for r in data["items"]} == {"a"}
    params.update(kind="behaviors", fields="user_id,video_id")
    preview = client.get("/api/reports/preview", params=params).json()
    assert preview["total"] == expected
    output = client.get("/api/reports/export", params=params)
    rows = list(csv.DictReader(io.StringIO(output.content.decode("utf-8-sig"))))
    assert len(rows) == expected and {r["meta_cohort"] for r in rows} == {raw}
    assert {r["user_id"] for r in rows} == {"a"}
    saved = client.get("/api/reports").json()[0]["settings"]
    assert saved["cohort"] == raw and saved["start"] == "2022-09-17"
    book = client.get("/api/reports/export", params=dict(**scope, kind="overview", format="xlsx"))
    notes = dict(load_workbook(io.BytesIO(book.content))["口径与来源"].values)
    assert notes["cohort"] == raw


@pytest.mark.parametrize("segment,label", [("deep", "深度观看"), ("light", "轻度浏览"), ("explore", "高频探索")])
def test_sql_members_match_profiles_and_training_predicate(client, sample, segment, label):
    sample = pd.concat([sample] * 6, ignore_index=True)
    sample["event_time"] = range(1663300000, 1663300000 + len(sample))
    sample = sample.drop(sample[sample.user_id.eq("a")].index[:45])
    ingestion.import_frame(client.app.state.engine, sample.reset_index(drop=True), "shortvideo", "test")
    baseline = client.get("/api/users").json()["items"]
    expected = {r["user_id"] for r in baseline if r["segment"] == label}
    raw = rule(client, segment=segment)
    scope = {"cohort": raw}
    actual = client.get("/api/users", params=scope).json()
    assert {r["user_id"] for r in actual["items"]} == expected
    rows = storage.read_behaviors(client.app.state.engine, "shortvideo")
    assert cohorts.Cohort.model_validate_json(raw).training_members(rows) == expected
    assert client.get("/api/overview", params=scope).json()["total_rows"] == actual["matched_rows"]
    for user in ("a", "b", "c"):
        response = client.get("/api/user-profile", params=dict(**scope, user_id=user))
        assert response.status_code == (200 if user in expected else 404)


def test_empty_version_and_source_mismatch_never_widen_scope(client):
    for invalid in [dict(week=0), dict(dataset_id="vk_lsvd"), dict(exposure_policy="random"),
                    dict(min_views=4, max_views=3), dict(min_views=True), dict(users=["a"]),
                    dict(start="2022-09-20", end="2022-09-01"), dict(segment="unknown")]:
        assert client.get("/api/behaviors", params={"cohort": rule(client, **invalid)}).status_code == 422
    assert client.get("/api/overview", params={"cohort": "{"}).status_code == 422
    missing = dict(cohort=rule(client, min_views=11))
    assert client.get("/api/users", params=missing).json()["total"] == 0
    assert client.get("/api/behaviors", params=missing).json()["total"] == 0
    assert client.get("/api/analysis/parquet/query", params=missing).status_code == 422
    for path in ("preview", "export"):
        url = "/api/reports/" + path
        assert client.get(url, params=dict(**missing, kind="experiments")).status_code == 422
        assert client.get(url, params={"cohort": rule(client, version="old")}).status_code == 409
    assert not client.get("/api/reports").json()


def test_week_zero_membership_can_be_viewed_in_another_week(client):
    raw = pd.DataFrame(dict(user_id=["001","001","002"], video_id=["1","2","3"],
                            week=[0,1,1], watch_time=[4,3,2], duration=[10]*3))
    dataset = ingestion.import_frame(client.app.state.engine, raw, "vk_lsvd", "test weeks")
    definition = rule(client, dataset_id="vk_lsvd", version=dataset["version"], week=0)
    scope = dict(dataset_id="vk_lsvd", week=1, cohort=definition)
    data = client.get("/api/behaviors", params=scope).json()
    assert data["total"] == 1
    assert data["items"][0]["user_id"] == "001" and data["items"][0]["period"] == "week_01"


def test_random_exposure_members_can_be_compared_on_standard_exposure(client):
    dataset = storage.KUAIRAND_DATASET_ID
    rows = []
    for i, (uid, policy) in enumerate([("01","random"), ("01","standard"), ("02","standard")]):
        rows.append(dict(dataset_id=dataset, user_id=uid, video_id=str(i), watch_time=5, duration=10,
                         watch_ratio=.5, period="2022-04-22", category="运动", event_time=1650600000+i,
                         liked=False, commented=False, shared=False, title="", tags="",
                         source_row_ids=[dict(dataset=dataset, file="fixture.csv", row=i,
                                              context={"exposure_policy":policy})]))
    result = pipeline.publish_frame(client.app.state.engine, pd.DataFrame(rows), dataset,
                                    "test", {}, {"category": True, "precise_time": True})
    raw = rule(client, dataset_id=dataset, version=result["version"], exposure_policy="random", category="运动")
    data = client.get("/api/behaviors", params=dict(dataset_id=dataset, exposure_policy="standard", cohort=raw)).json()
    assert data["total"] == 1
    assert data["items"][0]["user_id"] == "01" and data["items"][0]["exposure_policy"] == "standard"
