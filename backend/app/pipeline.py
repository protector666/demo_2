"""Immutable research snapshots and complete-window deterministic user cohorts."""
import hashlib
import json
import os
import re
import shutil
import sqlite3
import tempfile
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
from sqlalchemy import delete, select, update

from . import artifact_paths, event_schema, storage


def version_root():
    return Path(os.getenv("PULSELENS_VERSION_ROOT", str(storage.DATA / "versions")))


def source_quality(status, **extra):
    labels = {"needs_source_validation": "待源文件校验", "legacy_unverified": "旧样本待源文件校验",
        "unverified_upload": "上传来源待校验", "reconstructed": "重建待源文件核验"}
    return {"status": status, "label": labels.get(status, status), "upstream_verified": False,
        "detail": "本地结构校验与保守重建不等于上游真值验证。", "source_sha256": None,
        "recovery_id": None, "quarantine_rows": 0, "quarantine_events": 0, "unknown_fields": [],
        "warnings": ["不得据此宣称平台总体分布或已验证的真实 CTR。"], **extra}


def sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def snapshot_directory(dataset_id, version):
    if dataset_id not in storage.DATASET_IDS or not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", version):
        raise ValueError("非法数据源或版本标识。")
    return version_root() / dataset_id / version


SNAPSHOT_BATCH = 10000
SORT_KEYS = ["user_id", "video_id", "event_time"]


def csv_frame(frame, *, ordered=False):
    result = event_schema.defaults(frame).drop(columns=["id"], errors="ignore")
    columns = [column.name for column in storage.behaviors.columns if column.name != "id"]
    result = result.reindex(columns=columns)
    for name in event_schema.JSON_FIELDS:
        result[name] = result[name].map(lambda value: json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")))
    numeric = ["watch_time", "duration", "watch_ratio", "event_time", *event_schema.NUMBER_FIELDS]
    for name in numeric:
        result[name] = pd.to_numeric(result[name], errors="coerce").astype(float)
    for name in event_schema.ACTIONS:
        result[name] = result[name].fillna(False).astype(bool)
    return result if ordered else result.sort_values(SORT_KEYS, kind="stable").reset_index(drop=True)


def deserialize(frame):
    from .ingestion import bool_column
    # A preserved legacy snapshot may predate newly added nullable fields.
    result = event_schema.defaults(frame)
    for name in event_schema.JSON_FIELDS:
        result[name] = result[name].map(lambda value, field=name: event_schema.parse_json(value, {} if field == "known_fields" else []))
    for name in event_schema.ACTIONS:
        result[name] = bool_column(result[name])
    for name in ["watch_time", "duration", "watch_ratio", "event_time", *event_schema.NUMBER_FIELDS]:
        result[name] = pd.to_numeric(result[name], errors="coerce")
    for name in ["dataset_id", "user_id", "video_id", "category", "title", "tags", "period", *event_schema.TEXT_FIELDS]:
        result[name] = result[name].fillna("").astype(str)
    return result


def register(engine, manifest):
    with engine.begin() as conn:
        found = conn.execute(select(storage.versions.c.version).where(storage.versions.c.dataset_id == manifest["dataset_id"], storage.versions.c.version == manifest["version"])).first()
        if not found:
            conn.execute(storage.versions.insert().values(**{key: manifest[key] for key in ["dataset_id", "version", "created_at", "rows", "users", "items", "source"]}, manifest=manifest))


def save_snapshot(engine, frame, dataset_id, source, quality, capabilities, *, version=None, progress=None):
    # Validate the destination before creating any directories.
    parent = snapshot_directory(dataset_id, version or "pending").parent
    parent.mkdir(parents=True, exist_ok=True)
    temporary = artifact_paths.staging_directory(parent, ".snapshot-")
    try:
        path = temporary / "data.csv"
        # Sort the narrow key index once. Serialize JSON only for the current block.
        keys = frame.reindex(columns=SORT_KEYS).reset_index(drop=True)
        keys["event_time"] = pd.to_numeric(keys.event_time, errors="coerce").astype(float)
        order = keys.sort_values(SORT_KEYS, kind="stable").index
        del keys
        with path.open("w", encoding="utf-8", newline="") as stream:
            for offset in range(0, max(1, len(frame)), SNAPSHOT_BATCH):
                chunk = csv_frame(frame.iloc[order[offset:offset + SNAPSHOT_BATCH]], ordered=True)
                chunk.to_csv(stream, index=False, header=offset == 0, lineterminator="\n", float_format="%.17g")
                if progress:
                    progress("snapshot", offset + len(chunk), len(frame))
        with path.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256")
        snapshot_hash = digest.hexdigest()
        config = {"schema": event_schema.SCHEMA_VERSION, "evidence": quality, "sampling": quality.get("sampling_config", {}),
            "source_identity": {key: quality.get("source_quality", {}).get(key) for key in ["status", "source_sha256", "recovery_id"]}}
        digest.update(json.dumps(config, sort_keys=True, ensure_ascii=False).encode())
        identity = digest.hexdigest()[:24]
        version = version or f"v2-{identity}"
        target = snapshot_directory(dataset_id, version)
        manifest = {"dataset_id": dataset_id, "version": version, "created_at": datetime.now(timezone.utc).isoformat(),
            "rows": len(frame), "users": int(frame.user_id.nunique()), "items": int(frame.video_id.nunique()), "source": source,
            "quality": quality, "source_quality": quality.get("source_quality", {}), "sampling": quality.get("sampling_config", {}),
            "capabilities": capabilities, "snapshot_sha256": snapshot_hash, "config": config, "upstream_verified": False}
        if target.exists():
            existing = json.loads((target / "manifest.json").read_text(encoding="utf-8"))
            if existing["snapshot_sha256"] != snapshot_hash or sha256_file(target / "data.csv") != snapshot_hash:
                raise ValueError("不可变版本已存在但指纹不一致，禁止覆盖。")
            manifest = existing
        else:
            (temporary / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
            temporary.rename(target)
    finally:
        if temporary.exists():
            shutil.rmtree(temporary)
    register(engine, manifest)
    return manifest


def preserve_current(engine, dataset_id):
    current = storage.get_dataset(engine, dataset_id)
    if not current or not current["rows"]:
        return
    with engine.connect() as conn:
        exists = conn.execute(select(storage.versions.c.version).where(storage.versions.c.dataset_id == dataset_id, storage.versions.c.version == current["version"])).first()
    if exists:
        return
    frame = storage.read_behaviors(engine, dataset_id)
    quality = dict(current["quality"] or {})
    quality.setdefault("source_quality", source_quality("legacy_unverified"))
    save_snapshot(engine, frame, dataset_id, current["source"], quality, current["capabilities"], version=current["version"])


def activate(engine, manifest, progress=None):
    path = snapshot_directory(manifest["dataset_id"], manifest["version"]) / "data.csv"
    if sha256_file(path) != manifest["snapshot_sha256"]:
        raise ValueError("版本文件指纹校验失败，当前数据保持不变。")
    if manifest["rows"] > 200000:
        raise ValueError("交互式数据上限 200,000 条；此离线版本不能直接恢复至工作台。")
    with engine.begin() as conn:
        conn.execute(delete(storage.behaviors).where(storage.behaviors.c.dataset_id == manifest["dataset_id"]))
        written = 0
        for chunk in pd.read_csv(path, dtype=str, chunksize=5000, keep_default_na=False):
            records = deserialize(chunk).replace({np.nan: None}).to_dict("records")
            conn.execute(storage.behaviors.insert(), records)
            written += len(records)
            if progress:
                progress("activate", written, manifest["rows"])
        if written != manifest["rows"]:
            raise ValueError("版本行数与清单不符，当前数据保持不变。")
        description = "本地版本化研究数据，保留完整分类、行为与质量标记。"
        if manifest["dataset_id"] == "vk_lsvd":
            description = ("官方周次观测样本，保留来源索引与行为标记，未提供内容分类或精确时间。"
                           if manifest["capabilities"].get("official_splits")
                           else "上传的周次样本，未核验官方划分或周内顺序。")
        conn.execute(update(storage.datasets).where(storage.datasets.c.id == manifest["dataset_id"]).values(
            status="ready", source=manifest["source"], rows=manifest["rows"], users=manifest["users"], items=manifest["items"],
            version=manifest["version"], time_granularity="week" if manifest["dataset_id"] == "vk_lsvd" else "day",
            capabilities=manifest["capabilities"], quality=manifest["quality"], description=description))


def publish_frame(engine, frame, dataset_id, source, quality, capabilities, *, snapshot_only=False, progress=None):
    if not snapshot_only and len(frame) > 200000:
        raise ValueError("完整用户窗口超过 200,000 条事件，请减少用户数；不会截断用户历史。")
    preserve_current(engine, dataset_id)
    quality = dict(quality)
    quality.pop("quarantine_keys", None)
    sq = dict(quality.get("source_quality") or source_quality("unverified_upload"))
    sq.update(quarantine_rows=quality.get("quarantine_rows", 0), quarantine_events=quality.get("quarantine_events", 0), unknown_fields=quality.get("missing_fields", []))
    quality["source_quality"] = sq
    manifest = save_snapshot(engine, frame, dataset_id, source, quality, capabilities, progress=progress)
    if not snapshot_only:
        activate(engine, manifest, progress=progress)
    return {"status": "snapshot_created" if snapshot_only else "completed", "dataset_id": dataset_id,
        **quality, "source_quality": sq, "sampling": quality.get("sampling_config", {}),
        "version": manifest["version"], "message": f"已保存不可变版本，共 {len(frame):,} 条事件。"}


def list_versions(engine, dataset_id):
    current = storage.get_dataset(engine, dataset_id)
    with engine.connect() as conn:
        rows = conn.execute(select(storage.versions).where(storage.versions.c.dataset_id == dataset_id).order_by(storage.versions.c.created_at.desc())).mappings().all()
    result = []
    for row in rows:
        value = row["manifest"]
        path = snapshot_directory(dataset_id, row["version"])
        result.append({key: value.get(key) for key in ["version", "dataset_id", "created_at", "rows", "users", "items", "source", "snapshot_sha256", "source_quality", "quality", "sampling"]} |
            {"current": current["version"] == row["version"], "active": current["version"] == row["version"], "restorable": (path / "data.csv").is_file() and value["rows"] <= 200000})
    return result


def restore_version(engine, dataset_id, version):
    snapshot_directory(dataset_id, version)
    with engine.connect() as conn:
        row = conn.execute(select(storage.versions.c.manifest).where(storage.versions.c.dataset_id == dataset_id, storage.versions.c.version == version)).first()
    if not row:
        raise ValueError("版本不存在。")
    preserve_current(engine, dataset_id)
    activate(engine, row[0])
    return {"status": "restored", "dataset_id": dataset_id, "version": version, "rows": row[0]["rows"], "message": "已原子恢复指定版本；其他版本及实验保留。"}


def recovery_status():
    folder = version_root() / "source-recovery"
    path = folder / "manifest.json"
    if not path.is_file():
        return {"available": False, "status": "not_prepared", "manifest": None}
    manifest = json.loads(path.read_text(encoding="utf-8"))
    available = manifest.get("status") == "completed" and (folder / "recovered.csv").is_file()
    return {"available": available, "status": manifest.get("source_status", "needs_source_validation"), "manifest": manifest}


def recovery_provenance(manifest, folder=None):
    folder = Path(folder) if folder else version_root() / "source-recovery"
    report = folder / "manifest.json"
    quarantine = folder / "quarantine.jsonl"
    return {"recovered_sha256": manifest.get("recovered_sha256"),
        "recovery_manifest_sha256": sha256_file(report) if report.is_file() else None,
        "quarantine_sha256": sha256_file(quarantine) if quarantine.is_file() else None}


def import_recovered(engine, *, cohort_users=1000, seed=42, max_events=200000, chunk_size=10000, snapshot_only=False,
                     source_path=None, recovery_manifest=None):
    """Two-pass selection, then disk-backed cross-chunk event merge."""
    if not 1 <= cohort_users <= 10000 or not 0 <= seed <= 2147483647 or not 100 <= max_events <= 200000 or not 100 <= chunk_size <= 50000:
        raise ValueError("用户数、种子、事件预算或分块大小超出范围。")
    status = recovery_status() if recovery_manifest is None else {"available": True, "manifest": recovery_manifest}
    if not status["available"]:
        raise ValueError("保守重建尚未完成，请先准备固定的恢复产物。")
    manifest = status["manifest"]
    source_path = Path(source_path) if source_path else version_root() / "source-recovery" / "recovered.csv"
    if manifest.get("status") != "completed" or sha256_file(source_path) != manifest.get("recovered_sha256"):
        raise ValueError("恢复产物指纹或完成状态不符；禁止导入。")
    users = set()
    for chunk in pd.read_csv(source_path, dtype=str, usecols=["user_id"], chunksize=chunk_size):
        users.update(chunk.user_id.dropna().astype(str).str.strip())
    ranked = sorted(users, key=lambda user: (hashlib.sha256(f"{seed}:{user}".encode()).digest(), user))
    selected = set(ranked[:cohort_users])
    frame, quality, capabilities = merge_recovered_cohort(source_path, selected, chunk_size, max_events, snapshot_only)
    quality.update(sampling="稳定用户哈希 cohort；扫描恢复文件保留选中用户全部窗口，未截断序列",
        sampling_config={"method": "user_hash_cohort", "seed": seed, "requested_users": cohort_users,
                         "selected_users": len(selected), "total_source_users": len(users),
                         "window_complete": True, "max_events": max_events},
        source_quality=source_quality("reconstructed", source_sha256=manifest.get("source_sha256"),
            **recovery_provenance(manifest, source_path.parent),
            recovery_id=manifest.get("recipe"), reconstruction_recipe=manifest.get("recipe"),
            recovery_quarantined_rows=manifest.get("counts", {}).get("quarantined_rows", 0), warnings=manifest.get("warnings", [])))
    return publish_frame(engine, frame, "shortvideo", "保守重建日志的完整用户窗口 cohort", quality, capabilities, snapshot_only=snapshot_only)


def merge_recovered_cohort(source_path, selected, chunk_size, max_events, snapshot_only):
    """Merge complete histories for a caller-verified input and user set without publishing."""
    from .ingestion import normalize
    raw_rows = invalid_rows = quarantined_rows = 0
    bad_keys = set()
    capabilities = None
    with tempfile.TemporaryDirectory(prefix="pulselens-cohort-") as temporary, closing(sqlite3.connect(Path(temporary) / "events.sqlite")) as db:
        db.execute("CREATE TABLE event_rows (uid TEXT,item TEXT,ts REAL,payload TEXT,PRIMARY KEY(uid,item,ts)) WITHOUT ROWID")
        for chunk in pd.read_csv(source_path, dtype=str, chunksize=chunk_size):
            chosen = chunk.loc[chunk.user_id.astype(str).str.strip().isin(selected)].reset_index(drop=True)
            if chosen.empty:
                continue
            clean, quality, capabilities = normalize(chosen, "shortvideo", row_offset=raw_rows)
            raw_rows += len(chosen)
            invalid_rows += quality["invalid_rows"]
            quarantined_rows += quality["quarantine_rows"]
            bad_keys.update(tuple(key) for key in quality["quarantine_keys"])
            for row in clean.replace({np.nan: None}).to_dict("records"):
                key = (row["user_id"], row["video_id"], row["event_time"])
                previous = db.execute("SELECT payload FROM event_rows WHERE uid=? AND item=? AND ts=?", key).fetchone()
                if previous:
                    pair = pd.DataFrame([json.loads(previous[0]), row])
                    row = event_schema.merge(pair).replace({np.nan: None}).iloc[0].to_dict()
                    if event_schema.feedback_conflict(row["quality_flags"]):
                        bad_keys.add(key)
                db.execute("INSERT OR REPLACE INTO event_rows VALUES (?,?,?,?)", (*key, json.dumps(row, ensure_ascii=False, allow_nan=False)))
            db.commit()
        for key in bad_keys:
            previous = db.execute("SELECT payload FROM event_rows WHERE uid=? AND item=? AND ts=?", key).fetchone()
            if previous:
                quarantined_rows += len(json.loads(previous[0])["source_row_ids"])
            db.execute("DELETE FROM event_rows WHERE uid=? AND item=? AND ts=?", key)
        count = db.execute("SELECT count(*) FROM event_rows").fetchone()[0]
        if not count:
            raise ValueError("当前用户 cohort 清洗后无可用事件。")
        if count > max_events and not snapshot_only:
            raise ValueError(f"完整 cohort 有 {count:,} 条事件，超过 {max_events:,}；请减少用户数，历史不会被截断。")
        # Selected cohorts are bounded by the explicit event budget. Full-file
        # jobs can use snapshot_only with a larger offline memory budget later.
        if count > max_events:
            raise ValueError("离线 cohort 仍超过本次明确预算，请分用户生成多个完整版本。")
        frame = pd.DataFrame([json.loads(row[0]) for row in db.execute("SELECT payload FROM event_rows ORDER BY uid,item,ts")])
    quality = {"raw_rows": raw_rows, "clean_rows": len(frame), "invalid_rows": invalid_rows,
        "quarantine_rows": quarantined_rows, "quarantine_events": len(bad_keys),
        "duplicates": raw_rows - invalid_rows - quarantined_rows - len(frame), "missing_fields": [],
        "replayed_rows": int(frame.watch_ratio.gt(1).sum()), "normalization_version": event_schema.SCHEMA_VERSION,
        "deduplication": "全窗口按复合曝光键跨分块合并；保留完整分类与行为",
        "row_level_flags": {flag: sum(flag in values for values in frame.quality_flags) for flag in sorted({flag for values in frame.quality_flags for flag in values})}}
    return frame, quality, capabilities
