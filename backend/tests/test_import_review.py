import csv
import io
import json
import time

import pandas as pd
import pytest

from app import pipeline, storage

FILE = "person,clip,watch,length,day,title\n001,NA,7,10,2023-01-01,ok\n003,02,4,-1,2023-01-02,=1+1\n"
FIELDS = dict(user_id="person", video_id="clip", watch_time="watch", duration="length", period="day")
ROOT = "/api/import/drafts"


def active(client):
    return storage.get_dataset(client.app.state.engine, "shortvideo")["version"]


def draft(client, content=FILE, **options):
    body = dict(dataset_id="shortvideo", mapping=json.dumps(FIELDS))
    response = client.post(ROOT, files={"file": ("data.csv", content)}, data={**body, **options})
    assert response.status_code == 202, response.text
    path = ROOT + "/" + response.json()["id"]
    for _ in range(250):
        result = client.get(path).json()
        if result["stage"] in ("ready", "failed"):
            return path, result
        time.sleep(.02)
    pytest.fail("draft never finished")


def test_preview_publish_and_restore(client):
    original = active(client)
    sample = client.post("/api/import/inspect", files={"file": ("data.csv", FILE)}).json()
    assert sample["rows"][0][:2] == ["001", "NA"]
    assert sample["columns"] == ["person", "clip", "watch", "length", "day", "title"]
    path, review = draft(client)
    assert review["summary"]["excluded"] == 1 and active(client) == original
    rows = list(csv.reader(io.StringIO(client.get(path + "/issues.csv").content.decode("utf-8-sig"))))
    assert rows[1][0] == "2" and rows[1][-1] == "'=1+1"
    response = client.post(path + "/publish")
    assert response.status_code == 200, response.text
    assert active(client) != original
    row = client.get("/api/behaviors").json()["items"][0]
    assert (row["user_id"], row["video_id"]) == ("001", "NA")
    assert client.post(path + "/publish").status_code == 404
    pipeline.restore_version(client.app.state.engine, "shortvideo", original)
    assert active(client) == original


def test_guardrails_and_cancel(client):
    original = active(client)
    path, review = draft(client, policy="strict")
    assert review["summary"]["blocked"]
    assert client.post(path + "/publish").status_code == 409
    assert client.post(path + "/cancel").status_code == 200
    assert client.get(path).status_code == 404
    _, failed = draft(client, "a,b\n1,2")
    assert failed["stage"] == "failed"
    path, empty = draft(client, FILE.replace(",7,10,", ",7,0,"))
    assert empty["summary"]["clean_rows"] == 0
    assert client.post(path + "/publish").status_code == 409
    assert active(client) == original


def test_conflict_and_stale_confirmation(client, sample):
    from app.ingestion import import_frame
    content = "uid,pid,watch_time,duration,timestamp,liked\n1,2,3,4,1663300000,0\n1,2,3,4,1663300000,1\n3,4,7,8,1663300000,1\n"
    path, result = draft(client, content, mapping="{}")
    assert result["summary"]["quarantine_rows"] == 2
    import_frame(client.app.state.engine, sample.iloc[:2], "shortvideo", "another")
    current = active(client)
    assert client.post(path + "/publish").status_code == 409
    assert active(client) == current


def test_parquet_week_scope_and_limit(client):
    data = pd.DataFrame(dict(user_id=["a", "b"], video_id=["1", "2"], duration=[4, 5],
                             watch_time=[1, 2], week=[0, 1])).to_parquet()
    response = client.post(ROOT, files={"file": ("data.parquet", data)}, data={"dataset_id": "vk_lsvd", "limit": 1})
    path = ROOT + "/" + response.json()["id"]
    for _ in range(250):
        job = client.get(path).json()
        if job["stage"] in ("ready", "failed"):
            break
        time.sleep(.02)
    assert job["summary"]["truncated"]
    assert client.post(path + "/publish").status_code == 200
    assert client.get("/api/behaviors?dataset_id=vk_lsvd").json()["items"][0]["period"] == "week_00"
    assert client.post(ROOT, files={"file": ("data.csv", FILE)}, data={"dataset_id":"kuairand_pure"}).status_code == 422


def test_activation_write_failure_rolls_back_deleted_rows(client, monkeypatch):
    before = client.get("/api/behaviors").json()
    version = active(client)
    path, _ = draft(client)

    def fail_after_delete(_):
        raise OSError("interrupted during activation")

    monkeypatch.setattr(pipeline, "deserialize", fail_after_delete)
    assert client.post(path + "/publish").status_code == 500
    assert active(client) == version
    assert client.get("/api/behaviors").json() == before
    assert client.post(path + "/publish").status_code == 404


def test_task_timings_and_non_cancellable_publication(client, monkeypatch):
    path, ready = draft(client)
    assert ready["elapsed_ms"] >= 0 and "server_rss_mib" in ready
    assert client.get(path).json()["elapsed_ms"] == ready["elapsed_ms"]
    original = pipeline.activate

    def checked(engine, manifest, progress):
        status = client.get(path).json()
        assert status["stage"] == "publishing" and status["phase"] == "snapshot"
        assert status["processed"] == status["total"] == 1
        assert client.post(path + "/cancel").status_code == 409
        original(engine, manifest, progress)
        assert client.get(path).json()["phase"] == "activate"

    monkeypatch.setattr(pipeline, "activate", checked)
    result = client.post(path + "/publish")
    assert result.status_code == 200
    assert result.json()["publication"]["elapsed_ms"] >= 0
    assert client.get(path).status_code == 404
