"""The cross-window report is bound both to a study and to live evidence."""
from copy import deepcopy
import json

import pytest

from app import reliability_routes as previous, window_routes as route

URL = "/api/experiments/windows"


def test_window_study_never_follows_an_unmatched_version(client):
    for source in ("shortvideo", "vk_lsvd", "kuairand_pure"):
        assert client.get(URL, params={"dataset_id": source}).json()["available"] is False
        assert client.get(URL, params={"dataset_id": source, "download": 1}).status_code == 409
    assert client.get(URL, params={"expected_version":"stale"}).status_code == 409


def test_locked_windows_reject_changed_pool_plan_and_costs(monkeypatch, tmp_path):
    old = previous.published_report()
    result = route.published_report(old)
    assert len(result["windows"]) == 3
    assert result["cohort"]["selected"] == 4500 and result["cohort"]["overlap"] == 0
    changed = deepcopy(old)
    changed["cohort"]["pool_sha256"] = "wrong"
    with pytest.raises(ValueError):
        route.published_report(changed)
    docs = tmp_path / "docs"
    docs.mkdir()
    original = route.experiment_artifacts.PROJECT / "docs"
    for name in ("window-results.json", "window-plan.json"):
        (docs / name).write_bytes((original / name).read_bytes())
    monkeypatch.setattr(route.experiment_artifacts, "PROJECT", tmp_path)
    (docs / "window-plan.json").write_bytes(b"{}")
    with pytest.raises(ValueError):
        route.published_report(old)
    (docs / "window-plan.json").write_bytes((original / "window-plan.json").read_bytes())
    result["windows"][0]["timing"]["rounds"][0][0]["rank_ns"] += 1
    (docs / "window-results.json").write_text(json.dumps(result))
    with pytest.raises(ValueError):
        route.published_report(old)


def test_window_endpoint_rechecks_version_during_download(client, monkeypatch):
    report = previous.published_report()
    expected = route.published_report(report)
    dataset = previous.storage.get_dataset(client.app.state.engine, "shortvideo")
    snapshot = previous.recommendation.snapshot_dataset(client.app.state.engine, dataset)
    report["development"].update(source=dataset["version"], snapshot_sha256=snapshot["snapshot_sha256"])
    monkeypatch.setattr(previous, "published_report", lambda: report)
    monkeypatch.setattr(route, "published_report", lambda old: expected)
    hashes = {r["id"]: r["sha256"] for r in report["plan"]["development_records"]}
    monkeypatch.setattr(previous, "evidence", lambda request, key: (None, hashes[key]))
    assert client.get(URL).json()["sha256"] == route.REPORT_SHA
    response = client.get(URL, params={"download": 1})
    assert response.json() == expected and "PulseLens-windows.json" in response.headers["content-disposition"]
    versions = iter([dataset, {**dataset, "version":"replacement"}])
    monkeypatch.setattr(previous.storage, "get_dataset", lambda *_: next(versions))
    assert client.get(URL, params={"download": 1}).status_code == 409
