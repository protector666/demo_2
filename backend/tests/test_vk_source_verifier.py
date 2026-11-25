"""Independent source verification must inspect complete bytes and every row."""
import importlib.util
import json
from pathlib import Path

import pytest

pa = pytest.importorskip("pyarrow")
pq = pytest.importorskip("pyarrow.parquet")
SPEC = importlib.util.spec_from_file_location(
    "vk_source_verifier", Path(__file__).resolve().parents[2] / "scripts/verify_vk_source.py")
verifier = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(verifier)


def write_table(path, schema, values):
    path.parent.mkdir(parents=True, exist_ok=True)
    table = pa.table({name: pa.array(values[name], type=pa.type_for_alias(kind))
                      for name, kind in schema.items()})
    pq.write_table(table, path, row_group_size=1, write_page_checksum=True)


@pytest.fixture
def source(tmp_path, monkeypatch):
    monkeypatch.setattr(verifier, "ROOT", tmp_path / "project")
    root = tmp_path / "source"
    for number, relative in enumerate(verifier.expected_files()[:27]):
        row = {name: [False] for name in verifier.INTERACTION_SCHEMA}
        row.update(user_id=[number + 1], item_id=[number + 100], place=[0], platform=[1],
                   agent=[2], timespent=[255 if number == 1 else 10], like=[number % 2 == 0])
        write_table(root / relative, verifier.INTERACTION_SCHEMA, row)
    write_table(root / "metadata/items_metadata.parquet", verifier.ITEM_SCHEMA,
                {"item_id": list(range(100, 127)), "author_id": [9] * 27,
                 "duration": [0, 255] + [5] * 25, "train_interactions_rank": list(range(27))})
    write_table(root / "metadata/users_metadata.parquet", verifier.USER_SCHEMA,
                {"user_id": list(range(1, 28)), "age": [20] * 27, "gender": [0] * 27,
                 "geo": [1] * 27, "train_interactions_rank": list(range(27))})
    return root


def local_catalog(source):
    return {"repository": verifier.REPOSITORY, "revision": "a" * 40,
            "files": {relative: {"bytes": (source / relative).stat().st_size,
                                  "sha256": verifier.file_hash(source / relative)}
                      for relative in verifier.expected_files()}}


def test_full_profile_retains_all_splits_and_boundary_counts(source):
    before = {p.relative_to(source).as_posix(): verifier.file_hash(p) for p in source.rglob("*") if p.is_file()}
    report = verifier.verify(source, catalog=local_catalog(source), expected_rows=27)
    assert report["status"] == "passed" and report["official_bytes_verified"]
    assert len(report["files"]) == 29
    assert report["interactions"]["rows"] == 27
    assert report["interactions"]["unique_users"] == 27
    assert report["interactions"]["unique_items"] == 27
    assert report["interactions"]["counts"]["train_rows"] == 25
    assert report["interactions"]["counts"]["validation_rows"] == 1
    assert report["interactions"]["counts"]["test_rows"] == 1
    assert report["interactions"]["counts"]["timespent_255"] == 1
    assert report["interactions"]["feedback"]["like"] == {"positive": 14, "known": 27, "unknown": 0}
    assert report["joined_duration"]["zero_duration_rows"] == 1
    assert report["joined_duration"]["positive_duration_rows"] == 26
    assert report["joined_duration"]["duration_255_rows"] == 1
    assert report["joined_duration"]["watch_exceeds_duration_rows"] == 25
    assert report["metadata"]["items"]["unique_primary_keys"] == 27
    assert report["metadata"]["users"]["missing_referenced_ids"] == 0
    assert report["source_bytes_unchanged"]
    assert before == {p.relative_to(source).as_posix(): verifier.file_hash(p) for p in source.rglob("*") if p.is_file()}
    assert not list((verifier.ROOT / ".runtime/vk-source-audit").glob("pairs-*"))


def test_offline_audit_never_claims_official_hash_equality(source):
    report = verifier.verify(source, expected_rows=27)
    assert report["status"] == "passed_local_only"
    assert report["official"] is None and not report["official_bytes_verified"]


def test_tampered_official_hash_rejected_before_decoding(source):
    catalog = local_catalog(source)
    catalog["files"][verifier.expected_files()[0]]["sha256"] = "0" * 64
    with pytest.raises(verifier.VerificationError, match="Official file content differs"):
        verifier.verify(source, catalog=catalog, expected_rows=27)


@pytest.mark.parametrize("operation", ["missing", "extra", "truncated", "schema", "null_identity"])
def test_incomplete_or_changed_source_never_passes(source, operation):
    path = source / verifier.expected_files()[0]
    if operation == "missing":
        path.unlink()
    elif operation == "extra":
        (source / "duplicate.parquet").write_bytes(path.read_bytes())
    elif operation == "truncated":
        path.write_bytes(path.read_bytes()[:-8])
    else:
        values = pq.read_table(path).to_pydict()
        schema = verifier.INTERACTION_SCHEMA.copy()
        if operation == "schema":
            schema["timespent"] = "uint16"
        else:
            values["user_id"] = [None]
        write_table(path, schema, values)
    with pytest.raises(verifier.VerificationError):
        verifier.verify(source, expected_rows=27)


def test_metadata_duplicate_primary_keys_fail_and_missing_join_is_counted(source):
    path = source / "metadata/items_metadata.parquet"
    values = pq.read_table(path).to_pydict()
    for key in values:
        values[key].append(values[key][0])
    write_table(path, verifier.ITEM_SCHEMA, values)
    with pytest.raises(verifier.VerificationError, match="primary keys are not unique"):
        verifier.verify(source, expected_rows=27)
    for key in values:
        values[key] = values[key][:-2]
    write_table(path, verifier.ITEM_SCHEMA, values)
    report = verifier.verify(source, expected_rows=27)
    assert report["metadata"]["items"]["missing_referenced_ids"] == 1
    assert report["joined_duration"]["missing_duration_rows"] == 1
    assert any("lack metadata" in issue for issue in report["issues"])


def test_cross_split_duplicate_pairs_are_exact_and_reported(source):
    first = pq.read_table(source / verifier.expected_files()[0]).to_pydict()
    write_table(source / verifier.expected_files()[26], verifier.INTERACTION_SCHEMA, first)
    report = verifier.verify(source, expected_rows=27)
    assert report["interactions"]["duplicate_pair_rows"] == 1
    assert report["interactions"]["unique_user_item_pairs"] == 26
    assert any("Repeated user-item" in issue for issue in report["issues"])


def test_rehash_detects_source_mutation_during_full_scan(source, monkeypatch):
    original = verifier.file_hash
    calls = 0
    def changed_hash(path):
        nonlocal calls
        calls += 1
        return "0" * 64 if calls == 30 else original(path)
    monkeypatch.setattr(verifier, "file_hash", changed_hash)
    with pytest.raises(verifier.VerificationError, match="Source changed during verification"):
        verifier.verify(source, expected_rows=27)


def test_exact_bitmap_handles_sparse_boundaries_and_budget():
    values = verifier.UInt32Set(max_bytes=3 * 8192)
    for value in (0, 65535, 65536, 0xFFFFFFFF):
        assert values.add(value) and value in values
    assert not values.add(65535) and values.count == 4 and values.duplicates == 1
    assert 2 not in values
    with pytest.raises(verifier.VerificationError, match="budget"):
        values.add(2 * 65536)
    with pytest.raises(verifier.VerificationError, match="uint32"):
        values.add(-1)


def test_official_catalog_requires_lfs_oid_and_pinned_revision(monkeypatch):
    revision = "b" * 40
    def response(url):
        if "/tree/" not in url:
            return {"sha": revision}
        paths = [p for p in verifier.expected_files() if (p.startswith("metadata/") == ("/metadata?" in url))]
        return [{"type": "file", "path": path, "size": 15,
                 "oid": "c" * 40, "xetHash": "d" * 64, "lfs": {"oid": "e" * 64, "size": 15}}
                for path in paths]
    monkeypatch.setattr(verifier, "fetch_json", response)
    catalog = verifier.official_catalog()
    assert catalog["revision"] == revision and len(catalog["files"]) == 29
    assert all(f["sha256"] == "e" * 64 for f in catalog["files"].values())
    assert all("/tree/" + revision + "/" in url for url in catalog["metadata_urls"])
    def xet_only(url):
        result = response(url)
        if isinstance(result, list):
            for entry in result:
                entry.pop("lfs")
        return result
    monkeypatch.setattr(verifier, "fetch_json", xet_only)
    with pytest.raises(verifier.VerificationError, match="LFS SHA256"):
        verifier.official_catalog(revision)


def test_report_output_cannot_overwrite_source_or_pinned_baseline(source):
    docs = verifier.ROOT / "docs"
    docs.mkdir(parents=True)
    (docs / "release-baseline.json").write_text(json.dumps({"files": [{"path": "docs/pinned.json"}]}), encoding="utf8")
    assert verifier.validate_output(docs / "new.json", source) == docs / "new.json"
    for output in (source / "report.json", docs / "release-baseline.json", docs / "pinned.json",
                   verifier.ROOT / "app.db", verifier.ROOT / "elsewhere.json"):
        with pytest.raises(verifier.VerificationError):
            verifier.validate_output(output, source)
