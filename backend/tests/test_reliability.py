"""The bundled holdout study must never follow a different active version."""
from copy import deepcopy
import json

from app import reliability_routes as route

URL = "/api/experiments/reliability"


def test_unknown_versions_and_other_sources_have_no_study(client):
    for source in ("shortvideo", "vk_lsvd", "kuairand_pure"):
        assert not client.get(URL, params={"dataset_id":source}).json()["available"]
        assert client.get(URL, params={"dataset_id":source, "download":1}).status_code == 409
    assert client.get(URL, params={"expected_version":"stale"}).status_code == 409


def test_pinned_receipt_and_both_file_hashes(client, monkeypatch, tmp_path):
    report = route.published_report()
    assert report["cohort"]["overlap"] == 0
    assert report["holdout"]["comparisons"][0]["metrics"]["ndcg"]["users"] == report["holdout"]["users"]
    root = route.experiment_artifacts.PROJECT / "docs"
    docs = tmp_path / "docs"
    docs.mkdir()
    monkeypatch.setattr(route.experiment_artifacts, "PROJECT", tmp_path)
    assert client.get(URL).status_code == 409
    for name in ("reliability-plan.json", "reliability-results.json"):
        (docs / name).write_bytes((root / name).read_bytes())
    edited = deepcopy(report)
    edited["timing"]["summary"]["raw"]["amortized_ms"] = 0
    (docs / "reliability-results.json").write_text(json.dumps(edited))
    assert client.get(URL).status_code == 409
    (docs / "reliability-results.json").write_bytes((root / "reliability-results.json").read_bytes())
    (docs / "reliability-plan.json").write_bytes(b"{}")
    assert client.get(URL).status_code == 409


def test_rechecks_snapshot_experiments_and_active_version_for_download(client, monkeypatch):
    report = route.published_report()
    dataset = route.storage.get_dataset(client.app.state.engine, "shortvideo")
    snapshot = route.recommendation.snapshot_dataset(client.app.state.engine, dataset)
    report["development"].update(source=dataset["version"], snapshot_sha256=snapshot["snapshot_sha256"])
    monkeypatch.setattr(route, "published_report", lambda:report)
    digests = {r["id"]:r["sha256"] for r in report["plan"]["development_records"]}
    monkeypatch.setattr(route, "evidence", lambda request, key:(None, digests[key]))
    assert client.get(URL).json()["report"] == report
    download = client.get(URL, params={"download":1})
    assert download.json() == report and "attachment" in download.headers["content-disposition"]
    first = next(iter(digests))
    original = digests[first]
    digests[first] = "x"
    assert client.get(URL).status_code == 409
    digests[first] = original
    report["development"]["snapshot_sha256"] = "x"
    assert client.get(URL).status_code == 409
    report["development"]["snapshot_sha256"] = snapshot["snapshot_sha256"]
    versions = iter([dataset, {**dataset, "version":"new"}])
    monkeypatch.setattr(route.storage, "get_dataset", lambda *_:next(versions))
    assert client.get(URL, params={"download":1}).status_code == 409
