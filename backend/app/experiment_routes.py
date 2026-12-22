"""Experiment jobs, evidence, frozen studies and recommendations."""
import io
import json
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select

from . import ablation_study, cohorts, experiment_artifacts, experiment_jobs, ranking_diagnostics, ranking_matrix, recommendation, storage
from .analysis_scope import DatasetId, load


router = APIRouter()


def require_recommendation_protocol(dataset):
    if dataset["capabilities"].get("recommendation") is False:
        raise HTTPException(422, "请在推荐实验室使用 KuaiRand-Pure 的随机曝光候选基线。")


class ExperimentInput(BaseModel):
    dataset_id: DatasetId = "shortvideo"
    algorithm: Literal["popularity", "itemknn", "bpr", "hybrid", "diverse", "lightgbm_rank"] = "popularity"
    top_k: int = Field(default=10, ge=1, le=100)
    seed: int = Field(default=42, ge=0, le=2147483647)


class JobInput(ExperimentInput):
    submission_id: str | None = Field(None, pattern="^[a-f0-9]{32}$")
    expected_version: str | None = Field(default=None, max_length=80)


class ExperimentComparison(BaseModel):
    experiment_ids: list[str] = Field(min_length=2, max_length=2)


class StudyInput(BaseModel):
    dataset_id: DatasetId = 'shortvideo'
    top_k: Literal[10] = 10


RANKING_STUDY_SHA256 = "d9d9aceaf65493a3fe45e1d975092ac7ccb54308a1af3087bc5b6a638cdbe010"


@router.get("/api/ranking-study")
def ranking_study(request: Request, dataset_id: DatasetId = "shortvideo"):
    """Do not display the bundled study on a different source, snapshot or version."""
    unavailable = {"available": False, "reason": "当前版本没有匹配的统一排序研究。"}
    if dataset_id != "shortvideo":
        return unavailable
    engine = request.app.state.engine
    dataset = storage.get_dataset(engine, dataset_id)
    if not dataset or dataset["status"] != "ready":
        return unavailable
    with engine.connect() as conn:
        manifest = conn.scalar(select(storage.versions.c.manifest).where(
            storage.versions.c.dataset_id == dataset_id, storage.versions.c.version == dataset["version"]))
    try:
        report = json.loads((experiment_artifacts.PROJECT / "docs/ranking-lab.json").read_bytes())
        payload = json.dumps(report, sort_keys=True, separators=(",", ":")).encode()
        if experiment_artifacts.digest(payload) != RANKING_STUDY_SHA256:
            raise ValueError
    except (OSError, ValueError) as exc:
        raise HTTPException(409, "统一排序研究文件缺失或内容校验失败。") from exc
    source = report["source"]
    if (source["dataset_id"] != dataset_id or source["dataset_version"] != dataset["version"]
            or source["snapshot_sha256"] != (manifest or {}).get("snapshot_sha256")):
        return unavailable
    return {"available": True, **report}


@router.get("/api/experiments")
def experiment_list(request: Request, dataset_id: DatasetId = "shortvideo"):
    with request.app.state.engine.connect() as conn:
        return [dict(row) for row in conn.execute(storage.saved_experiments(dataset_id)).mappings()]


def evidence(request, experiment_id):
    with request.app.state.engine.connect() as conn:
        row = conn.execute(select(storage.experiments).where(storage.experiments.c.id == experiment_id)).mappings().first()
    if not row:
        raise HTTPException(404, "实验不存在。")
    expected = row['config'].get('artifact', {}).get('sha256')
    try:
        package = experiment_artifacts.load_artifact(experiment_id, expected)
        saved = package["experiment"]
        if (saved["dataset_id"] != row["dataset_id"] or saved["algorithm"] != row["algorithm"]
                or saved["status"] != row["status"]
                or saved["config"] != {k: v for k, v in row["config"].items() if k != "artifact"}
                or saved["metrics"] != row["metrics"]):
            raise ValueError("实验配置或指标与凭证不一致。")
        return package, expected
    except (ValueError, OSError) as exc:
        raise HTTPException(409, str(exc)) from exc


class CaseFocus(BaseModel):
    axis: Literal["activity", "history", "interest"] | None = None
    group: int | None = Field(None, ge=0, le=3)
    q: str = Field("", max_length=150)
    outcome: Literal["all", "hit", "miss", "different", "gain", "loss", "tie", "gap_a", "gap_b"] = "all"
    metric: Literal["ndcg", "recall", "precision"] = "ndcg"
    page: int = Field(1, ge=1)


class MatrixInput(BaseModel):
    experiment_ids: list[str] = Field(min_length=1, max_length=64)
    expected_version: str = Field(min_length=1, max_length=80)
    seed: int = Field(ge=0, le=2147483647)


class DiagnosticInput(BaseModel):
    training_cohort: str | None = Field(None, max_length=2048)
    experiment_ids: list[str] = Field(min_length=1, max_length=2)
    expected_version: str = Field(min_length=1, max_length=80)
    focus: CaseFocus | None = None


@router.post("/api/experiments/matrix")
def matrix(request: Request, body: MatrixInput):
    return verified_analysis(request, body)


@router.post("/api/experiments/diagnostics")
def diagnostics(request: Request, body: DiagnosticInput):
    focus = body.focus
    if focus and body.training_cohort is not None:
        raise HTTPException(422, "训练期群体仅用于独立汇总，不能套用到案例列表。")
    if focus:
        if ((focus.axis is None) != (focus.group is None)
                or (focus.axis and focus.group >= len(ranking_diagnostics.AXES[focus.axis]))
                or (focus.outcome in ("different", "gain", "loss", "tie", "gap_b") and len(body.experiment_ids) != 2)):
            raise HTTPException(422, "请核对群体和案例筛选条件。")
    return verified_analysis(request, body)


def verified_analysis(request, body):
    if len(set(body.experiment_ids)) != len(body.experiment_ids):
        raise HTTPException(422, "请选择不同实验。")
    state = request.app.state
    try:
        dataset = storage.get_dataset(state.engine, "shortvideo")
        if not dataset or dataset["status"] != "ready" or dataset["version"] != body.expected_version:
            raise HTTPException(409, "数据版本已改变，请刷新实验室。")
        cohort = getattr(body, "training_cohort", None)
        rule = cohorts.resolve(cohort, dataset) if cohort is not None else None
        dataset = recommendation.snapshot_dataset(state.engine, dataset)
        packages = [evidence(request, key)[0] for key in body.experiment_ids]
        experiments = [p["experiment"] for p in packages]
        config = experiments[0]["config"]
        for experiment in experiments:
            other = experiment["config"]
            if (experiment["dataset_id"] != "shortvideo" or other["dataset_version"] != dataset["version"]
                    or other["snapshot_sha256"] != dataset["snapshot_sha256"]
                    or other["protocol_fingerprint"] != config["protocol_fingerprint"]
                    or other["top_k"] != config["top_k"]):
                raise HTTPException(422, "只可分析当前清华快照的同协议、同 K 实验。")
            if isinstance(body, MatrixInput) and other["seed"] != body.seed:
                raise HTTPException(422, "矩阵内的实验必须使用同一训练种子。")
        ref = state.ranking_reader.load(dataset, config)
        models = [ranking_diagnostics.verified_rows(ref.plan, p) for p in packages]
        if isinstance(body, MatrixInput):
            result = ranking_matrix.matrix(ref, models, packages)
        elif body.focus:
            result = ranking_diagnostics.cases(ref, models, packages, body.focus)
        else:
            result = ranking_diagnostics.overview(ref, models)
            if rule:
                result["training_cohort"] = ranking_diagnostics.training_summary(ref, models, rule)
        current = storage.get_dataset(state.engine, "shortvideo")
        if not current or current["status"] != "ready" or current["version"] != body.expected_version:
            raise HTTPException(409, "分析期间数据版本已改变，请重新读取。")
        return dict(version=dataset["version"], fingerprint=ref.plan.fingerprint, top_k=config["top_k"],
                    experiment_ids=body.experiment_ids, **result)
    except OSError as exc:
        raise HTTPException(409, "无法读取版本文件，请恢复与实验对应的快照。") from exc
    except (KeyError, TypeError, IndexError, AttributeError) as exc:
        raise HTTPException(409, "实验记录结构不完整，请重新核验凭证。") from exc
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.get("/api/experiments/{experiment_id}/cases")
def experiment_cases(request: Request, experiment_id: str,
                     outcome: Literal["hit", "miss", "all"] = "all",
                     page: int = Query(1, ge=1), q: str = Query("", max_length=150)):
    package, _ = evidence(request, experiment_id)
    test = package["evaluation"]["test"]
    config = package["experiment"]["config"]
    if (test.get("split") != "test" or test.get("protocol_fingerprint") != config["protocol_fingerprint"]
            or test.get("top_k") != config["top_k"]):
        raise HTTPException(409, "测试榜单与保存的实验协议不一致。")
    cases = test["per_user"]
    hits = sum(row["hit_count"] > 0 for row in cases)
    chosen = [row for row in cases if q in row["user_id"]
              and (outcome == "all" or (row["hit_count"] > 0) == (outcome == "hit"))]
    chosen.sort(key=lambda row: row["user_id"])
    fields = ("user_id", "target_ids", "ranking", "hit_count", "recall", "ndcg")
    return {"hits": hits, "misses": len(cases) - hits, "total": len(chosen), "page": page,
            "item": {key: chosen[page - 1][key] for key in fields} if page <= len(chosen) else None}


@router.get("/api/experiments/{experiment_id}/artifact")
def experiment_evidence(request: Request, experiment_id: str):
    package, _ = evidence(request, experiment_id)
    return JSONResponse(package, headers={"Content-Disposition": f'attachment; filename="experiment-{package["experiment"]["id"]}.json"'})


@router.get("/api/experiments/{experiment_id}/bundle")
def experiment_bundle(request: Request, experiment_id: str):
    package, expected = evidence(request, experiment_id)
    try:
        payload = experiment_artifacts.bundle_bytes(package['experiment']['id'], expected)
    except (ValueError, OSError) as exc:
        raise HTTPException(409, str(exc)) from exc
    return StreamingResponse(io.BytesIO(payload), media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="experiment-{package["experiment"]["id"]}.zip"'})


@router.post("/api/experiments/compare")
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


@router.post("/api/experiment-jobs", status_code=202)
def experiment_submit(request: Request, body: JobInput):
    try:
        with request.app.state.lock:
            dataset = storage.get_dataset(request.app.state.engine, body.dataset_id)
            if not dataset or dataset['status'] != 'ready':
                raise HTTPException(409, "数据集尚未导入。")
            require_recommendation_protocol(dataset)
            if not dataset['capabilities'].get('precise_time'):
                raise HTTPException(422, "严格时间评估需要精确曝光时间。")
            if body.expected_version is not None and body.expected_version != dataset["version"]:
                raise HTTPException(409, "样本已切换，未提交本次实验。请刷新并核对版本。")
            return request.app.state.experiment_jobs.submit(dataset, body.algorithm, body.top_k, body.seed,
                                                            submission_id=body.submission_id)
    except (ValueError, OSError) as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("/api/experiment-jobs/{job_id}")
def experiment_job_status(request: Request, job_id: str):
    try:
        return request.app.state.experiment_jobs.get(job_id)
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.post("/api/experiment-jobs/{job_id}/cancel")
def experiment_job_cancel(request: Request, job_id: str):
    try:
        return request.app.state.experiment_jobs.cancel(job_id)
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.get('/api/studies')
def study_list(request: Request, dataset_id: DatasetId = 'shortvideo'):
    with request.app.state.engine.connect() as conn:
        summaries = conn.execute(select(storage.studies.c.summary).where(storage.studies.c.dataset_id == dataset_id)
            .order_by(storage.studies.c.created_at.desc())).scalars()
        return [row for row in summaries if row.get('schema') in (None, 'fixed-target-ablation-v2')]


@router.get('/api/studies/{study_id}')
def study_details(request: Request, study_id: str):
    try:
        require_ablation_study(request, study_id)
        return JSONResponse(ablation_study.load_study(request.app.state.engine, study_id))
    except (ValueError, OSError) as exc:
        raise HTTPException(409, str(exc)) from exc


@router.get('/api/studies/{study_id}/bundle')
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


@router.post('/api/study-jobs', status_code=202)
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


@router.get('/api/study-jobs/{job_id}')
def study_job_status(request: Request, job_id: str):
    return require_study_job(request, job_id)


@router.post('/api/study-jobs/{job_id}/cancel')
def study_job_cancel(request: Request, job_id: str):
    require_study_job(request, job_id)
    return request.app.state.experiment_jobs.cancel(job_id)


@router.get("/api/research/results")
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


@router.post("/api/experiments")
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


@router.get("/api/recommendations")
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
