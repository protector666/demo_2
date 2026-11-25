import json
import sqlite3

import pandas as pd
import pytest

from app import pipeline, storage
from app.ingestion import import_frame, normalize


def raw_rows(count=240):
    return pd.DataFrame([{"user_id": str(i % 4), "pid": str(i), "exposed_time": 1663300000 + i,
        "watch_time": 8, "duration": 10, "p_date": "20220916", "p_hour": 0,
        "cvm_like": "True", "click": "True", "comment": "False", "forward": "False", "follow": "True",
        "collect": "False", "hate": "False", "author_id": "author", "author_fans_count": 123,
        "category_id": "36", "category_level": "1", "parent_id": "36", "root_id": "36",
        "title": f"title {i}", "tag_name": "标签", "gender": "unknown", "age": 30,
        "source_line": str(i + 2), "source_quality_flags": "literal_title_quote_preserved|hour_epoch_mismatch"} for i in range(count)])


def recovered_fixture(tmp_path, frame):
    path = tmp_path / "recovered.csv"
    frame.to_csv(path, index=False)
    return path, {"status": "completed", "source_sha256": "a" * 64, "recovered_sha256": pipeline.sha256_file(path),
        "recipe": "test-recipe", "upstream_truth_verified": False, "counts": {"quarantined_rows": 2}, "warnings": ["未验证上游真值"]}


def test_full_fields_flags_and_partial_known_denominators(client):
    data = raw_rows(3)
    data.loc[0, "cvm_like"] = ""
    data.loc[1, "cvm_like"] = "False"
    data.loc[2, "cvm_like"] = "True"
    import_frame(client.app.state.engine, data, "shortvideo", "full fields")
    rows = client.get("/api/behaviors").json()["items"]
    assert all(isinstance(row["category_paths"], list) and isinstance(row["known_fields"], dict) for row in rows)
    assert all(row["author_id"] == "author" and row["followed"] for row in rows)
    assert all(row["raw_click"] == "True" and row["known_fields"]["raw_click"] for row in rows)
    assert client.get("/api/datasets").json()[0]["capabilities"]["click"] is False
    assert all("literal_title_quote_preserved" in row["quality_flags"] for row in rows)
    assert all(row["raw_p_hour"] == 0 and row["raw_p_date"] == "20220916" for row in rows)
    action = next(item for item in client.get("/api/actions").json()["actions"] if item["key"] == "liked")
    assert action == {"key": "liked", "label": "点赞", "positive": 1, "known": 2, "unknown": 1, "rate": .5}
    kpi = next(item for item in client.get("/api/overview").json()["kpis"] if item["key"] == "like_rate")
    assert kpi["value"] == .5 and kpi["denominator"] == 2


def test_oversized_and_late_embedded_log_quarantines_entire_event():
    data = raw_rows(3)
    unsafe = data.iloc[0].copy()
    unsafe["title"] = "字" * 600 + "\n12,13,14,1,1,1,1,1663300000,5,6,7,True,"
    data = pd.concat([data, unsafe.to_frame().T], ignore_index=True)
    clean, quality, _ = normalize(data, "shortvideo")
    assert set(clean.video_id) == {"1", "2"}
    assert quality["quarantine_rows"] == 2 and quality["quarantine_events"] == 1


def test_conflicting_feedback_quarantined_metadata_flags_retained():
    data = raw_rows(3)
    changed = data.iloc[0].copy()
    changed["watch_time"] = 9
    data = pd.concat([data, changed.to_frame().T], ignore_index=True)
    clean, quality, _ = normalize(data, "shortvideo")
    assert set(clean.video_id) == {"1", "2"}
    assert quality["quarantine_rows"] == 2
    assert all("hour_epoch_mismatch" in flags for flags in clean.quality_flags)


def test_explicit_unknown_cannot_claim_known_from_invalid_literal():
    data = raw_rows(1)
    data.loc[0, "cvm_like"] = "invalid"
    data["known_fields"] = [json.dumps({"liked": True})]
    clean, _, _ = normalize(data, "shortvideo")
    assert clean.iloc[0].known_fields["liked"] is False


def test_immutable_versions_restore_roundtrip_and_tamper_rejected(client, sample):
    first = client.get("/api/datasets").json()[0]["version"]
    original = client.get("/api/behaviors").json()["total"]
    second = import_frame(client.app.state.engine, raw_rows(5), "shortvideo", "second")
    versions = client.get("/api/datasets/shortvideo/versions").json()
    assert len(versions) == 2 and sum(row["current"] for row in versions) == 1
    assert client.post(f"/api/datasets/shortvideo/versions/{first}/restore").status_code == 200
    assert client.get("/api/behaviors").json()["total"] == original
    assert client.post(f"/api/datasets/shortvideo/versions/{second['version']}/restore").status_code == 200
    assert client.get("/api/behaviors").json()["items"][0]["category_paths"][0]["category_id"] == "36"
    path = pipeline.snapshot_directory("shortvideo", first) / "data.csv"
    path.write_bytes(path.read_bytes() + b"tamper")
    assert client.post(f"/api/datasets/shortvideo/versions/{first}/restore").status_code == 422
    assert client.get("/api/datasets").json()[0]["version"] == second["version"]
    with pytest.raises(ValueError):
        pipeline.snapshot_directory("shortvideo", "../outside")


def test_rejected_input_changes_immutable_evidence_identity(client, sample):
    one = import_frame(client.app.state.engine, sample, "shortvideo", "source")
    bad = sample.iloc[0].copy()
    bad["duration"] = 0
    two = import_frame(client.app.state.engine, pd.concat([sample, bad.to_frame().T]), "shortvideo", "source")
    assert one["version"] != two["version"]
    active = client.get("/api/datasets").json()[0]
    assert active["quality"]["raw_rows"] == 31 and active["quality"]["invalid_rows"] == 1


def test_cohort_complete_cross_chunk_merge_and_stable_chunk_identity(client, tmp_path):
    data = raw_rows(240)
    # Expanded metadata for the same event appears after two chunk boundaries.
    extra = data.iloc[0].copy()
    extra["category_id"] = "37"
    extra["root_id"] = "37"
    extra["source_line"] = "1000"
    data = pd.concat([data, extra.to_frame().T], ignore_index=True)
    path, manifest = recovered_fixture(tmp_path, data)
    first = pipeline.import_recovered(client.app.state.engine, cohort_users=4, seed=42, max_events=1000,
        chunk_size=100, source_path=path, recovery_manifest=manifest)
    stored = storage.read_behaviors(client.app.state.engine, "shortvideo")
    assert len(stored) == 240 and stored.user_id.nunique() == 4
    assert set(stored.loc[stored.video_id.eq("0"), "category_ids"].iloc[0]) == {"36", "37"}
    second = pipeline.import_recovered(client.app.state.engine, cohort_users=4, seed=42, max_events=1000,
        chunk_size=137, source_path=path, recovery_manifest=manifest)
    assert first["version"] == second["version"]
    assert first["sampling"]["window_complete"] is True
    assert first["source_quality"]["status"] == "reconstructed"
    assert first["source_quality"]["recovered_sha256"] == manifest["recovered_sha256"]
    with pytest.raises(ValueError, match="不会被截断|不会截断|不会被|历史不会"):
        pipeline.import_recovered(client.app.state.engine, cohort_users=4, seed=42, max_events=100,
            chunk_size=100, source_path=path, recovery_manifest=manifest)
    assert storage.get_dataset(client.app.state.engine, "shortvideo")["version"] == second["version"]


@pytest.mark.parametrize("bad_kind", ["title", "feedback"])
def test_late_cross_chunk_unsafe_key_removes_prior_valid_rows(client, tmp_path, bad_kind):
    data = raw_rows(210)
    bad = data.iloc[0].copy()
    bad["source_line"] = "999"
    bad["title" if bad_kind == "title" else "watch_time"] = "x" * 600 if bad_kind == "title" else 99
    data = pd.concat([data, bad.to_frame().T], ignore_index=True)
    path, manifest = recovered_fixture(tmp_path, data)
    result = pipeline.import_recovered(client.app.state.engine, cohort_users=4, seed=42, max_events=1000,
        chunk_size=100, source_path=path, recovery_manifest=manifest)
    assert result["clean_rows"] == 209
    assert result["quarantine_rows"] == 2
    assert result["duplicates"] == 0
    assert "0" not in set(storage.read_behaviors(client.app.state.engine, "shortvideo").video_id)


def test_legacy_sqlite_migration_keeps_existing_records(tmp_path):
    path = tmp_path / "legacy.sqlite"
    with sqlite3.connect(path) as conn:
        conn.execute("CREATE TABLE behavior_log(id INTEGER PRIMARY KEY,dataset_id TEXT,user_id TEXT,video_id TEXT,category TEXT,watch_time REAL,duration REAL,watch_ratio REAL,liked BOOLEAN,commented BOOLEAN,shared BOOLEAN,period TEXT,event_time REAL,title TEXT,tags TEXT)")
        conn.execute("INSERT INTO behavior_log VALUES(1,'shortvideo','u','v','类',5,10,.5,1,0,0,'2022-09-16',1663300000,'标题','标签')")
    engine = storage.make_engine(f"sqlite:///{path}")
    frame = storage.read_behaviors(engine, "shortvideo")
    assert len(frame) == 1 and frame.iloc[0].title == "标题"
    assert frame.iloc[0].known_fields["liked"] is True
    assert frame.iloc[0].known_fields["followed"] is False
    engine.dispose()


def test_snapshot_reader_accepts_earlier_optional_schema():
    clean, _, _ = normalize(raw_rows(2), "shortvideo")
    older = pipeline.csv_frame(clean).drop(columns=["raw_click"])
    older["known_fields"] = older.known_fields.map(lambda value: json.dumps({key: flag for key, flag in json.loads(value).items() if key != "raw_click"}))
    restored = pipeline.deserialize(older)
    assert restored.raw_click.tolist() == ["", ""]
    assert restored.iloc[0].known_fields["liked"] is True
    assert restored.iloc[0].category_paths[0]["category_id"] == "36"


def test_recovery_provenance_binds_report_and_quarantine_files(tmp_path):
    (tmp_path / "manifest.json").write_text('{"status":"completed"}', encoding="utf-8")
    (tmp_path / "quarantine.jsonl").write_text('{"reason":"ambiguous"}\n', encoding="utf-8")
    evidence = pipeline.recovery_provenance({"recovered_sha256": "f" * 64}, tmp_path)
    assert evidence["recovered_sha256"] == "f" * 64
    assert evidence["recovery_manifest_sha256"] == pipeline.sha256_file(tmp_path / "manifest.json")
    assert evidence["quarantine_sha256"] == pipeline.sha256_file(tmp_path / "quarantine.jsonl")
