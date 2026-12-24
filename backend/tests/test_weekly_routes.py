"""Source separation, download integrity and links to the original snapshots."""
import json
import pytest

from app import reliability_routes, weekly_routes as routes


def test_studies_cannot_be_displayed_for_another_source(client):
    url = "/api/experiments/weekly"
    params = dict(dataset_id="shortvideo", expected_version="old")
    assert not client.get(url, params=params).json()["available"]
    assert client.get(url, params={**params,"download":1}).status_code == 409
    response = client.get("/api/experiments/sparsity", params={**params,"dataset_id":"vk_lsvd"})
    assert not response.json()["available"]
    assert client.get(url).status_code == 422


def test_weekly_publication_rejects_missing_or_changed_files(tmp_path, monkeypatch):
    report = routes.weekly_report()
    assert report["history"]["overlap"] == 0
    assert sum(r["users"] for r in report["bands"]) == report["panel"]["users"]
    previous = reliability_routes.published_report()
    audit = routes.sparse_report(previous)
    assert audit["counts"]["neither"] + audit["counts"]["tied_with_hit"] == 2139
    docs = tmp_path / "docs"
    docs.mkdir()
    original = routes.experiment_artifacts.PROJECT / "docs"
    for name in ("weekly-results.json","weekly-plan.json","vk-source-verification.json",
                 "sparse-results.json","window-results.json","window-plan.json"):
        (docs/name).write_bytes((original/name).read_bytes())
    monkeypatch.setattr(routes.experiment_artifacts, "PROJECT", tmp_path)
    for name in ("weekly-results.json","weekly-plan.json","vk-source-verification.json"):
        (docs/name).write_bytes(b"{}")
        with pytest.raises((KeyError,ValueError)):
            routes.weekly_report()
        (docs/name).write_bytes((original/name).read_bytes())
    audit["counts"]["neither"] += 1
    (docs/"sparse-results.json").write_text(json.dumps(audit))
    with pytest.raises(ValueError):
        routes.sparse_report(previous)


@pytest.mark.parametrize("name,load,sha", [("rerank",routes.rerank_report,routes.RERANK_SHA),
                                           ("quota",routes.quota_report,routes.QUOTA_SHA),
                                           ("retrieval",routes.retrieval_report,routes.RETRIEVAL_SHA),
                                           ("budget",routes.budget_report,routes.BUDGET_SHA),
                                           ("fusion",routes.fusion_report,routes.FUSION_SHA),
                                           ("weekly",routes.weekly_report,routes.REPORT_SHA),
                                           ("cadence",routes.cadence_report,routes.CADENCE_SHA),
                                           ("refresh",routes.refresh_report,routes.REFRESH_SHA)])
def test_vk_current_file_download_and_switch_guard(client, monkeypatch, name, load, sha):
    plan = load()["plan"]
    active = dict(id="vk_lsvd", status="ready", version=plan["excluded_version"],
                  quality=dict(source_quality=dict(status="official_files_verified",
                                                   source_sha256=plan["source_sha256"])))
    monkeypatch.setattr(routes.storage, "get_dataset", lambda *_:active)
    monkeypatch.setattr(routes.recommendation, "snapshot_dataset",
                        lambda *_:dict(**active,snapshot_sha256=plan["excluded_sha256"]))
    original = routes.pipeline.sha256_file
    monkeypatch.setattr(routes.pipeline, "sha256_file",
                        lambda p: plan["excluded_sha256"] if p.name == "data.csv" else original(p))
    url = "/api/experiments/" + name
    params = dict(expected_version=active["version"], dataset_id=active["id"])
    assert client.get(url,params=params).json()["sha256"] == sha
    response = client.get(url,params={**params,"download":1})
    assert response.json() == load() and name+".json" in response.headers["content-disposition"]
    assert client.get(url,params={**params,"expected_version":"old"}).status_code == 409
    active["quality"]["source_quality"]["source_sha256"] = "other"
    assert client.get(url,params=params).status_code == 409
    active["quality"]["source_quality"]["source_sha256"] = plan["source_sha256"]
    versions = iter([active,{**active,"version":"other"}])
    monkeypatch.setattr(routes.storage, "get_dataset", lambda *_:next(versions))
    assert client.get(url,params={**params,"download":1}).status_code == 409


@pytest.mark.parametrize("study,load", [("refresh",routes.refresh_report),("cadence",routes.cadence_report),
                                       ("fusion",routes.fusion_report),("budget",routes.budget_report),
                                       ("retrieval",routes.retrieval_report),("quota",routes.quota_report),
                                       ("rerank",routes.rerank_report)])
def test_refresh_requires_both_original_and_new_evidence(tmp_path, monkeypatch, client, study, load):
    url = "/api/experiments/" + study
    assert client.get(url).status_code == 422
    params = dict(dataset_id="shortvideo", expected_version="other")
    assert not client.get(url,params=params).json()["available"]
    assert client.get(url,params={**params,"download":1}).status_code == 409
    docs = tmp_path / "docs"
    docs.mkdir()
    original = routes.experiment_artifacts.PROJECT / "docs"
    files = ["refresh-plan.json","refresh-results.json","weekly-plan.json","weekly-results.json",
             "vk-source-verification.json"]
    if study == "rerank":
        files.extend(["rerank-plan.json","rerank-results.json"])
    if study in ("quota","rerank"):
        files.extend(["quota-plan.json","quota-results.json"])
    if study in ("retrieval","quota","rerank"):
        files.extend(["retrieval-plan.json","retrieval-results.json"])
    if study in ("budget","retrieval","quota","rerank"):
        files.extend(["budget-plan.json","budget-results.json"])
    if study in ("fusion","budget","retrieval","quota","rerank"):
        files.extend(["fusion-plan.json","fusion-results.json"])
    if study != "refresh":
        files.extend(["cadence-plan.json","cadence-results.json"])
    for name in files:
        (docs/name).write_bytes((original/name).read_bytes())
    monkeypatch.setattr(routes.experiment_artifacts, "PROJECT", tmp_path)
    assert load()["sample" if study != "refresh" else "history"]["overlap"] == 0
    for name in files:
        (docs/name).write_bytes(b"{}")
        with pytest.raises((KeyError,ValueError)):
            load()
        (docs/name).write_bytes((original/name).read_bytes())
