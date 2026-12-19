"""Read reports and record only successfully generated artifacts."""
import tempfile
import uuid
import hashlib
import json
from contextlib import ExitStack
from typing import Literal

from fastapi import HTTPException, Path, Query, Request, Response
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from starlette.background import BackgroundTask

from . import behavior_query, report_history, report_writer, storage
from .analysis_scope import DatasetId, Filters, filtered, row_filters, selection
from .analysis_service import overview_payload
from .report_tables import as_table, experiment_row, time_definition


def metadata(dataset, filters, kind, count, q, sort, direction):
    notes = {"dataset": dataset["name"], "dataset_version": dataset["version"], "source": dataset["source"],
        "start": str(filters["start"] or ""), "end": str(filters["end"] or ""), "category": filters["category"] or "全部",
        "completion_threshold": filters["completion_threshold"], "rows": count,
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
            rows=count, filter_scope="保存的实验结果；当前行为日期、分类、完播阈值不适用。每行使用该实验自己的 dataset_version、top_k、seed 与 protocol；meta_dataset_version 仅为当前数据版本。")
        if "exposure_policy" in notes:
            notes["exposure_policy"] = "不适用"
    if kind == "behaviors":
        notes.update(query=q, sort=sort, direction=direction)
        notes["filter_scope"] += " 关键词按用户 ID、视频 ID 或标题字面匹配，包含全部匹配页。"
    if "cohort" in filters:
        notes["cohort"] = filters["cohort"]
        notes["filter_scope"] += " 先按群体定义确定用户，再应用报表筛选。"
    return notes


def check_version(dataset, requested):
    if requested is not None and requested != dataset["version"]:
        raise HTTPException(409, "数据版本已切换。请刷新页面，确认样本后再导出。")


def columns(kind, dataset, fields):
    available = list(as_table([], kind, dataset).columns)
    if fields is None:
        return available
    selected = fields.split(",")
    if len(selected) != len(set(selected)) or not set(selected).issubset(available):
        raise HTTPException(422, "导出字段为空、重复或不适用于当前数据源。")
    return selected


def summary(request, filters, version, kind):
    if kind == "experiments":
        if "cohort" in filters:
            raise HTTPException(422, "实验报告按冻结协议生成，不能使用观察期群体。")
        engine = request.app.state.engine
        with request.app.state.lock:
            dataset = storage.get_dataset(engine, filters["dataset_id"])
            behavior_query.validate(dataset, None, None, None, None)
            check_version(dataset, version)
            with engine.connect() as conn:
                found = conn.execute(storage.saved_experiments(dataset["id"])).mappings()
                rows = [experiment_row(row, dataset["version"]) for row in found]
        return dataset, rows, len(rows), None
    dataset, frame = filtered(request, filters, projection="overview")
    check_version(dataset, version)
    overview = overview_payload(request, dataset, frame, filters)
    return dataset, overview["kpis"], len(frame), overview


def experiment_signature(rows):
    return hashlib.sha256(json.dumps(rows, sort_keys=True, default=str).encode()).hexdigest()


def config(filters, kind, dataset, fmt, fields, q, sort, direction, signature):
    settings = dict(dataset_id=dataset["id"], dataset_version=dataset["version"], kind=kind,
                    format=fmt, fields=fields)
    if kind == "experiments":
        settings.update(experiment_signature=signature)
    else:
        settings.update(filters)
    if kind == "behaviors":
        settings.update(q=q, sort=sort, direction=direction)
    return settings


def project(batches, selected, checkpoint):
    processed = 0
    for table in batches:
        checkpoint()
        yield table.reindex(columns=selected)
        processed += len(table)
        checkpoint(processed)


def generate(request, stream, filters, version, fmt, kind, fields, q, sort, direction, signature, checkpoint):
    engine = request.app.state.engine
    overview = None
    with ExitStack() as resources:
        if kind == "behaviors":
            with request.app.state.lock:
                dataset, query = selection(engine, **row_filters(filters), keyword=q, ordered=True,
                                           sort=sort, direction=direction)
                check_version(dataset, version)
                stmt = behavior_query.statement(engine, **query)
                selected = columns(kind, dataset, fields)
                direct = set(selected) <= report_writer.DIRECT_FIELDS
                if direct:
                    stmt = stmt.with_only_columns(*(storage.behaviors.c[name] for name in selected))
                conn = resources.enter_context(engine.connect())
                result = resources.enter_context(conn.execution_options(yield_per=report_writer.BATCH_SIZE).execute(stmt))
            batches = report_writer.behavior_batches(result, dataset, direct)
            total = 0
        else:
            dataset, rows, total, overview = summary(request, filters, version, kind)
            if kind == "experiments":
                actual = experiment_signature(rows)
                if signature and actual != signature:
                    raise HTTPException(409, "实验记录已变化，请更新预览后再导出。")
                signature = actual
            batches = [as_table(rows, kind, dataset)]
            selected = columns(kind, dataset, fields)
        notes = metadata(dataset, filters, kind, total, q, sort, direction)
        notes["fields"] = ",".join(selected)
        if signature:
            notes["experiment_signature"] = signature
        count = report_writer.write(stream, fmt, project(batches, selected, checkpoint), notes, overview)
        return dataset, count, config(filters, kind, dataset, fmt, selected, q, sort, direction, signature)


def blocks(stream):
    try:
        while block := stream.read(256 * 1024):
            yield block
    finally:
        stream.close()


def register_routes(application):
    @application.get("/api/reports")
    def report_list(request: Request, dataset_id: DatasetId = "shortvideo"):
        with request.app.state.engine.connect() as conn:
            return [report_history.with_settings(row) for row in conn.execute(select(storage.reports).where(storage.reports.c.dataset_id == dataset_id).order_by(storage.reports.c.created_at.desc())).mappings()]

    @application.get("/api/reports/preview")
    def preview(request: Request, filters: Filters,
                kind: Literal["overview", "behaviors", "experiments"] = "overview",
                q: str = Query("", max_length=150), sort: behavior_query.SortField = "time",
                direction: behavior_query.Direction = "desc",
                dataset_version: str | None = Query(None, max_length=80)):
        if q and kind != "behaviors":
            raise HTTPException(422, "关键词仅适用于行为明细。")
        if kind == "behaviors":
            dataset, (frame, total) = filtered(request, filters, keyword=q, ordered=True, page=(1, 5),
                                               sort=sort, direction=direction)
            check_version(dataset, dataset_version)
            rows = behavior_query.records(frame, dataset)
            overview = None
        else:
            dataset, rows, total, overview = summary(request, filters, dataset_version, kind)
        return dict(fields=columns(kind, dataset, None), dataset_version=dataset["version"], total=total,
                    items=rows if overview else rows[:5], trend=overview["trend"] if overview else [],
                    experiment_signature=experiment_signature(rows) if kind == "experiments" else None)

    @application.get("/api/reports/exports/{token}")
    def export_status(request: Request, response: Response, token: str = Path(pattern="^[a-f0-9]{32}$")):
        response.headers["Cache-Control"] = "no-store"
        return request.app.state.exports.status(token)

    @application.post("/api/reports/exports/{token}/cancel")
    def cancel_export(request: Request, token: str = Path(pattern="^[a-f0-9]{32}$")):
        return request.app.state.exports.cancel(token)

    @application.get("/api/reports/export")
    def export(request: Request, filters: Filters,
               kind: Literal["overview", "behaviors", "experiments"] = "overview",
               format: Literal["csv", "xlsx"] = "csv", q: str = Query("", max_length=150),
               sort: behavior_query.SortField = "time", direction: behavior_query.Direction = "desc",
               fields: str | None = Query(None, max_length=4096),
               export_id: str | None = Query(None, pattern="^[a-f0-9]{32}$"),
               experiment_signature: str | None = Query(None, pattern="^[a-f0-9]{64}$"),
               dataset_version: str | None = Query(None, max_length=80)):
        if q and kind != "behaviors":
            raise HTTPException(422, "关键词仅适用于行为明细。")
        if experiment_signature and kind != "experiments":
            raise HTTPException(422, "实验指纹仅适用于实验报告。")
        token = export_id or uuid.uuid4().hex
        control = request.app.state.exports
        with control.start(token) as checkpoint:
            stream = tempfile.SpooledTemporaryFile(max_size=4 * 1024**2)
            try:
                dataset, count, settings = generate(request, stream, filters, dataset_version, format, kind,
                                                    fields, q, sort, direction, experiment_signature, checkpoint)
                length = stream.tell()
                stream.seek(0)
                name = f"pulselens-{kind}-{dataset['id']}.{format}"
                identity = control.publish(token, checkpoint, lambda: report_history.publish(
                    request.app.state.engine, dataset, kind, name, count, settings))
                return StreamingResponse(blocks(stream), media_type=report_writer.MEDIA[format],
                    headers={"Content-Disposition": f'attachment; filename="{name}"', "Content-Length": str(length),
                             "Cache-Control": "no-store", "X-Report-ID": identity},
                    background=BackgroundTask(stream.close))
            except BaseException:
                stream.close()
                raise
