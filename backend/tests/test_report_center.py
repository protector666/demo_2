import csv
import io

from openpyxl import load_workbook
import pytest
from sqlalchemy import event

from app import report_history, report_writer


def test_selected_columns_match_preview_csv_xlsx_and_history(client, monkeypatch):
    monkeypatch.setattr(report_writer, "BATCH_SIZE", 3)
    params = dict(kind="behaviors", category="科技", sort="watch_time", direction="asc",
                  q="a", completion_threshold=.75)
    preview = client.get("/api/reports/preview", params=params).json()
    assert preview["total"] > 3
    fields = ["video_id", "watch_time", "user_id"]
    params.update(fields=",".join(fields), dataset_version=preview["dataset_version"])
    exported = client.get("/api/reports/export", params=params)
    assert exported.status_code == 200, exported.text[:100]
    rows = list(csv.DictReader(io.StringIO(exported.content.decode("utf-8-sig"))))
    assert [k for k in rows[0] if not k.startswith("meta_")] == fields
    assert len(rows) == preview["total"]
    original = client.get("/api/behaviors", params={**params, "page_size": 100}).json()["items"]
    assert original[:5] == preview["items"]
    assert [float(r["watch_time"]) for r in rows] == [r["watch_time"] for r in original]
    receipt = client.get("/api/reports").json()[0]
    settings = receipt["settings"]
    assert settings["fields"] == fields and settings["q"] == "a" and settings["completion_threshold"] == .75
    assert receipt["id"] == exported.headers["X-Report-ID"]
    replay = {k: v for k, v in settings.items() if v is not None}
    replay.update(fields=",".join(settings["fields"]), format="xlsx")
    book = load_workbook(io.BytesIO(client.get("/api/reports/export", params=replay).content))
    sheet = book["数据"]
    assert sheet.freeze_panes == "A2" and sheet.auto_filter.ref == f"A1:C{len(rows) + 1}"
    assert sheet["A1"].font.bold and list(sheet.values)[0] == tuple(fields)
    assert list(sheet.values)[1:] == [tuple(r[k] for k in fields) for r in original]


@pytest.mark.parametrize("params", [{"fields": ""}, {"fields": "label,label"}, {"fields": "password"},
                                    {"q": "ignored"}, {"kind": "behaviors", "fields": "official_week"}])
def test_invalid_fields_leave_no_history(client, params):
    assert client.get("/api/reports/export", params=params).status_code == 422
    assert client.get("/api/reports").json() == []


def test_unverifiable_or_legacy_receipt_never_uses_current_settings(client):
    client.get("/api/reports/export?kind=overview&fields=label,value")
    receipt = client.get("/api/reports").json()[0]
    path = report_history.root() / (receipt["id"] + ".json")
    path.write_bytes(b"{}")
    invalid = client.get("/api/reports").json()[0]
    assert invalid["settings"] is None and "核验" in invalid["reason"]
    path.unlink()
    missing = client.get("/api/reports").json()[0]
    assert missing["settings"] is None and "缺失" in missing["reason"]


def test_history_rollback_removes_file(client):
    engine = client.app.state.engine

    def reject(conn, cursor, statement, parameters, context, executemany):
        if "INSERT INTO report_record" in statement:
            raise RuntimeError("simulated DB failure")

    event.listen(engine, "before_cursor_execute", reject)
    try:
        with pytest.raises(RuntimeError, match="simulated DB failure"):
            client.get("/api/reports/export?kind=behaviors")
    finally:
        event.remove(engine, "before_cursor_execute", reject)
    assert client.get("/api/reports").json() == []
    assert not list(report_history.root().glob("*.json"))


def test_stale_experiment_collection_and_version_are_rejected(client):
    params = {"kind": "experiments"}
    before = client.get("/api/reports/preview", params=params).json()
    assert not before["items"]
    assert client.post("/api/experiments", json={"algorithm": "popularity", "top_k": 1}).is_success
    assert client.get("/api/reports/export", params={**params,
        "experiment_signature": before["experiment_signature"]}).status_code == 409
    assert client.get("/api/reports/preview?dataset_version=stale").status_code == 409
    assert not client.get("/api/reports").json()


def test_cancel_at_checkpoint_prevents_publication_and_duplicate_request(client, monkeypatch):
    token = "f" * 32
    url = "/api/reports/export?kind=behaviors&export_id=" + token
    cancel_url = "/api/reports/exports/" + token + "/cancel"
    original = report_writer.write_csv
    monkeypatch.setattr(report_writer, "BATCH_SIZE", 2)

    def cancel_after_first(stream, batches, notes):
        assert len(next(batches)) == 2
        assert client.get(url).status_code == 409
        assert client.post(cancel_url).json()["status"] == "cancelling"
        return original(stream, batches, notes)

    monkeypatch.setattr(report_writer, "write_csv", cancel_after_first)
    assert client.get(url).status_code == 409
    assert client.get("/api/reports").json() == []
    monkeypatch.setattr(report_writer, "write_csv", original)
    assert client.get(url).status_code == 409
    fresh = url.replace(token, "c"*32)
    assert client.get(fresh).status_code == 200
    assert client.post(cancel_url.replace(token, "c"*32)).json()["status"] == "finished"
    assert client.get(fresh).status_code == 409
    assert len(client.get("/api/reports").json()) == 1


def test_cancel_before_start_and_log_hides_keywords(client, caplog):
    token = "b"*32
    assert client.post(f"/api/reports/exports/{token}/cancel").json()["status"] == "cancelled"
    response = client.get("/api/reports/export?kind=behaviors&q=private-needle&export_id=" + token)
    assert response.status_code == 409
    assert response.headers["X-Request-ID"] in caplog.text
    assert "private-needle" not in caplog.text
    assert not client.get("/api/reports").json()


def test_job_repeated_submission_returns_the_same_job(client):
    payload = {"submission_id": "a"*32, "algorithm": "itemknn", "top_k": 2}
    url = "/api/experiment-jobs"
    first = client.post(url, json=payload)
    second = client.post(url, json=payload)
    assert first.status_code == second.status_code == 202
    assert first.json()["id"] == second.json()["id"] == payload["submission_id"]
    assert client.post(url, json={**payload, "top_k": 1}).status_code == 422


def test_job_rejected_by_executor_does_not_stay_queued(client, monkeypatch):
    jobs = client.app.state.experiment_jobs

    def reject(*args):
        raise RuntimeError("executor stopped")

    monkeypatch.setattr(jobs.pool, "submit", reject)
    token = "d" * 32
    assert client.post("/api/experiment-jobs", json={"submission_id": token}).status_code == 422
    result = jobs.get(token)
    assert result["status"] == "failed" and result["experiment_id"] is None
    assert token not in jobs.cancellations


def test_exception_after_first_xlsx_batch_does_not_leave_sheet_files():
    import pandas as pd
    from openpyxl.worksheet._writer import ALL_TEMP_FILES

    original = set(ALL_TEMP_FILES)

    def interrupted():
        yield pd.DataFrame({"title": ["private row"]})
        raise RuntimeError("cancelled between batches")

    with pytest.raises(RuntimeError, match="between batches"):
        report_writer.write(io.BytesIO(), "xlsx", interrupted(), {})
    assert set(ALL_TEMP_FILES) == original


def test_empty_database_environment_uses_local_default(tmp_path, monkeypatch):
    from app import storage
    monkeypatch.setattr(storage, "DATA", tmp_path)
    monkeypatch.setenv("DATABASE_URL", "")
    engine = storage.make_engine()
    try:
        assert engine.url.database == str(tmp_path / "pulselens.db")
    finally:
        engine.dispose()
