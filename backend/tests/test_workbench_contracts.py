"""DEV-002. Uploaded identifiers, source boundaries and consistent exports."""
import csv
import io
from concurrent.futures import ThreadPoolExecutor

import pytest

from app import analytics, storage


def post(client, text, source="shortvideo"):
    return client.post("/api/import/upload", data={"dataset_id": source},
                       files={"file": ("data.csv", text.encode("utf-8"), "text/csv")})


def test_text_identifiers_and_query_profile(client):
    csv_text = ("uid,pid,watch_time,duration,timestamp\n"
                "NA,007,2,10,1670000000\n"
                "u/甲,0001,3,10,1670000001\n"
                ".,NULL,4,10,1670000002\n"
                ",0001,4,10,1670000003\n")
    result = post(client, csv_text)
    assert result.status_code == 200
    assert result.json()["invalid_rows"] == 1
    assert client.get("/api/users").json()["total"] == 3
    for user, video in [("u/甲", "0001"), ("NA", "007"), (".", "NULL")]:
        response = client.get("/api/user-profile", params={"user_id": user})
        assert response.status_code == 200
        assert response.json()["history"][0]["video_id"] == video
    assert client.get("/api/user-profile?user_id=").status_code == 422


@pytest.mark.parametrize("payload", [
    "uid,uid,pid,watch_time,duration,timestamp\nu,v,7,1,8,1670000000",
    'uid,pid,watch_time,duration,timestamp,known_fields,liked\nu,7,1,8,1670000000,broken,1',
    'uid,pid,watch_time,duration,timestamp,known_fields,liked\nu,7,1,8,1670000000,"{""liked"":""false""}",1',
    'uid,pid,watch_time,duration,timestamp,category_paths\nu,7,1,8,1670000000,"[null]"',
])
def test_bad_upload_never_replaces_an_active_version(client, payload):
    previous = client.get("/api/datasets").json()
    assert post(client, payload).status_code == 422
    assert client.get("/api/datasets").json() == previous


def test_user_path_remains_compatible_and_missing_feedback_is_not_positive(client):
    assert client.get("/api/users/a").json() == client.get("/api/user-profile?user_id=a").json()
    data = storage.read_behaviors(client.app.state.engine, "shortvideo")
    dataset = storage.get_dataset(client.app.state.engine, "shortvideo")
    data.loc[:, "liked"] = True
    data["known_fields"] = [{"liked": False} for _ in range(len(data))]
    payload = analytics.overview(data, dataset)
    assert payload["kpis"][-1]["value"] is None
    assert payload["funnel"][-1]["value"] == 0


def test_filter_boundaries_and_zero_rows(client):
    assert client.get("/api/behaviors?start=2023-01-02&end=2023-01-01").status_code == 422
    assert client.get("/api/users?week=0").status_code == 422
    assert client.get("/api/overview?exposure_policy=random").status_code == 422
    for path, key in [("overview", "total_rows"), ("bias", "total_rows"), ("users", "total"),
                      ("behaviors", "total")]:
        response = client.get(f"/api/{path}?category=absent")
        assert response.json()[key] == 0
    for kind in ("overview", "behaviors", "experiments"):
        assert client.get("/api/reports/export", params={"kind":kind, "dataset_version":"old"}).status_code == 409
    assert client.get("/api/reports").json() == []


def test_simultaneous_exports_preserve_scope_and_history(client):
    def run(q):
        response = client.get("/api/reports/export", params={"kind":"behaviors","q":q})
        return list(csv.DictReader(io.StringIO(response.content.decode("utf-8-sig"))))
    with ThreadPoolExecutor(max_workers=3) as workers:
        batches = list(workers.map(run, ["a", "b", "c"]))
    assert [{row["user_id"] for row in rows} for rows in batches] == [{"a"},{"b"},{"c"}]
    assert len(client.get("/api/reports").json()) == 3


@pytest.mark.parametrize("field", ["duration", "watch_time", "watch_ratio"])
@pytest.mark.parametrize("direction", ["desc", "asc"])
def test_order_consistent_across_pages_and_export(client, field, direction):
    options = {"sort": field, "direction": direction}
    result = client.get("/api/behaviors", params=dict(options,page_size=100)).json()
    rows = result["items"]
    assert result["total"] == len(rows) > 1
    values = [r[field] for r in rows if r[field] is not None]
    assert values == sorted(values, reverse=direction == "desc")
    for page in [1, 2]:
        params = dict(options, page=page, page_size=1)
        assert client.get("/api/behaviors", params=params).json()["items"] == [rows[page-1]]
    response = client.get("/api/reports/export", params=dict(options, kind="behaviors"))
    exported = list(csv.DictReader(io.StringIO(response.content.decode("utf-8-sig"))))
    assert [r["video_id"] for r in exported] == [r["video_id"] for r in rows]
    assert exported[0]["meta_sort"] == field
    assert client.get("/api/behaviors?sort=unknown").status_code == 422


def test_saved_experiments_and_report_share_sort_and_versions(client):
    with client.app.state.engine.begin() as conn:
        for key, day in [("a", 2), ("c", 1), ("b", 2)]:
            conn.execute(storage.experiments.insert().values(
                id=key, dataset_id="shortvideo", created_at=f"2026-10-0{day}", algorithm="bpr",
                status="completed", config={"dataset_version": f"sample-{key}", "seed": day},
                metrics={"ndcg": 0.1}, protocol="test"))
    displayed = client.get("/api/experiments").json()
    response = client.get("/api/reports/export?kind=experiments&format=csv")
    exported = list(csv.DictReader(io.StringIO(response.content.decode("utf-8-sig"))))
    assert [r["id"] for r in exported] == [r["id"] for r in displayed] == ["b", "a", "c"]
    assert [r["dataset_version"] for r in exported] == [r["config"]["dataset_version"] for r in displayed]
