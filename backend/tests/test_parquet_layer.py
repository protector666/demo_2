import csv
import json
from pathlib import Path

import pandas as pd
import pyarrow.dataset as ds
import pytest

from app import category_analysis, ingestion, parquet_build as build, parquet_layer as layer


@pytest.fixture
def parquet_source(tmp_path, monkeypatch):
    monkeypatch.setenv("PULSELENS_ANALYSIS_ROOT", str(tmp_path / "analysis"))
    folder = tmp_path / "recovery"
    folder.mkdir()
    rows = [{"user_id": "u", "pid": str(i), "exposed_time": str(1663257600 + i), "watch_time": "5", "duration": "10",
        "cvm_like": "True", "comment": "", "category_id": "1", "category_level": "1", "parent_id": "1", "root_id": "1",
        "title": "正常", "p_date": "2022-09-15", "p_hour": "0", "source_line": str(i + 2),
        "source_byte_offset": str(i * 100), "source_byte_length": "100", "source_raw_sha256": "f" * 64} for i in range(110)]
    rows.append({**rows[0], "category_id": "2", "root_id": "2", "source_line": "112"})
    rows.append({**rows[1], "cvm_like": "False", "source_line": "113"})  # Cross-block conflict quarantines both.
    rows.append({**rows[2], "title": "unsafe\nmultiline", "source_line": "114"})
    rows.append({**rows[3], "watch_time": "-1", "source_line": "115"})  # Invalid row; valid same-key row survives.
    original = tmp_path / "original.csv"
    taxonomy = tmp_path / "taxonomy.csv"
    taxonomy.write_text("category_id,category_level,root_id,category_name_cn\n1,1,1,生活\n2,1,2,科技\n", encoding="utf-8")
    with (folder / "recovered.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    original.write_bytes((folder / "recovered.csv").read_bytes())
    (folder / "quarantine.jsonl").write_text('{"source_line":999,"reason":"original quarantine"}\n', encoding="utf-8")
    manifest = {"status": "completed", "row_count": len(rows), "source_sha256": build.digest(original),
        "outputs": {"quarantine_sha256": build.digest(folder / "quarantine.jsonl")},
        "recovered_sha256": build.digest(folder / "recovered.csv"), "counts": {"quarantined_rows": 1}, "unique_events": 110}
    (folder / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    monkeypatch.setattr(category_analysis, "root_taxonomy", lambda: ({"1": "生活", "2": "科技"}, build.digest(taxonomy)))
    return {"recovery": folder, "original": original, "taxonomy": taxonomy, "chunk_rows": 100}, rows


def test_complete_event_sort_preserves_cross_block_labels_conflicts_and_raw_provenance(parquet_source):
    args, rows = parquet_source
    result = build.build(**args)
    folder, manifest = layer.load(result["version"])
    events = [row for batch in layer.batches(result["version"], batch_rows=7) for row in batch.to_pylist()]
    by_video = {row["video_id"]: row for row in events}
    assert result["counts"]["expanded_rows"] == len(rows)
    assert result["counts"]["events"] == 108  # Conflict and unsafe-title keys both removed.
    assert result["counts"]["rejected_expanded_rows"] == 5
    assert result["counts"]["duplicates"] == 1
    assert json.loads(by_video["0"]["root_ids"]) == ["1", "2"]
    assert json.loads(by_video["0"]["source_row_ids"]) == ["112", "2"]
    assert "1" not in by_video and "2" not in by_video and "3" in by_video
    assert json.loads(by_video["0"]["known_fields"])["commented"] is False
    assert by_video["0"]["period"] == "2022-09-16" and by_video["0"]["raw_p_date"] == "2022-09-15"
    assert "date_epoch_mismatch" in json.loads(by_video["0"]["quality_flags"])
    files = [str(folder / item["path"]) for item in manifest["files"] if item["path"].startswith("expanded/")]
    expanded = ds.dataset(files, format="parquet").to_table().to_pylist()
    assert len(expanded) == len(rows)
    first = next(row for row in expanded if row["recovered_row"] == 1)
    assert {key: first[key] for key in rows[0]} == rows[0]
    assert (folder / "source-quarantine.jsonl").read_bytes() == (args["recovery"] / "quarantine.jsonl").read_bytes()
    assert not (folder / "sort.sqlite").exists()
    assert all(build.digest(folder / item["path"]) == item["sha256"] for item in manifest["files"])
    assert result["peak_buffer_rows"] <= 102 and result["peak_event_rows"] == 2
    assert layer.status()["freshness_mode"] == "output_metadata_only"


def test_query_denominators_filters_conservation_and_empty_results(parquet_source):
    args, _ = parquet_source
    result = build.build(**args)
    payload = layer.query(result["version"])
    assert payload["summary"]["events"] == 108
    assert payload["summary"]["membership_count"] == 109
    assert payload["summary"]["contribution_sum"] == 108
    assert payload["feedback"]["commented"] == {"known": 0, "positive": 0, "unknown": 108, "rate": None}
    assert payload["feedback"]["liked"]["known"] == 108
    assert layer.query(result["version"], start="2099-01-01")["summary"]["events"] == 0
    assert layer.query(result["version"], category="不存在")["summary"]["avg_watch_time"] is None
    assert layer.query(result["version"], users=[])["summary"]["events"] == 0
    with pytest.raises(ValueError, match="精确去重集合"):
        layer.query(result["version"], max_unique=2)
    with pytest.raises(ValueError):
        list(layer.batches(result["version"], start="2022-09-20", end="2022-09-10"))


def test_failed_build_never_publishes_and_never_overwrites(parquet_source):
    args, _ = parquet_source
    result = build.build(**args)
    before = layer.load()[0].joinpath("manifest.json").read_bytes()
    with pytest.raises(ValueError, match="禁止覆盖"):
        build.build(**args)
    assert layer.load()[0].joinpath("manifest.json").read_bytes() == before
    with pytest.raises(ValueError, match="预算"):
        build.build(**{**args, "max_records": 1})
    assert layer.load()[1]["version"] == result["version"]
    args["original"].write_text("changed", encoding="utf-8")
    with pytest.raises(ValueError, match="不一致"):
        build.build(**args)


def test_hash_tampering_and_manifest_path_escape_are_rejected(parquet_source):
    args, _ = parquet_source
    result = build.build(**args)
    folder, manifest = layer.load(result["version"])
    entry = next(item for item in manifest["files"] if item["path"].startswith("events/"))
    path = folder / entry["path"]
    raw = bytearray(path.read_bytes()); raw[20] ^= 1; path.write_bytes(raw)
    with pytest.raises(ValueError, match="SHA256"):
        list(layer.batches(result["version"]))
    with pytest.raises(ValueError):
        layer.member(folder, {"path": "../outside", "bytes": 10})
    with pytest.raises(ValueError):
        layer.load("../outside")


def test_large_event_budget_stops_whole_build(parquet_source):
    args, rows = parquet_source
    path = args["recovery"] / "recovered.csv"
    extra = [{**rows[0], "source_line": str(i + 200)} for i in range(101)]
    with path.open("a", encoding="utf-8", newline="") as stream:
        csv.DictWriter(stream, fieldnames=list(rows[0])).writerows(extra)
    manifest_path = args["recovery"] / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest.update(row_count=len(rows) + len(extra), recovered_sha256=build.digest(path))
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(ValueError, match="单事件"):
        build.build(**args, max_group_rows=100)
    assert not layer.status()["available"]
    assert list((build.analysis_root() / "shortvideo").glob(".parquet-*/FAILED.json"))


def test_mid_build_input_change_stops_publication(parquet_source):
    args, _ = parquet_source
    def change(value):
        if value["phase"] == "disk_sort":
            args["original"].write_text("changed during build", encoding="utf-8")
    with pytest.raises(ValueError, match="构建期间"):
        build.build(**args, progress=change)
    assert not layer.status()["available"]


def test_readonly_api_capability_version_filters_and_report_history(parquet_source, client):
    from sqlalchemy import select
    from app import storage
    args, _ = parquet_source
    version = build.build(**args)["version"]
    with client.app.state.engine.connect() as connection:
        before = list(connection.execute(select(storage.reports)).mappings())
    assert client.get('/api/analysis/parquet/status').json()['available']
    assert client.get('/api/analysis/parquet/query', params={'version':version}).json()['summary']['events'] == 108
    assert client.get('/api/analysis/parquet/query', params={'start':'2099-01-01'}).json()['summary']['events'] == 0
    for path in ('status', 'query'):
        assert client.get('/api/analysis/parquet/'+path, params={'dataset_id':'vk_lsvd'}).status_code == 422
    assert client.get('/api/analysis/parquet/query?start=2022-09-20&end=2022-09-10').status_code == 422
    assert client.get('/api/analysis/parquet/query?version=../../x').status_code == 422
    with client.app.state.engine.connect() as connection:
        assert list(connection.execute(select(storage.reports)).mappings()) == before


def test_projection_matches_full_scan_with_tiny_batches(parquet_source, monkeypatch):
    args, _ = parquet_source
    version = build.build(**args)["version"]
    expected = layer.query(version, threshold=.5)
    original = layer.batches

    def tiny(*args, **kwargs):
        assert "title" not in kwargs["columns"] and "source_row_ids" not in kwargs["columns"]
        kwargs["batch_rows"] = 3
        yield from original(*args, **kwargs)

    monkeypatch.setattr(layer, "batches", tiny)
    assert layer.query(version, threshold=.5) == expected
    assert expected["summary"]["videos"] == 108
    assert expected["summary"]["completion_rate"] == 1
