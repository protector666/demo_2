"""Read-only VK horizon study and ShortVideo tie diagnostics, always separate."""
import json

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse

from . import evaluation, experiment_artifacts, pipeline, recommendation, storage, window_routes
from .analysis_scope import DatasetId
from .reliability_routes import checked_study

router = APIRouter()
REPORT_SHA = "6fab0cfb4cc047f1594b8bf2d1547cfc0ddfa11312087bbaad101a6975e72555"
SPARSE_SHA = "7960d4f50b7fb0ebb1c65cd1fc3c8d7850cb8a024724e568bf1ad56499c30905"


def sparse_report(previous):
    parent = window_routes.published_report(previous)
    path = experiment_artifacts.PROJECT / "docs/sparse-results.json"
    report = json.loads(path.read_bytes())
    if evaluation.digest(report) != SPARSE_SHA or report["source_sha256"] != evaluation.digest(parent):
        raise ValueError("持平分析与跨窗凭证不符。")
    return report


@router.get("/api/experiments/sparsity")
def sparsity(request: Request, dataset_id: DatasetId, expected_version: str):
    return checked_study(request, dataset_id, expected_version, False, linked=sparse_report)


def weekly_report():
    docs = experiment_artifacts.PROJECT / "docs"
    path = docs / "weekly-plan.json"
    report = json.loads((docs / "weekly-results.json").read_bytes())
    plan = report["plan"]
    if (evaluation.digest(report) != REPORT_SHA or pipeline.sha256_file(path) != report["plan_sha256"]
            or json.loads(path.read_bytes()) != plan or
            pipeline.sha256_file(docs / "vk-source-verification.json") != plan["source_manifest_sha256"]):
        raise ValueError("周次报告、预设方案或 VK 来源清单不符。")
    return report


@router.get("/api/experiments/weekly")
def weekly(request: Request, dataset_id: DatasetId, expected_version: str, download: bool = False):
    def missing():
        reason = "此版本没有匹配的跨周研究。请核对 VK 样本与来源。"
        if download:
            raise HTTPException(409, reason)
        return {"available": False, "reason": reason}

    engine = request.app.state.engine
    dataset = storage.get_dataset(engine, dataset_id)
    if dataset_id != "vk_lsvd" or not dataset or dataset["status"] != "ready":
        return missing()
    if expected_version != dataset["version"]:
        raise HTTPException(409, "VK 版本已变化，请刷新后再试。")
    try:
        report = weekly_report()
        plan = report["plan"]
        if dataset["version"] != plan["excluded_version"]:
            return missing()
        snapshot = recommendation.snapshot_dataset(engine, dataset)
        source = snapshot["quality"]["source_quality"]
        path = pipeline.snapshot_directory(dataset_id, expected_version) / "data.csv"
        if not (snapshot["snapshot_sha256"] == plan["excluded_sha256"] == pipeline.sha256_file(path)
                and source["status"] == "official_files_verified" and source["source_sha256"] == plan["source_sha256"]):
            raise ValueError("VK 样本指纹不符。")
        current = storage.get_dataset(engine, dataset_id)
        if not current or current["status"] != "ready" or current["version"] != expected_version:
            raise ValueError("读取期间 VK 版本变化。")
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        raise HTTPException(409, "无法核验跨周报告、排除样本或来源清单。") from exc
    if download:
        return JSONResponse(report, headers={"Content-Disposition": 'attachment; filename="PulseLens-VK-weekly.json"'})
    return {"available": True, "sha256": REPORT_SHA, "report": report}
