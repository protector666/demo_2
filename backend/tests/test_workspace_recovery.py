"""Exercise cross-file restore, fail-closed inventory checks and additive upgrades."""
from contextlib import closing
import json
import os
import sqlite3

import pytest
from fastapi.testclient import TestClient

from app import ingestion, storage
from app.main import create_app
from scripts import workspace_backup as backup
from scripts.inspect_migration import inspect_file


def test_schema_plan_is_read_only_and_upgrade_idempotent(tmp_path):
    file = tmp_path / "legacy.db"
    with closing(sqlite3.connect(file)) as db:
        db.execute("CREATE TABLE behavior_log (id INTEGER PRIMARY KEY, dataset_id TEXT, user_id TEXT, "
                   "video_id TEXT, watch_time REAL, period TEXT)")
        db.execute("INSERT INTO behavior_log VALUES (1,'shortvideo','user','video',1.5,'2022-09-17')")
        db.commit()
    before = file.read_bytes()
    plan = inspect_file(file)
    assert "category" in plan["add_behavior_columns"]
    assert "ix_behavior_source_category" in plan["create_indexes"]
    assert len(plan["create_tables"]) == 6 and file.read_bytes() == before
    for _ in range(2):
        storage.make_engine("sqlite:///" + str(file)).dispose()
        assert not any(inspect_file(file).values())
    with closing(sqlite3.connect(file)) as db:
        assert db.execute("SELECT user_id,watch_time,category FROM behavior_log").fetchall() == [("user", 1.5, None)]


@pytest.mark.parametrize("ddl", [
    "CREATE TABLE behavior_log (id TEXT, user_id TEXT)",
    "CREATE TABLE behavior_log (id INTEGER PRIMARY KEY, dataset_id TEXT)",
    "CREATE TABLE behavior_log (id INTEGER PRIMARY KEY, dataset_id TEXT, user_id TEXT, "
    "video_id TEXT, watch_time REAL, period TEXT); CREATE INDEX ix_behavior_source_user ON behavior_log(period)",
])
def test_invalid_migration_stops_before_writes(tmp_path, ddl):
    file = tmp_path / "unsupported.db"
    with closing(sqlite3.connect(file)) as db:
        db.executescript(ddl)
    before = file.read_bytes()
    with pytest.raises(ValueError, match="未执行迁移"):
        storage.make_engine("sqlite:///" + str(file))
    assert file.read_bytes() == before


@pytest.fixture
def populated(client, tmp_path, monkeypatch):
    monkeypatch.setenv("PULSELENS_REPORT_ROOT", str(tmp_path / "report-receipts"))
    with closing(sqlite3.connect(tmp_path / "test.db")) as db, closing(sqlite3.connect(tmp_path / "pulselens.db")) as dest:
        response = client.get("/api/reports/export", params=dict(kind="behaviors", format="csv"))
        assert response.status_code == 200
        preview = client.get("/api/change-analysis").json()
        report = client.post("/api/analysis-reports", json=dict(
            title="恢复", template="brief", expected=preview["fingerprint"]))
        assert report.status_code == 201
        db.backup(dest)
    return report.json()["id"]


def test_complete_restore_and_readback(tmp_path, populated, monkeypatch):
    source, package, restored = tmp_path, tmp_path.parent / (tmp_path.name + "-pkg"), tmp_path / "restored"
    summary = backup.create(source, package)
    assert summary["analyses"] == summary["receipts"] == summary["snapshots"] == 1
    csv = next(source.glob("versions/*/*/data.csv"))
    relative = csv.relative_to(source)
    # A transfer through another file system can preserve all bytes but reset modification times.
    os.utime(package / "data" / relative, (1_600_000_000, 1_600_000_000))
    assert backup.verify(package, summary["sha256"]) == summary
    assert backup.verify(package, summary["sha256"], restored) == summary
    assert (restored / relative).stat().st_mtime_ns == csv.stat().st_mtime_ns
    monkeypatch.setenv("PULSELENS_VERSION_ROOT", str(restored / "versions"))
    monkeypatch.setenv("PULSELENS_REPORT_ROOT", str(restored / "report-receipts"))
    with TestClient(create_app("sqlite:///" + str(restored / "pulselens.db"))) as client:
        assert client.get("/api/reports").json()[0]["settings"]["kind"] == "behaviors"
        result = client.get(f"/api/analysis-reports/{populated}/verify?dataset_id=shortvideo")
        assert all(result.json()["checks"].values())
    with pytest.raises(ValueError, match="must not exist"):
        backup.verify(package, summary["sha256"], restored)


def test_restore_never_publishes_damaged_bundle(tmp_path, populated):
    package = tmp_path.parent / (tmp_path.name + "-pkg")
    dest = tmp_path / "restored"
    summary = backup.create(tmp_path, package)
    with pytest.raises(ValueError, match="Wrong backup"):
        backup.verify(package, "0" * 64, dest)
    extra = package / "data" / "studies"
    extra.mkdir()
    (extra / "unexpected").write_bytes(b"added")
    with pytest.raises(ValueError, match="file set"):
        backup.verify(package, summary["sha256"], dest)
    (extra / "unexpected").unlink()
    next(package.glob("data/versions/*/*/data.csv")).write_bytes(b"invalid")
    with pytest.raises(ValueError, match="bytes differ"):
        backup.verify(package, summary["sha256"], dest)
    assert not dest.exists()


@pytest.mark.parametrize("file", ["versions/*/*/data.csv", "report-receipts/*.json",
                                  "report-receipts/analysis-v1/*/*.json"])
def test_missing_or_corrupt_evidence_not_resealed(tmp_path, populated, file):
    package = tmp_path.parent / (tmp_path.name + "-pkg")
    target = next(tmp_path.glob(file))
    if "analysis-v1" in file:
        target.write_text(json.dumps({"schema": 1, "analysis": {"source": {"dataset_id": "shortvideo"}}}))
    else:
        target.unlink()
    with pytest.raises(ValueError):
        backup.create(tmp_path, package)
    assert not package.exists()


def test_invalid_destination_and_model_bytes(tmp_path, populated):
    with pytest.raises(ValueError, match="inside"):
        backup.create(tmp_path, tmp_path / "bundle")
    folder = tmp_path / "experiments" / ("a" * 32)
    folder.mkdir(parents=True)
    model = folder / "model.npz"
    model.write_bytes(b"model")
    artifact = folder / "artifact.json"
    artifact.write_text(json.dumps(dict(experiment=dict(id=folder.name), files=[
        dict(name=model.name, bytes=5, sha256=backup.sha256(model))])))
    with closing(sqlite3.connect(tmp_path / "pulselens.db")) as db:
        db.execute("INSERT INTO model_experiment(id,config) VALUES(?,?)",
                   (folder.name, json.dumps(dict(artifact=dict(sha256=backup.sha256(artifact))))))
        db.commit()
    model.write_bytes(b"wrong")
    with pytest.raises(ValueError, match="Model or study"):
        backup.create(tmp_path, tmp_path.parent / (tmp_path.name + "-pkg"))


def test_portable_category_dictionary_requires_audited_bytes(tmp_path, populated, monkeypatch):
    catalog = tmp_path / "catalog.json"
    monkeypatch.setattr(backup, "CATALOG", catalog)
    dictionary = tmp_path / "original.csv"
    dictionary.write_bytes(b"audited")
    catalog.write_text(json.dumps({"inputs": {"categories": {"sha256": backup.sha256(dictionary)}}}))
    package = tmp_path.parent / (tmp_path.name + "-pkg")
    summary = backup.create(tmp_path, package, dictionary)
    dest = tmp_path / "restored"
    backup.verify(package, summary["sha256"], dest)
    file = dest / backup.TAXONOMY
    assert ingestion.category_source_path(dictionary, file, catalog) == dictionary
    dictionary.unlink()
    assert ingestion.category_source_path(dictionary, file, catalog) == file
    file.write_bytes(b"unexpected")
    assert ingestion.category_source_path(dictionary, file, catalog) == dictionary
    with pytest.raises(ValueError, match="audited catalog"):
        backup.create(tmp_path, package.with_name(package.name + "-second"), file)
