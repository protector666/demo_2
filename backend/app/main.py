import io
import json
import os
import re
import threading
import uuid
from contextlib import asynccontextmanager
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Annotated, Literal

import pandas as pd
from fastapi import FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy import select

from . import ablation_study, analytics, event_schema, experiment_artifacts, experiment_jobs, ingestion, pipeline, recommendation, storage, vk_ingestion

UploadDatasetId = Literal["shortvideo", "vk_lsvd"]
DatasetId = Literal["shortvideo", "vk_lsvd", "kuairand_pure"]
ExposurePolicy = Literal["standard", "random"]
VERSION = "1.31.0"


def require_recommendation_protocol(dataset):
    if dataset["capabilities"].get("recommendation") is False:
        raise HTTPException(422, "请在推荐实验室使用 KuaiRand-Pure 的随机曝光候选基线。")


class LocalImport(BaseModel):
    dataset_id: Literal["shortvideo"] = "shortvideo"
    limit: int = Field(default=100000, ge=100, le=1000000)


class ExperimentInput(BaseModel):
    dataset_id: DatasetId = "shortvideo"
    algorithm: Literal["popularity", "itemknn", "bpr"] = "popularity"
    top_k: int = Field(default=10, ge=1, le=100)
    seed: int = Field(default=42, ge=0, le=2147483647)


class ExperimentComparison(BaseModel):
    experiment_ids: list[str] = Field(min_length=2, max_length=2)


class StudyInput(BaseModel):
    dataset_id: DatasetId = 'shortvideo'
    top_k: Literal[10] = 10


class RecoveredImport(BaseModel):
    dataset_id: Literal["shortvideo"] = "shortvideo"
    cohort_users: int = Field(1000, ge=1, le=10000)
    seed: int = Field(42, ge=0, le=2147483647)
    max_events: int = Field(200000, ge=100, le=200000)
    chunk_size: int = Field(10000, ge=100, le=50000)


class VKImport(BaseModel):
    cohort_users: int = Field(1000, ge=1, le=10000)
    seed: int = Field(42, ge=0, le=2147483647)
    max_events: int = Field(200000, ge=100, le=200000)


def safe_cell(value):
    """Prevent spreadsheet formula execution, including leading whitespace."""
    if isinstance(value, str):
        value = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", value)
        if value.lstrip().startswith(("=", "+", "-", "@")):
            return "'" + value
    return value


def time_definition(dataset):
    if dataset["time_granularity"] == "week":
        return "official week only; source_row is zero-based, event_time NULL"
    if dataset["id"] == storage.KUAIRAND_DATASET_ID:
        return "KuaiRand time_ms / 1000 (Unix seconds); period is UTC+8 date"
    return "exposed_time epoch seconds; p_date ISO date"


def create_app(database_url=None):
    @asynccontextmanager
    async def lifespan(application):
        application.state.engine = storage.make_engine(database_url)
        application.state.lock = threading.RLock()
        application.state.instance_id = uuid.uuid4().hex
        application.state.experiment_jobs = experiment_jobs.ExperimentJobs(application.state.engine)
        yield
        application.state.experiment_jobs.close()
        application.state.engine.dispose()

    application = FastAPI(title="PulseLens 短视频推荐分析", version=VERSION, lifespan=lifespan)
    application.add_middleware(CORSMiddleware, allow_origins=["http://127.0.0.1:5173", "http://localhost:5173"],
        allow_credentials=False, allow_methods=["GET", "POST"], allow_headers=["Content-Type"])
    from starlette.middleware.trustedhost import TrustedHostMiddleware
    application.add_middleware(TrustedHostMiddleware,
        allowed_hosts=["127.0.0.1", "localhost"] + (["testserver"] if database_url else []))

    @application.middleware("http")
    async def protect_mutations(request: Request, call_next):
        origin = request.headers.get("origin")
        allowed = {str(request.base_url).rstrip("/"), "http://127.0.0.1:5173", "http://localhost:5173"}
        if request.method in {"POST", "PUT", "PATCH", "DELETE"} and origin and origin not in allowed:
            return JSONResponse({"detail": "不允许此来源修改本地数据。"}, status_code=403)
        return await call_next(request)

    def load(request, dataset_id, start=None, end=None, category=None, week=None, exposure_policy=None):
        if start and end and start > end:
            raise HTTPException(422, "开始日期不能晚于结束日期。")
        with request.app.state.lock:
            dataset = storage.get_dataset(request.app.state.engine, dataset_id)
            if not dataset:
                raise HTTPException(404, "数据集不存在。")
            if dataset["status"] != "ready":
                raise HTTPException(409, "该数据集尚未导入，请前往数据管理上传真实数据。")
            if dataset["time_granularity"] == "week" and (start or end):
                raise HTTPException(422, "此数据源只有官方周次，请使用 week 筛选，不能按精确日期筛选。")
            if week is not None and dataset["time_granularity"] != "week":
                raise HTTPException(422, "周次筛选仅适用于 VK-LSVD。")
            if category and dataset["capabilities"].get("category") is False:
                raise HTTPException(422, "此数据源未提供内容分类。")
            frame = storage.read_behaviors(request.app.state.engine, dataset_id,
                start=str(start) if start else None, end=str(end) if end else None,
                category=category, week=week, exposure_policy=exposure_policy)
        return dataset, frame

    def params(dataset_id: DatasetId = "shortvideo", start: date | None = None,
               end: date | None = None, category: str | None = None, week: int | None = Query(None, ge=0, le=26),
               exposure_policy: ExposurePolicy | None = None,
               completion_threshold: float = Query(0.9, ge=0.5, le=1)):
        if exposure_policy is not None and dataset_id != storage.KUAIRAND_DATASET_ID:
            raise HTTPException(422, "曝光方式筛选适用于快手 KuaiRand-Pure。")
        return {"dataset_id": dataset_id, "start": start, "end": end, "category": category, "week": week,
            "exposure_policy": exposure_policy, "completion_threshold": completion_threshold}

    # FastAPI dependency keeps validation and all report filters identical.
    from fastapi import Depends
    Filters = Annotated[dict, Depends(params)]

    def filtered(request, filters):
        return load(request, **{k: v for k, v in filters.items() if k != "completion_threshold"})

    def capability_values(payload, dataset):
        if dataset["capabilities"].get("like"):
            return payload
        if isinstance(payload, list):
            return [capability_values(item, dataset) for item in payload]
        if isinstance(payload, dict):
            return {key: None if key == "like_rate" else capability_values(value, dataset) for key, value in payload.items()}
        return payload

    @application.get("/api/health")
    def health(request: Request):
        engine = request.app.state.engine
        with engine.connect() as conn:
            conn.execute(select(1))
        return {"status": "ok", "database": engine.dialect.name,
            "database_name": engine.url.database if engine.dialect.name == 'mysql' else Path(engine.url.database or '').name,
            "version": VERSION, "capabilities": ["source_quality", "immutable_versions", "complete_user_cohort", "full_event_schema", "unified_evaluation", "experiment_jobs", "paired_bootstrap", "fixed_target_ablation", "matched_positive_pairs", "diversity_reranking", "subgroup_robustness_report", "mysql_double_precision", "official_vk_cohort", "week_filters", "official_vk_benchmark", "gemini_source_catalog", "root_multicategory_analysis", "full_source_parquet", "content_tfidf_benchmark", "hybrid_workspace_ui", "kuairand_pure", "kuairand_exposure_filters", "kuairand_exposure_daily", "kuairand_random_ranking", "kuairand_history_diagnostics", "kuairand_research_report", "kuairand_user_rankings", "kuairand_ndcg_cutoffs", "kuairand_ndcg_rank_bands", "kuairand_ndcg_report_tables", "kuairand_candidate_groups", "kuairand_candidate_contrasts", "kuairand_profile_shuffle", "kuairand_ranking_changes", "kuairand_entry_components", "kuairand_entry_contrast"],
            "service": "pulselens", "process_id": os.getpid(), "instance_id": request.app.state.instance_id}

    @application.get("/api/datasets")
    def dataset_list(request: Request):
        with request.app.state.engine.connect() as conn:
            return [dict(row) for row in conn.execute(select(storage.datasets)).mappings()]

    @application.get("/api/source/recovery")
    def source_recovery():
        try:
            return pipeline.recovery_status()
        except (OSError, ValueError) as exc:
            raise HTTPException(409, "恢复清单无法读取或尚未完成。") from exc

    @application.get("/api/source/vk")
    def vk_source():
        return vk_ingestion.source_status()

    @application.get("/api/source/gemini")
    def gemini_source_catalog(request: Request):
        from . import gemini_source
        try:
            with request.app.state.lock:
                dataset = storage.get_dataset(request.app.state.engine, "shortvideo")
            return gemini_source.status(dataset)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise HTTPException(409, "Gemini 文件目录无法读取，请检查离线审计报告。") from exc

    @application.get("/api/source/gemini/download")
    def gemini_source_download(request: Request):
        return JSONResponse(gemini_source_catalog(request), headers={
            "Content-Disposition": 'attachment; filename="Gemini_job_source_catalog.json"',
            "X-Content-Type-Options": "nosniff"})

    @application.post("/api/import/vk")
    def import_vk(request: Request, body: VKImport):
        try:
            with request.app.state.lock:
                return vk_ingestion.import_vk(request.app.state.engine, **body.model_dump())
        except (ValueError, OSError) as exc:
            raise HTTPException(422, str(exc)) from exc

    @application.get("/api/datasets/{dataset_id}/versions")
    def version_list(request: Request, dataset_id: DatasetId):
        with request.app.state.lock:
            pipeline.preserve_current(request.app.state.engine, dataset_id)
            return pipeline.list_versions(request.app.state.engine, dataset_id)

    @application.post("/api/datasets/{dataset_id}/versions/{version}/restore")
    def version_restore(request: Request, dataset_id: DatasetId, version: str):
        try:
            with request.app.state.lock:
                return pipeline.restore_version(request.app.state.engine, dataset_id, version)
        except (ValueError, OSError) as exc:
            raise HTTPException(422, str(exc)) from exc

    def full_records(frame):
        base = analytics.behavior_records(frame)
        extras = event_schema.defaults(frame)[event_schema.EXTRA_FIELDS].replace({float("nan"): None}).to_dict("records")
        return [{**row, **extra} for row, extra in zip(base, extras)]

    @application.get("/api/actions")
    def action_summary(request: Request, filters: Filters):
        _, frame = filtered(request, filters)
        actions = []
        labels = {"liked": "点赞", "commented": "评论", "shared": "转发", "followed": "关注", "collected": "收藏", "disliked": "负反馈"}
        for key, label in labels.items():
            known = frame.known_fields.map(lambda value: bool(value.get(key)))
            positive = int(frame.loc[known, key].fillna(False).sum())
            actions.append({"key": key, "label": label, "positive": positive, "known": int(known.sum()),
                "unknown": len(frame) - int(known.sum()), "rate": positive / int(known.sum()) if known.any() else None})
        if filters["dataset_id"] == "vk_lsvd":
            records = analytics.behavior_records(frame)
            for key, label in [("opened_comments", "打开评论区"), ("clicked_author", "点击作者主页")]:
                values = [row.get(key) for row in records]
                known = sum(value is not None for value in values)
                positive = sum(value is True for value in values)
                actions.append({"key": key, "label": label, "positive": positive, "known": known,
                    "unknown": len(frame) - known, "rate": positive / known if known else None})
        return {"actions": actions, "total_rows": len(frame)}

    def overview_payload(request, dataset, frame, filters):
        with request.app.state.engine.connect() as conn:
            categories = sorted(conn.execute(select(storage.behaviors.c.category).where(storage.behaviors.c.dataset_id == dataset["id"]).distinct()).scalars()) if dataset["capabilities"].get("category", True) else []
        payload = analytics.overview(frame, dataset, filters["completion_threshold"],
            str(filters["start"]) if filters["start"] else None, str(filters["end"]) if filters["end"] else None, categories)
        if not dataset["capabilities"].get("precise_time"):
            payload["kpis"][0].update(label="已导入观测行数", description=(
                "逐行保留官方观测记录及来源索引，不按用户、视频和周次去重；不代表平台完整曝光。"
                if dataset["capabilities"].get("official_splits") else "缺少精确时间，逐行保留所导入记录；不代表完整曝光。"))
            payload["funnel"][0]["name"] = "已导入事件行数"
        payload["filters"]["week"] = filters["week"]
        if dataset["id"] == storage.KUAIRAND_DATASET_ID:
            policy = filters["exposure_policy"]
            payload["filters"]["exposure_policy"] = policy
            if policy is None:
                threshold = filters["completion_threshold"]
                payload["exposure_comparison"] = analytics.exposure_comparison(frame, threshold)
                payload["exposure_daily"], payload["exposure_shared_window"] = analytics.daily_exposure_comparison(frame, threshold)
            else:
                label = "常规推荐" if policy == "standard" else "随机曝光"
                payload["kpis"][0]["description"] = f"当前筛选命中的 Pure 候选视频池{label}观测。"
        if not dataset["capabilities"].get("like"):
            payload["funnel"] = [row for row in payload["funnel"] if row["name"] != "点赞"]
            for kpi in payload["kpis"]:
                if kpi["key"] == "like_rate":
                    kpi.update(value=None, numerator=None, denominator=None, description="该数据源未提供点赞字段。")
        return capability_values(payload, dataset)

    @application.get("/api/overview")
    def overview(request: Request, filters: Filters):
        dataset, frame = filtered(request, filters)
        return overview_payload(request, dataset, frame, filters)

    @application.get("/api/behaviors")
    def behavior_list(request: Request, filters: Filters, page: int = Query(1, ge=1),
                      page_size: int = Query(20, ge=1, le=100), q: str = Query("", max_length=150)):
        _, frame = filtered(request, filters)
        if q:
            match = frame.user_id.str.contains(q, regex=False) | frame.video_id.str.contains(q, regex=False) | frame.title.str.contains(q, regex=False)
            frame = frame.loc[match]
        frame = frame.sort_values(["event_time", "id"], ascending=False)
        return {"items": full_records(frame.iloc[(page - 1) * page_size: page * page_size]),
            "total": len(frame), "page": page, "page_size": page_size}

    @application.get("/api/users")
    def users(request: Request, filters: Filters, page: int = Query(1, ge=1),
              page_size: int = Query(20, ge=1, le=100), q: str = Query("", max_length=150)):
        dataset, frame = filtered(request, filters)
        rows = analytics.user_rows(frame, filters["completion_threshold"])
        if q:
            rows = [row for row in rows if q in row["user_id"]]
        from collections import Counter
        segments = Counter(row["segment"] for row in rows)
        return capability_values({"items": rows[(page - 1) * page_size:page * page_size], "total": len(rows),
            "page": page, "page_size": page_size, "segments": [{"name": k, "value": v} for k, v in segments.items()]}, dataset)

    @application.get("/api/users/{user_id}")
    def user_detail(request: Request, user_id: str, filters: Filters):
        dataset, frame = filtered(request, filters)
        group = frame.loc[frame.user_id.eq(user_id)]
        if group.empty:
            raise HTTPException(404, "当前筛选中没有该匿名用户。")
        row = analytics.user_rows(group, filters["completion_threshold"])[0]
        # VK periods are canonical week_00–week_26 values. The row ID only breaks ties.
        history_axis = "period" if filters["dataset_id"] == "vk_lsvd" else "event_time"
        row.update(history=full_records(group.sort_values([history_axis, "id"], ascending=False).head(50)))
        if dataset["capabilities"].get("category") is False:
            row.update(categories=[], top_category=None)
        else:
            row["categories"] = [{"name": key, "value": int(count)} for key, count in group.category.value_counts().items()]
        if filters["dataset_id"] == "vk_lsvd":
            row["duration_bands"] = analytics.viewing_duration_distribution(group)
        return capability_values(row, dataset)

    @application.get("/api/bias")
    def bias(request: Request, filters: Filters):
        dataset, frame = filtered(request, filters)
        return capability_values(analytics.bias(frame, filters["completion_threshold"]), dataset)

    @application.get("/api/metrics")
    def metrics(request: Request, dataset_id: DatasetId = "shortvideo", completion_threshold: float = Query(0.9, ge=0.5, le=1)):
        dataset = storage.get_dataset(request.app.state.engine, dataset_id)
        return analytics.metric_definitions(dataset["capabilities"], completion_threshold)

    @application.post("/api/import/local")
    def import_local(request: Request, body: LocalImport):
        try:
            with request.app.state.lock:
                return ingestion.import_local(request.app.state.engine, body.limit)
        except (ValueError, pd.errors.ParserError) as exc:
            raise HTTPException(422, str(exc)) from exc

    @application.post("/api/import/recovered")
    def import_recovered(request: Request, body: RecoveredImport):
        try:
            with request.app.state.lock:
                return pipeline.import_recovered(request.app.state.engine, **body.model_dump(exclude={"dataset_id"}))
        except (ValueError, OSError) as exc:
            raise HTTPException(422, str(exc)) from exc

    @application.post("/api/import/upload")
    async def upload(request: Request, file: UploadFile = File(...), dataset_id: UploadDatasetId = Form("shortvideo"),
                     limit: int = Form(100000, ge=100, le=1000000)):
        if not file.filename or not file.filename.lower().endswith((".csv", ".parquet")):
            raise HTTPException(422, "请上传 UTF-8 CSV 或 Parquet 文件。")
        # Stream to a bounded spooled file; no user filename is used as a path.
        import tempfile
        total = 0
        with tempfile.SpooledTemporaryFile(max_size=8 * 1024 * 1024) as stream:
            while chunk := await file.read(1024 * 1024):
                total += len(chunk)
                if total > 100 * 1024 * 1024:
                    raise HTTPException(413, "上传上限为 100 MiB；大文件请使用本地导入或 CLI。")
                stream.write(chunk)
            stream.seek(0)
            try:
                if file.filename.lower().endswith(".parquet"):
                    try:
                        import pyarrow.parquet as pq
                    except ImportError as exc:
                        raise HTTPException(422, "Parquet 支持需要额外安装 pyarrow；也可先转换为 CSV。") from exc
                    batch = pq.ParquetFile(stream).iter_batches(batch_size=limit)
                    first = next(batch, None)
                    frame = first.to_pandas() if first is not None else pd.DataFrame()
                else:
                    frame = pd.read_csv(stream, nrows=limit, dtype={"user_id": str, "video_id": str, "pid": str, "item_id": str, "root_id": str, "category_id": str})
                with request.app.state.lock:
                    return ingestion.import_frame(request.app.state.engine, frame, dataset_id,
                        f"上传 {Path(file.filename).name} 前 {limit:,} 行（真实数据样本）")
            except (ValueError, UnicodeError, pd.errors.ParserError) as exc:
                raise HTTPException(422, f"导入失败：{exc}") from exc

    @application.get("/api/experiments")
    def experiment_list(request: Request, dataset_id: DatasetId = "shortvideo"):
        with request.app.state.engine.connect() as conn:
            return [dict(row) for row in conn.execute(select(storage.experiments).where(storage.experiments.c.dataset_id == dataset_id).order_by(storage.experiments.c.created_at.desc())).mappings()]

    def evidence(request, experiment_id):
        with request.app.state.engine.connect() as conn:
            row = conn.execute(select(storage.experiments).where(storage.experiments.c.id == experiment_id)).mappings().first()
        if not row:
            raise HTTPException(404, "实验不存在。")
        expected = row['config'].get('artifact', {}).get('sha256')
        try:
            return experiment_artifacts.load_artifact(experiment_id, expected), expected
        except (ValueError, OSError) as exc:
            raise HTTPException(409, str(exc)) from exc

    @application.get("/api/experiments/{experiment_id}/artifact")
    def experiment_evidence(request: Request, experiment_id: str):
        package, _ = evidence(request, experiment_id)
        return JSONResponse(package, headers={"Content-Disposition": f'attachment; filename="experiment-{package["experiment"]["id"]}.json"'})

    @application.get("/api/experiments/{experiment_id}/bundle")
    def experiment_bundle(request: Request, experiment_id: str):
        package, expected = evidence(request, experiment_id)
        try:
            payload = experiment_artifacts.bundle_bytes(package['experiment']['id'], expected)
        except (ValueError, OSError) as exc:
            raise HTTPException(409, str(exc)) from exc
        return StreamingResponse(io.BytesIO(payload), media_type="application/zip",
            headers={"Content-Disposition": f'attachment; filename="experiment-{package["experiment"]["id"]}.zip"'})

    @application.post("/api/experiments/compare")
    def experiment_compare(request: Request, body: ExperimentComparison):
        if body.experiment_ids[0] == body.experiment_ids[1]:
            raise HTTPException(422, "请选择两个不同实验。")
        left, _ = evidence(request, body.experiment_ids[0])
        right, _ = evidence(request, body.experiment_ids[1])
        from .evaluation import paired_comparison
        try:
            return {"left_id": body.experiment_ids[0], "right_id": body.experiment_ids[1],
                **paired_comparison(left['evaluation']['test'], right['evaluation']['test'])}
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @application.post("/api/experiment-jobs", status_code=202)
    def experiment_submit(request: Request, body: ExperimentInput):
        try:
            with request.app.state.lock:
                dataset = storage.get_dataset(request.app.state.engine, body.dataset_id)
                if not dataset or dataset['status'] != 'ready':
                    raise HTTPException(409, "数据集尚未导入。")
                require_recommendation_protocol(dataset)
                if not dataset['capabilities'].get('precise_time'):
                    raise HTTPException(422, "严格时间评估需要精确曝光时间。")
                return request.app.state.experiment_jobs.submit(dataset, body.algorithm, body.top_k, body.seed)
        except (ValueError, OSError) as exc:
            raise HTTPException(422, str(exc)) from exc

    @application.get("/api/experiment-jobs/{job_id}")
    def experiment_job_status(request: Request, job_id: str):
        try:
            return request.app.state.experiment_jobs.get(job_id)
        except ValueError as exc:
            raise HTTPException(404, str(exc)) from exc

    @application.post("/api/experiment-jobs/{job_id}/cancel")
    def experiment_job_cancel(request: Request, job_id: str):
        try:
            return request.app.state.experiment_jobs.cancel(job_id)
        except ValueError as exc:
            raise HTTPException(404, str(exc)) from exc

    @application.get('/api/studies')
    def study_list(request: Request, dataset_id: DatasetId = 'shortvideo'):
        with request.app.state.engine.connect() as conn:
            summaries = conn.execute(select(storage.studies.c.summary).where(storage.studies.c.dataset_id == dataset_id)
                .order_by(storage.studies.c.created_at.desc())).scalars()
            return [row for row in summaries if row.get('schema') in (None, 'fixed-target-ablation-v2')]

    @application.get('/api/studies/{study_id}')
    def study_details(request: Request, study_id: str):
        try:
            require_ablation_study(request, study_id)
            return JSONResponse(ablation_study.load_study(request.app.state.engine, study_id))
        except (ValueError, OSError) as exc:
            raise HTTPException(409, str(exc)) from exc

    @application.get('/api/studies/{study_id}/bundle')
    def study_bundle(request: Request, study_id: str):
        try:
            require_ablation_study(request, study_id)
            stream = ablation_study.bundle_stream(request.app.state.engine, study_id)
        except (ValueError, OSError) as exc:
            raise HTTPException(409, str(exc)) from exc
        def chunks():
            try:
                while block := stream.read(1024 * 1024):
                    yield block
            finally:
                stream.close()
        return StreamingResponse(chunks(), media_type='application/zip',
            headers={'Content-Disposition': f'attachment; filename="study-{study_id}.zip"'})

    def require_ablation_study(request, study_id):
        with request.app.state.engine.connect() as conn:
            summary = conn.execute(select(storage.studies.c.summary).where(storage.studies.c.id == study_id)).scalar()
        if summary and summary.get('schema') not in (None, 'fixed-target-ablation-v2'):
            raise ValueError('此凭证属于另一类研究，请使用对应研究入口。')

    @application.post('/api/study-jobs', status_code=202)
    def study_submit(request: Request, body: StudyInput):
        try:
            with request.app.state.lock:
                dataset = storage.get_dataset(request.app.state.engine, body.dataset_id)
                if not dataset or dataset['status'] != 'ready':
                    raise HTTPException(409, '数据集尚未导入。')
                require_recommendation_protocol(dataset)
                if not dataset['capabilities'].get('precise_time'):
                    raise HTTPException(422, '固定时间研究需要精确曝光时间。')
                return request.app.state.experiment_jobs.submit(dataset, 'ablation_study', body.top_k, 42, kind='study')
        except (ValueError, OSError) as exc:
            raise HTTPException(422, str(exc)) from exc

    def require_study_job(request, job_id):
        try:
            job = request.app.state.experiment_jobs.get(job_id)
        except ValueError as exc:
            raise HTTPException(404, str(exc)) from exc
        if job['config'].get('kind') != 'study':
            raise HTTPException(404, '研究任务不存在。')
        return job

    @application.get('/api/study-jobs/{job_id}')
    def study_job_status(request: Request, job_id: str):
        return require_study_job(request, job_id)

    @application.post('/api/study-jobs/{job_id}/cancel')
    def study_job_cancel(request: Request, job_id: str):
        require_study_job(request, job_id)
        return request.app.state.experiment_jobs.cancel(job_id)

    @application.get("/api/research/results")
    def research_results(request: Request, dataset_id: DatasetId | None = None):
        directory = Path(__file__).resolve().parents[2] / "research" / "outputs"
        dataset = storage.get_dataset(request.app.state.engine, dataset_id) if dataset_id else None
        results = []
        if not directory.is_dir():
            return results
        for path in sorted(directory.glob("*.json")):
            try:
                if path.stat().st_size > 2 * 1024 * 1024:
                    continue
                result = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, UnicodeError, json.JSONDecodeError):
                continue
            if not isinstance(result, dict) or result.get("status") != "completed" or result.get("model") not in {"LightGBM", "SASRec", "LightGCN"}:
                continue
            protocol = result.get("protocol") if isinstance(result.get("protocol"), dict) else {}
            source = protocol.get("source") if isinstance(protocol.get("source"), dict) else {}
            source_known = bool(source.get("dataset_id") and source.get("dataset_version"))
            if dataset and (not source_known or source["dataset_id"] != dataset_id or source["dataset_version"] != dataset["version"]):
                continue
            results.append({key: result.get(key) for key in ["model", "metrics", "feature_importance", "protocol", "versions"]} | {
                "filename": path.name, "source_status": "known" if source_known else "unknown",
                "dataset_id": source.get("dataset_id"), "dataset_version": source.get("dataset_version"),
                "note": "独立研究协议的真实运行结果；预测 AUC/LogLoss 与排序 Recall/NDCG 不作同榜比较。" if source_known else "来源未知，未映射至任何数据集。"})
        return results

    @application.post("/api/experiments")
    def experiment_run(request: Request, body: ExperimentInput):
        dataset, frame = load(request, body.dataset_id)
        require_recommendation_protocol(dataset)
        if not dataset["capabilities"].get("precise_time"):
            raise HTTPException(422, "当前数据缺少精确时间戳，无法验证严格时间划分。请补充时间字段后运行实验。")
        if len(frame) > 200000:
            raise HTTPException(422, "交互式实验上限为 200,000 条清洗事件；请使用有界数据版本或离线研究脚本。")
        try:
            return experiment_jobs.execute(request.app.state.engine, frame, dataset, body.model_dump(), lambda: None)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @application.get("/api/recommendations")
    def recommendations(request: Request, user_id: str = Query(..., max_length=150), dataset_id: DatasetId = "shortvideo",
                        top_k: int = Query(10, ge=1, le=50), algorithm: Literal["popularity", "itemknn"] = "itemknn"):
        dataset, frame = load(request, dataset_id)
        require_recommendation_protocol(dataset)
        if not dataset["capabilities"].get("precise_time"):
            raise HTTPException(422, "离线演示需要经过验证的精确时间戳。")
        if len(frame) > 200000:
            raise HTTPException(422, "离线演示上限为 200,000 条清洗事件。")
        try:
            return recommendation.recommend(frame, user_id, top_k, algorithm)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @application.get("/api/reports")
    def report_list(request: Request, dataset_id: DatasetId = "shortvideo"):
        with request.app.state.engine.connect() as conn:
            return [dict(row) for row in conn.execute(select(storage.reports).where(storage.reports.c.dataset_id == dataset_id).order_by(storage.reports.c.created_at.desc())).mappings()]

    @application.get("/api/reports/export")
    def export(request: Request, filters: Filters,
               kind: Literal["overview", "behaviors", "experiments"] = "overview",
               format: Literal["csv", "xlsx"] = "csv"):
        dataset, frame = filtered(request, filters)
        overview_data = None
        if kind == "behaviors":
            rows = full_records(frame)
        elif kind == "experiments":
            with request.app.state.engine.connect() as conn:
                found = conn.execute(select(storage.experiments).where(storage.experiments.c.dataset_id == dataset["id"])).mappings()
                rows = [{"id": row["id"], "algorithm": row["algorithm"], "created_at": row["created_at"],
                    **row["metrics"], "dataset_version": row["config"].get("dataset_version"),
                    "top_k": row["config"].get("top_k"), "seed": row["config"].get("seed"), "protocol": row["protocol"]} for row in found]
        else:
            overview_data = overview_payload(request, dataset, frame, filters)
            rows = overview_data["kpis"]
        report_frame = pd.DataFrame(rows).map(safe_cell)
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
        notes["filter_scope"] = "行为记录按所列日期或官方周次、分类与阈值筛选；阈值仅改变指标，不删除事件。"
        if dataset["id"] == storage.KUAIRAND_DATASET_ID:
            notes["exposure_policy"] = filters["exposure_policy"] or "all"
            notes["filter_scope"] = "行为记录按所列日期、分类和曝光方式筛选。完播阈值影响计算结果，事件范围由筛选条件决定。"
        if kind == "experiments":
            notes.update(start="不适用", end="不适用", week="不适用", category="不适用", completion_threshold="不适用",
                rows=len(rows), filter_scope="保存的实验结果；当前行为日期、分类、完播阈值不适用。每行使用该实验自己的 dataset_version、top_k、seed 与 protocol；meta_dataset_version 仅为当前数据版本。")
            if "exposure_policy" in notes:
                notes["exposure_policy"] = "不适用"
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

    from .category_analysis import register_routes as register_category_routes
    register_category_routes(application, load, params, safe_cell)
    from .parquet_routes import register_routes as register_parquet_routes
    register_parquet_routes(application, params)
    from .content_routes import register_routes as register_content_routes
    register_content_routes(application)
    from .kuairand_routes import register_routes as register_kuairand_routes
    register_kuairand_routes(application)
    from .matched_routes import router as matched_router
    application.include_router(matched_router)
    from .diversity_routes import router as diversity_router
    application.include_router(diversity_router)
    from .robustness_routes import router as robustness_router
    application.include_router(robustness_router)
    from .vk_routes import router as vk_router
    application.include_router(vk_router)
    dist = Path(__file__).resolve().parents[2] / "frontend" / "dist"
    if dist.is_dir():
        application.mount("/", StaticFiles(directory=dist, html=True), name="frontend")
    return application


app = create_app()
