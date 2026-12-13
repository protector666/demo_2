"""Read and export reports, preserving the provenance of every row."""
import io
import json
import uuid
from datetime import datetime, timezone
from typing import Literal

import pandas as pd
from fastapi import HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import select

from . import behavior_query, event_schema, storage
from .report_tables import as_table, experiment_row, time_definition


def register_routes(application, Filters, DatasetId, filtered, overview_payload, safe_cell):
    @application.get("/api/reports")
    def report_list(request: Request, dataset_id: DatasetId = "shortvideo"):
        with request.app.state.engine.connect() as conn:
            return [dict(row) for row in conn.execute(select(storage.reports).where(storage.reports.c.dataset_id == dataset_id).order_by(storage.reports.c.created_at.desc())).mappings()]

    @application.get("/api/reports/export")
    def export(request: Request, filters: Filters,
               kind: Literal["overview", "behaviors", "experiments"] = "overview",
               format: Literal["csv", "xlsx"] = "csv", q: str = Query("", max_length=150),
               sort: behavior_query.SortField = "time", direction: behavior_query.Direction = "desc",
               dataset_version: str | None = Query(None, max_length=80)):
        if q and kind != "behaviors":
            raise HTTPException(422, "关键词仅适用于行为明细。")
        if kind == "experiments":
            dataset = storage.get_dataset(request.app.state.engine, filters["dataset_id"])
            behavior_query.validate(dataset, None, None, None, None)
            frame = ()
        else:
            dataset, frame = filtered(request, filters, keyword=q, ordered=kind == "behaviors", sort=sort, direction=direction)
        if dataset_version is not None and dataset_version != dataset["version"]:
            raise HTTPException(409, "数据版本已切换。请刷新页面，确认样本后再导出。")
        overview_data = None
        if kind == "behaviors":
            rows = behavior_query.records(frame, dataset)
        elif kind == "experiments":
            with request.app.state.engine.connect() as conn:
                found = conn.execute(storage.saved_experiments(dataset["id"])).mappings()
                rows = [experiment_row(row, dataset["version"]) for row in found]
        else:
            overview_data = overview_payload(request, dataset, frame, filters)
            rows = overview_data["kpis"]
        report_frame = as_table(rows, kind, dataset).map(safe_cell)
        notes = {"dataset": dataset["name"], "dataset_version": dataset["version"], "source": dataset["source"],
            "start": str(filters["start"] or ""), "end": str(filters["end"] or ""), "category": filters["category"] or "全部",
            "completion_threshold": filters["completion_threshold"], "rows": len(frame),
            "effective_view": "watch_time > 3 秒", "completion_rate": "watch_time / duration >= completion_threshold；仅计可计算观看比例的记录",
            "click_rate": "未验证，禁止解释为真实视频 CTR", "time": time_definition(dataset),
            "week": filters["week"] if filters["week"] is not None else "全部",
            "precise_time": bool(dataset["capabilities"].get("precise_time")),
            "sampling": dataset["quality"].get("sampling", "文件前 N 行顺序样本，非随机样本"), "deduplication": dataset["quality"].get("deduplication", ""),
            "source_quality_status": dataset["quality"].get("source_quality", {}).get("status", "legacy_unverified"),
            "upstream_verified": False}
        notes["filter_scope"] = "行为记录按所列日期或周次和分类筛选。阈值仅改变指标，不删除事件。"
        if dataset["id"] == storage.KUAIRAND_DATASET_ID:
            notes["exposure_policy"] = filters["exposure_policy"] or "all"
            notes["filter_scope"] = "行为记录按所列日期、分类和曝光方式筛选。完播阈值影响计算结果，事件范围由筛选条件决定。"
        if kind == "experiments":
            notes.update(start="不适用", end="不适用", week="不适用", category="不适用", completion_threshold="不适用",
                rows=len(rows), filter_scope="保存的实验结果；当前行为日期、分类、完播阈值不适用。每行使用该实验自己的 dataset_version、top_k、seed 与 protocol；meta_dataset_version 仅为当前数据版本。")
            if "exposure_policy" in notes:
                notes["exposure_policy"] = "不适用"
        if kind == "behaviors":
            notes.update(query=q, sort=sort, direction=direction)
            notes["filter_scope"] += " 关键词按用户 ID、视频 ID 或标题字面匹配，包含全部匹配页。"
        # CSV carries provenance as regular columns so research scripts remain
        # able to parse it with ordinary read_csv, without metadata preambles.
        if format == "csv":
            for column in [*event_schema.JSON_FIELDS, "source_context"]:
                if column in report_frame:
                    report_frame[column] = report_frame[column].map(lambda value: json.dumps(value, ensure_ascii=False, sort_keys=True))
            for key in ["dataset_version", "source", "start", "end", "week", "time", "category", "completion_threshold", "effective_view", "completion_rate", "click_rate", "sampling", "deduplication", "filter_scope", "precise_time", "source_quality_status", "upstream_verified"]:
                report_frame[f"meta_{key}"] = safe_cell(notes[key])
            if "exposure_policy" in notes:
                report_frame["meta_exposure_policy"] = notes["exposure_policy"]
            if kind == "behaviors":
                report_frame["meta_query"] = safe_cell(q)
                report_frame["meta_sort"] = sort
                report_frame["meta_direction"] = direction
            data = report_frame.to_csv(index=False).encode("utf-8-sig")
            media = "text/csv; charset=utf-8"
        else:
            stream = io.BytesIO()
            with pd.ExcelWriter(stream, engine="openpyxl") as writer:
                report_frame.to_excel(writer, sheet_name="数据", index=False)
                if overview_data is not None:
                    pd.DataFrame(overview_data["categories"]).map(safe_cell).to_excel(writer, sheet_name="分类表现", index=False)
                    pd.DataFrame(overview_data["trend"]).map(safe_cell).to_excel(writer, sheet_name="时间趋势", index=False)
                    if "exposure_comparison" in overview_data:
                        pd.DataFrame(overview_data["exposure_comparison"]).map(safe_cell).to_excel(writer, sheet_name="曝光方式", index=False)
                        daily = overview_data["exposure_daily"]
                        columns = ["period", "exposure_policy", "views", "users", "effective_rate", "avg_watch_time",
                                   "completion_rate", "completion_denominator", "like_rate", "like_denominator"]
                        pd.DataFrame(daily, columns=columns).map(safe_cell).to_excel(writer, sheet_name="逐日曝光", index=False)
                pd.DataFrame([{"key": k, "value": safe_cell(v)} for k, v in notes.items()]).to_excel(writer, sheet_name="口径与来源", index=False)
            data = stream.getvalue()
            media = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        report_id = uuid.uuid4().hex
        name = f"pulselens-{kind}-{dataset['id']}.{format}"
        with request.app.state.engine.begin() as conn:
            conn.execute(storage.reports.insert().values(id=report_id, name=name, kind=kind,
                dataset_id=dataset["id"], created_at=datetime.now(timezone.utc).isoformat(), row_count=len(rows)))
        return StreamingResponse(io.BytesIO(data), media_type=media, headers={"Content-Disposition": f'attachment; filename="{name}"'})
