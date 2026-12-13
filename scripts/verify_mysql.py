"""Verify the private MySQL copy; --exercise requires three empty test databases.

The default mode only reads the migrated database and selected local APIs.
Credentials are consumed from mysql_local's owner-private configuration, never
printed or embedded in the verification report. SQLite remains the default app.
"""
import argparse
import hashlib
import io
import json
import sqlite3
import struct
import sys
import time
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import create_engine, func, inspect, select, text

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app import database_transfer as transfer, evaluation, storage
from app.workbench import VERSION
import mysql_local
from verify_acceptance import Acceptance, LocalClient, TABLES, RELEASE_TABLES, connect_readonly, table_digest


def require(condition, message):
    if not condition:
        raise ValueError(message)


def release_baseline():
    baseline = json.loads((ROOT / "docs/release-baseline.json").read_text(encoding="utf8"))
    require(baseline["schema"] == "pulselens-release-acceptance-v1", "unsupported release baseline")
    return baseline


def validate_output(path):
    path = Path(path).resolve()
    require(path.suffix.lower() == ".json", "Verification output must be a JSON report.")
    docs = (ROOT / "docs").resolve()
    scratch = (ROOT / ".runtime/mysql-reports").resolve()
    require(path.is_relative_to(docs) or path.is_relative_to(scratch),
            "Write verification reports under docs or .runtime/mysql-reports, never database/config/source directories.")
    baseline_path = ROOT / "docs/release-baseline.json"
    baseline = json.loads(baseline_path.read_text(encoding="utf8"))
    protected = {baseline_path.resolve()}
    protected.update((ROOT / item["path"]).resolve() for item in baseline["files"])
    require(path not in protected, "Output would overwrite a pinned release input.")
    mutable = {docs / "mysql-verification.json", docs / "mysql-runtime-verification.json"}
    require(not path.exists() or path in mutable or path.is_relative_to(scratch),
            "Output exists and is not a designated latest verification report.")
    return path


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def sqlite_state():
    with connect_readonly(ROOT / "backend/data/pulselens.db") as connection:
        return {table: table_digest(connection, table) for table in TABLES}


def engine(database):
    return create_engine(mysql_local.config_url(database), pool_pre_ping=True, hide_parameters=True)


def count_rows(database):
    target = engine(database)
    try:
        with target.connect() as connection:
            names = set(inspect(connection).get_table_names())
            return {table.name: int(connection.execute(select(func.count()).select_from(table)).scalar_one())
                    for table in storage.metadata.tables.values() if table.name in names}
    finally:
        target.dispose()


def numeric_fidelity(database):
    """Independent IEEE64 comparison, not the transfer module's JSON hash."""
    target = engine(database)
    checked, changed_epoch, original_times, rounded_times, largest_shift = {}, 0, set(), set(), 0.0
    try:
        with connect_readonly(ROOT / "backend/data/pulselens.db") as source, target.connect() as connection:
            for table in storage.metadata.tables.values():
                numeric = [column for column in table.columns if isinstance(column.type, storage.Float)]
                if not numeric:
                    continue
                keys = list(table.primary_key.columns)
                columns = keys + numeric
                src = source.execute("SELECT " + ",".join('"' + c.name + '"' for c in columns) +
                                     ' FROM "' + table.name + '" ORDER BY ' + ",".join('"' + c.name + '"' for c in keys))
                dst = connection.execute(select(*columns).order_by(*keys))
                count, cells, nulls = 0, 0, 0
                for source_row, target_row in zip(src, dst, strict=True):
                    require(tuple(source_row[:len(keys)]) == tuple(target_row[:len(keys)]), "numeric comparison primary keys differ")
                    for offset, column in enumerate(numeric, start=len(keys)):
                        left, right = source_row[offset], target_row[offset]
                        require((left is None) == (right is None), "numeric NULL changed")
                        if left is None:
                            nulls += 1
                            continue
                        require(struct.pack("!d", left) == struct.pack("!d", right), "binary64 value changed")
                        cells += 1
                        if table.name == "behavior_log" and column.name == "event_time":
                            rounded = struct.unpack("!f", struct.pack("!f", left))[0]
                            changed_epoch += int(rounded != left)
                            largest_shift = max(largest_shift, abs(rounded - left))
                            original_times.add(left)
                            rounded_times.add(rounded)
                    count += 1
                checked[table.name] = {"rows": count, "columns": [c.name for c in numeric],
                                       "exact_binary64_cells": cells, "null_cells": nulls}
    finally:
        target.dispose()
    return {"status": "passed", "tables": checked, "single_precision_counterexample": {
        "changed_event_times": changed_epoch, "max_shift_seconds": largest_shift,
        "distinct_original_times": len(original_times), "distinct_float32_times": len(rounded_times)}}


def protocol_fidelity(database):
    target = engine(database)
    try:
        dataset = storage.get_dataset(target, "shortvideo")
        with target.connect() as connection:
            manifest = connection.execute(select(storage.versions.c.manifest).where(
                storage.versions.c.dataset_id == "shortvideo", storage.versions.c.version == dataset["version"])).scalar_one()
        dataset = {**dataset, "snapshot_sha256": manifest["snapshot_sha256"]}
        frame = storage.read_behaviors(target, "shortvideo")
        plan = evaluation.prepare_protocol(frame, dataset)
        require(plan.fingerprint == "690793b0b1b3dfb9140023daf3fe8fa5aaa586f53fccf341892d58a6e9ad2005",
                "MySQL input changed the frozen evaluation protocol")
        return {"status": "passed", "fingerprint": plan.fingerprint, "counts": plan.protocol["counts"],
                "scope": "Protocol construction only; no model fitting, ranking or bootstrap rerun."}
    finally:
        target.dispose()


def exercise(directory):
    require(not directory.exists(), "Exercise output already exists; do not overwrite historical verification.")
    directory.mkdir(parents=True, mode=0o700)
    for database in mysql_local.DATABASES:
        require(not any(count_rows(database).values()), "Exercise requires empty dedicated databases; use read-only mode for existing copies.")
    source = "sqlite:///" + str(ROOT / "backend/data/pulselens.db")
    receipt = transfer.backup(source, directory / "sqlite-snapshot.zip")
    (directory / "sqlite-snapshot.receipt.json").write_text(json.dumps(receipt, ensure_ascii=False, indent=2), encoding="utf8")
    migrated = transfer.restore(Path(receipt["path"]), receipt["sha256"], mysql_local.config_url("pulselens_verify"), "pulselens_verify")
    require(migrated["target_snapshot"] == receipt["source_snapshot"], "SQLite to MySQL semantic snapshot differs")
    print("PASS full SQLite to MySQL migration", flush=True)
    backup = transfer.backup(mysql_local.config_url("pulselens_verify"), directory / "mysql-backup.zip")
    (directory / "mysql-backup.receipt.json").write_text(json.dumps(backup, ensure_ascii=False, indent=2), encoding="utf8")
    require(backup["source_snapshot"] == receipt["source_snapshot"], "MySQL backup differs from source")
    restored = transfer.restore(Path(backup["path"]), backup["sha256"], mysql_local.config_url("pulselens_restored"), "pulselens_restored")
    require(restored["target_snapshot"] == backup["source_snapshot"], "restored MySQL differs from backup")
    print("PASS MySQL backup and full seven-table restore", flush=True)
    batches = []
    fault_injected = False
    def fail_second_batch(table_name, batch_index, records):
        nonlocal fault_injected
        batches.append({"table": table_name, "batch": batch_index, "rows": len(records)})
        if table_name == "behavior_log" and batch_index >= 1:
            fault_injected = True
            raise RuntimeError("intentional verification rollback")
    caught = False
    try:
        transfer.restore(Path(backup["path"]), backup["sha256"], mysql_local.config_url("pulselens_rollback"),
                         "pulselens_rollback", batch_size=500, _before_batch=fail_second_batch)
    except (RuntimeError, transfer.TransferError):
        caught = True
    rollback_rows = count_rows("pulselens_rollback")
    require(caught and fault_injected and len(rollback_rows) == 7 and not any(rollback_rows.values()), "partial restore did not roll back the intentionally interrupted second behavior batch")
    # Deliberately damage only an empty test schema, then restore its definition.
    target = engine("pulselens_rollback")
    float_rejected = False
    try:
        with target.begin() as connection:
            connection.execute(text("ALTER TABLE behavior_log MODIFY event_time FLOAT NULL"))
        try:
            storage.validate_mysql_schema(target)
        except ValueError:
            float_rejected = True
        finally:
            with target.begin() as connection:
                connection.execute(text("ALTER TABLE behavior_log MODIFY event_time DOUBLE NULL"))
        require(float_rejected, "actual MySQL FLOAT schema was not rejected")
        storage.validate_mysql_schema(target)
    finally:
        target.dispose()
    rejected = []
    for name, input_path, expected_sha in (
        ("nonempty_target", Path(backup["path"]), backup["sha256"]),
        ("untrusted_archive_sha", Path(backup["path"]), "0" * 64),
    ):
        before = transfer.snapshot_digest(mysql_local.config_url("pulselens_restored"))
        try:
            transfer.restore(input_path, expected_sha, mysql_local.config_url("pulselens_restored"), "pulselens_restored")
        except (ValueError, RuntimeError):
            rejected.append(name)
        require(transfer.snapshot_digest(mysql_local.config_url("pulselens_restored")) == before, "rejected restore mutated the populated target")
    require(len(rejected) == 2, "unsafe restore was not rejected")
    for name, value in (("sqlite-snapshot.receipt.json", receipt), ("mysql-backup.receipt.json", backup)):
        (directory / name).write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf8")
    return {"sqlite_backup": receipt, "migration": migrated, "mysql_backup": backup, "restore": restored,
            "rollback": {"status": "passed", "attempted_batches": batches, "remaining_rows": rollback_rows,
                         "scope": "DML rolled back; schema DDL was created before that transaction."},
            "actual_float_schema_rejected": float_rejected, "rejected_restores": rejected}


def api_checks(base_url, export=False):
    baseline = release_baseline()
    client = LocalClient(base_url)
    health = client.json("/api/health")
    require(health["database"] == "mysql" and health["database_name"] == "pulselens_verify" and health["version"] == VERSION, "wrong MySQL application identity")
    checker = Acceptance(ROOT, baseline)
    # Only local logical state is read; the release file inventory has its own
    # check.cmd and is re-frozen after this implementation has been reviewed.
    checker.database(ROOT / "backend/data/pulselens.db")
    checker.check("dataset metadata matches SQLite", lambda: require(
        sorted(client.json("/api/datasets"), key=lambda row: row["id"]) == checker.datasets, "dataset metadata changed"))
    checker.check("25 saved experiments match SQLite", lambda: require(
        sorted(client.json("/api/experiments"), key=lambda row: row["id"]) == checker.experiments, "saved experiments changed"))
    checker.check("SQL aggregates and metric availability", lambda: checker.overview(client))
    checker.check("six feedback denominators", lambda: checker.actions(client))
    checker.check("pagination, category and user history", lambda: checker.queries(client))
    checker.check("validation and VK availability", lambda: checker.errors(client))
    for item in baseline["studies"]:
        checker.check("typed research " + item["schema"], lambda item=item: checker.study(client, item))
    robust = next(item for item in baseline["studies"] if item["schema"] == "subgroup-robustness-v1")
    checker.check("HTML and source-bound report ZIP", lambda: checker.report(client, robust))
    checker.check("frontend served from current build", lambda: checker.frontend(client))
    require(not any(row["status"] == "failed" for row in checker.checks), "one or more MySQL API checks failed")
    exports = None
    if export:
        before = len(client.json("/api/reports"))
        csv_bytes, headers = client.get("/api/reports/export?kind=behaviors&format=csv&start=2022-09-16&end=2022-09-16")
        require("attachment" in headers.get("Content-Disposition", "") and csv_bytes.startswith(b"\xef\xbb\xbf") and b"meta_dataset_version" in csv_bytes, "CSV export missing data or provenance")
        xlsx, headers = client.get("/api/reports/export?kind=overview&format=xlsx")
        from openpyxl import load_workbook
        workbook = load_workbook(io.BytesIO(xlsx), read_only=True)
        require({"数据", "分类表现", "时间趋势", "口径与来源"} <= set(workbook.sheetnames), "XLSX provenance/trends missing")
        sheets = workbook.sheetnames
        workbook.close()
        require(len(client.json("/api/reports")) == before + 2, "export history not persisted")
        exports = {"csv_bytes": len(csv_bytes), "xlsx_bytes": len(xlsx), "xlsx_sheets": sheets,
                   "new_mysql_report_records": 2, "sqlite_reports_untouched": True}
    require(client.json("/api/health") == health, "MySQL app instance changed during API checks")
    return {"status": "passed", "checks": checker.checks, "health": health, "requests": client.requests,
            "exports": exports}


def run(args):
    started = time.perf_counter()
    baseline = release_baseline()
    before = sqlite_state()
    require(all(before[name] == baseline["database_tables"][name] for name in RELEASE_TABLES),
            "source release tables differ from the pinned baseline")
    require(before["model_experiment"]["rows"] == baseline["database_tables"]["model_experiment"]["rows"]
            and before["research_study"]["rows"] == baseline["database_tables"]["research_study"]["rows"],
            "source release no longer matches this verification exercise")
    result = {"schema": "pulselens-mysql-verification-v1", "status": "running", "version": baseline["version"], "application_version": VERSION,
              "checked_at": datetime.now(timezone.utc).isoformat(), "mode": "exercise" if args.exercise else "read_only",
              "source_sqlite_before": before, "new_training_runs": 0, "new_ranking_inference_runs": 0}
    try:
        if args.exercise:
            result["transfer"] = exercise(args.backup_dir)
            from mysql_demo import start as start_mysql_app
            result["managed_mysql_app"] = start_mysql_app(no_browser=True)
        target = engine("pulselens_verify")
        try:
            result["mysql_schema"] = storage.validate_mysql_schema(target)
        finally:
            target.dispose()
        result["numeric_fidelity"] = numeric_fidelity("pulselens_verify")
        result["protocol_fidelity"] = protocol_fidelity("pulselens_verify")
        result["mysql_before_read_only_checks"] = transfer.snapshot_digest(mysql_local.config_url("pulselens_verify"))
        source_snapshot = transfer.snapshot_digest("sqlite:///" + str(ROOT / "backend/data/pulselens.db"))
        result["source_semantic_snapshot"] = source_snapshot
        # Report history belongs to each running app; all other six tables must
        # remain exact copies of this release, including every unshown field.
        require(all(result["mysql_before_read_only_checks"]["tables"][name] == value
                    for name, value in source_snapshot["tables"].items() if name != "report_record"),
                "MySQL published data or jobs differ from the source SQLite snapshot")
        result["api"] = api_checks(args.base_url, export=args.exercise)
        after = transfer.snapshot_digest(mysql_local.config_url("pulselens_verify"))
        result["mysql_after_checks"] = after
        if not args.exercise:
            require(after == result["mysql_before_read_only_checks"], "read-only verification changed MySQL")
        else:
            before_tables = result["mysql_before_read_only_checks"]["tables"]
            require(all(after["tables"][name] == value for name, value in before_tables.items() if name != "report_record"), "export changed data beyond report history")
        result["source_sqlite_after"] = sqlite_state()
        require(result["source_sqlite_after"] == before, "default SQLite changed during MySQL verification")
        result["status"] = "passed"
    except Exception as error:
        result["status"] = "failed"
        result["error_type"] = type(error).__name__
        if isinstance(error, ValueError):
            result["reason"] = str(error)
        else:
            result["reason"] = "Verification stopped; private connection details were not printed."
    result["seconds"] = round(time.perf_counter() - started, 3)
    result["verifier_sha256"] = digest(Path(__file__))
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exercise", action="store_true", help="one-time migration/backup/restore; requires dedicated empty databases")
    parser.add_argument("--base-url", default="http://127.0.0.1:8011")
    parser.add_argument("--backup-dir", type=Path, default=ROOT / ".runtime/mysql-verification")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    if args.output is None:
        args.output = ROOT / "docs" / ("mysql-verification.json" if args.exercise else "mysql-runtime-verification.json")
    try:
        args.output = validate_output(args.output)
        result = run(args)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf8")
        print(f"{result['status'].upper()}: MySQL {result['mode']}; {args.output}")
        return 0 if result["status"] == "passed" else 1
    except Exception as error:
        print("MySQL verification could not start (" + type(error).__name__ + ").", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
