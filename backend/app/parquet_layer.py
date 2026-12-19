"""Integrity-checked, bounded read-only scans of the independent analysis layer."""
import json
import math
import re
from collections import defaultdict

import pyarrow as pa
import pyarrow.dataset as ds
import pyarrow.compute as pc

from . import category_analysis
from .parquet_build import RECIPE, analysis_root, digest, event_schema_arrow


def load(version=None):
    parent = analysis_root() / "shortvideo"
    if version is None:
        manifests = [path for path in parent.glob("pq1-*/manifest.json") if re.fullmatch(r"pq1-[0-9a-f]{24}", path.parent.name)]
        if not manifests:
            raise ValueError("全量 Parquet 分析层尚未构建，请运行独立构建命令。")
        version = max(manifests, key=lambda path: json.loads(path.read_text(encoding="utf-8"))["created_at"]).parent.name
    if not re.fullmatch(r"pq1-[0-9a-f]{24}", version):
        raise ValueError("非法分析版本。")
    folder = parent / version
    if folder.resolve().parent != parent.resolve():
        raise ValueError("分析版本路径越界。")
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    if manifest.get("schema") != RECIPE or manifest.get("status") != "completed" or manifest.get("version") != version:
        raise ValueError("分析清单不符合已完成配方。")
    return folder, manifest


def member(folder, entry):
    relative = entry["path"]
    if not isinstance(relative, str) or "\\" in relative or relative.startswith("/"):
        raise ValueError("非法分析文件路径。")
    path = (folder / relative).resolve()
    if not path.is_relative_to(folder.resolve()) or not path.is_file() or path.stat().st_size != entry["bytes"]:
        raise ValueError("分析文件缺失、变化或路径越界。")
    return path


def status():
    try:
        folder, manifest = load()
        for entry in manifest["files"]:
            member(folder, entry)
        return {"available": True, "version": manifest["version"], "manifest_sha256": digest(folder / "manifest.json"),
            "counts": manifest["counts"], "source_quarantined_rows": manifest["source_quarantined_rows"],
            "partitions": manifest["partitions"], "recipe_fingerprint": manifest["recipe_fingerprint"],
            "peak_buffer_rows": manifest["peak_buffer_rows"], "peak_event_rows": manifest["peak_event_rows"],
            "inputs": manifest["recipe"]["inputs"], "freshness_mode": "output_metadata_only",
            "upstream_verified": False, "online_database_modified": False}
    except (OSError, ValueError, KeyError, TypeError):
        return {"available": False, "reason": "全量分析层未就绪或文件元信息不符；请核对独立构建与校验记录。"}


def batches(version=None, *, start=None, end=None, category=None, users=None, batch_rows=2000, columns=None):
    if not 1 <= batch_rows <= 10000 or (start and end and start > end):
        raise ValueError("分析筛选或批次预算不合法。")
    folder, manifest = load(version)
    files = []
    for entry in manifest["files"]:
        if not entry["path"].startswith("events/"):
            continue
        date = entry["path"].split("/")[1].removeprefix("date=")
        if (start and date < start) or (end and date > end):
            continue
        path = member(folder, entry)
        if digest(path) != entry["sha256"]:
            raise ValueError("分析文件 SHA256 不符，拒绝查询。")
        files.append(str(path))
    if not files:
        return
    dataset = ds.dataset(files, format="parquet")
    if dataset.schema != event_schema_arrow():
        raise ValueError("事件 Parquet schema 与冻结配方不符。")
    predicate = ds.scalar(True)
    if start:
        predicate = predicate & (ds.field("period") >= start)
    if end:
        predicate = predicate & (ds.field("period") <= end)
    if category:
        predicate = predicate & (ds.field("category") == category)
    if users is not None:
        if len(users) > 10000:
            raise ValueError("用户筛选超过预算。")
        predicate = predicate & ds.field("user_id").isin(pa.array(sorted(users), type=pa.string()))
    yield from dataset.scanner(columns=columns, filter=predicate, batch_size=batch_rows, batch_readahead=1, fragment_readahead=1, use_threads=False).to_batches()


def query(version=None, *, start=None, end=None, category=None, threshold=.9, users=None, max_unique=1000000):
    if not .5 <= threshold <= 1 or not 1 <= max_unique <= 1000000:
        raise ValueError("查询指标或去重集合预算不合法。")
    folder, manifest = load(version)
    roots, taxonomy_hash = category_analysis.root_taxonomy()
    if taxonomy_hash != manifest["recipe"]["inputs"]["taxonomy"]:
        raise ValueError("查询分类字典与分析版本不符。")
    totals = defaultdict(float)
    unique_users, unique_items = set(), set()
    feedback = {key: {"known": 0, "positive": 0} for key in category_analysis.ACTIONS}
    categories = {}
    scanned = 0
    columns = ["user_id", "video_id", "watch_time", "watch_ratio", "known_fields", "root_ids", *feedback]
    for batch in batches(manifest["version"], start=start, end=end, category=category, users=users,
                         columns=columns, batch_rows=10000):
        if not len(batch):
            continue
        scanned += len(batch)
        unique_users.update(pc.unique(batch.column("user_id")).to_pylist())
        unique_items.update(pc.unique(batch.column("video_id")).to_pylist())
        if len(unique_users) > max_unique or len(unique_items) > max_unique:
            raise ValueError("精确去重集合超过查询预算，未返回抽样结果。")
        watch, ratio = batch.column("watch_time"), batch.column("watch_ratio")
        totals["watch_seconds"] += pc.sum(watch).as_py() or 0
        totals["effective_events"] += pc.sum(pc.greater(watch, 3)).as_py() or 0
        totals["completion_events"] += pc.sum(pc.greater_equal(ratio, threshold)).as_py() or 0
        totals["over_duration_events"] += pc.sum(pc.greater(ratio, 1)).as_py() or 0

        # Decode each distinct flag combination once, preserving false vs missing.
        codes = pc.dictionary_encode(batch.column("known_fields"))
        flags = [json.loads(text) for text in codes.dictionary.to_pylist()]
        for key, item in feedback.items():
            lookup = pa.array([value.get(key) is True for value in flags], type=pa.bool_())
            known = pc.take(lookup, codes.indices)
            item["known"] += pc.sum(known).as_py() or 0
            item["positive"] += pc.sum(pc.and_(known, batch.column(key))).as_py() or 0

        # Only counts and fractional contributions are exposed by this endpoint.
        for group in pc.value_counts(batch.column("root_ids")).to_pylist():
            ids, _, incomplete = category_analysis.resolve_roots(json.loads(group["values"]), roots)
            count = group["counts"]
            if incomplete:
                totals["unresolved_events"] += count
            for key in ids:
                if key not in categories:
                    name = "未知分类" if key == category_analysis.UNKNOWN else roots[key]
                    categories[key] = dict(category_id=key, name=name, event_count=0, contribution=0.0)
                categories[key]["event_count"] += count
                categories[key]["contribution"] += count / len(ids)
    for item in feedback.values():
        item["unknown"] = scanned - item["known"]
        item["rate"] = item["positive"] / item["known"] if item["known"] else None
    rows = sorted(categories.values(), key=lambda row: (-row["contribution"], row["category_id"]))
    return {"scope": "full_recovered_source" if users is None else "explicit_user_subset_of_full_source", "version": manifest["version"],
        "manifest_sha256": digest(folder / "manifest.json"), "source_sha256": manifest["recipe"]["inputs"]["original"],
        "filters": {"start": start, "end": end, "primary_category": category, "completion_threshold": threshold},
        "summary": {"events": scanned, "users": len(unique_users), "videos": len(unique_items),
            "avg_watch_time": totals["watch_seconds"] / scanned if scanned else None,
            "effective_rate": totals["effective_events"] / scanned if scanned else None,
            "completion_rate": totals["completion_events"] / scanned if scanned else None,
            "over_duration_events": int(totals["over_duration_events"]), "unresolved_events": int(totals["unresolved_events"]),
            "membership_count": sum(row["event_count"] for row in rows), "contribution_sum": math.fsum(row["contribution"] for row in rows)},
        "feedback": feedback, "categories": rows, "verification": "SHA256 of every selected event Parquet checked before batch scan",
        "notes": ["独立全来源事件层；不改变在线样本、旧实验或原始来源。", category_analysis.DEFINITIONS["filter_scope"],
            "日期来自曝光epoch东八区；raw_p_date/raw_p_hour及冲突保留。", "来源重建待上游核验，CTR不可计算。"]}
