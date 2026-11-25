import hashlib
import io
import json
import math
import struct
import zipfile
from pathlib import Path

import pytest
from sqlalchemy import JSON, create_engine, func, null, select, text
from sqlalchemy.exc import SQLAlchemyError

from app import database_transfer as transfer, storage


def sqlite_url(path):
    return "sqlite:///" + str(path)


@pytest.fixture
def source(tmp_path):
    path = tmp_path / "source.sqlite"
    engine = create_engine(sqlite_url(path))
    storage.metadata.create_all(engine)
    with engine.begin() as connection:
        connection.execute(storage.datasets.insert(), [
            {"id": "shortvideo", "name": "中文🧪", "rows": 2, "capabilities": {"z": False, "a": [None, 3]}, "quality": JSON.NULL},
            {"id": "vk_lsvd", "name": "VK", "rows": 0, "capabilities": {}, "quality": {}},
        ])
        connection.execute(storage.datasets.update().where(storage.datasets.c.id == "vk_lsvd").values(quality=null()))
        connection.execute(storage.behaviors.insert(), [
            {"id": 1, "dataset_id": "shortvideo", "user_id": "用户🧪", "video_id": "007",
             "event_time": 1663300000.123456, "watch_time": math.nextafter(3.0, 4.0), "duration": 57.2135,
             "watch_ratio": 0.05243443472208764, "liked": True, "title": "=标题\x00🧪", "category_ids": ["z", "a"],
             "known_fields": {"liked": True, "commented": False}},
            {"id": 2, "dataset_id": "shortvideo", "user_id": "other", "video_id": "008",
             "event_time": 1663300001.9999998, "watch_time": 0.0, "duration": 1.0,
             "watch_ratio": 0.0, "liked": None, "title": "normal", "category_ids": JSON.NULL,
             "known_fields": {}},
        ])
        connection.execute(storage.behaviors.update().where(storage.behaviors.c.id == 1).values(category_paths=null()))
        connection.execute(storage.experiments.insert().values(id="a" * 32, config={"seed": 42}, metrics={"ndcg": 0.12345678901234567}, logs=JSON.NULL))
        connection.execute(storage.studies.insert().values(id="b" * 32, summary={"manifest_sha256": "c" * 64}, manifest_sha256="c" * 64))
        connection.execute(storage.versions.insert().values(dataset_id="shortvideo", version="v2-test", manifest={"snapshot_sha256": "d" * 64}))
        connection.execute(storage.reports.insert().values(id="e" * 32, name="report.xlsx", row_count=2))
        connection.execute(storage.experiment_jobs.insert().values(id="f" * 32, status="completed", config={"seed": 42}, cancel_requested=False))
    engine.dispose()
    return path


def target(tmp_path, name="pulselens_restored"):
    path = tmp_path / (name + ".sqlite")
    return path, sqlite_url(path), name


def rewrite_backup(receipt, tmp_path, change):
    with zipfile.ZipFile(receipt["path"]) as archive:
        files = {name: archive.read(name) for name in archive.namelist()}
    change(files)
    path = tmp_path / "changed.zip"
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, payload in files.items():
            archive.writestr(name, payload)
    return path, hashlib.sha256(path.read_bytes()).hexdigest()


def test_roundtrip_preserves_every_table_json_nulls_unicode_and_float64(source, tmp_path):
    original_bytes = hashlib.sha256(source.read_bytes()).hexdigest()
    snapshot = transfer.snapshot_digest(sqlite_url(source))
    receipt = transfer.backup(sqlite_url(source), tmp_path / "backup.zip")
    assert receipt["source_snapshot"] == snapshot
    destination, url, name = target(tmp_path)
    result = transfer.restore(receipt["path"], receipt["sha256"], url, name, batch_size=1)
    assert result["source_snapshot"] == result["target_snapshot"] == snapshot
    assert result["row_counts"] == {"dataset_info": 2, "behavior_log": 2, "model_experiment": 1,
                                    "research_study": 1, "dataset_version": 1, "experiment_job": 1, "report_record": 1}
    assert transfer.snapshot_digest(url) == snapshot
    assert hashlib.sha256(source.read_bytes()).hexdigest() == original_bytes
    engine = create_engine(url)
    with engine.connect() as connection:
        actual = connection.execute(text("SELECT id, quality IS NULL, json_type(quality) FROM dataset_info ORDER BY id")).all()
        assert actual == [("shortvideo", 0, "null"), ("vk_lsvd", 1, None)]
        watch, epoch, title = connection.execute(select(storage.behaviors.c.watch_time, storage.behaviors.c.event_time,
                                                        storage.behaviors.c.title).where(storage.behaviors.c.id == 1)).one()
        assert watch == math.nextafter(3.0, 4.0) and epoch == 1663300000.123456 and title == "=标题\x00🧪"
    engine.dispose()


def test_restore_refuses_nonempty_target_without_modifying_it(source, tmp_path):
    receipt = transfer.backup(sqlite_url(source), tmp_path / "backup.zip")
    _, url, name = target(tmp_path)
    transfer.restore(receipt["path"], receipt["sha256"], url, name)
    before = transfer.snapshot_digest(url)
    with pytest.raises(transfer.TransferError, match="not empty"):
        transfer.restore(receipt["path"], receipt["sha256"], url, name)
    assert transfer.snapshot_digest(url) == before


def test_rollback_after_partial_batches_leaves_only_empty_schema(source, tmp_path):
    receipt = transfer.backup(sqlite_url(source), tmp_path / "backup.zip")
    _, url, name = target(tmp_path)
    def interrupt(table, index, rows):
        if table == "behavior_log" and index == 1:
            raise RuntimeError("injected failure")
    with pytest.raises(transfer.TransferError, match="rolled back"):
        transfer.restore(receipt["path"], receipt["sha256"], url, name, batch_size=1, _before_batch=interrupt)
    empty = transfer.snapshot_digest(url)
    assert all(item["rows"] == 0 for item in empty["tables"].values())


def test_tampered_archive_is_rejected_before_target_is_created(source, tmp_path):
    receipt = transfer.backup(sqlite_url(source), tmp_path / "backup.zip")
    changed, _ = rewrite_backup(receipt, tmp_path, lambda files: files.update({"behavior_log.jsonl": b"tampered\n"}))
    path, url, name = target(tmp_path)
    with pytest.raises(transfer.TransferError, match="archive SHA256"):
        transfer.restore(changed, receipt["sha256"], url, name)
    assert not path.exists()


def test_internal_table_tamper_with_updated_archive_sha_is_still_rejected(source, tmp_path):
    receipt = transfer.backup(sqlite_url(source), tmp_path / "backup.zip")
    changed, sha = rewrite_backup(receipt, tmp_path, lambda files: files.update({"report_record.jsonl": b""}))
    path, url, name = target(tmp_path)
    with pytest.raises(transfer.TransferError, match="checksum differs"):
        transfer.restore(changed, sha, url, name)
    assert not path.exists()


@pytest.mark.parametrize("extra", ["../outside.json", "unexpected.jsonl"])
def test_unexpected_zip_members_rejected_before_any_target_connection(source, tmp_path, extra):
    receipt = transfer.backup(sqlite_url(source), tmp_path / "backup.zip")
    changed, sha = rewrite_backup(receipt, tmp_path, lambda files: files.update({extra: b"extra"}))
    path, url, name = target(tmp_path)
    with pytest.raises(transfer.TransferError, match="members"):
        transfer.restore(changed, sha, url, name)
    assert not path.exists()


def test_duplicate_zip_members_are_rejected(source, tmp_path):
    receipt = transfer.backup(sqlite_url(source), tmp_path / "backup.zip")
    with zipfile.ZipFile(receipt["path"], "a") as archive:
        with pytest.warns(UserWarning):
            archive.writestr("manifest.json", b"{}")
    sha = hashlib.sha256(Path(receipt["path"]).read_bytes()).hexdigest()
    path, url, name = target(tmp_path)
    with pytest.raises(transfer.TransferError, match="duplicate"):
        transfer.restore(receipt["path"], sha, url, name)
    assert not path.exists()


def test_backup_never_overwrites_output_and_does_not_create_missing_source(source, tmp_path):
    output = tmp_path / "backup.zip"
    transfer.backup(sqlite_url(source), output)
    before = output.read_bytes()
    with pytest.raises(transfer.TransferError, match="already exists"):
        transfer.backup(sqlite_url(source), output)
    assert output.read_bytes() == before
    absent = tmp_path / "missing.sqlite"
    with pytest.raises(transfer.TransferError, match="does not exist"):
        transfer.backup(sqlite_url(absent), tmp_path / "absent.zip")
    assert not absent.exists()


def test_running_jobs_and_unknown_source_tables_are_rejected(source, tmp_path):
    engine = create_engine(sqlite_url(source))
    with engine.begin() as connection:
        connection.execute(storage.experiment_jobs.update().values(status="running"))
    with pytest.raises(transfer.TransferError, match="running jobs"):
        transfer.backup(sqlite_url(source), tmp_path / "busy.zip")
    with engine.begin() as connection:
        connection.execute(storage.experiment_jobs.update().values(status="completed"))
        connection.exec_driver_sql("CREATE TABLE unrelated (id INTEGER)")
    with pytest.raises(transfer.TransferError, match="outside"):
        transfer.backup(sqlite_url(source), tmp_path / "unknown.zip")
    engine.dispose()


@pytest.mark.parametrize("name", ["pulselens", "mysql", "pulselens_wrong", "pulselens_bad-name", "../pulselens_outside"])
def test_target_namespace_and_exact_name_are_required(source, tmp_path, name):
    receipt = transfer.backup(sqlite_url(source), tmp_path / "backup.zip")
    path, url, _ = target(tmp_path)
    with pytest.raises(transfer.TransferError, match="namespace|match"):
        transfer.restore(receipt["path"], receipt["sha256"], url, name)
    assert not path.exists()


def test_unknown_target_table_is_not_overwritten(source, tmp_path):
    receipt = transfer.backup(sqlite_url(source), tmp_path / "backup.zip")
    path, url, name = target(tmp_path)
    engine = create_engine(url)
    with engine.begin() as connection:
        connection.exec_driver_sql("CREATE TABLE unrelated (id INTEGER)")
        connection.exec_driver_sql("INSERT INTO unrelated VALUES (7)")
    with pytest.raises(transfer.TransferError, match="outside"):
        transfer.restore(receipt["path"], receipt["sha256"], url, name)
    with engine.connect() as connection:
        assert connection.exec_driver_sql("SELECT id FROM unrelated").all() == [(7,)]
    engine.dispose()


def test_driver_error_does_not_expose_connection_secret(source, tmp_path, monkeypatch):
    receipt = transfer.backup(sqlite_url(source), tmp_path / "backup.zip")
    def fail(*args, **kwargs):
        raise SQLAlchemyError("mysql+pymysql://root:do-not-print-this@localhost/pulselens_restored")
    monkeypatch.setattr(transfer, "create_engine", fail)
    with pytest.raises(transfer.TransferError) as failure:
        transfer.restore(receipt["path"], receipt["sha256"], "mysql+pymysql://root:do-not-print-this@localhost/pulselens_restored", "pulselens_restored")
    assert "do-not-print-this" not in str(failure.value)


def test_record_validation_rejects_boolean_as_int_nonfinite_floats_and_null_mask():
    table = storage.behaviors
    base = {"values": [None] * len(table.columns), "json_sql_nulls": []}
    columns = list(table.columns.keys())
    base["values"][columns.index("id")] = 1
    base["values"][columns.index("dataset_id")] = "shortvideo"
    for key, value in [("id", True), ("watch_time", math.inf), ("liked", 1)]:
        record = json.loads(json.dumps(base))
        record["values"][columns.index(key)] = value
        with pytest.raises(transfer.TransferError):
            transfer._validate_record(table, record)
    base["json_sql_nulls"] = [columns.index("watch_time")]
    with pytest.raises(transfer.TransferError, match="null mask"):
        transfer._validate_record(table, base)


def test_snapshot_uses_json_semantics_instead_of_text_key_order(source):
    before = transfer.snapshot_digest(sqlite_url(source))
    engine = create_engine(sqlite_url(source))
    with engine.begin() as connection:
        connection.execute(text("UPDATE dataset_info SET capabilities=:value WHERE id='shortvideo'"),
                           {"value": '{ "a" : [null,3], "z" : false }'})
    engine.dispose()
    assert transfer.snapshot_digest(sqlite_url(source)) == before


def test_readonly_snapshot_connection_rejects_mutation(source, monkeypatch):
    before = hashlib.sha256(source.read_bytes()).hexdigest()
    def mutate(connection):
        connection.exec_driver_sql("DELETE FROM dataset_info")
    monkeypatch.setattr(transfer, "_connection_snapshot", mutate)
    with pytest.raises(transfer.TransferError, match="read failed"):
        transfer.snapshot_digest(sqlite_url(source))
    assert hashlib.sha256(source.read_bytes()).hexdigest() == before


def test_source_failure_never_leaves_published_backup(source, tmp_path, monkeypatch):
    original = transfer._records
    def interrupt(connection, table):
        if table.name == "behavior_log":
            raise transfer.TransferError("injected read failure")
        yield from original(connection, table)
    monkeypatch.setattr(transfer, "_records", interrupt)
    output = tmp_path / "backup.zip"
    with pytest.raises(transfer.TransferError, match="read failure"):
        transfer.backup(sqlite_url(source), output)
    assert not output.exists()
    assert not list(tmp_path.glob(".database-*"))


def test_concurrent_backup_output_is_preserved(source, tmp_path, monkeypatch):
    output = tmp_path / "backup.zip"
    def appeared(path, other):
        path.write_bytes(b"other operator backup")
        raise FileExistsError("appeared concurrently")
    monkeypatch.setattr(Path, "hardlink_to", appeared)
    with pytest.raises(transfer.TransferError, match="not overwritten"):
        transfer.backup(sqlite_url(source), output)
    assert output.read_bytes() == b"other operator backup"
    assert not list(tmp_path.glob(".database-*"))


def test_loss_of_float64_precision_is_detected_and_all_rows_roll_back(source, tmp_path):
    receipt = transfer.backup(sqlite_url(source), tmp_path / "backup.zip")
    _, url, name = target(tmp_path)
    def round_to_binary32(table, index, rows):
        if table == "behavior_log":
            for row in rows:
                row["event_time"] = struct.unpack("f", struct.pack("f", row["event_time"]))[0]
    with pytest.raises(transfer.TransferError, match="semantic snapshot differs"):
        transfer.restore(receipt["path"], receipt["sha256"], url, name, _before_batch=round_to_binary32)
    assert all(table["rows"] == 0 for table in transfer.snapshot_digest(url)["tables"].values())


def test_duplicate_primary_key_rejected_during_preflight(source, tmp_path):
    receipt = transfer.backup(sqlite_url(source), tmp_path / "backup.zip")
    def duplicate(files):
        lines = files["behavior_log.jsonl"].splitlines(keepends=True)
        files["behavior_log.jsonl"] = lines[0] + lines[0]
    changed, sha = rewrite_backup(receipt, tmp_path, duplicate)
    path, url, name = target(tmp_path)
    with pytest.raises(transfer.TransferError, match="duplicated or not ordered"):
        transfer.restore(changed, sha, url, name)
    assert not path.exists()


def test_manifest_self_consistent_table_checksum_does_not_replace_snapshot(source, tmp_path):
    receipt = transfer.backup(sqlite_url(source), tmp_path / "backup.zip")
    def update_only_inner_checksum(files):
        record = json.loads(files["report_record.jsonl"])
        index = list(storage.reports.columns.keys()).index("name")
        record["values"][index] = "changed.xlsx"
        files["report_record.jsonl"] = transfer._canonical(record) + b"\n"
        manifest = json.loads(files["manifest.json"])
        entry = next(value for value in manifest["tables"] if value["name"] == "report_record")
        entry["sha256"] = hashlib.sha256(files["report_record.jsonl"]).hexdigest()
        entry["bytes"] = len(files["report_record.jsonl"])
        files["manifest.json"] = transfer._canonical(manifest)
    changed, sha = rewrite_backup(receipt, tmp_path, update_only_inner_checksum)
    path, url, name = target(tmp_path)
    with pytest.raises(transfer.TransferError, match="semantic snapshot differs"):
        transfer.restore(changed, sha, url, name)
    assert not path.exists()


def test_standard_uppercase_sha_receipt_is_accepted(source, tmp_path):
    receipt = transfer.backup(sqlite_url(source), tmp_path / "backup.zip")
    _, url, name = target(tmp_path)
    assert transfer.restore(receipt["path"], receipt["sha256"].upper(), url, name)["status"] == "passed"


def test_target_view_is_not_accepted_as_an_empty_database(source, tmp_path):
    receipt = transfer.backup(sqlite_url(source), tmp_path / "backup.zip")
    _, url, name = target(tmp_path)
    engine = create_engine(url)
    with engine.begin() as connection:
        connection.exec_driver_sql("CREATE VIEW external_reference AS SELECT 1 AS id")
    engine.dispose()
    with pytest.raises(transfer.TransferError, match="views outside"):
        transfer.restore(receipt["path"], receipt["sha256"], url, name)
