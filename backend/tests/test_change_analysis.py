import json
import math

import pandas as pd
import pytest

from app import analytics, change_analysis, change_reports, pipeline, storage

API = "/api/change-analysis"
ARCHIVE = "/api/analysis-reports"


def test_save_read_verify_and_tamper(client):
    params = dict(dataset_id="shortvideo", start="2022-09-17", comparison="previous",
                  group_by="category", completion_threshold=.95)
    data = client.get(API, params=params).json()
    assert data["windows"][0]["start"] == "2022-09-16"
    assert data["windows"][1]["small"]
    draft = dict(title="复算", template="audit", expected=data["fingerprint"])
    assert client.post(ARCHIVE, params=dict(params, metric="views"), json=draft).status_code == 409
    assert client.post(ARCHIVE, params=params, json=dict(draft, title=" ")).status_code == 422
    saved = client.post(ARCHIVE, params=params, json=draft)
    assert saved.status_code == 201
    key = saved.json()["id"]
    url = f"{ARCHIVE}/{key}"
    scope = {"dataset_id": "shortvideo"}
    assert client.get(ARCHIVE, params=scope).json()["items"][0]["id"] == key
    assert client.get(url, params=scope).json()["analysis"] == data
    assert client.get(url, params=dict(dataset_id="vk_lsvd")).status_code == 404
    verify = lambda: client.get(url + "/verify", params=scope).json()
    assert all(verify()["checks"].values())
    path = pipeline.snapshot_directory("shortvideo", data["source"]["version"]) / "data.csv"
    path.write_bytes(b"changed")
    assert client.get(API).status_code == 409
    result = verify()
    assert result["reason"] and result["checks"]["windows"] is None
    assert result["checks"]["snapshot"] is False
    assert client.get(url, params=scope).json()["analysis"] == data
    (change_reports.directory("shortvideo") / f"{key}.json").write_text("{}")
    assert client.get(url, params=scope).status_code == 409
    assert client.get(ARCHIVE, params=scope).json() == {"items": [], "damaged": 1}


def test_details_and_validation(client):
    data = client.get(API).json()
    assert data["rows"] == 30
    a, b = data["windows"]
    assert a["rows"] + b["rows"] == 30 and data["delta"] == b["value"] - a["value"]
    assert len(data["groups"]) == 1
    row = data["groups"][0]
    path = API + "/details"
    query = dict(expected=data["fingerprint"], group=row["label"], side="before")
    detail = client.get(path, params=query).json()
    assert detail["total"] == row["before"]
    assert sum(x["score"] for x in detail["items"]) == row["before"]["numerator"]
    assert client.get(path, params=dict(query, group="other")).status_code == 422
    assert client.get(path, params=dict(query, category="生活")).status_code == 409
    assert client.get(path, params=dict(expected=data["fingerprint"], side="period",
                                       period=b["end"])).json()["total"]["rows"] == b["rows"]
    assert client.get(API, params=dict(expected_version="old")).status_code == 409
    assert client.get(API, params=dict(group_by="exposure_policy")).status_code == 422
    assert client.get(API, params=dict(week=0)).status_code == 422
    blank = client.get(API, params=dict(category="missing")).json()
    assert blank["rows"] == 0 and blank["delta"] is None
    assert client.post(ARCHIVE, params=dict(category="missing"),
                       json=dict(title="empty", template="brief", expected=blank["fingerprint"])).status_code == 422


def run(frame, metric="views", week=None):
    return change_analysis.analyze(frame, {"weekly": True},
                                   dict(week=week, start=None, end=None, completion_threshold=.9),
                                   metric, "duration", "auto")[0]


@pytest.mark.parametrize("metric", ["completion_rate", "like_rate", "effective_rate", "views", "avg_watch_time"])
def test_group_additivity_and_masks(sample, metric):
    sample["id"] = range(len(sample))
    sample["period"] = ["week_00"] * 16 + ["week_02"] * 14
    sample["watch_ratio"] = sample.watch_time / sample.duration
    sample["known_fields"] = [{"liked": i % 5 != 0} for i in range(len(sample))]
    sample.loc[15:17, ["duration", "watch_ratio"]] = None
    sample.loc[18:, "duration"] = 60
    data = run(sample, metric)
    a, b = data["windows"]
    assert a["value"] == analytics.metrics(sample[:16])[metric]
    assert b["value"] == analytics.metrics(sample[16:])[metric]
    assert len(data["groups"]) == 3
    assert math.fsum(g["contribution"] for g in data["groups"]) == pytest.approx(data["delta"])
    assert len(data["trend"]) == 2
    assert not run(sample, metric, 0)["windows"]


def test_observed_periods_and_past_only_median(sample):
    sample["id"] = range(len(sample))
    frame = pd.concat([sample.assign(period=f"week_{i:02d}") for i in [0, 1, 3, 4, 4, 4, 6, 6, 6, 6, 15]])
    result = run(frame)
    assert result["windows"][0]["observed"] == 5
    points = result["trend"]
    assert points[2]["flag"] is None
    assert points[3]["flag"] is True and points[3]["baseline"] == 30
    assert points[3] == run(frame, week=4)["trend"][0]
    assert points[-1]["flag"] is None


def test_saved_cohort_and_source_change(client):
    engine = client.app.state.engine
    version = storage.get_dataset(engine, "shortvideo")["version"]
    cohort = dict(v=1, dataset_id="shortvideo", version=version, name="频次", completion_threshold=.9,
                  segment="all", min_views=2)
    params = dict(cohort=json.dumps(cohort), metric="effective_rate", expected_version=version)
    data = client.get(API, params=params).json()
    saved = client.post(ARCHIVE, params=params, json=dict(template="brief", title="用户群体", expected=data["fingerprint"]))
    assert saved.status_code == 201
    url = ARCHIVE + "/" + saved.json()["id"]
    scope = {"dataset_id": "shortvideo"}
    assert all(client.get(url + "/verify", params=scope).json()["checks"].values())
    with engine.begin() as conn:
        conn.execute(storage.datasets.update().where(storage.datasets.c.id == "shortvideo").values(version="other"))
    checks = client.get(url + "/verify", params=scope).json()["checks"]
    assert checks["source"] is False and checks["filters"] is None
    assert client.get(url, params=scope).json()["analysis"]["filters"]["cohort"] == params["cohort"]
    assert client.get(API, params=params).status_code == 409
