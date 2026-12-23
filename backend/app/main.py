"""Create the application, own its lifespan, and register independent routers."""
import logging
import os
import time
import threading
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select

from . import analysis_routes, dataset_routes, experiment_jobs, experiment_routes, import_routes, storage
from .analysis_scope import load, params
from .export_control import ExportControl
from .change_routes import router as change_router
from .exploration_routes import ExplorationReader, router as exploration_router
from .ranking_diagnostics import SnapshotReader
from .reliability_routes import router as reliability_router
from .window_routes import router as window_router
from .weekly_routes import router as weekly_router
from .report_routes import register_routes as register_report_routes
from .report_writer import safe_cell
from .workbench import VERSION, identify

DIST, BUILD = identify()


def create_app(database_url=None):
    @asynccontextmanager
    async def lifespan(application):
        application.state.engine = storage.make_engine(database_url)
        application.state.lock = threading.RLock()
        application.state.instance_id = uuid.uuid4().hex
        application.state.experiment_jobs = experiment_jobs.ExperimentJobs(application.state.engine)
        application.state.drafts = import_routes.Drafts()
        application.state.exports = ExportControl()
        application.state.ranking_reader = SnapshotReader()
        application.state.exploration_reader = ExplorationReader()
        try:
            yield
        finally:
            application.state.drafts.close()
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

    logger = logging.getLogger("pulselens.requests")

    @application.middleware("http")
    async def track_request(request: Request, call_next):
        started = time.monotonic()
        request.state.trace = uuid.uuid4().hex[:12]
        status = 500
        try:
            response = await call_next(request)
            status = response.status_code
            response.headers["X-Request-ID"] = request.state.trace
            return response
        finally:
            elapsed = round((time.monotonic() - started) * 1000)
            if status >= 400 or elapsed > 3000:
                # Only the registered route template. No query, filename or user ID.
                route = getattr(request.scope.get("route"), "path", "-")
                logger.warning("request=%s method=%s route=%s status=%s elapsed_ms=%s",
                               request.state.trace, request.method, route, status, elapsed)

    @application.exception_handler(Exception)
    async def failed_request(request: Request, exc: Exception):
        trace = getattr(request.state, "trace", "unknown")
        logger.error("request=%s error=%s", trace, type(exc).__name__)
        return JSONResponse({"detail": "服务暂时无法完成请求，请核对任务状态后重试。", "request_id": trace},
                            status_code=500, headers={"X-Request-ID": trace})

    @application.get("/api/health")
    def health(request: Request):
        engine = request.app.state.engine
        with engine.connect() as conn:
            conn.execute(select(1))
        return {"status": "ok", "database": engine.dialect.name,
            "database_name": engine.url.database if engine.dialect.name == 'mysql' else Path(engine.url.database or '').name,
            **BUILD, "capabilities": ["source_quality", "immutable_versions", "complete_user_cohort", "full_event_schema", "unified_evaluation", "experiment_jobs", "paired_bootstrap", "fixed_target_ablation", "matched_positive_pairs", "diversity_reranking", "subgroup_robustness_report", "mysql_double_precision", "official_vk_cohort", "week_filters", "official_vk_benchmark", "gemini_source_catalog", "root_multicategory_analysis", "full_source_parquet", "content_tfidf_benchmark", "hybrid_workspace_ui", "kuairand_pure", "kuairand_exposure_filters", "kuairand_exposure_daily", "kuairand_random_ranking", "kuairand_history_diagnostics", "kuairand_research_report", "kuairand_user_rankings", "kuairand_ndcg_cutoffs", "kuairand_ndcg_rank_bands", "kuairand_ndcg_report_tables", "kuairand_candidate_groups", "kuairand_candidate_contrasts", "kuairand_profile_shuffle", "kuairand_ranking_changes", "kuairand_entry_components", "kuairand_entry_contrast"],
            "service": "pulselens", "process_id": os.getpid(), "instance_id": request.app.state.instance_id}

    application.include_router(dataset_routes.router)
    application.include_router(import_routes.router)
    application.include_router(analysis_routes.router)
    application.include_router(experiment_routes.router)
    application.include_router(reliability_router)
    application.include_router(window_router)
    application.include_router(weekly_router)
    application.include_router(exploration_router)
    application.include_router(change_router)
    register_report_routes(application)

    from .research_index import router as research_index
    application.include_router(research_index)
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
    if DIST:
        application.mount("/", StaticFiles(directory=DIST, html=True), name="frontend")
    return application


app = create_app()
