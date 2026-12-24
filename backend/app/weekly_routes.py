"""Read-only VK horizon and refresh studies plus independent ShortVideo tie diagnostics."""
import json

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse

from . import evaluation, experiment_artifacts, pipeline, recommendation, storage, window_routes
from .analysis_scope import DatasetId
from .reliability_routes import checked_study

router = APIRouter()
REPORT_SHA = "6fab0cfb4cc047f1594b8bf2d1547cfc0ddfa11312087bbaad101a6975e72555"
REFRESH_SHA = "09c4a201f286a2f10afedd31682ad3f47d9d34ae17116857ddeb0ac7a6e03460"
SPARSE_SHA = "7960d4f50b7fb0ebb1c65cd1fc3c8d7850cb8a024724e568bf1ad56499c30905"
CADENCE_SHA = "de57f401c2c8bc71b32cd024064b650daea7f5624c5160accd371ec62bc3b81c"
PROTECTION_SHA = "54ee20e9f174422a081714d09642407f63bd94cca9e980d78b32d58423173e2a"
RERANK_SHA = "b5298253624272e3c9af330cfe6fb526b7e31bdce233f6b50f1a439ffd62a2eb"
QUOTA_SHA = "c4127efc07e48b8169e59c882b58a96a32fd3abd7c2e0a3242795eb28ae7906c"
RETRIEVAL_SHA = "a511127a6ec934f7ce872dc0e19037816e217c32642a5a9f0608ed7caaaf1711"
BUDGET_SHA = "e421071446cd8e049da3fbd4327afc5ede54e1f6f971a7e42fa8025a214f5792"
FUSION_SHA = "006729776f5b8fa8c64dd7c8d7f904cf4031c1f2036fb7d1047bfc19ae11c706"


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


def vk_report(name, digest):
    docs = experiment_artifacts.PROJECT / "docs"
    path = docs / f"{name}-plan.json"
    report = json.loads((docs / f"{name}-results.json").read_bytes())
    plan = report["plan"]
    if (evaluation.digest(report) != digest or pipeline.sha256_file(path) != report["plan_sha256"]
            or json.loads(path.read_bytes()) != plan or
            pipeline.sha256_file(docs / "vk-source-verification.json") != plan["source_manifest_sha256"]):
        raise ValueError("周次报告、预设方案或 VK 来源清单不符。")
    return report


def weekly_report():
    return vk_report("weekly", REPORT_SHA)


def refresh_report():
    report = vk_report("refresh", REFRESH_SHA)
    previous = weekly_report()
    if report["plan"]["previous_sha256"] != evaluation.digest(previous):
        raise ValueError("排除人群与上轮研究不符。")
    return report


def cadence_report():
    report = vk_report("cadence", CADENCE_SHA)
    if report["plan"]["previous_sha256"] != evaluation.digest(refresh_report()):
        raise ValueError("新旧视频拆解与原更新报告不符。")
    return report


def fusion_report():
    report = vk_report("fusion", FUSION_SHA)
    if report["plan"]["previous_sha256"] != evaluation.digest(cadence_report()):
        raise ValueError("融合报告与排除样本不符。")
    return report


def budget_report():
    report = vk_report("budget", BUDGET_SHA)
    if report["plan"]["previous_sha256"] != evaluation.digest(fusion_report()):
        raise ValueError("预算报告与归因凭证不符。")
    return report


def retrieval_report():
    report = vk_report("retrieval", RETRIEVAL_SHA)
    if report["plan"]["previous_sha256"] != evaluation.digest(budget_report()):
        raise ValueError("召回报告与前期目标凭证不符。")
    return report


def quota_report():
    report = vk_report("quota", QUOTA_SHA)
    if report["plan"]["previous_sha256"] != evaluation.digest(retrieval_report()):
        raise ValueError("名额报告与原召回凭证不符。")
    return report


def rerank_report():
    report = vk_report("rerank", RERANK_SHA)
    if report["plan"]["previous_sha256"] != evaluation.digest(quota_report()):
        raise ValueError("重排报告与名额研究凭证不符。")
    return report


def protection_report():
    report = vk_report("protection", PROTECTION_SHA)
    if report["plan"]["previous_sha256"] != evaluation.digest(rerank_report()):
        raise ValueError("保护报告与前期重排凭证不符。")
    return report


@router.get("/api/experiments/protection")
def protection(request: Request, dataset_id: DatasetId, expected_version: str, download: bool = False):
    return checked_vk(request, dataset_id, expected_version, download, protection_report, "protection", "收益保护")


@router.get("/api/experiments/rerank")
def rerank(request: Request, dataset_id: DatasetId, expected_version: str, download: bool = False):
    return checked_vk(request, dataset_id, expected_version, download, rerank_report, "rerank", "个性化重排")


@router.get("/api/experiments/quota")
def quota(request: Request, dataset_id: DatasetId, expected_version: str, download: bool = False):
    return checked_vk(request, dataset_id, expected_version, download, quota_report, "quota", "召回名额")


@router.get("/api/experiments/retrieval")
def retrieval(request: Request, dataset_id: DatasetId, expected_version: str, download: bool = False):
    return checked_vk(request, dataset_id, expected_version, download, retrieval_report, "retrieval", "多路召回")


@router.get("/api/experiments/budget")
def budget(request: Request, dataset_id: DatasetId, expected_version: str, download: bool = False):
    return checked_vk(request, dataset_id, expected_version, download, budget_report, "budget", "未命中与预算")


@router.get("/api/experiments/fusion")
def fusion(request: Request, dataset_id: DatasetId, expected_version: str, download: bool = False):
    return checked_vk(request, dataset_id, expected_version, download, fusion_report, "fusion", "热度融合")


@router.get("/api/experiments/cadence")
def cadence(request: Request, dataset_id: DatasetId, expected_version: str, download: bool = False):
    return checked_vk(request, dataset_id, expected_version, download, cadence_report, "cadence", "重训间隔")


@router.get("/api/experiments/refresh")
def refresh(request: Request, dataset_id: DatasetId, expected_version: str, download: bool = False):
    return checked_vk(request, dataset_id, expected_version, download, refresh_report, "refresh", "动态更新")


@router.get("/api/experiments/weekly")
def weekly(request: Request, dataset_id: DatasetId, expected_version: str, download: bool = False):
    return checked_vk(request, dataset_id, expected_version, download, weekly_report, "weekly", "跨周")


def checked_vk(request, dataset_id, expected_version, download, load, name, title):
    def missing():
        reason = f"此版本没有匹配的{title}研究。请核对 VK 样本与来源。"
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
        report = load()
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
        raise HTTPException(409, f"无法核验{title}报告、排除样本或来源清单。") from exc
    if download:
        return JSONResponse(report, headers={"Content-Disposition": f'attachment; filename="PulseLens-VK-{name}.json"'})
    return {"available": True, "sha256": evaluation.digest(report), "report": report}
