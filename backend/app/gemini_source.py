"""Read-only audit of the ShortVideo bundle; never re-import or repair source bytes."""
import csv
import json
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
from openpyxl import load_workbook

from . import ingestion, pipeline

AUDIT_PATH = Path(__file__).resolve().parents[2] / "docs" / "gemini-source-catalog.json"
SOURCE_ROOT = ingestion.LOCAL_SOURCE.parent
SCHEMA = "gemini-source-catalog-v1"
SOURCE_FILES = {
    "interactions": ("interaction_filtered.csv", "ShortVideo 行为日志", "恢复、隔离后按完整用户 cohort 导入"),
    "categories": ("categories_cn_en.csv", "分类字典", "补充分类中文名称与层级，不能作为行为日志导入"),
    "dictionary": ("字段描述.xlsx", "字段说明", "核对字段含义与缺失说明，不能作为行为日志导入"),
}
MEANINGS = {
    "click": "原始字段保留；字段说明未定义其业务含义，不能计算真实视频 CTR。",
    "effective_view": "原件没有此列；项目以 watch_time > 3 秒派生有效观看，不代表点击。",
    "category_id": "说明称第三层 ID，但日志另有 category_level；实际层级以逐行核对为准。",
}


def signature(path):
    stat = path.stat()
    return {"bytes": stat.st_size, "mtime_ns": stat.st_mtime_ns}


def input_paths(source_root, recovery_root):
    return {**{key: source_root / item[0] for key, item in SOURCE_FILES.items()},
        "recovered": recovery_root / "recovered.csv", "recovery_manifest": recovery_root / "manifest.json"}


def build_audit(source_root, recovery_root):
    """Offline, bounded-memory full scan. The caller publishes to a new file only."""
    paths = input_paths(Path(source_root), Path(recovery_root))
    before = {key: signature(path) for key, path in paths.items()}
    hashes = {key: pipeline.sha256_file(path) for key, path in paths.items()}
    recovery = json.loads(paths["recovery_manifest"].read_text(encoding="utf-8"))
    if (recovery.get("status") != "completed" or hashes["interactions"] != recovery.get("source_sha256")
            or hashes["recovered"] != recovery.get("recovered_sha256")):
        raise ValueError("原件或重建文件与恢复清单不匹配，停止生成目录。")
    with paths["interactions"].open(encoding="utf-8-sig", newline="") as stream:
        header = next(csv.reader(stream))
    with paths["categories"].open(encoding="utf-8-sig", newline="") as stream:
        categories = [{k: v.strip() for k, v in row.items()} for row in csv.DictReader(stream)]
    by_id = defaultdict(list)
    for row in categories:
        by_id[row["category_id"]].append(row)
    conflicts = []
    for key, rows in sorted(by_id.items()):
        differing = [field for field in ("category_name_cn", "category_name_en", "category_level", "parent_id", "root_id")
            if len({r[field] for r in rows}) > 1]
        if differing:
            conflicts.append({"category_id": key, "fields": differing, "entries": rows})
    workbook = load_workbook(paths["dictionary"], read_only=True, data_only=True)
    try:
        descriptions = {str(row[0]).strip(): {"description": str(row[6] or row[4] or "").strip(),
            "source_type": str(row[2] or "").strip()} for row in workbook.worksheets[0].iter_rows(min_row=2, values_only=True)
            if row[0]}
    finally:
        workbook.close()
    fields = [{"name": field, "in_source": field in header, "in_dictionary": field in descriptions,
        **descriptions.get(field, {"description": "字段说明未提供定义。", "source_type": "未说明"}),
        "note": MEANINGS.get(field, "")} for field in dict.fromkeys([*header, *descriptions])]

    # Counts refer to expanded recovered rows, not de-duplicated exposures or active cohort events.
    combinations = Counter()
    columns = ["category_id", "category_level", "parent_id", "root_id"]
    for chunk in pd.read_csv(paths["recovered"], usecols=columns, dtype=str, keep_default_na=False, chunksize=100000):
        combinations.update({key: int(value) for key, value in chunk.groupby(columns, dropna=False).size().items()})
    counts = Counter(total_rows=sum(combinations.values()))
    unknown_ids = Counter()
    levels = Counter()
    for (category_id, level, parent, root), count in combinations.items():
        levels[level] += count
        choices = by_id.get(category_id, [])
        if not choices:
            counts["unknown_category_rows"] += count
            unknown_ids[category_id] += count
            continue
        counts["known_category_rows"] += count
        if any((r["category_level"], r["parent_id"], r["root_id"]) == (level, parent, root) for r in choices):
            counts["hierarchy_matching_rows"] += count
        else:
            counts["hierarchy_mismatch_rows"] += count
    if counts["total_rows"] != recovery.get("row_count"):
        raise ValueError("重建记录数与恢复清单不符。")
    if before != {key: signature(path) for key, path in paths.items()}:
        raise ValueError("审计期间输入文件发生变化，请重新核对。")
    return {"schema": SCHEMA, "dataset_id": "shortvideo", "created_at": datetime.now(timezone.utc).isoformat(),
        "upstream_verified": False, "inputs": {key: {**before[key], "sha256": hashes[key]} for key in paths},
        "files": [{"key": key, "name": value[0], "role": value[1], "processing": value[2],
            **before[key], "sha256": hashes[key]} for key, value in SOURCE_FILES.items()],
        "recovery": {"retained_expanded_rows": recovery["row_count"], "provisional_event_keys": recovery["unique_events"],
            "quarantined_rows": recovery["counts"]["quarantined_rows"], "users": recovery["users"], "items": recovery["items"]},
        "dictionary": {"source_columns": len(header), "described_fields": len(descriptions),
            "undocumented_columns": sorted(set(header) - descriptions.keys()),
            "dictionary_only_fields": sorted(descriptions.keys() - set(header)), "fields": fields},
        "taxonomy": {"rows": len(categories), "unique_ids": len(by_id),
            "duplicate_ids": sum(len(rows) > 1 for rows in by_id.values()), "conflicts": conflicts,
            "counts": {key: counts[key] for key in ("total_rows", "known_category_rows", "unknown_category_rows",
                "hierarchy_matching_rows", "hierarchy_mismatch_rows")},
            "observed_levels": dict(sorted(levels.items())),
            "unknown_ids": [{"category_id": key, "rows": count} for key, count in sorted(unknown_ids.items())]},
        "limitations": ["文件 SHA256 描述本次审计读取的字节，不证明上游业务真值。",
            "分类覆盖率的分母是全量保留的展开记录，不能解释为独立曝光或用户覆盖率。",
            "英文译名冲突保留原件，未自动选择译名或改写历史分类。",
            "ShortVideo 与 VK-LSVD 独立处理，用户和视频 ID 不跨平台关联。",
            "click 含义与完整曝光分母未核验，CTR 继续禁用。"]}


def status(dataset):
    """Cheap GET: inspect metadata only; never hash a gigabyte or mutate a dataset."""
    if not AUDIT_PATH.is_file():
        return {"available": False, "reason": "尚无 Gemini 文件目录，请先运行离线审计。"}
    if AUDIT_PATH.stat().st_size > 500000:
        raise ValueError("来源目录超过大小限制。")
    audit = json.loads(AUDIT_PATH.read_text(encoding="utf-8"))
    if audit.get("schema") != SCHEMA or audit.get("dataset_id") != "shortvideo":
        raise ValueError("来源目录格式不匹配。")
    paths = input_paths(SOURCE_ROOT, pipeline.version_root() / "source-recovery")
    if set(audit.get("inputs", {})) != set(paths):
        raise ValueError("来源目录缺少输入凭证。")
    checks = []
    for key, path in paths.items():
        try:
            current = signature(path)
            expected = audit["inputs"][key]
            state = "metadata_matches" if all(current[k] == expected[k] for k in current) else "changed"
        except FileNotFoundError:
            state = "missing"
        checks.append({"key": key, "status": state})
    evidence = (dataset or {}).get("quality", {}).get("source_quality", {})
    bound = bool(dataset and dataset.get("id") == "shortvideo" and dataset.get("status") == "ready"
        and evidence.get("source_sha256") == audit["inputs"]["interactions"]["sha256"]
        and evidence.get("recovered_sha256") == audit["inputs"]["recovered"]["sha256"]
        and evidence.get("recovery_manifest_sha256") == audit["inputs"]["recovery_manifest"]["sha256"])
    return {"available": True, "audit": audit, "audit_sha256": pipeline.sha256_file(AUDIT_PATH),
        "freshness": {"mode": "metadata_only", "inputs_match": all(c["status"] == "metadata_matches" for c in checks),
            "checks": checks, "note": "页面仅比较文件大小与修改时间；SHA256 为审计时的记录，不是实时字节复核。"},
        "active": {"version": (dataset or {}).get("version"), "rows": (dataset or {}).get("rows"),
            "users": (dataset or {}).get("users"), "items": (dataset or {}).get("items"), "lineage_matches": bound}}
