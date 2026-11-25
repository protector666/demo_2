import copy
import csv
import json

import pytest
from openpyxl import Workbook
from sqlalchemy import func, select

from app import gemini_source as source, pipeline, storage


@pytest.fixture
def bundle(tmp_path, monkeypatch):
    original = tmp_path / "Gemini_job"
    original.mkdir()
    recovered = pipeline.version_root() / "source-recovery"
    recovered.mkdir(parents=True)
    header = ["category_id", "category_level", "parent_id", "root_id", "watch_time", "click"]
    records = [["2", "2", "1", "1", "8", "True"], ["2", "3", "1", "1", "2", "False"],
        ["99", "1", "99", "99", "5", "False"]]
    for path in (original / "interaction_filtered.csv", recovered / "recovered.csv"):
        with path.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.writer(stream); writer.writerow(header); writer.writerows(records)
    with (original / "categories_cn_en.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["category_level", "category_id", "category_name_cn", "parent_id", "root_id", "category_name_en"])
        writer.writerows([["1", "1", "生活", "1", "1", "life"], ["2", "2", "宠物", "1", "1", " pets"],
            ["2", "2", "宠物", "1", "1", "wrong translation"]])
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["字段名称", "#", "类型", "#", "description", "字段名称", "说明"])
    sheet.append(["watch_time", "#", "numeric", "#", "seconds", "watch_time", "观看时长"])
    sheet.append(["effective_view", "#", "bool", "#", "view>3", "effective_view", "有效观看"])
    workbook.save(original / "字段描述.xlsx"); workbook.close()
    manifest = {"status": "completed", "source_sha256": pipeline.sha256_file(original / "interaction_filtered.csv"),
        "recovered_sha256": pipeline.sha256_file(recovered / "recovered.csv"), "row_count": 3,
        "unique_events": 3, "users": 2, "items": 3, "counts": {"quarantined_rows": 1}}
    (recovered / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    audit = source.build_audit(original, recovered)
    output = tmp_path / "audit.json"
    output.write_text(json.dumps(audit), encoding="utf-8")
    monkeypatch.setattr(source, "AUDIT_PATH", output)
    monkeypatch.setattr(source, "SOURCE_ROOT", original)
    return original, recovered, audit


def test_full_rows_are_partitioned_and_translation_conflicts_preserved(bundle):
    _, _, audit = bundle
    assert audit["taxonomy"]["counts"] == {"total_rows": 3, "known_category_rows": 2,
        "unknown_category_rows": 1, "hierarchy_matching_rows": 1, "hierarchy_mismatch_rows": 1}
    assert audit["taxonomy"]["duplicate_ids"] == 1
    assert audit["taxonomy"]["conflicts"][0]["fields"] == ["category_name_en"]
    assert audit["taxonomy"]["unknown_ids"] == [{"category_id": "99", "rows": 1}]
    assert audit["upstream_verified"] is False


def test_dictionary_differences_never_invent_source_columns(bundle):
    dictionary = bundle[2]["dictionary"]
    assert "click" in dictionary["undocumented_columns"]
    assert dictionary["dictionary_only_fields"] == ["effective_view"]
    fields = {item["name"]: item for item in dictionary["fields"]}
    assert fields["click"]["in_source"] and not fields["click"]["in_dictionary"]
    assert not fields["effective_view"]["in_source"]
    assert "不能计算真实视频 CTR" in fields["click"]["note"]


def test_only_complete_same_source_lineage_binds_active_version(bundle):
    audit = bundle[2]
    evidence = {"source_sha256": audit["inputs"]["interactions"]["sha256"],
        "recovered_sha256": audit["inputs"]["recovered"]["sha256"],
        "recovery_manifest_sha256": audit["inputs"]["recovery_manifest"]["sha256"]}
    dataset = {"id": "shortvideo", "status": "ready", "version": "fixture", "quality": {"source_quality": evidence}}
    assert source.status(dataset)["active"]["lineage_matches"]
    for key in evidence:
        altered = copy.deepcopy(dataset); altered["quality"]["source_quality"][key] = "different"
        assert not source.status(altered)["active"]["lineage_matches"]
    assert not source.status({**dataset, "id": "vk_lsvd"})["active"]["lineage_matches"]


def test_changed_missing_sources_are_not_a_live_hash_verification(bundle):
    original, _, _ = bundle
    status = source.status(None)
    assert status["freshness"]["inputs_match"]
    assert status["freshness"]["mode"] == "metadata_only"
    with (original / "categories_cn_en.csv").open("a", encoding="utf-8") as stream:
        stream.write("\n")
    changed = source.status(None)
    assert not changed["freshness"]["inputs_match"]
    assert {x["key"]: x["status"] for x in changed["freshness"]["checks"]}["categories"] == "changed"
    (original / "字段描述.xlsx").unlink()
    assert {x["key"]: x["status"] for x in source.status(None)["freshness"]["checks"]}["dictionary"] == "missing"


def test_recovery_hash_and_count_mismatch_stop_audit(bundle):
    original, recovered, _ = bundle
    path = recovered / "manifest.json"
    manifest = json.loads(path.read_text())
    manifest["row_count"] = 4; path.write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match="记录数"):
        source.build_audit(original, recovered)
    manifest["source_sha256"] = "wrong"; path.write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match="不匹配"):
        source.build_audit(original, recovered)


def test_catalog_get_is_read_only_and_invalid_reports_fail_closed(bundle, client):
    with client.app.state.engine.connect() as conn:
        before = {t.name: conn.scalar(select(func.count()).select_from(t)) for t in storage.metadata.tables.values()}
    result = client.get("/api/source/gemini")
    assert result.status_code == 200
    assert result.json()["audit"]["dataset_id"] == "shortvideo"
    assert result.json()["active"]["lineage_matches"] is False
    download = client.get("/api/source/gemini/download")
    assert download.json() == result.json()
    assert download.headers["content-disposition"] == 'attachment; filename="Gemini_job_source_catalog.json"'
    assert download.headers["x-content-type-options"] == "nosniff"
    with client.app.state.engine.connect() as conn:
        assert before == {t.name: conn.scalar(select(func.count()).select_from(t)) for t in storage.metadata.tables.values()}
    source.AUDIT_PATH.write_text('{"schema":"unexpected"}', encoding="utf-8")
    assert client.get("/api/source/gemini").status_code == 409
    assert client.get("/api/source/gemini/download").status_code == 409


def test_missing_audit_has_explicit_empty_state(tmp_path, monkeypatch):
    monkeypatch.setattr(source, "AUDIT_PATH", tmp_path / "not-yet.json")
    assert source.status(None)["available"] is False
