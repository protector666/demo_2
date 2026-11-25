"""Bounded, immutable full-source conversion; never opens the online database."""
import csv
import hashlib
import io
import json
import math
import os
import sqlite3
import sys
from collections import OrderedDict, defaultdict
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from . import artifact_paths, event_schema, ingestion, pipeline, storage

RECIPE = "shortvideo-parquet-v1"
FLOATS = {"watch_time", "duration", "watch_ratio", "event_time", *event_schema.NUMBER_FIELDS}


def analysis_root():
    return Path(os.getenv("PULSELENS_ANALYSIS_ROOT", str(storage.DATA / "analysis")))


def digest(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def event_schema_arrow():
    return pa.schema([(column.name, pa.float64() if column.name in FLOATS else pa.bool_() if column.name in event_schema.ACTIONS else pa.string())
        for column in storage.behaviors.columns if column.name != "id"])


class PartitionWriter:
    def __init__(self, directory, schema):
        self.directory, self.schema = directory, schema
        self.open = OrderedDict()
        self.sequence = defaultdict(int)
        self.rows = defaultdict(int)

    def write(self, records, dates):
        grouped = defaultdict(list)
        for row, date in zip(records, dates):
            grouped[date].append(row)
        for date, values in sorted(grouped.items()):
            if date not in self.open:
                if len(self.open) >= 16:
                    _, previous = self.open.popitem(last=False)
                    previous.close()
                folder = self.directory / ("date=" + date)
                folder.mkdir(parents=True, exist_ok=True)
                path = folder / f"part-{self.sequence[date]:05d}.parquet"
                self.sequence[date] += 1
                self.open[date] = pq.ParquetWriter(path, self.schema, compression="zstd", use_dictionary=False)
            writer = self.open.pop(date)
            self.open[date] = writer
            writer.write_table(pa.Table.from_pylist(values, schema=self.schema), row_group_size=10000)
            self.rows[date] += len(values)

    def close(self):
        for writer in self.open.values():
            writer.close()
        self.open.clear()


def source_key(row):
    timestamp = float(row["exposed_time"])
    if not math.isfinite(timestamp) or not 0 <= timestamp <= 4102444800:
        raise ValueError("恢复记录缺少有效秒级曝光时间，禁止生成伪时间。")
    return row["user_id"].strip(), row["pid"].strip(), timestamp


def build(*, recovery=None, original=None, taxonomy=None, chunk_rows=10000, max_group_rows=50000,
          max_records=5000000, progress=lambda value: None):
    if not 100 <= chunk_rows <= 50000 or not 100 <= max_group_rows <= 50000 or not 1 <= max_records <= 10000000:
        raise ValueError("分块、单事件或记录预算超出允许范围。")
    recovery = Path(recovery) if recovery else pipeline.version_root() / "source-recovery"
    original = Path(original) if original else ingestion.LOCAL_SOURCE
    taxonomy = Path(taxonomy) if taxonomy else ingestion.CATEGORY_SOURCE
    inputs = {"original": original, "recovered": recovery / "recovered.csv", "recovery_manifest": recovery / "manifest.json",
        "quarantine": recovery / "quarantine.jsonl", "taxonomy": taxonomy}
    hashes = {name: digest(path) for name, path in inputs.items()}
    manifest = json.loads(inputs["recovery_manifest"].read_text(encoding="utf-8"))
    if manifest.get("status") != "completed" or manifest["source_sha256"] != hashes["original"] or manifest["recovered_sha256"] != hashes["recovered"]:
        raise ValueError("原件、恢复CSV与完成清单不一致，禁止构建。")
    if manifest.get("outputs", {}).get("quarantine_sha256") != hashes["quarantine"]:
        raise ValueError("恢复隔离文件与完成清单不一致，禁止构建。")
    if manifest["row_count"] > max_records:
        raise ValueError("恢复记录超过本次预算，禁止截断来源。")
    modules = {Path(module.__file__).name: Path(module.__file__).read_bytes() for module in (sys.modules[__name__], ingestion, event_schema, pipeline)}
    recipe = {"name": RECIPE, "inputs": hashes, "source_sha256": {name: hashlib.sha256(data).hexdigest() for name, data in modules.items()},
        "partition": "exposed_time epoch seconds -> Asia/Shanghai UTC+08:00; raw p_date/p_hour preserved",
        "chunk_rows": chunk_rows, "max_group_rows": max_group_rows, "max_records": max_records,
        "sqlite_cache_mib": 32, "sqlite_temp_store": "FILE", "open_writers_per_layer": 16,
        "disk_budget_bytes": 12 * 1024 ** 3,
        "pandas": pd.__version__, "pyarrow": pa.__version__, "python": sys.version}
    fingerprint = hashlib.sha256(json.dumps(recipe, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    version = "pq1-" + fingerprint[:24]
    parent = analysis_root() / "shortvideo"
    parent.mkdir(parents=True, exist_ok=True)
    target = parent / version
    if target.exists():
        raise ValueError("该不可变分析版本已存在，禁止覆盖。")
    stage = artifact_paths.staging_directory(parent, ".parquet-")
    (stage / "execution").mkdir()
    for name, data in modules.items():
        (stage / "execution" / name).write_bytes(data)
    (stage / "recipe.json").write_text(json.dumps(recipe, ensure_ascii=False, indent=2), encoding="utf-8")
    events = PartitionWriter(stage / "events", event_schema_arrow())
    expanded = None
    counts = defaultdict(int)
    peak_group = peak_batch = 0
    try:
        with closing(sqlite3.connect(stage / "sort.sqlite")) as db, inputs["recovered"].open(encoding="utf-8-sig", newline="") as stream:
            db.execute("PRAGMA journal_mode=OFF")
            db.execute("PRAGMA synchronous=OFF")
            db.execute("PRAGMA temp_store=FILE")
            db.execute("PRAGMA cache_size=-32768")
            db.execute("CREATE TABLE raw_rows (ordinal INTEGER PRIMARY KEY, uid TEXT, item TEXT, ts REAL, payload TEXT)")
            reader = csv.DictReader(stream)
            header = reader.fieldnames
            if not header or len(set(header)) != len(header) or "recovered_row" in header:
                raise ValueError("恢复CSV表头不符合配方。")
            raw_schema = pa.schema([(name, pa.string()) for name in header] + [("recovered_row", pa.int64())])
            expanded = PartitionWriter(stage / "expanded", raw_schema)
            pending, dates, inserts = [], [], []
            for ordinal, row in enumerate(reader, 1):
                if ordinal > max_records or None in row or any(value is None for value in row.values()):
                    raise ValueError("恢复CSV结构或记录预算不符。")
                uid, item, ts = source_key(row)
                pending.append({**row, "recovered_row": ordinal})
                dates.append(datetime.fromtimestamp(ts, timezone(timedelta(hours=8))).date().isoformat())
                inserts.append((ordinal, uid, item, ts, json.dumps([row[name] for name in header], ensure_ascii=False, separators=(",", ":"))))
                if len(pending) >= chunk_rows:
                    expanded.write(pending, dates)
                    db.executemany("INSERT INTO raw_rows VALUES (?,?,?,?,?)", inserts)
                    db.commit()
                    pending, dates, inserts = [], [], []
                    if ordinal % 100000 == 0:
                        if sum(path.stat().st_size for path in stage.rglob("*") if path.is_file()) > recipe["disk_budget_bytes"]:
                            raise ValueError("分析临时磁盘超过12GiB预算，构建停止。")
                        progress({"phase": "expanded", "rows": ordinal})
            if pending:
                expanded.write(pending, dates)
                db.executemany("INSERT INTO raw_rows VALUES (?,?,?,?,?)", inserts)
                db.commit()
            counts["expanded_rows"] = sum(expanded.rows.values())
            if counts["expanded_rows"] != manifest["row_count"]:
                raise ValueError("恢复行数与清单不一致。")
            expanded.close()
            progress({"phase": "disk_sort", "rows": counts["expanded_rows"]})
            db.execute("CREATE INDEX event_order ON raw_rows(uid,item,ts,ordinal)")
            db.commit()
            if sum(path.stat().st_size for path in stage.rglob("*") if path.is_file()) > recipe["disk_budget_bytes"]:
                raise ValueError("排序后分析磁盘超过12GiB预算，构建停止。")
            batch, previous, group_size = [], None, 0
            with (stage / "event-rejections.jsonl").open("w", encoding="utf-8", newline="\n") as rejected:
                def normalize_batch(values):
                    nonlocal peak_batch
                    peak_batch = max(peak_batch, len(values))
                    # Reproduce read_csv's original default NA semantics exactly.
                    buffer = io.StringIO(newline="")
                    writer = csv.writer(buffer)
                    writer.writerow(header)
                    writer.writerows([row for _, row in values])
                    buffer.seek(0)
                    raw = pd.read_csv(buffer, dtype=str)
                    clean, quality, _ = ingestion.normalize(raw, "shortvideo", category_source=taxonomy)
                    counts["events"] += len(clean)
                    counts["invalid_rows"] += quality["invalid_rows"]
                    counts["quarantined_rows"] += quality["quarantine_rows"]
                    counts["duplicates"] += quality["duplicates"]
                    accepted = {str(source) for sources in clean.source_row_ids for source in sources}
                    for record_no, fields in values:
                        line = fields[header.index("source_line")]
                        if line not in accepted:
                            rejected.write(json.dumps({"recovered_row": record_no, "source_line": line,
                                "reason": "invalid_fields_or_quarantined_event"}, ensure_ascii=False) + "\n")
                            counts["rejected_expanded_rows"] += 1
                    canonical = pipeline.csv_frame(clean).replace({float("nan"): None}).to_dict("records")
                    events.write(canonical, [row["period"] for row in canonical])
                for ordinal, uid, item, ts, payload in db.execute("SELECT ordinal,uid,item,ts,payload FROM raw_rows ORDER BY uid,item,ts,ordinal"):
                    key = uid, item, ts
                    if previous != key:
                        peak_group = max(peak_group, group_size)
                        if len(batch) >= chunk_rows:
                            normalize_batch(batch)
                            batch = []
                            progress({"phase": "events", "events": counts["events"], "processed_expanded": counts["events"] + counts["duplicates"] + counts["rejected_expanded_rows"]})
                        group_size = 0
                    group_size += 1
                    if group_size > max_group_rows:
                        raise ValueError("单事件展开超过预算，禁止截断后发布。")
                    batch.append((ordinal, json.loads(payload)))
                    previous = key
                peak_group = max(peak_group, group_size)
                if batch:
                    normalize_batch(batch)
            if counts["events"] + counts["duplicates"] + counts["rejected_expanded_rows"] != counts["expanded_rows"]:
                raise ValueError("展开行、重复贡献与隔离行不守恒。")
        events.close()
        (stage / "sort.sqlite").unlink()
        (stage / "source-quarantine.jsonl").write_bytes(inputs["quarantine"].read_bytes())
        for name, path in inputs.items():
            if digest(path) != hashes[name]:
                raise ValueError("输入在构建期间发生变化，禁止发布。")
        for name, data in modules.items():
            if Path(__file__).with_name(name).read_bytes() != data:
                raise ValueError("执行源码在构建期间变化，禁止发布。")
        files = [{"path": path.relative_to(stage).as_posix(), "bytes": path.stat().st_size, "sha256": digest(path),
            **({"rows": pq.ParquetFile(path).metadata.num_rows} if path.suffix == ".parquet" else {})}
            for path in sorted(stage.rglob("*")) if path.is_file()]
        result = {"schema": RECIPE, "version": version, "status": "completed", "created_at": datetime.now(timezone.utc).isoformat(),
            "recipe_fingerprint": fingerprint, "recipe": recipe, "counts": dict(counts),
            "source_quarantined_rows": manifest.get("counts", {}).get("quarantined_rows", 0),
            "source_unique_event_keys": manifest.get("unique_events"), "peak_buffer_rows": peak_batch, "peak_event_rows": peak_group,
            "partitions": {"expanded": dict(sorted(expanded.rows.items())), "events": dict(sorted(events.rows.items()))},
            "schemas": {"expanded": str(raw_schema), "events": str(events.schema)}, "files": files,
            "upstream_verified": False, "online_database_modified": False}
        (stage / "manifest.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        stage.rename(target)
        return result
    except BaseException as error:
        events.close()
        if expanded is not None:
            expanded.close()
        (stage / "FAILED.json").write_text(json.dumps({"status": "failed", "error_type": type(error).__name__}), encoding="utf-8")
        raise
