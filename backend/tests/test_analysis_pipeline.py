"""Regression checks for projections, shared scopes and bounded report batches."""
import csv
import io

import openpyxl
import pandas as pd
import pytest
from sqlalchemy import update

from app import analytics, report_writer, storage


def test_summaries_keep_denominators_and_filter_scope(client):
    engine = client.app.state.engine
    table = storage.behaviors
    with engine.begin() as conn:
        conn.execute(update(table).where(table.c.user_id == "a").values(known_fields={"commented": True},
                                                                       watch_ratio=None))
        conn.execute(update(table).where(table.c.user_id == "b").values(known_fields={}))
    filters = dict(dataset_id="shortvideo", category="科技", end="2022-09-16")
    full = storage.read_behaviors(engine, **filters)
    for projection in ["overview", "bias", "users"]:
        frame = storage.read_behaviors(engine, **filters, projection=projection)
        assert "title" not in frame and "source_row_ids" not in frame
        assert analytics.metrics(frame, 0.95) == analytics.metrics(full, 0.95)
        if projection == "overview":
            assert frame.known_fields.tolist() == full.known_fields.tolist()
    response = client.get("/api/users", params={**filters, "completion_threshold": 0.95}).json()
    for row in response["items"]:
        group = full[full.user_id == row["user_id"]]
        expected = analytics.metrics(group, 0.95)
        for field in ("views", "avg_watch_time", "completion_rate", "like_rate"):
            assert row[field] == expected[field]
    assert client.get("/api/users", params={"q": "missing-user"}).json()["total"] == 0


def test_tied_categories_and_unknown_feedback_are_stable():
    frame = pd.DataFrame({"user_id": ["b", "b", "a", "a"], "category": ["生活", "科技", None, None],
                          "watch_time": [4, 9, 2, 1], "watch_ratio": [0.4, 0.9, None, None],
                          "liked": [True, False, True, False],
                          "known_fields": [{"liked": True}, {}, {}, {}]})
    a, b = analytics.user_rows(frame)
    assert a["user_id"] == "a" and a["top_category"] == "未分类"
    assert a["completion_rate"] is None and a["like_rate"] is None
    assert b["top_category"] == "生活" and b["completion_rate"] == 0.5 and b["like_rate"] == 1


@pytest.mark.parametrize("fmt", ["csv", "xlsx"])
@pytest.mark.parametrize("keyword", ["", "missing-keyword"])
def test_batch_boundaries_keep_headers_order_counts_and_safe_text(client, monkeypatch, fmt, keyword):
    monkeypatch.setattr(report_writer, "BATCH_SIZE", 4)
    filters = dict(sort="watch_time", direction="asc", q=keyword)
    page = client.get("/api/behaviors", params=dict(filters, page_size=100)).json()
    response = client.get("/api/reports/export", params=dict(filters, kind="behaviors", format=fmt))
    assert response.status_code == 200
    assert int(response.headers["content-length"]) == len(response.content)
    if fmt == "csv":
        assert response.content.count(b"\xef\xbb\xbf") == 1
        header, *rows = csv.reader(io.StringIO(response.content.decode("utf-8-sig")))
    else:
        book = openpyxl.load_workbook(io.BytesIO(response.content))
        header, *rows = book["数据"].values
        assert dict(book["口径与来源"].values)["rows"] == page["total"]
    assert "source_row_ids" in header
    assert [int(row[header.index("id")]) for row in rows] == [r["id"] for r in page["items"]]
    if rows:
        assert "'=1+1" in [row[header.index("title")] for row in rows]
    assert client.get("/api/reports").json()[0]["row_count"] == page["total"]


def test_failed_or_stale_export_never_publishes_partial_history(client, monkeypatch):
    before = client.get("/api/reports").json()
    url = "/api/reports/export?kind=behaviors"
    assert client.get(url + "&dataset_version=stale").status_code == 409
    streams = []

    def interrupted(stream, batches, notes):
        streams.append(stream)
        assert len(next(batches))
        raise OSError("disk full")

    monkeypatch.setattr(report_writer, "write_csv", interrupted)
    with pytest.raises(OSError, match="disk full"):
        client.get(url)
    assert streams[0].closed
    assert client.get("/api/reports").json() == before
