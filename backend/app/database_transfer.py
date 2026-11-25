"""Typed, hash-checked database backups and empty-database restores.

Model files and immutable CSV/study artifacts remain separate. Connections and
DDL are deliberately independent of storage.make_engine(), which seeds rows.
"""
import hashlib
import json
import math
import re
import shutil
import sqlite3
import zipfile
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import Boolean, Float, Integer, JSON, LargeBinary, MetaData, String, cast, create_engine, func, inspect, select
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.pool import NullPool

from . import artifact_paths, mysql_json, storage

TABLE_NAMES = ("dataset_info", "behavior_log", "model_experiment", "research_study",
               "dataset_version", "experiment_job", "report_record")
BACKUP_SCHEMA = "pulselens-database-backup-v1"
SNAPSHOT_SCHEMA = "pulselens-semantic-snapshot-v1"
MAX_UNCOMPRESSED_BYTES = 512 * 1024 * 1024
MAX_LINE_BYTES = 8 * 1024 * 1024
MAX_TABLE_ROWS = 1_000_000


class TransferError(ValueError):
    """A safe operational error: no URL, bound parameters or database password."""


def _require(condition, message):
    if not condition:
        raise TransferError(message)


def _canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf8")


def _file_sha256(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _type_name(column):
    value = column.type
    if isinstance(value, JSON):
        return "json"
    if isinstance(value, Boolean):
        return "boolean"
    if isinstance(value, Integer):
        return "integer"
    if isinstance(value, Float):
        return "float64"
    if isinstance(value, String):
        return "string"
    raise TransferError("Unsupported schema type: " + column.name)


def _description(table):
    return {"name": table.name,
            "columns": [{"name": column.name, "type": _type_name(column), "nullable": column.nullable}
                        for column in table.columns],
            "primary_key": [column.name for column in table.primary_key]}


def _row_digest(table):
    digest = hashlib.sha256()
    digest.update(_canonical(_description(table)) + b"\n")
    return digest


def _snapshot(tables):
    result = {"schema": SNAPSHOT_SCHEMA, "tables": tables}
    return {**result, "sha256": hashlib.sha256(_canonical(result)).hexdigest()}


def _schema_shape(connection, *, partial=False):
    inspector = inspect(connection)
    present = set(inspector.get_table_names())
    _require(not inspector.get_view_names(), "Database contains views outside the seven-table project schema.")
    _require(not present - set(TABLE_NAMES), "Database contains tables outside the seven-table project schema.")
    _require(partial or present == set(TABLE_NAMES), "Database is missing project tables.")
    for name in present:
        table = storage.metadata.tables[name]
        actual = {column["name"] for column in inspector.get_columns(name)}
        _require(actual == set(table.columns.keys()), "Database column set differs: " + name)
        primary = inspector.get_pk_constraint(name).get("constrained_columns", [])
        _require(primary == [column.name for column in table.primary_key], "Database primary key differs: " + name)
    return present


def _url(value):
    try:
        return value.url if isinstance(value, Engine) else make_url(value)
    except Exception:
        raise TransferError("Invalid database URL.") from None


@contextmanager
def _source(value):
    url = _url(value)
    dialect = url.get_backend_name()
    if dialect == "sqlite":
        _require(url.database and url.database != ":memory:" and not url.database.startswith("file:"),
                 "Source must be a file-backed SQLite URL.")
        path = Path(url.database).resolve()
        _require(path.is_file(), "SQLite source does not exist.")

        def connect():
            connection = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=30)
            connection.execute("PRAGMA query_only=ON")
            return connection

        engine = create_engine("sqlite://", creator=connect, poolclass=NullPool)
        identity = path.name
    elif dialect == "mysql":
        engine = create_engine(url, pool_pre_ping=True, isolation_level="REPEATABLE READ")
        identity = url.database
    else:
        raise TransferError("Only SQLite and MySQL project databases are supported.")
    try:
        with engine.connect() as connection:
            # Explicit transactions keep all seven tables in one read snapshot.
            connection.exec_driver_sql("BEGIN" if dialect == "sqlite" else
                                       "START TRANSACTION WITH CONSISTENT SNAPSHOT, READ ONLY")
            try:
                _schema_shape(connection)
                storage.validate_mysql_schema(connection)
                yield connection, {"dialect": dialect, "database": identity}
            finally:
                connection.rollback()
    finally:
        engine.dispose()


def _validate_record(table, record):
    _require(isinstance(record, dict) and set(record) == {"values", "json_sql_nulls"}, "Invalid record shape: " + table.name)
    values, nulls = record["values"], record["json_sql_nulls"]
    columns = list(table.columns)
    _require(isinstance(values, list) and len(values) == len(columns), "Invalid record width: " + table.name)
    _require(isinstance(nulls, list) and all(type(index) is int for index in nulls)
             and nulls == sorted(set(nulls)), "Invalid JSON SQL-null mask: " + table.name)
    _require(all(0 <= index < len(columns) and isinstance(columns[index].type, JSON) and values[index] is None
                 for index in nulls), "JSON SQL-null mask does not match values: " + table.name)
    for column, value in zip(columns, values):
        alias = _type_name(column)
        if value is None:
            _require(column.nullable or (alias == "json" and columns.index(column) not in nulls),
                     "NULL in a required column: " + table.name + "." + column.name)
            continue
        if alias == "integer":
            _require(type(value) is int and -(2 ** 31) <= value < 2 ** 31, "Invalid integer: " + table.name + "." + column.name)
        elif alias == "float64":
            _require(type(value) is float and math.isfinite(value), "Invalid float64: " + table.name + "." + column.name)
        elif alias == "boolean":
            _require(type(value) is bool, "Invalid boolean: " + table.name + "." + column.name)
        elif alias == "string":
            _require(isinstance(value, str), "Invalid text: " + table.name + "." + column.name)
            limit = getattr(column.type, "length", None)
            _require(limit is None or len(value) <= limit, "Text exceeds column width: " + table.name + "." + column.name)
        else:
            # JSON serialization also rejects non-finite nested numbers.
            try:
                _canonical(value)
            except (ValueError, TypeError):
                raise TransferError("Invalid JSON value: " + table.name + "." + column.name) from None
    return record


def _record_key(table, record):
    columns = list(table.columns)
    return tuple(record["values"][columns.index(column)].encode("utf8") if isinstance(column.type, String)
                 else record["values"][columns.index(column)] for column in table.primary_key)


def _records(connection, table):
    columns = list(table.columns)
    json_indexes = [index for index, column in enumerate(columns) if isinstance(column.type, JSON)]
    flags = [columns[index].is_(None).label("_json_null_" + str(index)) for index in json_indexes]
    ordering = [cast(column, LargeBinary) if isinstance(column.type, String) else column for column in table.primary_key]
    query = select(*columns, *flags).order_by(*ordering)
    with connection.execution_options(stream_results=True).execute(query) as result:
        for row in result:
            values = list(row[:len(columns)])
            for index, column in enumerate(columns):
                if values[index] is not None and isinstance(column.type, Float):
                    values[index] = float(values[index])
            nulls = [index for ordinal, index in enumerate(json_indexes) if row[len(columns) + ordinal]]
            yield _validate_record(table, {"values": values, "json_sql_nulls": nulls})


def _connection_snapshot(connection):
    tables = {}
    for name in TABLE_NAMES:
        table = storage.metadata.tables[name]
        digest, count = _row_digest(table), 0
        for record in _records(connection, table):
            digest.update(_canonical(record) + b"\n")
            count += 1
        tables[name] = {"rows": count, "sha256": digest.hexdigest()}
    return _snapshot(tables)


def snapshot_digest(url_or_engine):
    """Return a credential-free typed digest, preserving SQL NULL vs JSON null."""
    try:
        with _source(url_or_engine) as (connection, _):
            return _connection_snapshot(connection)
    except SQLAlchemyError as error:
        raise TransferError("Database read failed (" + type(error).__name__ + ").") from None


def backup(source_url, output):
    """Write a new immutable ZIP from a single read-only database transaction."""
    output = Path(output).resolve()
    _require(output.suffix.lower() == ".zip", "Backup output must be a ZIP file.")
    _require(not output.exists(), "Backup output already exists.")
    _require(output.parent.is_dir(), "Backup output parent must already exist.")
    temporary = artifact_paths.staging_directory(output.parent, ".database-").resolve()
    _require(temporary.parent == output.parent and temporary.name.startswith(".database-"), "Unsafe backup staging directory.")
    path = temporary / "backup.zip"
    try:
        with _source(source_url) as (connection, identity):
            unfinished = connection.execute(select(storage.experiment_jobs.c.id).where(
                storage.experiment_jobs.c.status.in_(["queued", "running"])).limit(1)).first()
            _require(unfinished is None, "Finish or cancel running jobs before backing up the database.")
            entries, tables, total_bytes = [], {}, 0
            with zipfile.ZipFile(path, "x", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
                for name in TABLE_NAMES:
                    table = storage.metadata.tables[name]
                    digest, file_digest = _row_digest(table), hashlib.sha256()
                    count, length = 0, 0
                    with archive.open(name + ".jsonl", "w") as stream:
                        for record in _records(connection, table):
                            line = _canonical(record) + b"\n"
                            count += 1
                            length += len(line)
                            total_bytes += len(line)
                            _require(count <= MAX_TABLE_ROWS and len(line) <= MAX_LINE_BYTES and total_bytes <= MAX_UNCOMPRESSED_BYTES,
                                     "Database exceeds this bounded backup format.")
                            stream.write(line)
                            digest.update(line)
                            file_digest.update(line)
                    tables[name] = {"rows": count, "sha256": digest.hexdigest()}
                    entries.append({**_description(table), "file": name + ".jsonl", "rows": count,
                                    "bytes": length, "sha256": file_digest.hexdigest()})
                manifest = {"schema": BACKUP_SCHEMA, "created_at": datetime.now(timezone.utc).isoformat(),
                            "source": identity, "tables": entries, "snapshot": _snapshot(tables),
                            "scope": "Database rows only. Keep the corresponding CSV snapshots, models and study files separately."}
                archive.writestr("manifest.json", _canonical(manifest))
        # A hard link is an atomic exclusive publication: existing outputs cannot
        # be replaced by a concurrent operation between the preflight and publish.
        try:
            output.hardlink_to(path)
        except FileExistsError:
            raise TransferError("Backup output appeared during publication; it was not overwritten.") from None
        return {"path": str(output), "sha256": _file_sha256(output), "manifest": manifest,
                "source_snapshot": manifest["snapshot"]}
    except SQLAlchemyError as error:
        raise TransferError("Database backup failed (" + type(error).__name__ + ").") from None
    finally:
        _require(not temporary.is_symlink() and temporary.resolve().parent == output.parent,
                 "Refusing to clean an unexpected staging path.")
        shutil.rmtree(temporary)


def _archive_records(archive, entry):
    table = storage.metadata.tables[entry["name"]]
    file_digest = hashlib.sha256()
    count, length, previous = 0, 0, None
    with archive.open(entry["file"]) as stream:
        while line := stream.readline(MAX_LINE_BYTES + 1):
            _require(len(line) <= MAX_LINE_BYTES and line.endswith(b"\n"), "Oversized or incomplete backup record.")
            record = _validate_record(table, json.loads(line))
            if table.name == "experiment_job":
                status_index = list(table.columns.keys()).index("status")
                _require(record["values"][status_index] not in {"queued", "running"}, "Backup contains unfinished jobs.")
            _require(_canonical(record) + b"\n" == line, "Backup records are not canonical.")
            key = _record_key(table, record)
            _require(previous is None or key > previous, "Backup primary keys are duplicated or not ordered: " + table.name)
            previous = key
            count += 1
            length += len(line)
            _require(count <= entry["rows"] and length <= entry["bytes"], "Backup table exceeds its declared bounds: " + table.name)
            file_digest.update(line)
            yield record
    _require(count == entry["rows"] and length == entry["bytes"] and file_digest.hexdigest() == entry["sha256"],
             "Backup table count, size or checksum differs: " + table.name)


def _validate_archive(archive):
    names = archive.namelist()
    expected = {name + ".jsonl" for name in TABLE_NAMES} | {"manifest.json"}
    _require(len(names) == len(set(names)) and set(names) == expected, "Unexpected, duplicate or missing backup members.")
    _require(sum(item.file_size for item in archive.infolist()) <= MAX_UNCOMPRESSED_BYTES, "Backup decompressed size is too large.")
    _require(archive.getinfo("manifest.json").file_size <= 1024 * 1024, "Backup manifest is too large.")
    manifest = json.loads(archive.read("manifest.json"))
    _require(isinstance(manifest, dict) and manifest.get("schema") == BACKUP_SCHEMA, "Unsupported backup schema.")
    entries = manifest.get("tables")
    _require(isinstance(entries, list) and [entry.get("name") for entry in entries] == list(TABLE_NAMES), "Backup table inventory differs.")
    tables = {}
    for entry in entries:
        table = storage.metadata.tables[entry["name"]]
        descriptor = _description(table)
        _require(all(entry.get(key) == value for key, value in descriptor.items())
                 and entry.get("file") == table.name + ".jsonl", "Backup schema differs: " + table.name)
        _require(type(entry.get("rows")) is int and 0 <= entry["rows"] <= MAX_TABLE_ROWS
                 and type(entry.get("bytes")) is int and 0 <= entry["bytes"] <= MAX_UNCOMPRESSED_BYTES
                 and re.fullmatch("[a-f0-9]{64}", str(entry.get("sha256", ""))), "Invalid backup table bounds.")
        digest = _row_digest(table)
        for record in _archive_records(archive, entry):
            digest.update(_canonical(record) + b"\n")
        tables[table.name] = {"rows": entry["rows"], "sha256": digest.hexdigest()}
    _require(manifest.get("snapshot") == _snapshot(tables), "Backup semantic snapshot differs.")
    return manifest


def _target_url(value, expected_database):
    url = _url(value)
    _require(isinstance(expected_database, str) and re.fullmatch(r"pulselens_[a-z0-9_]{1,48}", expected_database),
             "Destination must have an explicit pulselens_ namespace.")
    if url.get_backend_name() == "mysql":
        _require(url.database == expected_database, "Destination URL does not match the explicit database name.")
    elif url.get_backend_name() == "sqlite":
        _require(url.database and url.database != ":memory:" and Path(url.database).stem == expected_database,
                 "SQLite destination filename does not match the explicit database name.")
    else:
        raise TransferError("Only SQLite and MySQL destinations are supported.")
    return url


def _empty(connection, present):
    for name in present:
        _require(connection.execute(select(func.count()).select_from(storage.metadata.tables[name])).scalar_one() == 0,
                 "Destination is not empty: " + name)


def _insert_tables():
    # JSON(None) normally writes JSON null. This bind-only copy makes SQL NULL
    # explicit; JSON.NULL is used separately for a real JSON null value.
    metadata = MetaData()
    for name in TABLE_NAMES:
        table = storage.metadata.tables[name].to_metadata(metadata)
        for column in table.columns:
            if isinstance(column.type, JSON):
                column.type = JSON(none_as_null=True)
    return metadata.tables


def _insert_record(table, record):
    nulls = record["json_sql_nulls"]
    return {column.name: JSON.NULL if isinstance(column.type, JSON) and value is None and index not in nulls else value
            for index, (column, value) in enumerate(zip(table.columns, record["values"]))}


def restore(input_path, expected_sha256, target_url, expected_database, *, batch_size=1000, _before_batch=None):
    """Restore verified rows into an explicit empty database, never overwrite.

    _before_batch is an internal fault-injection hook for rollback tests. DDL is
    created first; only insertion and its final verification are transactional.
    """
    _require(type(batch_size) is int and 1 <= batch_size <= 5000, "Batch size must be between 1 and 5000.")
    _require(isinstance(expected_sha256, str) and re.fullmatch("[a-fA-F0-9]{64}", expected_sha256), "A trusted backup SHA256 is required.")
    expected_sha256 = expected_sha256.lower()
    engine = None
    try:
        with Path(input_path).open("rb") as stream:
            _require(hashlib.file_digest(stream, "sha256").hexdigest() == expected_sha256, "Backup archive SHA256 differs.")
            stream.seek(0)
            with zipfile.ZipFile(stream) as archive:
                # All rows, schemas and checksums are checked before connecting
                # to the destination or issuing its first DDL statement.
                manifest = _validate_archive(archive)
                url = _target_url(target_url, expected_database)
                engine = create_engine(url, pool_pre_ping=True, hide_parameters=True)
                mysql_json.configure(engine)
                with engine.connect() as connection:
                    present = _schema_shape(connection, partial=True)
                    _empty(connection, present)
                storage.metadata.create_all(engine)
                with engine.connect() as connection:
                    _schema_shape(connection)
                    schema_evidence = storage.validate_mysql_schema(connection)
                    if connection.dialect.name == "mysql":
                        mode = str(connection.exec_driver_sql("SELECT @@SESSION.sql_mode").scalar_one())
                        _require("STRICT_TRANS_TABLES" in mode or "STRICT_ALL_TABLES" in mode, "MySQL strict SQL mode is required.")
                inserts = _insert_tables()
                with engine.begin() as connection:
                    _empty(connection, TABLE_NAMES)
                    for entry in manifest["tables"]:
                        table = inserts[entry["name"]]
                        batch, batch_index = [], 0

                        def flush():
                            nonlocal batch_index
                            if _before_batch:
                                _before_batch(table.name, batch_index, batch)
                            connection.execute(table.insert(), batch)
                            batch_index += 1
                            batch.clear()

                        for record in _archive_records(archive, entry):
                            batch.append(_insert_record(table, record))
                            if len(batch) == batch_size:
                                flush()
                        if batch:
                            flush()
                    target_snapshot = _connection_snapshot(connection)
                    _require(target_snapshot == manifest["snapshot"], "Restored semantic snapshot differs; all inserted rows rolled back.")
                return {"status": "passed", "source_snapshot": manifest["snapshot"], "target_snapshot": target_snapshot,
                        "rows": sum(entry["rows"] for entry in manifest["tables"]),
                        "row_counts": {entry["name"]: entry["rows"] for entry in manifest["tables"]},
                        "target_database": expected_database, "schema_evidence": schema_evidence,
                        "ddl_policy": "DDL created before transactional restore; rollback covers inserted data only."}
    except TransferError:
        raise
    except SQLAlchemyError as error:
        raise TransferError("Database restore failed (" + type(error).__name__ + "); inserted rows were rolled back.") from None
    except (zipfile.BadZipFile, UnicodeError, json.JSONDecodeError, KeyError, TypeError):
        raise TransferError("Backup archive is malformed.") from None
    except Exception as error:
        raise TransferError("Restore interrupted (" + type(error).__name__ + "); inserted rows were rolled back.") from None
    finally:
        if engine is not None:
            engine.dispose()
