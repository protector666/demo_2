"""Parity, task cleanup and the atomic publication boundary."""
import hashlib
import io
import threading

import pandas as pd
import pytest

from app import import_review, ingestion, pipeline, report_writer, storage, task_metrics


def test_nonadjacent_expansions_preserve_order_conflicts_and_hash():
    base = dict(user_id="007", duration=10, watch_time=5, event_time=1663300000, liked=True, root_id="1")
    rows = [dict(base, video_id=str(i)) for i in range(10001)]
    rows += [dict(rows[0], root_id="2"), dict(rows[1], liked=False)]
    raw = pd.DataFrame(rows)
    clean, quality, _ = ingestion.prepare_frame(raw, "shortvideo")
    assert clean.video_id.tolist() == ["0", *map(str, range(2, 10001))]
    assert clean.iloc[0].root_ids == ["1", "2"]
    assert clean.iloc[0].source_row_ids == ["1", "10002"]
    assert (quality["quarantine_rows"], quality["duplicates"]) == (2, 1)
    text = raw.reindex(columns=sorted(raw.columns)).to_csv(index=False, lineterminator="\n", float_format="%.17g")
    assert quality["input_sha256"] == hashlib.sha256(text.encode()).hexdigest()


def test_chunked_snapshot_matches_global_order_bytes_and_reuse(client, sample, monkeypatch):
    monkeypatch.setattr(pipeline, "SNAPSHOT_BATCH", 4)
    frame = sample.iloc[::-1].copy()
    frame["event_time"] = frame.event_time.astype(str)
    frame.index = [0] * len(frame)
    expected = pipeline.csv_frame(frame).to_csv(index=False, lineterminator="\n", float_format="%.17g").encode()
    calls = []
    args = (client.app.state.engine, frame, "shortvideo", "fixture", {}, {})
    manifest = pipeline.save_snapshot(*args, progress=lambda *args: calls.append(args))
    assert calls[0] == ("snapshot", 4, len(frame)) and calls[-1][1] == len(frame)
    folder = pipeline.snapshot_directory("shortvideo", manifest["version"])
    assert (folder / "data.csv").read_bytes() == expected
    assert pipeline.save_snapshot(*args)["version"] == manifest["version"]
    assert not list(folder.parent.glob(".snapshot-*"))


def test_snapshot_exception_and_inconsistent_count_leave_active_untouched(client, sample):
    engine = client.app.state.engine
    before = storage.get_dataset(engine, "shortvideo")["version"]

    def fail(*_):
        raise OSError("out of space")

    args = (engine, sample, "shortvideo", "fixture", {}, {})
    with pytest.raises(OSError):
        pipeline.save_snapshot(*args, version="interrupted", progress=fail)
    folder = pipeline.snapshot_directory("shortvideo", "interrupted")
    assert not folder.exists() and not list(folder.parent.glob(".snapshot-*"))
    manifest = pipeline.save_snapshot(*args)
    with pytest.raises(ValueError, match="行数"):
        pipeline.activate(engine, {**manifest, "rows": len(sample) + 1})
    assert storage.get_dataset(engine, "shortvideo")["version"] == before
    assert client.get("/api/behaviors").json()["total"] == len(sample)


def test_cancel_queued_and_running_closes_streams(client, monkeypatch):
    drafts = client.app.state.drafts
    entered, release = threading.Event(), threading.Event()
    first, second = io.BytesIO(), io.BytesIO()

    def preview(*args):
        entered.set()
        assert release.wait(10)
        args[-1]("merging", 1, 2)
        pytest.fail("Checkpoint must stop a cancelled draft")

    monkeypatch.setattr(import_review, "preview", preview)
    try:
        a = drafts.submit(dict(id="shortvideo", version="a"), first, "a.csv", 10, {}, "strict")
        assert entered.wait(5)
        b = drafts.submit(dict(id="vk_lsvd", version="b"), second, "b.csv", 10, {}, "strict")
        running = drafts.items[a["id"]]["job"]
        for token in (b["id"], a["id"]):
            url = "/api/import/drafts/" + token
            assert client.post(url + "/cancel").status_code == 200
            assert client.get(url).status_code == 404
        assert second.closed
    finally:
        release.set()
    running.result(timeout=5)
    assert first.closed and not drafts.items


def test_export_progress_tracks_completed_batches_and_cleanup(client, monkeypatch):
    token = "1" * 32
    url = "/api/reports/exports/" + token
    assert client.get(url).json() == {"stage": "pending"}
    monkeypatch.setattr(report_writer, "BATCH_SIZE", 3)
    monkeypatch.setattr(task_metrics, "resident_mib", lambda: None)

    def write(stream, batches, notes):
        next(batches)
        next(batches)
        response = client.get(url)
        assert response.headers["cache-control"] == "no-store"
        job = response.json()
        assert job["stage"] == "writing" and job["processed"] == 3
        assert job["elapsed_ms"] >= 0 and job["server_rss_mib"] is None
        assert client.post(url + "/cancel").json()["status"] == "cancelling"
        assert client.get(url).json()["stage"] == "cancelling"
        next(batches)

    monkeypatch.setattr(report_writer, "write_csv", write)
    assert client.get("/api/reports/export?kind=behaviors&export_id=" + token).status_code == 409
    assert client.get(url).json() == {"stage": "finished"}
    assert client.get("/api/reports").json() == []
    assert not client.app.state.exports.active
