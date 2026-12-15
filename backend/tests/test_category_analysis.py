import csv
import hashlib
import io
import json

import pandas as pd
import pytest
from openpyxl import load_workbook
from sqlalchemy import select

from app import category_analysis as analysis, storage


def events():
    return pd.DataFrame([
        {"root_ids": ["1", "2", "2"], "known_fields": {"liked": True}, "liked": True},
        {"root_ids": ["1"], "known_fields": {"liked": True, "commented": True}, "liked": False, "commented": True},
        {"root_ids": [], "known_fields": {"liked": False}, "liked": True},
        {"root_ids": ["2", "child", "404"], "known_fields": {"liked": True}, "liked": True},
    ])


def test_deduplicated_roots_conserve_events_and_keep_partial_unknowns():
    result = analysis.aggregate(events(), {"1": "生活", "2": "科技"})
    rows = {row["category_id"]: row for row in result["rows"]}
    assert result["summary"] == {"events": 4, "membership_count": 6, "contribution_sum": 4,
        "conservation_error": 0, "fully_unknown_events": 1, "unresolved_events": 2}
    assert rows["1"]["event_count"] == 2
    assert rows["1"]["contribution"] == 1.5
    assert rows["2"]["contribution"] == 1
    assert rows[analysis.UNKNOWN]["contribution"] == 1.5
    assert set(rows) == {"1", "2", analysis.UNKNOWN}  # Never mix children into roots.
    # Independent per-event conservation, including malformed roots.
    for index in events().index:
        assert analysis.aggregate(events().loc[[index]], {"1": "生活", "2": "科技"})["summary"]["contribution_sum"] == 1


def test_feedback_numerators_use_same_weight_and_known_denominator():
    rows = {row["category_id"]: row for row in analysis.aggregate(events(), {"1": "生活", "2": "科技"})["rows"]}
    assert rows["1"]["liked_event_rate"] == .5
    assert rows["1"]["liked_weighted_rate"] == pytest.approx(1 / 3)
    assert rows["1"]["commented_known_weight"] == 1
    assert rows["1"]["commented_unknown_events"] == 1
    assert rows[analysis.UNKNOWN]["liked_positive_weight"] == .5  # Unknown true never counts.
    assert rows[analysis.UNKNOWN]["liked_unknown_weight"] == 1
    assert rows["2"]["commented_weighted_rate"] is None


@pytest.mark.parametrize("ids", [None, "1", [], [None, {}, "child"], ["404", "404"]])
def test_unconfirmed_ids_always_keep_event_mass(ids):
    result = analysis.aggregate(pd.DataFrame([{"root_ids": ids}]), {"1": "生活"})
    assert result["rows"][0]["category_id"] == analysis.UNKNOWN
    assert result["summary"]["contribution_sum"] == 1
    assert result["rows"][0]["liked_weighted_rate"] is None


def test_empty_result_has_no_fabricated_rates():
    result = analysis.aggregate(pd.DataFrame(), {"1": "生活"})
    assert result["rows"] == []
    assert result["summary"]["events"] == result["summary"]["contribution_sum"] == 0


def test_live_small_dictionary_matches_audited_bytes():
    if not analysis.ingestion.CATEGORY_SOURCE.exists():
        pytest.skip("External Gemini_job category dictionary is absent")
    roots, digest = analysis.root_taxonomy()
    assert len(roots) > 1 and len(digest) == 64


def test_root_dictionary_requires_audited_bytes(monkeypatch, tmp_path):
    path = tmp_path / "categories.csv"
    audit = tmp_path / "catalog.json"
    raw = ("category_id,category_level,root_id,category_name_cn\n"
           "1,1,1,生活\n2,2,1,旅行\n3,1,3,科技\n").encode("utf-8-sig")
    digest = hashlib.sha256(raw).hexdigest()
    audit.write_text(json.dumps({"inputs": {"categories": {"sha256": digest}}}), encoding="utf-8")
    monkeypatch.setattr(analysis, "AUDIT_PATH", audit)
    monkeypatch.setattr(analysis.ingestion, "CATEGORY_SOURCE", path)
    with pytest.raises(ValueError, match="字典不可用"):
        analysis.root_taxonomy()
    path.write_bytes(raw)
    assert analysis.root_taxonomy() == ({"1": "生活", "3": "科技"}, digest)
    path.write_bytes(raw + b"\n")
    with pytest.raises(ValueError, match="字典不可用"):
        analysis.root_taxonomy()


@pytest.fixture
def category_client(client, monkeypatch):
    monkeypatch.setattr(analysis, "root_taxonomy", lambda: ({"1": "生活", "2": "=1+1"}, "a" * 64))
    with client.app.state.engine.begin() as conn:
        ids = list(conn.execute(select(storage.behaviors.c.id).order_by(storage.behaviors.c.id)).scalars())
        conn.execute(storage.behaviors.update().where(storage.behaviors.c.id == ids[0]).values(root_ids=["1", "2", "2"]))
        conn.execute(storage.behaviors.update().where(storage.behaviors.c.id == ids[1]).values(root_ids=["1"]))
    return client


def test_api_exports_and_legacy_statistics_share_filters_without_writes(category_client):
    client = category_client
    with client.app.state.engine.connect() as conn:
        before = list(conn.execute(select(storage.reports)).mappings())
    params = {"category": "科技", "start": "2022-09-16", "end": "2022-09-16"}
    old = client.get("/api/overview", params=params).json()
    payload = client.get("/api/analysis/categories", params=params).json()
    assert payload["summary"]["events"] == old["total_rows"]
    assert payload["summary"]["contribution_sum"] == old["total_rows"]
    response = client.get("/api/analysis/categories/export", params=params)
    assert "attachment" in response.headers["content-disposition"]
    records = list(csv.DictReader(io.StringIO(response.content.decode("utf-8-sig"))))
    assert records[0]["row_type"] == "scope"
    assert records[0]["meta_dataset_version"] == payload["dataset"]["version"]
    assert records[0]["meta_filter_category"] == "科技"
    actual = {row["category_id"]: row for row in records[1:]}
    for row in payload["rows"]:
        assert float(actual[row["category_id"]]["contribution"]) == row["contribution"]
        assert float(actual[row["category_id"]]["event_count"]) == row["event_count"]
        assert actual[row["category_id"]]["name"] == ("'=1+1" if row["name"] == "=1+1" else row["name"])
    workbook = load_workbook(io.BytesIO(client.get("/api/analysis/categories/export", params={**params, "format": "xlsx"}).content))
    sheet = list(workbook["根分类统计"].values)
    assert len(sheet) == len(payload["rows"]) + 1
    metadata = dict(list(workbook["口径与来源"].values)[1:])
    assert metadata["dataset_version"] == payload["dataset"]["version"]
    assert metadata["filter_category"] == "科技"
    assert metadata["events"] == payload["summary"]["events"]
    workbook.close()
    assert client.get("/api/overview", params=params).json() == old
    with client.app.state.engine.connect() as conn:
        assert list(conn.execute(select(storage.reports)).mappings()) == before


def test_empty_export_retains_scope_and_validation_is_explicit(category_client):
    client = category_client
    params = {"start": "2099-01-01"}
    payload = client.get("/api/analysis/categories", params=params).json()
    assert payload["rows"] == [] and payload["summary"]["events"] == 0
    csv_data = client.get("/api/analysis/categories/export", params=params).content.decode("utf-8-sig")
    records = list(csv.DictReader(io.StringIO(csv_data)))
    assert len(records) == 1 and records[0]["meta_events"] == "0"
    for path in ("/api/analysis/categories", "/api/analysis/categories/export"):
        response = client.get(path, params={"dataset_id": "vk_lsvd"})
        assert response.status_code == 422 and "未提供内容分类" in response.json()["detail"]
    assert client.get("/api/analysis/categories/export?format=pdf").status_code == 422
    assert client.get("/api/analysis/categories/export?expected_version=outdated").status_code == 409
    assert client.get("/api/analysis/categories?start=2022-09-18&end=2022-09-16").status_code == 422


def test_dictionary_failure_returns_clear_503(category_client, monkeypatch):
    def unavailable():
        raise ValueError("根分类字典不可用")
    monkeypatch.setattr(analysis, "root_taxonomy", unavailable)
    response = category_client.get("/api/analysis/categories")
    assert response.status_code == 503
