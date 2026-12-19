"""Root-only multi-label statistics over stored events, never expanded CSV rows."""
import csv
import hashlib
import io
import json
import math
from pathlib import Path
from typing import Annotated, Literal

import pandas as pd
from fastapi import Depends, HTTPException, Query, Request
from fastapi.responses import StreamingResponse

from . import ingestion

AUDIT_PATH = Path(__file__).resolve().parents[2] / "docs/gemini-source-catalog.json"
ACTIONS = ("liked", "commented", "shared", "followed", "collected", "disliked")
UNKNOWN = "__unknown__"
DEFINITIONS = {
    "mode": "root_multi_1_over_m",
    "level": "root (category_level=1)",
    "unit": "当前已激活版本、筛选后的存储事件；不读取展开日志",
    "event_count": "每事件在每个去重后的根分类中计一次；跨分类合计可能超过事件数",
    "contribution": "每事件有 m 个根分类桶时各分摊 1/m；所有桶（含未知）贡献合计等于事件数",
    "unknown": "空分类归未知；无效、未知或非根 ID 合并为一个未知桶，可与已确认根分类共存",
    "feedback": "event_rate=已知正例事件/已知事件；weighted_rate=Σ(w×已知×正例)/Σ(w×已知)，w=1/m；无已知分母返回空值",
    "filter_scope": "先使用全局日期与主分类筛选事件，再统计这些事件的全部根分类；完播阈值不删除事件",
    "limits": "根分类描述性统计；不混合父子层级，不代表平台完整曝光，不用于计算 CTR",
}


def root_taxonomy():
    """Use exactly the audited small dictionary; fail closed if bytes change."""
    try:
        expected = json.loads(AUDIT_PATH.read_text(encoding="utf-8"))["inputs"]["categories"]["sha256"]
        raw = Path(ingestion.CATEGORY_SOURCE).read_bytes()
        if hashlib.sha256(raw).hexdigest() != expected:
            raise ValueError("分类字典与审计哈希不一致")
        roots = {}
        for row in csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))):
            key = row["category_id"].strip()
            if row["category_level"].strip() == "1" and row["root_id"].strip() == key:
                name = row["category_name_cn"].strip()
                if key in roots and roots[key] != name:
                    raise ValueError("根分类名称冲突")
                roots[key] = name
        if not roots:
            raise ValueError("分类字典没有有效根分类")
        return roots, expected
    except (OSError, ValueError, KeyError, UnicodeError) as error:
        raise ValueError("根分类字典不可用，请核对来源审计。") from error


def resolve_roots(ids, roots):
    """One unknown share per event, including partly resolvable multi-label rows."""
    ids = ids if isinstance(ids, list) else []
    valid = {value for value in ids if isinstance(value, str) and value in roots}
    unknown = not valid
    incomplete = unknown or any(not isinstance(value, str) or value not in roots for value in ids)
    if incomplete:
        valid.add(UNKNOWN)
    return valid, unknown, incomplete


def aggregate(frame, roots):
    buckets = {}
    fully_unknown = unresolved = 0
    columns = ["root_ids", "known_fields", *ACTIONS]
    # storage.read_behaviors already returns parsed JSON and boolean feedback.
    for values in frame.reindex(columns=columns).itertuples(index=False, name=None):
        ids, known, *feedback = values
        valid, unknown, incomplete = resolve_roots(ids, roots)
        fully_unknown += unknown
        unresolved += incomplete
        weight = 1 / len(valid)
        known = known if isinstance(known, dict) else {}
        for key in sorted(valid):
            if key not in buckets:
                buckets[key] = {"category_id": key, "name": "未知分类" if key == UNKNOWN else roots[key],
                    "event_count": 0, "contribution": 0.0,
                    **{f"{action}_{measure}": 0 for action in ACTIONS for measure in
                       ("known_events", "positive_events", "known_weight", "positive_weight")}}
            row = buckets[key]
            row["event_count"] += 1
            row["contribution"] += weight
            for action, value in zip(ACTIONS, feedback):
                if known.get(action) is True and pd.notna(value):
                    row[f"{action}_known_events"] += 1
                    row[f"{action}_known_weight"] += weight
                    if bool(value):
                        row[f"{action}_positive_events"] += 1
                        row[f"{action}_positive_weight"] += weight
    rows = sorted(buckets.values(), key=lambda row: (-row["contribution"], row["category_id"]))
    for row in rows:
        row["coverage_rate"] = row["event_count"] / len(frame)
        row["contribution_share"] = row["contribution"] / len(frame)
        for action in ACTIONS:
            count, weight = row[f"{action}_known_events"], row[f"{action}_known_weight"]
            row[f"{action}_unknown_events"] = row["event_count"] - count
            row[f"{action}_unknown_weight"] = row["contribution"] - weight
            row[f"{action}_event_rate"] = row[f"{action}_positive_events"] / count if count else None
            row[f"{action}_weighted_rate"] = row[f"{action}_positive_weight"] / weight if weight else None
    total = math.fsum(row["contribution"] for row in rows)
    return {"rows": rows, "summary": {"events": len(frame), "membership_count": sum(row["event_count"] for row in rows),
        "contribution_sum": total, "conservation_error": total - len(frame),
        "fully_unknown_events": fully_unknown, "unresolved_events": unresolved}}


def register_routes(application, load, filters_dependency, safe_cell):
    Filters = Annotated[dict, Depends(filters_dependency)]

    def analyze(request, filters, expected_version=None):
        if filters["dataset_id"] != "shortvideo":
            raise HTTPException(422, "VK-LSVD 未提供内容分类，不支持根分类多标签统计。")
        dataset, frame = load(request, **{key: value for key, value in filters.items() if key != "completion_threshold"})
        if expected_version is not None and dataset["version"] != expected_version:
            raise HTTPException(409, "数据版本已变化，请刷新多分类统计后重新导出。")
        if not dataset["capabilities"].get("category"):
            raise HTTPException(422, "当前数据源未提供内容分类。")
        try:
            roots, digest = root_taxonomy()
        except ValueError as error:
            raise HTTPException(503, str(error)) from error
        return {"schema": "pulselens-root-category-v1", "dataset": {key: dataset[key] for key in ("id", "name", "version")},
            "filters": {key: str(value) if value is not None else "" for key, value in filters.items()},
            "taxonomy_sha256": digest, "definitions": DEFINITIONS, **aggregate(frame, roots)}

    @application.get("/api/analysis/categories")
    def categories(request: Request, filters: Filters):
        return analyze(request, filters)

    @application.get("/api/analysis/categories/export")
    def export(request: Request, filters: Filters, format: Literal["csv", "xlsx"] = "csv",
               expected_version: str | None = Query(None, max_length=100)):
        payload = analyze(request, filters, expected_version)
        metadata = {"dataset_id": payload["dataset"]["id"], "dataset_version": payload["dataset"]["version"],
            "taxonomy_sha256": payload["taxonomy_sha256"], **payload["definitions"],
            **{f"filter_{key}": value for key, value in payload["filters"].items()}, **payload["summary"]}
        if format == "csv":
            # A scope row preserves definitions and denominators even for empty selections.
            records = [{"row_type": "scope", **{f"meta_{key}": value for key, value in metadata.items()}}]
            records.extend({"row_type": "category", **row, **{f"meta_{key}": value for key, value in metadata.items()}} for row in payload["rows"])
            data = pd.DataFrame(records).map(safe_cell).to_csv(index=False).encode("utf-8-sig")
            media = "text/csv; charset=utf-8"
        else:
            stream = io.BytesIO()
            with pd.ExcelWriter(stream, engine="openpyxl") as writer:
                pd.DataFrame(payload["rows"]).map(safe_cell).to_excel(writer, sheet_name="根分类统计", index=False)
                pd.DataFrame([{"key": key, "value": safe_cell(value)} for key, value in metadata.items()]).to_excel(writer, sheet_name="口径与来源", index=False)
            data = stream.getvalue()
            media = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        return StreamingResponse(io.BytesIO(data), media_type=media,
            headers={"Content-Disposition": f'attachment; filename="pulselens-root-categories.{format}"'})
