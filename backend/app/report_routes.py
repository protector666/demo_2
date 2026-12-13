"""Read reports and record only successfully generated artifacts."""
import tempfile
import uuid
from contextlib import ExitStack
from datetime import datetime, timezone
from typing import Literal

from fastapi import HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from starlette.background import BackgroundTask

from . import behavior_query, report_writer, storage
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
    return notes


def check_version(dataset, requested):
    if requested is not None and requested != dataset["version"]:
        raise HTTPException(409, "数据版本已切换。请刷新页面，确认样本后再导出。")


def write_behaviors(request, stream, filters, version, fmt, q, sort, direction):
    engine = request.app.state.engine
    # Open a single ordered result while holding the version lock. Keep its
    # snapshot for all batches without locking out readers during file creation.
    with ExitStack() as resources:
        with request.app.state.lock:
            dataset, query = selection(engine, **row_filters(filters), keyword=q, ordered=True,
                                       sort=sort, direction=direction)
            check_version(dataset, version)
            stmt = behavior_query.statement(engine, **query)
            conn = resources.enter_context(engine.connect())
            result = resources.enter_context(conn.execution_options(yield_per=report_writer.BATCH_SIZE).execute(stmt))
        notes = metadata(dataset, filters, "behaviors", 0, q, sort, direction)
        batches = report_writer.behavior_batches(result, dataset)
        count = report_writer.write(stream, fmt, batches, notes)
    return dataset, count


def write_summary(request, stream, filters, version, fmt, kind):
    overview = None
    if kind == "experiments":
        engine = request.app.state.engine
        with request.app.state.lock:
            dataset = storage.get_dataset(engine, filters["dataset_id"])
            behavior_query.validate(dataset, None, None, None, None)
            check_version(dataset, version)
            with engine.connect() as conn:
                found = conn.execute(storage.saved_experiments(dataset["id"])).mappings()
                rows = [experiment_row(row, dataset["version"]) for row in found]
        count = len(rows)
    else:
        dataset, frame = filtered(request, filters, projection="overview")
        check_version(dataset, version)
        overview = overview_payload(request, dataset, frame, filters)
        rows, count = overview["kpis"], len(frame)
    notes = metadata(dataset, filters, kind, count, None, None, None)
    report_writer.write(stream, fmt, [as_table(rows, kind, dataset)], notes, overview)
    return dataset, len(rows)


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
            return [dict(row) for row in conn.execute(select(storage.reports).where(storage.reports.c.dataset_id == dataset_id).order_by(storage.reports.c.created_at.desc())).mappings()]

    @application.get("/api/reports/export")
    def export(request: Request, filters: Filters,
               kind: Literal["overview", "behaviors", "experiments"] = "overview",
               format: Literal["csv", "xlsx"] = "csv", q: str = Query("", max_length=150),
               sort: behavior_query.SortField = "time", direction: behavior_query.Direction = "desc",
               dataset_version: str | None = Query(None, max_length=80)):
        if q and kind != "behaviors":
            raise HTTPException(422, "关键词仅适用于行为明细。")
        stream = tempfile.SpooledTemporaryFile(max_size=4 * 1024**2)
        try:
            if kind == "behaviors":
                dataset, count = write_behaviors(request, stream, filters, dataset_version, format, q, sort, direction)
            else:
                dataset, count = write_summary(request, stream, filters, dataset_version, format, kind)
            length = stream.tell()
            stream.seek(0)
            name = f"pulselens-{kind}-{dataset['id']}.{format}"
            with request.app.state.engine.begin() as conn:
                conn.execute(storage.reports.insert().values(id=uuid.uuid4().hex, name=name, kind=kind,
                    dataset_id=dataset["id"], created_at=datetime.now(timezone.utc).isoformat(), row_count=count))
            return StreamingResponse(blocks(stream), media_type=report_writer.MEDIA[format],
                headers={"Content-Disposition": f'attachment; filename="{name}"', "Content-Length": str(length)},
                background=BackgroundTask(stream.close))
        except BaseException:
            stream.close()
            raise
