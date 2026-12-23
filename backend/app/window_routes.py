"""Read-only decision report, tied to the same verified development evidence."""
import json
from fastapi import APIRouter, Request

from . import evaluation, experiment_artifacts, pipeline
from .analysis_scope import DatasetId
from .reliability_routes import checked_study

router = APIRouter()
REPORT_SHA = "73b652e684dc05972673f2cc15bb84b2d25669c451466907c6deb5bfa52b1528"


def published_report(previous):
    docs = experiment_artifacts.PROJECT / "docs"
    report = json.loads((docs / "window-results.json").read_bytes())
    path = docs / "window-plan.json"
    plan = report["plan"]
    if (evaluation.digest(report) != REPORT_SHA or pipeline.sha256_file(path) != report["plan_sha256"]
            or json.loads(path.read_bytes()) != plan or evaluation.digest(previous) != plan["previous_report_sha256"]
            or previous["cohort"]["pool_sha256"] != plan["excluded_pool_sha256"]
            or previous["plan"]["exclude_snapshots"] != plan["exclude_snapshots"]):
        raise ValueError("跨窗报告、方案或排除清单不匹配。")
    return report


@router.get("/api/experiments/windows")
def windows(request: Request, dataset_id: DatasetId = "shortvideo", expected_version: str | None = None,
            download: bool = False):
    return checked_study(request, dataset_id, expected_version, download, linked=published_report)
