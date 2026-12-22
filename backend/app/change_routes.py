"""Trace a comparison from the active dataset to its rows or a frozen report."""
from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field

from . import (analytics, behavior_query, change_analysis, change_reports,
               pipeline, recommendation, storage)
from . import evaluation
from .analysis_scope import DatasetId, Filters, filtered

router = APIRouter()


def options(metric: Literal["completion_rate", "effective_rate", "like_rate", "views", "avg_watch_time"] = "completion_rate",
            group_by: Literal["duration", "category", "exposure_policy"] = "duration",
            comparison: Literal["auto", "halves", "previous"] = "auto",
            expected_version: str | None = Query(None, max_length=80)):
    return dict(metric=metric, group_by=group_by, comparison=comparison, expected_version=expected_version)


Options = Annotated[dict, Depends(options)]


class SnapshotError(HTTPException):
    """Separate a missing or modified snapshot from an invalid archived filter."""


def source_info(engine, dataset):
    try:
        expected = recommendation.snapshot_dataset(engine, dataset)["snapshot_sha256"]
        path = pipeline.snapshot_directory(dataset["id"], dataset["version"]) / "data.csv"
        if pipeline.sha256_file(path) != expected:
            raise ValueError
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise SnapshotError(409, "无法核对快照文件与版本清单，请检查数据管理中的对应版本。") from exc
    quality = (dataset.get("quality") or {}).get("source_quality") or {}
    sampling = (dataset.get("quality") or {}).get("sampling_config") or {}
    return dict(dataset_id=dataset["id"], name=dataset["name"], version=dataset["version"],
                weekly=dataset["time_granularity"] == "week", snapshot_sha256=expected,
                quality=quality.get("label") or ("官方发布文件字节已核对"
                        if quality.get("status") == "official_files_verified" else "未标注源文件核验状态"),
                quality_status=quality.get("status"),
                sampling={k: sampling[k] for k in ("method", "selected_users", "seed", "window_complete") if k in sampling})


def compute(request, filters, *, metric, group_by, comparison, expected_version):
    state = request.app.state
    with state.lock:
        dataset = storage.get_dataset(state.engine, filters["dataset_id"])
        behavior_query.validate(dataset, filters["start"], filters["end"], filters["category"], filters["week"])
        if expected_version and dataset["version"] != expected_version:
            raise HTTPException(409, "数据版本已改变，请刷新后重试。")
        if group_by == "category" and not dataset["capabilities"].get("category"):
            raise HTTPException(422, "当前数据源不提供内容分类。")
        if group_by == "exposure_policy" and dataset["id"] != storage.KUAIRAND_DATASET_ID:
            raise HTTPException(422, "曝光方式分组仅适用于 KuaiRand-Pure。")
        if metric == "like_rate" and not dataset["capabilities"].get("like"):
            raise HTTPException(422, "当前数据源不提供点赞。")
        source = source_info(state.engine, dataset)
        # The baseline can precede the selected time window. Keep all other filters.
        _, frame = filtered(request, dict(filters, start=None, end=None, week=None), projection="changes")
    return change_analysis.analyze(frame, source, filters, metric, group_by, comparison)


def require_same(result, expected):
    if result["fingerprint"] != expected:
        raise HTTPException(409, "结果或条件已变化，请重新读取分析后再操作。")


@router.get("/api/change-analysis")
def changes(request: Request, filters: Filters, settings: Options):
    return compute(request, filters, **settings)[0]


@router.get("/api/change-analysis/details")
def details(request: Request, filters: Filters, settings: Options,
            expected: str = Query(pattern="^[a-f0-9]{64}$"), side: Literal["before", "after", "period"] = "after",
            group: str | None = Query(None, max_length=150), period: str | None = None, paired: bool = False,
            page: int = Query(1, ge=1, le=1000000)):
    result, frame = compute(request, filters, **settings)
    require_same(result, expected)
    if paired and (side == "period" or group is not None or not result["diagnostics"]
                   or not result["diagnostics"]["paired"]["shared"]):
        raise HTTPException(422, "同用户复算需要两个可比区间和共同有效用户。")
    if side == "period":
        if group is not None or period not in {p["period"] for p in result["trend"]}:
            raise HTTPException(422, "请选择趋势中的一个实际观测期。")
        part = frame.loc[frame.period.eq(period)]
    else:
        if period is not None or not result["windows"]:
            raise HTTPException(422, "当前没有可复算的对比区间。")
        win = result["windows"][int(side == "after")]
        part = frame.loc[frame.period.between(win["start"], win["end"])]
        if paired:
            other = result["windows"][int(side == "before")]
            mask = frame.period.between(other["start"], other["end"]) & frame.eligible
            users = frame.loc[mask, "user_id"].dropna().unique()
            part = part.loc[part.eligible & part.user_id.isin(users)]
        if group is not None:
            if group not in {row["label"] for row in result["groups"]}:
                raise HTTPException(422, "当前对比不包含该组。")
            part = part.loc[part.segment.eq(group)]
    size = 20
    rows = []
    for row in part.iloc[(page - 1) * size:page * size].itertuples(index=False):
        rows.append(dict(id=row.id, user_id=row.user_id, video_id=row.video_id, period=row.period,
                         label=row.segment, duration=analytics.finite(row.duration),
                         watch_time=analytics.finite(row.watch_time), watch_ratio=analytics.finite(row.watch_ratio),
                         liked=bool(row.liked) if row.known_fields.get("liked") and analytics.finite(row.liked) is not None else None,
                         score=analytics.finite(row.score) if row.eligible else None))
    return dict(page=page, size=size, items=rows, total=change_analysis.summarize(part, settings["metric"]))


class Draft(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    title: str = Field(min_length=1, max_length=80)
    template: Literal["brief", "audit"]
    expected: str = Field(pattern="^[a-f0-9]{64}$")


@router.post("/api/analysis-reports", status_code=201)
def save_report(request: Request, filters: Filters, settings: Options, draft: Draft):
    with request.app.state.lock:
        result, _ = compute(request, filters, **settings)
        require_same(result, draft.expected)
        if not result["rows"]:
            raise HTTPException(422, "当前没有观测记录，不能保存空报告。")
        return change_reports.save(result, draft.title, draft.template)


@router.get("/api/analysis-reports")
def reports(dataset_id: DatasetId):
    return change_reports.catalog(dataset_id)


@router.get("/api/analysis-reports/{key}")
def report(key: str, dataset_id: DatasetId):
    return change_reports.load(dataset_id, key)


@router.get("/api/analysis-reports/{key}/verify")
def verify(request: Request, key: str, dataset_id: DatasetId):
    saved = change_reports.load(dataset_id, key)["analysis"]
    checks = dict(source=None, snapshot=None, filters=None, windows=None, groups=None, trend=None)
    if "diagnostics" in saved:
        checks["diagnostics"] = None
    source = saved["source"]
    scope = dict(saved["filters"])
    for field in ("start", "end"):
        if scope[field]:
            scope[field] = date.fromisoformat(scope[field])
    state = request.app.state
    with state.lock:
        dataset = storage.get_dataset(state.engine, dataset_id)
        checks["source"] = bool(dataset and dataset["status"] == "ready" and dataset["version"] == source["version"])
        if not checks["source"]:
            return dict(checks=checks, reason="当前版本与存档不同或尚未就绪，保留原报告。")
        try:
            live = compute(request, scope, metric=saved["metric"], group_by=saved["group_by"],
                           comparison=saved["comparison"], expected_version=source["version"])[0]
        except HTTPException as exc:
            if isinstance(exc, SnapshotError):
                checks["snapshot"] = False
            return dict(checks=checks, reason=exc.detail)
    checks.update(source=all(live["source"][k] == source[k] for k in source if k != "snapshot_sha256"),
                  snapshot=live["source"]["snapshot_sha256"] == source["snapshot_sha256"],
                  filters=live["filters"] == saved["filters"], groups=live["groups"] == saved["groups"],
                  trend=live["trend"] == saved["trend"],
                  windows=all(live[k] == saved[k] for k in ("windows", "rows", "delta", "rules", "mode")))
    if "diagnostics" in saved:
        checks["diagnostics"] = live["diagnostics"] == saved["diagnostics"]
        fingerprint = live["fingerprint"]
    else:
        # Stage 12 archives predate diagnostics. Verify exactly their original payload.
        fingerprint = evaluation.digest({k: v for k, v in live.items() if k not in ("fingerprint", "diagnostics")})
    return dict(checks=checks, reason="" if fingerprint == saved["fingerprint"] else "复算与存档存在差异。")
