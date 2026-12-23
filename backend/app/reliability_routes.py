"""Serve only the pinned, anonymous study attached to the active development snapshot."""
import json
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse

from . import evaluation, experiment_artifacts, pipeline, recommendation, storage
from .analysis_scope import DatasetId
from .experiment_routes import evidence

router = APIRouter()
REPORT_SHA = "fa665804fc5b7e3e907740f3862783cb897d2d70a7e8c0397dc0445666e82440"


def published_report():
    docs = experiment_artifacts.PROJECT / "docs"
    report = json.loads((docs / "reliability-results.json").read_bytes())
    if evaluation.digest(report) != REPORT_SHA or pipeline.sha256_file(docs / "reliability-plan.json") != report["plan_sha256"]:
        raise ValueError("复核报告或预设方案的指纹不匹配。")
    return report


@router.get("/api/experiments/reliability")
def reliability(request: Request, dataset_id: DatasetId = "shortvideo", expected_version: str | None = None,
                download: bool = False):
    return checked_study(request, dataset_id, expected_version, download)


def checked_study(request, dataset_id, expected_version, download, *, linked=None):
    """Check the same live development evidence for both independent replications."""
    def unavailable():
        reason = "当前样本没有匹配的独立留出报告。请核对清华数据版本。"
        if download:
            raise HTTPException(409, reason)
        return {"available": False, "reason": reason}

    engine = request.app.state.engine
    dataset = storage.get_dataset(engine, dataset_id)
    if dataset_id != "shortvideo" or not dataset or dataset["status"] != "ready":
        return unavailable()
    if expected_version is not None and dataset["version"] != expected_version:
        raise HTTPException(409, "当前样本已切换，请刷新实验室。")
    try:
        report = published_report()
        source = report["development"]
        if source["source"] != dataset["version"]:
            return unavailable()
        snapshot = recommendation.snapshot_dataset(engine, dataset)
        path = pipeline.snapshot_directory(dataset_id, dataset["version"]) / "data.csv"
        if (source["snapshot_sha256"] != snapshot["snapshot_sha256"]
                or pipeline.sha256_file(path) != source["snapshot_sha256"]):
            raise ValueError("开发快照与留出报告不符。")
        for item in report["plan"]["development_records"]:
            _, digest = evidence(request, item["id"])
            if digest != item["sha256"]:
                raise ValueError("开发实验与复核方案不符。")
        if linked:
            report = linked(report)
        current = storage.get_dataset(engine, dataset_id)
        if not current or current["status"] != "ready" or current["version"] != dataset["version"]:
            raise ValueError("读取期间版本已切换。")
    except (OSError, ValueError, KeyError, TypeError, AttributeError, HTTPException) as exc:
        raise HTTPException(409, "无法核验复核报告、快照或实验凭证，请核对配套文件。") from exc
    if download:
        name = "PulseLens-windows.json" if linked else "PulseLens-reliability.json"
        return JSONResponse(report, headers={"Content-Disposition": f'attachment; filename="{name}"'})
    return {"available": True, "report": report, "sha256": evaluation.digest(report)}
