"""Read-only VK-LSVD import, preserving official rows and complete user windows.

Week/file/row is provenance, not an invented exposure timestamp. Native comment
opens and author clicks stay in source context rather than becoming comments or
video clicks. This module deliberately never calls the tag-expansion merger.
"""
import hashlib
import json
import re
from collections import Counter
from pathlib import Path

import pandas as pd

from . import event_schema

PROJECT = Path(__file__).resolve().parents[3]
REPORT_PATH = PROJECT / "demo_2/docs/vk-source-verification.json"
REPOSITORY = "deepvk/VK-LSVD"
REVISION = "084a18386e149a454dd6dbe0123478e75c6b09ce"
SUBSET = "ur0.01_ir0.01"
PREFIX = f"subsamples/{SUBSET}"
INTERACTION_SCHEMA = {
    "user_id": "uint32", "item_id": "uint32", "place": "uint8", "platform": "uint8",
    "agent": "uint8", "timespent": "uint8", "like": "bool", "dislike": "bool", "share": "bool",
    "bookmark": "bool", "click_on_author": "bool", "open_comments": "bool",
}
ITEM_SCHEMA = {"item_id": "uint32", "author_id": "uint32", "duration": "uint8", "train_interactions_rank": "uint32"}
USER_SCHEMA = {"user_id": "uint32", "age": "uint8", "gender": "uint8", "geo": "uint8", "train_interactions_rank": "uint32"}
ACTION_MAP = {"liked": "like", "shared": "share", "collected": "bookmark", "disliked": "dislike"}


class CohortValidationError(ValueError):
    """An explicit failure with row-preserving diagnostics, before publication."""

    def __init__(self, message, diagnostics):
        super().__init__(message)
        self.diagnostics = diagnostics


def expected_files():
    return [f"{PREFIX}/train/week_{week:02}.parquet" for week in range(25)] + [
        f"{PREFIX}/validation/week_25.parquet", f"{PREFIX}/test/week_26.parquet",
        "metadata/items_metadata.parquet", "metadata/users_metadata.parquet"]


def default_source_root():
    candidates = [PROJECT / "数据集/Gemini_job/VK-LSVD", PROJECT / "数据集/VK-LSVD"]
    return next((root for root in candidates if all((root / name).is_file() for name in expected_files())), candidates[0])


def _load_report(report=None):
    if isinstance(report, dict):
        return report
    return json.loads(Path(report or REPORT_PATH).read_text(encoding="utf-8"))


def _report_files(report):
    """Accept only the independent verifier's complete pinned official report."""
    official = report.get("official") or {}
    if (report.get("schema") != "pulselens-vk-source-verification-v1" or report.get("status") != "passed"
            or report.get("official_bytes_verified") is not True or report.get("repository") != REPOSITORY
            or report.get("subset") != SUBSET or official.get("repository") != REPOSITORY
            or official.get("revision") != REVISION):
        raise ValueError("VK 源文件必须先通过固定官方 revision 的独立校验报告。")
    entries = report.get("files") or []
    local = {entry.get("path"): entry for entry in entries}
    published = official.get("files") or {}
    if len(entries) != 29 or len(local) != 29 or set(local) != set(expected_files()) or set(published) != set(local):
        raise ValueError("VK 校验报告必须且只能包含 29 个规定文件。")
    for name, entry in local.items():
        expected = published[name]
        if (type(entry.get("bytes")) is not int or entry["bytes"] <= 0
                or not isinstance(entry.get("sha256"), str) or not re.fullmatch(r"[a-f0-9]{64}", entry["sha256"])
                or entry["bytes"] != expected.get("bytes") or entry["sha256"] != expected.get("sha256")):
            raise ValueError(f"VK 报告的官方字节证据不一致：{name}")
    return local


def source_status(root=None, *, verification_report=None):
    """Cheap GET status: existence and report summary, never large-file hashing."""
    root = Path(root or default_source_root()).resolve()
    present = sum((root / name).is_file() for name in expected_files())
    verification = {"available": False, "status": "missing", "revision": REVISION}
    try:
        report = _load_report(verification_report)
        _report_files(report)
        verification.update(available=True, status="passed", checked_at=report.get("checked_at"),
                            files=29, official_bytes_verified=True,
                            source_content_fingerprint=report.get("source_content_fingerprint"))
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        verification["status"] = "missing_or_invalid"
    return {"available": present == 29, "root": str(root), "expected_files": 29,
            "present_files": present, "verification": verification}


def _arrow():
    try:
        import pyarrow as pa
        import pyarrow.compute as pc
        import pyarrow.parquet as pq
    except ImportError as error:
        raise ValueError("VK 导入需要安装 requirements.txt 中的 PyArrow。") from error
    return pa, pc, pq


def _sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _checked_path(root, name):
    path = (root / name).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise ValueError(f"VK 规定源文件不存在或位于源目录之外：{name}")
    return path


def verify_source(root=None, *, verification_report=None):
    """Rehash all 29 inputs against independent official SHA evidence."""
    _, _, pq = _arrow()
    root = Path(root or default_source_root()).resolve()
    report = _load_report(verification_report)
    entries = _report_files(report)
    files = []
    for name in expected_files():
        path = _checked_path(root, name)
        expected = entries[name]
        size, sha256 = path.stat().st_size, _sha256(path)
        if size != expected["bytes"] or sha256 != expected["sha256"]:
            raise ValueError(f"VK 源文件 SHA256 与固定官方报告不符：{name}")
        parquet = pq.ParquetFile(path)
        schema = {field.name: str(field.type) for field in parquet.schema_arrow}
        required = ITEM_SCHEMA if name.endswith("items_metadata.parquet") else USER_SCHEMA if name.endswith("users_metadata.parquet") else INTERACTION_SCHEMA
        if (schema != required or schema != expected.get("schema") or parquet.metadata.num_rows != expected.get("rows")
                or parquet.metadata.num_row_groups != expected.get("row_groups")):
            raise ValueError(f"VK Parquet schema/行数与独立报告不符：{name}")
        entry = {"path": name, "bytes": size, "sha256": sha256, "schema": schema,
                 "rows": parquet.metadata.num_rows, "row_groups": parquet.metadata.num_row_groups}
        if name.startswith(PREFIX):
            entry.update(split=name.split("/")[-2], week=int(Path(name).stem[-2:]))
        files.append(entry)
    fingerprint = hashlib.sha256(json.dumps([{key: item[key] for key in ("path", "bytes", "sha256")} for item in files],
                                           sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    if fingerprint != report.get("source_content_fingerprint"):
        raise ValueError("VK 29 文件聚合指纹与独立报告不符。")
    manifest_bytes = (json.dumps(report, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
                      if isinstance(verification_report, dict) else Path(verification_report or REPORT_PATH).read_bytes())
    return {"repository": REPOSITORY, "revision": REVISION, "subset": SUBSET,
            "source_content_fingerprint": fingerprint, "verification_manifest_sha256": hashlib.sha256(manifest_bytes).hexdigest(), "files": files}


def _training_users(root, batch_size):
    _, pc, pq = _arrow()
    users = set()
    for name in expected_files()[:25]:
        for batch in pq.ParquetFile(root / name).iter_batches(batch_size=batch_size, columns=["user_id"]):
            if batch.column(0).null_count:
                raise CohortValidationError("VK 训练用户标识缺失，禁止静默跳过。", {"file": name, "field": "user_id"})
            users.update(pc.unique(batch.column(0)).to_pylist())
    return users


def _cohort_rows(root, selected, max_events, batch_size):
    pa, pc, pq = _arrow()
    values = pa.array(sorted(selected), type=pa.uint32())
    rows, counts, total = [], Counter(), 0
    for name in expected_files()[:27]:
        split, week, offset = name.split("/")[-2], int(Path(name).stem[-2:]), 0
        for batch in pq.ParquetFile(root / name).iter_batches(batch_size=batch_size):
            mask = pc.is_in(batch.column("user_id"), value_set=values)
            indices = pc.indices_nonzero(mask).to_pylist()
            total += len(indices)
            counts[split] += len(indices)
            if total <= max_events:
                chosen = batch.filter(mask).to_pylist()
                rows.extend((row, split, week, name, offset + index) for row, index in zip(chosen, indices))
            else:
                rows.clear()
            offset += len(batch)
    if total > max_events:
        raise CohortValidationError(f"VK 完整 cohort 有 {total:,} 行，超过预算 {max_events:,}；未截断、未发布。",
                                    {"selected_rows": total, "max_events": max_events, "split_counts": dict(counts)})
    return rows, dict(counts)


def _metadata(root, kind, wanted, batch_size):
    pa, pc, pq = _arrow()
    id_field = "item_id" if kind == "items" else "user_id"
    expected = ITEM_SCHEMA if kind == "items" else USER_SCHEMA
    values = pa.array(sorted(wanted), type=pa.uint32())
    found = {}
    for batch in pq.ParquetFile(root / f"metadata/{kind}_metadata.parquet").iter_batches(batch_size=batch_size, columns=list(expected)):
        for row in batch.filter(pc.is_in(batch.column(id_field), value_set=values)).to_pylist():
            key = row[id_field]
            if key in found:
                raise CohortValidationError(f"VK {kind} 元数据主键重复，禁止任意选一条。", {"kind": kind, "duplicate_id": key})
            found[key] = row
    return found


def _canonical_rows(rows, items, users):
    canonical, failures = [], Counter()
    failure_rows = []
    for raw, split, week, name, index in rows:
        item, user = items.get(raw["item_id"]), users.get(raw["user_id"])
        flags = ["precise_time_unavailable", "within_week_chronology_unverified"]
        context = {key: raw[key] for key in ("open_comments", "click_on_author", "place", "platform", "agent")}
        context.update(user_gender=user.get("gender") if user else None, user_geo=user.get("geo") if user else None,
                       user_train_interactions_rank=user.get("train_interactions_rank") if user else None,
                       item_train_interactions_rank=item.get("train_interactions_rank") if item else None)
        provenance = {"dataset": "vk_lsvd", "split": split, "week": week, "file": name, "row": index, "context": context}
        reason = None
        for condition, label in [
            (raw["item_id"] is None, "missing_event_identity"), (item is None, "missing_item_metadata"),
            (item is not None and item["duration"] is None, "missing_duration"),
            (item is not None and item["duration"] == 0, "zero_duration"), (raw["timespent"] is None, "missing_timespent"),
        ]:
            if condition:
                reason = label
                break
        if reason:
            failures[reason] += 1
            failure_rows.append({"reason": reason, **provenance, "user_id": raw["user_id"], "item_id": raw["item_id"]})
            continue
        if user is None:
            flags.append("missing_user_metadata")
        if item["author_id"] is None:
            flags.append("missing_author_metadata")
        if raw["timespent"] == 255:
            flags.append("timespent_uint8_boundary_255")
        if item["duration"] == 255:
            flags.append("duration_uint8_boundary_255")
        known = {field: type(raw[source]) is bool for field, source in ACTION_MAP.items()}
        known.update(commented=False, followed=False, raw_click=False,
                     open_comments=type(raw["open_comments"]) is bool, click_on_author=type(raw["click_on_author"]) is bool)
        flags.extend(f"unknown_{field}" for field, present in known.items() if not present)
        canonical.append({"dataset_id": "vk_lsvd", "user_id": str(raw["user_id"]), "video_id": str(raw["item_id"]),
            "watch_time": float(raw["timespent"]), "duration": float(item["duration"]),
            "watch_ratio": raw["timespent"] / item["duration"], "event_time": None, "period": f"week_{week:02}",
            "category": "未分类", "category_ids": [], "category_paths": [], "root_ids": [], "title": "", "tags": "",
            "author_id": str(item["author_id"]) if item["author_id"] is not None else "", "age": user.get("age") if user else None,
            "gender": str(user["gender"]) if user and user["gender"] is not None else "", "commented": False, "followed": False,
            **{field: raw[source] is True for field, source in ACTION_MAP.items()},
            "known_fields": known, "quality_flags": sorted(flags), "source_row_ids": [provenance]})
    if failures:
        raise CohortValidationError("VK cohort 存在不可计算观看比率的原始记录；完整窗口未发布，详见 diagnostics。",
            {"selected_rows": len(rows), "rejected_rows": sum(failures.values()), "reasons": dict(failures), "rows": failure_rows})
    return event_schema.defaults(pd.DataFrame(canonical))


def prepare_cohort(root=None, *, cohort_users=1000, seed=42, max_events=200000, batch_size=65536, verification_report=None):
    """Return (frame, quality, capabilities, source_identity), with no DB writes.

    All available records of selected *training* users are retained, including
    repeated user/item/week pairs and later official validation/test records.
    Invalid required metadata rejects the entire cohort, never only a bad row.
    """
    if (type(cohort_users) is not int or not 1 <= cohort_users <= 10000 or type(seed) is not int or not 0 <= seed <= 2147483647
            or type(max_events) is not int or not 1 <= max_events <= 200000 or type(batch_size) is not int or not 1 <= batch_size <= 1000000):
        raise ValueError("VK 用户数、固定种子、事件预算或分块大小超出范围。")
    root = Path(root or default_source_root()).resolve()
    identity = verify_source(root, verification_report=verification_report)
    population = _training_users(root, batch_size)
    ranked = sorted(population, key=lambda user: (hashlib.sha256(f"{seed}:{user}".encode()).digest(), user))
    selected = set(ranked[:cohort_users])
    if not selected:
        raise ValueError("VK 训练窗口没有可选择用户。")
    raw, split_counts = _cohort_rows(root, selected, max_events, batch_size)
    items = _metadata(root, "items", {row[0]["item_id"] for row in raw if row[0]["item_id"] is not None}, batch_size)
    users = _metadata(root, "users", selected, batch_size)
    frame = _canonical_rows(raw, items, users)
    # Detect source replacement during decoding before any immutable snapshot or DB write.
    if verify_source(root, verification_report=verification_report) != identity:
        raise ValueError("VK 源文件在导入期间发生变化；未发布。")
    flags = Counter(flag for values in frame.quality_flags for flag in values)
    sampling = {"method": "training_user_sha256_cohort", "seed": seed, "requested_users": cohort_users,
        "selected_users": len(selected), "total_source_train_users": len(population), "window_complete": True,
        "max_events": max_events, "cohort_user_ids": [str(user) for user in sorted(selected)], "split_counts": split_counts}
    protocol = {"id": "vk-official-week-split-v1", "status": "frozen_not_evaluated", "namespace": "vk_lsvd",
        "train_weeks": list(range(25)), "validation_weeks": [25], "test_weeks": [26], "precise_time": False,
        "source_row_base": 0, "provenance_schema": "vk-source-row-v1",
        "within_week_order": "official file row position; not verified exposure chronology", "model_training_performed": False}
    quality = {"raw_rows": len(raw), "clean_rows": len(frame), "invalid_rows": 0, "quarantine_rows": 0, "quarantine_events": 0,
        "duplicates": 0, "preserved_repeat_user_item_week_rows": int(frame.duplicated(["user_id", "video_id", "period"]).sum()),
        "replayed_rows": int(frame.watch_ratio.gt(1).sum()), "row_level_flags": dict(sorted(flags.items())),
        "missing_fields": ["precise_time", "category", "commented", "followed", "raw_click"],
        "normalization_version": "vk-official-rows-v1", "deduplication": "不合并官方事件行；相同用户、视频、周的多行全部保留。",
        "sampling": "固定种子训练用户哈希 cohort，保留其官方 train/validation/test 完整可用窗口；超预算拒绝且不截断。",
        "sampling_config": sampling, "ordering_protocol": protocol,
        "provenance": {"files": identity["files"], "revision": REVISION,
                       "source_sha256": identity["source_content_fingerprint"],
                       "manifest_sha256": identity["verification_manifest_sha256"]},
        "metadata_join": {"items_required": int(frame.video_id.nunique()), "items_matched": len(items),
                          "users_required": len(selected), "users_matched": len(users), "missing_user_rows": flags["missing_user_metadata"]},
        "source_quality": {"status": "official_files_verified", "label": "官方发布文件字节已核对", "upstream_verified": False,
            "detail": "29 个文件的 SHA256 与固定官方 revision 发布字节一致；不代表业务真值或平台曝光无偏。",
            "source_sha256": identity["source_content_fingerprint"], "source_identity": identity,
            "warnings": ["没有精确曝光时间；周内文件行序不是经验证的时间顺序。", "打开评论区不是发表评论；点击作者不是视频 CTR。", "uint8 的 255 边界保留并标记，不直接断言截断或精确时长。"]}}
    capabilities = {"watch_time": True, "precise_time": False, "like": True, "comment": False, "share": True,
        "follow": False, "collect": True, "dislike": True, "author": True, "category": False, "click": False,
        "forward": True, "open_comments": True, "click_on_author": True, "author_click": True,
        "official_split": True, "official_splits": True}
    return frame, quality, capabilities, identity


def import_vk(engine, root=None, *, source_root=None, snapshot_only=False, **options):
    from .pipeline import publish_frame

    if root is not None and source_root is not None and Path(root).resolve() != Path(source_root).resolve():
        raise ValueError("VK root 与 source_root 不能指定不同目录。")
    root = source_root if source_root is not None else root
    frame, quality, capabilities, _ = prepare_cohort(root, **options)
    return publish_frame(engine, frame, "vk_lsvd", f"{REPOSITORY}@{REVISION}:{SUBSET}", quality, capabilities,
                         snapshot_only=snapshot_only)
