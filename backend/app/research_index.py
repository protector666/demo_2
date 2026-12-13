"""Reconcile current snapshots with checked research evidence, without writing a registry."""
from math import fsum
from typing import Literal

from fastapi import APIRouter, HTTPException, Path, Request
from sqlalchemy import select

from . import experiment_artifacts, kuairand_comparison, kuairand_routes, storage, vk_benchmark
from .kuairand_benchmark import VERSION_PATTERN
from .report_tables import experiment_row

router = APIRouter()
INVALID_EVIDENCE = (OSError, ValueError, KeyError, TypeError, AttributeError)


def recall_decomposition(pairs):
    """Keep macro and target-weighted differences additive across both cohorts."""
    groups = [dict(label=label, users=0, targets=0, before=0, after=0, deltas=[])
              for label in ("1–10 个目标", "11 个及以上目标")]
    for before, after in pairs:
        goals = set(before["target_ids"])
        if not goals or goals != set(after["target_ids"]):
            raise ValueError("有效观看目标不一致")
        group = groups[int(len(goals) > 10)]
        a, b = (len(goals.intersection(row["ranking"][:10])) for row in (before, after))
        group["users"] += 1
        group["targets"] += len(goals)
        group["before"] += a
        group["after"] += b
        group["deltas"].append((b - a) / len(goals))
    totals = {key: sum(group[key] for group in groups) for key in ("users", "targets", "before", "after")}
    if not totals["users"]:
        raise ValueError("没有可配对的评估用户")
    for group in groups:
        group["macro"] = fsum(group.pop("deltas")) / totals["users"]
        group["micro"] = (group["after"] - group["before"]) / totals["targets"]
    return {**totals, "groups": groups, "macro": fsum(g["macro"] for g in groups),
            "micro": (totals["after"] - totals["before"]) / totals["targets"]}


@router.get("/api/research/kuairand/{version}/recall")
def recall(version: str = Path(pattern=f"^{VERSION_PATTERN}$")):
    try:
        manifest, rankings = kuairand_comparison.read_rankings(version)
        return recall_decomposition(kuairand_comparison.paired_rows(manifest, rankings))
    except INVALID_EVIDENCE as exc:
        raise HTTPException(409, "快手榜单或配对目标无法核验。") from exc


def experiment_index(engine, version, snapshot):
    with engine.connect() as conn:
        rows = conn.execute(select(storage.experiments).where(
            storage.experiments.c.dataset_id == "shortvideo").order_by(
            storage.experiments.c.created_at.desc())).mappings().all()
    entries = []
    for row in rows:
        info = experiment_row(row, version)
        if info["scope"] != "current" or info["snapshot_sha256"] != snapshot:
            continue
        try:
            artifact = row["config"].get("artifact", {})
            package = experiment_artifacts.load_artifact(row["id"], artifact.get("sha256"))
            saved = package["experiment"]
            if (saved["dataset_id"] != row["dataset_id"] or saved["metrics"] != row["metrics"]
                    or saved["algorithm"] != row["algorithm"]
                    or saved["config"] != {k: v for k, v in row["config"].items() if k != "artifact"}):
                continue
            entries.append({"id": row["id"], "fingerprint": info["protocol_fingerprint"],
                            "variant": info["training_variant"], "bundle": f"/api/experiments/{row['id']}/bundle"})
        except INVALID_EVIDENCE:
            continue
    return {"experiments": entries, "other_count": len(rows) - len(entries)}


def evidence(engine, dataset, snapshot):
    version = dataset["version"]
    if dataset["id"] == "shortvideo":
        return experiment_index(engine, version, snapshot)
    if dataset["id"] == "vk_lsvd":
        if not dataset["capabilities"].get("official_splits"):
            return {}
        with engine.connect() as conn:
            ids = conn.scalars(select(storage.studies.c.id).where(
                storage.studies.c.dataset_id == "vk_lsvd").order_by(storage.studies.c.created_at.desc())).all()
        for study_id in ids:
            try:
                result = vk_benchmark.load(engine, study_id)
                if result["dataset_version"] == version and result["snapshot_sha256"] == snapshot:
                    return {"report": f"/api/vk-benchmarks/{study_id}/report",
                            "bundle": f"/api/vk-benchmarks/{study_id}/bundle",
                            "fingerprint": result["protocol_fingerprint"]}
            except INVALID_EVIDENCE:
                continue
        return {}
    result = kuairand_routes.active_benchmark(engine).get("summary")
    if result and result["dataset_version"] == version and result["snapshot_sha256"] == snapshot:
        base = f"/api/research/kuairand/{result['version']}/report"
        return {"report": base, "bundle": base + ".zip", "fingerprint": result["fingerprint"]}
    return {}


@router.get("/api/research/index")
def index(request: Request, dataset_id: Literal["shortvideo", "vk_lsvd", "kuairand_pure"]):
    engine = request.app.state.engine
    dataset = storage.get_dataset(engine, dataset_id)
    if not dataset or dataset["status"] != "ready":
        return {"available": False, "reason": "当前数据源尚未就绪。"}
    with engine.connect() as conn:
        manifest = conn.scalar(select(storage.versions.c.manifest).where(
            storage.versions.c.dataset_id == dataset_id, storage.versions.c.version == dataset["version"]))
    snapshot = (manifest or {}).get("snapshot_sha256")
    result = evidence(engine, dataset, snapshot) if snapshot else {}
    ok = bool(result.get("experiments") or result.get("bundle"))
    return {"available": ok, "dataset_id": dataset_id, "version": dataset["version"],
            "snapshot": snapshot, **result, "reason": None if ok else "当前快照没有通过核验的研究凭证。"}
